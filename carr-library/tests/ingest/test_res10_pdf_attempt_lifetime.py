"""A Stop callback is scoped to one attempt, not the retained job."""
from contextlib import contextmanager
import sqlite3
from types import SimpleNamespace

import pytest
from carr_library.ingest.file_pdf_ingest import FilePdfIngest


@pytest.fixture
def harness(monkeypatch):
    obj = object.__new__(FilePdfIngest)
    idle = lambda: False
    obj._cancelled = idle
    obj.profile = SimpleNamespace(maximum_checkpoint_bytes=1024)
    db = sqlite3.connect(':memory:')
    db.row_factory = sqlite3.Row
    db.execute('CREATE TABLE job(id TEXT PRIMARY KEY, workspace, edition, asset, config, count, expected_active, state, error)')
    db.execute('CREATE TABLE checkpoint(job, ordinal, payload, digest)')
    obj.db = db
    def job(workspace, key):
        return db.execute('SELECT * FROM job WHERE workspace=? AND id=?', (workspace,key)).fetchone()
    def set_state(key, state, error=None):
        db.execute('UPDATE job SET state=?, error=? WHERE id=?', (state,error,key))
    def failure(key, state, error, primary, **kwargs):
        with db:
            set_state(key, state, error)
    @contextmanager
    def opened(*args, **kwargs):
        yield None, [None, None], SimpleNamespace(digest='asset')
    obj._job = job
    obj._set = set_state
    obj._record_failure = failure
    obj.inspect = lambda workspace, key: dict(job(workspace,key))
    obj._active = lambda *_: None
    obj._path = lambda *_: 'unused.pdf'
    obj._settings = lambda _: 'settings'
    obj._open = opened
    obj._published = lambda _: False
    obj._rows = lambda key: db.execute('SELECT * FROM checkpoint WHERE job=? ORDER BY ordinal', (key,))
    obj._record = lambda saved, row, ordinal: {'raw_text':'Ґанок'}
    obj._eligible = lambda _: True
    obj.transaction = lambda: db
    try:
        yield obj, idle, opened
    finally:
        db.close()


@pytest.mark.parametrize('point', ['close', 'transaction_entry', 'after_insert'])
def test_start_stop_does_not_admit_job(harness, point):
    obj, _, opened = harness
    stop = False
    def cancel(): return stop
    if point == 'close':
        @contextmanager
        def stopped(*a, **kw):
            nonlocal stop
            with opened(*a, **kw) as result:
                yield result
            stop = True
        obj._open = stopped
    elif point == 'transaction_entry':
        @contextmanager
        def stopped():
            nonlocal stop
            with obj.db:
                stop = True
                yield
        obj.transaction = stopped
    else:
        get_job = obj._job
        def stopped(*a):
            nonlocal stop
            result = get_job(*a)
            stop = True
            return result
        obj._job = stopped
    with pytest.raises(InterruptedError):
        obj.start('library','edition','root','file.pdf', cancelled=cancel)
    assert obj.db.execute('SELECT count(*) FROM job').fetchone()[0] == 0


def test_start_without_stop_admits_one_job(harness):
    obj, _, _ = harness
    key = obj.start('library','edition','root','file.pdf')
    assert key == obj.start('library','edition','root','file.pdf')
    assert obj.db.execute('SELECT count(*) FROM job').fetchone()[0] == 1


def seed(obj):
    key = obj.start('library','edition','root','file.pdf')
    with obj.db:
        obj.db.execute('INSERT INTO checkpoint VALUES(?,?,?,?)', (key,1,'{}','digest'))
    return key


def test_same_instance_retry_after_cancel_keeps_checkpoint(harness):
    obj, idle, _ = harness
    key = seed(obj)
    stop = lambda: True
    assert obj.run('library',key,'root','file.pdf',cancelled=stop)['state'] == 'cancelled'
    obj.retry('library', key)
    assert obj._cancelled is idle
    assert obj.inspect('library',key)['state'] == 'pending'
    assert obj.db.execute('SELECT count(*) FROM checkpoint').fetchone()[0] == 1


@pytest.mark.parametrize('mode', ['failure', 'already_terminal', 'recovered'])
def test_attempt_releases_callback_on_all_exit_paths(harness, mode):
    obj, idle, _ = harness
    key = seed(obj)
    callback = lambda: False
    if mode == 'failure':
        def fail(*a): raise ValueError('synthetic source failure')
        obj._settings = fail
        with pytest.raises(ValueError, match='synthetic source failure'):
            obj.run('library',key,'root','file.pdf',cancelled=callback)
        assert obj.inspect('library',key)['state'] == 'failed'
    else:
        if mode == 'already_terminal':
            with obj.db:
                obj._set(key,'cancelled')
            expected = 'cancelled'
        else:
            obj._published = lambda _: True
            obj._active = lambda *_: key
            expected = 'complete'
        assert obj.run('library',key,'root','file.pdf',cancelled=callback)['state'] == expected
    assert obj._cancelled is idle
