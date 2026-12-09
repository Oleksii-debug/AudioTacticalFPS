"""Diagnostic admission boundaries with doubles; not model quality evidence."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import sys

import pytest

from carr_library import semantic


scripts = Path(__file__).resolve().parents[2] / 'scripts'
spec = importlib.util.spec_from_file_location('evaluate_retrieval', scripts / 'evaluate_retrieval.py')
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
spec = importlib.util.spec_from_file_location('cascade_diagnostic', scripts / 'evaluate_retrieval_cascade.py')
cascade = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {'evaluate_retrieval': base}):
    spec.loader.exec_module(cascade)


class PairTokenizer:
    truncation = padding = None

    def encode(self, query, document, add_special_tokens=True):
        assert add_special_tokens
        ids = [0, *(ord(c) for c in query), 2, 2, *(ord(c) for c in document), 2]
        return SimpleNamespace(ids=ids, attention_mask=[1] * len(ids), overflowing=[])


def ranker(monkeypatch, admitted, scores):
    obj = object.__new__(cascade.DiagnosticCascade)
    obj.coverage = PairTokenizer()
    obj.reranker_cases = []
    obj.calls = []

    def rerank(query, documents, *, batch_size):
        obj.calls.append((query, list(documents), batch_size))
        yield from scores

    obj.reranker = SimpleNamespace(model=SimpleNamespace(tokenizer=PairTokenizer()), rerank=rerank)
    monkeypatch.setattr(semantic.OfflineSemanticRanker, 'rank', lambda *args, **kwargs: list(admitted))
    return obj


def test_fixed_gate_cannot_promote_a_minilm_rejected_source(monkeypatch):
    obj = ranker(monkeypatch, ['c', 'a', 'b'], [-0.001, 0.0, 3.5])
    inputs = [('a', 'one'), ('b', 'two'), ('c', 'three'), ('d', 'unadmitted')]
    assert obj.rank('ask', inputs) == ['b', 'a']
    assert obj.calls == [('ask', ['three', 'one', 'two'], 4)]
    assert obj.reranker_cases == [{'minilm_admitted_windows': 3,
        'reranker_executed_pairs': 3, 'reranker_admitted_windows': 2}]


def test_empty_minilm_admission_cannot_run_or_admit_a_pair(monkeypatch):
    obj = ranker(monkeypatch, [], [9.0])
    assert obj.rank('ask', [('a', 'one')]) == []
    assert obj.calls == []


@pytest.mark.parametrize('scores', [[], [1.0, 2.0], [float('nan')], [float('inf')], [True]])
def test_incomplete_or_invalid_scores_never_publish_partial_results(monkeypatch, scores):
    obj = ranker(monkeypatch, ['a'], scores)
    with pytest.raises(ValueError):
        obj.rank('ask', [('a', 'one')])
    assert obj.reranker_cases == []


def test_stop_after_native_inference_does_not_publish_success(monkeypatch):
    obj = ranker(monkeypatch, ['a'], [5.0])
    with pytest.raises(TimeoutError):
        obj.rank('ask', [('a', 'one')], cancelled=lambda: bool(obj.calls))
    assert obj.reranker_cases == []


def test_pair_limit_includes_both_query_and_document(monkeypatch):
    obj = ranker(monkeypatch, ['a'], [5.0])
    with pytest.raises(semantic.SemanticCapacityExceeded):
        obj.rank('q' * 255, [('a', 'd' * 255)])
    assert obj.calls == []


def test_same_length_changed_tokens_are_not_accepted(monkeypatch):
    obj = ranker(monkeypatch, ['a'], [5.0])
    original = obj.reranker.model.tokenizer.encode

    def changed(*args, **kwargs):
        result = original(*args, **kwargs)
        result.ids[-2] += 1
        return result

    obj.reranker.model.tokenizer.encode = changed
    with pytest.raises(ValueError, match='changed or truncated'):
        obj.rank('ask', [('a', 'one')])
    assert obj.calls == []


def test_noncontiguous_mask_cannot_hide_a_runtime_token(monkeypatch):
    obj = ranker(monkeypatch, ['a'], [5.0])
    original = obj.reranker.model.tokenizer.encode

    def split_mask(*args, **kwargs):
        result = original(*args, **kwargs)
        result.ids.insert(2, 1)
        result.attention_mask.insert(2, 0)
        return result

    obj.reranker.model.tokenizer.encode = split_mask
    with pytest.raises(ValueError, match='splits source tokens'):
        obj.rank('ask', [('a', 'one')])
    assert obj.calls == []


def test_unexpected_bundle_inventory_fails_before_runtime_load(tmp_path):
    (tmp_path / 'onnx').mkdir()
    for name in cascade.RERANKER['hashes']:
        (tmp_path / name).write_bytes(b'wrong')
    (tmp_path / 'extra.bin').write_bytes(b'unapproved')
    with pytest.raises(ValueError, match='unexpected'):
        with cascade.verified_bundle(tmp_path):
            pytest.fail('A changed inventory cannot reach initialization')


def test_publisher_hashes_cannot_be_substituted_by_local_files(tmp_path):
    (tmp_path / 'onnx').mkdir()
    for name in cascade.RERANKER['hashes']:
        (tmp_path / name).write_bytes(b'wrong')
    with pytest.raises(ValueError, match='SHA256 mismatch'):
        with cascade.verified_bundle(tmp_path):
            pytest.fail('Unapproved bytes cannot reach initialization')
