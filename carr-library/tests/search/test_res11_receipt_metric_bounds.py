"""Receipt arithmetic from fixture ranks, not model or citation qualification."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from evaluate_retrieval import aggregate, score, source_summary
from verify_retrieval_receipt import verify


METRICS = ('recall', 'mrr', 'precision', 'ndcg')
EPSILON = 5e-13


def fixture(order=(1, 2), *, both=False, duration=0.0):
    # Two synthetic editions, one distractor and a negative cross-language query.
    raw = json.dumps({'schema': 'carr-retrieval-gold/1',
        'documents': [{'id': key, 'text': text} for key, text in
                      [('a', 'Вода чиста.'), ('b', 'Clean water.'), ('c', 'A clock ticks.')]],
        'queries': [{'language': 'uk', 'text': 'Чиста вода', 'relevant': ['a', 'b']},
                    {'language': 'en', 'text': 'Volcano', 'relevant': []}]}).encode()
    rows = []
    for i, (lang, ranks, relevant) in enumerate((('uk', order, {'a', 'b'}),
                                                ('en', (), set())), 1):
        rows.append(dict(ordinal=i, language=lang, milliseconds=duration,
            returned_document_ordinals=list(ranks), source_verified_hits=len(ranks),
            **score(['abc'[n-1] for n in ranks], relevant, 2)))
    data = dict(cases=rows)
    summarize(data)
    evidence = source_summary(rows)
    modes = ['thematic', 'semantic'] if both else ['thematic']
    return raw, dict(schema='carr-retrieval-evaluation/1', ranking_evidence='FIXTURE_DOCUMENT_ORDINALS_V1',
        fixture_sha256=sha256(raw).hexdigest(), documents=3, k=2, executed_modes=modes,
        semantic_status='EXECUTED' if both else 'NOT_RUN',
        source_checks=evidence['status'] if both else 'NOT_RUN', executed_source_checks=evidence['status'],
        source_evidence={'thematic': evidence, 'semantic': deepcopy(evidence) if both else
                         dict(status='NOT_RUN', verified_hits=0, cases_with_hits=0)},
        modes={mode: deepcopy(data) for mode in modes})


def summarize(data):
    rows = data['cases']
    data['overall'] = aggregate(rows)
    data['by_language'] = {row['language']: aggregate([row]) for row in rows}


@pytest.mark.parametrize('metric', METRICS)
@pytest.mark.parametrize('order,invalid', [((3,), -EPSILON), ((1, 2), 1 + EPSILON)])
def test_out_of_domain_case_with_matching_summaries(metric, order, invalid):
    raw, receipt = fixture(order, both=True)
    data = receipt['modes']['semantic']
    data['cases'][0][metric] = invalid
    summarize(data)
    with pytest.raises(ValueError, match='Case ranking metric'):
        verify(raw, receipt)


@pytest.mark.parametrize('scope', ['overall', 'language'])
@pytest.mark.parametrize('metric', METRICS)
@pytest.mark.parametrize('order,invalid', [((3,), -EPSILON), ((1, 2), 1 + EPSILON)])
def test_out_of_domain_summary(scope, metric, order, invalid):
    raw, receipt = fixture(order)
    data = receipt['modes']['thematic']
    target = data['overall'] if scope == 'overall' else data['by_language']['uk']
    target[metric] = invalid
    with pytest.raises(ValueError, match='metrics mismatch'):
        verify(raw, receipt)


@pytest.mark.parametrize('scope', ['overall', 'language'])
def test_case_tolerance_cannot_accumulate_into_summary(scope):
    raw, receipt = fixture((1,))
    data = receipt['modes']['thematic']
    data['cases'][0]['recall'] += 7.5e-13
    summarize(data)
    target = data['overall'] if scope == 'overall' else data['by_language']['uk']
    target['recall'] += 7.5e-13
    with pytest.raises(ValueError, match='metrics mismatch'):
        verify(raw, receipt)


@pytest.mark.parametrize('scope', ['overall', 'language'])
@pytest.mark.parametrize('metric', ['p50_ms', 'p95_ms'])
def test_aggregate_duration_cannot_be_negative(scope, metric):
    raw, receipt = fixture()
    data = receipt['modes']['thematic']
    target = data['overall'] if scope == 'overall' else data['by_language']['uk']
    target[metric] = -EPSILON
    with pytest.raises(ValueError, match='metrics mismatch'):
        verify(raw, receipt)


@pytest.mark.parametrize('both', [False, True])
@pytest.mark.parametrize('order', [(), (3,), (1, 2, 1)])
def test_exact_receipt_preserves_empty_and_duplicate_ranks(both, order):
    raw, receipt = fixture(order, both=both, duration=1.5)
    assert verify(raw, receipt) == {mode: [order, ()] for mode in receipt['executed_modes']}


def test_in_domain_rounding_tolerance_is_retained():
    raw, receipt = fixture((1,))
    data = receipt['modes']['thematic']
    data['cases'][0]['recall'] += EPSILON
    data['overall']['recall'] += EPSILON
    data['by_language']['uk']['recall'] += EPSILON
    assert verify(raw, receipt) == {'thematic': [(1,), ()]}
