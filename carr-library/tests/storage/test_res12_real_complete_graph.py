"""Real LibraryApp complete graph across direct and protected restoration.

Synthetic PCM and an in-memory provider transport are used alongside unchanged
completed data from an actual supplied-ASR execution. No new neural inference
or ASR-quality acceptance is performed by this recovery test.
"""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant import AssistantService, Plan, Scope, Step
from carr_library.assistant.translation import TranslationService, language_approval
from carr_library.assistant.translation_structure import capture_library
from carr_library.audio import media_backup, media_conversion
from carr_library.audio.voice_profiles import VoiceProfileStore, ManagedVoiceEngine
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.providers import (BudgetLedger, ProfileStore, ProviderGateway,
                                    ProviderProfile, ProviderError, GOOGLE_TRANSLATION_ENDPOINT)
from carr_library.reader.narration import NarrationStore
from carr_library.reader.reading_state import ReadingState
from carr_library.sync.service import SyncService
from carr_library.transcription_backup import verify_saved_completion
from carr_library.transcription_state import read_definition
from carr_library.ui.audio_studio import StudioController
from tests.assistant.test_translation import Vault, Transport, SECRET, text_calls
from tests.assistant.test_translation_structure import submit
from tests.audio.test_res12_media_graph import fixture as media_fixture, JOB as MEDIA
from tests.audio.voice_profile_fixtures import prepared as voice_prepared, bound
from .test_backup_unified_audio import combined
from .test_transcription_backup import prepared as asr_prepared, artifacts, IDENTITY as ASR
from .actual_supplied_asr_fixture import install_completed_data, assert_completed_data

GRAPH_TABLES = ('workspace', 'revision', 'page', 'sealed', 'active', 'catalog_asset',
                'catalog_work', 'catalog_author', 'catalog_edition',
                'catalog_collection', 'catalog_membership', 'research_evidence')


def graph(database):
    with closing(sqlite3.connect(Path(database).as_uri() + '?mode=ro', uri=True)) as db:
        assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        return {name: sorted(db.execute('SELECT * FROM ' + name).fetchall(), key=repr)
                for name in GRAPH_TABLES}


def sidecar_hashes(folder, manifest):
    return {entry['path']: sha256((folder / entry['path']).read_bytes()).hexdigest()
            for entry in manifest['sidecars']}


@pytest.mark.parametrize('route', ['direct', 'protected'])
def test_all_typed_components_share_one_real_library_restore(combined, tmp_path, route):
    _check_complete_graph(combined, tmp_path, route)


def _check_complete_graph(combined, tmp_path, route, *, before_restore=None):
    app, studio_root, page, bookmark, reading, reading_draft = combined
    install_completed_data(app.root)
    workspace = page.location.workspace
    edition = page.location.edition
    topic = app.create_topic(workspace, 'Synthetic immutable research')
    hit, = app.search(workspace, 'Exact')
    app.save_hit(workspace, topic, hit.ref, hit.revision, 'Retained note')
    evidence = app.evidence(workspace, topic)[0]
    other = app.create_workspace('Duplicate source in another library')
    duplicate = app.add_text(other, 'Duplicate original', page.raw_text)
    assert duplicate['edition'] != edition
    app.archive_workspace(other)

    voice, original_voice, saved = voice_prepared(tmp_path)
    engine, base, _, _ = bound(voice, saved)
    assert voice.activation_path.exists()

    _, asr_job, asr_definition, asr_original, models = asr_prepared(tmp_path)
    result = artifacts(asr_job, asr_definition, models, complete=True, run_scoped=True)
    asr_expected = result['target'].read_bytes()

    media_source = tmp_path / 'media-fixture'
    _, media_definition = media_fixture(media_source, committed=2, acknowledged=1, status='running')
    shutil.move(str(media_source / media_backup.DIRECTORY), str(app.root / media_backup.DIRECTORY))

    original = tmp_path / 'Queued source.txt'
    raw = b'Unfinished unique queued source.'
    original.write_bytes(raw)
    batch = app.plan_import_batch(workspace, [original])
    assert batch['counts']['queued'] == 1

    output = tmp_path / 'approved-output'
    output.mkdir()
    assistant = AssistantService(app)
    identity = assistant.submit(Plan(Scope(workspace, output_root=output), (
        Step('library.search', {'query': 'Exact'}),
    )))
    assert assistant.run(identity).status == 'complete'
    record = assistant.store.load(identity)
    record['status'] = 'running'
    assistant.store.save(record)
    assistant.store.control(identity, 'pause')

    vault, transport = Vault(), Transport()
    profiles = ProfileStore(app.root / 'api-connections.json', vault)
    selected = profiles.save(ProviderProfile(
        'google-test', 'Synthetic NMT account', 'google-translation-v2',
        GOOGLE_TRANSLATION_ENDPOINT, 'nmt', ('translation',)), secret=SECRET)
    gateway = ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'),
                              vault=vault, transport=transport)
    translation = TranslationService(app.root, gateway=gateway, profiles=profiles)
    translation.refresh_languages(selected, approval=language_approval(selected))
    doc = capture_library(app, [{'workspace': workspace, 'edition': edition,
                                  'kind': 'document', 'first': 1, 'last': None}], markdown=True)
    completed = submit(translation, selected, doc)
    assert translation.resume(completed)['status'] == 'complete'
    queued = submit(translation, selected, doc)
    uncertain = submit(translation, selected, doc)
    transport.error = TimeoutError('synthetic provider timeout after dispatch')
    try:
        with pytest.raises(ProviderError, match='uncertain charge'):
            translation.resume(uncertain)
    finally:
        transport.error = None
    assert translation.jobs.load(uncertain)['status'] == 'attention'
    uncertain_rows = gateway.ledger.report(uncertain)
    assert len(uncertain_rows) == 1 and uncertain_rows[0]['state'] == 'uncertain'
    calls = len(text_calls(transport))
    reopened_translation = TranslationService(app.root, gateway=gateway, profiles=profiles)
    with pytest.raises(ProviderError, match='not retried'):
        reopened_translation.resume(uncertain)
    assert len(text_calls(transport)) == calls

    before = graph(app.database)
    with closing(sqlite3.connect(app.database.as_uri() + '?mode=ro', uri=True)) as db:
        source_asset = db.execute('SELECT asset FROM catalog_edition WHERE workspace=? AND id=?',
                                  (workspace, edition)).fetchone()
        duplicate_asset = db.execute('SELECT asset FROM catalog_edition WHERE workspace=? AND id=?',
                                     (other, duplicate['edition'])).fetchone()
        assert source_asset == duplicate_asset and source_asset is not None
    backup = tmp_path / 'complete-graph-backup'
    digest = create_backup(app, backup)
    verify_backup(backup, digest)
    manifest = json.loads((backup / 'manifest.json').read_text(encoding='utf-8'))
    expected = sidecar_hashes(backup / 'sidecars', manifest)
    assert len(expected) > 25
    assert expected == {entry['path']: entry['sha256'] for entry in manifest['sidecars']}
    assert expected == sidecar_hashes(app.root, manifest)
    originals = {p.name: sha256(p.read_bytes()).hexdigest()
                 for p in (backup / 'originals').iterdir()}
    target = tmp_path / 'new-library'
    if before_restore is not None:
        before_restore(backup, digest)
    if route == 'protected':
        sync = SyncService(app)
        password = 'Synthetic protected complete graph 2026 Ω'
        portable = tmp_path / 'protected-portable'
        receipt = sync.publish(portable, 'Complete graph', None, password)
        assert receipt['encrypted'] and sync.inspect(portable, receipt['token'], password)['verified']
        original.unlink()
        assert sync.restore(portable, receipt['token'], target, password)['verified']
        assert not list(sync.cache_root.glob('read-*'))
    else:
        original.unlink()
        restore_backup(backup, target, digest)
    asr_original.unlink()
    original_voice.unlink()
    recovered = LibraryApp(target)
    assert graph(recovered.database) == before
    assert sidecar_hashes(target, manifest) == expected
    assert sidecar_hashes(app.root, manifest) == expected
    assert all(sha256((target / 'originals' / name).read_bytes()).hexdigest() == value
               for name, value in originals.items())
    assert recovered.evidence(workspace, topic)[0].anchor == evidence.anchor
    assert recovered.evidence(workspace, topic)[0].note == 'Retained note'
    assert ReadingState(target).resume(workspace, edition) == page.location
    assert ReadingState(target).bookmarks(workspace, edition) == (bookmark,)
    assert NarrationStore(target).load(reading.id)[0] == reading
    assert NarrationStore(target).load(reading.id, draft=True)[0] == reading_draft
    studio = StudioController(private_root=target)
    studio.open(target / studio_root.relative_to(app.root) / 'studio/project.json')
    studio.recover()
    assert studio.output_dir == target / studio_root.relative_to(app.root) / 'audio'
    assert studio.script == 'A separate spoken reading copy.'

    restored_voice = VoiceProfileStore(target)
    assert restored_voice.snapshot().profile(saved['profile']['id']) == saved['profile']
    assert restored_voice._bindings() == {} and ManagedVoiceEngine(restored_voice, base).voices() == ()
    assert not restored_voice.activation_path.exists() and not engine.calls
    restored_asr = target / 'transcription-jobs' / ASR
    accepted = verify_saved_completion(restored_asr, read_definition(restored_asr))
    assert accepted['historical'] and accepted['runtime_current_verified'] is False
    assert (Path(accepted['results_root']) / accepted['outputs'][0]['path']).read_bytes() == asr_expected
    assert_completed_data(target)
    restored_media = target / media_backup.DIRECTORY / MEDIA
    media_backup.validate_state_tree(None, target)
    assert media_conversion.read_definition(restored_media) == media_definition
    assert [r['index'] for r in media_conversion.verified_results(restored_media, media_definition)] == [1, 2]
    assert not (restored_media / '.work-abcdefgh').exists()

    restored_assistant = AssistantService(recovered)
    assert restored_assistant.get(identity).status == 'attention'
    with pytest.raises(PermissionError, match='review and submit'):
        restored_assistant.resume(identity)
    assert not (target / 'api-connections.json').exists()
    assert not (target / 'api-operations.sqlite').exists()
    moved_translation = TranslationService(target)
    assert moved_translation.export(completed, tmp_path / 'offline-export')['status'] == 'complete'
    for moved_job in (queued, uncertain):
        with pytest.raises(PermissionError, match='moved/restored'):
            moved_translation.resume(moved_job)
    # TranslationService initializes a fresh local ledger on construction.
    # The restored backup had no ledger; the new ledger must remain empty.
    with closing(sqlite3.connect(target / 'api-operations.sqlite')) as restored_ledger:
        assert restored_ledger.execute('SELECT COUNT(*) FROM operation').fetchone() == (0,)
        assert restored_ledger.execute('SELECT COUNT(*) FROM approval').fetchone() == (0,)
    assert not (target / 'api-connections.json').exists()
    assert BudgetLedger(app.root / 'api-operations.sqlite').report(uncertain) == uncertain_rows
    assert len(text_calls(transport)) == calls

    rebound = recovered.import_batch(workspace, batch['batch_id'])
    retained = Path(rebound['rows'][0]['source'])
    assert retained.parent == recovered.assets_dir and retained.read_bytes() == raw
    imported = recovered.run_import_batch(workspace, batch['batch_id'])
    assert imported['state'] == 'complete' and imported['counts']['complete'] == 1
    assert len(recovered.search(workspace, 'Unfinished')) == 1
    reopened = LibraryApp(target)
    assert reopened.run_import_batch(workspace, batch['batch_id'])['counts']['complete'] == 1
    assert len(reopened.search(workspace, 'Unfinished')) == 1
    second = tmp_path / 'verified-rebackup'
    verify_backup(second, create_backup(reopened, second))
    assert sidecar_hashes(backup / 'sidecars', manifest) == expected
    actual_asr = assert_completed_data(reopened.root)
    print('RES12_ACTUAL_SUPPLIED_ASR_RECOVERY ' + json.dumps({
        'route': route, 'job_id': Path(actual_asr['job_root']).name,
        'completion_sha256': actual_asr['completion_sha256'],
        'inputs': actual_asr['input_count'], 'outputs': actual_asr['output_count'],
        'historical': True, 'new_asr_execution': False,
        'windows_asr_execution': 'NOT_RUN', 'ASR_quality': 'NOT_MEASURED'}, sort_keys=True))
