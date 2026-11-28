"""Actual V5 snapshot/live-graph guards for the index-only maintenance handoff."""
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import threading
from types import SimpleNamespace
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp, open_existing_library
from carr_library.backup_capacity import LARGE_SOURCE_PROFILE
from carr_library import library_backup as backup
from carr_library import legacy_transcription
from carr_library.extract.page_ocr import Config
from carr_library.ingest import worker
from carr_library.ingest.source_profiles import OriginalTextProfile, inspect_source
from carr_library.ingest.writer_guard import exclusive_writer
from carr_library.reader.appearance import (
    FILENAME as APPEARANCE, ReaderAppearancePreferences, save_appearance,
)
from carr_library.storage.revisions import Storage
from carr_library.ingest.restore import RestoreError
from tests.storage.backup_compat_fixture import released_v5_snapshot
from tests.storage.legacy_transcription_fixture import canonical_data


def bytes_map(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob('*') if path.is_file()}


def bundle(tmp_path, *, appearance=True, legacy=False):
    app = LibraryApp(tmp_path / 'seed-library')
    workspace = app.create_workspace('Preserved graph')
    imported = app.add_text(workspace, 'Exact source', 'Exact original — Київ.\fSecond original field.')
    assert imported['state'] == 'complete'
    if appearance:
        save_appearance(app.root, ReaderAppearancePreferences(zoom_percent=100), expected_token=None)
    assert app.close_search()
    seed = tmp_path / 'released-v5-seed'
    backup.create_backup(app, seed)
    seed_manifest = json.loads((seed / 'manifest.json').read_bytes())
    # The existing authoring helper changes only this completed backup copy;
    # normal passive restore supplies a genuine released-layout live fixture.
    released_v5_snapshot(seed, seed_manifest)
    seed_raw = (json.dumps(seed_manifest, ensure_ascii=False, sort_keys=True,
                           separators=(',', ':')) + '\n').encode('utf-8')
    (seed / 'manifest.json').write_bytes(seed_raw)
    seed_checksum = sha256(seed_raw).hexdigest()
    backup.verify_backup(seed, seed_checksum)
    root = backup.restore_backup(seed, tmp_path / 'library', seed_checksum)
    app = open_existing_library(root, _maintenance_schema=5)
    saved_legacy = canonical_data(app.root, complete=True) if legacy else None
    external = tmp_path / 'queued.txt'
    raw = b'Actual pending original; no parser is started.'
    external.write_bytes(raw)
    profile = OriginalTextProfile(len(raw), len(raw), 1)
    request = worker.prepare_request(app.root, workspace, external,
        dict(title='Queued', authors=[], language=None, edition=None, volume=None,
             collections=[], work_id=uuid4().hex, edition_id=uuid4().hex),
        Config(), expected_manifest=inspect_source(external, profile).manifest(),
        source_profile=profile)
    assert request['state'] == 'pending'
    snapshot = tmp_path / 'verified-v5'
    checksum = backup.create_backup(app, snapshot, capacity_profile=LARGE_SOURCE_PROFILE,
                                    source_schema_version=5)
    manifest = backup.verify_backup(snapshot, checksum)
    assert manifest['schema_version'] == 5 and manifest['version'] == 6
    original = app.assets_dir / manifest['assets'][0]['filename']
    return SimpleNamespace(app=app, workspace=workspace, snapshot=snapshot,
        checksum=checksum, manifest=manifest, original=original, external=external,
        request=request, legacy=saved_legacy)


def graph(item):
    return backup._preserved_source_graph(item.app, item.snapshot, item.checksum)


def no_launch(*args, **kwargs):
    raise AssertionError('A graph proof must not resume an importer or renderer.')


def same_size_write(path, raw):
    before = path.stat()
    assert len(raw) == before.st_size
    path.write_bytes(raw)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))


def test_real_v5_and_migrated_v6_graphs_match_same_verified_snapshot(tmp_path, monkeypatch):
    item = bundle(tmp_path)
    original_archive = bytes_map(item.snapshot)
    request = worker.load_request(item.app.root, item.request['request_id'])
    monkeypatch.setattr(worker, '_invoke', no_launch)
    with exclusive_writer(item.app.root), graph(item) as check:
        assert check() is True
        with closing(Storage(item.app.database, schema_version=6)) as current:
            current.check()
            assert current.db.execute('PRAGMA user_version').fetchone()[0] == 6
        assert check() is True
    assert bytes_map(item.snapshot) == original_archive
    assert worker.load_request(item.app.root, item.request['request_id']) == request
    assert not request.get('attempt') and request['state'] == 'pending'
    assert item.external.read_bytes() == b'Actual pending original; no parser is started.'


def test_entry_takes_file_owners_before_any_live_catalog_read(tmp_path, monkeypatch):
    item = bundle(tmp_path)
    actual = sqlite3.connect
    blocked, allowed = [], []
    def connect(database, *args, **kwargs):
        value = str(database)
        if value == str(item.app.database) or value.startswith(item.app.database.as_uri()):
            blocked.append(value)
            raise AssertionError('The migration owner must recover a hot catalog before graph SQL.')
        allowed.append(value)
        return actual(database, *args, **kwargs)
    with exclusive_writer(item.app.root):
        with monkeypatch.context() as patch:
            patch.setattr(sqlite3, 'connect', connect)
            context = graph(item)
            check = context.__enter__()
        try:
            assert not blocked
            assert check() is True
        finally:
            context.__exit__(None, None, None)


@pytest.mark.parametrize('target', ['catalog-original', 'pending-original', 'typed-sidecar', 'pending-record'])
def test_same_size_restored_mtime_changes_refuse_after_genuine_initial_check(tmp_path, target):
    item = bundle(tmp_path)
    archive_before = bytes_map(item.snapshot)
    catalog_before = item.app.database.read_bytes()
    with exclusive_writer(item.app.root), graph(item) as check:
        assert check() is True
        if target == 'catalog-original':
            same_size_write(item.original, b'X' * item.original.stat().st_size)
        elif target == 'pending-original':
            same_size_write(item.external, b'Y' * item.external.stat().st_size)
        elif target == 'typed-sidecar':
            path = item.app.root / APPEARANCE
            raw = path.read_bytes()
            assert raw.count(b'100') == 1
            same_size_write(path, raw.replace(b'100', b'125'))
        else:
            path = item.app.root / 'import-requests' / (item.request['request_id'] + '.json')
            raw = path.read_bytes()
            assert raw.count(b'Queued') == 1
            same_size_write(path, raw.replace(b'Queued', b'Edited'))
        with pytest.raises((RestoreError, ValueError, RuntimeError)):
            check()
    assert item.app.database.read_bytes() == catalog_before
    assert bytes_map(item.snapshot) == archive_before


@pytest.mark.parametrize('target', ['catalog-original', 'typed-sidecar', 'pending-record', 'pending-journal'])
def test_removed_live_payloads_are_not_accepted_as_optional_state(tmp_path, target):
    item = bundle(tmp_path)
    paths = {
        'catalog-original': item.original,
        'typed-sidecar': item.app.root / APPEARANCE,
        'pending-record': item.app.root / 'import-requests' / (item.request['request_id'] + '.json'),
        'pending-journal': item.app.root / 'imports.sqlite',
    }
    with exclusive_writer(item.app.root), graph(item) as check:
        assert check() is True
        paths[target].unlink()
        with pytest.raises((RestoreError, ValueError, OSError)):
            check()


def test_added_valid_sidecar_and_new_pending_request_are_both_refused(tmp_path):
    item = bundle(tmp_path, appearance=False)
    with exclusive_writer(item.app.root), graph(item) as check:
        assert check() is True
        path = item.app.root / APPEARANCE
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(dict(schema=1, preferences=dict(font=None, foreground=None,
            background=None, zoom_percent=125))).encode('utf-8')
        backup._SIMPLE_SIDECARS[APPEARANCE][1](raw)
        path.write_bytes(raw)
        with pytest.raises(RestoreError, match='sidecars'):
            check()
        path.unlink()
        assert check() is True
        # Directly authored interference represents a late callback, not an
        # attempt to borrow the held current import-admission lock.
        record = dict(item.request, request_id=uuid4().hex)
        pending = item.app.root / 'import-requests' / (record['request_id'] + '.json')
        pending.write_text(json.dumps(record), encoding='utf-8')
        with pytest.raises(RestoreError, match='pending records'):
            check()


@pytest.mark.parametrize('mode', ['DELETE', 'WAL'])
def test_committed_pending_journal_edits_are_compared_as_typed_logical_rows(tmp_path, mode):
    item = bundle(tmp_path)
    with exclusive_writer(item.app.root), graph(item) as check:
        assert check() is True
        journal = item.app.root / 'imports.sqlite'
        with closing(sqlite3.connect(journal)) as db:
            assert db.execute('PRAGMA journal_mode=' + mode).fetchone()[0].casefold() == mode.casefold()
            identifier, = db.execute('SELECT id FROM job WHERE state=?', ('complete',)).fetchone()
            db.execute('UPDATE job SET error=? WHERE id=?', ('Late changed error', identifier))
            db.commit()
        with pytest.raises(RestoreError, match='logical rows'):
            check()
    saved = item.snapshot / 'pending' / 'imports.sqlite'
    with closing(sqlite3.connect(saved)) as db:
        assert db.execute('SELECT error FROM job WHERE id=?', (identifier,)).fetchone()[0] is None


def test_existing_live_legacy_transcription_is_compared_through_its_real_archive_normalization(tmp_path):
    item = bundle(tmp_path, legacy=True)
    assert item.legacy.namespace.exists()
    assert not (item.app.root / legacy_transcription.DIRECTORY).exists()
    assert any(entry['path'].startswith(legacy_transcription.DIRECTORY + '/')
               for entry in item.manifest['sidecars'])
    before = bytes_map(item.snapshot)
    with exclusive_writer(item.app.root), graph(item) as check:
        assert check() is True
        same_size_write(item.legacy.source_path, b'Z' * len(item.legacy.raw))
        with pytest.raises((RestoreError, ValueError, RuntimeError)):
            check()
    assert bytes_map(item.snapshot) == before
    assert not (item.app.root / legacy_transcription.DIRECTORY).exists()


def test_changed_verified_archive_payload_and_added_original_are_refused(tmp_path):
    item = bundle(tmp_path)
    source_before = bytes_map(item.app.root)
    path = item.snapshot / 'originals' / item.manifest['assets'][0]['filename']
    with exclusive_writer(item.app.root), graph(item) as check:
        assert check() is True
        original = path.read_bytes()
        same_size_write(path, b'Q' * len(original))
        with pytest.raises(RestoreError, match='checksum'):
            check()
        path.write_bytes(original)
        assert check() is True
        (item.snapshot / 'originals' / 'unlisted.txt').write_bytes(b'Unexpected retained bytes.')
        with pytest.raises(RestoreError, match='inventory'):
            check()
    # Existing native guards may create only their known disposable lock leaves.
    for name, raw in source_before.items():
        assert (item.app.root / name).read_bytes() == raw


@pytest.mark.parametrize('failure', [RuntimeError, KeyboardInterrupt, SystemExit])
def test_native_owners_release_on_every_exception_and_retained_checker_expires(tmp_path, failure):
    item = bundle(tmp_path)
    with pytest.raises(failure, match='after genuine graph proof'):
        with exclusive_writer(item.app.root), graph(item) as check:
            assert check() is True
            raise failure('after genuine graph proof')
    with pytest.raises(RestoreError, match='native guards'):
        check()
    # Real reacquisition, not a mocked owner count, proves release on that path.
    with exclusive_writer(item.app.root), graph(item) as again:
        assert again() is True


def test_a_second_thread_cannot_use_the_captured_native_owner_check(tmp_path):
    item = bundle(tmp_path)
    observed = []
    with exclusive_writer(item.app.root), graph(item) as check:
        assert check() is True
        def attempt():
            with pytest.raises(RestoreError, match='native guards'):
                check()
            observed.append('refused')
        thread = threading.Thread(target=attempt)
        thread.start()
        thread.join(5)
        assert not thread.is_alive() and observed == ['refused']
        assert check() is True


def test_archive_sidecar_added_after_a_real_streamed_read_fails_the_final_namespace_sweep(tmp_path, monkeypatch):
    item = bundle(tmp_path)
    actual = backup.sha256_file
    added = []
    with exclusive_writer(item.app.root), graph(item) as check:
        assert check() is True
        def hashed(path, **options):
            result = actual(path, **options)
            if Path(path) == item.external and not added:
                extra = item.snapshot / 'sidecars' / 'unlisted-after-hash.bin'
                extra.write_bytes(b'Actual namespace change after the original file hash returned.')
                added.append(extra)
            return result
        monkeypatch.setattr(backup, 'sha256_file', hashed)
        with pytest.raises(RestoreError, match='unexpected file or directory in sidecar backup'):
            check()
        assert len(added) == 1 and added[0].is_file()
