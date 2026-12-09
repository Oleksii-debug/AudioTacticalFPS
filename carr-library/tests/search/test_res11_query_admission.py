"""Whole-query admission and calibration contracts; controlled vectors, not model QA."""
from hashlib import sha256
import math
from pathlib import Path
import inspect
from copy import deepcopy
import sys
from types import SimpleNamespace

import pytest
from carr_library import semantic

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import calibrate_query_admission as calibration
import evaluate_retrieval as evaluation
import qualify_legacy_retrieval as legacy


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


def test_product_default_is_the_predeclared_calibration_selection():
    signature = inspect.signature(semantic.OfflineSemanticRanker)
    assert signature.parameters['minimum_query_similarity'].default == .435
    assert semantic.DEFAULT_QUERY_SIMILARITY == .435
    assert signature.parameters['minimum_similarity'].default == .25


def test_cosine_observation_preserves_actual_rank_order_and_values(monkeypatch):
    obj, candidates = ranker([.4, .2, .8])
    original = semantic.cosine_scores
    observed = []

    def record(*args):
        scores = original(*args)
        observed.extend(scores)
        return scores

    monkeypatch.setattr(semantic, 'cosine_scores', record)
    assert obj.rank('query', candidates) == ['2', '0']
    assert [key for key, _ in observed] == ['0', '1', '2']
    assert [value for _, value in observed] == pytest.approx([.4, .2, .8])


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
                        diagnostic_score_observation=True,
                        minimum_concept_coverage=None, concept_coverage_protocol=None,
                        diagnostic_concept_coverage_override=True,
                        minimum_prominence=None, diagnostic_numeric_evidence=False,
                        requested_provider='CPUExecutionProvider', threads=2),
                    source_evidence={'semantic': {'status': 'PASS', 'verified_hits': 24}},
                    modes={'semantic': {'overall': row, 'by_language': {
                        language: row for language in ('uk', 'en', 'sk')}}})

    monkeypatch.setattr(calibration, 'evaluate', measured)
    monkeypatch.setattr(calibration, 'verify', lambda *_: None)
    result = calibration.run(raw, Path('unused'), 5)
    assert calls == [(raw, Path('unused'), 5, {'minimum_query_similarity': floor,
                                             'diagnostic_scores': True,
                                             'disable_concept_coverage': True})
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


def reference():
    return legacy.load_reference((Path(__file__).parent /
        'fixtures/res11_qualified_3606_reference.json').read_bytes())


def candidate(reference, *, negative_axis=None):
    rows = deepcopy(reference['axes'])
    for axis in legacy.TOPIC_AXES:
        for row in (rows[axis]['overall'], *rows[axis]['by_language'].values()):
            row['negative_false_positive_rate'] = 0.
    if negative_axis:
        rows[negative_axis]['overall']['negative_false_positive_rate'] = (
            1 / rows[negative_axis]['overall']['negative_queries'])
    return rows


def test_original_qualified_baseline_still_fails_new_topic_gate():
    ref = reference()
    result = legacy.assess(ref['axes'], ref)
    assert result['status'] == 'FAIL'
    assert result['pooled_topic_negative_queries_with_results'] == 6
    assert result['pooled_topic_negative_queries'] == 18
    assert result['independent_cohort'] == 'NOT_RUN'
    assert result['d12_b_acceptance'] == 'NOT_DECIDED'
    assert result['all_original_axes']['holdout-answer']['overall']['negative_false_positive_rate'] == .625


def test_topic_gate_preserves_answer_failures_and_exact_query_weighting():
    ref = reference()
    rows = candidate(ref, negative_axis='gold')
    result = legacy.assess(rows, ref)
    assert result['status'] == 'PASS'
    assert result['pooled_topic_negative_false_positive_rate'] == pytest.approx(1 / 18)
    assert result['all_original_axes']['frozen-answer']['overall']['negative_false_positive_rate'] == .5
    rows['holdout-topic']['overall']['negative_false_positive_rate'] = 1 / 8
    result = legacy.assess(rows, ref)
    assert result['status'] == 'FAIL'
    assert {row['axis'] for row in result['failures']} == {'pooled-topic'}


def test_topic_gate_enforces_per_language_loss_even_when_overall_is_unchanged():
    ref = reference()
    rows = candidate(ref)
    rows['gold']['by_language']['uk']['recall'] -= .05
    assert legacy.assess(rows, ref)['status'] == 'PASS'
    rows['gold']['by_language']['uk']['recall'] -= .000001
    result = legacy.assess(rows, ref)
    assert result['status'] == 'FAIL'
    assert result['failures'][0]['language'] == 'uk'


def test_reference_cannot_silently_change_counts_or_thresholds():
    with pytest.raises(ValueError, match='reference and frozen limits changed'):
        legacy.load_reference(b'{}')
    ref = reference()
    rows = candidate(ref)
    rows.pop('frozen-answer')
    with pytest.raises(ValueError, match='All five'):
        legacy.assess(rows, ref)


@pytest.mark.parametrize('bad', [True, float('nan'), -1])
def test_topic_gate_rejects_non_metrics(bad):
    ref = reference()
    rows = candidate(ref)
    rows['gold']['overall']['recall'] = bad
    with pytest.raises(ValueError, match='metric is invalid'):
        legacy.assess(rows, ref)


def test_score_observation_cannot_be_requested_without_an_actual_model():
    with pytest.raises(ValueError, match='score observation requires a local model'):
        evaluation.evaluate(b'unread', None, 5, thematic_only=True, diagnostic_scores=True)
