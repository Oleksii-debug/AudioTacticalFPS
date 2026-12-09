"""Exercise native FTS5, scope admission and exact raw quotations."""
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace

import pytest
from carr_library.search import thematic as t


def passage(key='a', raw='prefix: railway history; suffix', **kw):
    fields = dict(workspace='w', work_id=key, edition_id=key, revision_id='r',
                  passage_id=key, physical_index=1, start=0, end=len(raw),
                  raw_page=raw, page_sha256=sha256(raw.encode()).hexdigest())
    fields.update(kw)
    return t.Passage(**fields)


@pytest.mark.parametrize('bad', ['foreign', 'duplicate', 'budget', 'mutable', 'offset'])
def test_scope_before_digest(monkeypatch, bad):
    first = passage()
    second = {'foreign': lambda: passage('b', workspace='other'),
              'duplicate': lambda: first,
              'budget': lambda: passage('b', raw='x' * 10_000_000),
              'mutable': lambda: SimpleNamespace(**vars(passage('b'))),
              'offset': lambda: passage('b', start=True)}[bad]()
    calls = []
    def hash_spy(value):
        calls.append(len(value))
        return sha256(value)
    monkeypatch.setattr(t, 'sha256', hash_spy)
    with pytest.raises(ValueError):
        t.search('w', iter([first, second]), 'railway')
    assert calls == []


@pytest.mark.parametrize('bad_digest', [False, True])
def test_cancel_after_hash(monkeypatch, bad_digest):
    p = passage()
    if bad_digest:
        p = replace(p, page_sha256='0' * 64)
    stopped = False
    statements = []
    connect = t.sqlite3.connect
    def traced_connect(*args, **kwargs):
        db = connect(*args, **kwargs)
        db.set_trace_callback(statements.append)
        return db
    monkeypatch.setattr(t.sqlite3, 'connect', traced_connect)
    def stop_hash(value):
        nonlocal stopped
        stopped = True
        return sha256(value)
    monkeypatch.setattr(t, 'sha256', stop_hash)
    with pytest.raises(TimeoutError):
        t.search('w', [p], 'railway', cancelled=lambda: stopped)
    assert not any(sql.startswith('INSERT INTO scoped(') for sql in statements)


@pytest.mark.parametrize('raw,query', [('залізниця історія', 'залізниця'),
    ('railway history', 'railway'), ('železnica dejiny', 'železnica'),
    ('Cafe\u0301 historique', 'Café'), ('Herzen biography', 'Gertsen')])
def test_native_rank_and_exact_quote(raw, query):
    original = 'XX ' + raw + ' YY'
    p = passage('a', original, start=3, end=3+len(raw))
    other = passage('b', 'unrelated astronomy')
    hits = t.search('w', [other, p], query)
    assert len(hits) == 1
    hit = hits[0]
    assert (hit['passage_id'], hit['raw_quote'], hit['start'], hit['end']) == ('a', raw, 3, 3+len(raw))
    assert hit['page_sha256'] == sha256(original.encode()).hexdigest()
    assert 'not semantic verification' in hit['reason']


def test_same_work_different_editions_and_logical_locator():
    first = passage('a', 'railway railway', work_id='same')
    second = passage('b', 'railway railway', work_id='same')
    third = passage('c', 'railway railway', physical_index=None, segment_index=7)
    hits = t.search('w', [second, third, first], 'railway')
    assert {h['edition_id'] for h in hits} == {'a','b','c'}
    assert len({h['work_id'] for h in hits[:2]}) == 2
    hit = next(h for h in hits if h['edition_id'] == 'c')
    assert hit['locator_kind'] == 'logical_segment' and hit['segment_index'] == 7
