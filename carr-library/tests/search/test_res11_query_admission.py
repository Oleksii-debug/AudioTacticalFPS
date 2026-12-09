"""Whole-query admission and calibration contracts; controlled vectors, not model QA."""
from hashlib import sha256
import math
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
from carr_library import semantic

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import calibrate_query_admission as calibration
import evaluate_retrieval as evaluation


def ranker(scores):
    token = SimpleNamespace(ids=[1], attention_mask=[1], overflowing=[])
    tokenizer = SimpleNamespace(truncation=None, padding=None,
                                 encode=lambda *a, **k: token)
    obj = object.__new__(semantic.OfflineSemanticRanker)
    obj.tokenizer = tokenizer
    obj.minimum_similarity = .25
    obj.minimum_query_similarity = None
    values = iter([1., *scores])

    def embed(texts, batch_size):
        for _ in texts:
            value = next(values)
            yield (value, math.sqrt(1 - value * value), *([0.] * 382))

    obj.engine = SimpleNamespace(model=SimpleNamespace(tokenizer=tokenizer), embed=embed)
    candidates = tuple((str(i), 'source ' + str(i)) for i in range(len(scores)))
    return obj, candidates


def test_query_gate_abstains_without_changing_the_document_threshold():
    obj, candidates = ranker([.39, .31, .26])
    obj.minimum_query_similarity = .40
    assert obj.rank('unrelated query', candidates) == []
    assert obj.minimum_similarity == .25
    assert obj.cache_statistics['embedded_texts'] == 4


def test_admitted_query_preserves_lower_scoring_cross_language_candidates_and_order():
    obj, candidates = ranker([.26, .8, .31, .10])
    obj.minimum_query_similarity = .40
    assert obj.rank('relevant multilingual query', candidates) == ['1', '2', '0']


def test_omitted_query_gate_preserves_existing_ranker_behavior():
    obj, candidates = ranker([.39, .31, .26, .1])
    assert obj.rank('query', candidates) == ['0', '1', '2']


@pytest.mark.parametrize('background', [[], [.1], [.1] * 40, [.38] * 40])
def test_admission_does_not_depend_on_background_median_or_small_scope_bypass(background):
    obj, candidates = ranker([.39, *background])
    obj.minimum_query_similarity = .40
    assert obj.rank('query', candidates) == []


def test_exact_boundary_is_inclusive():
    obj, candidates = ranker([.5])
    obj.minimum_query_similarity = .5
    assert obj.rank('query', candidates) == ['0']


@pytest.mark.parametrize('value', [True, -0.1, 1.1, '0.4', float('nan'), float('inf')],
                         ids=['bool', 'negative', 'large', 'str', 'nan', 'inf'])
def test_invalid_query_floor_refused_before_model_loading_and_inference(monkeypatch, value):
    def never(*args, **kwargs):
        pytest.fail('Invalid configuration reached model verification')
    monkeypatch.setattr(semantic, '_verified_model_bundle', never)
    with pytest.raises(ValueError, match='query similarity'):
        semantic.OfflineSemanticRanker('unused', minimum_query_similarity=value)
    obj, candidates = ranker([.9])
    obj.minimum_query_similarity = value
    with pytest.raises(ValueError, match='query similarity'):
        obj.rank('query', candidates)


def test_thematic_mode_cannot_claim_query_floor_execution():
    with pytest.raises(ValueError, match='requires a model'):
        evaluation.evaluate(b'unread', None, 5, thematic_only=True,
                            minimum_query_similarity=.4)


def test_calibration_rejects_noncalibration_bytes_before_inference(monkeypatch):
    monkeypatch.setattr(calibration, 'evaluate', lambda *a, **k: pytest.fail('must not infer'))
    with pytest.raises(ValueError, match='pre-existing independent calibration'):
        calibration.run(b'{"not": "calibration"}', Path('unused'))


def test_calibration_only_changes_query_gate_and_does_not_reselect_on_other_data(monkeypatch):
    raw = (Path(__file__).parent / 'fixtures/res11_threshold_calibration_uk_en_sk.json').read_bytes()
    assert sha256(raw).hexdigest() == calibration.CALIBRATION_SHA256
    calls = []

    def measured(fixture, model, k, **options):
        calls.append((fixture, model, k, options))
        floor = options['minimum_query_similarity']
        # A controlled candidate eliminates negatives but loses positives above
        # .40. The existing per-language/overall loss guard must reject those.
        row = dict(recall=1. if floor <= .40 else .5, mrr=1. if floor <= .40 else .5,
                   precision=.6, negative_false_positive_rate=0. if floor >= .40 else .5)
        return dict(model={'sealed': True}, model_identity='model', harness_sha256='harness',
                    module_sha256={}, versions={}, executed_modes=['thematic', 'semantic'],
                    semantic_status='EXECUTED', runtime_profile=dict(
                        minimum_similarity=.25, diagnostic_threshold_override=False,
                        minimum_query_similarity=floor, diagnostic_query_similarity_override=True,
                        minimum_prominence=None, diagnostic_numeric_evidence=False,
                        requested_provider='CPUExecutionProvider', threads=2),
                    source_evidence={'semantic': {'status': 'PASS', 'verified_hits': 24}},
                    modes={'semantic': {'overall': row, 'by_language': {
                        language: row for language in ('uk', 'en', 'sk')}}})

    monkeypatch.setattr(calibration, 'evaluate', measured)
    monkeypatch.setattr(calibration, 'verify', lambda *_: None)
    result = calibration.run(raw, Path('unused'), 5)
    assert calls == [(raw, Path('unused'), 5, {'minimum_query_similarity': floor})
                     for floor in calibration.GRID]
    assert result['selected_query_similarity'] == .40
    assert result['selection_scope'] == 'CALIBRATION_ONLY_NO_HOLDOUT_INPUT'
    assert result['production_change'] is False
    assert result['independent_acceptance'] == 'NOT_RUN'


def test_invalid_query_floor_cli_rejected_before_io(monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['evaluate_retrieval.py', '--fixture', 'absent',
                                     '--model-dir', 'unused', '--minimum-query-similarity=nan'])
    with pytest.raises(SystemExit) as exc:
        evaluation.main()
    assert exc.value.code == 2
