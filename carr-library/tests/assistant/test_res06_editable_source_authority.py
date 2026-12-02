"""A completed audio.plan must reconstruct its exact typed edits in the existing Studio.

No local model, renderer, native window or external audio asset is needed.
"""
from dataclasses import replace
import json
from types import SimpleNamespace

import pytest
from carr_library.assistant.llm import parse_local_proposal
from carr_library.assistant.local_tools import execute
from carr_library.assistant.models import Plan, Scope, Step
from carr_library.assistant.production import LocalProduction
from carr_library.assistant.service import AssistantService
from carr_library.assistant.studio_handoff import current_studio_result, studio_results
from carr_library.audio.models import ProductionPlan
from carr_library.audio.production import parse_script, plan_narration
from carr_library.ui.audio_studio import StudioController


MIB = 1024 ** 2
VOICE = 'fixture:actor'
LANGUAGE = 'uk'
RICH = '''[master mix=0.5]
[master-effect gain gain_db=-2]
[role Narrator voice=fixture:narrator language=en]
[role Actor pan=left]
[effect Actor gain gain_db=-3]
# First
[music mood=calm tempo=90 gain=0.15 seed=7 genre=ambient instrumentation=piano key=C mode=major meter=4/4 intensity=0.3 fade_in=0.2 fade_out=0.3]
[delivery profile=dry tempo=1.02 pitch=-0.55 gain=0.9 pause_after=0.23]
[language uk]
Narrator: Привіт.
[pause 0.25]
[take retained.wav]
Actor: Hello.
[sound door.wav gain=0.5 pan=right]
[clip rain.wav id=rain-bed start=0 trim_start=0.2 duration=1.0 gain_db=-18 track=ambience fade_in=0.1 fade_out=0.1]
[duration 2]
# Second
[music off]
Actor: Test.
[marker id=marker-one scene=scene-000001 position=0.25 label=Start]
[output format=flac sample_rate=48000 stems=false disk_budget_mb=8]'''

# Each edit is valid typed production data but is absent from original_script.
# Neither an editable proposal nor a persisted job may silently lose it.
MUTATIONS = [
    ('line text', ('scenes', 0, 'events', 0, 'text'), 'Not in source.'),
    ('line language', ('scenes', 0, 'events', 0, 'language'), 'pl'),
    ('line identity', ('scenes', 0, 'events', 0, 'id'), 'other-line'),
    ('line role', ('scenes', 0, 'events', 0, 'role'), 'Actor'),
    ('delivery profile', ('scenes', 0, 'events', 0, 'delivery', 'profile'), 'question'),
    ('delivery tempo', ('scenes', 0, 'events', 0, 'delivery', 'tempo'), 1.2),
    ('delivery pitch', ('scenes', 0, 'events', 0, 'delivery', 'pitch'), 1.2),
    ('delivery gain', ('scenes', 0, 'events', 0, 'delivery', 'gain'), 0.5),
    ('delivery pause', ('scenes', 0, 'events', 0, 'delivery', 'pause_after'), 0.5),
    ('explicit pause', ('scenes', 0, 'events', 1, 'seconds'), 0.75),
    ('selected take', ('scenes', 0, 'events', 2, 'selected_take'), 'other.wav'),
    ('sound asset', ('scenes', 0, 'events', 3, 'asset'), 'other.wav'),
    ('sound pan', ('scenes', 0, 'events', 3, 'pan'), -0.5),
    ('sound gain', ('scenes', 0, 'events', 3, 'gain'), 0.2),
    ('clip asset', ('scenes', 0, 'clips', 0, 'asset'), 'other.wav'),
    ('clip start', ('scenes', 0, 'clips', 0, 'start'), 0.5),
    ('clip trim', ('scenes', 0, 'clips', 0, 'trim_start'), 0.4),
    ('clip duration', ('scenes', 0, 'clips', 0, 'duration'), 1.5),
    ('clip gain', ('scenes', 0, 'clips', 0, 'gain_db'), -12),
    ('clip pan', ('scenes', 0, 'clips', 0, 'pan'), 0.5),
    ('clip track', ('scenes', 0, 'clips', 0, 'track'), 'music'),
    ('clip fade', ('scenes', 0, 'clips', 0, 'fade_out'), 0.3),
    ('scene duration', ('scenes', 0, 'minimum_duration'), 4),
    ('chapter title', ('scenes', 0, 'title'), 'Different chapter'),
    ('music mood', ('scenes', 0, 'music', 'mood'), 'dark'),
    ('music tempo', ('scenes', 0, 'music', 'tempo'), 100),
    ('music gain', ('scenes', 0, 'music', 'gain'), 0.25),
    ('music seed', ('scenes', 0, 'music', 'seed'), 9),
    ('music intensity', ('scenes', 0, 'music', 'direction', 'intensity'), 0.6),
    ('role pan', ('roles', 1, 'pan'), 0.5),
    ('role voice', ('roles', 0, 'voice'), 'fixture:other'),
    ('role language', ('roles', 0, 'language'), 'sk'),
    ('role rate', ('roles', 1, 'rate'), 2),
    ('role pitch', ('roles', 1, 'pitch'), 2),
    ('role volume', ('roles', 1, 'volume'), 0.6),
    ('role effect', ('roles', 1, 'effects', 0, 'enabled'), False),
    ('master mix', ('master_mix',), 0.8),
    ('master effect', ('master_effects', 0, 'enabled'), False),
    ('marker label', ('markers', 0, 'label'), 'Changed'),
    ('marker position', ('markers', 0, 'position'), 0.5),
]


def context(tmp_path):
    private, output = tmp_path / 'private', tmp_path / 'output'
    private.mkdir()
    output.mkdir()
    source = tmp_path / 'source.txt'
    def forbidden(*args, **kwargs):
        pytest.fail('A Studio proposal must not render or enumerate unneeded voices.')
    adapter = LocalProduction(private, renderer=forbidden,
                              registry=SimpleNamespace(voices=forbidden))
    service = AssistantService(SimpleNamespace(root=private), production=adapter)
    scope = Scope(output_root=output, max_bytes=8*MIB)
    return SimpleNamespace(private=private, output=output, source=source,
                           adapter=adapter, service=service, scope=scope)


def proposal(c, arguments):
    return parse_local_proposal(json.dumps({'schema': 'carr-assistant-plan/1',
        'summary': 'Prepare an editable scene', 'steps': [{'tool': 'audio.plan',
        'arguments': arguments}]}, ensure_ascii=False), c.scope)


def set_value(payload, path, value):
    for key in path[:-1]:
        payload = payload[key]
    payload[path[-1]] = value


@pytest.mark.parametrize('newline', ['\n', '\r\n'], ids=['LF', 'CRLF'])
@pytest.mark.parametrize('phase', ['review', 'submit', 'execute'])
@pytest.mark.parametrize('label,path,value', MUTATIONS, ids=[row[0] for row in MUTATIONS])
def test_valid_typed_but_noneditable_changes_are_rejected(tmp_path, newline, phase, label, path, value):
    c = context(tmp_path)
    source = RICH.replace('\n', newline)
    original = source.encode('utf-8')
    c.source.write_bytes(original)
    typed = parse_script(source, title='Scene', voice=VOICE, language=LANGUAGE)
    payload = typed.to_dict()
    set_value(payload, path, value)
    # This proves the change is not merely rejected by the ordinary typed schema.
    edited = ProductionPlan.from_dict(payload)
    assert edited != typed and edited.original_script == source
    # Rendering already uses typed values, not the Studio's text reconstruction.
    # Its independent planner must remain available, even if the Studio cannot edit it.
    assert c.adapter.plan({'script': payload}, max_bytes=c.scope.max_bytes) == edited
    draft = proposal(c, {'script': payload})
    before = draft.to_dict()
    with pytest.raises(ValueError, match='does not reconstruct all typed plan edits'):
        if phase == 'review':
            c.service.review(draft)
        elif phase == 'submit':
            c.service.submit(draft)
        else:
            execute(c.service, draft.steps[0], c.scope, workspace=None, cancelled=lambda: False)
    assert c.service.store.identities() == () and not list(c.output.iterdir())
    assert draft.to_dict() == before and c.source.read_bytes() == original


@pytest.mark.parametrize('phase', ['review', 'submit', 'execute'])
@pytest.mark.parametrize('title', ['x'*257, 'Chapter\nTitle', 'Title\twith tab', 'Title\x7f'])
def test_typed_title_must_fit_the_native_studio_editor(tmp_path, phase, title):
    c = context(tmp_path)
    typed = parse_script('Narrator: Text.', title=title, voice=VOICE, language=LANGUAGE)
    draft = proposal(c, {'script': typed.to_dict()})
    with pytest.raises(ValueError, match='valid project title'):
        if phase == 'review':
            c.service.review(draft)
        elif phase == 'submit':
            c.service.submit(draft)
        else:
            execute(c.service, draft.steps[0], c.scope, workspace=None, cancelled=lambda: False)
    assert c.service.store.identities() == () and not list(c.output.iterdir())


@pytest.mark.parametrize('mode,source', [('script', RICH), ('script', '[pause 0.1]'),
    ('script', '[role Narrator voice=fixture:explicit language=en]\nActor: Hello.'),
    ('narration', '[pause 7]\nLiteral text\fНова сторінка.')],
    ids=['full scene', 'voice-free', 'legacy defaults', 'literal formfeed'])
@pytest.mark.parametrize('representation', ['typed', 'text'])
@pytest.mark.parametrize('newline', ['\n', '\r\n'], ids=['LF', 'CRLF'])
@pytest.mark.parametrize('fmt,stems,rate', [('wav', True, 24000), ('flac', False, 48000)])
def test_exact_editable_roundtrip(tmp_path, mode, source, representation, newline, fmt, stems, rate):
    c = context(tmp_path)
    source = source.replace('\n', newline)
    original = source.encode('utf-8')
    c.source.write_bytes(original)
    parser = parse_script if mode == 'script' else plan_narration
    manual = parser(source, title='Scene', voice=VOICE, language=LANGUAGE)
    manual = replace(manual, output_format=fmt, export_stems=stems,
                     disk_budget_bytes=8*MIB,
                     sample_rate=rate if representation == 'typed' else manual.sample_rate)
    arguments = ({'script': manual.to_dict()} if representation == 'typed' else
        dict(text=source, input_kind=mode, title='Scene', voice_ids=[VOICE], language=LANGUAGE,
             format=fmt, stems=stems))
    approved = c.service.review(proposal(c, arguments))
    assert c.service.store.identities() == ()
    identity = c.service.submit(approved)
    assert c.service.store.load(identity)['plan_sha256'] == approved.digest
    restarted = AssistantService(c.service.app, production=c.adapter)
    report = restarted.run(identity)
    assert report.status == 'complete', report.message
    captured = studio_results(restarted.get(identity))
    row = current_studio_result(restarted, captured, 0)
    actual = ProductionPlan.from_dict(row['production_plan'])
    assert actual == manual
    assert row['rendered'] is False
    studio = StudioController.from_production_plan(c.private, actual,
        studio_defaults=row.get('studio_defaults'))
    assert studio.plan() == manual
    studio.configure(title='Edited')
    assert studio.plan().title == 'Edited'
    assert current_studio_result(restarted, captured, 0) == row
    assert c.source.read_bytes() == original and not list(c.output.iterdir())
