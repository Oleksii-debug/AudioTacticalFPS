"""Frozen acceptance arithmetic; these examples never claim a model execution."""
from copy import deepcopy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import qualify_independent_retrieval as qualification
import retrieval_quality_contract as quality


FIXTURES = Path(__file__).with_name('fixtures')


def policy():
    return qualification.load_policy((FIXTURES / 'plan6_acceptance_policy_v1.json').read_bytes())


def observations():
    # Explicit arithmetic inputs only, independent from a neural search result.
    metric = {'work_recall_at_k': 1.0, 'work_mrr_at_k': 1.0,
              'positive_first_row_relevant_work_rate': 1.0, 'negative_false_positive_rate': 0.0}
    topic = {'modes': {'semantic': {'overall': deepcopy(metric),
             'by_language': {language: deepcopy(metric) for language in ('uk', 'en')}}}}
    selected = {'modes': {'semantic': {
        'overall': deepcopy(metric),
        'selected_edition': {'status': 'SCOPE_MATCH', 'scope_violations': 0},
        'cases': [dict(selected_edition='selected',
                       **quality.metrics(['selected'], {'selected'}, {'selected': 'work'}, 5))
                  for _ in range(24)]}}}
    report = {'modes': {'semantic': {
        'cases': [{'returned_document_ordinals': [1], 'source_verified_hits': 1} for _ in range(24)],
        'overall': {'p95_ms': 1000.0}}}}
    return topic, selected, report, deepcopy(report)


def test_frozen_policy_and_cohort_bytes_cannot_be_substituted():
    raw = (FIXTURES / 'plan6_acceptance_policy_v1.json').read_bytes()
    with pytest.raises(ValueError, match='policy bytes'):
        qualification.load_policy(raw.replace(b'0.9', b'0.8', 1))
    with pytest.raises(ValueError, match='policy bytes'):
        qualification.load_policy(raw + b'\n')
    raws = {key: (FIXTURES / spec[0]).read_bytes() for key, spec in qualification.COHORTS.items()}
    layout = qualification.verify_cohorts(raws, policy())
    assert layout == {'works': 12, 'editions': 24, 'topic_queries': 36, 'selected_edition_queries': 36}
    raws['selection'] += b'\n'
    with pytest.raises(ValueError, match='selection bytes'):
        qualification.verify_cohorts(raws, policy())


def test_successful_arithmetic_does_not_claim_engine_or_plan_acceptance():
    result = qualification.assess(*observations(), policy())
    assert result['failures'] == []
    assert result['selected_edition_recall_at_5'] == 1
    assert not {'status', 'd12_b_acceptance', 'source_execution'}.intersection(result)
    assert 'PENDING_INDEPENDENT_EXECUTION_REVIEW' in qualification.AUTOMATIC_PASS


def test_overall_average_cannot_hide_a_language_failure():
    topic, selected, first, second = observations()
    topic['modes']['semantic']['overall']['work_mrr_at_k'] = .875
    topic['modes']['semantic']['by_language']['uk']['work_mrr_at_k'] = .75
    result = qualification.assess(topic, selected, first, second, policy())
    assert result['failures'] == [{'scope': 'topic/uk', 'metric': 'work_mrr_at_k',
                                   'actual': .75, 'minimum': .8}]


@pytest.mark.parametrize('scope', ['topic', 'selected'])
def test_two_false_positives_out_of_twelve_fail_each_frozen_scope(scope):
    topic, selected, first, second = observations()
    target = topic if scope == 'topic' else selected
    target['modes']['semantic']['overall']['negative_false_positive_rate'] = 2 / 12
    result = qualification.assess(topic, selected, first, second, policy())
    assert result['failures'] == [{'scope': scope + '/overall', 'metric': 'negative_false_positive_rate',
                                  'actual': 2 / 12, 'maximum': .1}]


def test_one_missing_selected_positive_fails_even_when_other_twenty_three_pass():
    topic, selected, first, second = observations()
    selected['modes']['semantic']['cases'][0] = dict(selected_edition='selected',
        **quality.metrics([], {'selected'}, {'selected': 'work'}, 5))
    result = qualification.assess(topic, selected, first, second, policy())
    assert result['selected_edition_recall_at_5'] == pytest.approx(23 / 24)
    assert result['failures'][0]['metric'] == 'selected_edition_recall_at_5'
    assert result['failures'][0]['minimum'] == 1


def test_latency_and_wrong_scope_are_independent_required_gates():
    topic, selected, first, second = observations()
    selected['modes']['semantic']['selected_edition']['scope_violations'] = 1
    second['modes']['semantic']['overall']['p95_ms'] = 2000.01
    result = qualification.assess(topic, selected, first, second, policy())
    assert {row['metric'] for row in result['failures']} == {
        'wrong_workspace_or_edition_results', 'p95_search_milliseconds'}


def test_exact_quote_verification_cannot_ignore_one_returned_hit():
    topic, selected, first, second = observations()
    second['modes']['semantic']['cases'][0]['source_verified_hits'] = 0
    result = qualification.assess(topic, selected, first, second, policy())
    assert result['failures'][0]['metric'] == 'source_identity_and_exact_quote_success_rate'
    assert result['failures'][0]['actual'] == pytest.approx(23 / 24)


@pytest.mark.parametrize('invalid', [True, float('nan'), float('inf'), None])
def test_missing_or_non_numeric_metrics_cannot_pass(invalid):
    topic, selected, first, second = observations()
    topic['modes']['semantic']['overall']['work_recall_at_k'] = invalid
    with pytest.raises(ValueError, match='invalid metric'):
        qualification.assess(topic, selected, first, second, policy())


def isolation():
    return {'status': 'PASS', 'attempt_measurement': 'NOT_MEASURED',
            'programs': ['C:/owned/venv/python.exe', 'C:/owned/base/python.exe'],
            'rules': ['RES11-minilm-job-' + 'a' * 32 + '-' + str(i) for i in range(2)]}


def test_isolation_inventory_order_is_irrelevant_but_cleanup_is_required():
    before, after = isolation(), isolation()
    after['rules'].reverse()
    after['programs'].reverse()
    result = qualification.bind_native_isolation(before, after, {'status': 'PASS'})
    assert result['network_attempt_measurement'] == 'NOT_MEASURED'
    with pytest.raises(ValueError, match='cleanup failed'):
        qualification.bind_native_isolation(before, after, {'status': 'FAIL'})
    after['programs'][0] = 'C:/unrelated/python.exe'
    with pytest.raises(ValueError, match='isolation changed'):
        qualification.bind_native_isolation(before, after, {'status': 'PASS'})


def test_isolation_does_not_invent_zero_attempt_measurement():
    before = isolation()
    before['attempt_measurement'] = 'ZERO_ATTEMPTS'
    with pytest.raises(ValueError, match='receipt is incomplete'):
        qualification.bind_native_isolation(before, isolation(), {'status': 'PASS'})


def test_changed_runtime_requires_both_exposed_and_untouched_cohorts():
    plan = qualification.cohort_plan('v2')
    assert [(name, role) for name, role, _ in plan] == [
        ('exposed-v1', 'regression'), ('independent-v2', 'independent')]
    assert plan[0][2] is qualification.COHORTS
    assert plan[1][2] is qualification.COHORTS_V2
    with pytest.raises(ValueError, match='missing or substituted'):
        qualification.combine_decisions({'independent-v2': {'failures': []}},
            {'status': 'PASS'}, generation='v2', regression_only=False)


@pytest.mark.parametrize('failed', ['exposed-v1', 'independent-v2'])
def test_one_passing_generation_cannot_erase_the_other_failure(failed):
    decisions = {name: {'failures': []} for name in ('exposed-v1', 'independent-v2')}
    decisions[failed]['failures'] = [{'scope': 'selected/positive',
        'metric': 'selected_edition_recall_at_5', 'actual': 23 / 24, 'minimum': 1.0}]
    combined = qualification.combine_decisions(decisions, {'status': 'PASS'},
        generation='v2', regression_only=False)
    assert combined['status'] == 'FAIL'
    assert combined['failures'][0]['scope'] == failed + '/selected/positive'
    assert combined['failures'][0]['minimum'] == 1.0


def test_pre_exposure_regression_gate_cannot_claim_independent_execution():
    assert [(name, role) for name, role, _ in qualification.cohort_plan('v2', True)] == [
        ('exposed-v1', 'regression')]
    combined = qualification.combine_decisions({'exposed-v1': {'failures': []}},
        {'status': 'PASS'}, generation='v2', regression_only=True)
    assert combined['status'] == qualification.REGRESSION_PASS
    assert combined['status'] != qualification.AUTOMATIC_PASS
    assert combined['independent_cohort'] == 'NOT_RUN'
    with pytest.raises(ValueError, match='later independent generation'):
        qualification.cohort_plan('v1', True)


def test_clean_cohorts_do_not_override_the_original_five_axis_gate():
    decisions = {name: {'failures': []} for name in ('exposed-v1', 'independent-v2')}
    combined = qualification.combine_decisions(decisions, {'status': 'FAIL'},
        generation='v2', regression_only=False)
    assert combined['status'] == 'FAIL'
    assert combined['failures'] == [{'scope': 'legacy', 'metric': 'legacy_topic_gate', 'actual': 'FAIL'}]
