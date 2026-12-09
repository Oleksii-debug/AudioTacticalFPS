"""Hybrid ranking must preserve work/edition diversity before the result cap."""
from hashlib import sha256
import re
from types import SimpleNamespace

import pytest

from carr_library.search.semantic_windows import search_windowed
from carr_library.search.thematic import Passage, fuse_scoped_rankings, search_hybrid


class WordTokenizer:
    truncation = padding = None

    def encode(self, text, add_special_tokens=True):
        offsets = [m.span() for m in re.finditer(r'\S+', text)]
        return SimpleNamespace(ids=list(range(len(offsets) + 2)),
            offsets=[(0, 0), *offsets, (0, 0)],
            special_tokens_mask=[1, *([0] * len(offsets)), 1], overflowing=[])


def p(work, edition, page, raw='Railway archive.'):
    return Passage('w', work, edition, 'r-' + edition, str(page), page,
                   0, len(raw), raw, sha256(raw.encode()).hexdigest())


def run(mode, rows, query, ranker, limit):
    if mode == 'windowed':
        return search_windowed('w', rows, query, tokenizer=WordTokenizer(),
                               semantic_ranker=ranker, limit=limit)
    return search_hybrid('w', rows, query, semantic_ranker=ranker, limit=limit)


def ranked_all(query, candidates):
    return [key for key, _ in candidates]


@pytest.mark.parametrize('mode', ['hybrid', 'windowed'])
@pytest.mark.parametrize('query', ['trains', 'railway'])
def test_work_diversity_before_limit(mode, query):
    rows = [p('A', 'a', 1), p('A', 'a', 2), p('B', 'b', 1)]
    hits = run(mode, rows, query, ranked_all, 2)
    assert [h['work_id'] for h in hits] == ['A', 'B']
    for hit in hits:
        source = next(row for row in rows if row.edition_id == hit['edition_id']
                      and row.physical_index == hit['physical_index'])
        assert hit['raw_quote'] == source.raw_page[hit['start']:hit['end']]
        assert hit['page_sha256'] == source.page_sha256


@pytest.mark.parametrize('mode', ['hybrid', 'windowed'])
def test_edition_diversity_when_only_one_work(mode):
    rows = [p('A', 'a', 1), p('A', 'a', 2), p('A', 'b', 1)]
    hits = run(mode, rows, 'trains', ranked_all, 2)
    assert [h['edition_id'] for h in hits] == ['a', 'b']


@pytest.mark.parametrize('mode', ['hybrid', 'windowed'])
def test_diversity_sees_beyond_first_100_ranked_pages(mode):
    rows = [p('A', 'a', i) for i in range(1, 111)] + [p('B', 'b', 1)]
    hits = run(mode, rows, 'trains', ranked_all, 2)
    assert [h['work_id'] for h in hits] == ['A', 'B']


@pytest.mark.parametrize('mode', ['hybrid', 'windowed'])
def test_empty_ranker_keeps_lexical_order_and_text(mode):
    rows = [p('A', 'a', 1), p('A', 'a', 2), p('B', 'b', 1)]
    hits = run(mode, rows, 'railway', lambda q, c: [], 2)
    assert [h['work_id'] for h in hits] == ['A', 'B']
    assert all(h['raw_quote'] == 'Railway archive.' for h in hits)


@pytest.mark.parametrize('mode', ['hybrid', 'windowed'])
def test_foreign_rank_key_still_rejected(mode):
    rows = [p('A', 'a', 1), p('B', 'b', 1)]
    with pytest.raises(ValueError, match='foreign'):
        run(mode, rows, 'trains', lambda q, c: [('foreign', *c[0][0][1:])], 2)


@pytest.mark.parametrize('mode', ['hybrid', 'windowed'])
def test_corroborated_editions_survive_other_work_fillers(mode):
    # Independent synthetic sources: four distinct editions match both rankers.
    # A model-only candidate from another work must not evict these editions
    # merely to fill the first page with different work IDs.
    rows = [p('A', f'a{i}', 1, 'Copper cable specification.') for i in range(1, 5)]
    rows += [p(work, work.lower(), 1, text) for work, text in (
        ('B', 'Optical connector specification.'),
        ('C', 'Polymer casing specification.'),
        ('D', 'Ceramic insulator specification.'))]
    hits = run(mode, rows, 'copper cable', ranked_all, 5)
    assert [h['edition_id'] for h in hits] == ['a1', 'a2', 'a3', 'a4', 'b']
    for hit in hits:
        source = next(row for row in rows if row.edition_id == hit['edition_id'])
        assert hit['raw_quote'] == source.raw_page[hit['start']:hit['end']]
        assert hit['page_sha256'] == source.page_sha256
        assert hit['revision_id'] == source.revision_id
        assert hit.get('parent_passage_id', hit['passage_id']) == source.passage_id


@pytest.mark.parametrize('mode', ['hybrid', 'windowed'])
def test_corroborated_pages_do_not_crowd_out_another_edition(mode):
    rows = [p('A', 'a', 1, 'Copper cable specification.'),
            p('A', 'a', 2, 'Copper cable specification.'),
            p('B', 'b', 1, 'Мідний кабель.')]
    hits = run(mode, rows, 'copper cable', ranked_all, 3)
    assert [(h['edition_id'], h['physical_index']) for h in hits] == [
        ('a', 1), ('b', 1), ('a', 2)]
    assert hits[1]['raw_quote'] == rows[2].raw_page


def test_corroboration_keeps_work_diversity_scores_and_all_candidates():
    editions = ('a1', 'a2', 'b1', 'a3', 'c1')
    keys = [('w', edition, 'r-' + edition, 'p') for edition in editions]
    works = {key: key[1][0].upper() for key in keys}
    lexical, semantic = keys[:3], keys
    raw = fuse_scoped_rankings('w', keys, lexical, semantic)
    full = fuse_scoped_rankings('w', keys, lexical, semantic, work_ids=works)
    # Within each evidence tier, a new work still precedes a second edition
    # of an already represented work. No admitted key or RRF score is changed.
    assert [key[1] for key, _ in full] == ['a1', 'b1', 'a2', 'c1', 'a3']
    assert dict(full) == dict(raw)
    for limit in range(1, len(keys) + 1):
        assert fuse_scoped_rankings('w', list(reversed(keys)), lexical, semantic,
                                    limit=limit, work_ids=works) == full[:limit]


def test_low_rank_overlap_does_not_jump_above_stronger_single_channel_hits():
    joint = ('w', 'joint', 'r', 'p')
    lexical = [('w', f'l{i:03}', 'r', 'p') for i in range(99)] + [joint]
    semantic = [('w', f's{i:03}', 'r', 'p') for i in range(99)] + [joint]
    keys = sorted(set(lexical + semantic))
    works = {key: key[1] for key in keys}
    raw = fuse_scoped_rankings('w', keys, lexical, semantic, limit=100)
    assert dict(raw)[joint] == 2 / 160 < raw[0][1] == 1 / 61
    # Every edition is a separate work, so diversity alone has no reason to
    # reorder these scores. Two weak ranks are not an unconditional priority.
    assert fuse_scoped_rankings('w', keys, lexical, semantic,
                                limit=100, work_ids=works) == raw


def test_overlap_tied_with_strongest_single_keeps_original_diversity():
    high = ('w', 'a-high', 'r', 'p')
    tied = ('w', 'a-tied', 'r', 'p')
    lexical = [('w', f'l{i:03}', 'r', 'p') for i in range(60)]
    semantic = [('w', f's{i:03}', 'r', 'p') for i in range(60)]
    lexical.insert(1, high)
    semantic.insert(1, high)
    lexical.append(tied)
    semantic.append(tied)
    keys = sorted(set(lexical + semantic))
    works = {key: 'A' if key in (high, tied) else key[1] for key in keys}
    raw = fuse_scoped_rankings('w', keys, lexical, semantic, limit=100)
    assert dict(raw)[tied] == dict(raw)[lexical[0]] == 2 / 122
    assert raw[1][0] == tied  # Its locator sorts before the tied single hits.
    hits = fuse_scoped_rankings('w', keys, lexical, semantic,
                                limit=3, work_ids=works)
    # Only strictly stronger corroboration gets protected. A score tie does
    # not let a second A edition displace an as-yet-unrepresented work.
    assert [key for key, _ in hits] == [high, lexical[0], semantic[0]]
