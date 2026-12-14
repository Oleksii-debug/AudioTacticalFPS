"""Synthetic historical evidence and actual SQLite FTS5; no personal data."""
import sqlite3
from types import SimpleNamespace as NS

import pytest
from carr_library.research import topic_search as ts


class Stream:
    def __init__(self, rows, error=None):
        self.rows = iter(rows)
        self.error = error
        self.closed = 0

    def __iter__(self):
        return self

    def __next__(self):
        return next(self.rows)

    def close(self):
        self.closed += 1
        if self.error is not None:
            raise self.error


def evidence(i, *quotes, note='', workspace='w', topic='t'):
    anchors = tuple(NS(identity=NS(workspace=workspace), quote=q) for q in quotes)
    return NS(evidence_id=i, topic_id=topic, anchor=anchors[0], anchors=anchors, note=note)


@pytest.fixture
def make_store():
    databases = []
    def make(rows, close_error=None):
        db = sqlite3.connect(':memory:')
        databases.append(db)
        db.execute('CREATE TABLE research_evidence(workspace,topic,payload,note)')
        db.executemany('INSERT INTO research_evidence VALUES(?,?,?,?)',
                       [('w', 't', 'synthetic', row.note) for row in rows])
        db.execute("INSERT INTO research_evidence VALUES('other','t','foreign','')")
        stream = Stream(rows, close_error)
        return NS(workspace='w', db=db, tree=NS(_ready=lambda: None),
                  iter_saved=lambda topic, cancelled: stream), stream
    yield make
    for db in databases:
        db.close()


class NativeIndex:
    """Use a real SQLite connection, adding only deterministic fault timing."""
    def __init__(self, db, state, *, sql_error=None, close_error=None, foreign_interrupt=False):
        self.db = db
        self.state = state
        self.sql_error = sql_error
        self.close_error = close_error
        self.foreign_interrupt = foreign_interrupt
        self.closed = 0

    def set_progress_handler(self, fn, _interval):
        def progress():
            self.state['native'] = True
            try:
                return 1 if self.foreign_interrupt else fn()
            finally:
                self.state['native'] = False
        self.db.set_progress_handler(progress, 1)

    def execute(self, sql, *args):
        if self.sql_error is not None:
            self.state['sql_failed'] = True
            raise self.sql_error
        return self.db.execute(sql, *args)

    def close(self):
        self.closed += 1
        self.db.close()
        if self.close_error is not None:
            raise self.close_error


def attach(monkeypatch, state, **options):
    index = NativeIndex(sqlite3.connect(':memory:'), state, **options)
    monkeypatch.setattr(ts.sqlite3, 'connect', lambda *a, **k: index)
    return index


@pytest.mark.parametrize('kind', [RuntimeError, KeyboardInterrupt, SystemExit, MemoryError, sqlite3.OperationalError])
def test_native_callback_preserves_first_signal(make_store, monkeypatch, kind):
    store, stream = make_store([evidence('e', 'точний текст')])
    state = {'native': False, 'calls': 0}
    index = attach(monkeypatch, state)
    first = kind('first')
    def cancel():
        if state['native']:
            state['calls'] += 1
            raise first
        return False
    with pytest.raises(BaseException) as caught:
        ts.search_topic(store, 'w', 't', 'текст', cancelled=cancel)
    assert caught.value is first
    assert state['calls'] == 1
    assert stream.closed == index.closed == 1


@pytest.mark.parametrize('later', [True, RuntimeError('late'), KeyboardInterrupt('late')])
def test_unrelated_sql_failure_does_not_poll_callback(make_store, monkeypatch, later):
    store, stream = make_store([evidence('e', 'текст')])
    state = {'native': False, 'sql_failed': False, 'late_calls': 0}
    original = sqlite3.OperationalError('first SQL failure')
    index = attach(monkeypatch, state, sql_error=original)
    def cancel():
        if state['sql_failed']:
            state['late_calls'] += 1
            if isinstance(later, BaseException):
                raise later
            return later
        return False
    with pytest.raises(BaseException) as caught:
        ts.search_topic(store, 'w', 't', 'текст', cancelled=cancel)
    assert caught.value is original
    assert state['late_calls'] == 0
    assert stream.closed == index.closed == 1


def test_unowned_native_interrupt_is_not_labelled_cancelled(make_store, monkeypatch):
    store, stream = make_store([evidence('e', 'текст')])
    index = attach(monkeypatch, {'native': False}, foreign_interrupt=True)
    with pytest.raises(BaseException) as caught:
        ts.search_topic(store, 'w', 't', 'текст')
    assert caught.value.sqlite_errorcode == sqlite3.SQLITE_INTERRUPT
    assert stream.closed == index.closed == 1


def test_real_cancellation_is_timeout(make_store, monkeypatch):
    store, stream = make_store([evidence('e', 'текст')])
    state = {'native': False}
    index = attach(monkeypatch, state)
    with pytest.raises(TimeoutError):
        ts.search_topic(store, 'w', 't', 'текст', cancelled=lambda: state['native'])
    assert stream.closed == index.closed == 1


@pytest.mark.parametrize('kind', [OSError, MemoryError, KeyboardInterrupt, SystemExit])
def test_connect_failure_closes_source(make_store, monkeypatch, kind):
    store, stream = make_store([evidence('e', 'текст')])
    first = kind('connect')
    def fail(*args, **kwargs):
        raise first
    monkeypatch.setattr(ts.sqlite3, 'connect', fail)
    with pytest.raises(BaseException) as caught:
        ts.search_topic(store, 'w', 't', 'текст')
    assert caught.value is first
    assert stream.closed == 1


@pytest.mark.parametrize('source_fails,index_fails', [(True, False), (False, True), (True, True)])
def test_cleanup_preserves_search_failure(make_store, monkeypatch, source_fails, index_fails):
    source_error = OSError('source cleanup') if source_fails else None
    index_error = OSError('index cleanup') if index_fails else None
    store, stream = make_store([evidence('e', 'текст')], source_error)
    first = sqlite3.OperationalError('first SQL failure')
    index = attach(monkeypatch, {'native': False}, sql_error=first, close_error=index_error)
    with pytest.raises(BaseException) as caught:
        ts.search_topic(store, 'w', 't', 'текст')
    assert caught.value is first
    assert stream.closed == index.closed == 1
    assert len(caught.value.__notes__) == int(source_fails) + int(index_fails)


@pytest.mark.parametrize('source_fails,index_fails', [(True, False), (False, True), (True, True)])
def test_cleanup_on_success_still_closes_both(make_store, monkeypatch, source_fails, index_fails):
    source_error = OSError('source cleanup') if source_fails else None
    index_error = OSError('index cleanup') if index_fails else None
    store, stream = make_store([evidence('e', 'текст')], source_error)
    index = attach(monkeypatch, {'native': False}, close_error=index_error)
    with pytest.raises(OSError) as caught:
        ts.search_topic(store, 'w', 't', 'текст')
    assert caught.value is (source_error or index_error)
    assert stream.closed == index.closed == 1


def test_unicode_exact_evidence_quote_and_note_are_distinct(make_store):
    first = evidence('a', 'Cafe\u0301 — джерело', note='unrelated')
    second = evidence('b', 'other material', note='Café — джерело')
    store, stream = make_store([first, second])
    hits = ts.search_topic(store, 'w', 't', 'Café')
    assert len(hits) == 1 and hits[0].evidence is first
    assert hits[0].evidence.anchor.quote == 'Cafe\u0301 — джерело'
    assert hits[0].matched_field == 'quote' and stream.closed == 1
    store, _ = make_store([first, second])
    hits = ts.search_topic(store, 'w', 't', 'Café', field='note')
    assert len(hits) == 1 and hits[0].evidence is second
    assert hits[0].matched_field == 'note'


def test_no_cross_page_phrase_or_cross_workspace(make_store):
    store, _ = make_store([evidence('a', 'alpha', 'beta'), evidence('b', 'alpha beta')])
    assert [h.evidence.evidence_id for h in ts.search_topic(store, 'w', 't', 'alpha beta')] == ['b']
    store, _ = make_store([evidence('a', 'alpha beta', workspace='other')])
    with pytest.raises(ValueError, match='cross-scope'):
        ts.search_topic(store, 'w', 't', 'alpha beta')


@pytest.mark.parametrize('boundary', ['source', 'index'])
@pytest.mark.parametrize('signal', ['stop', 'deadline'])
def test_final_cleanup_observes_stop_or_deadline(make_store, monkeypatch, boundary, signal):
    item = evidence('e', 'точний текст')
    state = {'stop': False, 'time': 100.0}

    def run(armed):
        store, stream = make_store([item])
        with monkeypatch.context() as patch:
            patch.setattr(ts, 'monotonic', lambda: state['time'])
            index = attach(patch, state)
            target = stream if boundary == 'source' else index
            close = target.close

            def final_close():
                close()
                if armed:
                    if signal == 'stop':
                        state['stop'] = True
                    else:
                        state['time'] += 10.0

            target.close = final_close
            try:
                return ts.search_topic(store, 'w', 't', 'текст', timeout=5.0,
                                       cancelled=lambda: state['stop'])
            finally:
                assert stream.closed == index.closed == 1
                assert store.db.execute('SELECT count(*) FROM research_evidence').fetchone() == (2,)

    with pytest.raises(TimeoutError, match='cancelled or timed out'):
        run(True)
    state['stop'] = False
    hits = run(False)
    assert len(hits) == 1 and hits[0].evidence is item


@pytest.mark.parametrize('primary', ['search', 'cleanup'])
def test_primary_error_is_not_reclassified_after_final_cleanup(make_store, monkeypatch, primary):
    store, stream = make_store([evidence('e', 'текст')])
    state = {'stop': False, 'late_polls': 0}
    error = OSError('original failure')
    index = attach(monkeypatch, state, sql_error=error if primary == 'search' else None)
    close = stream.close

    def close_source():
        close()
        state['stop'] = True
        if primary == 'cleanup':
            raise error

    stream.close = close_source

    def cancelled():
        if state['stop']:
            state['late_polls'] += 1
        return state['stop']

    with pytest.raises(OSError) as exc:
        ts.search_topic(store, 'w', 't', 'текст', cancelled=cancelled)
    assert exc.value is error
    assert state['late_polls'] == 0
    assert stream.closed == index.closed == 1
