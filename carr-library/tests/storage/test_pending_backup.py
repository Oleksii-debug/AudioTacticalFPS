"""Real pending worker/journal recovery, plus untrusted-backup failure cases."""
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library import pending_backup
from carr_library.catalog.intake import snapshot
from carr_library.extract.page_ocr import Config
from carr_library.ingest.pipeline import canonical
from carr_library.ingest.worker import load_request, prepare_request, record_progress
from carr_library.ingest.writer_guard import exclusive_writer
from carr_library.pending_backup import snapshot_pending, restore_pending, validate_pending
from carr_library.storage.revisions import Storage, CURRENT_SCHEMA_VERSION


@pytest.fixture
def app(tmp_path):
    return LibraryApp(tmp_path / 'source-library')


def test_pending_scan_budget_counts_skipped_entries_across_roots(tmp_path, monkeypatch):
    reviews = tmp_path / 'import-requests' / 'reviews'
    batches = tmp_path / 'import-batches'
    reviews.mkdir(parents=True)
    batches.mkdir()
    (reviews / ('a' * 32 + '.tmp')).touch()
    (batches / ('b' * 32 + '.lock')).touch()
    monkeypatch.setattr(pending_backup, 'MAX_SCAN_ENTRIES', 2)
    with pytest.raises(ValueError, match='Too many pending import directory entries'):
        pending_backup._inventory(tmp_path)
    monkeypatch.setattr(pending_backup, 'MAX_SCAN_ENTRIES', 3)
    assert pending_backup._inventory(tmp_path) == {}


def test_pending_roots_checks_later_lookup_after_finding_journal(tmp_path, monkeypatch):
    (tmp_path / 'imports.sqlite').touch()
    denied = tmp_path / 'import-batches'
    original = Path.lstat

    def lookup(path, *args, **kwargs):
        if path == denied:
            raise PermissionError('denied pending batch directory')
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'lstat', lookup)
    with pytest.raises(PermissionError, match='pending batch directory'):
        pending_backup.pending_roots(tmp_path)


def test_pending_inventory_cancels_before_reading_transient_names(tmp_path):
    requests = tmp_path / 'import-requests'
    requests.mkdir()
    for index in range(4):
        (requests / (f'{index:032x}' + '.tmp')).touch()
    calls = iter((False, False, True))
    with pytest.raises(InterruptedError, match='cancelled'):
        pending_backup._inventory(tmp_path, cancelled=lambda: next(calls))


def _source(tmp_path, name='original.txt', text='Original first page.\fOriginal second page.\fOriginal third page.'):
    source = tmp_path / name
    source.write_text(text, encoding='utf-8')
    return source


def _snapshot(app, tmp_path, name='snapshot'):
    stage = tmp_path / name
    stage.mkdir()
    with exclusive_writer(app.root), closing(Storage(app.database, schema_version=CURRENT_SCHEMA_VERSION)) as storage:
        storage.backup(stage / 'library.sqlite')
        metadata = snapshot_pending(app, stage / 'pending')
    return stage, metadata


def _restore(backup, metadata, tmp_path, name='restored'):
    stage = tmp_path / (name + '-stage')
    stage.mkdir()
    shutil.copyfile(backup / 'library.sqlite', stage / 'library.sqlite')
    target = tmp_path / name
    result = restore_pending(backup / 'pending', stage, target, metadata)
    stage.rename(target)
    return LibraryApp(target), result


def _metadata():
    return dict(title='Pending quotation', authors=['Original author'], language=None,
                edition=None, volume=None, collections=[], work_id=uuid4().hex, edition_id=uuid4().hex)


def _partial(app, tmp_path):
    workspace = app.create_workspace('Pending library')
    source = _source(tmp_path)
    metadata = _metadata()
    planned = snapshot(source.parent, source.name).manifest()
    request = prepare_request(app.root, workspace, source, metadata, Config(), expected_manifest=planned)
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 2
    result = app._import_file(workspace, source, **metadata, cancelled=cancelled,
                              _request_id=request['request_id'], _expected_manifest=planned)
    assert result['state'] == 'cancelled' and result['completed'] == 1
    record_progress(app.root, request['request_id'], state='cancelled', result=result)
    return workspace, source, load_request(app.root, request['request_id']), result


def _rewrite_json(path, update):
    value = json.loads(path.read_bytes())
    update(value)
    path.write_text(canonical(value) + '\n', encoding='utf-8')


def _refresh_file(metadata, component, name):
    raw = (component / name).read_bytes()
    entry = next(item for item in metadata['files'] if item['filename'] == name)
    entry.update(sha256=sha256(raw).hexdigest(), size_bytes=len(raw))


def test_actual_partial_import_restores_original_and_resumes_same_job(app, tmp_path):
    workspace, source, request, initial = _partial(app, tmp_path)
    source.unlink()
    orphan = b'Unreferenced bytes must not enter the backup.'
    app.assets.retain(orphan, 'text/plain', sha256(orphan).hexdigest())
    backup, metadata = _snapshot(app, tmp_path)
    assert len(metadata['assets']) == 1
    assert metadata['assets'][0]['sha256'] == request['asset_sha256']
    before_journal = (backup / 'pending' / 'imports.sqlite').read_bytes()
    restored, report = _restore(backup, metadata, tmp_path)
    assert report['paths'] == ['imports.sqlite', 'import-requests']
    assert (restored.root / 'imports.sqlite').read_bytes() == before_journal
    after = load_request(restored.root, request['request_id'])
    expected = dict(request, data_dir=str(restored.root), source=str(restored.assets.resolve(request['asset_sha256'])))
    assert after == expected
    final = restored.resume_import(workspace, request['request_id'])
    assert final['state'] == 'complete' and final['verified'] is True
    assert final['id'] == initial['id'] and final['edition'] == initial['edition']
    with restored.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
        assert db.execute('SELECT count(*) FROM page').fetchone()[0] == 3
    assert len(restored.search(workspace, 'second')) == 1
    assert restored.resume_import(workspace, request['request_id'])['id'] == final['id']


def test_planned_batch_without_requests_captures_external_bytes_and_duplicates(app, tmp_path):
    workspace = app.create_workspace('Planned library')
    first = _source(tmp_path, 'a.txt', 'First retained planned source.')
    duplicate = _source(tmp_path, 'b.txt', first.read_text(encoding='utf-8'))
    second = _source(tmp_path, 'c.txt', 'Second retained planned source.')
    collection = app.create_collection(workspace, 'Planned sources')
    plan = app.plan_import_batch(workspace, [first, duplicate, second], collections=[collection])
    assert plan['counts']['queued'] == 2 and plan['counts']['duplicate'] == 1
    backup, metadata = _snapshot(app, tmp_path)
    assert len(metadata['assets']) == 2 and len(metadata['sources']) == 3
    for path in (first, duplicate, second):
        path.unlink()
    restored, _ = _restore(backup, metadata, tmp_path)
    rebound = restored.import_batch(workspace, plan['batch_id'])
    assert rebound['batch_id'] == plan['batch_id']
    for before, after in zip(plan['rows'], rebound['rows']):
        for key in before:
            if key not in ('source', 'duplicate_of'):
                assert after[key] == before[key]
        assert Path(after['source']).parent == restored.assets_dir
    completed = restored.run_import_batch(workspace, plan['batch_id'])
    assert completed['state'] == 'complete' and completed['counts']['complete'] == 2
    assert completed['counts']['duplicate'] == 1
    assert len(restored.browse(workspace, collection=collection)) == 2
    # A restored duplicate can be backed up again without losing its identity.
    _snapshot(restored, tmp_path, 'second-snapshot')


def test_prepared_request_and_running_batch_remain_bound_after_restore(app, tmp_path, monkeypatch):
    workspace = app.create_workspace('Prepared request')
    source = _source(tmp_path)
    planned = app.plan_import_batch(workspace, [source])
    class Crash(BaseException):
        pass
    def stop(*args, **kwargs):
        raise Crash()
    monkeypatch.setattr(app, 'resume_import', stop)
    with pytest.raises(Crash):
        app.run_import_batch(workspace, planned['batch_id'])
    backup, metadata = _snapshot(app, tmp_path)
    source.unlink()
    restored, _ = _restore(backup, metadata, tmp_path)
    final = restored.run_import_batch(workspace, planned['batch_id'])
    assert final['state'] == 'complete'
    row = final['rows'][0]
    request = load_request(restored.root, row['request_id'])
    assert row['source'] == request['source']
    assert row['work_id'] == planned['rows'][0]['work_id']
    assert row['edition_id'] == planned['rows'][0]['edition_id']
    assert request['expected_manifest'] == row['manifest']


@pytest.mark.parametrize('change', ['missing', 'changed', 'symlink', 'hardlink'])
def test_missing_or_replaced_planned_source_never_makes_complete_backup(app, tmp_path, change):
    workspace = app.create_workspace('Fail closed')
    source = _source(tmp_path)
    app.plan_import_batch(workspace, [source])
    if change == 'changed':
        source.write_text('Different source bytes.', encoding='utf-8')
    else:
        original = tmp_path / 'unselected.txt'
        source.rename(original)
        if change == 'symlink':
            source.symlink_to(original)
        elif change == 'hardlink':
            os.link(original, source)
    with pytest.raises(ValueError, match='missing|changed|links|regular'):
        _snapshot(app, tmp_path)


def test_empty_pending_component_and_no_unreferenced_retained_bytes(app, tmp_path):
    app.create_workspace('Empty queue')
    raw = b'An abandoned, unreferenced original.'
    app.assets.retain(raw, 'text/plain', sha256(raw).hexdigest())
    backup, metadata = _snapshot(app, tmp_path)
    assert metadata['files'] == metadata['assets'] == metadata['sources'] == []
    restored, report = _restore(backup, metadata, tmp_path)
    assert report == {'assets': [], 'paths': []}
    assert list(restored.assets_dir.iterdir()) == []


@pytest.mark.parametrize('kind', ['schema', 'checkpoint_hash', 'checkpoint_locator', 'checkpoint_text', 'job_identity', 'workspace', 'fake_complete'])
def test_journal_tampering_rejected_before_restore_publication(app, tmp_path, kind):
    workspace, source, request, result = _partial(app, tmp_path)
    backup, metadata = _snapshot(app, tmp_path)
    journal = backup / 'pending' / 'imports.sqlite'
    with closing(sqlite3.connect(journal)) as db, db:
        if kind == 'schema':
            db.execute('CREATE TRIGGER altered AFTER INSERT ON job BEGIN DELETE FROM checkpoint; END')
        elif kind == 'checkpoint_hash':
            db.execute("UPDATE checkpoint SET digest=?", ('0' * 64,))
        elif kind in ('checkpoint_locator', 'checkpoint_text'):
            raw = db.execute('SELECT payload FROM checkpoint').fetchone()[0]
            payload = json.loads(raw)
            if kind == 'checkpoint_locator':
                payload['physical_index'] = 1
            else:
                payload['raw_text'] = 'An invented quotation with a recomputed checkpoint checksum.'
            raw = canonical(payload)
            db.execute('UPDATE checkpoint SET payload=?,digest=?', (raw, sha256(raw.encode()).hexdigest()))
        elif kind == 'job_identity':
            db.execute('UPDATE job SET edition=?', ('unrelated-edition',))
        elif kind == 'workspace':
            db.execute('UPDATE job SET workspace=?', ('foreign-workspace',))
        else:
            db.execute("UPDATE job SET state='complete'")
    # Even recomputing a component checksum cannot bypass semantic validation.
    _refresh_file(metadata, backup / 'pending', 'imports.sqlite')
    with pytest.raises(ValueError):
        _restore(backup, metadata, tmp_path)
    assert not (tmp_path / 'restored').exists()


@pytest.mark.parametrize('kind', ['hash', 'size', 'traversal', 'extra', 'symlink', 'foreign_request', 'retarget'])
def test_component_tampering_and_source_retargeting_rejected(app, tmp_path, kind):
    _, _, request, _ = _partial(app, tmp_path)
    backup, metadata = _snapshot(app, tmp_path)
    component = backup / 'pending'
    asset_name = 'originals/' + metadata['assets'][0]['filename']
    request_name = 'import-requests/' + request['request_id'] + '.json'
    if kind == 'hash':
        path = component / asset_name
        raw = path.read_bytes()
        path.write_bytes(b'X' + raw[1:])
    elif kind == 'size':
        (component / asset_name).write_bytes(b'changed')
    elif kind == 'traversal':
        metadata['files'][0]['filename'] = '../library.sqlite'
    elif kind == 'extra':
        (component / 'unlisted').write_text('not allowed')
    elif kind == 'symlink':
        path = component / asset_name
        original = tmp_path / 'external-copy'
        path.rename(original)
        path.symlink_to(original)
    elif kind == 'foreign_request':
        _rewrite_json(component / request_name, lambda value: value.update(workspace='foreign-workspace'))
        _refresh_file(metadata, component, request_name)
    else:
        metadata['sources'][0]['source'] = str(tmp_path / 'unselected.txt')
    with pytest.raises(ValueError):
        _restore(backup, metadata, tmp_path)
    assert not (tmp_path / 'restored').exists()


def test_backup_never_follows_linked_journal_ancestor(app, tmp_path):
    _partial(app, tmp_path)
    directory = app.root / 'import-requests'
    moved = tmp_path / 'outside-requests'
    directory.rename(moved)
    if os.name == 'nt':
        subprocess.run(['cmd', '/c', 'mklink', '/J', str(directory), str(moved)],
                       check=True, capture_output=True)
    else:
        directory.symlink_to(moved, target_is_directory=True)
    with pytest.raises(ValueError, match='links'):
        _snapshot(app, tmp_path)


def test_cancelled_snapshot_and_restore_are_explicit(app, tmp_path):
    _partial(app, tmp_path)
    with pytest.raises(InterruptedError):
        snapshot_pending(app, tmp_path / 'cancelled', cancelled=lambda: True)
    assert not (tmp_path / 'cancelled').exists()
    backup, metadata = _snapshot(app, tmp_path)
    stage = tmp_path / 'restore-stage'
    stage.mkdir()
    shutil.copyfile(backup / 'library.sqlite', stage / 'library.sqlite')
    with pytest.raises(InterruptedError):
        restore_pending(backup / 'pending', stage, tmp_path / 'restored', metadata, cancelled=lambda: True)
    assert list(stage.iterdir()) == [stage / 'library.sqlite']


def test_noncanonical_and_duplicate_json_are_not_accepted(app, tmp_path):
    _, _, request, _ = _partial(app, tmp_path)
    path = app.root / 'import-requests' / (request['request_id'] + '.json')
    raw = path.read_text(encoding='utf-8')
    path.write_text(raw.replace('{', '{"version":1,', 1), encoding='utf-8')
    with pytest.raises(ValueError, match='Duplicate'):
        _snapshot(app, tmp_path)


def test_manifest_limits_and_exact_source_bindings(app, tmp_path):
    _partial(app, tmp_path)
    _, metadata = _snapshot(app, tmp_path)
    bad = deepcopy(metadata)
    bad['sources'].append(dict(bad['sources'][0]))
    with pytest.raises(ValueError, match='Duplicate'):
        validate_pending(bad)
    bad = deepcopy(metadata)
    bad['files'][0]['size_bytes'] = 9 * 1024**3
    with pytest.raises(ValueError, match='budget'):
        validate_pending(bad)


def test_journal_online_backup_includes_committed_wal(app, tmp_path):
    _partial(app, tmp_path)
    with closing(sqlite3.connect(app.root / 'imports.sqlite')) as writer, writer:
        assert writer.execute('PRAGMA journal_mode=WAL').fetchone()[0] == 'wal'
        writer.execute("UPDATE job SET error='committed_wal_evidence'")
        writer.commit()
        assert (app.root / 'imports.sqlite-wal').stat().st_size > 0
        backup, metadata = _snapshot(app, tmp_path)
    assert not any(item['filename'].endswith(('-wal', '-shm')) for item in metadata['files'])
    restored, _ = _restore(backup, metadata, tmp_path)
    with closing(sqlite3.connect(restored.root / 'imports.sqlite')) as journal, journal:
        assert journal.execute('SELECT error FROM job').fetchone()[0] == 'committed_wal_evidence'


def test_lost_parent_reply_backup_preserves_commit_but_discards_attempt_receipt(app, tmp_path):
    from carr_library.ingest.worker import run_request, _store

    workspace = app.create_workspace('Committed child')
    source = _source(tmp_path)
    result = run_request(app.root, workspace, source, _metadata(), Config())
    assert result['state'] == 'complete'
    request = load_request(app.root, result['request_id'])
    assert request['publication_candidate']['revision'] == result['id']
    request['state'] = 'running'
    request.pop('result')
    _store(app.root, result['request_id'], request)
    backup, metadata = _snapshot(app, tmp_path)
    source.unlink()
    restored, _ = _restore(backup, metadata, tmp_path)
    rebound = load_request(restored.root, result['request_id'])
    assert 'attempt' not in rebound and 'publication_candidate' not in rebound
    assert rebound['state'] == 'running'
    completed = restored.resume_import(workspace, result['request_id'])
    assert completed['state'] == 'complete' and completed['id'] == result['id']
    with restored.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
        assert db.execute('SELECT count(*) FROM page').fetchone()[0] == 3


@pytest.mark.parametrize('field', ('attempt', 'revision', 'sha256', 'completed', 'manifest'))
def test_malformed_publication_candidate_cannot_enter_backup(app, tmp_path, field):
    from carr_library.ingest.worker import run_request, _store

    workspace = app.create_workspace('Candidate validation')
    source = _source(tmp_path)
    result = run_request(app.root, workspace, source, _metadata(), Config())
    assert result['state'] == 'complete'
    request = load_request(app.root, result['request_id'])
    if field == 'manifest':
        request['publication_candidate'][field]['sha256'] = '0' * 64
    elif field == 'completed':
        request['publication_candidate'][field] = True
    elif field == 'attempt':
        request['publication_candidate'][field] = uuid4().hex
    else:
        request['publication_candidate'][field] = 'not-a-hash'
    _store(app.root, result['request_id'], request)
    with pytest.raises(ValueError, match='publication candidate|foreign source'):
        _snapshot(app, tmp_path)


@pytest.mark.parametrize('change', ['source', 'result', 'missing-source'])
def test_completed_docx_request_cannot_rebind_its_published_source(app, tmp_path, change):
    """A complete receipt must refer to the same original as its saved request."""
    from docx import Document
    from carr_library.ingest import worker
    from carr_library.library_backup import create_backup, restore_backup

    workspace = app.create_workspace('Complete request source binding')
    original = tmp_path / 'published.docx'
    document = Document()
    document.add_paragraph('Original authorized publication.')
    document.save(original)
    completed = app.import_file(workspace, original)
    assert completed['state'] == 'complete'
    request = load_request(app.root, completed['request_id'])
    assert 'job' not in request and 'expected_manifest' not in request
    original_digest = request['asset_sha256']
    retained = app.assets.resolve(original_digest)
    original_bytes = retained.read_bytes()
    # Old completed DOCX requests legitimately have neither a planned manifest
    # nor a journal job. Preserve their exact source and cached receipt.
    valid_backup = tmp_path / 'valid-backup'
    checksum = create_backup(app, valid_backup)
    restored = LibraryApp(restore_backup(valid_backup, tmp_path / 'valid-restore', checksum))
    restored_request = load_request(restored.root, request['request_id'])
    assert Path(restored_request['source']).read_bytes() == original_bytes
    assert restored.resume_import(workspace, request['request_id']) == completed

    replacement = tmp_path / 'different.docx'
    document = Document()
    document.add_paragraph('Different source must not back the completed publication.')
    document.save(replacement)
    changed_bytes = replacement.read_bytes()
    other_digest = sha256(changed_bytes).hexdigest()
    assert other_digest != original_digest
    app.assets.retain(changed_bytes,
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document', other_digest)
    if change == 'source':
        request['asset_sha256'] = other_digest
    elif change == 'result':
        request['result']['asset'] = other_digest
    else:
        del request['asset_sha256']
    worker._store(app.root, request['request_id'], request)

    destination = tmp_path / 'invalid-backup'
    with pytest.raises(ValueError, match='source|publication'):
        create_backup(app, destination)
    assert not destination.exists()
    assert retained.read_bytes() == original_bytes
    with app.read(workspace) as db:
        assert db.execute('SELECT asset FROM revision WHERE id=?',
                          (completed['id'],)).fetchone()[0] == original_digest


def test_pending_sidecar_rewrite_with_unchanged_timestamps_invalidates_snapshot(app, tmp_path, monkeypatch):
    from carr_library import pending_backup
    from carr_library.library_backup import create_backup
    _, _, request, _ = _partial(app, tmp_path)
    original = app.root / 'import-requests' / (request['request_id'] + '.json')
    before = original.read_bytes()
    assert b'Pending quotation' in before
    monkeypatch.setattr(pending_backup, '_stamp',
                        lambda info: (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size, 0, 0))
    write = pending_backup._write
    changed = False
    def mutate_after_copied_sidecar(path, raw, **kwargs):
        nonlocal changed
        result = write(path, raw, **kwargs)
        if not changed and path.parent.name == 'originals':
            original.write_bytes(before.replace(b'Pending quotation', b'Changed quotation'))
            changed = True
        return result
    monkeypatch.setattr(pending_backup, '_write', mutate_after_copied_sidecar)
    destination = tmp_path / 'racing-backup'
    with pytest.raises(ValueError, match='changed'):
        create_backup(app, destination)
    assert changed and len(original.read_bytes()) == len(before)
    assert original.read_bytes() != before and not destination.exists()


def _crash_import_journal(journal, mode):
    """A real child commits one marker, spills another transaction, then dies."""
    import sys
    from tempfile import TemporaryFile
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process

    child = r'''
import os
from pathlib import Path
import sqlite3
import sys

path, mode = Path(sys.argv[1]), sys.argv[2]
db = sqlite3.connect(path, isolation_level=None, timeout=5)
assert db.execute("PRAGMA journal_mode=" + mode).fetchone()[0] == mode.lower()
db.execute("PRAGMA synchronous=FULL")
db.execute("PRAGMA wal_autocheckpoint=0")
db.execute("PRAGMA cache_size=5")
db.execute("PRAGMA cache_spill=ON")
db.execute("UPDATE job SET error='committed_before_crash'")
db.execute("BEGIN IMMEDIATE")
db.execute("UPDATE job SET error='uncommitted_crash_marker'")
db.execute("UPDATE checkpoint SET payload=?", ("uncommitted-" * (256 * 1024),))
sidecar = Path(str(path) + ("-journal" if mode == "DELETE" else "-wal"))
assert sidecar.is_file() and sidecar.stat().st_size > 512
# Do not call Connection.close(), rollback(), or Python context-manager exit.
os._exit(73)
'''
    with TemporaryFile() as output, TemporaryFile() as errors:
        process = start_owned_process(
            [sys.executable, '-I', '-B', '-c', child, str(journal), mode],
            stdout=output, stderr=errors)
        try:
            result = process.wait(timeout=30)
        finally:
            stop_owned_process(process)
        errors.seek(0)
        assert result == 73, errors.read(8192).decode('utf-8', errors='replace')
    if mode == 'DELETE':
        # This is the observed failure, not a fabricated "-journal" filename.
        with closing(sqlite3.connect(journal.as_uri() + '?mode=ro', uri=True)) as readonly:
            with pytest.raises(sqlite3.OperationalError) as failure:
                readonly.execute('SELECT name FROM sqlite_master').fetchall()
        assert failure.value.sqlite_errorcode == sqlite3.SQLITE_READONLY_ROLLBACK
    else:
        assert Path(str(journal) + '-wal').stat().st_size > 512


def _journal_family_bytes(journal):
    return {path.name: path.read_bytes()
            for path in (journal, *(Path(str(journal) + suffix)
                         for suffix in ('-wal', '-shm', '-journal')))
            if path.exists()}


@pytest.mark.parametrize('mode', ['DELETE', 'WAL'], ids=['hot-rollback', 'dirty-wal'])
def test_complete_backup_recovers_only_committed_crashed_import_state(app, tmp_path, mode):
    from carr_library.library_backup import create_backup, restore_backup, verify_backup

    workspace, source, request, initial = _partial(app, tmp_path)
    journal = app.root / 'imports.sqlite'
    with closing(sqlite3.connect(journal)) as before:
        checkpoints = before.execute('SELECT * FROM checkpoint ORDER BY ordinal').fetchall()
    _crash_import_journal(journal, mode)

    destination = tmp_path / 'complete-crash-backup'
    checksum = create_backup(app, destination)
    manifest = verify_backup(destination, checksum)
    assert not any(item['filename'].endswith(('-wal', '-shm', '-journal'))
                   for item in manifest['pending']['files'])
    for path in (journal, destination / 'pending/imports.sqlite'):
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as checked:
            assert checked.execute('SELECT error FROM job').fetchall() == [('committed_before_crash',)]
            assert checked.execute('SELECT * FROM checkpoint ORDER BY ordinal').fetchall() == checkpoints
    expected_page = source.read_text(encoding='utf-8').split('\f')[1]
    source.unlink()
    restored = LibraryApp(restore_backup(destination, tmp_path / 'crash-restored', checksum))
    with closing(sqlite3.connect(restored.root / 'imports.sqlite')) as checked:
        assert checked.execute('SELECT error FROM job').fetchall() == [('committed_before_crash',)]
        assert checked.execute('SELECT * FROM checkpoint ORDER BY ordinal').fetchall() == checkpoints
    completed = restored.resume_import(workspace, request['request_id'])
    assert completed['state'] == 'complete' and completed['id'] == initial['id']
    assert restored.search(workspace, expected_page)[0].quote == expected_page


def test_archive_journal_verifier_does_not_recover_or_modify_hot_database(app, tmp_path):
    from carr_library import pending_backup

    _partial(app, tmp_path)
    journal = app.root / 'imports.sqlite'
    _crash_import_journal(journal, 'DELETE')
    archived = tmp_path / 'untrusted-archive'
    archived.mkdir()
    for name, raw in _journal_family_bytes(journal).items():
        (archived / name).write_bytes(raw)
    copy = archived / journal.name
    before = _journal_family_bytes(copy)
    with closing(pending_backup._catalog(app.database)) as catalog:
        with pytest.raises(sqlite3.OperationalError) as failure:
            pending_backup._journal(copy, catalog, lambda: False)
    assert failure.value.sqlite_errorcode == sqlite3.SQLITE_READONLY_ROLLBACK
    assert _journal_family_bytes(copy) == before


def test_live_journal_recovery_holds_actual_root_request_and_batch_guards(app, tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from filelock import FileLock, Timeout
    from carr_library import pending_backup
    from carr_library.ingest.worker import request_lock
    from carr_library.ingest.writer_guard import WriterBusy
    from carr_library.library_backup import create_backup

    workspace, source, request, _ = _partial(app, tmp_path)
    batch = app.plan_import_batch(workspace, [source])
    _crash_import_journal(app.root / 'imports.sqlite', 'DELETE')
    recover, observed = pending_backup._recover_live_journal, []

    def contend():
        with pytest.raises(WriterBusy):
            with exclusive_writer(app.root):
                pytest.fail('Recovery released the application writer.')
        with pytest.raises(ValueError, match='already running'):
            with request_lock(app.root, request['request_id']):
                pytest.fail('Recovery released the pending request guard.')
        lock = app.root / 'import-batches' / (batch['batch_id'] + '.lock')
        with pytest.raises(Timeout):
            with FileLock(lock).acquire(timeout=0):
                pytest.fail('Recovery released the pending batch guard.')

    def guarded(path, cancelled, *, limits):
        with ThreadPoolExecutor(max_workers=1) as executor:
            executor.submit(contend).result(timeout=5)
        observed.append(path)
        return recover(path, cancelled, limits=limits)

    monkeypatch.setattr(pending_backup, '_recover_live_journal', guarded)
    create_backup(app, tmp_path / 'guarded-crash-backup')
    assert observed == [app.root / 'imports.sqlite']


@pytest.mark.parametrize('phase', ['before', 'after'])
def test_live_recovery_cancellation_never_publishes_a_partial_backup(app, tmp_path, monkeypatch, phase):
    from threading import Event
    from carr_library import pending_backup
    from carr_library.library_backup import create_backup

    _partial(app, tmp_path)
    journal = app.root / 'imports.sqlite'
    _crash_import_journal(journal, 'DELETE')
    before = _journal_family_bytes(journal)
    stopped = Event()
    recover = pending_backup._recover_live_journal

    def cancel_at_recovery(path, cancelled, *, limits):
        if phase == 'before':
            stopped.set()
        result = recover(path, cancelled, limits=limits)
        stopped.set()
        return result

    monkeypatch.setattr(pending_backup, '_recover_live_journal', cancel_at_recovery)
    destination = tmp_path / 'cancelled-crash-backup'
    with pytest.raises(InterruptedError):
        create_backup(app, destination, cancelled=stopped.is_set)
    assert not destination.exists()
    if phase == 'before':
        assert _journal_family_bytes(journal) == before
    else:
        with closing(sqlite3.connect(journal.as_uri() + '?mode=ro', uri=True)) as checked:
            assert checked.execute('SELECT error FROM job').fetchall() == [('committed_before_crash',)]
            assert checked.execute('SELECT count(*) FROM checkpoint').fetchone()[0] == 1


def test_live_recovery_admits_selected_journal_byte_limit_before_writable_open(app, tmp_path, monkeypatch):
    from carr_library import pending_backup
    from carr_library.library_backup import create_backup

    _partial(app, tmp_path)
    journal = app.root / 'imports.sqlite'
    _crash_import_journal(journal, 'DELETE')
    before = _journal_family_bytes(journal)
    limits = pending_backup.capacity()
    limits['journal'] = journal.stat().st_size - 1
    monkeypatch.setattr(pending_backup, 'capacity', lambda value=None: dict(limits))
    destination = tmp_path / 'oversized-crash-backup'
    with pytest.raises(ValueError, match='byte budget'):
        create_backup(app, destination)
    assert not destination.exists()
    assert _journal_family_bytes(journal) == before


def test_live_recovery_does_not_admit_an_unknown_committed_schema(app, tmp_path):
    from carr_library.library_backup import create_backup

    _partial(app, tmp_path)
    journal = app.root / 'imports.sqlite'
    with closing(sqlite3.connect(journal)) as altered:
        altered.execute('CREATE TABLE foreign_state(value TEXT)')
        altered.commit()
    _crash_import_journal(journal, 'DELETE')
    destination = tmp_path / 'foreign-schema-backup'
    with pytest.raises(ValueError, match='unsupported schema'):
        create_backup(app, destination)
    assert not destination.exists()
    with closing(sqlite3.connect(journal.as_uri() + '?mode=ro', uri=True)) as checked:
        assert checked.execute("SELECT name FROM sqlite_master WHERE name='foreign_state'").fetchone()
        assert checked.execute('SELECT error FROM job').fetchall() == [('committed_before_crash',)]



@pytest.mark.parametrize('record_kind', ['request', 'batch'])
def test_read_only_pending_verifier_rebinds_exact_record_after_initial_hash(app, tmp_path, monkeypatch, record_kind):
    if record_kind == 'request':
        _, _, request, _ = _partial(app, tmp_path)
        name = 'import-requests/' + request['request_id'] + '.json'
    else:
        workspace = app.create_workspace('Manifest binding')
        planned = app.plan_import_batch(workspace, [_source(tmp_path)])
        name = 'import-batches/' + planned['batch_id'] + '.json'
    backup, metadata = _snapshot(app, tmp_path)
    component = backup / 'pending'
    path = component / name
    original = path.read_bytes()
    value = json.loads(original)
    if record_kind == 'request':
        value['metadata']['title'] = 'X' * len(value['metadata']['title'])
    else:
        value['rows'][0]['title'] = 'X' * len(value['rows'][0]['title'])
    replacement = (canonical(value) + '\n').encode('utf-8')
    assert replacement != original and len(replacement) == len(original)
    # Model a filesystem on which creation time, size and restored mtime
    # cannot identify an in-place write between distinct verified reads.
    frozen_inventory = pending_backup._component_inventory(component)
    validate = pending_backup._validated_contents
    changed = []
    def substitute(*args, **kwargs):
        path.write_bytes(replacement)
        changed.append(True)
        return validate(*args, **kwargs)
    monkeypatch.setattr(pending_backup, '_component_inventory', lambda *a, **k: frozen_inventory)
    monkeypatch.setattr(pending_backup, '_validated_contents', substitute)
    stage = tmp_path / 'verify-stage'
    stage.mkdir()
    shutil.copyfile(backup / 'library.sqlite', stage / 'library.sqlite')
    with pytest.raises(ValueError, match='record checksum mismatch'):
        pending_backup.verify_pending(component, stage, metadata)
    assert changed == [True] and path.read_bytes() == replacement
    assert {item.name for item in stage.iterdir()} == {'library.sqlite'}


@pytest.mark.parametrize('kind', ['stop', 'disk', 'digest', 'success'])
@pytest.mark.parametrize('cleanup_fails', [True, False])
def test_pending_verify_preserves_primary_on_cleanup_failure(app, tmp_path, monkeypatch, kind, cleanup_fails):
    import errno

    _partial(app, tmp_path)
    backup, metadata = _snapshot(app, tmp_path)
    component = backup / 'pending'
    stage = tmp_path / 'verify-cleanup-stage'
    stage.mkdir()
    shutil.copyfile(backup / 'library.sqlite', stage / 'library.sqlite')
    expected_bytes = {entry['filename']: (component / entry['filename']).read_bytes()
                      for entry in metadata['files']}
    verified = stage / '.pending-import-verify'
    primary = {'stop': InterruptedError('Controlled verification Stop'),
               'disk': OSError(errno.ENOSPC, 'Controlled disk-full'),
               'digest': ValueError('Controlled verification digest failure'),
               'success': None}[kind]
    cleanup = PermissionError(errno.EACCES, 'Controlled cleanup denial')
    original_validate = pending_backup._validated_contents
    original_remove = shutil.rmtree
    calls = []

    def validate(*args, **kwargs):
        result = original_validate(*args, **kwargs)
        assert (verified / 'imports.sqlite').is_file()
        if primary is not None:
            raise primary
        return result

    def remove(path, *args, **kwargs):
        if Path(path) != verified:
            return original_remove(path, *args, **kwargs)
        calls.append(Path(path))
        if cleanup_fails:
            raise cleanup
        return original_remove(path, *args, **kwargs)

    monkeypatch.setattr(pending_backup, '_validated_contents', validate)
    monkeypatch.setattr(shutil, 'rmtree', remove)
    expected = primary if primary is not None else cleanup if cleanup_fails else None
    if expected is None:
        pending_backup.verify_pending(component, stage, metadata)
    else:
        with pytest.raises(type(expected)) as caught:
            pending_backup.verify_pending(component, stage, metadata)
        assert caught.value is expected
        if primary is not None and cleanup_fails:
            assert any('Pending verification stage' in note and f'errno={errno.EACCES}' in note
                       for note in primary.__notes__)
    assert calls == [verified]
    assert verified.exists() == cleanup_fails
    assert {name: (component / name).read_bytes() for name in expected_bytes} == expected_bytes
    assert (stage / 'library.sqlite').read_bytes() == (backup / 'library.sqlite').read_bytes()


@pytest.mark.parametrize('kind', ['sqlite', 'io'])
def test_res12_pending_journal_adopts_before_progress_setup(app, tmp_path, monkeypatch, kind):
    _partial(app, tmp_path)
    live = app.root / 'imports.sqlite'
    real_connect = sqlite3.connect
    error = (sqlite3.OperationalError('Controlled progress-handler failure') if kind == 'sqlite'
             else OSError('Controlled progress-handler failure'))
    opened = []

    class TrackingConnection(sqlite3.Connection):
        close_calls = 0

        def set_progress_handler(self, *args):
            raise error

        def close(self):
            self.close_calls += 1
            super().close()

    def connect(database, *args, **kwargs):
        assert database == live.as_uri() + '?mode=ro'
        connection = real_connect(database, *args, factory=TrackingConnection, **kwargs)
        opened.append(connection)
        return connection

    with closing(pending_backup._catalog(app.database)) as catalog:
        with monkeypatch.context() as patch:
            patch.setattr(sqlite3, 'connect', connect)
            try:
                with pytest.raises(type(error)) as caught:
                    pending_backup._journal(live, catalog, lambda: False)
                assert caught.value is error
                assert len(opened) == 1
                assert opened[0].close_calls == 1
                with pytest.raises(sqlite3.ProgrammingError):
                    opened[0].execute('SELECT 1')
            finally:
                for connection in opened:
                    if connection.close_calls == 0:
                        connection.close()


@pytest.mark.parametrize('point', ['execute', 'fetchone'])
def test_res12_pending_snapshot_adopts_before_page_size(app, tmp_path, monkeypatch, point):
    _partial(app, tmp_path)
    live = app.root / 'imports.sqlite'
    original = pending_backup._journal
    opened = []
    error = sqlite3.OperationalError('Controlled page-size probe failure')

    class FailingCursor:
        def fetchone(self):
            raise error

    class TrackingConnection:
        def __init__(self, connection):
            self.connection = connection
            self.close_calls = 0

        def execute(self, sql, *args):
            if sql == 'PRAGMA page_size':
                if point == 'execute':
                    raise error
                return FailingCursor()
            return self.connection.execute(sql, *args)

        def close(self):
            self.close_calls += 1
            self.connection.close()

        def __getattr__(self, name):
            return getattr(self.connection, name)

    def journal(path, *args, **kwargs):
        connection, jobs = original(path, *args, **kwargs)
        if Path(path) != live:
            return connection, jobs
        wrapped = TrackingConnection(connection)
        opened.append(wrapped)
        return wrapped, jobs

    monkeypatch.setattr(pending_backup, '_journal', journal)
    try:
        with pytest.raises(sqlite3.OperationalError) as caught:
            _snapshot(app, tmp_path, name='page-size-fault')
        assert caught.value is error
        assert len(opened) == 1
        assert opened[0].close_calls == 1
        with pytest.raises(sqlite3.ProgrammingError):
            opened[0].connection.execute('SELECT 1')
        assert not (tmp_path / 'page-size-fault' / 'pending' / 'imports.sqlite').exists()
    finally:
        for connection in opened:
            if connection.close_calls == 0:
                connection.close()
    with closing(sqlite3.connect(live.as_uri() + '?mode=ro', uri=True)) as reopened:
        assert reopened.execute('SELECT count(*) FROM checkpoint').fetchone()[0] == 1
