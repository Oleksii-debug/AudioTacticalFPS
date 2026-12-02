"""Typed multi-scene handoff; no model, voice inference or native window required."""
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
from carr_library.assistant.llm import parse_local_proposal
from carr_library.assistant.models import Scope
from carr_library.assistant.production import LocalProduction
from carr_library.assistant.service import AssistantService
from carr_library.assistant.studio_handoff import current_studio_result, studio_results
from carr_library.audio.models import ProductionPlan
from carr_library.audio.production import parse_script
from carr_library.ui.audio_studio import StudioController


SCRIPT = '''[role Narrator voice=explicit:narrator language=en]
[role Alice pan=left]
[effect Alice gain gain_db=-3]
# Chapter
[music mood=calm tempo=90 gain=0.15 seed=7 genre=ambient instrumentation=piano key=C mode=major meter=4/4 intensity=0.3 fade_in=0.2 fade_out=0.3]
[delivery profile=dry tempo=1.02 pitch=-0.55 gain=0.9 pause_after=0.23]
[language uk]
Narrator: Привіт.
[pause 0.25]
[take retained.wav]
Alice: Hello.
[sound door.wav gain=0.5 pan=right]
[clip rain.wav id=rain-bed start=0 trim_start=0.2 duration=1.0 gain_db=-18 track=ambience fade_in=0.1 fade_out=0.1]
[duration 2]
# Second
[music off]
Alice: Test.
[output format=flac sample_rate=48000 stems=false disk_budget_mb=8]'''
BUDGET = 8 * 1024 ** 2
VOICE = 'fixture:voice'


class Catalogue:
    languages = ('uk', 'en')

    def voices(self, *, cancelled=lambda: False):
        return (SimpleNamespace(id=VOICE, languages=self.languages, available=True),)


def proposal(scope, tool, args):
    return parse_local_proposal(json.dumps(dict(schema='carr-assistant-plan/1',
        summary='Review the scene', steps=[dict(tool=tool, arguments=args)]),
        ensure_ascii=False), scope)


@pytest.mark.parametrize('newline', ['\n', '\r\n'])
@pytest.mark.parametrize('legacy', [False, True])
def test_typed_scene_review_persistence_and_reconstruction(tmp_path, newline, legacy):
    root = tmp_path / 'private'
    root.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    source = tmp_path / 'original.txt'
    script = SCRIPT.replace('\n', newline)
    source.write_bytes(script.encode('utf-8'))
    scope = Scope(output_root=output, max_bytes=BUDGET)
    catalogue = Catalogue()

    def forbidden(*args, **kwargs):
        pytest.fail('A plan with local asset references must not render before Studio review.')

    adapter = LocalProduction(root, registry=catalogue, renderer=forbidden)
    app = SimpleNamespace(root=root)
    service = AssistantService(app, production=adapter)
    manual = parse_script(script, voice=VOICE, language='uk', title='Scene')
    args = {'script': manual.to_dict()} if legacy else dict(text=script,
        input_kind='script', title='Scene', voice_ids=[VOICE])
    reviewed = service.review(proposal(scope, 'audio.plan', args))
    assert service.store.identities() == ()
    assert not list(output.iterdir())
    if not legacy:
        assert reviewed.steps[0].arguments['language'] == 'uk'
    with pytest.raises(ValueError, match='import its local assets'):
        service.review(proposal(scope, 'audio.produce', args))
    assert service.store.identities() == ()
    identity = service.submit(reviewed)
    assert service.store.load(identity)['plan_sha256'] == reviewed.digest
    catalogue.languages = ('en', 'uk')
    reopened = AssistantService(app, production=adapter)
    report = reopened.run(identity)
    assert report.status == 'complete', report.message
    checkpoint = service.store.path(identity).read_bytes()
    captured = studio_results(reopened.get(identity))
    row = current_studio_result(reopened, captured, 0)
    typed = ProductionPlan.from_dict(row['production_plan'])
    assert typed == manual
    assert typed.schema_version == 4 and typed.audio_schema_version == 3
    assert typed.roles[1].voice == VOICE and typed.roles[1].language == 'uk'
    assert typed.roles[1].effects[0].parameters == (('gain_db', -3.0),)
    first, second = typed.scenes
    assert first.events[0].language == 'uk' and first.events[0].delivery.profile == 'dry'
    assert first.events[0].delivery.pause_after == 0.23
    assert first.events[1].seconds == 0.25
    assert first.events[2].selected_take == 'retained.wav'
    assert first.events[3].asset == 'door.wav'
    assert first.clips[0].asset == 'rain.wav' and first.clips[0].trim_start == 0.2
    assert first.music.direction.genre == 'ambient' and first.minimum_duration == 2
    assert second.music is None
    assert typed.output_format == 'flac' and not typed.export_stems
    controller = StudioController.from_production_plan(root, typed,
        studio_defaults=row.get('studio_defaults'))
    assert controller.plan() == manual
    controller.configure(voice='fixture:edited', language='en')
    assert controller.plan() != manual
    assert service.store.path(identity).read_bytes() == checkpoint
    assert source.read_bytes() == script.encode('utf-8')
    assert not list(output.iterdir())


@pytest.mark.parametrize('old,new', [
    ('rain.wav', '../rain.wav'),
    ('fade_in=0.1 fade_out=0.1', 'fade_in=0.8 fade_out=0.8'),
    ('tempo=1.02', 'tempo=nan'),
    ('[pause 0.25]', '[pause -1]'),
])
def test_invalid_scene_does_not_create_job(tmp_path, old, new):
    root = tmp_path / 'private'
    root.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    scope = Scope(output_root=output, max_bytes=BUDGET)
    service = AssistantService(SimpleNamespace(root=root),
        production=LocalProduction(root, registry=Catalogue()))
    args = dict(text=SCRIPT.replace(old, new), input_kind='script',
                voice_ids=[VOICE], language='uk', title='Scene')
    with pytest.raises(ValueError):
        service.review(proposal(scope, 'audio.plan', args))
    assert service.store.identities() == ()
    assert not list(output.iterdir())
