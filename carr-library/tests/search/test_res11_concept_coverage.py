"""Bounded phrase admission with controlled vectors; no neural-quality claims."""
import inspect
import math
import sqlite3
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from carr_library import semantic
from carr_library.search import semantic_coverage as coverage
from carr_library.semantic_cache import EmbeddingCache, content_identity, model_identity


def unit(index):
    values = [0.] * 384
    values[index] = 1.
    return tuple(values)


def make_ranker(supports, scores=None):
    scores = scores or [.8 - i * .05 for i in range(len(supports))]
    words = [('one', 'two', 'three'), ('four', 'five', 'six'), ('seven', 'eight', 'nine'),
             ('ten', 'eleven', 'twelve'), ('thirteen', 'fourteen', 'fifteen')]
    texts = [' '.join(row) for row in words[:len(supports)]]
    candidates = [(('workspace', 'edition' + str(i), 'revision', 'window'), text)
                  for i, text in enumerate(texts)]
    values = {'alpha beta gamma': unit(0), 'alpha beta': unit(2), 'beta gamma': unit(3)}
    for i, (text, supported, score) in enumerate(zip(texts, supports, scores)):
        values[text] = (score, math.sqrt(1 - score * score), *([0.] * 382))
        values[' '.join(words[i][:2])] = unit(2 if 2 in supported else 4)
        values[' '.join(words[i][1:])] = unit(3 if 3 in supported else 4)
    encoded = SimpleNamespace(ids=[1], attention_mask=[1], overflowing=[])
    tokenizer = SimpleNamespace(truncation=None, padding=None,
                                 encode=lambda *a, **k: encoded)
    obj = object.__new__(semantic.OfflineSemanticRanker)
    obj.minimum_similarity = .25
    obj.minimum_query_similarity = .4
    obj.minimum_concept_coverage = .3
    obj.tokenizer = tokenizer
    calls = []

    def embed(texts, batch_size):
        calls.append((tuple(texts), batch_size))
        for text in texts:
            yield values[text]

    obj.engine = SimpleNamespace(model=SimpleNamespace(tokenizer=tokenizer), embed=embed)
    return obj, candidates, calls


def test_query_concepts_cannot_be_assembled_from_different_source_windows():
    obj, candidates, _ = make_ranker([{2}, {3}])
    assert obj.rank('alpha beta gamma', candidates) == []


def test_one_complete_window_admits_the_original_full_ranking_without_reordering():
    obj, candidates, _ = make_ranker([{2}, {2, 3}])
    assert obj.rank('alpha beta gamma', candidates) == [key for key, _ in candidates]
    assert obj.minimum_similarity == .25


def test_single_window_scope_does_not_bypass_missing_concepts():
    obj, candidates, _ = make_ranker([{2}])
    assert obj.rank('alpha beta gamma', candidates) == []
    obj, candidates, _ = make_ranker([{2, 3}])
    assert obj.rank('alpha beta gamma', candidates) == [candidates[0][0]]


def test_only_four_strongest_whole_query_windows_are_inspected():
    obj, candidates, calls = make_ranker([{2}, {2}, {2}, {2}, {2, 3}])
    assert obj.rank('alpha beta gamma', candidates) == []
    additional = [text for texts, _ in calls[1:] for text in texts]
    assert 'thirteen fourteen' not in additional
    assert 'fourteen fifteen' not in additional


def test_weak_whole_query_does_not_start_phrase_inference():
    obj, candidates, calls = make_ranker([{2, 3}], scores=[.39])
    assert obj.rank('alpha beta gamma', candidates) == []
    assert len(calls) == 1


def test_phrase_cache_reuses_only_exact_text_and_authorized_window_keys(tmp_path):
    obj, candidates, calls = make_ranker([{2, 3}])
    cache = EmbeddingCache(tmp_path / 'cache', model_identity(semantic.APPROVED_MANIFEST))
    first = obj.rank('alpha beta gamma', candidates, cache=cache)
    count = len(calls)
    assert first == [candidates[0][0]]
    assert obj.cache_statistics['embedded_texts'] > 2
    assert obj.rank('alpha beta gamma', candidates, cache=cache) == first
    assert len(calls) == count
    assert obj.cache_statistics['embedded_texts'] == 0
    foreign = [(('other-workspace', *key[1:]), text) for key, text in candidates]
    assert obj.rank('alpha beta gamma', foreign, cache=cache) == [foreign[0][0]]
    assert len(calls) > count


def test_cancellation_during_additional_embeddings_returns_no_partial_ranking():
    obj, candidates, calls = make_ranker([{2, 3}])
    original = obj.engine.embed
    cancelled = False

    def embed(texts, batch_size):
        nonlocal cancelled
        if calls:
            cancelled = True
        yield from original(texts, batch_size)

    obj.engine.embed = embed
    with pytest.raises(TimeoutError):
        obj.rank('alpha beta gamma', candidates, cancelled=lambda: cancelled)


def test_phrase_projection_preserves_internal_words_numbers_negation_and_uppercase_ids():
    assert coverage.phrases('what alpha of beta gamma') == ('alpha of beta', 'beta gamma')
    assert coverage.phrases('not 42 A') == ('not 42', '42 A')
    assert coverage.phrases('alpha') == ('alpha',)
    assert coverage.phrases('the of what') == ()
    assert coverage.phrases('one two three', source=True) == ('one two', 'two three', 'one two three')


@pytest.mark.parametrize('separator', ['. ', '? ', '! ', '.\u201d ', '。 ', '！ ', '？ ',
                                      '。', '！', '？', '\u2029', '\n\n', '\r\n\r\n'])
def test_source_concepts_do_not_bridge_sentence_or_paragraph_boundaries(separator):
    original = 'Copper cools' + separator + 'Glass shatters.'
    assert coverage.phrases(original, source=True) == ('Copper cools', 'Glass shatters')
    # Query requirements are unchanged, including every concept either side of
    # a boundary. Splitting the source must not silently shorten the query.
    assert coverage.phrases('Copper' + separator + 'Glass shatters') == (
        'Copper' + separator + 'Glass', 'Glass shatters')


def test_source_boundary_filter_keeps_original_internal_text_and_singleton_rules():
    for text in ('3.14 A', 'U.S. Navy', 'J. Smith', 'Ph.D. thesis',
                 'copper, glass', 'copper\nglass', 'copper\r\nglass'):
        assert text in coverage.phrases(text, source=True)
    assert coverage.phrases('Copper. Glass shatters.', source=True) == ('Glass shatters',)
    assert coverage.phrases('Copper.', source=True) == ('Copper',)
    assert coverage.phrases('Мідь холоне. Скло тріскає.', source=True) == (
        'Мідь холоне', 'Скло тріскає')


def boundary_ranker(separator='. '):
    obj, _, _ = make_ranker([{2, 3}])
    obj.minimum_query_similarity = .435
    query = 'cools glass'
    source = 'Copper cools' + separator + 'Glass shatters.'
    contiguous = 'Copper cools glass shatters.'
    calls = []

    def embed(parts, batch_size):
        calls.append(tuple(parts))
        for text in parts:
            # Only the query, ordinary whole-window scores and either exact
            # adjacency are strong. These controlled vectors prove the boundary
            # mechanism, not what the actual MiniLM scores will be.
            yield unit(0 if text in (query, source, contiguous, 'cools' + separator + 'Glass') else 1)

    obj.engine.embed = embed
    candidate = (('workspace', 'chosen', 'revision', 'window'), source)
    return obj, query, candidate, contiguous, calls


@pytest.mark.parametrize('selected', [None, 'chosen'])
@pytest.mark.parametrize('separator', ['. ', '。', '\u2029'])
def test_artificial_cross_sentence_concept_cannot_admit_an_ordinary_search(selected, separator):
    obj, query, candidate, contiguous, calls = boundary_ranker(separator)
    options = {} if selected is None else {'selected_edition_id': selected}
    assert obj.rank(query, [candidate], **options) == []
    assert 'cools' + separator + 'Glass' not in [text for batch in calls for text in batch]
    assert obj.rank(query, [(candidate[0], contiguous)], **options) == [candidate[0]]


def test_preexisting_phrase_cache_does_not_restore_removed_source_concepts(tmp_path, monkeypatch):
    import re
    obj, query, candidate, _, calls = boundary_ranker()
    cache = EmbeddingCache(tmp_path / 'old-phrase-cache', model_identity(semantic.APPROVED_MANIFEST))
    # Reproduce the old representation once with the same model/text/cache
    # identities. No cache invalidation or deletion is needed for the correction.
    with monkeypatch.context() as legacy:
        legacy.setattr(coverage, '_SOURCE_BREAK', re.compile(r'(?!)'))
        assert obj.rank(query, [candidate], cache=cache) == [candidate[0]]
    before = len(calls)
    assert obj.rank(query, [candidate], cache=cache) == []
    assert len(calls) == before
    assert obj.cache_statistics['embedded_texts'] == 0


def test_phrase_budget_does_not_silently_truncate_a_query():
    with pytest.raises(semantic.SemanticCapacityExceeded):
        coverage.phrases(' '.join('concept' + str(i) for i in range(27)))
    with pytest.raises(semantic.SemanticCapacityExceeded):
        coverage.phrases(' '.join('concept' + str(i) for i in range(140)), source=True)


@pytest.mark.parametrize('bad', [True, -.1, 1.1, '0.3', float('nan'), float('inf')])
def test_invalid_coverage_refused_before_model_loading_and_inference(monkeypatch, bad):
    monkeypatch.setattr(semantic, '_verified_model_bundle', lambda *a: pytest.fail('must not load'))
    with pytest.raises(ValueError, match='concept coverage'):
        semantic.OfflineSemanticRanker('unused', minimum_concept_coverage=bad)
    obj, candidates, calls = make_ranker([{2, 3}])
    obj.minimum_concept_coverage = bad
    with pytest.raises(ValueError, match='concept coverage'):
        obj.rank('alpha beta gamma', candidates)
    assert not calls


def test_frozen_default_and_protocol_identify_every_bound():
    assert inspect.signature(semantic.OfflineSemanticRanker).parameters['minimum_concept_coverage'].default == .3
    p = coverage.protocol()
    assert p['max_query_phrases'] == 24 and p['max_source_phrases_per_window'] == 384
    assert p['max_candidate_windows'] == 4 and p['phrase_batch_size'] == 8
    assert len(p['function_words_sha256']) == 64


def test_same_window_matrix_is_bounded_and_finite():
    assert coverage.covers([unit(2), unit(3)], [unit(2), unit(3)], .3)
    assert not coverage.covers([unit(2), unit(3)], [unit(2)], .3)
    with pytest.raises(semantic.SemanticCapacityExceeded):
        coverage.covers([unit(2)] * 25, [unit(2)], .3)
    with pytest.raises(ValueError, match='vectors'):
        coverage.covers([[float('nan')] * 384], [unit(2)], .3)


class ObservedCache(EmbeddingCache):
    """Real guarded SQLite; count PUT commits without timing or neural claims."""
    def __init__(self, path, *, stream_size=None):
        super().__init__(path, model_identity(semantic.APPROVED_MANIFEST))
        self.stream_size = stream_size
        self.group_sizes = []
        self.put_commits = 0

    def put_many(self, vectors):
        self.group_sizes.append(len(vectors))
        items = list(vectors.items())
        size = self.stream_size or len(items)
        connect = sqlite3.connect
        statements = []

        def observed_connect(*args, **kwargs):
            db = connect(*args, **kwargs)
            db.set_trace_callback(statements.append)
            return db

        with patch('carr_library.semantic_cache.sqlite3.connect', observed_connect):
            for start in range(0, len(items), size):
                assert super().put_many(dict(items[start:start + size]))
        self.put_commits += sum(statement == 'COMMIT' for statement in statements)
        return True


def persisted_vectors(cache):
    # Access timestamps legitimately differ; exact identities, numeric bytes
    # and model-bound checksums must be identical after successful groups.
    with sqlite3.connect(cache.path) as db:
        return db.execute('SELECT identity,vector,checksum FROM embedding ORDER BY identity').fetchall()


def bounded_group_ranker(*, two_windows=False):
    obj, _, _ = make_ranker([{2, 3}])
    query = ' '.join('question' + str(i) for i in range(25))
    texts = [' '.join([label, *('material' + str(i) for i in range(129))])
             for label in (('passageA', 'passageB') if two_windows else ('passageB',))]
    candidates = [(('workspace', 'edition' + str(i), 'revision', 'window'), text)
                  for i, text in enumerate(texts)]
    calls = []
    query_parts = set(coverage.phrases(query))
    state = {'cancel_at_call': None, 'cancelled': False}

    def embed(parts, batch_size):
        calls.append((tuple(parts), batch_size))
        if len(calls) == state['cancel_at_call']:
            state['cancelled'] = True
        for text in parts:
            yield (unit(0) if text == query or text in texts else
                   unit(2) if text in query_parts or 'passageB' in text else unit(3))

    obj.engine.embed = embed
    return obj, query, candidates, calls, state


def test_complete_phrase_groups_keep_native_batches_results_and_persisted_bytes(tmp_path):
    normal, query, candidates, calls, _ = bounded_group_ranker(two_windows=True)
    reference, _, _, reference_calls, _ = bounded_group_ranker(two_windows=True)
    cache = ObservedCache(tmp_path / 'coalesced')
    streamed = ObservedCache(tmp_path / 'streamed-reference', stream_size=8)
    expected = reference.rank(query, candidates, cache=streamed)
    coverage_boundaries = []
    original = coverage.covers

    def checked_coverage(*args, **kwargs):
        coverage_boundaries.append(tuple(cache.group_sizes))
        return original(*args, **kwargs)

    with patch.object(coverage, 'covers', checked_coverage):
        assert normal.rank(query, candidates, cache=cache) == expected == [key for key, _ in candidates]
    assert calls == reference_calls
    query_parts = coverage.phrases(query)
    source_parts = [coverage.phrases(text, source=True) for _, text in candidates]
    assert len(query_parts) == 24 and [len(p) for p in source_parts] == [384, 384]
    assert calls == [(tuple([query, *(text for _, text in candidates)]), 16)] + [
        (tuple(parts[start:start + 8]), 8) for parts in (query_parts, *source_parts)
        for start in range(0, len(parts), 8)]
    assert cache.group_sizes == [3, 24, 384, 384]
    assert coverage_boundaries == [(3, 24, 384), (3, 24, 384, 384)]
    assert cache.put_commits == 4 and streamed.put_commits == 100
    assert persisted_vectors(cache) == persisted_vectors(streamed)
    assert normal.cache_statistics == reference.cache_statistics
    before = len(calls)
    assert normal.rank(query, candidates, cache=cache) == expected
    assert len(calls) == before and cache.put_commits == 4


def test_whole_candidate_group_honors_501_bound_without_changing_native16_calls(tmp_path):
    obj, _, _ = make_ranker([{2, 3}])
    obj.minimum_query_similarity = None
    obj.minimum_concept_coverage = None
    calls = []

    def embed(parts, batch_size):
        calls.append((tuple(parts), batch_size))
        yield from (unit(0) for _ in parts)

    obj.engine.embed = embed
    candidates = [(('workspace', 'edition', 'revision', 'window' + str(i)), 'source ' + str(i))
                  for i in range(500)]
    cache = ObservedCache(tmp_path / 'whole')
    assert obj.rank('query', candidates, cache=cache) == sorted(key for key, _ in candidates)
    texts = ['query', *(text for _, text in candidates)]
    assert calls == [(tuple(texts[start:start + 16]), 16) for start in range(0, 501, 16)]
    assert cache.group_sizes == [501] and cache.put_commits == 1
    assert len(persisted_vectors(cache)) == 501


@pytest.mark.parametrize('cancel_at', [2, 6])
def test_cancelled_group_does_not_persist_its_partial_native_batches(tmp_path, cancel_at):
    obj, query, candidates, calls, state = bounded_group_ranker()
    cache = ObservedCache(tmp_path / 'cancelled')
    state['cancel_at_call'] = cancel_at
    with pytest.raises(TimeoutError):
        obj.rank(query, candidates, cache=cache, cancelled=lambda: state['cancelled'])
    # Call 1 completes the whole group. Calls 2..4 are the query phrases.
    # Call 6 cancels the second native source batch: its first 8 vectors must
    # not escape the unfinished source-window group into persistent cache.
    assert cache.group_sizes == ([2] if cancel_at == 2 else [2, 24])
    assert cache.put_commits == len(cache.group_sizes)
    assert len(calls) == cancel_at
    source_ids = [content_identity(cache.model, text, candidates[0][0])
                  for text in coverage.phrases(candidates[0][1], source=True)]
    assert cache.get_many(source_ids) == {}
    assert len(persisted_vectors(cache)) == sum(cache.group_sizes)


def test_cancellation_after_group_commit_returns_no_result_but_keeps_complete_cache(tmp_path):
    obj, query, candidates, calls, state = bounded_group_ranker()
    cache = ObservedCache(tmp_path / 'committed')
    original = cache.put_many

    def save_then_cancel(vectors):
        result = original(vectors)
        if len(vectors) == 384:
            state['cancelled'] = True
        return result

    with patch.object(cache, 'put_many', save_then_cancel), \
            patch.object(coverage, 'covers', side_effect=AssertionError('cancelled call must not score')):
        with pytest.raises(TimeoutError):
            obj.rank(query, candidates, cache=cache, cancelled=lambda: state['cancelled'])
    assert cache.group_sizes == [2, 24, 384]
    assert len(persisted_vectors(cache)) == 410
    count = len(calls)
    state['cancelled'] = False
    assert obj.rank(query, candidates, cache=cache) == [candidates[0][0]]
    assert len(calls) == count
