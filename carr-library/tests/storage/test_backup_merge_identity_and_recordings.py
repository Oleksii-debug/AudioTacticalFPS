"""Verified snapshot merges for immutable import attempts and saved recordings.

PCM and receipts are synthetic. No device, inference, provider or installed
application is needed; all snapshots, merges and repeated restores are real.
"""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import subprocess

import pytest

from carr_library.application import LibraryApp
from carr_library import backup_merge as merge
from carr_library import backup_merge_history as history
from carr_library.audio import recording_backup
from carr_library.audio.recording import RecordingOptions, RecordingService
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.storage.revisions import Storage, Page, CURRENT_SCHEMA_VERSION
from .test_backup_merge import forks, tree_bytes, args, preview, apply
from .test_legacy_reading_backup import imported_history, canonical_session
from .test_recording_backup import retained


def snapshots(apps, tmp_path):
    folders, checksums = [], []
    for side, app in zip(('first', 'second'), apps):
        folder = tmp_path / (side + '-reviewed-backup')
        checksum = create_backup(app, folder)
        verify_backup(folder, checksum)
        folders.append(folder)
        checksums.append(checksum)
    return {'apps': apps, 'folders': folders, 'checksums': checksums,
            'destination': tmp_path / 'merged typed library'}


def repeat_restore(root, tmp_path):
    folder = tmp_path / 'merged-backup'
    checksum = create_backup(LibraryApp(root), folder)
    verify_backup(folder, checksum)
    return Path(restore_backup(folder, tmp_path / 'merged-restored', checksum))


def history_components(root, receipt):
    archive = root / history.DIRECTORY / receipt['history_sha256']
    manifest = json.loads((archive / 'manifest.json').read_bytes())
    assert manifest['inputs'] == receipt['input_manifest_sha256']
    assert manifest['review_sha256'] == receipt['review_sha256']
    assert manifest['decisions'] == receipt['decisions']
    return {(row['source'], row['label']): (archive / 'files' / row['sha256']).read_bytes()
            for row in manifest['entries'] if row['kind'] == 'component'}


@pytest.mark.parametrize(('second_request', 'second_attempt', 'blocked'), [
    ('c' * 32, 'd' * 32, True),
    ('e' * 32, 'd' * 32, False),
    ('c' * 32, 'e' * 32, False),
], ids=['same-request-and-attempt', 'distinct-request', 'distinct-attempt'])
def test_verified_import_attempt_identity_is_reviewed_before_publication(
        forks, tmp_path, second_request, second_attempt, blocked):
    expected = []
    for index, app in enumerate(forks['apps']):
        revision = ('a' if index == 0 else 'b') * 32
        with app.read(forks['workspace']) as db:
            edition, asset = db.execute('SELECT id,asset FROM catalog_edition').fetchone()
        with closing(Storage(app.root / 'library.sqlite', schema_version=CURRENT_SCHEMA_VERSION)) as db:
            db.publish_revision(forks['workspace'], edition, revision, asset,
                'synthetic-import-attempt', [Page('Exact source quotation. Точний текст.')])
        request, attempt = ('c' * 32, 'd' * 32) if index == 0 else (second_request, second_attempt)
        row = (revision, request, attempt, sha256(revision.encode()).hexdigest())
        with app.write(forks['workspace']) as db:
            db.execute('INSERT INTO import_publication VALUES(?,?,?,?)', row)
        expected.append(row)
    values = snapshots(forks['apps'], tmp_path)
    inputs = [*values['folders'], forks['original'].root, *(app.root for app in values['apps'])]
    before = [tree_bytes(path) for path in inputs]
    review = preview(values)
    assert not values['destination'].exists()
    assert bool(review['blockers']) is blocked
    if blocked:
        blocker, = review['blockers']
        assert blocker['kind'] == 'catalog'
        assert blocker['first_preview'] == dict(zip(('revision', 'request_id', 'attempt', 'sha256'), expected[0]))
        assert blocker['second_preview'] == dict(zip(('revision', 'request_id', 'attempt', 'sha256'), expected[1]))
        assert 'revision' in blocker['reason']
        for side in ('first', 'second'):
            with pytest.raises(ValueError, match='immutable identities'):
                apply(values, review, side)
            assert not values['destination'].exists()
    else:
        receipt = apply(values, review)
        assert receipt['verified'] and not receipt['execution_resumed'] and not receipt['credentials_copied']
        restored = repeat_restore(values['destination'], tmp_path)
        for root in (values['destination'], restored):
            app = LibraryApp(root)
            with app.read(forks['workspace']) as db:
                assert [tuple(row) for row in db.execute('SELECT * FROM import_publication ORDER BY revision')] == expected
                assert db.execute('PRAGMA foreign_key_check').fetchall() == []
                assert db.execute('SELECT count(*) FROM sealed WHERE revision IN (?,?)',
                    ('a' * 32, 'b' * 32)).fetchone()[0] == 2
    assert [tree_bytes(path) for path in inputs] == before


@pytest.mark.parametrize('side', ['first', 'second'])
def test_saved_reader_history_and_session_keep_existing_coupled_choice(
        imported_history, tmp_path, monkeypatch, side):
    from carr_library.reader.legacy_reading import (
        authorize_snapshot, decode_snapshot, snapshot_import_files, snapshot_session_files,
    )
    from carr_library.reader.narration import NarrationStore, revise
    original, workspace, _, snapshot, project, _ = imported_history
    path, _, _ = canonical_session(original, snapshot)
    relative = path.relative_to(original.root).as_posix()
    draft = revise(project, 'Saved recovery draft with its original source intact.')
    NarrationStore(original.root).save(draft, draft=True)
    base = tmp_path / 'reader-base-backup'
    base_hash = create_backup(original, base)
    apps, inventories = [], []
    for index, label in enumerate(('first', 'second')):
        app = LibraryApp(restore_backup(base, tmp_path / (label + '-reader-library'), base_hash))
        value = json.loads((app.root / relative).read_bytes())
        value.update(voice_id=label + '-saved-voice', cursor=4 + index, volume=71 - index,
                     rate=2 + index, audio_seconds=3.5 + index)
        value['document']['revision'] = 1 + index
        raw = (json.dumps(value, ensure_ascii=False, indent=2) + '\r\n').encode('utf-8')
        (app.root / relative).write_bytes(raw)
        authorize_snapshot(app, workspace, decode_snapshot(raw))
        inventories.append({**snapshot_import_files(app.root), **snapshot_session_files(app.root)})
        apps.append(app)
    values = snapshots(apps, tmp_path)
    inputs = [*values['folders'], original.root, base, *(app.root for app in apps)]
    before = [tree_bytes(path) for path in inputs]

    def forbidden(*args, **kwargs):
        pytest.fail('A saved reader merge must not launch synthesis or any external process.')
    monkeypatch.setattr(subprocess, 'Popen', forbidden)
    review = preview(values)
    assert review['blockers'] == []
    conflict, = review['conflicts']
    assert conflict['kind'] == 'component'
    assert conflict['label'] == 'narration-imports-and-speech-sessions'
    receipt = apply(values, review, side)
    assert receipt['verified'] and not receipt['execution_resumed'] and not receipt['credentials_copied']
    chosen, losing = (0, 1) if side == 'first' else (1, 0)
    lost_side = 'second' if side == 'first' else 'first'
    restored = repeat_restore(values['destination'], tmp_path)
    for root in (values['destination'], restored):
        assert {**snapshot_import_files(root), **snapshot_session_files(root)} == inventories[chosen]
        recovered = decode_snapshot((root / relative).read_bytes())
        expected = decode_snapshot(inventories[chosen][relative])
        assert recovered == expected and recovered.session == expected.session
        authorize_snapshot(LibraryApp(root), workspace, recovered)
        assert NarrationStore(root).load(project.id, draft=True)[0] == draft
        assert history_components(root, receipt) == {
            (lost_side, name): raw for name, raw in inventories[losing].items()}
        assert not (root / 'state/audio/engines.json').exists()
        assert tree_bytes(root / history.DIRECTORY) == tree_bytes(values['destination'] / history.DIRECTORY)
    assert [tree_bytes(path) for path in inputs] == before


@pytest.mark.parametrize('side', ['first', 'second'])
def test_completed_recording_pair_and_inert_originals_merge_and_restore_together(tmp_path, monkeypatch, side):
    apps, inventories = [], []
    for index, label in enumerate(('first', 'second')):
        app = LibraryApp(tmp_path / (label + '-library'))
        app.create_workspace(label + ' recording library')
        service, item = retained(app)
        wav = Path(item['path'])
        wav.write_bytes(wav.read_bytes()[:-4] + (b'\x02\x00\xfe\xff' if index == 0 else b'\x03\x00\xfd\xff'))
        metadata = json.loads(wav.with_suffix('.json').read_bytes())
        metadata['title'] = label + ' retained original'
        metadata['audio'] = service._audio(wav, RecordingOptions(max_seconds=1, sample_rate=24000), lambda: False)
        wav.with_suffix('.json').write_text(json.dumps(metadata, ensure_ascii=False), encoding='utf-8')
        retained(app, identity=('b' if index == 0 else 'c') * 32)
        if index == 0:
            (service.root / ('d' * 32 + '.wav')).write_bytes(b'Unverified final original')
            stage = service.root / '.pending-recording-abcdefgh'
            stage.mkdir()
            (stage / 'capture.wav').write_bytes(b'Unfinished original before WAV finalization')
        inventories.append({path.relative_to(app.root).as_posix(): path.read_bytes()
                            for path in recording_backup.state_paths(app.root)})
        apps.append(app)
    values = snapshots(apps, tmp_path)
    inputs = [*values['folders'], *(app.root for app in apps)]
    before = [tree_bytes(path) for path in inputs]

    def forbidden(*args, **kwargs):
        pytest.fail('A saved recording merge must not launch workers or activate microphones.')
    monkeypatch.setattr(RecordingService, '_runtime', forbidden)
    monkeypatch.setattr(RecordingService, 'devices', forbidden)
    monkeypatch.setattr(subprocess, 'Popen', forbidden)

    review = preview(values)
    assert review['blockers'] == []
    conflict, = review['conflicts']
    assert conflict['kind'] == 'component'
    assert not values['destination'].exists()
    with pytest.raises(ValueError, match='Choose explicitly'):
        merge.merge_backups(*args(values), review_sha256=review['review_sha256'], decisions={})
    assert not values['destination'].exists()
    receipt = apply(values, review, side)
    assert receipt['verified'] and not receipt['execution_resumed'] and not receipt['credentials_copied']
    chosen, losing = (0, 1) if side == 'first' else (1, 0)
    shared = {recording_backup.DIRECTORY + '/' + 'a' * 32 + suffix for suffix in ('.wav', '.json')}
    assert all(inventories[0][name] != inventories[1][name] for name in shared)
    expected = {**inventories[0], **inventories[1], **{name: inventories[chosen][name] for name in shared}}
    lost_side = 'second' if side == 'first' else 'first'
    expected_history = {(lost_side, name): inventories[losing][name] for name in shared}
    restored = repeat_restore(values['destination'], tmp_path)
    for root in (values['destination'], restored):
        assert {path.relative_to(root).as_posix(): path.read_bytes()
                for path in recording_backup.state_paths(root)} == expected
        assert history_components(root, receipt) == expected_history
        service = RecordingService(root)
        for identity in ('a', 'b', 'c'):
            item = service.get(identity * 32)
            assert Path(item['path']).read_bytes() == expected[recording_backup.DIRECTORY + '/' + identity * 32 + '.wav']
        assert service._devices == {} and service._engine_hash is None and service.ffmpeg is None
        assert tree_bytes(root / history.DIRECTORY) == tree_bytes(values['destination'] / history.DIRECTORY)
    assert [tree_bytes(path) for path in inputs] == before
