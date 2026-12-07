"""Fixture admission and threshold preflight; no inference or ranking claim."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import evaluate_retrieval as evaluation
from carr_library import semantic
from carr_library.search import semantic_prominence


GOLD_RAW = json.dumps({
    'schema': 'carr-retrieval-gold/1',
    'documents': [{'id': 'a', 'text': 'Архівний запис'},
                  {'id': 'b', 'text': 'Archive copy'}],
    'queries': [{'language': 'uk', 'text': 'Архівний', 'relevant': ['a']},
                {'language': 'en', 'text': 'Unknown', 'relevant': []}],
}, ensure_ascii=False).encode('utf-8')


class DerivedBytes(bytes):
    pass


@pytest.mark.parametrize('raw', [GOLD_RAW.decode(), bytearray(GOLD_RAW), memoryview(GOLD_RAW),
                                 DerivedBytes(GOLD_RAW), None],
                         ids=['str', 'bytearray', 'memoryview', 'subclass', 'none'])
def test_gold_requires_immutable_exact_bytes(raw):
    with pytest.raises(ValueError, match='immutable bytes'):
        evaluation.load_gold(raw)


@pytest.mark.parametrize('raw', [GOLD_RAW.decode(), bytearray(GOLD_RAW)], ids=['str', 'bytearray'])
def test_invalid_fixture_refused_before_evaluation(raw):
    with pytest.raises(ValueError, match='immutable bytes'):
        evaluation.evaluate(raw, None, 5, thematic_only=True)


def test_valid_fixture_keeps_original_unicode():
    docs, queries = evaluation.load_gold(GOLD_RAW)
    assert docs == {'a': 'Архівний запис', 'b': 'Archive copy'}
    assert queries == [('uk', 'Архівний', {'a'}), ('en', 'Unknown', set())]


BAD_THRESHOLDS = [pytest.param(10**400, id='huge-positive-int'),
       pytest.param(-(10**400), id='huge-negative-int'),
       pytest.param(float('nan'), id='nan'),
       pytest.param(float('inf'), id='inf'),
       pytest.param(-1, id='negative'),
       pytest.param(3, id='above-range'),
       pytest.param(True, id='bool'),
       pytest.param('0.25', id='str')]


@pytest.mark.parametrize('bad', BAD_THRESHOLDS)
def test_invalid_ranker_threshold_before_model_access(monkeypatch, bad):
    def forbidden(*args, **kwargs):
        pytest.fail('Model access must follow threshold admission.')
    monkeypatch.setattr(semantic, '_verified_model_bundle', forbidden, raising=False)
    with pytest.raises(ValueError, match='Invalid similarity threshold'):
        semantic.OfflineSemanticRanker('unused', minimum_similarity=bad)


@pytest.mark.parametrize('bad', BAD_THRESHOLDS)
def test_invalid_evaluator_threshold_before_gold_or_model(monkeypatch, bad):
    def forbidden(*args, **kwargs):
        pytest.fail('Fixture parsing must follow threshold admission.')
    monkeypatch.setattr(evaluation, 'load_gold', forbidden)
    with pytest.raises(ValueError, match='Diagnostic minimum similarity'):
        evaluation.evaluate(GOLD_RAW, 'unused', 5, minimum_similarity=bad)


@pytest.mark.parametrize('bad', BAD_THRESHOLDS)
def test_invalid_prominence_threshold(bad):
    with pytest.raises(ValueError, match='Invalid diagnostic prominence threshold'):
        semantic_prominence.validate_prominence(bad)


@pytest.mark.parametrize('value', [None, 0, 0.25, 1, 2])
def test_valid_prominence_boundaries(value):
    semantic_prominence.validate_prominence(value)


@pytest.mark.parametrize('value', [0, 0.25, 1])
def test_valid_evaluation_threshold_reaches_gold(monkeypatch, value):
    class FixtureBoundary(Exception):
        pass

    def boundary(raw, *, with_works=False):
        assert raw == GOLD_RAW
        assert with_works is True
        raise FixtureBoundary
    monkeypatch.setattr(evaluation, 'load_gold', boundary)
    with pytest.raises(FixtureBoundary):
        evaluation.evaluate(GOLD_RAW, 'unused', 5, minimum_similarity=value)
