"""Genuine V5 backup capacity: real archives, pending resume and byte bounds.

The large-database case crosses the unchanged 512 MiB ordinary limit using a
real canonical SQLite catalog with freed pages, not substituted budget constants.
It qualifies file capacity and preservation, not a large source-parser workload.
"""
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.backup_capacity import LARGE_SOURCE_PROFILE, capacity
from carr_library.catalog.intake import MAX_BYTES, snapshot
from carr_library.extract.page_ocr import Config
from carr_library.ingest.worker import prepare_request, load_request, record_progress
from carr_library.ingest.writer_guard import writer_lease
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.pending_backup import validate_pending
from carr_library.research.academic_library import AcademicLibrary
from carr_library.security.schema_transition_snapshot import (
    SOURCE_FINGERPRINT, backup_profile_manifest)
from carr_library.storage.revisions import CURRENT_SCHEMA_VERSION, Storage, Page
from carr_library.storage.schema_identity import schema_fingerprint


def _hash(path):
    digest = sha256()
    with Path(path).open('rb') as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def _schema5(path):
    with closing(sqlite3.connect(Path(path).as_uri() + '?mode=ro', uri=True)) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 5
        assert schema_fingerprint(db) == SOURCE_FINGERPRINT
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'


def _manifest(folder):
    return json.loads((folder / 'manifest.json').read_bytes())


def _rewrite(folder, value):
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':')) + '\n').encode('utf-8')
    (folder / 'manifest.json').write_bytes(raw)
    return sha256(raw).hexdigest()


def _partial(tmp_path):
    app = LibraryApp(tmp_path / 'live-v5')
    workspace = app.create_workspace('Original pending import')
    source = tmp_path / 'source.txt'
    source.write_text('Exact first page.\fExact second page.\fExact last page.', encoding='utf-8')
    metadata = dict(title='Pending source', authors=['Original author'], language=None,
        edition=None, volume=None, collections=[], work_id=uuid4().hex, edition_id=uuid4().hex)
    planned = snapshot(source.parent, source.name).manifest()
    request = prepare_request(app.root, workspace, source, metadata, Config(),
                              expected_manifest=planned)
    calls = 0

    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 2

    initial = app._import_file(workspace, source, **metadata, cancelled=cancelled,
        _request_id=request['request_id'], _expected_manifest=planned)
    assert initial['state'] == 'cancelled' and initial['completed'] == 1
    record_progress(app.root, request['request_id'], state='cancelled', result=initial)
    return app, workspace, source, request, initial


def test_selected_capacity_roundtrip_keeps_genuine_v5_source_and_private_reference(tmp_path):
    assert CURRENT_SCHEMA_VERSION == 5
    app = LibraryApp(tmp_path / 'live-v5')
    workspace = app.create_workspace('Preserved library')
    app.add_text(workspace, 'Retained original', 'Exactneedle original source. Україна.')
    hit, = app.search(workspace, 'Exactneedle')
    with app.write(workspace) as db:
        reference = AcademicLibrary(db, workspace).create(title='Separate reference',
            edition_id=hit.edition_id, notes='Private note & {literal}')
    source_digest = _hash(app.database)
    folder = tmp_path / 'large-capacity-backup'
    with writer_lease(app.root) as owner:
        digest = create_backup(app, folder, capacity_profile=LARGE_SOURCE_PROFILE,
                               writer_owner=owner)
    manifest = _manifest(folder)
    assert manifest['version'] == 6 and manifest['capacity_profile'] == LARGE_SOURCE_PROFILE
    assert manifest['schema_version'] == 5 and manifest['schema_fingerprint'] == SOURCE_FINGERPRINT
    assert backup_profile_manifest(folder, digest, lambda: None,
        capacity_profile=LARGE_SOURCE_PROFILE) == verify_backup(folder, digest)
    restored = LibraryApp(restore_backup(folder, tmp_path / 'restored', digest))
    for path in (app.database, folder / 'library.sqlite', restored.database):
        _schema5(path)
    assert _hash(app.database) == source_digest
    with restored.read(workspace) as db:
        assert AcademicLibrary(db, workspace).get(reference.id) == reference
    restored_hit, = restored.search(workspace, 'Exactneedle')
    assert restored_hit.edition_id == hit.edition_id and restored_hit.revision == hit.revision
    assert restored.copy(workspace, restored_hit.ref, restored_hit.revision, 'quote') == 'Exactneedle'
    assert (restored.assets_dir / manifest['assets'][0]['filename']).read_text(
        encoding='utf-8') == 'Exactneedle original source. Україна.'


def test_default_limits_and_archive_shape_remain_ordinary_and_invalid_selection_is_early(tmp_path):
    app = LibraryApp(tmp_path / 'live-v5')
    app.create_workspace('Ordinary library')
    ordinary = tmp_path / 'ordinary'
    digest = create_backup(app, ordinary)
    value = _manifest(ordinary)
    assert value['version'] == 2 and 'capacity_profile' not in value
    assert backup_profile_manifest(ordinary, digest, lambda: None) == value
    assert capacity()['database'] == capacity()['journal'] == 512 * 1024**2
    assert capacity()['assets'] == capacity()['pending'] == 8 * 1024**3
    assert MAX_BYTES == 64 * 1024**2
    for profile in (True, {}, '', 'large-source-v2'):
        target = tmp_path / 'not-created'
        with pytest.raises(ValueError, match='explicit large-source-v1'):
            create_backup(app, target, capacity_profile=profile)
        assert not target.exists()
    empty = tmp_path / 'selected-empty'
    selected_digest = create_backup(app, empty, capacity_profile=LARGE_SOURCE_PROFILE)
    selected = verify_backup(empty, selected_digest)
    assert selected['pending'] is None and selected['sidecars'] == []
    assert (empty / 'sidecars').is_dir() and not (empty / 'pending').exists()


def test_actual_partial_import_in_large_capacity_archive_resumes_same_v5_job(tmp_path):
    app, workspace, source, request, initial = _partial(tmp_path)
    folder = tmp_path / 'backup'
    digest = create_backup(app, folder, capacity_profile=LARGE_SOURCE_PROFILE)
    pending = _manifest(folder)['pending']
    assert pending['version'] == 4 and pending['capacity_profile'] == LARGE_SOURCE_PROFILE
    assert pending['scan_pages'] == pending['source_profiles'] == []
    validate_pending(pending)
    verify_backup(folder, digest)
    original = source.read_bytes()
    source.unlink()
    restored = LibraryApp(restore_backup(folder, tmp_path / 'restored', digest))
    rebound = load_request(restored.root, request['request_id'])
    assert Path(rebound['source']).is_relative_to(restored.assets_dir)
    assert Path(rebound['source']).read_bytes() == original
    final = restored.resume_import(workspace, request['request_id'])
    assert final['state'] == 'complete' and final['verified'] is True
    assert final['id'] == initial['id'] and final['edition'] == initial['edition']
    assert len(restored.search(workspace, 'second')) == 1
    _schema5(restored.database)


def test_rehashed_profile_confusion_is_refused_before_restore(tmp_path):
    app, _, _, _, _ = _partial(tmp_path)
    folder = tmp_path / 'backup'
    create_backup(app, folder, capacity_profile=LARGE_SOURCE_PROFILE)
    original = _manifest(folder)
    for kind in ('legacy', 'unknown', 'pending', 'nested-large'):
        value = deepcopy(original)
        if kind == 'legacy':
            value['version'] = 5
        elif kind == 'unknown':
            value['capacity_profile'] = 'large-source-v2'
        elif kind == 'pending':
            value['pending']['capacity_profile'] = 'large-source-v2'
        else:
            value['version'] = 5
            value.pop('capacity_profile')
        checksum = _rewrite(folder, value)
        with pytest.raises(ValueError):
            verify_backup(folder, checksum)
        target = tmp_path / ('never-restored-' + kind)
        with pytest.raises(ValueError):
            restore_backup(folder, target, checksum)
        assert not target.exists()
    _schema5(app.database)


def test_capacity_does_not_admit_newer_source_formats_or_larger_originals(tmp_path):
    app, _, _, _, _ = _partial(tmp_path)
    folder = tmp_path / 'backup'
    create_backup(app, folder, capacity_profile=LARGE_SOURCE_PROFILE)
    original = _manifest(folder)['pending']
    for field in ('scan_pages', 'source_profiles'):
        value = deepcopy(original)
        value[field] = [{'unreviewed': 'newer source format'}]
        with pytest.raises(ValueError, match='newer pending import formats'):
            validate_pending(value)
    value = deepcopy(original)
    entry = next(item for item in value['files'] if item['filename'].startswith('originals/'))
    entry['size_bytes'] = MAX_BYTES + 1
    with pytest.raises(ValueError, match='file exceeds its byte budget'):
        validate_pending(value)


def test_online_snapshot_cancellation_and_selected_bound_leave_no_published_database(tmp_path):
    with closing(Storage(tmp_path / 'source.sqlite')) as source:
        source.publish_revision('w', 'e', 'r', 'a' * 64, '{}', (Page('Actual source ' * 100000),))
        calls = 0

        def cancelled():
            nonlocal calls
            calls += 1
            return calls >= 3

        with pytest.raises(InterruptedError):
            source.backup(tmp_path / 'cancelled.sqlite', cancelled=cancelled,
                          maximum_bytes=capacity(LARGE_SOURCE_PROFILE)['database'])
        assert calls >= 3 and not (tmp_path / 'cancelled.sqlite').exists()
        with pytest.raises(ValueError, match='byte budget'):
            source.backup(tmp_path / 'too-small.sqlite', maximum_bytes=1)
        assert not (tmp_path / 'too-small.sqlite').exists()
        source.check()


def test_actual_catalog_over_ordinary_file_limit_restores_under_selected_capacity(tmp_path):
    # Clean this >512 MiB resource within the test instead of retaining it with
    # pytest's per-suite temporary directories. Peak copies remain bounded.
    with TemporaryDirectory(prefix='actual-capacity-', dir=tmp_path) as scratch:
        root = Path(scratch)
        app = LibraryApp(root / 'live-v5')
        workspace = app.create_workspace('Large canonical file')
        with app.write(workspace) as db:
            reference = AcademicLibrary(db, workspace).create(
                title='Preserved small record in a large file', notes='Keep this private note')
        with closing(sqlite3.connect(app.database)) as db:
            db.execute('CREATE TABLE capacity_fixture(payload BLOB)')
            db.execute('INSERT INTO capacity_fixture VALUES(zeroblob(?))',
                       (capacity()['database'] + 4096,))
            db.commit()
            db.execute('DROP TABLE capacity_fixture')
            db.commit()
            assert db.execute('PRAGMA freelist_count').fetchone()[0] > 0
        assert capacity()['database'] < app.database.stat().st_size < 514 * 1024**2
        _schema5(app.database)
        before = _hash(app.database)
        with pytest.raises(ValueError, match='byte budget'):
            create_backup(app, root / 'ordinary-refused')
        assert not (root / 'ordinary-refused').exists()
        backup = root / 'selected-backup'
        digest = create_backup(app, backup, capacity_profile=LARGE_SOURCE_PROFILE)
        manifest = verify_backup(backup, digest)
        assert manifest['database']['size_bytes'] > capacity()['database']
        restored = LibraryApp(restore_backup(backup, root / 'restored', digest))
        _schema5(restored.database)
        assert _hash(app.database) == before
        assert _hash(restored.database) == manifest['database']['sha256']
        with restored.read(workspace) as db:
            assert AcademicLibrary(db, workspace).get(reference.id) == reference
