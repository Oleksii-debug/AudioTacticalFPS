"""Diagnostic evidence admission; no neural inference or production tuning."""
import json
import sys
from hashlib import sha256
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import calibrate_retrieval as c
import diagnose_prominence as d


def result():
    metrics = dict(recall=1., mrr=.9, precision=.5, negative_false_positive_rate=.5)
    return {'modes': {'semantic': {'overall': dict(metrics),
                                   'by_language': {l: dict(metrics) for l in ('en', 'uk')}}}}


@pytest.mark.parametrize('bad', [float('nan'), float('inf'), -float('inf'), -0.01, 1.01, True, None, '0.5', 10**400],
                         ids=['nan', 'inf', 'negative-inf', 'negative', 'large', 'bool', 'none', 'text', 'huge'])
@pytest.mark.parametrize('field,scope', [('recall', 'overall'), ('mrr', 'uk'), ('precision', 'overall'),
                                        ('negative_false_positive_rate', 'en')])
def test_invalid_metric_refused(bad, field, scope):
    baseline, candidate = result(), result()
    metrics = candidate['modes']['semantic']
    row = metrics['overall'] if scope == 'overall' else metrics['by_language'][scope]
    row[field] = bad
    with pytest.raises(ValueError, match='metric'):
        c.select({c.BASELINE: baseline, .35: candidate})


@pytest.mark.parametrize('scope', ['overall', 'uk'])
def test_missing_metric_refused(scope):
    candidate = result()
    metrics = candidate['modes']['semantic']
    row = metrics['overall'] if scope == 'overall' else metrics['by_language'][scope]
    del row['precision']
    with pytest.raises(ValueError, match='metric'):
        c.select({c.BASELINE: result(), .35: candidate})


def test_nonfinite_baseline_refused():
    baseline = result()
    baseline['modes']['semantic']['overall']['recall'] = float('nan')
    with pytest.raises(ValueError, match='metric'):
        c.select({c.BASELINE: baseline})


def test_finite_regression_and_boundary_values():
    baseline, improved, worse = result(), result(), result()
    improved['modes']['semantic']['overall']['negative_false_positive_rate'] = 0
    worse['modes']['semantic']['by_language']['uk']['recall'] = 0.
    worse['modes']['semantic']['overall']['negative_false_positive_rate'] = 0
    assert c.select({c.BASELINE: baseline, .35: improved, .4: worse}) == .35
    assert not c.retains_quality(worse, baseline)


def fixture(prefix, *, duplicate=None):
    data = {'schema': 'carr-retrieval-gold/1',
            'documents': [{'id': 'a', 'text': f'{prefix} archival note'},
                          {'id': 'b', 'text': f'{prefix} botanical text'}],
            'queries': [{'language': 'en', 'text': f'{prefix} Café archive', 'relevant': ['a']},
                        {'language': 'en', 'text': f'{prefix} impossible number', 'relevant': []},
                        {'language': 'uk', 'text': f'{prefix} архівний запис', 'relevant': ['a']},
                        {'language': 'uk', 'text': f'{prefix} невідомий номер', 'relevant': []}]}
    if duplicate is not None:
        data['queries'].append({'language': 'en', 'text': prefix + duplicate, 'relevant': []})
    return json.dumps(data, ensure_ascii=False).encode('utf-8')


@pytest.mark.parametrize('variant', [' CAFE\u0301 archive', ' Café  archive', ' Ｃafé archive'],
                         ids=['unicode', 'spaces', 'compatibility'])
@pytest.mark.parametrize('which', ['calibration', 'holdout'])
def test_duplicate_normalized_query_refused(variant, which):
    a = fixture('alpha', duplicate=variant if which == 'calibration' else None)
    b = fixture('beta', duplicate=variant if which == 'holdout' else None)
    with pytest.raises(ValueError, match='normalized query'):
        c.check_split(a, b)


def test_distinct_splits_are_admitted():
    c.check_split(fixture('alpha'), fixture('beta'))


@pytest.mark.parametrize('runner', [c, d], ids=['threshold', 'prominence'])
@pytest.mark.parametrize('languages', [(), ('en',), ('en', 'uk', 'sk')], ids=['empty', 'missing', 'extra'])
def test_report_languages_bound_to_fixture(monkeypatch, runner, languages):
    calls = []
    def fake(raw, model, k, *, minimum_similarity, minimum_prominence=None):
        calls.append(raw)
        r = result()
        rows = r['modes']['semantic']['by_language']
        r['modes']['semantic']['by_language'] = {l: dict(rows['en']) for l in languages}
        r.update(model_identity='model', harness_sha256='harness', module_sha256={}, versions={},
                 fixture_sha256=sha256(raw).hexdigest(), k=k, semantic_status='EXECUTED',
                 runtime_profile=dict(minimum_similarity=minimum_similarity, minimum_prominence=minimum_prominence),
                 source_evidence={'semantic': {'status': 'PASS', 'verified_hits': 1}})
        return r
    monkeypatch.setattr(runner, 'evaluate', fake)
    a, b = fixture('alpha'), fixture('beta')
    with pytest.raises(ValueError, match='[Ll]anguage metrics'):
        runner.run(a, b, Path('unused'), 5)
    assert calls == [a]


@pytest.mark.parametrize('runner', [c, d], ids=['threshold', 'prominence'])
def test_valid_report_still_uses_calibration_only(monkeypatch, runner):
    calls = []
    a, b = fixture('alpha'), fixture('beta')
    def fake(raw, model, k, *, minimum_similarity, minimum_prominence=None):
        calls.append(raw)
        r = result()
        r.update(model_identity='model', harness_sha256='harness', module_sha256={}, versions={},
                 fixture_sha256=sha256(raw).hexdigest(), k=k, semantic_status='EXECUTED',
                 runtime_profile=dict(minimum_similarity=minimum_similarity, minimum_prominence=minimum_prominence),
                 source_evidence={'semantic': {'status': 'PASS', 'verified_hits': 1}})
        return r
    monkeypatch.setattr(runner, 'evaluate', fake)
    out = runner.run(a, b, Path('unused'), 5)
    assert calls == [a] * len(runner.GRID) + [b]
    assert out['production_change'] is False
    assert out['qualification'] == 'NOT_DECIDED'
