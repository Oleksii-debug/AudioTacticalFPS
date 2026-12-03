"""Saved query admission; actual SQLite, synthetic historical-store boundary."""
from contextlib import contextmanager
from dataclasses import replace
import sqlite3
from types import SimpleNamespace as NS

import pytest
from carr_library.research import saved_topic_query as saved
from carr_library.research.query_manager import QueryManager
from carr_library.research.topic_tree import TopicTree


@pytest.fixture
def scope():
    db = sqlite3.connect(':memory:')
    db.executescript('''PRAGMA foreign_keys=ON;
        CREATE TABLE research_topic(workspace,id,parent,name,position,archived);
        CREATE TABLE research_saved_query(workspace,topic,id,name,query,field,result_limit,archived);
        CREATE TABLE research_evidence(workspace,topic,id,payload,note);''')
    db.execute('BEGIN')
    for ws, topic in [('a', 't'), ('b', 't'), ('a', 'other')]:
        TopicTree(db, ws).create(topic, topic)
    store = NS(db=db, workspace='a', tree=TopicTree(db, 'a'))
    q = saved.SavedTopicQueries(store)
    q.create('t', 'q', 'Назва', 'Україна', limit=1)
    expected = q.list_queries('t')[0]

    @contextmanager
    def read(workspace):
        assert workspace == 'a'
        yield db

    manager = QueryManager(NS(root='root', database='db', read=read), 'a', 't')
    manager._queries = lambda *_args: q
    try:
        yield db, q, manager, expected
    finally:
        db.close()


@pytest.mark.parametrize('column', ['name', 'query', 'field', 'result_limit', 'archived'])
@pytest.mark.parametrize('route', ['legacy', 'manager_list', 'manager_get'])
def test_oversized_value_never_transferred(scope, column, route):
    db, q, manager, _ = scope
    db.execute(f'UPDATE research_saved_query SET {column}=?', ('Ж' * 100000,))
    sizes = []
    def decode(value):
        sizes.append(len(value))
        return value.decode('utf-8')
    db.text_factory = decode
    with pytest.raises(ValueError):
        if route == 'legacy':
            q.list_queries('t', include_archived=True)
        elif route == 'manager_list':
            manager.list(include_archived=True)
        else:
            manager.get('q')
    assert max(sizes, default=0) <= 2048


@pytest.mark.parametrize('column', ['id', 'name', 'query', 'field', 'result_limit', 'archived'])
def test_blob_value_rejected_before_projection(scope, column):
    db, q, _, _ = scope
    db.execute(f'UPDATE research_saved_query SET {column}=?', (b'x' * 100000,))
    sizes = []
    def row_factory(_cursor, row):
        sizes.extend(len(x) for x in row if isinstance(x, bytes))
        return row
    db.row_factory = row_factory
    with pytest.raises(ValueError):
        q.list_queries('t', include_archived=True)
    assert max(sizes, default=0) <= 2048


@pytest.mark.parametrize('changes', [{'limit': True}, {'limit': 1.0}, {'archived': 0}, {'archived': 0.0}])
def test_review_receipt_exact_types(scope, changes):
    _, q, manager, expected = scope
    with pytest.raises(ValueError):
        manager._expected(q, replace(expected, **changes))
    assert manager._expected(q, expected) == expected


def test_cancel_before_database_read(scope):
    db, q, _, _ = scope
    statements = []
    db.set_trace_callback(statements.append)
    with pytest.raises(TimeoutError):
        q.run('t', 'q', cancelled=lambda: True)
    assert statements == []


def test_cancel_during_lookup(scope, monkeypatch):
    db, q, _, _ = scope
    stop = False
    def trace(sql):
        nonlocal stop
        if 'FROM research_saved_query' in sql:
            stop = True
    db.set_trace_callback(trace)
    def unexpected(*args, **kwargs):
        pytest.fail('cancelled lookup must not dispatch')
    monkeypatch.setattr(saved, 'search_topic', unexpected)
    with pytest.raises(TimeoutError):
        q.run('t', 'q', cancelled=lambda: stop)


def test_lookup_consumes_same_deadline(scope, monkeypatch):
    _, q, _, _ = scope
    clock = [10.0]
    monkeypatch.setattr(saved, 'monotonic', lambda: clock[0], raising=False)
    topic = q._topic
    def slow(value):
        topic(value)
        clock[0] += 3
    monkeypatch.setattr(q, '_topic', slow)
    def search(*args, timeout, **kwargs):
        assert timeout == 2
        return ()
    monkeypatch.setattr(saved, 'search_topic', search)
    assert q.run('t', 'q', timeout=5) == ()


def test_stop_after_search_before_publication(scope, monkeypatch):
    _, q, _, _ = scope
    stop = False
    def search(*args, **kwargs):
        nonlocal stop
        stop = True
        return ('synthetic receipt',)
    monkeypatch.setattr(saved, 'search_topic', search)
    with pytest.raises(TimeoutError):
        q.run('t', 'q', cancelled=lambda: stop)


def test_multibyte_limits_and_scope_paging(scope):
    db, q, manager, _ = scope
    identity, name, query = '𐍈' * 256, '𐍈' * 512, '𐍈' * 500
    q.create('t', identity, name, query)
    saved.SavedTopicQueries(NS(db=db, workspace='b')).create('t', identity, name, query)
    q.create('other', identity, name, query)
    page = manager.list(limit=1)
    following = manager.list(limit=1, after=page.next_cursor)
    assert page.total == following.total == 2
    assert {r.id for r in page.rows + following.rows} == {'q', identity}
    assert manager.get(identity).query == query


@pytest.mark.parametrize('term,expected', [('Україна', {'uk'}), ('Café', {'fr'}), ('history', {'en'}),
    ('railway trade', set()), ('AND OR', {'operator'}), ('гіпотеза', set())])
def test_real_fts_keeps_scope_and_page_boundary(scope, term, expected):
    db, q, _, _ = scope
    rows = [('uk', ('Україна має історію',)), ('fr', ('Cafe\u0301 et histoire',)),
            ('en', ('Transport history',)), ('split', ('railway', 'trade')), ('operator', ('AND OR',))]
    for eid, texts in rows:
        db.execute('INSERT INTO research_evidence VALUES(?,?,?,?,?)', ('a', 't', eid, ' '.join(texts), 'гіпотеза'))
    db.execute('INSERT INTO research_evidence VALUES(?,?,?,?,?)', ('b', 't', 'foreign', term, term))
    def list_saved(topic):
        result = []
        for eid, texts in rows:
            anchors = tuple(NS(identity=NS(workspace='a'), quote=t) for t in texts)
            result.append(NS(topic_id=topic, evidence_id=eid, anchor=anchors[0], anchors=anchors, note='гіпотеза'))
        return tuple(result)
    q.store.list_saved = list_saved
    q.update('t', 'q', 'Search', term, limit=100)
    hits = q.run('t', 'q')
    assert {h.evidence.evidence_id for h in hits} == expected
    assert all(h.matched_field == 'quote' for h in hits)
