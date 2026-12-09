"""Frozen acceptance arithmetic; these examples never claim a model execution."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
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


def _admission_fixture(positive, negative):
    return json.dumps({
        'schema': 'carr-retrieval-gold/1',
        'documents': [{'id': 'a', 'text': 'Original A.'},
                      {'id': 'b', 'text': 'Original B.'}],
        'queries': [{'language': 'en', 'text': positive, 'relevant': ['a']},
                    {'language': 'en', 'text': negative, 'relevant': []}],
    }).encode()


def test_product_query_admission_accepts_exact_bound_and_frozen_regressions():
    boundary = ' '.join(f'w{i}' for i in range(24))
    raw = _admission_fixture(boundary, 'absent concept')
    assert qualification.verify_product_query_admission(
        {'topic': raw, 'selected': raw}) == {'topic': 2, 'selected': 2}
    for cohorts in (qualification.COHORTS, qualification.EXPOSED_V2_COHORTS):
        raws = {key: (FIXTURES / spec[0]).read_bytes() for key, spec in cohorts.items()}
        assert qualification.verify_product_query_admission(raws) == {
            'topic': 36, 'selected': 36}


def test_product_query_admission_rejects_all_bad_ordinals_without_rewriting():
    over = ' '.join(f'w{i}' for i in range(25))
    raws = {'topic': _admission_fixture(over, 'absent concept'),
            'selected': _admission_fixture('valid query', '!!!')}
    before = dict(raws)
    with pytest.raises(ValueError) as caught:
        qualification.verify_product_query_admission(raws)
    message = str(caught.value)
    assert 'topic/1: too many query concepts' in message
    assert 'selected/2: Gold query must contain a production search concept.' in message
    assert over not in message and '!!!' not in message
    assert raws == before


def test_successful_arithmetic_does_not_claim_engine_or_plan_acceptance():
    result = qualification.assess(*observations(), policy())
    assert result['failures'] == []
    assert result['selected_edition_recall_at_5'] == 1
    assert not {'status', 'd12_b_acceptance', 'source_execution'}.intersection(result)
    assert 'PENDING_INDEPENDENT_EXECUTION_REVIEW' in qualification.AUTOMATIC_PASS


def fresh_registry():
    # Identity-format examples only; these bytes contain no fresh source facts.
    return {'schema': 'carr-independent-retrieval-cohort-freeze/1',
            'runtime_freeze_source': qualification.FRESH_RUNTIME_SOURCE,
            'cohorts': {key: {'file': name, 'sha256': sha256(key.encode()).hexdigest()}
                        for key, name in qualification.FRESH_FILES.items()}}


def test_fresh_registry_binds_exact_runtime_and_three_explicit_files():
    original = fresh_registry()
    mapping = qualification.load_fresh_cohorts(json.dumps(original).encode())
    assert mapping == {key: (value['file'], value['sha256'])
                       for key, value in original['cohorts'].items()}
    assert qualification.FRESH_RUNTIME_SOURCE == '504e2217641076d97d3b3bb4c791908419752e5b'
    assert set(mapping) == {'topic', 'selected', 'selection'}


@pytest.mark.parametrize('mutation', ['source', 'missing', 'extra', 'file', 'path',
                                    'digest-type', 'placeholder', 'uppercase', 'exposed', 'duplicate'])
def test_fresh_registry_cannot_substitute_or_relabel_an_exposed_cohort(mutation):
    record = fresh_registry()
    if mutation == 'source':
        record['runtime_freeze_source'] = '6e00de6d4790225d4335526b0ee97c94f335fec6'
    elif mutation == 'missing':
        del record['cohorts']['selection']
    elif mutation == 'extra':
        record['unbound_extra'] = True
    elif mutation == 'file':
        record['cohorts']['topic']['file'] = qualification.EXPOSED_V2_COHORTS['topic'][0]
    elif mutation == 'path':
        record['cohorts']['topic']['file'] = '../plan6_independent_v3_topic.json'
    elif mutation == 'digest-type':
        record['cohorts']['topic']['sha256'] = True
    elif mutation == 'placeholder':
        record['cohorts']['topic']['sha256'] = '0' * 64
    elif mutation == 'uppercase':
        record['cohorts']['topic']['sha256'] = 'A' * 64
    elif mutation == 'exposed':
        record['cohorts']['topic']['sha256'] = qualification.EXPOSED_V2_COHORTS['topic'][1]
    else:
        record['cohorts']['topic']['sha256'] = record['cohorts']['selected']['sha256']
    with pytest.raises(ValueError):
        qualification.load_fresh_cohorts(json.dumps(record).encode())


def test_untracked_fresh_registry_cannot_bypass_source_commit_binding(tmp_path):
    root = tmp_path / 'carr-library'
    fixtures = root / 'tests/search/fixtures'
    fixtures.mkdir(parents=True)
    subprocess.check_call(['git', 'init', '-q', str(tmp_path)])
    (tmp_path / 'README').write_text('Synthetic source-binding example.\n')
    subprocess.check_call(['git', 'add', 'README'], cwd=tmp_path)
    commit = ['git', '-c', 'user.name=Source Test', '-c', 'user.email=source@example.invalid',
              '-c', 'commit.gpgsign=false', 'commit', '-qm', 'Synthetic source binding']
    subprocess.check_call(commit, cwd=tmp_path)
    old_source = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=tmp_path, text=True).strip()
    raws = {key: key.encode() for key in qualification.FRESH_FILES}
    registry = json.dumps(fresh_registry()).encode()
    (fixtures / qualification.FRESH_REGISTRY_NAME).write_bytes(registry)
    for key, name in qualification.FRESH_FILES.items():
        (fixtures / name).write_bytes(raws[key])
    # git diff alone is quiet for these untracked inputs.
    subprocess.check_call(['git', 'diff', '--quiet', 'HEAD'], cwd=tmp_path)
    with pytest.raises(ValueError, match='not committed'):
        qualification.bind_fresh_source_inputs(registry, raws, root, old_source)
    subprocess.check_call(['git', 'add', 'carr-library'], cwd=tmp_path)
    subprocess.check_call(commit, cwd=tmp_path)
    source = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=tmp_path, text=True).strip()
    result = qualification.bind_fresh_source_inputs(registry, raws, root, source)
    assert result[qualification.FRESH_REGISTRY_NAME] == sha256(registry).hexdigest()
    with pytest.raises(ValueError, match='differs from its committed source'):
        qualification.bind_fresh_source_inputs(registry + b'\n', raws, root, source)
    with pytest.raises(ValueError, match='differs from its committed source'):
        qualification.bind_fresh_source_inputs(registry, dict(raws, topic=b'changed'), root, source)


def test_fresh_pass_preserves_both_exposed_failures_without_mutating_inputs():
    fresh = qualification.assess(*observations(), policy())
    topic, selected, first, second = observations()
    selected['modes']['semantic']['cases'][0] = dict(selected_edition='selected',
        **quality.metrics([], {'selected'}, {'selected': 'work'}, 5))
    first_regression = qualification.assess(topic, selected, first, second, policy())
    topic, selected, first, second = observations()
    topic['modes']['semantic']['overall']['negative_false_positive_rate'] = 2 / 12
    second_regression = qualification.assess(topic, selected, first, second, policy())
    combined = qualification.combine_decisions(fresh, regressions={
        'regression': first_regression, 'regression-v2': second_regression})
    assert fresh['failures'] == []
    assert {row['scope'] for row in combined['failures']} == {
        'regression/selected/positive', 'regression-v2/topic/overall'}
    assert first_regression['failures'][0]['scope'] == 'selected/positive'
    assert second_regression['failures'][0]['scope'] == 'topic/overall'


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
