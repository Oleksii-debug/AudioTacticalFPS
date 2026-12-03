"""Actual child-process races around the catalog's durable SQLite commit.

Scheduling barriers and a small SQLite cache are injected into the trusted
child bootstrap to expose exact rollback boundaries. The application, catalog,
source retention, extraction, publication and supervisor remain the real
production implementations, with synthetic local documents.
"""
from pathlib import Path
from contextlib import closing
import shutil
import sqlite3
import subprocess
import sys

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import capture_process
from carr_library.extract.page_ocr import Config
from carr_library.ingest import worker
from carr_library.ingest.streamed_text import FRAGMENT_CHARS, TextProfile


def _source(root, kind):
    path = root / ('Джерело.' + kind)
    if kind == 'txt':
        path.write_bytes('Railway history.\r\nУкраїнський текст.\fSecond source segment.'.encode('utf-8'))
    elif kind == 'pdf':
        from reportlab.pdfgen.canvas import Canvas
        canvas = Canvas(str(path))
        canvas.drawString(72, 700, 'Railway history from the original source.')
        canvas.save()
    else:
        from docx import Document
        document = Document()
        document.add_paragraph('Railway history. Український текст.')
        document.save(path)
    return path


def _metadata(collections=()):
    return dict(title='Exact source', authors=['Synthetic author'], language='uk',
                edition='First edition', volume=None, collections=list(collections),
                work_id='source-work', edition_id='source-edition')


def _barrier(monkeypatch, marker, *, boundary, exit_after=False, pause_seconds=20):
    """Pause the real child before/after commit, without replacing its result."""
    popen = capture_process.start_owned_process
    code = f'''
import os, time
from pathlib import Path
from carr_library.application import LibraryApp, _CatalogPublisher
from carr_library.ingest import worker as _worker
def _pause():
    Path({str(marker)!r}).write_text('observed', encoding='utf-8')
    if {exit_after!r}:
        os._exit(7)
    time.sleep({pause_seconds!r})
'''
    if boundary == 'without-candidate':
        code += '''
_publish = _CatalogPublisher.publish_revision
def _uncached(self, *args, **kwargs):
    self.db.execute('PRAGMA cache_size=1')
    return _publish(self, *args, **kwargs)
_CatalogPublisher.publish_revision = _uncached
_candidate = _worker.record_publication_candidate
def _without_candidate(*args, **kwargs):
    _pause()
    return _candidate(*args, **kwargs)
_worker.record_publication_candidate = _without_candidate
'''
    elif boundary == 'before':
        code += '''
_candidate = _worker.record_publication_candidate
def _before(*args, **kwargs):
    _candidate(*args, **kwargs)
    _pause()
_worker.record_publication_candidate = _before
'''
    elif boundary == 'before-candidate':
        code += '''
_candidate = _worker.record_publication_candidate
def _before_candidate(*args, **kwargs):
    _pause()
    return _candidate(*args, **kwargs)
_worker.record_publication_candidate = _before_candidate
'''
    elif boundary == 'before-candidate-spilled':
        # Force a real rollback-journal spill before the sidecar candidate can
        # exist. The production writer, transaction and native owner remain.
        code += '''
from carr_library.storage.revisions import Storage
_storage = Storage.__init__
def _small_cache(self, *args, **kwargs):
    _storage(self, *args, **kwargs)
    self.db.execute('PRAGMA cache_size=1')
    self.db.execute('PRAGMA cache_spill=1')
Storage.__init__ = _small_cache
_candidate = _worker.record_publication_candidate
def _before_candidate(root, *args, **kwargs):
    with (Path(root) / 'library.sqlite-journal').open('rb') as journal:
        if journal.read(8) != bytes.fromhex('d9d505f920a163d7'):
            raise RuntimeError('The fixture did not spill a real rollback journal.')
    _pause()
    return _candidate(root, *args, **kwargs)
_worker.record_publication_candidate = _before_candidate
'''
    elif boundary == 'after':
        code += '''
_publish = _CatalogPublisher.publish_revision
def _after(self, *args, **kwargs):
    _publish(self, *args, **kwargs)
    _pause()
_CatalogPublisher.publish_revision = _after
'''
    else:
        assert boundary == 'replay'
        code += '''
_import = LibraryApp._import_file
def _replay(self, *args, **kwargs):
    _pause()
    return _import(self, *args, **kwargs)
LibraryApp._import_file = _replay
'''

    def launch(command, **options):
        command = list(command)
        # Preserve the actual native family owner on every platform. Only
        # instrument the trusted import bootstrap, never an unrelated child.
        if '-c' not in command:
            return popen(command, **options)
        index = command.index('-c') + 1
        if (index >= len(command)
                or "runpy.run_module('carr_library.ingest.worker'" not in command[index]):
            return popen(command, **options)
        command[index] = ('import sys,runpy\nsys.path[:0]=sys.argv[1:]\n' + code
                          + "\nrunpy.run_module('carr_library.ingest.worker',run_name='__main__')")
        return popen(command, **options)

    monkeypatch.setattr(capture_process, 'start_owned_process', launch)


@pytest.mark.parametrize('arguments, expected', [
    (['-V'], 'Python '),
    (['-c', "print('unrelated helper')"], 'unrelated helper'),
])
def test_barrier_leaves_other_processes_unchanged(tmp_path, monkeypatch, arguments, expected):
    marker = tmp_path / 'worker-only'
    _barrier(monkeypatch, marker, boundary='after')
    process = capture_process.start_owned_process([sys.executable, '-B', *arguments])
    try:
        assert process.wait(timeout=5) == 0
        output = process.stdout.read() + process.stderr.read()
    finally:
        capture_process.stop_owned_process(process)
        process.stdout.close()
        process.stderr.close()
    assert expected in output.decode('utf-8')
    assert not marker.exists()


@pytest.mark.parametrize('kind', ('txt', 'pdf', 'docx'))
@pytest.mark.parametrize('termination', ('cancel', 'crash', 'timeout'))
def test_stopped_child_reports_verified_fresh_commit(tmp_path, monkeypatch, kind, termination):
    app = LibraryApp(tmp_path / 'private')
    workspace = app.create_workspace('Publication')
    collection = app.create_collection(workspace, 'Published collection')
    source = _source(tmp_path, kind)
    original = source.read_bytes()
    marker = tmp_path / 'after-commit'
    _barrier(monkeypatch, marker, boundary='after', exit_after=termination == 'crash')
    # The bundled Windows PDF worker needs more than three seconds to reach
    # publication. The 20-second barrier still forces an actual supervisor
    # timeout within this bounded allowance, after the boundary is observed.
    result = worker.run_request(app.root, workspace, source, _metadata((collection,)), Config(),
        cancelled=lambda: termination == 'cancel' and marker.exists(),
        timeout=15.0)
    assert marker.exists(), result
    assert result['state'] == 'complete', result
    assert result['publication_recovered'] is True
    assert result['verified'] is (kind == 'txt')
    record = worker.load_request(app.root, result['request_id'])
    assert record['state'] == 'complete' and record['result'] == result
    assert app.assets.resolve(result['asset']).read_bytes() == original
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
        assert db.execute('SELECT count(*) FROM sealed').fetchone()[0] == 1
        assert db.execute('SELECT revision FROM active').fetchone()[0] == result['id']
        assert db.execute('SELECT count(*) FROM catalog_membership').fetchone()[0] == 1
        assert tuple(db.execute('SELECT revision,request_id,attempt,sha256 '
                                'FROM import_publication').fetchone()) == (
            result['id'], record['request_id'], record['attempt'],
            record['publication_candidate']['sha256'])
    assert app.browse(workspace, collection=collection)[0].title == 'Exact source'
    # Recovery uses the durable publication, even though the extraction journal
    # may still show pending because the child stopped before its own commit.
    assert source.read_bytes() == original
    assert worker.run_request(app.root, workspace, source, {}, Config(),
                              request_id=result['request_id']) == result


@pytest.mark.parametrize('kind', ('pdf', 'docx'))
@pytest.mark.parametrize('termination', ('cancel', 'crash', 'timeout'))
def test_stopped_child_before_commit_never_reports_completion(tmp_path, monkeypatch, kind, termination):
    app = LibraryApp(tmp_path / 'private')
    workspace = app.create_workspace('Rollback')
    source = _source(tmp_path, kind)
    marker = tmp_path / 'before-commit'
    _barrier(monkeypatch, marker, boundary='before', exit_after=termination == 'crash')
    result = worker.run_request(app.root, workspace, source, _metadata(), Config(),
        cancelled=lambda: termination == 'cancel' and marker.exists(),
        timeout=15.0)
    assert marker.exists(), result
    assert result['state'] == {'cancel': 'cancelled', 'crash': 'failed', 'timeout': 'timed_out'}[termination]
    assert app.browse(workspace) == ()
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM catalog_work').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 0
    record = worker.load_request(app.root, result['request_id'])
    assert record['publication_candidate'] is not None
    assert record['state'] == result['state']


@pytest.mark.parametrize('termination', ('cancel', 'crash'))
def test_stopped_child_before_candidate_recovers_hot_catalog_and_resumes_owned_source(
        tmp_path, monkeypatch, termination):
    app = LibraryApp(tmp_path / 'private')
    workspace = app.create_workspace('Rollback before candidate')
    source = _source(tmp_path, 'txt')
    original = ('Hot journal proof.\n' + ('Uncommitted source ' + 'x' * 8192 + '\f') * 4).encode('utf-8')
    source.write_bytes(original)
    marker = tmp_path / 'before-candidate'
    with monkeypatch.context() as scheduling:
        _barrier(scheduling, marker, boundary='before-candidate-spilled',
                 exit_after=termination == 'crash')
        result = worker.run_request(app.root, workspace, source, _metadata(), Config(),
            cancelled=lambda: termination == 'cancel' and marker.exists(), timeout=15.0)
    # The barrier requires a real SQLite journal header before creating its
    # marker. Native cleanup happens before ordinary guarded recovery.
    assert marker.exists(), result
    assert result['state'] == {'cancel': 'cancelled', 'crash': 'failed'}[termination], result
    assert not result.get('publication_recovered')
    record = worker.load_request(app.root, result['request_id'])
    assert record['publication_candidate'] is None
    assert record['job'] and record['asset_sha256']
    assert app.browse(workspace) == ()
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 0
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert source.read_bytes() == original
    source.unlink()
    resumed = app.resume_import(workspace, result['request_id'])
    assert resumed['state'] == 'complete', resumed
    assert resumed['id'] == record['job']
    assert app.assets.resolve(resumed['asset']).read_bytes() == original
    assert app.search(workspace, 'Hot journal proof')[0].verified


@pytest.mark.parametrize('kind', ('txt', 'pdf', 'docx'))
@pytest.mark.parametrize('competitor_kind', ('direct', 'second-request', 'forged-sidecar'))
def test_competing_commit_after_kill_does_not_complete_stopped_request(
        tmp_path, monkeypatch, kind, competitor_kind):
    app = LibraryApp(tmp_path / 'private')
    workspace = app.create_workspace('Competing publication after rollback')
    source = _source(tmp_path, kind)
    planned = worker.prepare_request(app.root, workspace, source, _metadata(), Config())
    marker = tmp_path / 'before-commit'
    real_popen, real_stop = capture_process.start_owned_process, worker._stop
    real_reconcile = worker._reconcile_publication
    _barrier(monkeypatch, marker, boundary='before')
    competing, stopped = [], []

    def observed_stop(process):
        real_stop(process)
        stopped.append(process)

    def publish_before_reconciliation(root, request_id, attempt, **options):
        if request_id == planned['request_id'] and marker.exists() and not competing:
            # Interleave a distinct real publication only after native cleanup,
            # immediately before the stopped request's receipt reconciliation.
            assert stopped and all(process.poll() is not None for process in stopped)
            competing.append(None)
            with monkeypatch.context() as clean_launch:
                clean_launch.setattr(capture_process, 'start_owned_process', real_popen)
                if competitor_kind != 'direct':
                    competing[0] = worker.run_request(app.root, workspace, source,
                        _metadata(), Config(), timeout=15.0)
                else:
                    competing[0] = app._import_file(workspace, source, config=Config(), **_metadata())
            if competitor_kind == 'forged-sidecar':
                stopped_record = worker.load_request(app.root, planned['request_id'])
                other = worker.load_request(app.root, competing[0]['request_id'])
                # A copied completion hint cannot transfer the ownership of a
                # committed database receipt, even with the current attempt ID.
                stopped_record['publication_candidate'] = dict(other['publication_candidate'],
                                                              attempt=stopped_record['attempt'])
                worker._store(app.root, planned['request_id'], stopped_record)
        return real_reconcile(root, request_id, attempt, **options)

    monkeypatch.setattr(worker, '_stop', observed_stop)
    monkeypatch.setattr(worker, '_reconcile_publication', publish_before_reconciliation)
    result = worker.run_request(app.root, workspace, source, _metadata(), Config(),
                                cancelled=marker.exists, timeout=15.0,
                                request_id=planned['request_id'])
    assert marker.exists() and competing[0]['state'] == 'complete', competing
    assert result['state'] == 'cancelled' and 'publication_recovered' not in result, result
    request = worker.load_request(app.root, result['request_id'])
    # The source ID is deliberately unchanged; ownership comes from the
    # transaction receipt, never a second revision for an identical import.
    assert request['publication_candidate']['revision'] == competing[0]['id']
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
        receipt = db.execute('SELECT request_id,attempt FROM import_publication').fetchone()
        if competitor_kind != 'direct':
            other = worker.load_request(app.root, competing[0]['request_id'])
            assert tuple(receipt) == (other['request_id'], other['attempt'])
            assert receipt['request_id'] != result['request_id']
        else:
            assert receipt is None


def test_cancelled_replay_cannot_claim_preexisting_publication(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'private')
    workspace = app.create_workspace('Replay')
    source = _source(tmp_path, 'pdf')
    first = worker.run_request(app.root, workspace, source, _metadata(), Config())
    assert first['state'] == 'complete'
    requested = app.create_collection(workspace, 'Uncommitted membership')
    marker = tmp_path / 'before-replay'
    _barrier(monkeypatch, marker, boundary='replay')
    result = worker.run_request(app.root, workspace, source, _metadata((requested,)), Config(),
                                cancelled=marker.exists, timeout=15.0)
    assert marker.exists() and result['state'] == 'cancelled', result
    assert app.browse(workspace, collection=requested) == ()
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
        assert db.execute('SELECT count(*) FROM catalog_membership').fetchone()[0] == 0


def test_replay_preserves_original_receipt_and_sql_replacement_is_rejected(tmp_path):
    from carr_library.storage.revisions import Storage

    app = LibraryApp(tmp_path / 'private')
    workspace = app.create_workspace('Immutable publication ownership')
    source = _source(tmp_path, 'txt')
    first = worker.run_request(app.root, workspace, source, _metadata(), Config())
    assert first['state'] == 'complete'
    with app.read(workspace) as db:
        before = tuple(db.execute('SELECT * FROM import_publication').fetchone())
    replay = worker.run_request(app.root, workspace, source, _metadata(), Config())
    assert replay['state'] == 'complete' and replay['id'] == first['id']
    assert replay['request_id'] != first['request_id']
    with closing(Storage(app.database)) as storage:
        for sql, values in (
                ('UPDATE import_publication SET attempt=?', ('f' * 32,)),
                ('DELETE FROM import_publication', ()),
                ('INSERT OR REPLACE INTO import_publication VALUES(?,?,?,?)', before),
                ('INSERT INTO import_publication VALUES(?,?,?,?)',
                 (None, 'e' * 32, 'f' * 32, 'a' * 64)),
                ('INSERT INTO import_publication VALUES(?,?,?,?)',
                 ('f' * 64, 'e' * 32, 'f' * 32, 'a' * 64))):
            with pytest.raises(sqlite3.IntegrityError), storage.transaction():
                storage.db.execute(sql, values)
        assert tuple(storage.db.execute('SELECT * FROM import_publication').fetchone()) == before
        assert storage.db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 1
        storage.check()


@pytest.mark.parametrize('tampering', ('candidate', 'source', 'workspace'))
def test_recovery_rechecks_candidate_source_and_authorization(tmp_path, monkeypatch, tampering):
    app = LibraryApp(tmp_path / 'private')
    workspace = app.create_workspace('Recheck')
    source = _source(tmp_path, 'pdf')
    marker = tmp_path / 'after-commit'
    _barrier(monkeypatch, marker, boundary='after')
    changed = False

    def stop():
        nonlocal changed
        if not marker.exists():
            return False
        if not changed:
            request_path, = (app.root / 'import-requests').glob('*.json')
            request_id = request_path.stem
            record = worker.load_request(app.root, request_id)
            if tampering == 'candidate':
                record['publication_candidate']['sha256'] = '0' * 64
                worker._store(app.root, request_id, record)
            elif tampering == 'source':
                app.assets.resolve(record['asset_sha256']).write_bytes(b'Changed original bytes')
            else:
                # Use a separate connection: the child is paused after the
                # publication transaction, so this is a real authorization change.
                with sqlite3.connect(app.database) as db:
                    db.execute('UPDATE workspace_meta SET archived=1 WHERE workspace=?', (workspace,))
            changed = True
        return True

    result = worker.run_request(app.root, workspace, source, _metadata(), Config(),
                                cancelled=stop, timeout=15.0)
    assert changed and result['state'] == 'failed', result
    assert 'could not verify' in result['message']
    assert not result.get('publication_recovered')


def test_resumed_attempt_cannot_reuse_old_candidate_when_cancelled_before_launch(tmp_path):
    app = LibraryApp(tmp_path / 'private')
    workspace = app.create_workspace('Attempt identity')
    source = _source(tmp_path, 'pdf')
    first = worker.run_request(app.root, workspace, source, _metadata(), Config())
    record = worker.load_request(app.root, first['request_id'])
    assert record['publication_candidate'] is not None
    old_attempt = record['attempt']
    record['state'] = 'running'
    record.pop('result')
    worker._store(app.root, first['request_id'], record)
    result = worker.run_request(app.root, workspace, source, {}, Config(),
        request_id=first['request_id'], cancelled=lambda: True)
    assert result['state'] == 'cancelled'
    current = worker.load_request(app.root, first['request_id'])
    assert current['attempt'] != old_attempt and current['publication_candidate'] is None
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1


def test_docx_publication_keeps_existing_logical_record_capacity(tmp_path, monkeypatch):
    from docx import Document

    app = LibraryApp(tmp_path / 'private')
    workspace = app.create_workspace('Long logical document')
    source = tmp_path / 'many-paragraphs.docx'
    document = Document()
    for index in range(1001):
        document.add_paragraph(f'Railway source paragraph {index + 1}.')
    document.save(source)
    marker = tmp_path / 'after-commit'
    _barrier(monkeypatch, marker, boundary='after')
    result = worker.run_request(app.root, workspace, source, _metadata(), Config(),
                                cancelled=marker.exists, timeout=15.0)
    assert marker.exists() and result['state'] == 'complete', result
    assert result['completed'] == 1001 and result['publication_recovered'] is True
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM page').fetchone()[0] == 1001


def test_recovered_commit_with_pending_extraction_journal_survives_backup(tmp_path, monkeypatch):
    from carr_library.ingest.writer_guard import exclusive_writer
    from carr_library.pending_backup import snapshot_pending, restore_pending
    from carr_library.storage.revisions import Storage

    app = LibraryApp(tmp_path / 'private')
    workspace = app.create_workspace('Recovered publication')
    source = _source(tmp_path, 'pdf')
    marker = tmp_path / 'after-commit'
    _barrier(monkeypatch, marker, boundary='after')
    result = worker.run_request(app.root, workspace, source, _metadata(), Config(),
                                cancelled=marker.exists, timeout=15.0)
    assert result['state'] == 'complete' and result['publication_recovered'] is True
    with app.read(workspace) as db:
        receipt = tuple(db.execute('SELECT * FROM import_publication').fetchone())
    with sqlite3.connect(app.root / 'imports.sqlite') as db:
        assert db.execute('SELECT state FROM job WHERE id=?', (result['id'],)).fetchone()[0] == 'pending'
    backup = tmp_path / 'backup'
    backup.mkdir()
    with exclusive_writer(app.root), closing(Storage(app.database)) as storage:
        storage.backup(backup / 'library.sqlite')
        pending = snapshot_pending(app, backup / 'pending')
    source.unlink()
    stage, destination = tmp_path / 'restore-stage', tmp_path / 'restored'
    stage.mkdir()
    shutil.copyfile(backup / 'library.sqlite', stage / 'library.sqlite')
    restore_pending(backup / 'pending', stage, destination, pending)
    stage.rename(destination)
    restored = LibraryApp(destination)
    record = worker.load_request(restored.root, result['request_id'])
    assert 'attempt' not in record and 'publication_candidate' not in record
    assert restored.resume_import(workspace, result['request_id']) == result
    with restored.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
        assert tuple(db.execute('SELECT * FROM import_publication').fetchone()) == receipt
    assert restored.search(workspace, 'Railway')[0].quote == 'Railway'


@pytest.mark.parametrize('termination', ('cancel', 'crash', 'timeout'))
def test_stopped_child_without_candidate_recovers_hot_journal_before_reading(
        tmp_path, monkeypatch, termination):
    from carr_library.ingest.streamed_text import TextProfile, FRAGMENT_CHARS

    app = LibraryApp(tmp_path / 'private')
    workspace = app.create_workspace('Rollback before publication hint')
    source = tmp_path / 'book.txt'
    original = (b'resume railway ' + b'x' * (FRAGMENT_CHARS - 16) + b'\n') * 16
    source.write_bytes(original)
    planned = worker.prepare_request(app.root, workspace, source, _metadata(), Config(),
                                     source_profile=TextProfile())
    marker = tmp_path / 'before-candidate'
    real_launch = capture_process.start_owned_process
    real_stop = worker._stop
    observed = []

    def observe_stopped_journal(process):
        real_stop(process)
        if not marker.exists() or observed:
            return
        assert process.poll() is not None
        record = worker.load_request(app.root, planned['request_id'])
        assert record['publication_candidate'] is None
        journal = Path(str(app.database) + '-journal')
        assert journal.stat().st_size > 512
        with journal.open('rb') as saved:
            assert saved.read(8) == bytes.fromhex('d9d505f920a163d7')
        # Prove this is a real interrupted database transaction, before the
        # supervisor recovers it. No writable test connection settles it.
        with closing(sqlite3.connect(app.database.as_uri() + '?mode=ro',
                                     uri=True, timeout=0)) as db:
            with pytest.raises(sqlite3.OperationalError) as failure:
                db.execute('PRAGMA user_version')
        assert failure.value.sqlite_errorcode & 255 == sqlite3.SQLITE_READONLY
        observed.append(record)

    monkeypatch.setattr(worker, '_stop', observe_stopped_journal)
    _barrier(monkeypatch, marker, boundary='without-candidate',
             exit_after=termination == 'crash')
    result = worker.run_request(app.root, workspace, source, _metadata(), Config(),
        request_id=planned['request_id'],
        cancelled=lambda: termination == 'cancel' and marker.exists(), timeout=15.0)
    assert marker.exists() and observed, result
    assert result['state'] == {'cancel': 'cancelled', 'crash': 'failed',
                               'timeout': 'timed_out'}[termination]
    assert app.browse(workspace) == ()
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 0
    record = worker.load_request(app.root, result['request_id'])
    assert record['publication_candidate'] is None
    assert record['job'] and record['asset_sha256']
    assert app.assets.resolve(record['asset_sha256']).read_bytes() == original
    source.unlink()
    # Resume uses the retained original through the real clean worker path.
    monkeypatch.setattr(capture_process, 'start_owned_process', real_launch)
    resumed = app.resume_import(workspace, result['request_id'])
    assert resumed['state'] == 'complete' and resumed['id'] == record['job']
    assert resumed['completed'] == resumed['total'] and resumed['total'] > 1
    assert len(app.browse(workspace)) == 1


@pytest.mark.parametrize('termination', ('cancel', 'crash', 'timeout'))
def test_stopped_child_before_candidate_recovers_readable_catalog(tmp_path, monkeypatch, termination):
    app = LibraryApp(tmp_path / 'private')
    workspace = app.create_workspace('Rollback before publication candidate')
    source = tmp_path / 'book.txt'
    # The real staged pages spill SQLite's cache and make its rollback journal
    # hot before the publication sidecar exists. No database state is forged.
    with source.open('wb') as output:
        for _ in range(256):
            output.write(b'resume railway ' + b'x' * (FRAGMENT_CHARS - 16) + b'\n')
    marker = tmp_path / 'before-candidate'
    real_popen = capture_process.start_owned_process
    real_reconcile = worker._reconcile_publication
    observed = []
    # Keep the real 16 MiB preparation inside a bounded request and the barrier
    # asleep beyond that deadline so timeout still interrupts the owned child.
    request_timeout = 60.0
    _barrier(monkeypatch, marker, boundary='before-candidate',
             exit_after=termination == 'crash', pause_seconds=request_timeout + 5.0)

    def observe_recovery(root, request_id, attempt, **options):
        assert marker.exists(), (
            'Owned worker stopped before the before-candidate barrier',
            termination, request_timeout)
        record = worker.load_request(root, request_id)
        assert record['publication_candidate'] is None
        # The owned child has stopped. A read-only connection proves recovery
        # is necessary, without itself repairing or changing the catalog.
        with closing(sqlite3.connect(app.database.as_uri() + '?mode=ro', uri=True)) as db:
            with pytest.raises(sqlite3.OperationalError) as caught:
                db.execute('PRAGMA user_version')
        assert caught.value.sqlite_errorcode == sqlite3.SQLITE_READONLY_ROLLBACK
        observed.append(request_id)
        return real_reconcile(root, request_id, attempt, **options)

    monkeypatch.setattr(worker, '_reconcile_publication', observe_recovery)
    stopped = app.import_file(workspace, source, source_profile=TextProfile(),
        cancelled=lambda: termination == 'cancel' and marker.exists(), timeout=request_timeout)
    assert marker.exists(), stopped
    assert stopped['state'] == {'cancel': 'cancelled', 'crash': 'failed', 'timeout': 'timed_out'}[termination]
    assert observed == [stopped['request_id']]
    assert app.browse(workspace) == ()
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM catalog_work').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 0
    record = worker.load_request(app.root, stopped['request_id'])
    assert record['publication_candidate'] is None and record['job'] and record['asset_sha256']
    # Resume uses the retained source and existing checkpoints after rollback.
    source.unlink()
    monkeypatch.setattr(capture_process, 'start_owned_process', real_popen)
    monkeypatch.setattr(worker, '_reconcile_publication', real_reconcile)
    resumed = app.resume_import(workspace, stopped['request_id'])
    assert resumed['state'] == 'complete' and resumed['id'] == record['job']
    assert resumed['completed'] == resumed['total']
    assert len(app.browse(workspace)) == 1
