"""Binary relevance metrics only; no model/quality claim."""
import importlib.util
import math
from types import SimpleNamespace
from pathlib import Path

import pytest
from _res11_source_fixture import bound_source

script = Path(__file__).resolve().parents[2] / 'scripts/evaluate_retrieval.py'
spec = importlib.util.spec_from_file_location('evaluate_retrieval', script)
evaluation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluation)


@pytest.mark.parametrize('ranked,relevant,k,precision,ndcg', [
    ([], {'a'}, 5, 0, 0),
    (['a'], {'a'}, 5, .2, 1),
    (['x', 'a'], {'a'}, 5, .2, 1/math.log2(3)),
    (['x', 'x', 'a', 'b'], {'a','b'}, 2, .5, (1/math.log2(3))/(1+1/math.log2(3))),
    (['a','b','c'], {'a','b','c'}, 2, 1, 1),
    (['a','a','a'], {'a','b'}, 2, .5, 1/(1+1/math.log2(3))),
    (['x','y','a'], {'a'}, 2, 0, 0),
    (['b','a'], {'a','b','c'}, 5, .4, (1+1/math.log2(3))/(1+1/math.log2(3)+.5)),
])
def test_binary_metrics(ranked, relevant, k, precision, ndcg):
    row = evaluation.score(ranked, relevant, k)
    assert row['precision'] == pytest.approx(precision)
    assert row['ndcg'] == pytest.approx(ndcg)
    assert 0 <= row['recall'] <= 1 and 0 <= row['mrr'] <= 1


@pytest.mark.parametrize('ranked', [[], ['a'], ['a','a']])
def test_negative_is_not_a_positive_metric(ranked):
    row = evaluation.score(ranked, set(), 5)
    assert all(row[k] is None for k in ('precision','ndcg','recall','mrr'))
    assert row['false_positive'] is bool(ranked)


@pytest.mark.parametrize('k', [True, False, 0, -1, 21, 1.0, '5', None])
def test_cutoff_rejected(k):
    with pytest.raises(ValueError, match='cutoff'):
        evaluation.score(['a'], {'a'}, k)


def test_aggregate_macro_not_negative():
    rows = [dict(evaluation.score(['a'], {'a'}, 5), milliseconds=1),
            dict(evaluation.score([], {'b'}, 5), milliseconds=2),
            dict(evaluation.score(['x'], set(), 5), milliseconds=3)]
    result = evaluation.aggregate(rows)
    assert result['precision'] == pytest.approx(.1)
    assert result['ndcg'] == pytest.approx(.5)
    assert result['recall'] == .5 and result['mrr'] == .5
    assert result['negative_false_positive_rate'] == 1
    assert result['p50_ms'] == 2 and result['p95_ms'] == 3


def test_negative_only_aggregate():
    result = evaluation.aggregate([dict(evaluation.score([], set(), 5), milliseconds=1)])
    assert result['precision'] is None and result['ndcg'] is None
    assert result['negative_false_positive_rate'] == 0


@pytest.mark.parametrize('k', [True, 0, 21, 2.0])
def test_direct_evaluation_validates_before_import_or_model(k):
    with pytest.raises(ValueError, match='cutoff'):
        evaluation.evaluate(b'', 'unused', k)


def source_pair():
    hit, page = bound_source('selected', 'edition', 'revision', 'a', 'quoted fragment', 0, 6)
    hit.ref = 'ref'
    return hit, page


def hit(**changes):
    result, _ = source_pair()
    vars(result).update(changes)
    return result


@pytest.mark.parametrize('changes', [dict(edition_id='foreign'), dict(workspace='foreign'),
                                     dict(verified=False), dict(quote=''), dict(quote='fabricated')])
def test_source_failure_before_copy(changes):
    def forbidden(*args):
        pytest.fail('Invalid hit must not be copied or reopened')
    with pytest.raises(RuntimeError, match='original-source verification'):
        evaluation.verify_hit_sources(SimpleNamespace(copy=forbidden, context=forbidden), 'selected',
                                      {'a': 'quoted fragment'}, {'edition': 'a'}, [hit(**changes)])


def test_source_copy_must_match():
    result, page = source_pair()
    calls = []
    def copy(*args):
        calls.append(args)
        return 'different'
    app = SimpleNamespace(copy=copy, context=lambda *args: SimpleNamespace(pages=(page,)))
    with pytest.raises(RuntimeError, match='original-source verification'):
        evaluation.verify_hit_sources(app, 'selected', {'a': 'quoted fragment'},
                                      {'edition': 'a'}, [result])
    assert calls == [('selected', 'ref', 'revision', 'quote')]


def test_all_hits_verified_even_duplicate_editions():
    result, page = source_pair()
    calls = []
    reopened = []
    def copy(*args):
        calls.append(args)
        return 'quoted'
    def context(*args):
        reopened.append(args)
        return SimpleNamespace(pages=(page,))
    ranked = evaluation.verify_hit_sources(SimpleNamespace(copy=copy, context=context), 'selected',
                                          {'a': 'quoted fragment'}, {'edition': 'a'}, [result, result])
    assert ranked == ['a', 'a']
    assert calls == [('selected', 'ref', 'revision', 'quote')] * 2
    assert reopened == [('selected', 'ref', 'revision')] * 2
    assert evaluation.score(ranked, {'a'}, 5)['precision'] == .2
    assert evaluation.source_summary([{'source_verified_hits': len(ranked)}]) == {
        'status': 'PASS', 'verified_hits': 2, 'cases_with_hits': 1}


@pytest.mark.parametrize('counts,expected', [([], ('NOT_EXERCISED', 0, 0)),
                                               ([0, 0], ('NOT_EXERCISED', 0, 0)),
                                               ([0, 2, 1], ('PASS', 3, 2))])
def test_source_evidence_not_vacuous(counts, expected):
    result = evaluation.source_summary([{'source_verified_hits': count} for count in counts])
    assert (result['status'], result['verified_hits'], result['cases_with_hits']) == expected
