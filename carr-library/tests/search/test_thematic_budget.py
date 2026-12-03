"""Cancellation must not be reported as a successful search."""
from dataclasses import replace
from hashlib import sha256

import pytest
from carr_library.search import thematic


def page(raw='railway bridge'):
    return thematic.Passage('A', 'work', 'edition', 'rev', 'p', 2,
                            0, len(raw), raw, sha256(raw.encode()).hexdigest())


@pytest.mark.parametrize('limit', [True, 1.5, 0, 101])
def test_invalid_limit(limit):
    with pytest.raises(ValueError):
        thematic.search('A', [page()], 'railway', limit=limit)


@pytest.mark.parametrize('timeout', [True, 0, -1, float('nan'), float('inf'), 61])
def test_invalid_timeout(timeout):
    with pytest.raises(ValueError):
        thematic.search('A', [page()], 'railway', timeout=timeout)


@pytest.mark.parametrize('query', ['railway\x00bridge', 'railway\ud800'])
def test_invalid_query(query):
    with pytest.raises(ValueError):
        thematic.search('A', [page()], query)


def test_cancel_before_empty_scope():
    with pytest.raises(TimeoutError):
        thematic.search('A', [], 'railway', cancelled=lambda: True)


def test_cancel_while_consuming_scope():
    stop = False

    def passages():
        nonlocal stop
        yield page()
        stop = True

    with pytest.raises(TimeoutError):
        thematic.search('A', passages(), 'absent', cancelled=lambda: stop)


def test_timeout_after_last_input(monkeypatch):
    now = 0.0
    monkeypatch.setattr(thematic, 'monotonic', lambda: now, raising=False)

    def passages():
        nonlocal now
        yield page()
        now = 10.0

    with pytest.raises(TimeoutError):
        thematic.search('A', passages(), 'railway', timeout=1)


def test_native_progress_interrupt(monkeypatch):
    connect = thematic.sqlite3.connect
    calls = []

    class ObservedConnection(thematic.sqlite3.Connection):
        def set_progress_handler(self, callback, n):
            def wrapped():
                calls.append(True)
                return callback()
            return super().set_progress_handler(wrapped, n)

    monkeypatch.setattr(thematic.sqlite3, 'connect',
                        lambda *a, **kw: connect(*a, factory=ObservedConnection, **kw))
    with pytest.raises(TimeoutError):
        thematic.search('A', (replace(page(), passage_id=str(i)) for i in range(1000)), 'railway',
                        cancelled=lambda: bool(calls))
    assert calls


def test_success_preserves_raw_quote_and_score():
    p = page('Café. Railway bridge.')
    expected = thematic.search('A', [p], 'railway')
    assert thematic.search('A', [p], 'railway', timeout=60) == expected
    assert expected[0]['raw_quote'] == p.raw_page


# The semantic fallback boundary must distinguish a real capacity exhaustion
# from an invalid configuration, a damaged tokenizer, or an arbitrary error.
def _semantic_adapter(monkeypatch, route):
    from contextlib import closing
    from types import SimpleNamespace
    import sqlite3
    from carr_library import semantic
    from carr_library.search import pagination, semantic_windows

    ranker = object.__new__(semantic.OfflineSemanticRanker)
    ranker.tokenizer = object()
    calls, statuses = [], []
    stopped = [False]

    def lexical(*args, **kwargs):
        calls.append('lexical')
        return []

    def check():
        if stopped[0]:
            raise TimeoutError('stopped')

    if route == 'snapshot':
        monkeypatch.setattr(semantic, 'search_active', lexical)
        def run(query='railway'):
            with closing(sqlite3.connect(':memory:')) as db:
                db.execute('CREATE TABLE active_page(id,workspace,edition,revision,asset,'
                           'ordinal,physical,printed,verified,raw,digest)')
                raw = 'railway bridge'
                db.execute('INSERT INTO active_page VALUES(1,?,?,?,?,1,2,NULL,0,?,?)',
                           ('A', 'edition', 'rev', 'a'*64, raw, sha256(raw.encode()).hexdigest()))
                return semantic.search_snapshot(db, 'A', {'edition':'work'}, query, ranker,
                                                cancelled=lambda: stopped[0], on_status=statuses.append)
        def inject(fn):
            monkeypatch.setattr(semantic, 'search_windowed', fn)
    else:
        monkeypatch.setattr(thematic, 'search', lexical)
        budget = SimpleNamespace(check=check, stopped=lambda: stopped[0], remaining=lambda: 5.0)
        def run(query='railway'):
            return pagination._rank('A', [page()], {}, query, 'semantic', 20,
                                    budget, ranker, None, statuses.append)
        def inject(fn):
            monkeypatch.setattr(semantic_windows, 'search_windowed', fn)
    return SimpleNamespace(run=run, inject=inject, ranker=ranker, calls=calls,
                           statuses=statuses, stopped=stopped)


@pytest.mark.parametrize('route', ['snapshot', 'paged'])
@pytest.mark.parametrize('error_type, message', [
    (ValueError, 'backend budget configuration is corrupt'),
    (ValueError, 'invalid semantic window scope or budget'),
    (ValueError, 'semantic window tokenizer state is corrupt'),
    (ValueError, 'unverified or foreign passage'),
    (RuntimeError, 'backend budget failure'),
    (TimeoutError, 'semantic window cancelled'),
])
def test_untyped_semantic_failure_never_degrades(monkeypatch, route, error_type, message):
    adapter = _semantic_adapter(monkeypatch, route)
    error = error_type(message)

    def fail(*args, **kwargs):
        raise error

    adapter.inject(fail)
    with pytest.raises(error_type) as caught:
        adapter.run()
    assert caught.value is error
    assert adapter.calls == adapter.statuses == []


@pytest.mark.parametrize('route', ['snapshot', 'paged'])
def test_invalid_semantic_scope_is_not_capacity(monkeypatch, route):
    adapter = _semantic_adapter(monkeypatch, route)
    adapter.ranker.tokenizer = None
    with pytest.raises(ValueError, match='invalid semantic window scope or budget'):
        adapter.run()
    assert adapter.calls == adapter.statuses == []


class _CompleteTokenizer:
    truncation = padding = None

    def encode(self, text, *, add_special_tokens):
        from types import SimpleNamespace
        assert add_special_tokens is True
        n = len(text)
        return SimpleNamespace(ids=list(range(n+2)), offsets=[(0,0)]
                               + [(i,i+1) for i in range(n)] + [(0,0)],
                               special_tokens_mask=[1]+[0]*n+[1], overflowing=[])


@pytest.mark.parametrize('route', ['snapshot', 'paged'])
def test_real_overlong_query_still_degrades(monkeypatch, route):
    adapter = _semantic_adapter(monkeypatch, route)
    adapter.ranker.tokenizer = _CompleteTokenizer()
    assert adapter.run('a'*127) == []
    assert adapter.calls == ['lexical'] and len(adapter.statuses) == 1


@pytest.mark.parametrize('route', ['snapshot', 'paged'])
def test_cancellation_precedes_capacity_fallback_status(monkeypatch, route):
    from carr_library.search.semantic_windows import SemanticCapacityExceeded
    adapter = _semantic_adapter(monkeypatch, route)

    def fail(*args, **kwargs):
        adapter.stopped[0] = True
        raise SemanticCapacityExceeded('query exceeds model token budget')

    adapter.inject(fail)
    with pytest.raises(TimeoutError):
        adapter.run()
    assert adapter.calls == adapter.statuses == []


def test_window_capacity_has_specific_type_and_invalid_input_does_not():
    from carr_library.search.semantic_windows import SemanticCapacityExceeded, source_windows
    tokenizer = _CompleteTokenizer()
    with pytest.raises(SemanticCapacityExceeded, match='budget'):
        source_windows(tokenizer, 'x'*127, max_windows=1)
    with pytest.raises(SemanticCapacityExceeded, match='budget'):
        source_windows(tokenizer, 'x'*200001)
    for raw, limit in [('', 1), ('bad\x00text', 1), ('valid', 0), ('valid', True)]:
        with pytest.raises(ValueError) as caught:
            source_windows(tokenizer, raw, max_windows=limit)
        assert not isinstance(caught.value, SemanticCapacityExceeded)
