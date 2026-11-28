"""Actual isolated LibraryApp publication races; no synthetic database or result."""
from hashlib import sha256
import json
from pathlib import Path
import time
from types import SimpleNamespace
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import capture_process
from carr_library.ingest import worker
from carr_library.extract.page_ocr import Config


def source_file(tmp_path, kind):
    path = tmp_path / ('Original source.' + kind)
    if kind == 'docx':
        from docx import Document
        document = Document()
        document.add_paragraph('Committed railway source. Київ.')
        document.save(path)
    elif kind == 'pdf':
        from reportlab.pdfgen.canvas import Canvas
        canvas = Canvas(str(path))
        canvas.drawString(72, 700, 'Committed railway source.')
        canvas.showPage()
        canvas.save()
    elif kind == 'epub':
        import runpy
        fixture = Path(__file__).resolve().parents[1] / 'e2e' / 'test_epub_import.py'
        runpy.run_path(str(fixture))['write_epub'](path)
    else:
        path.write_text('Committed railway source. Київ.', encoding='utf-8')
    return path


def publication_barrier(monkeypatch, marker, *, before=False, crash=False):
    """Only instrument the trusted child bootstrap around its real DB commit."""
    popen = capture_process.start_owned_process
    processes = []

    def launch(command, *args, **kwargs):
        if isinstance(command, list) and '-c' in command:
            index = command.index('-c') + 1
            if "runpy.run_module('carr_library.ingest.worker'" in command[index]:
                command = list(command)
                anchor = "runpy.run_module('carr_library.ingest.worker',run_name='__main__')"
                hook = ("import os,time; from pathlib import Path; "
                        "from carr_library import application as product; ")
                if before:
                    body = [
                        "def barrier(*args, **kwargs):",
                        "    result = original(*args, **kwargs)",
                        "    Path(" + repr(str(marker)) + ").write_text('before publication', encoding='utf-8')",
                        "    time.sleep(60)",
                        "    return result",
                    ]
                    hook += ("original=product.register_batch; exec(" + repr("\n".join(body))
                             + "); product.register_batch=barrier; ")
                else:
                    body = [
                        "def barrier(self, *args, **kwargs):",
                        "    result = original(self, *args, **kwargs)",
                        "    Path(" + repr(str(marker)) + ").write_text('after commit', encoding='utf-8')",
                        "    os._exit(17)" if crash else "    time.sleep(60)",
                        "    return result",
                    ]
                    hook += ("original=product._CatalogPublisher.publish_revision; exec(" + repr("\n".join(body))
                             + "); product._CatalogPublisher.publish_revision=barrier; ")
                assert anchor in command[index]
                command[index] = command[index].replace(anchor, hook + anchor)
                process = popen(command, *args, **kwargs)
                processes.append(process)
                return process
        return popen(command, *args, **kwargs)

    monkeypatch.setattr(capture_process, 'start_owned_process', launch)
    return processes


def capture_attempt(monkeypatch):
    invoke = worker._invoke
    launches = []
    def launch(message, **options):
        if 'request_id' in message:
            launches.append((worker.load_request(message['data_dir'], message['request_id']),
                             message['attempt_id']))
        return invoke(message, **options)
    monkeypatch.setattr(worker, '_invoke', launch)
    return launches


@pytest.mark.parametrize('kind', ('docx', 'md', 'txt', 'pdf', 'epub'))
@pytest.mark.parametrize('stop', ('cancel', 'timeout', 'crash'))
def test_durable_publication_survives_stopped_worker(tmp_path, monkeypatch, kind, stop):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Publication boundary')
    source = source_file(tmp_path, kind)
    original = source.read_bytes()
    marker = tmp_path / 'committed'
    processes = publication_barrier(monkeypatch, marker, crash=stop == 'crash')
    if stop == 'timeout':
        monotonic = time.monotonic
        monkeypatch.setattr(worker, 'time', SimpleNamespace(
            monotonic=lambda: monotonic() + (100 if marker.exists() else 0),
            sleep=time.sleep))
    cancelled = lambda: stop == 'cancel' and marker.exists()
    if kind == 'txt':
        batch = app.plan_import_batch(workspace, [source])
        completed_batch = app.run_import_batch(workspace, batch['batch_id'],
                                               cancelled=cancelled, timeout=30)
        result = completed_batch['rows'][0]['result']
        assert completed_batch['counts']['complete'] == 1
    else:
        result = app.import_file(workspace, source, cancelled=cancelled, timeout=30)
    assert marker.is_file(), result
    assert result['state'] == 'complete', result
    assert result['recovered_publication'] is True
    assert result['worker_state'] == {'cancel': 'cancelled', 'timeout': 'timed_out', 'crash': 'failed'}[stop]
    assert result['completed'] == (2 if kind == 'epub' else 1)
    assert len(processes) == 1 and processes[0].poll() is not None
    assert source.read_bytes() == original
    request = worker.load_request(app.root, result['request_id'])
    assert request['state'] == 'complete' and request['result'] == result
    source.unlink()
    resumed = LibraryApp(app.root).resume_import(workspace, result['request_id'])
    assert resumed == result
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
        assert db.execute('SELECT count(*) FROM catalog_edition').fetchone()[0] == 1


def test_precommit_cancellation_remains_cancelled_without_publication(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Before commit')
    source = source_file(tmp_path, 'docx')
    marker = tmp_path / 'before-commit'
    processes = publication_barrier(monkeypatch, marker, before=True)
    result = app.import_file(workspace, source, cancelled=marker.exists, timeout=30)
    assert marker.is_file(), result
    assert result['state'] == 'cancelled'
    assert 'recovered_publication' not in result
    assert len(processes) == 1 and processes[0].poll() is not None
    assert app.browse(workspace) == ()
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 0


def test_prelaunch_cancellation_never_starts_or_recovers_a_worker(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Before launch')
    source = source_file(tmp_path, 'docx')
    def forbidden(*args, **kwargs):
        raise AssertionError('A pre-cancelled import must not launch a process.')
    monkeypatch.setattr(worker.subprocess, 'Popen', forbidden)
    result = app.import_file(workspace, source, cancelled=lambda: True)
    assert result['state'] == 'cancelled'
    assert 'recovered_publication' not in result
    assert app.browse(workspace) == ()


def test_preexisting_replay_is_not_new_completion_after_cancel(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Replay boundary')
    source = source_file(tmp_path, 'docx')
    work_id, edition_id = uuid4().hex, uuid4().hex
    first = app.import_file(workspace, source, work_id=work_id, edition_id=edition_id)
    assert first['state'] == 'complete'
    marker = tmp_path / 'replay-before-commit'
    publication_barrier(monkeypatch, marker, before=True)
    cancelled = app.import_file(workspace, source, work_id=work_id, edition_id=edition_id,
                               cancelled=marker.exists, timeout=30)
    assert marker.is_file(), cancelled
    assert cancelled['state'] == 'cancelled'
    assert 'recovered_publication' not in cancelled
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1


@pytest.mark.parametrize('change', ('scope', 'work', 'asset', 'configuration', 'language'))
def test_changed_request_identity_cannot_authorize_reconciliation(tmp_path, monkeypatch, change):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Request binding')
    source = source_file(tmp_path, 'docx')
    launches = capture_attempt(monkeypatch)
    result = app.import_file(workspace, source)
    assert result['state'] == 'complete'
    initial, attempt = launches[0]
    assert worker._published_after_stop(app, initial, attempt)['state'] == 'complete'
    changed = worker.load_request(app.root, result['request_id'])
    if change == 'scope':
        changed['workspace'] = app.create_workspace('Other')
    elif change == 'work':
        changed['metadata']['work_id'] = uuid4().hex
    elif change == 'asset':
        changed['asset_sha256'] = 'f' * 64
    elif change == 'configuration':
        changed['config']['dpi'] += 1
    else:
        changed['metadata']['language'] = 'uk'
    worker._store(app.root, result['request_id'], changed)
    assert worker._published_after_stop(app, initial, attempt) is None


def test_corrupted_retained_bytes_cannot_authorize_reconciliation(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Original binding')
    source = source_file(tmp_path, 'docx')
    launches = capture_attempt(monkeypatch)
    result = app.import_file(workspace, source)
    initial, attempt = launches[0]
    assert worker._published_after_stop(app, initial, attempt)['state'] == 'complete'
    current = worker.load_request(app.root, result['request_id'])
    retained = app.assets.resolve(current['asset_sha256'])
    raw = bytearray(retained.read_bytes())
    raw[-1] ^= 1
    retained.write_bytes(raw)
    assert worker._published_after_stop(app, initial, attempt) is None


def test_other_import_after_parent_snapshot_is_not_this_workers_commit(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Concurrent replay boundary')
    source = source_file(tmp_path, 'docx')
    work_id, edition_id = uuid4().hex, uuid4().hex
    marker = tmp_path / 'replay-before-commit'
    processes = publication_barrier(monkeypatch, marker, before=True)
    launch = capture_process.start_owned_process
    published = []

    def intervening_import(command, *args, **kwargs):
        if not published:
            # The parent read snapshot is already released, while this worker
            # has not acquired the shared writer guard. Another real import
            # completes the same source/edition before our child can replay it.
            published.append(app._import_file(workspace, source,
                work_id=work_id, edition_id=edition_id))
        return launch(command, *args, **kwargs)

    monkeypatch.setattr(capture_process, 'start_owned_process', intervening_import)
    result = app.import_file(workspace, source, work_id=work_id, edition_id=edition_id,
                            cancelled=marker.exists, timeout=30)
    assert published[0]['state'] == 'complete'
    assert marker.is_file() and len(processes) == 1
    assert result['state'] == 'cancelled', result
    assert 'recovered_publication' not in result
    assert app.browse(workspace)
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1


@pytest.mark.parametrize('binding', ('job', 'configuration'))
def test_pdf_reconciliation_requires_its_exact_saved_job_and_config(tmp_path, monkeypatch, binding):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('PDF request binding')
    source = source_file(tmp_path, 'pdf')
    launches = capture_attempt(monkeypatch)
    result = app.import_file(workspace, source)
    assert result['state'] == 'complete'
    initial, attempt = launches[0]
    assert worker._published_after_stop(app, initial, attempt)['state'] == 'complete'
    request = worker.load_request(app.root, result['request_id'])
    if binding == 'job':
        request['job'] = 'f' * 64
    else:
        request['config']['dpi'] += 1
    worker._store(app.root, result['request_id'], request)
    assert worker._published_after_stop(app, initial, attempt) is None



@pytest.mark.parametrize('conflict', ('language', 'authors', 'title', 'edition', 'volume', 'work', 'collections'))
def test_another_requests_fresh_publication_cannot_hide_metadata_or_membership_failure(
        tmp_path, monkeypatch, conflict):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Concurrent request identities')
    collection = app.create_collection(workspace, 'Required membership')
    source = source_file(tmp_path, 'docx')
    wanted = dict(title='Requested title', authors=('Research; Team',), language='uk',
                  edition='Second', volume='II', collections=(collection,),
                  work_id='shared-work', edition_id='shared-edition')
    other = dict(wanted)
    changes = dict(language='en', authors=('Research', 'Team'), title='Different title',
                   edition='First', volume='I', work_id='other-work', collections=())
    field = 'work_id' if conflict == 'work' else conflict
    other[field] = changes[field]
    marker = tmp_path / 'before-request-publication'
    processes = publication_barrier(monkeypatch, marker, before=True)
    original_popen = capture_process.start_owned_process
    competing = []

    def launch(command, *args, **kwargs):
        if (isinstance(command, list) and '-c' in command
                and "runpy.run_module('carr_library.ingest.worker'" in command[command.index('-c') + 1]):
            assert not competing
            # A genuine independent publication after the supervisor's watermark,
            # before its actual child. No row/result is fabricated or retargeted.
            competing.append(app._import_file(workspace, source, **other))
            assert competing[0]['state'] == 'complete'
        return original_popen(command, *args, **kwargs)

    monkeypatch.setattr(capture_process, 'start_owned_process', launch)
    result = app.import_file(workspace, source, **wanted, cancelled=marker.exists, timeout=30)
    assert result['state'] == ('cancelled' if conflict == 'collections' else 'failed'), result
    assert 'recovered_publication' not in result
    assert len(processes) == 1 and processes[0].poll() is not None
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
        assert tuple(db.execute('SELECT language,edition,volume FROM catalog_edition').fetchone()) == (
            other['language'], other['edition'], other['volume'])
        assert tuple(row[0] for row in db.execute('SELECT name FROM catalog_author ORDER BY position')) == other['authors']
    if conflict == 'collections':
        assert app.browse(workspace, collection=collection) == ()



@pytest.mark.parametrize('boundary', (None, 0))
def test_legacy_watermark_survives_backup_validation_but_is_not_restored(tmp_path, boundary):
    from carr_library.library_backup import create_backup, restore_backup

    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Legacy request backup')
    source = source_file(tmp_path, 'txt')
    result = worker.run_request(app.root, workspace, source,
        dict(title=None, authors=(), language=None, edition=None, volume=None,
             collections=(), work_id=None, edition_id=None), Config())
    assert result['state'] == 'complete'
    request = worker.load_request(app.root, result['request_id'])
    request['publication_watermark'] = boundary
    request['state'] = 'running'  # The parent never received its final reply.
    request.pop('result')
    worker._store(app.root, result['request_id'], request)
    backup = tmp_path / 'backup'
    checksum = create_backup(app, backup)
    source.unlink()

    restored_root = restore_backup(backup, tmp_path / 'restored', checksum)
    restored = worker.load_request(restored_root, result['request_id'])
    assert not {'publication_watermark', 'attempt', 'publication_candidate'} & restored.keys()
    reopened = LibraryApp(restored_root)
    resumed = reopened.resume_import(workspace, result['request_id'])
    assert resumed['state'] == 'complete' and resumed['id'] == result['id']
    with reopened.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
        assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 1



@pytest.mark.parametrize('boundary', (True, -1, 2 ** 63, '0'))
def test_malformed_legacy_watermark_cannot_enter_backup(tmp_path, boundary):
    from carr_library.library_backup import create_backup

    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Rejected legacy request')
    result = worker.run_request(app.root, workspace, source_file(tmp_path, 'txt'),
        dict(title=None, authors=(), language=None, edition=None, volume=None,
             collections=(), work_id=None, edition_id=None), Config())
    assert result['state'] == 'complete'
    request = worker.load_request(app.root, result['request_id'])
    request['publication_watermark'] = boundary
    worker._store(app.root, result['request_id'], request)
    with pytest.raises(ValueError, match='publication boundary'):
        create_backup(app, tmp_path / 'rejected-backup')

def _hot_publication_barrier(monkeypatch, marker, database, *, crash):
    """Pause a real publisher after SQLite has spilled its uncommitted pages."""
    launch = capture_process.start_owned_process
    processes = []

    def start(command, *args, **kwargs):
        if isinstance(command, list) and '-c' in command:
            index = command.index('-c') + 1
            anchor = "runpy.run_module('carr_library.ingest.worker',run_name='__main__')"
            if anchor in command[index]:
                body = [
                    "def stop_after_stage(self, *args, **kwargs):",
                    "    self.db.execute('PRAGMA cache_size=1')",
                    "    self.db.execute('PRAGMA cache_spill=ON')",
                    "    result = original_stage(self, *args, **kwargs)",
                    "    journal = Path(" + repr(str(database) + '-journal') + ")",
                    "    assert journal.stat().st_size > 512",
                    "    with journal.open('rb') as incoming:",
                    "        assert incoming.read(8) != bytes(8)",
                    "    ready = Path(" + repr(str(marker)) + ")",
                    "    pending = ready.with_name(ready.name + '.pending')",
                    "    pending.write_text('uncommitted SQLite publication', encoding='utf-8')",
                    "    pending.replace(ready)",
                    "    os._exit(17)" if crash else "    time.sleep(60)",
                    "    return result",
                ]
                hook = ("import os,time; from pathlib import Path; "
                        "from carr_library import application as product; "
                        "original_stage=product.Storage.stage_revision; exec("
                        + repr("\n".join(body))
                        + "); product.Storage.stage_revision=stop_after_stage; ")
                command = list(command)
                command[index] = command[index].replace(anchor, hook + anchor)
                process = launch(command, *args, **kwargs)
                processes.append(process)
                return process
        return launch(command, *args, **kwargs)

    monkeypatch.setattr(capture_process, 'start_owned_process', start)
    return processes


@pytest.mark.parametrize('stop', ('cancel', 'timeout', 'crash'))
def test_stopped_publication_rolls_back_hot_journal_before_readonly_browse_and_resume(
        tmp_path, monkeypatch, stop):
    import sqlite3
    from carr_library.ingest.streamed_text import TextProfile

    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Interrupted SQLite writer')
    source = tmp_path / 'original.txt'
    original = '\f'.join('retained railway segment %d ' % number + 'x' * 8192
                         for number in range(32)).encode('utf-8')
    source.write_bytes(original)
    before = app.database.read_bytes()
    marker = tmp_path / 'staged-before-publication-receipt'
    observed = []
    reconcile = worker._reconcile_publication
    with monkeypatch.context() as scoped:
        processes = _hot_publication_barrier(scoped, marker, app.database, crash=stop == 'crash')

        def inspect_stopped(root, request_id, attempt, **options):
            assert marker.is_file()
            assert len(processes) == 1 and processes[0].poll() is not None
            record = worker.load_request(root, request_id)
            assert record['attempt'] == attempt and record.get('publication_candidate') is None
            journal = Path(str(app.database) + '-journal')
            database_bytes, journal_bytes = app.database.read_bytes(), journal.read_bytes()
            assert len(journal_bytes) > 512 and journal_bytes[:8] != bytes(8)
            # This counterfactual uses the unchanged real read-only application
            # path. A synthetic result or a merely existing journal cannot pass.
            with pytest.raises(sqlite3.OperationalError) as failure:
                with app.read(workspace):
                    pass
            assert failure.value.sqlite_errorcode == sqlite3.SQLITE_READONLY_ROLLBACK
            assert app.database.read_bytes() == database_bytes
            assert journal.read_bytes() == journal_bytes
            observed.append((request_id, attempt))
            return reconcile(root, request_id, attempt, **options)

        scoped.setattr(worker, '_reconcile_publication', inspect_stopped)
        if stop == 'timeout':
            monotonic = time.monotonic
            scoped.setattr(worker, 'time', SimpleNamespace(
                monotonic=lambda: monotonic() + (100 if marker.exists() else 0),
                sleep=time.sleep))
        result = app.import_file(workspace, source, source_profile=TextProfile(),
            cancelled=lambda: stop == 'cancel' and marker.exists(), timeout=30)

    assert result['state'] == {'cancel': 'cancelled', 'timeout': 'timed_out', 'crash': 'failed'}[stop]
    assert len(observed) == 1 and observed[0][0] == result['request_id']
    assert 'recovered_publication' not in result
    assert app.browse(workspace) == ()
    assert app.database.read_bytes() == before
    with app.read(workspace) as db:
        assert db.execute('PRAGMA query_only').fetchone()[0] == 1
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 0
    record = worker.load_request(app.root, result['request_id'])
    assert record['job'] and record['asset_sha256'] == sha256(original).hexdigest()
    retained = app.assets.resolve(record['asset_sha256'])
    assert retained.read_bytes() == original and source.read_bytes() == original
    source.unlink()
    resumed = app.resume_import(workspace, result['request_id'])
    assert resumed['state'] == 'complete' and resumed['id'] == record['job']
    assert resumed['completed'] == resumed['total'] == 32
    assert retained.read_bytes() == original
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
        receipt = db.execute('SELECT request_id FROM import_publication WHERE revision=?',
                             (resumed['id'],)).fetchone()
        assert tuple(receipt) == (result['request_id'],)


def _request_without_publication(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Stopped request admission')
    record = worker.prepare_request(app.root, workspace, source_file(tmp_path, 'txt'),
        dict(title=None, authors=(), language=None, edition=None, volume=None,
             collections=(), work_id=None, edition_id=None), Config())
    attempt = uuid4().hex
    worker.record_progress(app.root, record['request_id'], attempt=attempt,
                           publication_candidate=None)
    record = worker.load_request(app.root, record['request_id'])
    return app, record, attempt


@pytest.mark.parametrize('replacement', ('missing', 'legacy4', 'legacy5'))
def test_stopped_recovery_cannot_create_or_migrate_at_actual_writer_boundary(
        tmp_path, monkeypatch, replacement):
    from contextlib import closing, contextmanager
    import os
    import sqlite3
    from carr_library import application
    from carr_library.storage.revisions import Storage

    app, record, attempt = _request_without_publication(tmp_path)
    previous_version = 5 if replacement == 'legacy5' else 4
    previous = tmp_path / ('actual-schema-' + str(previous_version) + '.sqlite')
    with closing(Storage(previous, schema_version=previous_version)) as storage:
        storage.check()
    previous_bytes = previous.read_bytes()
    writer = application.exclusive_writer
    entered = []

    @contextmanager
    def change_under_writer(*args, **kwargs):
        with writer(*args, **kwargs) as owner:
            entered.append(True)
            app.database.unlink()
            if replacement != 'missing':
                os.replace(previous, app.database)
            yield owner

    monkeypatch.setattr(application, 'exclusive_writer', change_under_writer)
    expected = sqlite3.OperationalError if replacement == 'missing' else ValueError
    with pytest.raises(expected):
        worker._reconcile_publication(app.root, record['request_id'], attempt, initial=record)
    assert entered == [True]
    assert worker.load_request(app.root, record['request_id']) == record
    assert not Path(str(app.database) + '-journal').exists()
    if replacement == 'missing':
        assert not app.database.exists()
    else:
        assert app.database.read_bytes() == previous_bytes
        with closing(sqlite3.connect(app.database.as_uri() + '?mode=ro', uri=True)) as db:
            assert db.execute('PRAGMA user_version').fetchone()[0] == previous_version


def test_stopped_recovery_obeys_existing_live_writer_ownership(tmp_path):
    from carr_library.ingest.writer_guard import WriterBusy, exclusive_writer

    app, record, attempt = _request_without_publication(tmp_path)
    before = app.database.read_bytes()
    with exclusive_writer(app.root):
        with pytest.raises(WriterBusy):
            worker._reconcile_publication(app.root, record['request_id'], attempt, initial=record)
        assert app.database.read_bytes() == before
    assert worker._reconcile_publication(
        app.root, record['request_id'], attempt, initial=record) is None
    assert app.database.read_bytes() == before
    assert worker.load_request(app.root, record['request_id']) == record


@pytest.mark.parametrize('kind', ('directory', 'hardlink'))
def test_stopped_recovery_preserves_foreign_journal_objects(tmp_path, kind):
    import os
    from carr_library.ingest.writer_guard import WriterGuardError

    app, record, attempt = _request_without_publication(tmp_path)
    before = app.database.read_bytes()
    journal = Path(str(app.database) + '-journal')
    foreign = tmp_path / 'foreign-journal-bytes'
    foreign.write_bytes(b'not a SQLite recovery journal')
    if kind == 'directory':
        journal.mkdir()
    else:
        os.link(foreign, journal)
    with pytest.raises(WriterGuardError):
        worker._reconcile_publication(app.root, record['request_id'], attempt, initial=record)
    assert app.database.read_bytes() == before
    assert foreign.read_bytes() == b'not a SQLite recovery journal'
    assert journal.is_dir() if kind == 'directory' else journal.stat().st_nlink == 2
    assert worker.load_request(app.root, record['request_id']) == record


@pytest.mark.parametrize('change', ('attempt', 'candidate'))
def test_stopped_recovery_validates_attempt_and_candidate_before_writer_admission(
        tmp_path, monkeypatch, change):
    from carr_library import application

    app, record, attempt = _request_without_publication(tmp_path)
    database_before = app.database.read_bytes()
    original = Path(record['source']).read_bytes()
    if change == 'attempt':
        attempt = uuid4().hex
    else:
        record['publication_candidate'] = {'attempt': attempt}
        worker._store(app.root, record['request_id'], record)
    saved_request = worker.load_request(app.root, record['request_id'])
    admitted = []

    def forbidden(*args, **kwargs):
        admitted.append(True)
        raise AssertionError('An invalid stopped request reached writer admission.')

    monkeypatch.setattr(application, 'LibraryApp', forbidden)
    with pytest.raises(ValueError, match='publication'):
        worker._reconcile_publication(
            app.root, record['request_id'], attempt, initial=saved_request)
    assert admitted == []
    assert app.database.read_bytes() == database_before
    assert Path(record['source']).read_bytes() == original
    assert worker.load_request(app.root, record['request_id']) == saved_request


@pytest.mark.parametrize('scope', ('application', 'storage'))
def test_stopped_recovery_admission_requires_explicit_boolean_before_creating_paths(
        tmp_path, scope):
    from carr_library.storage.revisions import CURRENT_SCHEMA_VERSION, Storage

    target = tmp_path / ('not-created-' + scope)
    with pytest.raises(ValueError, match='explicit.*boolean'):
        if scope == 'application':
            LibraryApp(target, require_current_schema=1)
        else:
            Storage(target, schema_version=CURRENT_SCHEMA_VERSION,
                    require_existing_schema=1)
    assert not target.exists()


def test_stopped_recovery_keeps_current_v6_schema_fingerprint_strict(tmp_path):
    from contextlib import closing
    import sqlite3
    from carr_library.storage.revisions import CURRENT_SCHEMA_VERSION

    app, record, attempt = _request_without_publication(tmp_path)
    with closing(sqlite3.connect(app.database)) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == CURRENT_SCHEMA_VERSION
        assert db.execute("SELECT 1 FROM sqlite_master WHERE type='index' "
                          "AND name='page_descriptor_inventory'").fetchone() == (1,)
        db.execute('DROP INDEX page_descriptor_inventory')
        db.commit()
    changed = app.database.read_bytes()
    original = Path(record['source']).read_bytes()
    with pytest.raises(ValueError, match='schema'):
        worker._reconcile_publication(
            app.root, record['request_id'], attempt, initial=record)
    assert app.database.read_bytes() == changed
    assert Path(record['source']).read_bytes() == original
    assert worker.load_request(app.root, record['request_id']) == record
    assert not Path(str(app.database) + '-journal').exists()
