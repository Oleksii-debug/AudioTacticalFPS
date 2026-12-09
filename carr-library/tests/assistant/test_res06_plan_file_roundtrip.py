"""Assistant plans use the existing typed plan persistence, not a second format."""
import json
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace

import pytest

from carr_library.assistant.llm import parse_local_proposal
from carr_library.assistant.models import Scope
from carr_library.assistant.production import LocalProduction
from carr_library.assistant.service import AssistantService
from carr_library.audio import jobs
from carr_library.audio.models import ProductionPlan
from carr_library.audio.production import load_plan, parse_script, plan_narration, save_plan


BUDGET = 8 * 1024 ** 2
VOICE = 'fixture:voice'
SCRIPT = ('[role Narrator voice=fixture:voice language=uk]\n'
          '[role Actor voice=fixture:other language=en pan=left]\n'
          '# Scene\n[music mood=calm tempo=90 gain=0.15 seed=7]\n'
          '[delivery profile=dry tempo=1.02 pitch=-0.55 gain=0.9 pause_after=0.23]\n'
          'Narrator: Привіт.\n[pause 0.25]\nActor: Hello.\n'
          '[clip rain.wav id=rain-bed start=0 duration=1 track=ambience]\n'
          '[output format=flac sample_rate=48000 stems=false disk_budget_mb=8]')
LITERAL = '  [pause 2]\r\nПриві́т.\f\f' + ('A sentence. ' * 700) + '\f'


@pytest.mark.parametrize('kind,source', [('script', SCRIPT), ('narration', LITERAL)])
def test_approved_plan_roundtrips_via_shared_file_api(tmp_path, kind, source):
    private, output = tmp_path / 'private', tmp_path / 'output'
    private.mkdir()
    output.mkdir()
    original = tmp_path / 'source.txt'
    original.write_bytes(source.encode('utf-8'))
    scope = Scope(output_root=output, max_bytes=BUDGET)

    def forbidden(*args, **kwargs):
        pytest.fail('A typed plan review must not render or enumerate unneeded voices.')

    adapter = LocalProduction(private, registry=SimpleNamespace(voices=forbidden), renderer=forbidden)
    service = AssistantService(SimpleNamespace(root=private), production=adapter)
    args = dict(text=source, input_kind=kind, title='Fixture', voice_ids=[VOICE], language='uk')
    manual_parser = parse_script if kind == 'script' else plan_narration
    manual = replace(manual_parser(source, title='Fixture', voice=VOICE, language='uk'),
                     disk_budget_bytes=BUDGET)
    proposal = parse_local_proposal(json.dumps(dict(schema='carr-assistant-plan/1',
        summary='Review only', steps=[dict(tool='audio.plan', arguments=args)]), ensure_ascii=False), scope)
    reviewed = service.review(proposal)
    assert service.store.identities() == () and not list(output.iterdir())
    identity = service.submit(reviewed)
    reopened = AssistantService(SimpleNamespace(root=private), production=adapter)
    report = reopened.run(identity)
    assert report.status == 'complete', report.message
    checkpoint = reopened.store.path(identity).read_bytes()
    result = report.results[0]
    typed = ProductionPlan.from_dict(result['production_plan'])
    assert typed == manual and typed.source_sha256 == sha256(original.read_bytes()).hexdigest()
    destination = output / 'plan.json'
    save_plan(typed, destination)
    saved = destination.read_bytes()
    loaded = load_plan(destination)
    assert loaded == typed and loaded.original_script == source
    assert loaded.to_dict() == manual.to_dict()
    edited = replace(loaded, title='Edited independent copy')
    save_plan(edited, output / 'edited.json')
    assert load_plan(output / 'edited.json') == edited
    assert destination.read_bytes() == saved
    assert reopened.store.path(identity).read_bytes() == checkpoint
    assert original.read_bytes() == source.encode('utf-8')


@pytest.mark.parametrize('invalid,match', [
    ('{"title":"first","title":"second"}', 'Duplicate'),
    ('{"value":NaN}', 'Nonfinite'),
    ('{"schema_version":999}', 'Unsupported'),
])
def test_plan_file_rejects_malformed_json(tmp_path, invalid, match):
    destination = tmp_path / 'plan.json'
    destination.write_text(invalid, encoding='utf-8')
    before = destination.read_bytes()
    with pytest.raises(ValueError, match=match):
        load_plan(destination)
    assert destination.read_bytes() == before


def test_literal_source_tampering_is_rejected_on_reopen(tmp_path):
    path = tmp_path / 'plan.json'
    plan = plan_narration('Привіт.\fHello.', voice=VOICE, language='uk')
    save_plan(plan, path)
    value = json.loads(path.read_text(encoding='utf-8'))
    value['scenes'][0]['events'][0]['text'] = 'Заміна.'
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(ValueError):
        load_plan(path)


def test_failed_publication_preserves_previous_plan(tmp_path, monkeypatch):
    path = tmp_path / 'plan.json'
    plan = parse_script('Narrator: First', voice=VOICE, language='uk')
    save_plan(plan, path)
    before = path.read_bytes()
    def failure(*args, **kwargs):
        raise OSError('synthetic publication failure')
    with monkeypatch.context() as patch:
        patch.setattr(jobs, 'replace_json_file', failure)
        with pytest.raises(OSError, match='synthetic publication failure'):
            save_plan(replace(plan, title='Changed'), path)
    assert path.read_bytes() == before and load_plan(path) == plan
    assert list(tmp_path.iterdir()) == [path]


def test_hardlinked_plan_is_neither_loaded_nor_replaced(tmp_path):
    import os
    path, alias = tmp_path / 'plan.json', tmp_path / 'alias.json'
    plan = parse_script('Narrator: First', voice=VOICE, language='uk')
    save_plan(plan, path)
    try:
        os.link(path, alias)
    except OSError:
        pytest.skip('Hard links are unavailable on this filesystem.')
    before = path.read_bytes()
    with pytest.raises(ValueError, match='hard-link'):
        load_plan(path)
    with pytest.raises(ValueError, match='hard-link'):
        save_plan(replace(plan, title='Changed'), path)
    assert path.read_bytes() == alias.read_bytes() == before
