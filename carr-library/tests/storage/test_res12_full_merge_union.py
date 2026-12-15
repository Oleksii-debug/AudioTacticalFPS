"""Independent two-input complete merge using passive typed producers.

No ASR, translation model, voice inference, remote service, or native UI claim.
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
from carr_library.application import LibraryApp
from carr_library.assistant import AssistantService, Plan, Scope, Step
from carr_library.assistant.translation import TranslationService, language_approval
from carr_library.assistant.translation_structure import capture_library
from carr_library.audio import media_backup, media_conversion
from carr_library.audio.voice_profiles import VoiceProfileStore, ManagedVoiceEngine
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.providers import BudgetLedger, ProfileStore, ProviderGateway, ProviderProfile, GOOGLE_TRANSLATION_ENDPOINT
from carr_library.transcription_backup import verify_saved_completion
from carr_library.transcription_state import read_definition
from tests.assistant.test_translation import Vault, Transport, SECRET, text_calls
from tests.assistant.test_translation_structure import submit
from tests.audio.test_res12_media_graph import fixture as media_fixture, JOB as MEDIA
from tests.audio.voice_profile_fixtures import prepared as voice_prepared, bound
from tests.storage.test_backup_unified_audio import combined
from tests.storage.test_backup_merge import tree_bytes
from tests.storage.test_transcription_backup import prepared as asr_prepared, artifacts, IDENTITY as ASR


def test_disjoint_catalog_and_jobs_join_one_complete_typed_graph(combined, tmp_path, monkeypatch):
    first, _, page, _, _, _ = combined
    original_first_hit, = first.search(page.location.workspace, 'Exact')
    voice, voice_original, saved = voice_prepared(tmp_path)
    engine, registry, _, _ = bound(voice, saved)
    _, asr_job, definition, asr_original, models = asr_prepared(tmp_path)
    output = artifacts(asr_job, definition, models, complete=True, run_scoped=True)
    expected_asr = output['target'].read_bytes()
    media_root = tmp_path / 'media-fixture'
    _, media_definition = media_fixture(media_root, committed=2, acknowledged=1, status='running')
    shutil.move(str(media_root / media_backup.DIRECTORY), str(first.root / media_backup.DIRECTORY))

    vault, transport = Vault(), Transport()
    profiles = ProfileStore(first.root / 'api-connections.json', vault)
    profile = profiles.save(ProviderProfile('fixture-google', 'Synthetic source fixture',
        'google-translation-v2', GOOGLE_TRANSLATION_ENDPOINT, 'nmt', ('translation',)), secret=SECRET)
    gateway = ProviderGateway(BudgetLedger(first.root / 'api-operations.sqlite'), vault=vault, transport=transport)
    translations = TranslationService(first.root, gateway=gateway, profiles=profiles)
    translations.refresh_languages(profile, approval=language_approval(profile))
    document = capture_library(first, [{'workspace': page.location.workspace, 'edition': page.location.edition,
        'kind': 'document', 'first': 1, 'last': None}], markdown=True)
    completed = submit(translations, profile, document)
    assert translations.resume(completed)['status'] == 'complete'
    queued_translation = submit(translations, profile, document)
    translation_calls = len(text_calls(transport))

    second = LibraryApp(tmp_path / 'independent-library')
    second_workspace = second.create_workspace('Independent second source')
    second.add_text(second_workspace, 'Independent edition', 'Independent exact quotation. Інше джерело.')
    topic = second.create_topic(second_workspace, 'Independent evidence')
    hit, = second.search(second_workspace, 'Independent')
    second.save_hit(second_workspace, topic, hit.ref, hit.revision, 'Keep this second source note')
    evidence = second.evidence(second_workspace, topic)[0]
    assistant_ids = []
    batches = []
    for index, (app, workspace) in enumerate(((first, page.location.workspace), (second, second_workspace))):
        approved = tmp_path / ('approved-output-' + str(index)); approved.mkdir()
        assistant = AssistantService(app)
        identity = assistant.submit(Plan(Scope(workspace, output_root=approved),
            (Step('library.search', {'query': 'Exact' if index == 0 else 'Independent'}),)))
        assert assistant.run(identity).status == 'complete'
        assistant_ids.append(identity)
        source = tmp_path / ('pending-original-' + str(index) + '.txt')
        source.write_text('Distinct preserved pending input ' + str(index))
        batch = app.plan_import_batch(workspace, [source])
        batches.append((workspace, batch['batch_id'], source.read_bytes(), source))

    snapshots, digests, manifests = [], [], []
    for index, app in enumerate((first, second)):
        snapshot = tmp_path / ('input-backup-' + str(index))
        digests.append(create_backup(app, snapshot))
        snapshots.append(snapshot)
        manifests.append(json.loads((snapshot / 'manifest.json').read_bytes()))
    expected_pages = set()
    for snapshot in snapshots:
        with closing(sqlite3.connect(snapshot / 'library.sqlite')) as db:
            expected_pages.update(db.execute('SELECT revision,ordinal,raw,digest FROM page').fetchall())
    expected = {}
    for manifest in manifests:
        for row in manifest['sidecars']:
            assert row['path'] not in expected or expected[row['path']] == row['sha256']
            expected[row['path']] = row['sha256']
    assert any(path.startswith('transcription-jobs/') for path in expected)
    assert any(path.startswith('audio-projects/') for path in expected)
    assert any(path.startswith('state/studio/voice-profiles/') for path in expected)
    assert any(path.startswith('state/translation/') for path in expected)
    assert any(path.startswith('media-conversion-jobs/') for path in expected)
    before = [tree_bytes(path) for path in snapshots]
    for _, _, _, source in batches:
        source.unlink()
    asr_original.unlink(); voice_original.unlink()
    live_before = [tree_bytes(app.root) for app in (first, second)]
    def forbidden(*args, **kwargs):
        pytest.fail('A complete snapshot merge must not launch workers or contact a provider.')
    monkeypatch.setattr(subprocess, 'Popen', forbidden)
    monkeypatch.setattr(transport, 'post', forbidden)
    monkeypatch.setattr(transport, 'get', forbidden)

    destination = tmp_path / 'complete-union'
    arguments = (snapshots[0], digests[0], snapshots[1], digests[1], destination)
    review = merge.preview_merge(*arguments)
    assert review['conflicts'] == review['blockers'] == []
    receipt = merge.merge_backups(*arguments, review_sha256=review['review_sha256'], decisions={})
    assert receipt['verified'] and not receipt['execution_resumed'] and not receipt['credentials_copied']
    for path, digest in expected.items():
        assert sha256((destination / path).read_bytes()).hexdigest() == digest
    recovered = LibraryApp(destination)
    assert recovered.evidence(second_workspace, topic)[0] == evidence
    first_hit, = recovered.search(page.location.workspace, 'Exact')
    assert (first_hit.revision, first_hit.quote, first_hit.citation) == (
        original_first_hit.revision, original_first_hit.quote, original_first_hit.citation)
    second_hit, = recovered.search(second_workspace, 'Independent')
    assert second_hit.revision == hit.revision and second_hit.quote == hit.quote
    with closing(sqlite3.connect(destination / 'library.sqlite')) as db:
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        assert db.execute('SELECT count(DISTINCT id) FROM page').fetchone()[0] == len(expected_pages)
        assert set(db.execute('SELECT revision,ordinal,raw,digest FROM page').fetchall()) == expected_pages

    restored_asr = destination / 'transcription-jobs' / ASR
    completion = verify_saved_completion(restored_asr, read_definition(restored_asr))
    assert completion['historical'] and completion['runtime_current_verified'] is False
    assert (Path(completion['results_root']) / completion['outputs'][0]['path']).read_bytes() == expected_asr
    restored_voice = VoiceProfileStore(destination)
    assert restored_voice.snapshot().profile(saved['profile']['id']) == saved['profile']
    assert restored_voice._bindings() == {} and ManagedVoiceEngine(restored_voice, registry).voices() == ()
    assert not restored_voice.activation_path.exists() and not engine.calls
    media = destination / media_backup.DIRECTORY / MEDIA
    assert media_conversion.read_definition(media) == media_definition
    assert [row['index'] for row in media_conversion.verified_results(media, media_definition)] == [1, 2]
    for identity in assistant_ids:
        with pytest.raises(PermissionError, match='review and submit'):
            AssistantService(recovered).resume(identity)
    assert not (destination / 'api-connections.json').exists()
    assert not (destination / 'api-operations.sqlite').exists()
    moved = TranslationService(destination)
    assert moved.export(completed, tmp_path / 'offline-translation')['status'] == 'complete'
    with pytest.raises(PermissionError, match='moved/restored'):
        moved.resume(queued_translation)
    with closing(sqlite3.connect(destination / 'api-operations.sqlite')) as db:
        assert db.execute('SELECT count(*) FROM operation').fetchone() == (0,)
        assert db.execute('SELECT count(*) FROM approval').fetchone() == (0,)
    for workspace, batch_id, raw, _ in batches:
        batch = recovered.import_batch(workspace, batch_id)
        assert batch['rows'][0]['state'] == 'queued'
        source = Path(batch['rows'][0]['source'])
        assert source.parent == recovered.assets_dir and source.read_bytes() == raw
    repeat = tmp_path / 'union-rebackup'
    repeated_digest = create_backup(recovered, repeat)
    verify_backup(repeat, repeated_digest)
    restored_again = restore_backup(repeat, tmp_path / 'union-restored-again', repeated_digest)
    assert {path: sha256((restored_again / path).read_bytes()).hexdigest() for path in expected} == expected
    assert [tree_bytes(path) for path in snapshots] == before
    assert [tree_bytes(app.root) for app in (first, second)] == live_before
    assert len(text_calls(transport)) == translation_calls
