"""Synthetic boundary tests only; no model construction or quality inference."""
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import evaluate_or_query_cascade as candidate
import assess_or_query_topic_guard as guard
import qualify_or_query_case as qualification


def key(name):
    return ('workspace', 'edition-' + name, 'revision', 'window')


def vector(cosine):
    return (cosine, math.sqrt(1 - cosine * cosine), *([0.0] * 382))


class Tokenizer:
    truncation = padding = None

    def encode(self, text, document=None, add_special_tokens=True):
        assert add_special_tokens
        ids = [0, *(ord(c) for c in text), 2]
        if document is not None:
            ids += [2, *(ord(c) for c in document), 2]
        return SimpleNamespace(ids=ids, attention_mask=[1] * len(ids), overflowing=[])


class Cache:
    def __init__(self, values=None, *, available=True, model=candidate.MODEL_IDENTITY):
        self.values = {} if values is None else dict(values)
        self.available, self.model = available, model
        self.reads, self.writes = [], []

    def get_many(self, identities):
        self.reads.append(list(identities))
        return {k: self.values[k] for k in identities if k in self.values} if self.available else {}

    def put_many(self, values):
        self.writes.append(dict(values))
        if self.available:
            self.values.update(values)
        return self.available


def ranker(cosines, bge=None):
    obj = object.__new__(candidate.DiagnosticOrQueryCascade)
    obj.minimum_similarity = .25
    obj.tokenizer = obj.coverage = Tokenizer()
    obj.cache = None
    obj.cache_statistics = {}
    obj.reranker_cases, obj.embed_calls, obj.bge_calls = [], [], []
    vectors = {'query': vector(1), **{name: vector(value) for name, value in cosines.items()}}

    def embed(texts, *, batch_size):
        assert batch_size == 16
        obj.embed_calls.append(list(texts))
        yield from (vectors[text] for text in texts)

    def rerank(query, documents, *, batch_size):
        assert query == 'query' and batch_size == len(documents) == 1
        obj.bge_calls.append(documents[0])
        yield from (bge or {}).get(documents[0], [-100.0])

    obj.engine = SimpleNamespace(model=SimpleNamespace(tokenizer=Tokenizer()), embed=embed)
    obj.reranker = SimpleNamespace(model=SimpleNamespace(tokenizer=Tokenizer()), rerank=rerank)
    return obj, tuple((key(name), name) for name in cosines), vectors


def seed(vectors):
    return {candidate.semantic_cache.content_identity(candidate.MODEL_IDENTITY, text,
            None if text == 'query' else key(text)): value for text, value in vectors.items()}


def test_cold_cosine_boundary_preserves_all_original_order_and_cutoff():
    threshold = candidate.QUERY_PROFILE['query_minimum_cosine']
    obj, sources, _ = ranker({'z': .25, 'a': .25, 'high': threshold, 'low': .249})
    assert obj.rank('query', sources) == [key('high'), key('a'), key('z')]
    assert obj.embed_calls == [['query', 'z', 'a', 'high', 'low']]
    assert obj.bge_calls == []
    row = obj.reranker_cases[0]
    assert row['maximum_eligible_cosine'] == threshold and row['cosine_witness'] is True
    assert row['observation'] == {'cache_mode': 'none', 'cache_available': False,
                                  'read_hits': 0, 'normalized_writes': 5}


def test_actual_persistent_warm_cache_has_zero_embeddings_and_same_admission(tmp_path):
    obj, sources, _ = ranker({'first': .7, 'second': .3})
    cache = candidate.semantic_cache.EmbeddingCache(tmp_path / 'cache', candidate.MODEL_IDENTITY)
    expected = obj.rank('query', sources, cache=cache)
    assert expected == [key('first'), key('second')]
    obj.embed_calls.clear()
    assert obj.rank('query', sources, cache=cache) == expected
    assert obj.embed_calls == [] and obj.bge_calls == []
    assert obj.cache_statistics == {'hits': 3, 'misses': 0, 'embedded_texts': 0, 'available': True}
    assert obj.reranker_cases[-1]['observation']['read_hits'] == 3
    assert obj.reranker_cases[-1]['observation']['normalized_writes'] == 0


def test_mixed_cache_observes_warm_witness_and_only_embeds_missing():
    obj, sources, vectors = ranker({'warm': .8, 'cold': .4})
    values = seed(vectors)
    del values[candidate.semantic_cache.content_identity(candidate.MODEL_IDENTITY, 'cold', key('cold'))]
    assert obj.rank('query', sources, cache=Cache(values)) == [key('warm'), key('cold')]
    assert obj.embed_calls == [['cold']] and obj.bge_calls == []
    assert obj.reranker_cases[0]['observation']['read_hits'] == 2


def test_unavailable_cache_remains_unavailable_but_scores_actual_writes():
    obj, sources, vectors = ranker({'first': .7})
    cache = Cache(seed(vectors), available=False)
    assert obj.rank('query', sources, cache=cache) == [key('first')]
    assert obj.embed_calls == [['query', 'first']]
    assert obj.cache_statistics['available'] is False
    assert obj.reranker_cases[0]['observation']['read_hits'] == 0


def test_foreign_cache_is_untouched_and_bound_cache_override_preserved():
    obj, sources, vectors = ranker({'first': .7})
    foreign = Cache(model='0' * 64)
    obj.cache = foreign
    assert obj.rank('query', sources) == [key('first')]
    assert foreign.reads == foreign.writes == []
    assert obj.reranker_cases[0]['observation']['cache_mode'] == 'foreign_ignored'
    obj.embed_calls.clear()
    assert obj.rank('query', sources, cache=Cache(seed(vectors))) == [key('first')]
    assert obj.embed_calls == [] and foreign.reads == foreign.writes == []


def test_bge_inclusive_boundary_keeps_unfiltered_original_list():
    obj, sources, _ = ranker({'first': .5, 'second': .4, 'third': .3},
                            {'first': [-100.0], 'second': [candidate.QUERY_PROFILE['minimum_logit']]})
    assert obj.rank('query', sources) == [key('first'), key('second'), key('third')]
    assert obj.bge_calls == ['first', 'second']
    assert obj.reranker_cases[0]['cosine_witness'] is False
    assert obj.reranker_cases[0]['bge_witness_logit'] == candidate.QUERY_PROFILE['minimum_logit']


def test_no_witness_rejects_whole_query_and_never_promotes_ineligible_window():
    obj, sources, _ = ranker({'first': .4, 'ineligible': .2}, {'ineligible': [100.0]})
    assert obj.rank('query', sources) == []
    assert obj.bge_calls == ['first']
    assert obj.reranker_cases[0]['returned_minilm_windows'] == 0


def test_empty_scope_runs_no_embeddings_or_bge():
    obj, _, _ = ranker({})
    assert obj.rank('query', ()) == []
    assert obj.embed_calls == obj.bge_calls == []


@pytest.mark.parametrize('values', [[], [0.0, 1.0], [float('nan')], [True]])
def test_invalid_or_incomplete_bge_witness_does_not_publish_case(values):
    obj, sources, _ = ranker({'first': .4}, {'first': values})
    with pytest.raises(ValueError):
        obj.rank('query', sources)
    assert obj.reranker_cases == []


def test_changed_original_order_is_rejected(monkeypatch):
    obj, sources, _ = ranker({'first': .7, 'second': .3})
    original = candidate.MINILM_CLASS.rank
    monkeypatch.setattr(candidate.MINILM_CLASS, 'rank',
                        lambda *args, **kwargs: list(reversed(original(*args, **kwargs))))
    with pytest.raises(ValueError, match='original eligible ordering'):
        obj.rank('query', sources)
    assert obj.bge_calls == [] and obj.reranker_cases == []


@pytest.mark.parametrize('expired', [False, True])
def test_stop_after_original_rank_before_or_admission(monkeypatch, expired):
    obj, sources, _ = ranker({'first': .7})
    state = {'done': False, 'time': 0.0}
    original = candidate.MINILM_CLASS.rank

    def finish(*args, **kwargs):
        result = original(*args, **kwargs)
        state.update(done=True, time=61.0)
        return result

    monkeypatch.setattr(candidate.MINILM_CLASS, 'rank', finish)
    monkeypatch.setattr(candidate, 'monotonic', lambda: state['time'])
    with pytest.raises(TimeoutError):
        obj.rank('query', sources, cancelled=lambda: state['done'] and not expired)
    assert obj.bge_calls == [] and obj.reranker_cases == []


def test_candidate_and_locator_bounds_before_inference():
    obj, _, _ = ranker({'first': .7})
    with pytest.raises(candidate.semantic.SemanticCapacityExceeded):
        obj.rank('query', ((key(str(n)), 'first') for n in range(501)))
    with pytest.raises(ValueError, match='exact semantic source locator'):
        obj.rank('query', [('unscoped-key', 'first')])
    assert obj.embed_calls == obj.bge_calls == []


def test_changed_minilm_eligibility_rejected_before_inference():
    obj, sources, _ = ranker({'first': .7})
    obj.minimum_similarity = .4
    with pytest.raises(ValueError, match='eligibility profile'):
        obj.rank('query', sources)
    assert obj.embed_calls == []


def test_frozen_calibration_receipt_and_source_match_without_inference():
    candidate.verify_frozen_inputs()


def test_unseen_fixture_rejected_before_evaluation(monkeypatch):
    monkeypatch.setattr(qualification, 'evaluate', lambda *args: pytest.fail('Model reached'))
    with pytest.raises(ValueError, match='three frozen historical topic fixtures'):
        qualification.run(b'not an authorized topic fixture', 'unused', 'unused')


def reference_and_reports():
    root = Path(__file__).resolve().parents[2]
    reference = json.loads((root / 'docs/evidence/res11-or-query-20261209/immutable-3606-reference.json').read_bytes())
    reports = {}
    for axis in guard.AXES:
        base = deepcopy(reference['axes'][axis])
        count = base['overall']['negative_queries']
        base['overall']['negative_false_positive_rate'] = 0.0
        reports[axis] = {'fixture_sha256': base['fixture_sha256'], 'source_checks': 'PASS',
            'semantic_status': 'EXECUTED', 'executed_modes': ['thematic', 'semantic'],
            'qualification': 'NOT_DECIDED', 'diagnostic_or_query_cascade': {
                'profile': candidate.QUERY_PROFILE, 'calibration_provenance': candidate.PROVENANCE},
            'modes': {'semantic': {'overall': base['overall'], 'by_language': base['by_language'],
                                    'cases': [{'false_positive': False} for _ in range(count)]}}}
    return reference, reports


def test_topic_guard_keeps_original_reference_and_distinct_full_qualification():
    reference, reports = reference_and_reports()
    result = guard.assess(reference, reports)
    assert result['three_topic_prerequisite'] == 'PASS'
    assert result['ordinary_five_axis_qualification'] == result['fresh_acceptance'] == 'NOT_RUN'
    reports['gold']['modes']['semantic']['by_language']['uk']['recall'] = 5 / 6
    result = guard.assess(reference, reports)
    assert result['violations'] == ['gold/uk/recall_loss']


def test_topic_guard_pooled_and_individual_limits_are_not_relaxed():
    reference, reports = reference_and_reports()
    gold = reports['gold']['modes']['semantic']
    gold['cases'][0]['false_positive'] = True
    gold['overall']['negative_false_positive_rate'] = 1 / 6
    assert guard.assess(reference, reports)['three_topic_prerequisite'] == 'PASS'
    holdout = reports['holdout-topic']['modes']['semantic']
    holdout['cases'][0]['false_positive'] = True
    holdout['overall']['negative_false_positive_rate'] = 1 / 8
    assert guard.assess(reference, reports)['violations'] == ['pooled/negative_false_positive_rate']
    gold['cases'][1]['false_positive'] = True
    gold['overall']['negative_false_positive_rate'] = 2 / 6
    assert 'gold/negative_false_positive_rate' in guard.assess(reference, reports)['violations']


def test_topic_guard_refuses_replaced_reference_or_missing_axis():
    reference, reports = reference_and_reports()
    reference['limits']['maximum_pooled_topic_fpr'] = .2
    with pytest.raises(ValueError, match='immutable reference'):
        guard.assess(reference, reports)
