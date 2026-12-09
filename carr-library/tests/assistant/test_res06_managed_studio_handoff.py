"""Persist assistant handoffs through the existing independent Studio project store.

Uses synthetic script data only; no renderer, speech engine, native window,
or model is required. The actual project documents are written and reopened.
"""
from dataclasses import replace
import json
from types import SimpleNamespace

import pytest
from carr_library.assistant.llm import parse_local_proposal
from carr_library.assistant.models import Scope
from carr_library.assistant.production import LocalProduction
from carr_library.assistant.service import AssistantService
from carr_library.assistant.studio_handoff import current_studio_result, studio_results
from carr_library.audio.managed import ManagedProjects
from carr_library.audio.models import ProductionPlan
from carr_library.audio.production import parse_script, plan_narration
from carr_library.ui.audio_studio import StudioController


MIB = 1024 ** 2
VOICE = 'fixture:actor'
LANGUAGE = 'uk'
SOURCES = [('script', '[role Narrator voice=fixture:narrator language=en]\n'
            '[role Actor pan=left]\n[delivery profile=dry tempo=1.02]\n'
            'Narrator: Hello.\n[pause 0.25]\nActor: Привіт.\n'
            '[clip rain.wav id=rain-bed start=0 duration=1 gain_db=-18 track=ambience]'),
           ('script', '[pause 0.2]'),
           ('script', '[role Narrator voice=fixture:explicit language=en]\nActor: Hello.'),
           ('narration', '[pause 7]\nLiteral text\fНова сторінка.')]


def approved_handoff(root, source, mode, representation, fmt, stems):
    def forbidden(*args, **kwargs):
        pytest.fail('A Studio proposal must not render or enumerate unneeded voices.')
    adapter = LocalProduction(root, renderer=forbidden,
                              registry=SimpleNamespace(voices=forbidden))
    service = AssistantService(SimpleNamespace(root=root), production=adapter)
    output = root.parent / 'output'
    output.mkdir()
    scope = Scope(output_root=output, max_bytes=8*MIB)
    parser = parse_script if mode == 'script' else plan_narration
    manual = replace(parser(source, title='Scene', voice=VOICE, language=LANGUAGE),
                     output_format=fmt, export_stems=stems, disk_budget_bytes=8*MIB)
    args = ({'script': manual.to_dict()} if representation == 'typed' else
        dict(text=source, input_kind=mode, title='Scene', voice_ids=[VOICE], language=LANGUAGE,
             format=fmt, stems=stems))
    draft = parse_local_proposal(json.dumps({'schema': 'carr-assistant-plan/1',
        'summary': 'Prepare an editable scene', 'steps': [{'tool': 'audio.plan',
        'arguments': args}]}, ensure_ascii=False), scope)
    approved = service.review(draft)
    assert service.store.identities() == ()
    identity = service.submit(approved)
    restarted = AssistantService(service.app, production=adapter)
    report = restarted.run(identity)
    assert report.status == 'complete', report.message
    captured = studio_results(restarted.get(identity))
    row = current_studio_result(restarted, captured, 0)
    assert row['rendered'] is False
    assert ProductionPlan.from_dict(row['production_plan']) == manual
    studio = StudioController.from_production_plan(root, manual,
        studio_defaults=row.get('studio_defaults'))
    return studio, manual, restarted, captured, row, output


@pytest.mark.parametrize('mode,source', SOURCES, ids=['scene', 'voice-free', 'legacy', 'literal'])
@pytest.mark.parametrize('newline', ['\n', '\r\n'], ids=['LF', 'CRLF'])
@pytest.mark.parametrize('representation', ['typed', 'text'])
@pytest.mark.parametrize('fmt,stems', [('wav', True), ('flac', False)])
def test_approved_plan_survives_managed_save_and_reopen(tmp_path, mode, source, newline,
                                                    representation, fmt, stems):
    root = tmp_path / 'private'
    root.mkdir()
    source = source.replace('\n', newline)
    original = tmp_path / 'source.txt'
    original.write_bytes(source.encode('utf-8'))
    studio, manual, service, captured, row, output = approved_handoff(
        root, source, mode, representation, fmt, stems)
    assert studio.dirty and studio.project_path is None
    path = studio.save_in_library()
    assert path.is_file() and not studio.dirty
    assert ManagedProjects(root).projects() == (('Scene', path),)
    saved = path.read_bytes()
    reopened = StudioController(private_root=root).open(path)
    assert reopened.plan() == manual and not reopened.dirty
    assert reopened.draft.source_text == source
    reopened.configure(title='Edited')
    assert reopened.dirty and path.read_bytes() == saved
    reopened.save()
    latest = StudioController(private_root=root).open(path)
    parser = parse_script if mode == 'script' else plan_narration
    expected = replace(parser(source, title='Edited', voice=VOICE, language=LANGUAGE),
                       output_format=fmt, export_stems=stems, disk_budget_bytes=8*MIB)
    assert latest.plan() == expected
    assert latest.draft.source_text == source and not latest.dirty
    assert original.read_bytes() == source.encode('utf-8')
    assert current_studio_result(service, captured, 0) == row
    assert not list(output.iterdir()) and not list(latest.output_dir.iterdir())


def saved_project(tmp_path):
    root = tmp_path / 'private'
    root.mkdir()
    studio, manual, service, captured, row, output = approved_handoff(
        root, 'Narrator: Hello.\n[pause 0.1]', 'script', 'typed', 'flac', False)
    return root, studio, studio.save_in_library(), manual


@pytest.mark.parametrize('field,value', [('source_sha256', '0'*64),
    ('reading_sha256', '0'*64), ('source_text', 'tampered'), ('version', 99)])
def test_managed_reopen_rejects_modified_draft(tmp_path, field, value):
    root, studio, path, manual = saved_project(tmp_path)
    payload = json.loads(path.read_text(encoding='utf-8'))
    payload['draft'][field] = value
    path.write_text(json.dumps(payload), encoding='utf-8')
    with pytest.raises(ValueError):
        StudioController(private_root=root).open(path)
    assert studio.plan() == manual


def test_stale_studio_cannot_overwrite_saved_edit(tmp_path):
    root, first, path, manual = saved_project(tmp_path)
    second = StudioController(private_root=root).open(path)
    second.configure(title='Second')
    second.save()
    committed = path.read_bytes()
    first.configure(title='Stale')
    with pytest.raises(ValueError, match='changed outside Audio Studio'):
        first.save()
    assert path.read_bytes() == committed
    assert StudioController(private_root=root).open(path).plan().title == 'Second'


def test_cancelled_managed_edit_does_not_replace_project(tmp_path):
    root, studio, path, manual = saved_project(tmp_path)
    committed = path.read_bytes()
    studio.configure(title='Cancelled')
    with pytest.raises(TimeoutError):
        studio.save(cancelled=lambda: True)
    assert path.read_bytes() == committed
    assert StudioController(private_root=root).open(path).plan() == manual


def test_foreign_managed_project_identity_rejected(tmp_path):
    root, studio, path, manual = saved_project(tmp_path)
    payload = json.loads(path.read_text(encoding='utf-8'))
    payload['project_id'] = '0'*32 if studio.project_id != '0'*32 else '1'*32
    path.write_text(json.dumps(payload), encoding='utf-8')
    with pytest.raises(ValueError, match='different managed project'):
        StudioController(private_root=root).open(path)
