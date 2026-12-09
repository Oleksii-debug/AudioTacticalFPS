"""Bounded phrase admission with controlled vectors; no neural-quality claims."""
import inspect
import math
from types import SimpleNamespace

import pytest
from carr_library import semantic
from carr_library.search import semantic_coverage as coverage
from carr_library.semantic_cache import EmbeddingCache, model_identity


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
