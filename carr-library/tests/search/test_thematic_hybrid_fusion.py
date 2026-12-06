"""Synthetic rank lists; no model inference or production authorization claim."""
import sqlite3

import pytest

from carr_library.search.thematic import fuse_scoped_rankings
from carr_library.search._vendor.rifflux.rrf import rrf_fuse

A = ('w', 'ed', 'r1', 'a')
B = ('w', 'ed', 'r1', 'b')
C = ('w', 'other', 'r1', 'c')


def test_upstream_formula_and_overlap():
    assert rrf_fuse({'a': ['1', '2'], 'b': ['2']}) == {
        '2': 1 / 62 + 1 / 61, '1': 1 / 61}
    ranked = fuse_scoped_rankings('w', [A, B, C], [A, B], [C, B])
    assert ranked[0] == (B, 2 / 62)
    assert [key for key, _ in ranked] == [B, A, C]


def test_fallback_and_empty():
    assert [k for k, _ in fuse_scoped_rankings('w', [A, B], [B, A], [])] == [B, A]
    assert fuse_scoped_rankings('w', [A], [], []) == []
    assert fuse_scoped_rankings('w', [], [], []) == []


def test_ties_and_limit():
    first = fuse_scoped_rankings('w', [A, B], [A], [B])
    assert first == fuse_scoped_rankings('w', [B, A], [B], [A])
    assert first[0][0] == A
    assert fuse_scoped_rankings('w', [A, B], [A], [B], limit=1) == first[:1]


@pytest.mark.parametrize('bad', [('other', 'ed', 'r1', 'a'),
    ('w', 'ed', 'old', 'a'), ('w', 'foreign-ed', 'r1', 'a'),
    ('w', 'ed', 'r1', 'unknown'), ('w', 'ed', 'r1', ''), 'a'])
def test_reject_unapproved_semantic_keys(bad):
    with pytest.raises(ValueError):
        fuse_scoped_rankings('w', [A], [A], [bad])


@pytest.mark.parametrize('allowed,lexical,semantic', [([A, A], [], []),
    ([A], [A, A], []), ([A], [], [A, A]), ([A], [B], []),
    ([('other', 'ed', 'r1', 'a')], [], [])])
def test_reject_duplicate_and_foreign_inputs(allowed, lexical, semantic):
    with pytest.raises(ValueError):
        fuse_scoped_rankings('w', allowed, lexical, semantic)


@pytest.mark.parametrize('limit', [0, 101, True, 1.5])
def test_limit(limit):
    with pytest.raises(ValueError):
        fuse_scoped_rankings('w', [A], [A], [], limit=limit)


def test_native_fts_rank_handoff():
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE VIRTUAL TABLE hits USING fts5(raw)')
        raw = ['railway railway transport', 'railway transport', 'залізничний транспорт']
        db.executemany('INSERT INTO hits(raw) VALUES(?)', [(v,) for v in raw])
        keys = [A, B, C]
        lexical = [keys[rowid-1] for rowid, in db.execute(
            'SELECT rowid FROM hits WHERE hits MATCH ? ORDER BY bm25(hits),rowid', ('railway',))]
        # A synthetic semantic ranking, NOT actual embeddings.
        ranked = fuse_scoped_rankings('w', keys, lexical, [B, C])
        assert ranked[0][0] == B
        assert {key for key, _ in ranked} == set(keys)
        assert db.execute('SELECT raw FROM hits ORDER BY rowid').fetchall() == [(v,) for v in raw]


@pytest.mark.parametrize('word', ['railway', 'залізниця', 'železnica'])
@pytest.mark.parametrize('other_work', [False, True])
@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('mode', ['thematic', 'empty-semantic'])
def test_lexical_edition_diversity_before_cap(word, other_work, reverse, mode):
    from hashlib import sha256
    from carr_library.search.thematic import Passage, search, search_hybrid

    # Identical matches deliberately leave the stable edition tie-break in charge.
    # A second page of the first edition must not displace another edition.
    rows = [('A', 'a', 1), ('A', 'a', 2), ('A', 'b', 1)]
    if other_work:
        rows.append(('B', 'c', 1))
    if reverse:
        rows.reverse()
    raw = '«' + word + '»'
    passages = [Passage('w', work, ed, 'r-' + ed, str(page), page, 1, len(raw)-1,
                        raw, sha256(raw.encode()).hexdigest())
                for work, ed, page in rows]
    def run(limit):
        if mode == 'thematic':
            return search('w', passages, word, limit=limit)
        return search_hybrid('w', passages, word, limit=limit,
                             semantic_ranker=lambda *_: [])

    expected = ['a', 'c', 'b', 'a'] if other_work else ['a', 'b', 'a']
    full = run(len(rows))
    assert [h['edition_id'] for h in full] == expected
    for limit in range(1, len(rows) + 1):
        assert run(limit) == full[:limit]
    for hit in full:
        source = next(p for p in passages if (p.edition_id, p.passage_id) ==
                      (hit['edition_id'], hit['passage_id']))
        assert hit['raw_quote'] == source.raw_page[hit['start']:hit['end']] == word
        assert hit['revision_id'] == source.revision_id
        assert hit['page_sha256'] == source.page_sha256
        assert hit['physical_index'] == source.physical_index
        assert hit['matched_terms'] == (word,)


def test_fusion_retains_scores_and_work_then_edition_priority():
    keys = [A, B, C]
    raw = fuse_scoped_rankings('w', keys, keys, [])
    diverse = fuse_scoped_rankings('w', keys, keys, [],
                                   work_ids={key: 'same' for key in keys})
    assert [key for key, _ in diverse] == [A, C, B]
    assert dict(diverse) == dict(raw)
