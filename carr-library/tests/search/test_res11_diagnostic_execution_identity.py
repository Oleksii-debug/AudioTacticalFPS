"""Synthetic diagnostic receipt identity, not model inference or tuning."""
from hashlib import sha256
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from calibrate_retrieval import measurement_identity

RAW = b'synthetic fixture identity'


def receipt(k=5, prominence=None):
    return dict(model_identity='model', harness_sha256='harness',
                module_sha256={'search': 'hash'}, versions={'onnx': 'version'},
                fixture_sha256=sha256(RAW).hexdigest(), k=k, semantic_status='EXECUTED',
                runtime_profile={'minimum_similarity': .25, 'minimum_prominence': prominence,
                                 'threads': 2, 'diagnostic_threshold_override': True,
                                 'requested_provider': 'CPUExecutionProvider'})


@pytest.mark.parametrize('field,value', [
    ('k', 5.0), ('model_identity', True), ('model_identity', ''),
    ('harness_sha256', None), ('module_sha256', []), ('versions', []),
    ('fixture_sha256', 'wrong'), ('semantic_status', 'NOT_RUN'),
    ('runtime_profile', None),
])
def test_invalid_identity_rejected(field, value):
    report = receipt()
    report[field] = value
    with pytest.raises(RuntimeError, match='identity'):
        measurement_identity(report, RAW, 5, .25)


@pytest.mark.parametrize('field,value', [
    ('threads', 2.0), ('diagnostic_threshold_override', 1),
    ('requested_provider', 'OtherExecutionProvider'), ('threads', float('nan')),
    ('minimum_similarity', .30), ('minimum_prominence', 0.),
])
def test_unswept_profile_drift_rejected(field, value):
    prior = measurement_identity(receipt(), RAW, 5, .25)
    report = receipt()
    report['runtime_profile'][field] = value
    with pytest.raises(RuntimeError, match='identity'):
        measurement_identity(report, RAW, 5, .25, previous=prior)


@pytest.mark.parametrize('value', [False, 0, float('nan')])
def test_prominence_requires_exact_requested_value(value):
    with pytest.raises(RuntimeError, match='identity'):
        measurement_identity(receipt(prominence=value), RAW, 5, .25, prominence=0.)


def test_bool_cutoff_rejected():
    with pytest.raises(RuntimeError, match='identity'):
        measurement_identity(receipt(k=True), RAW, 1, .25)


def test_mutated_shared_receipt_cannot_rewrite_prior_identity():
    report = receipt()
    prior = measurement_identity(report, RAW, 5, .25)
    report['versions']['onnx'] = 'changed'
    with pytest.raises(RuntimeError, match='identity'):
        measurement_identity(report, RAW, 5, .25, previous=prior)


def test_only_requested_sweep_parameter_may_change():
    prior = measurement_identity(receipt(), RAW, 5, .25)
    report = receipt()
    report['runtime_profile']['minimum_similarity'] = .35
    assert measurement_identity(report, RAW, 5, .35, previous=prior) == prior
    prior = measurement_identity(receipt(prominence=0.), RAW, 5, .25, prominence=0.)
    assert measurement_identity(receipt(prominence=.2), RAW, 5, .25,
                                prominence=.2, previous=prior) == prior


@pytest.mark.parametrize('runner_name', ['calibrate_retrieval', 'diagnose_prominence'])
@pytest.mark.parametrize('drift', [False, True], ids=['valid-sweep', 'provider-drift'])
def test_runner_admission_before_selection(monkeypatch, runner_name, drift):
    import importlib
    import json
    runner = importlib.import_module(runner_name)

    def fixture(prefix):
        return json.dumps({'schema': 'carr-retrieval-gold/1',
            'documents': [{'id': 'a', 'text': prefix+' archive'},
                          {'id': 'b', 'text': prefix+' plant'}],
            'queries': [{'language': 'en', 'text': prefix+' archive query', 'relevant': ['a']},
                        {'language': 'en', 'text': prefix+' unknown query', 'relevant': []}]}).encode()

    calibration, holdout = fixture('alpha'), fixture('beta')
    calls = []

    def fake(raw, model, k, *, minimum_similarity, minimum_prominence=None):
        calls.append(raw)
        report = receipt(k, minimum_prominence)
        report['fixture_sha256'] = sha256(raw).hexdigest()
        report['runtime_profile']['minimum_similarity'] = minimum_similarity
        if drift and len(calls) == 2:
            report['runtime_profile']['requested_provider'] = 'OtherExecutionProvider'
        metrics = dict(recall=1., mrr=1., precision=.2, negative_false_positive_rate=0.)
        report['modes'] = {'semantic': {'overall': metrics, 'by_language': {'en': metrics}}}
        report['source_evidence'] = {'semantic': {'status': 'PASS', 'verified_hits': 1}}
        return report

    monkeypatch.setattr(runner, 'evaluate', fake)
    if drift:
        monkeypatch.setattr(runner, 'select', lambda *args, **kwargs: pytest.fail('must not select'))
        with pytest.raises(RuntimeError, match='identity'):
            runner.run(calibration, holdout, Path('unused'), 5)
        assert calls == [calibration, calibration]
    else:
        result = runner.run(calibration, holdout, Path('unused'), 5)
        assert calls == [calibration] * len(runner.GRID) + [holdout]
        assert result['production_change'] is False
        assert result['qualification'] == 'NOT_DECIDED'
