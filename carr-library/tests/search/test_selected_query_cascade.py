"""Frozen query-gate contracts through the original ranker; no model inference."""
from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import evaluate_selected_query_cascade as candidate


class Tokenizer:
    truncation = padding = None

    def encode(self, text, pair=None, add_special_tokens=True):
        assert add_special_tokens
        ids = [0, *(ord(c) for c in text), 2]
        if pair is not None:
            ids += [2, *(ord(c) for c in pair), 2]
        return SimpleNamespace(ids=ids, attention_mask=[1] * len(ids), overflowing=[])


def unit(cosine):
    return [cosine, math.sqrt(1 - cosine * cosine), *([0.] * 382)]


def ranker(cosines, logits):
    obj = object.__new__(candidate.SelectedQueryCascade)
    obj.minimum_similarity = .25
    obj.tokenizer = Tokenizer()
    obj.coverage = Tokenizer()
    obj.calls, obj.embedding_calls, obj.reranker_cases = [], [], []

    def embed(texts, *, batch_size):
        assert batch_size == 16
        obj.embedding_calls.append(list(texts))
        for text in texts:
            yield unit(1. if text == 'ask' else cosines[text])

    def rerank(query, documents, *, batch_size):
        assert query == 'ask' and batch_size == 1 and len(documents) == 1
        obj.calls.append(documents[0])
        yield from logits[documents[0]]

    obj.engine = SimpleNamespace(model=SimpleNamespace(tokenizer=Tokenizer()), embed=embed)
    obj.reranker = SimpleNamespace(model=SimpleNamespace(tokenizer=Tokenizer()), rerank=rerank)
    return obj


def test_real_minilm_order_and_all_eligible_keys_survive_one_later_witness():
    obj = ranker({'one': .8, 'two': .5, 'three': .3, 'outside': .2},
                 {'one': [-8.], 'two': [candidate.PROFILE['minimum_logit']]})
    result = obj.rank('ask', [('c', 'three'), ('d', 'outside'), ('b', 'two'), ('a', 'one')])
    assert result == ['a', 'b', 'c']
    assert obj.calls == ['one', 'two']
    assert obj.reranker_cases[0]['returned_minilm_windows'] == 3
    candidate.validate_case_decisions(obj.reranker_cases, 1)


def test_real_minilm_boundary_and_ties_are_unchanged():
    obj = ranker({'same_a': .5, 'same_c': .5, 'boundary': .25, 'outside': .24}, {'same_a': [0.]})
    assert obj.rank('ask', [('c', 'same_c'), ('b', 'boundary'), ('a', 'same_a'), ('d', 'outside')]) == ['a', 'c', 'b']
    assert obj.calls == ['same_a']


def test_disabled_fallback_cannot_rescue_even_maximal_minilm_cosine():
    obj = ranker({'one': 1., 'two': .9}, {'one': [-9.], 'two': [-8.]})
    assert obj.rank('ask', [('a', 'one'), ('b', 'two')]) == []
    assert obj.calls == ['one', 'two']
    candidate.validate_case_decisions(obj.reranker_cases, 1)


def test_no_eligible_windows_cannot_run_or_promote_bge():
    obj = ranker({'outside': .2}, {})
    assert obj.rank('ask', [('a', 'outside')]) == []
    assert obj.calls == []
    candidate.validate_case_decisions(obj.reranker_cases, 1)


@pytest.mark.parametrize('scores', [[], [0., 1.], [float('nan')], [float('inf')], [True]])
def test_invalid_or_incomplete_witness_never_publishes_admission(scores):
    obj = ranker({'one': .8}, {'one': scores})
    with pytest.raises(ValueError):
        obj.rank('ask', [('a', 'one')])
    assert obj.reranker_cases == []


def test_original_duplicate_locator_guard_runs_before_bge():
    obj = ranker({'one': .8, 'two': .6}, {'one': [0.], 'two': [0.]})
    with pytest.raises(ValueError, match='Duplicate semantic locator'):
        obj.rank('ask', [('a', 'one'), ('a', 'two')])
    assert obj.calls == [] and obj.embedding_calls == []


def test_bound_is_checked_before_any_model_call():
    obj = ranker({'one': .8}, {'one': [0.]})
    with pytest.raises(candidate.semantic.SemanticCapacityExceeded):
        obj.rank('ask', ((str(i), 'one') for i in range(501)))
    assert obj.calls == [] and obj.embedding_calls == []


def test_original_full_single_text_tokens_are_required_before_embeddings():
    obj = ranker({}, {})
    with pytest.raises(candidate.semantic.SemanticCapacityExceeded):
        obj.rank('ask', [('a', 'x' * 128)])
    assert obj.calls == [] and obj.embedding_calls == []


def test_complete_bge_pair_budget_is_checked_before_reranking():
    obj = ranker({'one': .8}, {})
    obj.coverage.encode = lambda *a, **k: SimpleNamespace(ids=list(range(513)), overflowing=[])
    with pytest.raises(candidate.semantic.SemanticCapacityExceeded):
        obj.rank('ask', [('a', 'one')])
    assert obj.calls == []


def test_changed_runtime_pair_tokens_cannot_supply_a_witness():
    obj = ranker({'one': .8}, {})
    original = obj.reranker.model.tokenizer.encode

    def changed(*args, **kwargs):
        value = original(*args, **kwargs)
        value.ids[-2] += 1
        return value

    obj.reranker.model.tokenizer.encode = changed
    with pytest.raises(ValueError, match='changed or truncated'):
        obj.rank('ask', [('a', 'one')])
    assert obj.calls == []


def test_cancellation_after_native_witness_cannot_publish_partial_success():
    obj = ranker({'one': .8}, {'one': [0.]})
    with pytest.raises(TimeoutError):
        obj.rank('ask', [('a', 'one')], cancelled=lambda: bool(obj.calls))
    assert obj.reranker_cases == []


def test_expired_shared_deadline_after_native_call_cannot_publish(monkeypatch):
    obj = ranker({'one': .8}, {'one': [0.]})
    monkeypatch.setattr(candidate, 'monotonic', lambda: 2. if obj.calls else 0.)
    with pytest.raises(TimeoutError):
        obj.rank('ask', [('a', 'one')], timeout=1.)
    assert obj.reranker_cases == []


def test_changed_original_floor_refused_without_models():
    obj = ranker({'one': .8}, {'one': [0.]})
    obj.minimum_similarity = .40
    with pytest.raises(ValueError, match='original admission floor'):
        obj.rank('ask', [('a', 'one')])
    assert obj.calls == [] and obj.embedding_calls == []


def test_unknown_fixture_fails_before_runtime_or_source_access(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('A foreign fixture cannot reach source/model execution')
    monkeypatch.setattr(candidate, 'source_identity', forbidden)
    monkeypatch.setattr(candidate.importlib.metadata, 'version', forbidden)
    with pytest.raises(ValueError, match='five unchanged original fixtures'):
        candidate.run(b'foreign cohort', 'unused', 'unused')


def test_changed_profile_bytes_fail_even_if_threshold_remains_valid(monkeypatch, tmp_path):
    profile = deepcopy(candidate.FROZEN)
    profile['profile']['minimum_logit'] -= .01
    path = tmp_path / 'changed-profile.json'
    path.write_text(json.dumps(profile))
    monkeypatch.setattr(candidate, 'PROFILE_PATH', path)
    with pytest.raises(ValueError, match='selected profile changed'):
        candidate.load_profile()


def test_frozen_original_sources_and_numeric_gate_are_still_exact():
    identities = candidate.source_identity()
    assert all(identities[path] == digest for path, digest in candidate.FROZEN['unchanged_source_sha256'].items())
    assert sha256(candidate.PROFILE_PATH.read_bytes()).hexdigest() == candidate.PROFILE_SHA256


@pytest.mark.parametrize('mutation', ['early_stop', 'unscored_rejection', 'partial_return', 'no_witness', 'boolean_count'])
def test_offline_decision_audit_rejects_missing_or_inconsistent_witness(mutation):
    row = {'minilm_admitted_windows': 2, 'reranker_executed_pairs': 1,
           'executed_logits': [0.], 'query_admitted': True, 'returned_minilm_windows': 2}
    if mutation == 'early_stop':
        row.update(reranker_executed_pairs=2, executed_logits=[0., -9.])
    elif mutation == 'unscored_rejection':
        row.update(executed_logits=[-9.], query_admitted=False, returned_minilm_windows=0)
    elif mutation == 'partial_return':
        row['returned_minilm_windows'] = 1
    elif mutation == 'no_witness':
        row['executed_logits'] = [-9.]
    else:
        row['reranker_executed_pairs'] = True
    with pytest.raises(ValueError):
        candidate.validate_case_decisions([row], 1)
