"""Diverged complete snapshots retain explicit choices and both typed branches.

Reuses the existing passive Studio, ASR, media, voice and translation fixtures.
No model inference, vendor request, native UI or application-build claim.
"""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess

import pytest

from carr_library import backup_merge as merge
from carr_library import backup_merge_history as history
from carr_library.application import LibraryApp
from carr_library.assistant import AssistantService, Plan, Scope, Step
from carr_library.assistant.translation import TranslationService, language_approval
from carr_library.assistant.translation_structure import capture_library
from carr_library.audio import media_backup, media_conversion
from carr_library.audio.voice_profiles import ManagedVoiceEngine, VoiceProfileStore
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.providers import (BudgetLedger, ProfileStore, ProviderGateway,
                                    ProviderProfile, GOOGLE_TRANSLATION_ENDPOINT)
from carr_library.reader.narration import NarrationStore, new_project
from carr_library.reader.reading_desk import ReadingDesk
from carr_library.transcription_backup import verify_saved_completion
from carr_library.transcription_state import read_definition
from carr_library.ui.audio_studio import StudioController
from tests.assistant.test_translation import Vault, Transport, SECRET, text_calls
from tests.assistant.test_translation_structure import submit
from tests.audio.test_res12_media_graph import fixture as media_fixture, JOB as MEDIA
from tests.audio.voice_profile_fixtures import prepared as voice_prepared, bound
from .test_backup_unified_audio import combined
from .test_transcription_backup import prepared as asr_prepared, artifacts, IDENTITY as ASR


def _bytes(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob('*') if path.is_file()}


def _pages(database):
    with closing(sqlite3.connect(database)) as db:
        assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        # Local search rowids are deliberately absent from persisted identities.
        return set(db.execute('SELECT revision,ordinal,physical,raw,digest FROM page'))


@pytest.mark.parametrize('catalog_choice', ['first', 'second'])
def test_diverged_complete_forks_preserve_mixed_choices_exact_history_and_pending_union(
        combined, tmp_path, monkeypatch, catalog_choice):
    original, studio_root, page, _, _, _ = combined
    workspace = page.location.workspace
    topic = original.create_topic(workspace, 'Common immutable evidence')
    hit, = original.search(workspace, 'Exact')
    evidence_id = original.save_hit(workspace, topic, hit.ref, hit.revision, 'Common note')
    common_evidence, = original.evidence(workspace, topic)
    with original.read(workspace) as db:
        common_payload = tuple(db.execute('SELECT payload,checksum FROM research_evidence WHERE id=?',
                                          (evidence_id,)).fetchone())
    voice, voice_source, saved_voice = voice_prepared(tmp_path)
    voice_engine, voice_registry, _, _ = bound(voice, saved_voice)
    _, asr_job, asr_definition, asr_source, models = asr_prepared(tmp_path)
    asr = artifacts(asr_job, asr_definition, models, complete=True, run_scoped=True)
    expected_asr = asr['target'].read_bytes()
    media_root = tmp_path / 'media-fixture'
    _, media_definition = media_fixture(media_root, committed=2, acknowledged=1, status='running')
    shutil.move(str(media_root / media_backup.DIRECTORY), str(original.root / media_backup.DIRECTORY))

    vault, transport = Vault(), Transport()
    profiles = ProfileStore(original.root / 'api-connections.json', vault)
    profile = profiles.save(ProviderProfile('typed-fork-fixture', 'Synthetic source fixture',
        'google-translation-v2', GOOGLE_TRANSLATION_ENDPOINT, 'nmt', ('translation',)), secret=SECRET)
    gateway = ProviderGateway(BudgetLedger(original.root / 'api-operations.sqlite'),
                              vault=vault, transport=transport)
    translations = TranslationService(original.root, gateway=gateway, profiles=profiles)
    translations.refresh_languages(profile, approval=language_approval(profile))
    document = capture_library(original, [{'workspace': workspace, 'edition': page.location.edition,
        'kind': 'document', 'first': 1, 'last': None}], markdown=True)
    completed_translation = submit(translations, profile, document)
    assert translations.resume(completed_translation)['status'] == 'complete'
    queued_translation = submit(translations, profile, document)
    provider_calls = len(text_calls(transport))
    base = tmp_path / 'common-backup'
    base_sha = create_backup(original, base)
    studio_prefix = studio_root.relative_to(original.root).as_posix() + '/'
    studio_document = studio_prefix + 'studio/project.json'
    asr_source.unlink()
    voice_source.unlink()

    branches = []
    for side in ('first', 'second'):
        app = LibraryApp(restore_backup(base, tmp_path / (side + '-library'), base_sha))
        with app.evidence_transaction(workspace) as notes:
            notes.edit_note(topic, evidence_id, side + ' independently edited note Ω')
        token = side.capitalize() + 'ForkAnchor'
        added = app.add_text(workspace, side + ' independent source', token + ' unchanged source. Незмінний текст.')
        added_topic = app.create_topic(workspace, side + ' independent evidence')
        added_hit, = app.search(workspace, token)
        app.save_hit(workspace, added_topic, added_hit.ref, added_hit.revision, side + ' retained evidence')
        added_evidence, = app.evidence(workspace, added_topic)
        added_page = ReadingDesk(app, workspace, added['edition']).page(1)
        reading = new_project(added_page.raw_text, source_location=added_page.location)
        NarrationStore(app.root).save(reading)
        studio = StudioController(private_root=app.root).open(app.root / studio_document)
        studio.recover()
        studio.edit_script(side + ' independently edited spoken copy Ω')
        studio.save_recovery()
        queued_source = tmp_path / (side + '-queued-source.txt')
        queued_raw = (side + ' independently queued immutable source Ω').encode('utf-8')
        queued_source.write_bytes(queued_raw)
        batch = app.plan_import_batch(workspace, [queued_source])
        assert batch['counts']['queued'] == 1
        output = tmp_path / (side + '-approved-output')
        output.mkdir()
        assistant = AssistantService(app)
        assistant_id = assistant.submit(Plan(Scope(workspace, output_root=output),
            (Step('library.search', {'query': token}),)))
        assert assistant.run(assistant_id).status == 'complete'
        snapshot = tmp_path / (side + '-backup')
        digest = create_backup(app, snapshot)
        manifest = json.loads((snapshot / 'manifest.json').read_bytes())
        with app.read(workspace) as db:
            local_page_id, = db.execute('SELECT id FROM page WHERE revision=?',
                                        (added_hit.revision,)).fetchone()
        queued_source.unlink()
        branches.append(dict(side=side, app=app, snapshot=snapshot, sha=digest, manifest=manifest,
            added_topic=added_topic, evidence=added_evidence, hit=added_hit, token=token,
            page_id=local_page_id, reading=reading, batch=batch['batch_id'], queued_raw=queued_raw,
            assistant=assistant_id))
    # Natural divergent forks allocate the same local rowid for different new pages.
    assert branches[0]['page_id'] == branches[1]['page_id']
    assert branches[0]['hit'].revision != branches[1]['hit'].revision
    assert branches[0]['sha'] != branches[1]['sha']
    expected_pages = _pages(branches[0]['snapshot'] / 'library.sqlite') | _pages(
        branches[1]['snapshot'] / 'library.sqlite')
    original_before = _bytes(original.root)
    input_before = [_bytes(value['snapshot']) for value in branches]
    live_before = [_bytes(value['app'].root) for value in branches]

    def forbidden(*args, **kwargs):
        pytest.fail('A reviewed snapshot merge must not launch workers or request provider execution.')
    monkeypatch.setattr(subprocess, 'Popen', forbidden)
    monkeypatch.setattr(ProviderGateway, 'perform', forbidden)
    monkeypatch.setattr(voice_engine, 'synthesize', forbidden)
    destination = tmp_path / 'merged typed forks Ω'
    arguments = (branches[0]['snapshot'], branches[0]['sha'],
                 branches[1]['snapshot'], branches[1]['sha'], destination)
    review = merge.preview_merge(*arguments)
    assert review['blockers'] == []
    assert len(review['conflicts']) == 2
    note_conflict, = [row for row in review['conflicts'] if row['kind'] == 'catalog']
    component_conflict, = [row for row in review['conflicts'] if row['kind'] == 'component']
    assert note_conflict['label'].startswith('research_evidence:')
    assert component_conflict['label'] == studio_prefix.rstrip('/')
    studio_choice = 'second' if catalog_choice == 'first' else 'first'
    decisions = {note_conflict['id']: catalog_choice, component_conflict['id']: studio_choice}
    receipt = merge.merge_backups(*arguments, review_sha256=review['review_sha256'], decisions=decisions)
    assert receipt['verified'] and receipt['decisions'] == decisions
    assert not receipt['execution_resumed'] and not receipt['credentials_copied']

    expected = {}
    originals = {}
    for value in branches:
        for row in value['manifest']['sidecars']:
            if row['path'].startswith(studio_prefix) and value['side'] != studio_choice:
                continue
            previous = expected.setdefault(row['path'], row['sha256'])
            assert previous == row['sha256'], 'Unexpected conflict outside the explicitly chosen Studio group.'
        for path in (value['snapshot'] / 'originals').iterdir():
            raw = path.read_bytes()
            assert originals.setdefault(path.name, raw) == raw
    assert {name: sha256((destination / name).read_bytes()).hexdigest() for name in expected} == expected
    assert {name: (destination / 'originals' / name).read_bytes() for name in originals} == originals
    assert _pages(destination / 'library.sqlite') == expected_pages
    recovered = LibraryApp(destination)
    current, = recovered.evidence(workspace, topic)
    assert current.anchor == common_evidence.anchor
    assert current.note == catalog_choice + ' independently edited note Ω'
    studio = StudioController(private_root=destination).open(destination / studio_document)
    studio.recover()
    assert studio.script == studio_choice + ' independently edited spoken copy Ω'
    assert studio.output_dir == destination / studio_prefix / 'audio'
    for value in branches:
        assert recovered.evidence(workspace, value['added_topic']) == (value['evidence'],)
        found, = recovered.search(workspace, value['token'])
        assert (found.revision, found.quote, found.citation) == (
            value['hit'].revision, value['hit'].quote, value['hit'].citation)
        assert NarrationStore(destination).load(value['reading'].id)[0] == value['reading']
        batch = recovered.import_batch(workspace, value['batch'])
        assert batch['rows'][0]['state'] == 'queued'
        retained = Path(batch['rows'][0]['source'])
        assert retained.parent == recovered.assets_dir and retained.read_bytes() == value['queued_raw']
        with pytest.raises(PermissionError, match='review and submit'):
            AssistantService(recovered).resume(value['assistant'])

    archive = destination / history.DIRECTORY / receipt['history_sha256']
    archived = json.loads((archive / 'manifest.json').read_bytes())
    assert archived['inputs'] == [value['sha'] for value in branches]
    assert archived['review_sha256'] == review['review_sha256'] and archived['decisions'] == decisions
    losing_note, = [row for row in archived['entries'] if row['kind'] == 'catalog']
    retained_note = json.loads((archive / 'files' / losing_note['sha256']).read_bytes())
    assert retained_note['table'] == 'research_evidence' and retained_note['record']['id'] == evidence_id
    assert retained_note['record']['note'] == studio_choice + ' independently edited note Ω'
    assert (retained_note['record']['payload'], retained_note['record']['checksum']) == common_payload
    losing_studio = next(value for value in branches if value['side'] != studio_choice)
    losing_entries = {row['path']: row for row in losing_studio['manifest']['sidecars']
                      if row['path'].startswith(studio_prefix)}
    archived_components = {row['label']: row for row in archived['entries'] if row['kind'] == 'component'}
    assert set(archived_components) == set(losing_entries)
    for name, row in archived_components.items():
        assert row['source'] == losing_studio['side']
        assert row['sha256'] == losing_entries[name]['sha256']
        assert (archive / 'files' / row['sha256']).read_bytes() == (
            losing_studio['snapshot'] / 'sidecars' / name).read_bytes()
    for row in archived['entries']:
        raw = (archive / 'files' / row['sha256']).read_bytes()
        assert len(raw) == row['size_bytes'] and sha256(raw).hexdigest() == row['sha256']
        if row['kind'] == 'source-manifest':
            source = next(value for value in branches if value['side'] == row['source'])
            assert raw == (source['snapshot'] / 'manifest.json').read_bytes()

    restored_asr = destination / 'transcription-jobs' / ASR
    completion = verify_saved_completion(restored_asr, read_definition(restored_asr))
    assert completion['historical'] and completion['runtime_current_verified'] is False
    assert (Path(completion['results_root']) / completion['outputs'][0]['path']).read_bytes() == expected_asr
    restored_voice = VoiceProfileStore(destination)
    assert restored_voice.snapshot().profile(saved_voice['profile']['id']) == saved_voice['profile']
    assert restored_voice._bindings() == {} and ManagedVoiceEngine(restored_voice, voice_registry).voices() == ()
    assert not restored_voice.activation_path.exists() and voice_engine.calls == []
    media = destination / media_backup.DIRECTORY / MEDIA
    assert media_conversion.read_definition(media) == media_definition
    assert [row['index'] for row in media_conversion.verified_results(media, media_definition)] == [1, 2]
    assert not (destination / 'api-connections.json').exists()
    assert not (destination / 'api-operations.sqlite').exists()
    moved = TranslationService(destination)
    assert moved.export(completed_translation, tmp_path / 'offline-translated-export')['status'] == 'complete'
    with pytest.raises(PermissionError, match='moved/restored'):
        moved.resume(queued_translation)
    with closing(sqlite3.connect(destination / 'api-operations.sqlite')) as db:
        assert db.execute('SELECT count(*) FROM operation').fetchone() == (0,)
        assert db.execute('SELECT count(*) FROM approval').fetchone() == (0,)
    history_before = _bytes(destination / history.DIRECTORY)
    repeated = tmp_path / 'merged-rebackup'
    repeated_sha = create_backup(recovered, repeated)
    verify_backup(repeated, repeated_sha)
    reopened = restore_backup(repeated, tmp_path / 'merged-restored-again', repeated_sha)
    assert {name: sha256((reopened / name).read_bytes()).hexdigest() for name in expected} == expected
    assert _pages(reopened / 'library.sqlite') == expected_pages
    assert _bytes(reopened / history.DIRECTORY) == history_before
    assert _bytes(original.root) == original_before
    assert [_bytes(value['snapshot']) for value in branches] == input_before
    assert [_bytes(value['app'].root) for value in branches] == live_before
    assert len(text_calls(transport)) == provider_calls
