"""Real current native ownership and research-profile complete snapshots."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from threading import Event
from uuid import uuid4

from filelock import FileLock, Timeout
import pytest

from carr_library.application import LibraryApp
from carr_library import pending_backup
from carr_library.backup_capacity import (
    LARGE_SOURCE_PROFILE, RESEARCH_LIBRARY_PROFILE, capacity, manifest_capacity,
    pending_capacity,
)
from carr_library.extract.page_ocr import Config
from carr_library.ingest import worker
from carr_library.ingest.batches import ImportBatchStore
from carr_library.ingest.pipeline import canonical
from carr_library.ingest.snapshot_guard import import_admission
from carr_library.ingest.source_profiles import OriginalTextProfile, inspect_source
from carr_library.ingest.writer_guard import exclusive_writer
from carr_library.library_backup import restore_backup, verify_backup
from carr_library.operations.models import ResourceStateError

MIB = 1024**2
GIB = 1024**3


def close(app):
    callback = getattr(app, 'close_search', None)
    if callback is not None:
        assert callback()


def prepared(tmp_path, count=1):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Research snapshot ownership')
    source = tmp_path / 'original.txt'
    source.write_bytes(b'\xef\xbb\xbfFirst exact field\r\n\f\fFinal original quote.\f')
    profile = OriginalTextProfile(4096, 1024, 4)
    manifest = inspect_source(source, profile).manifest()
    records = []
    for index in range(count):
        metadata = dict(title=f'Research book {index}', authors=[], language=None,
            edition=None, volume=None, collections=[], work_id=uuid4().hex,
            edition_id=uuid4().hex)
        records.append(worker.prepare_request(app.root, workspace, source, metadata,
            Config(), expected_manifest=manifest, source_profile=profile))
    return app, workspace, source, profile, records


def all_pending_bytes(root):
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for name in ('import-requests', 'import-batches')
            for p in (root / name).rglob('*.json')}


def run_other_thread(callback):
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(callback).result(timeout=10)


def test_old_capacity_dictionaries_remain_exact_and_new_profile_is_explicit():
    assert capacity() == dict(database=512*MIB, journal=512*MIB, assets=8*GIB,
        pending=8*GIB, manifest=8*MIB, asset_count=10000, checkpoints=100000)
    old = dict(database=64*GIB, journal=32*GIB, assets=128*GIB, pending=64*GIB,
        manifest=64*MIB, asset_count=100000, checkpoints=1048576)
    assert capacity(LARGE_SOURCE_PROFILE) == old
    research = dict(old, manifest=256*MIB, checkpoints=4_000_000,
                    jobs=100_000, pending_files=250_000)
    assert capacity(RESEARCH_LIBRARY_PROFILE) == research
    assert manifest_capacity(dict(version=6, capacity_profile=RESEARCH_LIBRARY_PROFILE)) == research
    assert pending_capacity(dict(version=4, capacity_profile=RESEARCH_LIBRARY_PROFILE)) == research
    assert research['checkpoints'] >= 50_000*40
    assert old['checkpoints'] < 50_000*40
    for invalid in ('research-library-v2', True, {}, '', ['research-library-v1']):
        with pytest.raises(ValueError):
            capacity(invalid)
    for decoder, version in ((manifest_capacity, 5), (pending_capacity, 3)):
        with pytest.raises(ValueError, match='legacy|Legacy'):
            decoder(dict(version=version, capacity_profile=RESEARCH_LIBRARY_PROFILE))
    changed = capacity(RESEARCH_LIBRARY_PROFILE)
    changed['jobs'] = 1
    assert capacity(RESEARCH_LIBRARY_PROFILE) == research


@pytest.mark.parametrize('owner', ['request', 'batch'])
def test_active_real_individual_owner_refuses_research_snapshot_without_revocation(tmp_path, owner):
    app, workspace, source, _, records = prepared(tmp_path)
    record = records[0]
    batch = app.plan_import_batch(workspace, [source])
    entered, release = Event(), Event()
    guard = (lambda: worker.request_lock(app.root, record['request_id'])) if owner == 'request' else (
        lambda: ImportBatchStore(app)._lock(batch['batch_id']))
    before = all_pending_bytes(app.root)

    def hold():
        with guard():
            entered.set()
            assert release.wait(30)

    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(hold)
            assert entered.wait(5)
            try:
                with pytest.raises(ValueError, match='running'):
                    app.backup(tmp_path / 'refused', capacity_profile=RESEARCH_LIBRARY_PROFILE)
                assert not (tmp_path / 'refused').exists()
                assert all_pending_bytes(app.root) == before
                with pytest.raises(ValueError, match='running'):
                    with guard():
                        pytest.fail('The original active owner was revoked.')
            finally:
                release.set()
            future.result(timeout=5)
        with guard():
            pass
    finally:
        release.set()
        close(app)


@pytest.mark.parametrize('action', ['prepared-request', 'new-batch'])
def test_snapshot_barrier_refuses_new_current_owners_before_any_saved_write(tmp_path, action):
    app, workspace, source, _, records = prepared(tmp_path)
    before = all_pending_bytes(app.root)
    selected_id = uuid4().hex

    def attempt():
        with pytest.raises(ValueError, match='already running'):
            if action == 'prepared-request':
                worker.prepare_request(app.root, workspace, source, records[0]['metadata'],
                    Config(), request_id=selected_id)
            else:
                app.plan_import_batch(workspace, [source])

    try:
        with exclusive_writer(app.root), pending_backup._pending_guards(
                app, lambda: False, limits=capacity(RESEARCH_LIBRARY_PROFILE)):
            run_other_thread(attempt)
            assert all_pending_bytes(app.root) == before
            assert not (app.root / 'import-requests' / (selected_id + '.json')).exists()
        if action == 'prepared-request':
            assert worker.prepare_request(app.root, workspace, source, records[0]['metadata'],
                Config(), request_id=selected_id)['request_id'] == selected_id
        else:
            assert app.plan_import_batch(workspace, [source])['rows']
    finally:
        close(app)


def test_short_admission_does_not_serialize_two_different_active_request_owners(tmp_path):
    app, _, _, _, records = prepared(tmp_path, 2)
    first, second = (row['request_id'] for row in records)
    try:
        with worker.request_lock(app.root, first):
            def second_owner():
                with worker.request_lock(app.root, second):
                    with pytest.raises(ValueError, match='running'):
                        with worker.request_lock(app.root, first):
                            pytest.fail('The first individual native guard was lost.')
                    return True
            assert run_other_thread(second_owner)
        assert all(worker.load_request(app.root, row['request_id']) == row for row in records)
    finally:
        close(app)


def test_research_snapshot_bounds_actual_simultaneous_native_locks_and_keeps_all_records(tmp_path, monkeypatch):
    app, _, _, _, records = prepared(tmp_path, 96)
    original_acquire, original_release = FileLock.acquire, FileLock.release
    live, observed, peaks = set(), set(), []

    def acquire(lock, *args, **kwargs):
        result = original_acquire(lock, *args, **kwargs)
        if lock.is_locked:
            live.add(id(lock))
            observed.add(Path(lock.lock_file).name)
            peaks.append(len(live))
        return result

    def release(lock, *args, **kwargs):
        try:
            return original_release(lock, *args, **kwargs)
        finally:
            if not lock.is_locked:
                live.discard(id(lock))

    before = all_pending_bytes(app.root)
    try:
        with exclusive_writer(app.root):
            with monkeypatch.context() as patch:
                patch.setattr(FileLock, 'acquire', acquire)
                patch.setattr(FileLock, 'release', release)
                with pending_backup._pending_guards(app, lambda: False,
                        limits=capacity(RESEARCH_LIBRARY_PROFILE)):
                    assert len(live) == 1  # actual common barrier only
                    for row in records:
                        # The private raw guard is idle; current public admission
                        # remains blocked by the retained common barrier.
                        with worker._request_file_lock(app.root, row['request_id']):
                            pass
                        with pytest.raises(ValueError, match='already running'):
                            with worker.request_lock(app.root, row['request_id']):
                                pytest.fail('Snapshot admitted a current request owner.')
                assert not live
        assert max(peaks) == 2
        assert {row['request_id'] + '.lock' for row in records} <= observed
        assert all_pending_bytes(app.root) == before
    finally:
        close(app)


@pytest.mark.parametrize('selected', [None, LARGE_SOURCE_PROFILE])
def test_existing_profiles_keep_every_actual_individual_lock_through_snapshot(tmp_path, selected):
    app, _, _, _, records = prepared(tmp_path, 3)
    try:
        with exclusive_writer(app.root), pending_backup._pending_guards(
                app, lambda: False, limits=capacity(selected)):
            for record in records:
                lock = app.root / 'import-requests' / (record['request_id'] + '.lock')
                with pytest.raises(Timeout):
                    with FileLock(lock, mode=0o600).acquire(timeout=0):
                        pytest.fail('An existing profile released its original individual guard.')
        for record in records:
            with worker.request_lock(app.root, record['request_id']):
                pass
    finally:
        close(app)


def test_barrier_refuses_an_actual_separate_process_and_releases_afterward(tmp_path):
    import carr_library
    app, _, _, _, _ = prepared(tmp_path)
    package = Path(carr_library.__file__).resolve().parent.parent
    roots = [str(package)]
    if (package.parent / 'bootstrap/vendor/cairn_extractors/hasher.py').is_file():
        roots.append(str(package.parent))
    code = (
        'import sys; sys.path[:0]=' + repr(roots) + '\n'
        'from carr_library.ingest.snapshot_guard import import_admission\n'
        'try:\n'
        ' with import_admission(sys.argv[1]): print("ADMITTED")\n'
        'except ValueError as exc:\n'
        ' assert "already running" in str(exc); print("BUSY")\n'
    )
    command = [sys.executable, '-I', '-B', '-c', code, str(app.root)]
    try:
        with import_admission(app.root):
            held = subprocess.run(command, capture_output=True, text=True, timeout=15, check=True)
            assert held.stdout.strip() == 'BUSY' and held.stderr == ''
        released = subprocess.run(command, capture_output=True, text=True, timeout=15, check=True)
        assert released.stdout.strip() == 'ADMITTED' and released.stderr == ''
    finally:
        close(app)


def test_barrier_current_thread_binding_and_hardlinked_leaf_refuse(tmp_path):
    app, _, _, _, _ = prepared(tmp_path)
    try:
        with import_admission(app.root) as check:
            def foreign_thread():
                with pytest.raises(ValueError, match='owner'):
                    check()
            run_other_thread(foreign_thread)
            check()
        leaf = app.root / '.import-admission.lock'
        if not leaf.exists():
            leaf.write_bytes(b'')
        alias = tmp_path / 'foreign-lock'
        os.link(leaf, alias)
        try:
            with pytest.raises((ValueError, ResourceStateError)):
                with import_admission(app.root):
                    pytest.fail('A linked barrier leaf was admitted.')
            assert alias.stat().st_nlink == 2
        finally:
            alias.unlink()
        with import_admission(app.root):
            pass
    finally:
        close(app)


def test_cancelled_real_idle_probe_releases_barrier_and_all_native_guards(tmp_path, monkeypatch):
    app, _, _, _, records = prepared(tmp_path, 4)
    original = worker._request_file_lock
    probes = []
    @contextmanager
    def observed(root, identity):
        with original(root, identity):
            yield
        probes.append(identity)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(worker, '_request_file_lock', observed)
            with exclusive_writer(app.root):
                with pytest.raises(InterruptedError, match='cancelled'):
                    with pending_backup._pending_guards(app, lambda: bool(probes),
                            limits=capacity(RESEARCH_LIBRARY_PROFILE)):
                        pytest.fail('A cancelled actual probe reached the snapshot.')
        assert len(probes) == 1
        for record in records:
            with worker.request_lock(app.root, record['request_id']):
                pass
        with import_admission(app.root):
            pass
    finally:
        close(app)


def test_research_real_complete_roundtrip_preserves_every_completed_job_and_original(tmp_path, monkeypatch):
    app, workspace, source, profile, records = prepared(tmp_path, 2)
    other = tmp_path / 'other-original.txt'
    other.write_bytes(b'Another exact asset\r\n\f\fFinal original quote.\f')
    metadata = dict(records[0]['metadata'], title='Another retained asset',
                    work_id=uuid4().hex, edition_id=uuid4().hex)
    records.append(worker.prepare_request(app.root, workspace, other, metadata, Config(),
        expected_manifest=inspect_source(other, profile).manifest(), source_profile=profile))
    originals = {row['request_id']: Path(row['source']).read_bytes() for row in records}
    restored = None
    try:
        outcomes = [app.resume_import(workspace, row['request_id'], timeout=60) for row in records]
        assert all(row['state'] == 'complete' and row['isolated'] for row in outcomes), outcomes
        with app.read(workspace) as db:
            expected_rows = [tuple(row) for row in db.execute(
                'SELECT revision,ordinal,raw,digest FROM page ORDER BY revision,ordinal')]
        assert len(expected_rows) == 12
        journal = app.root / 'imports.sqlite'
        import sqlite3
        with closing(sqlite3.connect(journal)) as db:
            expected_jobs = db.execute('SELECT id,state,count FROM job ORDER BY id').fetchall()
            expected_checkpoints = db.execute(
                'SELECT job,ordinal,payload,digest FROM checkpoint ORDER BY job,ordinal').fetchall()
        assert len(expected_jobs) == 3 and len(expected_checkpoints) == 12
        actual_source_check = pending_backup._source_checkpoints
        observed = []
        def checked(asset, original, jobs, db, cancelled):
            observed.append((asset['sha256'], tuple(jobs)))
            assert all(job['asset'] == asset['sha256'] for job in jobs.values())
            return actual_source_check(asset, original, jobs, db, cancelled)
        with monkeypatch.context() as patch:
            patch.setattr(pending_backup, '_source_checkpoints', checked)
            checksum = app.backup(tmp_path / 'archive', capacity_profile=RESEARCH_LIBRARY_PROFILE)
            verify_backup(tmp_path / 'archive', checksum)
        by_asset = {}
        for outcome in outcomes:
            by_asset.setdefault(outcome['asset'], set()).add(outcome['id'])
        assert len(by_asset) == 2 and observed
        assert all(set(ids) == by_asset[asset] for asset, ids in observed)
        assert {asset for asset, _ in observed} == set(by_asset)
        manifest = json.loads((tmp_path / 'archive' / 'manifest.json').read_bytes())
        assert manifest['version'] == 6 and manifest['capacity_profile'] == RESEARCH_LIBRARY_PROFILE
        assert manifest['pending']['version'] == 4
        assert manifest['pending']['capacity_profile'] == RESEARCH_LIBRARY_PROFILE
        assert len(manifest['pending']['sources']) == 3
        assert len((tmp_path / 'archive' / 'manifest.json').read_bytes()) <= capacity(RESEARCH_LIBRARY_PROFILE)['manifest']
        close(app)
        source.unlink()
        other.unlink()
        shutil.rmtree(app.root)
        def forbidden(*args, **kwargs):
            pytest.fail('Passive restore attempted to start a document worker.')
        with monkeypatch.context() as patch:
            patch.setattr(worker, '_invoke', forbidden)
            restored = LibraryApp(restore_backup(tmp_path / 'archive', tmp_path / 'restored', checksum))
        with restored.read(workspace) as db:
            assert [tuple(row) for row in db.execute(
                'SELECT revision,ordinal,raw,digest FROM page ORDER BY revision,ordinal')] == expected_rows
        with closing(sqlite3.connect(restored.root / 'imports.sqlite')) as db:
            assert db.execute('SELECT id,state,count FROM job ORDER BY id').fetchall() == expected_jobs
            assert db.execute('SELECT job,ordinal,payload,digest FROM checkpoint ORDER BY job,ordinal').fetchall() == expected_checkpoints
        for record in records:
            rebound = worker.load_request(restored.root, record['request_id'])
            assert rebound['source_profile'] == profile.to_dict() and rebound['state'] == 'complete'
            assert not any(key in rebound for key in ('attempt', 'publication_candidate', 'publication_watermark'))
            assert Path(rebound['source']).read_bytes() == originals[record['request_id']]
        result = restored.search_page(workspace, 'Final original quote.', limit=10)
        assert len(result.results) == 3 and all(hit.verified for hit in result.results)
        for hit in result.results:
            assert restored.copy(workspace, hit.ref, hit.revision, 'quote') == 'Final original quote.'
        assert restored.close_search()
        repeated = restored.backup(tmp_path / 'rebackup', capacity_profile=RESEARCH_LIBRARY_PROFILE)
        verify_backup(tmp_path / 'rebackup', repeated)
        assert (tmp_path / 'rebackup' / 'pending' / 'imports.sqlite').exists()
    finally:
        if restored is not None:
            close(restored)
        close(app)


@pytest.mark.parametrize('bound', ['jobs', 'checkpoints', 'pending_files'])
def test_selected_research_limits_gate_real_rows_and_files_before_publication(tmp_path, monkeypatch, bound):
    app, workspace, _, _, records = prepared(tmp_path, 2)
    try:
        for row in records:
            assert app.resume_import(workspace, row['request_id'], timeout=60)['state'] == 'complete'
        original_capacity = pending_backup.capacity
        def selected(value=None):
            result = original_capacity(value)
            if value == RESEARCH_LIBRARY_PROFILE:
                result[bound] = {'jobs': 1, 'checkpoints': 7, 'pending_files': 1}[bound]
            return result
        monkeypatch.setattr(pending_backup, 'capacity', selected)
        with pytest.raises(ValueError, match='budget|Too many'):
            app.backup(tmp_path / 'refused', capacity_profile=RESEARCH_LIBRARY_PROFILE)
        assert not (tmp_path / 'refused').exists()
        assert all(worker.load_request(app.root, row['request_id'])['state'] == 'complete' for row in records)
    finally:
        close(app)


@pytest.mark.parametrize('change', ['foreign-name', 'pending-name', 'legacy-envelope'])
def test_rehashed_research_archive_cannot_change_its_profile_contract(tmp_path, change):
    app, _, _, _, _ = prepared(tmp_path)
    try:
        archive = tmp_path / 'archive'
        app.backup(archive, capacity_profile=RESEARCH_LIBRARY_PROFILE)
        value = json.loads((archive / 'manifest.json').read_bytes())
        if change == 'foreign-name':
            value['capacity_profile'] = 'research-library-v2'
        elif change == 'pending-name':
            value['pending']['capacity_profile'] = LARGE_SOURCE_PROFILE
        else:
            value['version'] = 5
        raw = (canonical(value) + '\n').encode('utf-8')
        (archive / 'manifest.json').write_bytes(raw)
        with pytest.raises(ValueError):
            verify_backup(archive, sha256(raw).hexdigest())
        assert not (tmp_path / 'restored').exists()
    finally:
        close(app)
