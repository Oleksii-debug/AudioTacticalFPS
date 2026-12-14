"""Saved-search admission and publication with real SQLite, synthetic host/attestors."""
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
import sqlite3

import pytest

from carr_library.application import _SearchBudget
from carr_library.research import saved_topic_query as saved
from carr_library.research.query_manager import QueryManager


@pytest.fixture
def db():
    with sqlite3.connect(':memory:') as connection:
        connection.execute('PRAGMA foreign_keys=ON')
        connection.executescript('''
            CREATE TABLE research_topic(workspace TEXT,id TEXT,parent TEXT,archived INTEGER);
            CREATE TABLE research_saved_query(workspace TEXT,topic TEXT,id TEXT,name TEXT,
                query TEXT,field TEXT,result_limit INTEGER,archived INTEGER);
        ''')
        connection.executemany('INSERT INTO research_topic VALUES(?,?,NULL,0)',
                               [('a', 't'), ('b', 't'), ('a', 'u')])
        connection.executemany('INSERT INTO research_saved_query VALUES(?,?,?,?,?,?,?,0)',
            [(w,t,'id','Назва','точна фраза','quote',5) for w,t in
             [('a','t'),('b','t'),('a','u')]])
        yield connection


class Host:
    def __init__(self, db):
        self.db = db
        self.root = Path('original')
        self.database = self.root / 'db.sqlite'
        self.opens = 0
        self.on_exit = lambda: None

    @contextmanager
    def read(self, workspace):
        self.opens += 1
        yield self.db

    @contextmanager
    def _search_read(self, workspace, timeout, cancelled):
        budget = _SearchBudget(timeout, cancelled)
        budget.check()
        with self.read(workspace) as db:
            budget.check()
            yield db, budget
            budget.check()
        self.on_exit()

    def _loaders(self, db, workspace, *, cancelled):
        return (lambda *a: None, lambda *a: True, None)


@pytest.fixture
def manager(db):
    host = Host(db)
    manager = QueryManager(host, 'a', 't')
    return manager, manager.get('id')


def change(manager, member):
    obj = manager.library if member in ('root','database') else manager
    setattr(obj, member, {'root': Path('other'), 'database': Path('other.sqlite'),
                          'workspace': 'b', 'topic': 'u'}[member])


@pytest.mark.parametrize('clock,timeout', [(4.4,60.0),(0.2,0.1),(50.1,0.1),(1000.1,0.1)])
def test_coarse_clock_cannot_expand_admitted_budget(db, monkeypatch, clock, timeout):
    monkeypatch.setattr(saved, 'monotonic', lambda: clock)
    def search(*args, **kwargs):
        assert 0 < kwargs['timeout'] <= timeout
        return ('exact',)
    monkeypatch.setattr(saved, 'search_topic', search)
    store = SimpleNamespace(db=db, workspace='a')
    assert saved.SavedTopicQueries(store).run('t','id',timeout=timeout) == ('exact',)


@pytest.mark.parametrize('member', ['root','database','workspace','topic'])
@pytest.mark.parametrize('stage', ['before_open','during_search','after_read'])
def test_scope_change_rejects_result(manager, monkeypatch, member, stage):
    m, expected = manager
    original_opens = m.library.opens
    calls = []
    def search(*args, **kwargs):
        calls.append(args[1:4])
        if stage == 'during_search':
            change(m, member)
        return ('verified old result',)
    def cancel():
        if stage == 'before_open':
            change(m, member)
        return False
    if stage == 'after_read':
        m.library.on_exit = lambda: change(m, member)
    monkeypatch.setattr(saved, 'search_topic', search)
    with pytest.raises((TimeoutError, ValueError)):
        m.run(expected, cancelled=cancel)
    if stage == 'before_open':
        assert m.library.opens == original_opens
        assert not calls
    else:
        assert calls == [('a','t','точна фраза')]
    assert m.library.db.execute('SELECT count(*) FROM research_saved_query').fetchone() == (3,)


@pytest.mark.parametrize('member', ['workspace','topic'])
def test_rebound_manager_rejects_identical_definition_in_other_scope(manager, member):
    m, expected = manager
    change(m, member)
    with pytest.raises(ValueError, match='changed'):
        m.get(expected.id)


def test_stable_scope_reexecutes_criteria_without_writing(manager, monkeypatch):
    m, expected = manager
    calls = []
    def search(store, workspace, topic, query, **kwargs):
        calls.append((workspace, topic, query, kwargs['field'], kwargs['limit']))
        return (len(calls),)
    monkeypatch.setattr(saved, 'search_topic', search)
    assert m.run(expected) == (1,)
    assert m.run(expected) == (2,)
    assert calls == [('a','t','точна фраза','quote',5)] * 2
    assert m.get('id') == expected


def test_cancelled_and_invalid_callback_do_not_open_database(manager):
    m, expected = manager
    before = m.library.opens
    with pytest.raises(TimeoutError):
        m.run(expected, cancelled=lambda: True)
    with pytest.raises(ValueError):
        m.run(expected, cancelled=None)
    assert m.library.opens == before


@pytest.mark.parametrize('stage', ['normal', 'stop', 'deadline'])
def test_saved_search_honors_budget_after_read_cleanup(manager, monkeypatch, stage):
    from carr_library import application

    m, expected = manager
    clock = [100.0]
    stopped = [False]
    calls = []
    before = tuple(m.library.db.execute('SELECT * FROM research_saved_query ORDER BY workspace,topic,id'))
    monkeypatch.setattr(application, 'monotonic', lambda: clock[0])

    def search(*args, **kwargs):
        calls.append(args[1:4])
        return ('verified result',)

    def finish_read():
        if stage == 'stop':
            stopped[0] = True
        elif stage == 'deadline':
            clock[0] += 10

    monkeypatch.setattr(saved, 'search_topic', search)
    m.library.on_exit = finish_read
    if stage == 'normal':
        assert m.run(expected, timeout=5, cancelled=lambda: stopped[0]) == ('verified result',)
    else:
        with pytest.raises(TimeoutError, match='cancelled or timed out'):
            m.run(expected, timeout=5, cancelled=lambda: stopped[0])
    assert calls == [('a', 't', 'точна фраза')]
    assert tuple(m.library.db.execute('SELECT * FROM research_saved_query ORDER BY workspace,topic,id')) == before
    # A new explicit run gets a fresh budget and the same reviewed definition.
    m.library.on_exit = lambda: None
    stopped[0] = False
    assert m.get('id') == expected
    assert m.run(expected, timeout=5, cancelled=lambda: stopped[0]) == ('verified result',)
