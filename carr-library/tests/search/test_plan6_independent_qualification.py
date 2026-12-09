"""Frozen acceptance arithmetic; these examples never claim a model execution."""
from copy import deepcopy
from hashlib import sha256
import ast
import json
from pathlib import Path
import re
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


@pytest.fixture
def frozen_runtime(monkeypatch):
    # Synthetic registry identities exercise the guard while the real public
    # runtime and independently authored v4 remain deliberately pending.
    source = '1234567890abcdef1234567890abcdef12345678'
    monkeypatch.setattr(qualification, 'FRESH_RUNTIME_SOURCE', source)
    return source


def test_fresh_registry_binds_exact_runtime_and_three_explicit_files(frozen_runtime):
    original = fresh_registry()
    mapping = qualification.load_fresh_cohorts(json.dumps(original).encode())
    assert mapping == {key: (value['file'], value['sha256'])
                       for key, value in original['cohorts'].items()}
    assert qualification.FRESH_RUNTIME_SOURCE == frozen_runtime
    assert qualification.FRESH_REGISTRY_NAME == 'plan6_independent_v4_registry.json'
    assert qualification.FRESH_FILES == {
        'topic': 'plan6_independent_v4_topic.json',
        'selected': 'plan6_independent_v4_selected.json',
        'selection': 'plan6_independent_v4_selected_selections.json'}
    assert set(mapping) == {'topic', 'selected', 'selection'}


@pytest.mark.parametrize('mutation', ['source', 'missing', 'extra', 'file', 'path',
                                    'digest-type', 'placeholder', 'uppercase', 'exposed',
                                    'exposed-v3-format2', 'exposed-v3-original', 'duplicate'])
def test_fresh_registry_cannot_substitute_or_relabel_an_exposed_cohort(mutation, frozen_runtime):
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
        record['cohorts']['topic']['file'] = '../plan6_independent_v4_topic.json'
    elif mutation == 'digest-type':
        record['cohorts']['topic']['sha256'] = True
    elif mutation == 'placeholder':
        record['cohorts']['topic']['sha256'] = '0' * 64
    elif mutation == 'uppercase':
        record['cohorts']['topic']['sha256'] = 'A' * 64
    elif mutation == 'exposed':
        record['cohorts']['topic']['sha256'] = qualification.EXPOSED_V2_COHORTS['topic'][1]
    elif mutation == 'exposed-v3-format2':
        record['cohorts']['topic']['sha256'] = qualification.EXPOSED_V3_COHORTS['topic'][1]
    elif mutation == 'exposed-v3-original':
        record['cohorts']['topic']['sha256'] = qualification.EXPOSED_V3_ORIGINAL_SHA256['topic']
    else:
        record['cohorts']['topic']['sha256'] = record['cohorts']['selected']['sha256']
    with pytest.raises(ValueError):
        qualification.load_fresh_cohorts(json.dumps(record).encode())


@pytest.mark.parametrize('source', [None, True, '', 'PENDING_PUBLIC_RUNTIME_FREEZE',
                                  '0' * 40, 'A' * 40, 'a' * 39, 'a' * 41])
def test_pending_or_invalid_runtime_freeze_cannot_be_accepted(monkeypatch, source):
    monkeypatch.setattr(qualification, 'FRESH_RUNTIME_SOURCE', source)
    with pytest.raises(ValueError, match='runtime freeze is still pending or invalid'):
        qualification.load_fresh_cohorts(json.dumps(fresh_registry()).encode())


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


def test_fresh_pass_preserves_all_three_exposed_failures_without_mutating_inputs():
    fresh = qualification.assess(*observations(), policy())
    topic, selected, first, second = observations()
    selected['modes']['semantic']['cases'][0] = dict(selected_edition='selected',
        **quality.metrics([], {'selected'}, {'selected': 'work'}, 5))
    first_regression = qualification.assess(topic, selected, first, second, policy())
    topic, selected, first, second = observations()
    topic['modes']['semantic']['overall']['negative_false_positive_rate'] = 2 / 12
    second_regression = qualification.assess(topic, selected, first, second, policy())
    topic, selected, first, second = observations()
    second['modes']['semantic']['overall']['p95_ms'] = 2000.01
    third_regression = qualification.assess(topic, selected, first, second, policy())
    combined = qualification.combine_decisions(fresh, regressions={
        'regression': first_regression, 'regression-v2': second_regression,
        'regression-v3': third_regression})
    assert fresh['failures'] == []
    assert {row['scope'] for row in combined['failures']} == {
        'regression/selected/positive', 'regression-v2/topic/overall', 'regression-v3/selected'}
    assert first_regression['failures'][0]['scope'] == 'selected/positive'
    assert second_regression['failures'][0]['scope'] == 'topic/overall'
    assert third_regression['failures'][0]['scope'] == 'selected'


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


def exposed_scope_inputs():
    roles = {'regression': qualification.COHORTS,
             'regression-v2': qualification.EXPOSED_V2_COHORTS,
             'regression-v3': qualification.EXPOSED_V3_COHORTS}
    return {role + '-' + scope: (FIXTURES / cohort[scope][0]).read_bytes()
            for role, cohort in roles.items() for scope in ('topic', 'selected')}


def synthetic_preflight_inputs():
    # Admission examples only. Reusing an exposed query here is not a v4 corpus
    # or a claim that independently authored inputs have passed qualification.
    raws = exposed_scope_inputs()
    for scope in ('topic', 'selected'):
        raws['independent-' + scope] = raws['regression-' + scope]
    return raws


@pytest.mark.parametrize('cohorts', [qualification.COHORTS, qualification.EXPOSED_V2_COHORTS,
                                    qualification.EXPOSED_V3_COHORTS])
def test_all_three_exposed_cohorts_keep_exact_bytes_and_full_frozen_layout(cohorts):
    raws = {key: (FIXTURES / spec[0]).read_bytes() for key, spec in cohorts.items()}
    assert qualification.verify_cohorts(raws, policy(), cohorts=cohorts) == {
        'works': 12, 'editions': 24, 'topic_queries': 36, 'selected_edition_queries': 36}
    for key in cohorts:
        with pytest.raises(ValueError, match='frozen independent ' + key + ' bytes changed'):
            qualification.verify_cohorts(dict(raws, **{key: raws[key] + b'\n'}), policy(), cohorts=cohorts)


def test_format2_changes_only_seventeen_previously_inadmissible_query_texts():
    from carr_library.search.thematic import _groups

    changed_expected = {'topic': [2, 9, 12, 20, 24],
                        'selected': [1, 3, 5, 7, 9, 11, 12, 13, 15, 16, 17, 19]}
    originals = {'topic': 'plan6_independent_v3_topic.json',
                 'selected': 'plan6_independent_v3_selected.json',
                 'selection': 'plan6_independent_v3_selected_selections.json'}
    unchanged = 0
    for scope in ('topic', 'selected'):
        old_raw = (FIXTURES / originals[scope]).read_bytes()
        assert sha256(old_raw).hexdigest() == qualification.EXPOSED_V3_ORIGINAL_SHA256[scope]
        old = json.loads(old_raw)
        new = json.loads((FIXTURES / qualification.EXPOSED_V3_COHORTS[scope][0]).read_bytes())
        assert old['documents'] == new['documents'] and len(new['documents']) == 24
        assert old['schema'] == new['schema']
        assert len(old['queries']) == len(new['queries']) == 36
        changed = []
        for ordinal, (before, after) in enumerate(zip(old['queries'], new['queries']), 1):
            assert {k: v for k, v in before.items() if k != 'text'} == {
                k: v for k, v in after.items() if k != 'text'}
            assert len(_groups(after['text'])) <= 24
            if before['text'] == after['text']:
                unchanged += 1
                _groups(before['text'])
            else:
                changed.append(ordinal)
                with pytest.raises(ValueError, match='too many query concepts'):
                    _groups(before['text'])
        assert changed == changed_expected[scope]
    assert unchanged == 55
    old_raw = (FIXTURES / originals['selection']).read_bytes()
    assert sha256(old_raw).hexdigest() == qualification.EXPOSED_V3_ORIGINAL_SHA256['selection']
    old = json.loads(old_raw)
    new = json.loads((FIXTURES / qualification.EXPOSED_V3_COHORTS['selection'][0]).read_bytes())
    assert old['schema'] == new['schema']
    assert old['selected_editions'] == new['selected_editions']
    assert old['fixture_sha256'] == qualification.EXPOSED_V3_ORIGINAL_SHA256['selected']
    assert new['fixture_sha256'] == qualification.EXPOSED_V3_COHORTS['selected'][1]


def test_preflight_checks_every_query_with_the_ordinary_parser_without_model_packages(monkeypatch):
    import builtins
    from carr_library.search import thematic

    raws = synthetic_preflight_inputs()
    parser = thematic._groups
    calls = []
    original_import = builtins.__import__

    def no_model_import(name, *args, **kwargs):
        assert name.split('.')[0] not in {
            'onnxruntime', 'transformers', 'sentence_transformers', 'huggingface_hub'}
        return original_import(name, *args, **kwargs)

    def observed_parser(query):
        calls.append(query)
        return parser(query)

    monkeypatch.setattr(thematic, '_groups', observed_parser)
    monkeypatch.setattr(builtins, '__import__', no_model_import)
    receipt = qualification.preflight_query_admission(raws)
    assert receipt['total_queries'] == len(calls) == 288
    assert receipt['status'] == 'PASS' and receipt['model_execution'] == 'NOT_EXECUTED'
    assert set(receipt['scopes']) == set(qualification.COHORT_REPORT_AXES)
    for axis, raw in raws.items():
        row = receipt['scopes'][axis]
        assert row['fixture_sha256'] == sha256(raw).hexdigest()
        assert row['query_count'] == len(row['concept_counts']) == 36
        assert max(row['concept_counts']) <= 24


@pytest.mark.parametrize('axis', qualification.COHORT_REPORT_AXES)
def test_an_overlong_query_in_any_cohort_fails_preflight_without_widening_the_limit(axis):
    from carr_library.search.thematic import _groups

    raws = synthetic_preflight_inputs()
    twenty_four = ' '.join('concept' + str(i) for i in range(24))
    twenty_five = twenty_four + ' concept24'
    assert len(_groups(twenty_four)) == 24
    with pytest.raises(ValueError, match='too many query concepts'):
        _groups(twenty_five)
    data = json.loads(raws[axis])
    data['queries'][0]['text'] = twenty_five
    raws[axis] = json.dumps(data, ensure_ascii=False).encode()
    with pytest.raises(ValueError, match=re.escape(axis + '/query-1: too many query concepts')):
        qualification.preflight_query_admission(raws)


@pytest.mark.parametrize('change', ['missing', 'extra'])
def test_preflight_cannot_silently_omit_or_substitute_a_cohort_scope(change):
    raws = synthetic_preflight_inputs()
    if change == 'missing':
        del raws['regression-v3-selected']
    else:
        raws['unregistered-scope'] = raws['regression-topic']
    with pytest.raises(ValueError, match='All eight cohort scopes'):
        qualification.preflight_query_admission(raws)


def prepare_synthetic_main(monkeypatch, tmp_path, frozen_runtime, missing=None):
    # Orchestration examples use exposed bytes in memory, never fresh holdout
    # facts or real model output. Each real-evidence binding is mocked explicitly.
    raws = {key: (FIXTURES / spec[0]).read_bytes() for key, spec in qualification.COHORTS.items()}
    fresh_raws = dict(raws, topic=raws['topic'] + b'\n', selected=raws['selected'] + b'\n')
    selection = json.loads(raws['selection'])
    selection['fixture_sha256'] = sha256(fresh_raws['selected']).hexdigest()
    fresh_raws['selection'] = json.dumps(selection).encode()
    registry = fresh_registry()
    for key, raw in fresh_raws.items():
        registry['cohorts'][key]['sha256'] = sha256(raw).hexdigest()
    fixture_bytes = {qualification.FRESH_REGISTRY_NAME: json.dumps(registry).encode(),
                     **{qualification.FRESH_FILES[key]: raw for key, raw in fresh_raws.items()}}
    reports = tmp_path / 'reports'
    output = tmp_path / 'qualification.json'
    report_bytes = {}
    for axis in qualification.REQUIRED_REPORT_AXES:
        report = observations()[3 if axis.endswith('-selected') else 2]
        report['synthetic_axis'] = axis
        raw = json.dumps(report).encode()
        report_bytes['retrieval-' + axis + '.json'] = raw
        if axis in qualification.ALL_AXES:
            report_bytes['retrieval-' + axis + '-diverse.json'] = raw
    for name in ('firewall-before.json', 'firewall-after.json'):
        report_bytes[name] = json.dumps(isolation()).encode()
    report_bytes['firewall-cleanup.json'] = b'{"status":"PASS"}'
    report_bytes['selected-product-replay.json'] = b'{"synthetic_replay":true}'
    if missing:
        del report_bytes['retrieval-' + missing + '.json']
    original_read = qualification.read

    def read(path, limit):
        if path.parent == reports:
            if path.name not in report_bytes:
                raise FileNotFoundError(path)
            return report_bytes[path.name]
        return fixture_bytes[path.name] if path.name in fixture_bytes else original_read(path, limit)

    verified = []
    executions = []

    def audit(raw, report, *, label_intent, selection_raw=None):
        axis = report['synthetic_axis']
        if axis in qualification.ALL_AXES:
            return {'synthetic_legacy_quality': True}
        topic, selected, _, _ = observations()
        if axis == 'regression-v3-selected':
            selected['modes']['semantic']['cases'][0] = dict(selected_edition='selected',
                **quality.metrics([], {'selected'}, {'selected': 'work'}, 5))
        return selected if axis.endswith('-selected') else topic

    def bind_execution(values, root, source):
        executions.append(set(values))
        assert source == frozen_runtime
        return {'synthetic_execution_binding': True}

    monkeypatch.setattr(qualification, 'read', read)
    monkeypatch.setattr(qualification, 'bind_fresh_source_inputs',
                        lambda registry, raws, root, source: {'synthetic_source_binding': True})
    monkeypatch.setattr(qualification, 'validate_reports', lambda *args, **kwargs: {'status': 'PASS'})
    monkeypatch.setattr(qualification, 'verify',
        lambda raw, report, selection_raw=None: verified.append((report['synthetic_axis'], selection_raw)))
    monkeypatch.setattr(qualification, 'audit', audit)
    monkeypatch.setattr(qualification, 'bind_execution', bind_execution)
    monkeypatch.setattr(qualification, 'bind_product_replay',
                        lambda *args: {'synthetic_product_replay_binding': True})
    monkeypatch.setattr(sys, 'argv', ['qualification', '--reports', str(reports),
                        '--expected-source', frozen_runtime, '--output', str(output)])
    return output, verified, executions


def test_main_requires_thirteen_default_receipts_and_preserves_a_v3_failure(
        monkeypatch, tmp_path, frozen_runtime):
    output, verified, executions = prepare_synthetic_main(monkeypatch, tmp_path, frozen_runtime)
    with pytest.raises(SystemExit) as result:
        qualification.main()
    assert result.value.code == 2
    record = json.loads(output.read_text())
    expected = set(qualification.ALL_AXES) | {
        'regression-topic', 'regression-selected', 'regression-v2-topic', 'regression-v2-selected',
        'regression-v3-topic', 'regression-v3-selected', 'independent-topic', 'independent-selected'}
    assert len(expected) == 13
    assert executions == [expected]
    assert set(record['report_sha256']) == expected
    assert {axis for axis, _ in verified} == set(qualification.COHORT_REPORT_AXES)
    assert all((sidecar is not None) == axis.endswith('-selected') for axis, sidecar in verified)
    assert record['query_admission_preflight']['total_queries'] == 288
    assert record['status'] == 'FAIL'
    assert record['decision']['failures'][0]['scope'] == 'regression-v3/selected/positive'
    assert record['exposed_regression_v3_decision']['selected_edition_recall_at_5'] == pytest.approx(23 / 24)
    assert record['independent_execution_review'] == 'PENDING'
    assert record['d12_b_acceptance'] == 'NOT_DECIDED'


@pytest.mark.parametrize('missing', ['regression-v3-topic', 'regression-v3-selected',
                                     'independent-topic', 'independent-selected'])
def test_main_refuses_any_missing_v3_or_v4_report_without_fallback(
        monkeypatch, tmp_path, frozen_runtime, missing):
    output, verified, executions = prepare_synthetic_main(monkeypatch, tmp_path, frozen_runtime, missing)
    with pytest.raises(FileNotFoundError, match=re.escape(missing)):
        qualification.main()
    assert not output.exists() and not verified and not executions


def test_workflow_requires_pre_acquisition_admission_and_all_twenty_one_raw_receipts():
    import textwrap

    workflow = (Path(__file__).resolve().parents[3] /
                '.github/workflows/res11-receiver-minilm-evidence.yml').read_text()
    step_names = [
        'Validate every frozen cohort query before model acquisition',
        'Compare all384 frozen development scopes through uninstrumented ordinary selected search',
        'Evaluate all four exposed regressions and author-frozen independent v5 cohorts',
        'Recompute all frozen regression and independent criteria and bind actual execution']
    for name in step_names:
        block = workflow.split('    - name: ' + name + '\n', 1)[1].split('    - name:', 1)[0]
        assert '\n      if:' not in '\n' + block.split('      run: |', 1)[0]
    assert workflow.index(step_names[0]) < workflow.index('Acquire and seal the exact approved MiniLM bundle')
    preflight = workflow.split("$preflight = @'\n", 1)[1].split("\n        '@", 1)[0]
    preflight = textwrap.dedent(preflight)
    tree = ast.parse(preflight)
    assert 'preflight_query_admission(query_inputs)' in preflight
    assert 'EXPOSED_V3_COHORTS' in preflight
    assert 'successor.bind_runtime(' in preflight
    assert 'successor.extend_query_preflight(admission, new_raws)' in preflight
    assert 'successor.canonical_independent_registry(' in preflight
    assert 'successor_path' in preflight.split('replay.source_inventory(', 1)[1]
    assert 'UNTOUCHED_V4' not in workflow
    for name in (step_names[1], step_names[3]):
        block = workflow.split('    - name: ' + name + '\n', 1)[1].split('    - name:', 1)[0]
        assert '--successor-protocol docs/acceptance/res11-source-phrase-boundaries-20261209/successor-protocol.json' in block
    assert '--independent-registry $independentRegistry' in block
    assert not any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                   and node.func.id in {'SemanticRanker', 'hf_hub_download'} for node in ast.walk(tree))
    cohort_step = workflow.split('    - name: ' + step_names[2] + '\n', 1)[1]
    evaluations = cohort_step.split('        $evaluations = @(\n', 1)[1].split('        )\n', 1)[0]
    names = re.findall(r"Name = '([^']+)'", evaluations)
    import retrieval_successor_protocol as successor
    assert len(names) == len(set(names)) == 10
    assert set(names) == {*qualification.COHORT_REPORT_AXES, *successor.EXTRA_REPORT_AXES}
    assert 'retries = $false' in workflow
    identity = workflow.split("$identity = @'\n", 1)[1].split("\n        '@", 1)[0]
    identity = ast.parse(textwrap.dedent(identity))
    inventory_nodes = []
    for node in identity.body:
        if (isinstance(node, ast.Assign) and any(isinstance(target, ast.Name)
                and target.id == 'evaluated' for target in node.targets)):
            inventory_nodes.append(node)
        elif (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Attribute)
                and isinstance(node.value.func.value, ast.Name)
                and node.value.func.value.id == 'evaluated'):
            inventory_nodes.append(node)
    namespace = {'COHORT_REPORT_AXES': qualification.COHORT_REPORT_AXES,
                 'EXTRA_REPORT_AXES': successor.EXTRA_REPORT_AXES}
    exec(compile(ast.Module(body=inventory_nodes, type_ignores=[]), '<workflow inventory>', 'exec'), namespace)
    rows = namespace['evaluated']
    names = {name + suffix for _, name, suffix in rows}
    assert len(rows) == len(names) == 21
    assert names == {'concept-calibration', *qualification.COHORT_REPORT_AXES, *successor.EXTRA_REPORT_AXES,
                     *(axis + '-' + ranking for axis in qualification.ALL_AXES
                       for ranking in ('diverse', 'relevance'))}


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
