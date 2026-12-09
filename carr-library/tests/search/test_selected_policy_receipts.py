"""Finite execution-identity contracts; no embedding/model quality claims."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
from carr_library import semantic
from carr_library.search import semantic_coverage

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import evaluate_retrieval as evaluation
from verify_retrieval_receipt import verify
from test_res11_rank_receipt import gold, receipt


def ranker():
    value = object.__new__(semantic.OfflineSemanticRanker)
    value.minimum_similarity = .25
    value.minimum_query_similarity = .435
    value.minimum_concept_coverage = .30
    return value


def selected_receipt():
    raw = gold(('a',))
    selection = json.dumps({'schema': 'carr-retrieval-selection/1',
        'fixture_sha256': sha256(raw).hexdigest(),
        'selected_editions': ['a', 'b']}).encode()
    report = receipt(raw, (1,), relevant=('a',))
    report.update(executed_modes=['thematic', 'semantic'], semantic_status='EXECUTED',
                  source_checks='PASS', selection_sha256=sha256(selection).hexdigest(),
                  selected_edition_ordinals=[1, 2])
    report['modes']['semantic'] = deepcopy(report['modes']['thematic'])
    report['source_evidence']['semantic'] = deepcopy(report['source_evidence']['thematic'])
    report['runtime_profile'] = dict(minimum_similarity=.25, minimum_query_similarity=.435,
        minimum_concept_coverage=.30, diagnostic_concept_coverage_override=False,
        concept_coverage_protocol=semantic_coverage.protocol(),
        admission_policy_catalog=semantic.admission_policy_catalog())
    report['module_sha256'] = {name: '0' * 64 for name in (
        'carr_library.search.semantic_coverage', 'carr_library.search.question_terms')}
    for ordinal, row in enumerate(report['modes']['semantic']['cases'], 1):
        row['admission_policy'] = {**semantic.admission_policy_catalog()['selected_edition'],
                                   'selected_edition_ordinal': ordinal}
    return raw, selection, report


def test_observation_binds_actual_called_intent_including_empty_results():
    chosen = 'a' * 32
    result = evaluation.admission_observation(ranker(),
        SimpleNamespace(kwargs={'selected_edition_id': chosen}),
        expected_edition_id=chosen, selected_ordinal=3)
    assert result == {**semantic.admission_policy_catalog()['selected_edition'],
                      'selected_edition_ordinal': 3}
    assert evaluation.admission_observation(ranker(), SimpleNamespace(kwargs={}),
        expected_edition_id=None, selected_ordinal=None) == {
            **semantic.admission_policy_catalog()['catalog'], 'selected_edition_ordinal': None}


@pytest.mark.parametrize('actual,expected', [(None, 'a' * 32), ('b' * 32, 'a' * 32),
                                           ('a' * 32, None), (False, None)])
def test_requested_sidecar_does_not_replace_missing_or_foreign_actual_intent(actual, expected):
    with pytest.raises(RuntimeError, match='lost or changed'):
        evaluation.admission_observation(ranker(), SimpleNamespace(kwargs={'selected_edition_id': actual}),
            expected_edition_id=expected, selected_ordinal=1)


def test_catalog_discloses_global_diagnostic_override_without_changing_selected_policy():
    obj = ranker()
    obj.minimum_query_similarity = .6
    catalog = evaluation.admission_catalog(obj)
    assert catalog['catalog']['profile']['minimum_query_similarity'] == .6
    assert catalog['catalog'] != semantic.admission_policy_catalog()['catalog']
    assert catalog['selected_edition'] == semantic.admission_policy_catalog()['selected_edition']


def test_selected_receipt_keeps_common_catalog_and_exact_per_case_profile():
    raw, selection, report = selected_receipt()
    assert verify(raw, report, selection_raw=selection) == {
        'thematic': [(1,), ()], 'semantic': [(1,), ()]}


@pytest.mark.parametrize('mutation', ['ordinal', 'missing', 'catalog', 'hash', 'floor',
                                    'catalog-null', 'catalog-absent', 'global-mismatch'])
def test_selected_policy_receipt_cannot_hide_or_relabel_actual_policy(mutation):
    raw, selection, report = selected_receipt()
    row = report['modes']['semantic']['cases'][0]
    if mutation == 'ordinal':
        row['admission_policy']['selected_edition_ordinal'] = 2
    elif mutation == 'missing':
        del row['admission_policy']
    elif mutation == 'catalog':
        row['admission_policy'] = {**semantic.admission_policy_catalog()['catalog'],
                                   'selected_edition_ordinal': 1}
    elif mutation == 'hash':
        row['admission_policy']['identity'] = '0' * 64
    elif mutation == 'floor':
        row['admission_policy']['profile']['minimum_query_similarity'] = .435
    elif mutation == 'catalog-null':
        report['runtime_profile']['admission_policy_catalog'] = None
    elif mutation == 'catalog-absent':
        del report['runtime_profile']['admission_policy_catalog']
    else:
        report['runtime_profile']['minimum_query_similarity'] = .30
    with pytest.raises(ValueError):
        verify(raw, report, selection_raw=selection)


@pytest.mark.parametrize('override', [{'minimum_similarity': .2}, {'minimum_query_similarity': .2},
    {'minimum_concept_coverage': .1}, {'minimum_prominence': .1},
    {'disable_concept_coverage': True}, {'diagnostic_numeric_evidence': True}, {'diagnostic_scores': True}])
def test_selected_diagnostic_ambiguity_refused_before_model_construction(monkeypatch, override):
    raw, selection, _ = selected_receipt()
    monkeypatch.setattr(semantic, 'OfflineSemanticRanker',
                        lambda *a, **k: pytest.fail('must refuse before model construction'))
    with pytest.raises(ValueError, match='cannot mix diagnostic'):
        evaluation.evaluate(raw, Path('unused'), 2, selection_raw=selection, **override)


def test_historical_receipts_are_audited_without_inventing_new_execution_evidence():
    raw = gold()
    historical = receipt(raw, (1, 2))
    assert verify(raw, historical) == {'thematic': [(1, 2), ()]}
    assert 'admission_policy_catalog' not in historical['runtime_profile']
