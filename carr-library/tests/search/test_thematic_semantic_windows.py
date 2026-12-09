"""Synthetic tokenizer boundary tests; not real MiniLM inference."""
from types import SimpleNamespace
import pytest
from carr_library.search.semantic_windows import source_windows, TOKEN_LIMIT, _encoding


class TokenizerDouble:
    truncation = padding = None

    def encode(self, text, add_special_tokens=True):
        assert add_special_tokens
        # One token per non-whitespace codepoint, deliberately not a real model.
        offsets = [(i, i+1) for i, c in enumerate(text) if not c.isspace()]
        return SimpleNamespace(ids=list(range(len(offsets)+2)),
            offsets=[(0, 0), *offsets, (0, 0)],
            special_tokens_mask=[1, *([0]*len(offsets)), 1], overflowing=[])


@pytest.mark.parametrize('raw', [
    'railway ' * 80 + 'TAIL',
    'Ж' * 400 + 'остання частина',
    '中文。' * 130 + '末尾',
    'عربي ' * 100 + 'نهاية',
    'Cafe\u0301.\n\t' * 100 + 'koniec',
    '  ' + 'a' * 350 + '  ',
    '  \t\n',
])
def test_exact_partition_and_tail(raw):
    t = TokenizerDouble()
    spans = source_windows(t, raw)
    assert spans[0][0] == 0 and spans[-1][1] == len(raw)
    assert all(a < b for a, b in spans)
    assert all(b == c for (_, b), (c, _) in zip(spans, spans[1:]))
    assert ''.join(raw[a:b] for a, b in spans) == raw
    assert all(_encoding(t, raw[a:b])[0] <= TOKEN_LIMIT for a, b in spans)
    assert source_windows(t, raw) == spans


def test_special_tokens_count():
    t = TokenizerDouble()
    assert source_windows(t, 'a'*126) == ((0, 126),)
    assert len(source_windows(t, 'a'*127)) > 1


def test_enabled_truncation_rejected():
    t = TokenizerDouble()
    t.truncation = {'max_length': 128}
    with pytest.raises(ValueError, match='untruncated'):
        source_windows(t, 'a'*300)


def test_window_budget_rejected():
    with pytest.raises(ValueError, match='budget'):
        source_windows(TokenizerDouble(), 'a'*300, max_windows=1)


def test_bad_offsets_rejected():
    class Bad(TokenizerDouble):
        def encode(self, text, add_special_tokens=True):
            enc = super().encode(text, add_special_tokens)
            enc.offsets[1] = (0, len(text)+1)
            return enc
    with pytest.raises(ValueError, match='offsets'):
        source_windows(Bad(), 'č')


def test_unsplittable_rejected():
    class Bad(TokenizerDouble):
        def encode(self, text, add_special_tokens=True):
            return SimpleNamespace(ids=list(range(129)), offsets=[(0,1)]*129,
                                   special_tokens_mask=[0]*129, overflowing=[])
    with pytest.raises(ValueError, match='budget'):
        source_windows(Bad(), 'abc')


def test_cancelled_before_encoding():
    def check():
        raise TimeoutError('cancelled')
    with pytest.raises(TimeoutError):
        source_windows(TokenizerDouble(), 'abc', check=check)


def _passage(raw, workspace='A'):
    from hashlib import sha256
    thematic = pytest.importorskip('carr_library.search.thematic')
    return thematic.Passage(workspace, 'work', 'edition', 'revision', 'p1', 3,
                            0, len(raw), raw, sha256(raw.encode()).hexdigest())


def test_real_hybrid_handoff_with_synthetic_ranker():
    from carr_library.search.semantic_windows import search_windowed
    raw = 'ordinary '*300 + 'Залізниця сполучала міста.'
    p = _passage(raw)
    def rank(query, candidates):
        assert all(_encoding(TokenizerDouble(), text)[0] <= TOKEN_LIMIT
                   for _, text in candidates)
        return [key for key, text in candidates if 'Залізниця' in text]
    hits = search_windowed('A', [p], 'railway', tokenizer=TokenizerDouble(),
                           semantic_ranker=rank)
    assert len(hits) == 1
    h = hits[0]
    assert 'Залізниця' in h['raw_quote']
    assert h['raw_quote'] == raw[h['start']:h['end']]
    assert h['parent_passage_id'] == 'p1' and h['page_sha256'] == p.page_sha256
    assert h['physical_index'] == 3


def test_foreign_scope_before_encoding():
    from carr_library.search.semantic_windows import search_windowed
    p = _passage('private', 'B')
    class Never(TokenizerDouble):
        def encode(self, *args, **kwargs):
            pytest.fail('foreign scope reached tokenizer')
    with pytest.raises(ValueError, match='foreign'):
        search_windowed('A', [p], 'railway', tokenizer=Never(), semantic_ranker=lambda *_: [])


def test_overlong_query_before_ranking():
    from carr_library.search.semantic_windows import search_windowed
    p = _passage('railway')
    def never(*args):
        pytest.fail('overlong query reached ranker')
    with pytest.raises(ValueError, match='query exceeds'):
        search_windowed('A', [p], 'a'*127, tokenizer=TokenizerDouble(), semantic_ranker=never)


def test_question_corroboration_only_reranks_model_admitted_pages():
    from dataclasses import replace
    from carr_library.search.semantic_windows import search_windowed
    query = 'What alloy was used for the bronze compass?'
    unrelated = replace(_passage('A manual describes wooden cases.'), work_id='w1', edition_id='e1')
    supported = replace(_passage('The bronze compass contains tin.'), work_id='w2', edition_id='e2')
    excluded = replace(_passage('A bronze compass alloy was used.'), work_id='w3', edition_id='e3')

    def rank(query, candidates):
        return [key for key, text in candidates if key[1] in ('e1', 'e2')]

    results = search_windowed('A', [unrelated, supported, excluded], query,
                              tokenizer=TokenizerDouble(), semantic_ranker=rank)
    assert [h['edition_id'] for h in results] == ['e2', 'e1']
    assert results[0]['raw_quote'] == supported.raw_page
    assert results[0]['page_sha256'] == supported.page_sha256
    assert results[0]['parent_passage_id'] == supported.passage_id
    assert results[0]['reason'] == 'hybrid RRF rank; not semantic verification'


def test_partial_question_without_model_admission_does_not_expand_results():
    from carr_library.search.semantic_windows import search_windowed
    results = search_windowed('A', [_passage('The bronze compass contains tin.')],
                              'What alloy was used for the bronze compass?',
                              tokenizer=TokenizerDouble(), semantic_ranker=lambda *_: [])
    assert results == []


def test_question_corroboration_does_not_exclude_cross_language_results():
    from dataclasses import replace
    from carr_library.search.semantic_windows import search_windowed
    p = replace(_passage('Бронзовий компас містить олово.'), edition_id='e1', work_id='w1')
    q = replace(_passage('The bronze compass contains tin.'), edition_id='e2', work_id='w2')
    hits = search_windowed('A', [p, q], 'What alloy was used for the bronze compass?',
                           tokenizer=TokenizerDouble(),
                           semantic_ranker=lambda _, candidates: [key for key, _ in candidates])
    assert {h['edition_id'] for h in hits} == {'e1', 'e2'}
    assert next(h for h in hits if h['edition_id'] == 'e1')['raw_quote'] == p.raw_page


@pytest.mark.parametrize('query', ['railway', 'What railway did not open?', 'What color?'])
def test_noneligible_query_does_not_reindex_admitted_pages(monkeypatch, query):
    from carr_library.search import thematic
    from carr_library.search.semantic_windows import search_windowed
    calls = []
    original = thematic.search

    def observed(*args, **kwargs):
        calls.append(kwargs.get('question_fallback', False))
        return original(*args, **kwargs)

    monkeypatch.setattr(thematic, 'search', observed)
    p = _passage('Залізниця сполучала міста.')
    hits = search_windowed('A', [p], query, tokenizer=TokenizerDouble(),
                           semantic_ranker=lambda _, candidates: [key for key, _ in candidates])
    assert len(hits) == 1
    assert hits[0]['raw_quote'] == p.raw_page
    assert calls == [False]


@pytest.mark.parametrize('anchors_in_returned_window', [False, True])
def test_question_corroboration_requires_exact_returned_window(anchors_in_returned_window):
    from dataclasses import replace
    from carr_library.search.semantic_windows import search_windowed
    query = 'What alloy was used for the bronze compass?'
    first = replace(_passage('A manual describes wooden cases.'), work_id='w1', edition_id='e1')
    raw = ('x ' * 200 + 'semantic marker bronze compass' if anchors_in_returned_window
           else 'bronze compass ' + 'x ' * 200 + 'semantic marker')
    second = replace(_passage(raw), work_id='w2', edition_id='e2')

    def rank(_, candidates):
        keys = [key for key, text in candidates
                if key[1] == 'e1' or 'semantic marker' in text]
        assert len(keys) == 2
        return sorted(keys, key=lambda key: key[1])

    hits = search_windowed('A', [first, second], query, tokenizer=TokenizerDouble(),
                           semantic_ranker=rank)
    expected = ['e2', 'e1'] if anchors_in_returned_window else ['e1', 'e2']
    assert [h['edition_id'] for h in hits] == expected
    hit = next(h for h in hits if h['edition_id'] == 'e2')
    assert 'semantic marker' in hit['raw_quote']
    assert ('bronze compass' in hit['raw_quote']) is anchors_in_returned_window
    assert hit['raw_quote'] == raw[hit['start']:hit['end']]
    assert hit['page_sha256'] == second.page_sha256
    assert hit['parent_passage_id'] == second.passage_id
    assert hit['reason'] == 'hybrid RRF rank; not semantic verification'
