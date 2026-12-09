"""Notebook search must preserve first failure and release both owned resources."""
import sqlite3
from types import SimpleNamespace as NS

import pytest
from carr_library.research import notebook_search as nb


class Source:
    def __init__(self, cursor, error):
        self.cursor, self.error, self.closed = cursor, error, 0

    def __iter__(self):
        return iter(self.cursor)

    def close(self):
        self.closed += 1
        self.cursor.close()
        if self.error is not None:
            raise self.error


class SourceDB:
    def __init__(self, db, error):
        self.db, self.error, self.source = db, error, None

    def execute(self, sql, *args):
        cursor = self.db.execute(sql, *args)
        if 'ORDER BY e.topic,e.id' in sql:
            self.source = Source(cursor, self.error)
            return self.source
        return cursor


class NativeIndex:
    def __init__(self, db, state, *, sql_error=None, close_error=None, external=False):
        self.db, self.state = db, state
        self.sql_error, self.close_error, self.external = sql_error, close_error, external
        self.closed = 0

    def set_progress_handler(self, fn, interval):
        def progress():
            self.state['native'] = True
            try:
                return 1 if self.external else fn()
            finally:
                self.state['native'] = False
        self.db.set_progress_handler(progress, 1)

    def execute(self, sql, *args):
        if self.sql_error is not None:
            self.state['failed'] = True
            raise self.sql_error
        return self.db.execute(sql, *args)

    def close(self):
        self.closed += 1
        self.db.close()
        if self.close_error is not None:
            raise self.close_error


@pytest.fixture
def make(monkeypatch):
    connections = []
    def build(*, source_error=None, connect_error=None, **options):
        db = sqlite3.connect(':memory:')
        db.execute('CREATE TABLE research_evidence(workspace,topic,id,payload,note)')
        # A foreign row must never enter this empty selected workspace.
        db.execute("INSERT INTO research_evidence VALUES('other','t','e','secret','secret')")
        connections.append(db)
        source_db = SourceDB(db, source_error)
        store = NS(workspace='w', tree=NS(_ready=lambda: None), db=source_db)
        state = {'native': False, 'failed': False, 'late_calls': 0}
        native = NativeIndex(sqlite3.connect(':memory:'), state, **options)
        connections.append(native.db)
        def connect(*args, **kwargs):
            if connect_error is not None:
                raise connect_error
            return native
        monkeypatch.setattr(nb.sqlite3, 'connect', connect)
        return store, native, state
    yield build
    for db in connections:
        db.close()


def search(store, cancelled=lambda: False):
    return nb.search_notebook(store, 'w', 'точний текст', include_archived=True,
                              cancelled=cancelled)


@pytest.mark.parametrize('later', [True, RuntimeError('late'), KeyboardInterrupt('late')])
def test_sql_failure_never_polls_cancellation_after_failure(make, later):
    first = sqlite3.OperationalError('first SQL failure')
    store, native, state = make(sql_error=first)
    def cancelled():
        if state['failed']:
            state['late_calls'] += 1
            if isinstance(later, BaseException):
                raise later
            return later
        return False
    with pytest.raises(BaseException) as caught:
        search(store, cancelled)
    assert caught.value is first
    assert state['late_calls'] == 0
    assert store.db.source.closed == native.closed == 1


@pytest.mark.parametrize('source_fails,index_fails', [(True, False), (False, True), (True, True)])
@pytest.mark.parametrize('failure_type', [sqlite3.OperationalError, KeyboardInterrupt])
def test_cleanup_preserves_primary_failure(make, source_fails, index_fails, failure_type):
    source_error = OSError('source cleanup') if source_fails else None
    index_error = OSError('index cleanup') if index_fails else None
    first = failure_type('first failure')
    store, native, _ = make(sql_error=first, source_error=source_error, close_error=index_error)
    with pytest.raises(BaseException) as caught:
        search(store)
    assert caught.value is first
    assert store.db.source.closed == native.closed == 1
    assert len(caught.value.__notes__) == int(source_fails) + int(index_fails)


@pytest.mark.parametrize('source_fails,index_fails', [(True, False), (False, True), (True, True)])
def test_cleanup_failure_on_success_still_closes_both(make, source_fails, index_fails):
    source_error = OSError('source cleanup') if source_fails else None
    index_error = OSError('index cleanup') if index_fails else None
    store, native, _ = make(source_error=source_error, close_error=index_error)
    with pytest.raises(OSError) as caught:
        search(store)
    assert caught.value is (source_error or index_error)
    assert store.db.source.closed == native.closed == 1
    assert len(getattr(caught.value, '__notes__', [])) == int(source_fails and index_fails)


@pytest.mark.parametrize('failure_type', [OSError, MemoryError, KeyboardInterrupt])
def test_connect_failure_preserves_first_failure_and_closes_source(make, failure_type):
    first = failure_type('connect')
    store, native, _ = make(connect_error=first, source_error=OSError('source cleanup'))
    with pytest.raises(BaseException) as caught:
        search(store)
    assert caught.value is first
    assert store.db.source.closed == 1 and native.closed == 0
    assert len(caught.value.__notes__) == 1


@pytest.mark.parametrize('failure_type', [RuntimeError, KeyboardInterrupt, sqlite3.OperationalError])
def test_native_callback_failure_is_preserved_even_if_cleanup_fails(make, failure_type):
    first = failure_type('native callback')
    store, native, state = make(source_error=OSError('source cleanup'))
    def cancelled():
        if state['native']:
            raise first
        return False
    with pytest.raises(BaseException) as caught:
        search(store, cancelled)
    assert caught.value is first
    assert store.db.source.closed == native.closed == 1
    assert len(caught.value.__notes__) == 1


@pytest.mark.parametrize('external', [False, True])
def test_existing_interrupt_timeout_contract(make, external):
    store, native, state = make(external=external)
    with pytest.raises(TimeoutError) as caught:
        search(store, lambda: state['native'] and not external)
    assert caught.value.__cause__.sqlite_errorcode == sqlite3.SQLITE_INTERRUPT
    assert store.db.source.closed == native.closed == 1


def test_empty_selected_scope_remains_empty(make):
    store, native, _ = make()
    result = search(store)
    assert result.hits == () and result.total_matches == result.evidence_scanned == 0
    assert store.db.source.closed == native.closed == 1
