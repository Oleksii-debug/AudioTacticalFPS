"""Real SQLite FTS5 control failures must retain their original identity."""
from hashlib import sha256
import sqlite3

import pytest

from carr_library.search import thematic as t


def page(raw='railway archive — Київ'):
    return t.Passage('w', 'work', 'edition', 'revision', 'page', 1,
                     0, len(raw), raw, sha256(raw.encode()).hexdigest())


@pytest.mark.parametrize('kind', [RuntimeError, KeyboardInterrupt, SystemExit,
                                  MemoryError, sqlite3.OperationalError])
def test_actual_native_callback_retains_first_exception(monkeypatch, kind):
    connect = sqlite3.connect
    error = kind('original callback failure')
    inside = False
    calls = []
    closed = []

    class Observed(sqlite3.Connection):
        def set_progress_handler(self, callback, n):
            def observed():
                nonlocal inside
                inside = True
                try:
                    return callback()
                finally:
                    inside = False
            # Keep genuine native SQLite VM execution, make its first progress
            # invocation deterministic even on a tiny synthetic FTS document.
            return super().set_progress_handler(observed, 1)

        def close(self):
            closed.append(True)
            return super().close()

    def cancelled():
        if inside:
            calls.append(True)
            raise error
        return False

    monkeypatch.setattr(sqlite3, 'connect',
                        lambda *a, **kw: connect(*a, factory=Observed, **kw))
    with pytest.raises(kind) as caught:
        t.search('w', [page()], 'railway', cancelled=cancelled)
    assert caught.value is error
    assert len(calls) == 1
    assert closed == [True]


def test_unowned_real_sqlite_interrupt_is_not_user_stop(monkeypatch):
    connect = sqlite3.connect

    class IndependentlyInterrupted(sqlite3.Connection):
        def set_progress_handler(self, callback, n):
            return super().set_progress_handler(lambda: 1, 1)

    monkeypatch.setattr(sqlite3, 'connect',
                        lambda *a, **kw: connect(*a, factory=IndependentlyInterrupted, **kw))
    with pytest.raises(sqlite3.OperationalError) as caught:
        t.search('w', [page()], 'railway')
    assert caught.value.sqlite_errorcode == sqlite3.SQLITE_INTERRUPT


def test_native_owned_stop_remains_timeout(monkeypatch):
    connect = sqlite3.connect
    inside = False

    class Observed(sqlite3.Connection):
        def set_progress_handler(self, callback, n):
            def observed():
                nonlocal inside
                inside = True
                try:
                    return callback()
                finally:
                    inside = False
            return super().set_progress_handler(observed, 1)

    monkeypatch.setattr(sqlite3, 'connect',
                        lambda *a, **kw: connect(*a, factory=Observed, **kw))
    with pytest.raises(TimeoutError):
        t.search('w', [page()], 'railway', cancelled=lambda: inside)


@pytest.mark.parametrize('kind', [RuntimeError, KeyboardInterrupt, SystemExit, MemoryError])
def test_cleanup_after_primary_failure_preserves_identity(monkeypatch, kind):
    connect = sqlite3.connect
    error = kind('first source failure')
    closes = []

    class CloseFails(sqlite3.Connection):
        def close(self):
            super().close()
            closes.append(True)
            raise OSError('secondary close failure')

    def source():
        yield page()
        raise error

    monkeypatch.setattr(sqlite3, 'connect',
                        lambda *a, **kw: connect(*a, factory=CloseFails, **kw))
    with pytest.raises(kind) as caught:
        t.search('w', source(), 'railway')
    assert caught.value is error
    assert closes == [True]
    assert any('temporary index' in n for n in error.__notes__)


def test_cleanup_failure_after_success_is_reported(monkeypatch):
    connect = sqlite3.connect

    class CloseFails(sqlite3.Connection):
        def close(self):
            super().close()
            raise OSError('close failure')

    monkeypatch.setattr(sqlite3, 'connect',
                        lambda *a, **kw: connect(*a, factory=CloseFails, **kw))
    with pytest.raises(OSError, match='close failure'):
        t.search('w', [page()], 'railway')


@pytest.mark.parametrize('later', [True, RuntimeError('late callback failure')])
def test_active_sql_failure_does_not_poll_stop_again(monkeypatch, later):
    original = sqlite3.OperationalError('primary source read failure')
    calls = []

    def cancelled():
        calls.append(True)
        if len(calls) == 1:
            return False
        if isinstance(later, BaseException):
            raise later
        return later

    def failing_search(*args, cancelled, **kwargs):
        assert cancelled() is False
        raise original

    monkeypatch.setattr(t, 'search', failing_search)
    with pytest.raises(sqlite3.OperationalError) as caught:
        t.search_active(None, 'w', {'edition': 'work'}, 'railway', cancelled=cancelled)
    assert caught.value is original
    assert calls == [True]


def test_success_does_not_change_quote_or_source_hash():
    raw = 'Cafe\u0301 — Київ. Railway archive.'
    source = page(raw)
    hit, = t.search('w', [source], 'railway')
    assert hit['raw_quote'] == raw
    assert hit['page_sha256'] == sha256(raw.encode()).hexdigest()
    assert hit['revision_id'] == source.revision_id
