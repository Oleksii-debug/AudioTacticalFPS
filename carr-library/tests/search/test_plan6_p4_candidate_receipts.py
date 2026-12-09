"""Explicit P4 evaluator/receipt contracts; inert runtimes only."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest

from carr_library import semantic, semantic_p4
from tests.search.test_plan6_p4_runtime import inert, unit
from tests.search.test_selected_policy_receipts import selected_receipt

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import evaluate_retrieval as evaluation
from verify_retrieval_receipt import verify

PASSIVE_MEASUREMENT = {
    'mechanism': 'existing-patch.object-wraps-rank',
    'purpose': 'call-count-and-explicit-edition-intent-only',
    'rank_calls_per_semantic_case': 1, 'score_observers': 0,
    'behavior_replacement': False, 'included_in_search_timing': True}


def arithmetic_only_receipt():
    raw, selection, report = selected_receipt()
    catalog = semantic_p4.admission_policy_catalog()
    report['runtime_profile'].update(
        admission_generation='p4', minimum_atomic_coverage=.335,
        atomic_coverage_protocol=semantic_p4.atomic_runtime_protocol(),
        admission_policy_catalog=catalog, diagnostic_threshold_override=False,
        diagnostic_query_similarity_override=False, diagnostic_numeric_evidence=False,
        minimum_prominence=None, diagnostic_numeric_cutoff=None)
    report['candidate_class'] = 'carr_library.semantic_p4.P4OfflineSemanticRanker'
    report['passive_rank_measurement'] = deepcopy(PASSIVE_MEASUREMENT)
    report['module_sha256'].update({
        'carr_library.semantic_p4': '0' * 64,
        'carr_library.search.semantic_atomic_coverage': '0' * 64})
    for ordinal, row in enumerate(report['modes']['semantic']['cases'], 1):
        row['admission_policy'] = {**catalog['selected_edition'], 'selected_edition_ordinal': ordinal}
    return raw, selection, report


def test_exact_p4_schema_and_all_actual_case_policies_are_bound_without_model_access(monkeypatch):
    monkeypatch.setattr(semantic_p4.P4OfflineSemanticRanker, '__init__',
                        lambda *a, **k: pytest.fail('Receipt arithmetic constructed a model'))
    raw, selection, report = arithmetic_only_receipt()
    assert verify(raw, report, selection_raw=selection) == {'thematic': [(1,), ()], 'semantic': [(1,), ()]}


@pytest.mark.parametrize('mutation', [
    'missing-generation', 'wrong-generation', 'old-policy', 'false-floor',
    'atomic-module', 'candidate-class', 'parent-identity', 'selection-hash',
    'feature-hash', 'atomic-protocol', 'extra-call', 'score-observer', 'diagnostic',
    'case-policy', 'case-edition'])
def test_p4_receipt_rejects_changed_candidate_and_execution_evidence(mutation):
    raw, selection, report = arithmetic_only_receipt()
    runtime = report['runtime_profile']
    profile = runtime['admission_policy_catalog']['selected_edition']['profile']
    if mutation == 'missing-generation':
        del runtime['admission_generation']
    elif mutation == 'wrong-generation':
        runtime['admission_generation'] = 'p3'
    elif mutation == 'old-policy':
        runtime['admission_policy_catalog'] = semantic.admission_policy_catalog()
    elif mutation == 'false-floor':
        runtime['minimum_atomic_coverage'] = .34
    elif mutation == 'atomic-module':
        del report['module_sha256']['carr_library.search.semantic_atomic_coverage']
    elif mutation == 'candidate-class':
        report['candidate_class'] = 'carr_library.semantic.OfflineSemanticRanker'
    elif mutation == 'parent-identity':
        profile['parent_profile_identity'] = '0' * 64
    elif mutation == 'selection-hash':
        profile['selection_sha256'] = '0' * 64
    elif mutation == 'feature-hash':
        profile['features_sha256'] = '0' * 64
    elif mutation == 'atomic-protocol':
        runtime['atomic_coverage_protocol']['source_supports_max'] = 384
    elif mutation == 'extra-call':
        report['passive_rank_measurement']['rank_calls_per_semantic_case'] = 2
    elif mutation == 'score-observer':
        report['passive_rank_measurement']['score_observers'] = 1
    elif mutation == 'diagnostic':
        runtime['diagnostic_query_similarity_override'] = True
    elif mutation == 'case-policy':
        report['modes']['semantic']['cases'][0]['admission_policy'] = {
            **semantic.admission_policy_catalog()['selected_edition'], 'selected_edition_ordinal': 1}
    else:
        report['modes']['semantic']['cases'][0]['admission_policy']['selected_edition_ordinal'] = 2
    with pytest.raises(ValueError):
        verify(raw, report, selection_raw=selection)


@pytest.mark.parametrize('override', [
    {'minimum_similarity': .25}, {'minimum_query_similarity': .435},
    {'minimum_concept_coverage': .30}, {'minimum_prominence': .1},
    {'disable_concept_coverage': True}, {'diagnostic_numeric_evidence': True},
    {'diagnostic_scores': True}])
def test_p4_profile_overrides_are_refused_before_any_constructor(monkeypatch, override):
    monkeypatch.setattr(semantic_p4.P4OfflineSemanticRanker, '__init__',
                        lambda *a, **k: pytest.fail('Diagnostic reached model construction'))
    raw, _, _ = arithmetic_only_receipt()
    with pytest.raises(ValueError, match='without diagnostic overrides'):
        evaluation.evaluate(raw, Path('unused'), 5, admission_generation='p4', **override)


@pytest.mark.parametrize('generation', [None, True, 'new-grid', 'P4'])
def test_unknown_generation_cannot_select_a_hidden_runtime(generation):
    raw, _, _ = arithmetic_only_receipt()
    with pytest.raises(ValueError, match='Unknown committed'):
        evaluation.evaluate(raw, Path('unused'), 5, admission_generation=generation)


@pytest.mark.parametrize('selected', [False, True])
def test_actual_evaluator_constructs_p4_and_forwards_each_ordinary_search_once(tmp_path, monkeypatch, selected):
    query, negative = 'alpha beta gamma', 'different missing aspect'
    other = 'unrelated content here'
    values = {query: unit(0), negative: unit(81), other: unit(80),
              'alpha': unit(10), 'beta': unit(11), 'gamma': unit(12),
              'alpha beta': unit(20), 'beta gamma': unit(21)}
    instance, calls = inert(values)
    constructors, bundle_checks = [], []

    def initialize(self, directory, manifest=None):
        constructors.append(directory)
        self.__dict__.update(instance.__dict__)

    monkeypatch.setattr(semantic_p4.P4OfflineSemanticRanker, '__init__', initialize)
    monkeypatch.setattr(semantic, 'verify_model_bundle', lambda path: bundle_checks.append(path))
    monkeypatch.setattr(evaluation.importlib.metadata, 'version',
                        lambda package: '0.9.1' if package == 'fastembed' else 'controlled-source-test')
    raw = json.dumps({'schema': 'carr-retrieval-gold/1',
        'documents': [{'id': 'a', 'text': query}, {'id': 'b', 'text': other}],
        'queries': [{'language': 'en', 'text': query, 'relevant': ['a']},
                    {'language': 'en', 'text': negative, 'relevant': []}]}).encode()
    selection = (json.dumps({'schema': 'carr-retrieval-selection/1',
        'fixture_sha256': sha256(raw).hexdigest(), 'selected_editions': ['a', 'b']}).encode()
        if selected else None)
    report = evaluation.evaluate(raw, tmp_path / 'no-model', 5, admission_generation='p4',
                                 selection_raw=selection)
    assert constructors == bundle_checks == [tmp_path / 'no-model']
    assert report['candidate_class'] == 'carr_library.semantic_p4.P4OfflineSemanticRanker'
    assert report['passive_rank_measurement'] == PASSIVE_MEASUREMENT
    assert report['runtime_profile']['admission_policy_catalog'] == semantic_p4.admission_policy_catalog()
    assert all(name in report['module_sha256'] for name in (
        'carr_library.semantic_p4', 'carr_library.search.semantic_atomic_coverage'))
    assert verify(raw, report, selection_raw=selection)['semantic'] == [(1,), ()]
    assert calls and report['modes']['semantic']['cases'][0]['source_verified_hits'] == 1
    expected_scope = 'selected_edition' if selected else 'catalog'
    assert all(row['admission_policy']['profile']['scope'] == expected_scope
               for row in report['modes']['semantic']['cases'])
