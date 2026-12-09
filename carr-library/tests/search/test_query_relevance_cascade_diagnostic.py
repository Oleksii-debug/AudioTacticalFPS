"""Query admission preserves the original authority/order; no model quality claim."""
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import evaluate_query_relevance_cascade as candidate


class Tokenizer:
    truncation = padding = None

    def encode(self, query, document, add_special_tokens=True):
        assert add_special_tokens
        ids = [0, *(ord(c) for c in query), 2, 2, *(ord(c) for c in document), 2]
        return SimpleNamespace(ids=ids, attention_mask=[1] * len(ids), overflowing=[])


def ranker(monkeypatch, admitted, scores):
    obj = object.__new__(candidate.DiagnosticQueryCascade)
    obj.coverage = Tokenizer()
    obj.reranker_cases = []
    obj.calls = []

    def rerank(query, documents, *, batch_size):
        assert batch_size == 1 and len(documents) == 1
        obj.calls.append((query, documents[0]))
        yield from scores[documents[0]]

    obj.reranker = SimpleNamespace(model=SimpleNamespace(tokenizer=Tokenizer()), rerank=rerank)
    monkeypatch.setattr(candidate.MINILM_CLASS, 'rank', lambda *args, **kwargs: list(admitted))
    return obj


def test_one_complete_passing_pair_preserves_all_original_ordered_keys(monkeypatch):
    obj = ranker(monkeypatch, ['c', 'a', 'b'], {'three': [-10.0], 'one': [0.0]})
    assert obj.rank('ask', [('a', 'one'), ('b', 'two'), ('c', 'three'), ('d', 'unadmitted')]) == ['c', 'a', 'b']
    assert obj.calls == [('ask', 'three'), ('ask', 'one')]
    assert obj.reranker_cases == [{'minilm_admitted_windows': 3, 'reranker_executed_pairs': 2,
                                   'query_admitted': True, 'returned_minilm_windows': 3}]


def test_no_admitted_pair_rejects_the_whole_model_query(monkeypatch):
    obj = ranker(monkeypatch, ['a', 'b'], {'one': [-10.0], 'two': [-8.0]})
    assert obj.rank('ask', [('a', 'one'), ('b', 'two')]) == []
    assert len(obj.calls) == 2
    assert obj.reranker_cases[0]['query_admitted'] is False


def test_minilm_empty_scope_cannot_run_or_promote_reranker_candidates(monkeypatch):
    obj = ranker(monkeypatch, [], {})
    assert obj.rank('ask', [('a', 'one')]) == []
    assert obj.calls == []


@pytest.mark.parametrize('values', [[], [0.0, 1.0], [float('nan')], [True]])
def test_invalid_or_incomplete_witness_never_admits_query(monkeypatch, values):
    obj = ranker(monkeypatch, ['a'], {'one': values})
    with pytest.raises(ValueError):
        obj.rank('ask', [('a', 'one')])
    assert obj.reranker_cases == []


def test_stop_after_passing_pair_still_cancels_the_query(monkeypatch):
    obj = ranker(monkeypatch, ['a'], {'one': [0.0]})
    with pytest.raises(TimeoutError):
        obj.rank('ask', [('a', 'one')], cancelled=lambda: bool(obj.calls))
    assert obj.reranker_cases == []


def test_candidate_bound_checked_before_any_gate_inference(monkeypatch):
    obj = ranker(monkeypatch, ['a'], {'one': [0.0]})
    with pytest.raises(candidate.semantic.SemanticCapacityExceeded):
        obj.rank('ask', ((str(i), 'one') for i in range(501)))
    assert obj.calls == []
