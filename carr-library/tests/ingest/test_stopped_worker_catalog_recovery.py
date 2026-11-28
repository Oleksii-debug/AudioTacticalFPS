"""Real stopped-import rollback recovery before returning to read-only users.

The test injects only a phase hold after the actual canonical stage_revision
writes. The current isolated bootstrap, owned process, parser, journal, catalog
publisher, native termination, receipt reconciler and same-request resume run.
"""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import capture_process
from carr_library.ingest import worker
from carr_library.ingest.source_profiles import OriginalTextProfile


@pytest.mark.parametrize('terminal', ('cancelled', 'timed_out', 'failed'))
def test_stopped_worker_recovers_hot_catalog_before_read_only_browse(tmp_path, monkeypatch, terminal):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Real interrupted catalog')
    source = tmp_path / 'original.txt'
    fields = [f'Historical recovery field {index:03d} ' + 'x' * 1024 for index in range(256)]
    fields[-1] = 'Historical recovery field 255 exact original quotation Україна'
    payload = '\f'.join(fields).encode('utf-8')
    source.write_bytes(payload)
    profile = OriginalTextProfile(len(payload), 2048, 300)
    ready = tmp_path / 'real-stage-completed.json'
    original_start = capture_process.start_owned_process
    original_reconcile = worker._reconcile_publication
    processes, streams, observed = [], [], []
    phase = """
import json,os,time
from pathlib import Path
from carr_library.storage.revisions import Storage
_actual_stage = Storage.stage_revision
def held_stage(self, *args, **kwargs):
    self.db.execute('PRAGMA cache_size=1')
    result = _actual_stage(self, *args, **kwargs)
    assert self.db.in_transaction
    database = Path(self.db.execute('PRAGMA database_list').fetchone()[2])
    journal = Path(str(database) + '-journal')
    assert journal.is_file() and journal.stat().st_size > 512
    ready_path = Path(READY)
    pending_path = ready_path.with_suffix('.pending')
    pending_path.write_text(json.dumps({
        'revision': args[2],
        'pages': self.db.execute('SELECT count(*) FROM page WHERE revision=?', (args[2],)).fetchone()[0],
        'receipts': self.db.execute('SELECT count(*) FROM import_publication').fetchone()[0],
        'transaction': self.db.in_transaction,
    }), encoding='utf-8')
    pending_path.replace(ready_path)
    if TERMINAL == 'failed':
        os._exit(73)
    while True:
        time.sleep(.01)
Storage.stage_revision = held_stage
""".replace('READY', repr(str(ready))).replace('TERMINAL', repr(terminal))

    def start(arguments, **options):
        actual = list(arguments)
        position = actual.index('-c') + 1
        suffix = "runpy.run_module('carr_library.ingest.worker',run_name='__main__')"
        assert actual[position].endswith(suffix), 'Use the exact current isolated import bootstrap.'
        assert '-I' in actual and '-B' in actual
        actual[position] = actual[position][:-len(suffix)] + 'exec(' + repr(phase) + '); ' + suffix
        streams.extend((options['stdin_file'], options['stdout'], options['stderr']))
        process = original_start(actual, **options)
        processes.append(process)
        return process

    def reconcile(root, request_id, attempt, *, initial=None):
        assert len(processes) == 1 and processes[0].poll() is not None
        assert all(stream.closed for stream in streams), 'The actual owned child and IO must settle first.'
        current = worker.load_request(root, request_id)
        assert current['attempt'] == attempt and current.get('publication_candidate') is None
        details = json.loads(ready.read_text(encoding='utf-8'))
        assert details == dict(revision=current['job'], pages=256, receipts=0, transaction=True)
        # This is an actual hot rollback journal, not merely a journal filename.
        # A read-only connection cannot recover its uncommitted database pages.
        with closing(sqlite3.connect(app.database.as_uri() + '?mode=ro',
                                     uri=True, isolation_level=None, timeout=0)) as db:
            with pytest.raises(sqlite3.OperationalError) as failure:
                db.execute('PRAGMA user_version').fetchone()
        assert failure.value.sqlite_errorcode == sqlite3.SQLITE_READONLY_ROLLBACK
        before = (app.root / 'import-requests' / (request_id + '.json')).read_bytes()
        result = original_reconcile(root, request_id, attempt, initial=initial)
        assert result is None, 'An uncommitted stage cannot become a successful receipt.'
        assert (app.root / 'import-requests' / (request_id + '.json')).read_bytes() == before
        observed.append(details)
        return result

    monkeypatch.setattr(capture_process, 'start_owned_process', start)
    monkeypatch.setattr(worker, '_reconcile_publication', reconcile)
    stopped = app.import_file(workspace, source, source_profile=profile,
        timeout=30,
        cancelled=lambda: terminal == 'cancelled' and ready.exists())
    assert stopped['state'] == terminal and len(observed) == 1, (stopped, observed)
    record = worker.load_request(app.root, stopped['request_id'])
    assert record['state'] == terminal and record['result'] == stopped
    assert app.browse(workspace) == ()
    with app.read(workspace) as db:
        assert db.execute('SELECT name FROM workspace_meta WHERE workspace=?', (workspace,)).fetchone()[0] == 'Real interrupted catalog'
        for table in ('revision', 'page', 'sealed', 'active', 'indexed', 'import_publication'):
            assert db.execute('SELECT count(*) FROM ' + table).fetchone()[0] == 0
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    # Retained source and genuine journal checkpoints remain resumable under the
    # same current request/job. No original path or previous native attempt runs.
    with closing(sqlite3.connect((app.root / 'imports.sqlite').as_uri() + '?mode=ro',
                                 uri=True, isolation_level=None)) as db:
        assert db.execute('SELECT count(*) FROM checkpoint').fetchone()[0] == 256
    source.unlink()
    monkeypatch.setattr(capture_process, 'start_owned_process', original_start)
    monkeypatch.setattr(worker, '_reconcile_publication', original_reconcile)
    resumed = app.resume_import(workspace, stopped['request_id'], timeout=30)
    assert resumed['state'] == 'complete' and resumed['id'] == record['job']
    assert resumed['completed'] == resumed['total'] == 256
    hit = app.search(workspace, fields[-1])[0]
    assert app.copy(workspace, hit.ref, hit.revision, 'quote') == fields[-1]
    assert app.close_search() is True
