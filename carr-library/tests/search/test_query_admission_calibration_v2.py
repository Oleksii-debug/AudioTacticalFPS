"""Frozen calibration boundaries; synthetic values only, no model initialization."""
import importlib.util
from pathlib import Path

import pytest


def module(name):
    import sys
    scripts = Path(__file__).resolve().parents[2] / 'scripts'
    sys.path.insert(0, str(scripts))
    try:
        spec = importlib.util.spec_from_file_location(name, scripts / (name + '.py'))
        result = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(result)
        return result
    finally:
        sys.path.pop(0)


SCORER = module('score_query_admission_calibration_v2')
SELECTOR = module('select_query_admission_calibration_v2')


class Engine:
    model = object()

    def __init__(self):
        self.calls = []
        self.vectors = [[.2, .3], [.4, .5]]

    def embed(self, texts, *, batch_size):
        self.calls.append((texts, batch_size))
        yield from self.vectors


def test_recording_preserves_real_delegate_inputs_and_output_objects():
    delegate = Engine()
    recording = SCORER.RecordingEngine(delegate)
    recording.expected = ['query', 'exact source']
    values = list(recording.embed(['query', 'exact source'], batch_size=16))
    assert values[0] is delegate.vectors[0] and values[1] is delegate.vectors[1]
    assert delegate.calls == [(['query', 'exact source'], 16)]
    assert recording.recorded == [(.2, .3), (.4, .5)]
    assert recording.model is delegate.model


@pytest.mark.parametrize('texts,batch', [(['query', 'different source'], 16),
                                       (['query'], 16), (['query', 'exact source'], 1)])
def test_recording_refuses_changed_text_or_batch_before_delegate(texts, batch):
    delegate = Engine()
    recording = SCORER.RecordingEngine(delegate)
    recording.expected = ['query', 'exact source']
    with pytest.raises(ValueError, match='two-text profile'):
        list(recording.embed(texts, batch_size=batch))
    assert delegate.calls == []


def test_recording_refuses_duplicate_native_batch():
    delegate = Engine()
    recording = SCORER.RecordingEngine(delegate)
    recording.expected = ['q', 'd']
    list(recording.embed(['q', 'd'], batch_size=16))
    with pytest.raises(ValueError, match='two-text profile'):
        list(recording.embed(['q', 'd'], batch_size=16))
    assert len(delegate.calls) == 1


def test_unknown_fixture_fails_before_model_initialization(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('A foreign corpus must not initialize a model.')
    monkeypatch.setattr(SCORER.semantic, 'OfflineSemanticRanker', forbidden)
    with pytest.raises(ValueError, match='unchanged independent calibration'):
        SCORER.score(b'{}', 'absent', 'absent')


@pytest.mark.parametrize('b,m,expected', [(None, None, False), (-4., None, True),
                                       (None, .5, True), (-3., .6, False), (-3., .5, True)])
def test_or_inclusive_edges_and_disabled_endpoints(b, m, expected):
    assert SELECTOR.admitted({'logit': -4., 'cosine': .5}, b, m) is expected


def test_pair_metrics_report_false_positives_and_missing_positive():
    pairs = [{'relevant': True, 'logit': -4., 'cosine': .5},
             {'relevant': True, 'logit': -6., 'cosine': .3},
             {'relevant': False, 'logit': -5., 'cosine': .6}]
    result = SELECTOR.metrics(pairs, -4., .5)
    assert result == {'positives': 2, 'negatives': 1, 'true_positives': 1,
                      'false_positives': 1, 'recall': .5, 'false_positive_rate': 1.,
                      'returned_precision': .5}
