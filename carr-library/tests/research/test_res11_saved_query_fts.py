"""Real saved-query execution and FTS5 with synthetic evidence, not source attestation."""
from hashlib import sha256
from types import SimpleNamespace
import sqlite3

import pytest

from carr_library.research import saved_topic_query as saved
from carr_library.research.topic_tree import TopicTree


def evidence(identity, *quotes, note='', workspace='a'):
    anchors = tuple(SimpleNamespace(identity=SimpleNamespace(workspace=workspace), quote=q)
                    for q in quotes)
    return SimpleNamespace(evidence_id=identity, topic_id='t', anchor=anchors[0],
                           anchors=anchors, note=note)


@pytest.fixture
def corpus():
    with sqlite3.connect(':memory:') as db:
        db.execute('PRAGMA foreign_keys=ON')
        db.executescript('''
            CREATE TABLE research_topic(workspace TEXT,id TEXT,parent TEXT,archived INTEGER);
            CREATE TABLE research_saved_query(workspace TEXT,topic TEXT,id TEXT,name TEXT,
                query TEXT,field TEXT,result_limit INTEGER,archived INTEGER);
            CREATE TABLE research_evidence(workspace TEXT,topic TEXT,payload TEXT,note TEXT);
        ''')
        rows = [evidence('exact', 'Передмова: точна фраза. cafe\u0301 — źródło.'),
                evidence('split', 'Це точна', 'фраза на іншій сторінці.'),
                evidence('note', 'An unrelated English passage.', note='точна фраза'),
                evidence('other', 'Історія залізниці. Kolej i historia.')]
        db.execute('INSERT INTO research_topic VALUES(?,?,NULL,0)', ('a','t'))
        for row in rows:
            db.execute('INSERT INTO research_evidence VALUES(?,?,?,?)',
                       ('a','t',repr(tuple(a.quote for a in row.anchors)),row.note))
        db.execute('INSERT INTO research_evidence VALUES(?,?,?,?)',
                   ('b','t','точна фраза','private other workspace'))
        def stream(topic, *, cancelled):
            assert topic == 't'
            for row in rows:
                if cancelled():
                    raise TimeoutError('synthetic stream cancelled')
                yield row
        yield SimpleNamespace(db=db, workspace='a', tree=TopicTree(db,'a'),
                              iter_saved=stream), rows


def snapshot(db):
    return sha256(repr(db.execute('SELECT * FROM research_evidence ORDER BY rowid')
                       .fetchall()).encode()).hexdigest()


@pytest.mark.parametrize('query,field,expected', [
    ('точна фраза','quote',['exact']),
    ('точна фраза','note',['note']),
    ('café','quote',['exact']),
    ('Kolej i historia','quote',['other']),
    ('An unrelated English passage','quote',['note']),
    ('quantum chemistry','quote',[]),
])
@pytest.mark.parametrize('coarse_clock',[False,True])
def test_saved_query_uses_real_fts_without_rewriting_original(corpus, monkeypatch,
                                                        query, field, expected, coarse_clock):
    store, rows = corpus
    if coarse_clock:
        monkeypatch.setattr(saved,'monotonic',lambda: 4.4)
    queries = saved.SavedTopicQueries(store)
    queries.create('t','id','Контроль',query,field=field,limit=5)
    before = snapshot(store.db)
    result = queries.run('t','id',timeout=60.0)
    assert [hit.evidence.evidence_id for hit in result] == expected
    assert all(hit.matched_field == field for hit in result)
    assert all(hit.evidence is next(r for r in rows if r.evidence_id == hit.evidence.evidence_id)
               for hit in result)
    assert snapshot(store.db) == before
    if expected == ['exact']:
        assert result[0].evidence.anchor.quote == 'Передмова: точна фраза. cafe\u0301 — źródło.'


def test_foreign_anchor_is_rejected_by_real_fts(corpus):
    store, rows = corpus
    rows[0] = evidence('foreign','точна фраза',workspace='b')
    queries = saved.SavedTopicQueries(store)
    queries.create('t','id','Контроль','точна фраза',limit=5)
    before = snapshot(store.db)
    with pytest.raises(ValueError,match='cross-scope'):
        queries.run('t','id')
    assert snapshot(store.db) == before


@pytest.mark.parametrize('include_archived', [False, True])
def test_saved_query_validation_releases_cursor_with_retained_traceback(tmp_path, include_archived):
    path = tmp_path / 'Бібліотека.sqlite'
    reader = sqlite3.connect(path, timeout=0)
    writer = sqlite3.connect(path, timeout=0)
    try:
        reader.execute('PRAGMA foreign_keys=ON')
        reader.execute('PRAGMA journal_mode=DELETE')
        reader.execute('CREATE TABLE research_topic(workspace, id)')
        reader.execute('CREATE TABLE research_saved_query(workspace, topic, id, name, query, field, result_limit, archived)')
        reader.execute("INSERT INTO research_topic VALUES('a','t')")
        reader.executemany('INSERT INTO research_saved_query VALUES(?,?,?,?,?,?,?,?)', [
            ('a', 't', 'bad', 'A first', '', 'quote', 5, 0),
            ('a', 't', 'second', 'B second', 'valid', 'note', 5, 0),
            ('a', 't', 'third', 'C third', 'valid', 'quote', 5, 0),
            ('a', 't', 'archive', 'D archive', 'valid', 'quote', 5, 1),
            ('b', 't', 'other', 'E other', 'untouched', 'quote', 5, 0),
        ])
        reader.commit()
        reader.execute('BEGIN')
        queries = saved.SavedTopicQueries(SimpleNamespace(db=reader, workspace='a'))
        with pytest.raises(ValueError, match='invalid saved query') as retained:
            queries.list_queries('t', include_archived=include_archived)
        reader.rollback()
        # Error presentation may keep the traceback alive beyond the transaction.
        writer.execute("UPDATE research_saved_query SET query='repaired' WHERE workspace='a' AND id='bad'")
        writer.commit()
        assert retained.value.__traceback__ is not None
        reader.execute('BEGIN')
        result = queries.list_queries('t', include_archived=include_archived)
        assert [row.id for row in result] == ['bad', 'second', 'third'] + (['archive'] if include_archived else [])
        assert result[0].query == 'repaired'
        assert result[1].query == 'valid'
        assert reader.execute("SELECT query FROM research_saved_query WHERE workspace='b'").fetchone() == ('untouched',)
        reader.rollback()
    finally:
        writer.close()
        reader.close()
