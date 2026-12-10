"""Inert provenance and arithmetic examples; none are model-quality evidence."""
from copy import deepcopy
from hashlib import sha256
import ast
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import qualify_p8_regressions as qualification
import retrieval_quality_contract as quality


SOURCE = '1234567890abcdef1234567890abcdef12345678'


def encode(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True) + '\n').encode()


def synthetic_identity():
    return {
        'model': {'synthetic': 'model manifest'},
        'model_identity': 'synthetic-model-identity',
        'harness_sha256': 'a' * 64,
        'module_sha256': {'carr_library.synthetic': 'b' * 64},
        'versions': {'synthetic': 'version'},
        'runtime_profile': {'admission_policy_catalog': {'synthetic': 'catalog'}},
        'executed_modes': ['thematic', 'semantic'],
        'candidate_class': 'carr_library.semantic_p8_runtime.P8OfflineSemanticRanker',
        'model_after_verified': True,
        'pair_model': {'synthetic': 'pair model manifest'},
        'pair_model_identity': 'synthetic-pair-model-identity',
        'pair_model_after_verified': True,
        'pair_graph_contract': {'synthetic': 'graph contract'},
        'model_resource_paths': {'whole_query': r'C:\synthetic\whole', 'joint_pair': r'C:\synthetic\pair'},
    }


def calibration_metrics():
    row = {'positive_queries': 12, 'negative_queries': 12, 'recall': 1.0,
           'mrr': 1.0, 'negative_false_positive_rate': 3 / 12}
    return {'overall': row, 'by_language': {
        language: dict(row, positive_queries=4, negative_queries=4)
        for language in ('uk', 'en', 'sk')}}


def primary_reports():
    primary = {}
    for name, (axis, ranking) in qualification.PRIMARY_REPORTS.items():
        primary[name] = {
            **deepcopy(synthetic_identity()), 'synthetic_axis': axis, 'ranking': ranking,
            'k': 5, 'semantic_status': 'EXECUTED',
            'source_evidence': {'semantic': {'status': 'PASS'}},
            'source_checks': {'synthetic': True},
            'modes': {'semantic': calibration_metrics() if axis == 'concept-calibration' else {
                'cases': [{'returned_document_ordinals': [1], 'source_verified_hits': 1}
                          for _ in range(24)], 'overall': {'p95_ms': 1000.0}}},
        }
    reports = {axis: primary['retrieval-' + axis +
                ('-diverse' if axis in qualification.LEGACY_AXES else '') + '.json']
               for axis in qualification.QUALITY_AXES}
    return primary, reports


def quality_observations():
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
    return topic, selected


def policy():
    raw = (qualification.ROOT / 'tests/search/fixtures/plan6_acceptance_policy_v1.json').read_bytes()
    return qualification.independent.load_policy(raw)


def test_fixed_protocol_keeps_historical_v4_and_v5_as_exposed(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('The historical fresh-source binder must not be used by P8.')
    monkeypatch.setattr(qualification.independent, 'bind_fresh_source_inputs', forbidden)
    inputs = qualification.load_inputs(qualification.ROOT)
    assert set(inputs['cohorts']) == {'regression', 'regression-v2', 'regression-v3', 'independent', 'regression-v5'}
    assert all(layout == {'works': 12, 'editions': 24, 'topic_queries': 36,
                          'selected_edition_queries': 36} for layout in inputs['layouts'].values())
    assert inputs['history']['classification'] == 'HISTORY_EXPOSED_REGRESSION'
    assert inputs['history_v5']['classification'] == 'HISTORY_EXPOSED_REGRESSION'
    assert inputs['history_v5']['historical_input_source'] == '95b4b0830f81cbb51fa653e390805137f19f9345'
    assert inputs['history_v5']['fresh_cohort_credit'] is False
    assert inputs['history']['historical_runtime_freeze_source'] == (
        '0008533919067a984fab93e3b64283f90f40ca77')
    assert sha256(inputs['files'][qualification.PROTOCOL_PATH]).hexdigest() == (
        qualification.PROTOCOL_SHA256)
    protocol = json.loads(inputs['files'][qualification.PROTOCOL_PATH])
    assert protocol['fresh_cohorts'] == 0 and protocol['scope'] == 'REGRESSION_ONLY'
    assert len(protocol['primary_reports']) == 21 and len(protocol['quality_reports']) == 15
    assert len(protocol['legacy_aliases']) == 5 and len(protocol['paired_rankings']) == 4
    assert protocol['ordinary_replay']['admitted'] == 75
    assert protocol['ordinary_replay']['admitted_negative_scopes'] == 39
    assert protocol['ordinary_replay']['retained_positive_scopes'] == 36
    assert inputs['history_p7']['status'] == 'FAIL'
    assert inputs['history_p7']['prediction_mismatch_ordinals'] == [132, 336]
    assert inputs['history_p7']['intake_sha256'] == qualification.P7_INTAKE_SHA256
    assert protocol['development_selection']['negative_labels_choose_numeric_midpoint'] is True
    assert protocol['development_selection']['exposed_scores_used'] is False
    assert protocol['development_selection']['epsilon'] is None


@pytest.mark.parametrize('relative', [
    qualification.PROTOCOL_PATH,
    qualification.P7_INTAKE_PATH,
    qualification.V4_PROVENANCE_PATH,
    qualification.V5_PROVENANCE_PATH,
    qualification.V5_LABEL_REVIEW_PATH,
    'tests/search/fixtures/' + qualification.V5_REGISTRY_NAME,
    *('tests/search/fixtures/' + name for name, _ in qualification.V5_COHORTS.values()),
    'tests/search/fixtures/plan6_independent_v4_registry.json',
    'tests/search/fixtures/plan6_acceptance_policy_v1.json',
])
def test_historical_and_protocol_bytes_cannot_be_silently_rewritten(monkeypatch, relative):
    original = qualification.read
    def changed(path, maximum=1024 * 1024):
        raw = original(path, maximum)
        return raw + b'\n' if path == qualification.ROOT / relative else raw
    monkeypatch.setattr(qualification, 'read', changed)
    with pytest.raises(ValueError):
        qualification.load_inputs(qualification.ROOT)


@pytest.fixture
def committed_root(tmp_path, monkeypatch):
    root = tmp_path / 'carr-library'
    paths = ['carr-library/' + directory + '/keep.txt'
             for directory in ('src', 'scripts', 'tests', 'packaging', 'docs')]
    paths += ['.github/workflows/keep.yml']
    for relative in paths:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('Synthetic committed input.\n', encoding='utf-8')
    subprocess.check_call(['git', 'init', '-q', str(tmp_path)])
    subprocess.check_call(['git', 'config', 'core.autocrlf', 'false'], cwd=tmp_path)
    subprocess.check_call(['git', 'add', '.'], cwd=tmp_path)
    subprocess.check_call(['git', '-c', 'user.name=Qualification Test',
        '-c', 'user.email=qualification@example.invalid', '-c', 'commit.gpgsign=false',
        'commit', '-qm', 'Inert source provenance'], cwd=tmp_path)
    source = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    monkeypatch.setenv('GITHUB_RUN_ATTEMPT', '1')
    monkeypatch.setenv('GITHUB_RUN_ID', 'synthetic-run')
    monkeypatch.setenv('GITHUB_JOB', 'synthetic-job')
    return root, source


def test_source_binding_allows_generated_artifacts_but_requires_committed_fixed_bytes(committed_root):
    root, source = committed_root
    artifacts = root / 'res11-model-results'
    artifacts.mkdir()
    (artifacts / 'synthetic.json').write_text('{}', encoding='utf-8')
    result = qualification.bind_source(root, source)
    assert result['source_commit'] == source and result['workflow_attempt'] == 1
    assert set(result['trees']) == {'src', 'scripts', 'tests', 'packaging', 'workflows'}
    raw = (root / 'docs/keep.txt').read_bytes()
    assert qualification.bind_fixed_inputs(root, source, {'docs/keep.txt': raw}) == {
        'docs/keep.txt': sha256(raw).hexdigest()}
    with pytest.raises(ValueError, match='committed bytes'):
        qualification.bind_fixed_inputs(root, source, {'docs/keep.txt': raw + b'\n'})


@pytest.mark.parametrize('change', ['tracked', 'staged', 'untracked-proof', 'wrong-source'])
def test_source_binding_rejects_dirty_or_other_checkout(committed_root, change):
    root, source = committed_root
    if change in ('tracked', 'staged'):
        (root / 'src/keep.txt').write_text('Changed.\n', encoding='utf-8')
        if change == 'staged':
            subprocess.check_call(['git', 'add', 'src/keep.txt'], cwd=root)
    elif change == 'untracked-proof':
        (root / 'docs/untracked.json').write_text('{}', encoding='utf-8')
    else:
        source = SOURCE
    with pytest.raises((ValueError, subprocess.CalledProcessError)):
        qualification.bind_source(root, source)


@pytest.mark.parametrize('attempt', [None, '', '0', '2', '01', '-1'])
def test_only_the_original_workflow_attempt_is_eligible(monkeypatch, attempt):
    if attempt is None:
        monkeypatch.delenv('GITHUB_RUN_ATTEMPT', raising=False)
    else:
        monkeypatch.setenv('GITHUB_RUN_ATTEMPT', attempt)
    with pytest.raises(ValueError, match='first workflow attempt'):
        qualification.execution_context()


@pytest.mark.parametrize('raw', [b'{"a":1,"a":2}', b'{"x":NaN}', b'{"x":Infinity}',
                                 b'{"x":1e999}', b'[]'])
def test_ambiguous_or_nonfinite_json_is_never_accepted(raw):
    with pytest.raises(ValueError):
        qualification.decode(raw)


def write_artifacts(directory, primary, reports, preflight=None):
    directory.mkdir(parents=True, exist_ok=True)
    records = dict(primary)
    records.update({'retrieval-' + axis + '.json': report for axis, report in reports.items()})
    isolation = {'status': 'PASS', 'attempt_measurement': 'NOT_MEASURED',
        'programs': [r'C:\synthetic\python.exe', r'C:\synthetic\pythonw.exe'],
        'rules': ['RES11-minilm-job-' + 'a' * 32 + '-' + suffix for suffix in ('0', '1')]}
    records.update({qualification.PREFLIGHT_NAME: preflight or {'synthetic': 'preflight'},
        qualification.REPLAY_NAME: {'synthetic': 'ordinary384', **deepcopy(synthetic_identity())},
        'firewall-before.json': isolation, 'firewall-after.json': deepcopy(isolation),
        'firewall-cleanup.json': {'status': 'PASS'}})
    for name, record in records.items():
        (directory / name).write_bytes(encode(record))
    return records


def test_all_twenty_one_primaries_and_five_exact_aliases_are_required(tmp_path):
    primary, reports = primary_reports()
    write_artifacts(tmp_path, primary, reports)
    originals, records = qualification.read_artifacts(tmp_path)
    assert len(originals) == len(records) == 31
    assert len(primary) == 21 and len(reports) == 15
    assert len(qualification.bind_all_primary(primary, reports)['reports']) == 21
    alias = tmp_path / 'retrieval-gold.json'
    alias.write_bytes(alias.read_bytes() + b'\n')
    with pytest.raises(ValueError, match='original diverse bytes'):
        qualification.read_artifacts(tmp_path)


@pytest.mark.parametrize('missing', [
    'retrieval-concept-calibration.json', 'retrieval-frozen-answer-relevance.json',
    'retrieval-regression-v3-selected.json', 'retrieval-independent-topic.json',
    'retrieval-independent-selected.json', 'selected-product-replay.json',
    'firewall-cleanup.json', 'p8-frozen-preflight.json',
    'retrieval-regression-v5-topic.json', 'retrieval-regression-v5-selected.json'])
def test_no_required_primary_or_execution_receipt_has_a_fallback(tmp_path, missing):
    primary, reports = primary_reports()
    write_artifacts(tmp_path, primary, reports)
    (tmp_path / missing).unlink()
    with pytest.raises(FileNotFoundError):
        qualification.read_artifacts(tmp_path)


@pytest.mark.parametrize('name,key', [
    ('retrieval-concept-calibration.json', 'model_identity'),
    ('retrieval-gold-relevance.json', 'harness_sha256'),
    ('retrieval-holdout-topic-relevance.json', 'module_sha256'),
    ('retrieval-holdout-answer-relevance.json', 'versions'),
    ('retrieval-frozen-topic-relevance.json', 'runtime_profile'),
    ('retrieval-frozen-answer-relevance.json', 'candidate_class'),
    ('retrieval-regression-v2-topic.json', 'executed_modes'),
    ('retrieval-concept-calibration.json', 'pair_model'),
    ('retrieval-gold-relevance.json', 'pair_model_identity'),
    ('retrieval-frozen-topic-relevance.json', 'model_after_verified'),
    ('retrieval-frozen-answer-relevance.json', 'pair_model_after_verified'),
    ('retrieval-holdout-answer-relevance.json', 'pair_graph_contract'),
    ('retrieval-holdout-topic-relevance.json', 'model_resource_paths'),
])
def test_unaliased_primary_identity_cannot_escape_the_fifteen_report_binding(name, key):
    primary, reports = primary_reports()
    primary[name][key] = {'different': 'identity'}
    with pytest.raises(ValueError, match='execution identity'):
        qualification.bind_all_primary(primary, reports)


@pytest.mark.parametrize('mutation', ['missing', 'extra', 'wrong-ranking', 'source-failed', 'boolean-k'])
def test_primary_inventory_ranking_and_original_source_guards(mutation):
    primary, reports = primary_reports()
    name = 'retrieval-gold-relevance.json'
    if mutation == 'missing':
        del primary[name]
    elif mutation == 'extra':
        primary['another-retry.json'] = deepcopy(primary[name])
    elif mutation == 'wrong-ranking':
        primary[name]['ranking'] = 'diverse'
    elif mutation == 'source-failed':
        primary[name]['source_evidence']['semantic']['status'] = 'FAIL'
    else:
        primary[name]['k'] = True
    with pytest.raises(ValueError):
        qualification.bind_all_primary(primary, reports)


def test_both_rankings_preserve_both_original_label_projections(monkeypatch):
    primary, _ = primary_reports()
    inputs = {'legacy': {axis: axis.encode() for axis in qualification.LEGACY_AXES}}
    seen = []
    def compare(first, a, second, b):
        seen.append((a['synthetic_axis'], b['synthetic_axis'], a['ranking'], first, second))
        return {'thematic': [], 'semantic': []}
    monkeypatch.setattr(qualification, 'compare_axes', compare)
    assert set(qualification.check_paired_rankings(inputs, primary)) == {
        'holdout-diverse', 'frozen-diverse', 'holdout-relevance', 'frozen-relevance'}
    assert len(seen) == 4
    def changed(first, a, second, b):
        return {'semantic': [1] if a['ranking'] == 'relevance' else []}
    monkeypatch.setattr(qualification, 'compare_axes', changed)
    with pytest.raises(ValueError, match='relevance ranking'):
        qualification.check_paired_rankings(inputs, primary)


@pytest.mark.parametrize('false_positives,expected', [(3, 'PASS'), (4, 'FAIL')])
def test_calibration_keeps_the_exact_three_of_twelve_gate(monkeypatch, false_positives, expected):
    primary, _ = primary_reports()
    report = primary['retrieval-concept-calibration.json']
    report['modes']['semantic']['overall']['negative_false_positive_rate'] = false_positives / 12
    verified = []
    monkeypatch.setattr(qualification, 'verify', lambda raw, value: verified.append((raw, value)))
    result = qualification.calibration_decision(b'synthetic-fixture', report)
    assert result['status'] == expected and len(verified) == 1
    assert result['d12_b_acceptance'] == 'NOT_DECIDED'


@pytest.mark.parametrize('mutation', ['recall', 'mrr', 'language', 'counts', 'development-override'])
def test_calibration_does_not_drop_old_positive_or_profile_guards(monkeypatch, mutation):
    primary, _ = primary_reports()
    report = primary['retrieval-concept-calibration.json']
    metrics = report['modes']['semantic']
    monkeypatch.setattr(qualification, 'verify', lambda *args: None)
    if mutation in ('recall', 'mrr'):
        metrics['by_language']['uk'][mutation] = .99
    elif mutation == 'language':
        del metrics['by_language']['sk']
    elif mutation == 'counts':
        metrics['overall']['negative_queries'] = 11
    else:
        report['development_memory_overrides'] = {}
        with pytest.raises(ValueError, match='development-memory'):
            qualification.calibration_decision(b'fixture', report)
        return
    assert qualification.calibration_decision(b'fixture', report)['status'] == 'FAIL'


def install_quality_audit(monkeypatch, failures):
    visited = []
    def audit(raw, report, *, label_intent, selection_raw=None):
        axis = report['synthetic_axis']
        visited.append((axis, label_intent, selection_raw))
        if axis in qualification.LEGACY_AXES:
            return {'synthetic_legacy_quality': axis}
        topic, selected = quality_observations()
        if axis in failures:
            if axis.endswith('-selected'):
                selected['modes']['semantic']['cases'][0] = dict(selected_edition='selected',
                    **quality.metrics([], {'selected'}, {'selected': 'work'}, 5))
            else:
                topic['modes']['semantic']['by_language']['uk']['work_mrr_at_k'] = .1
        return selected if axis.endswith('-selected') else topic
    monkeypatch.setattr(qualification, 'audit', audit)
    return visited


def synthetic_inputs():
    return {
        'calibration': b'calibration',
        'legacy': {axis: axis.encode() for axis in qualification.LEGACY_AXES},
        'cohorts': {role: {key: (role + '-' + key).encode()
                          for key in ('topic', 'selected', 'selection')}
                    for role in qualification.ROLES},
        'policy': policy(), 'reference': {'synthetic': 'reference'},
        'history': {'classification': 'HISTORY_EXPOSED_REGRESSION'},
        'history_v5': {'classification': 'HISTORY_EXPOSED_REGRESSION'},
        'history_p7': {'classification': 'HISTORY_EXPOSED_FAILURE'},
        'layouts': {'synthetic': 'layouts'},
    }


def test_every_exposed_failure_survives_other_exposed_passes(monkeypatch):
    _, reports = primary_reports()
    inputs = synthetic_inputs()
    failing = {'regression-selected', 'regression-v2-topic',
               'regression-v3-selected', 'independent-topic', 'regression-v5-topic'}
    visited = install_quality_audit(monkeypatch, failing)
    before = deepcopy(reports)
    _, decisions, failures = qualification.assess_cohorts(inputs, reports)
    assert len(visited) == 10 and reports == before
    assert set(decisions) == set(qualification.ROLES)
    assert all(item['classification'] == 'EXPOSED_REGRESSION' for item in decisions.values())
    assert {row['scope'].split('/')[0] for row in failures} == {
        'exposed-v1', 'exposed-v2', 'exposed-v3', 'exposed-v4', 'exposed-v5'}
    assert all((sidecar is not None) == axis.endswith('-selected')
               for axis, _, sidecar in visited)


def prepare_assessment(monkeypatch, directory, *, failing=(), legacy_status='PASS'):
    monkeypatch.setenv('GITHUB_RUN_ATTEMPT', '1')
    monkeypatch.setenv('GITHUB_RUN_ID', 'synthetic-run')
    monkeypatch.setenv('GITHUB_JOB', 'synthetic-job')
    primary, reports = primary_reports()
    source = {'source_commit': SOURCE, 'synthetic': True}
    preserved = {'schema': qualification.PREFLIGHT_SCHEMA, 'status': 'PASS_PRE_MODEL',
                 'scope': 'REGRESSION_ONLY', 'fresh_cohorts': 0, 'source': source}
    records = write_artifacts(directory, primary, reports, preserved)
    inputs = synthetic_inputs()
    verified, executions, replay_calls = [], [], []
    monkeypatch.setattr(qualification, 'preflight', lambda root, expected: deepcopy(preserved))
    monkeypatch.setattr(qualification, 'load_inputs', lambda root: inputs)
    monkeypatch.setattr(qualification, 'bind_source', lambda root, expected: source)
    monkeypatch.setattr(qualification, 'verify',
        lambda raw, report, selection_raw=None:
            verified.append((report['synthetic_axis'], report['ranking'], selection_raw)))
    monkeypatch.setattr(qualification, 'compare_axes', lambda *args: {'semantic': [], 'thematic': []})
    monkeypatch.setattr(qualification, 'validate_legacy_p8_reports',
                        lambda *args, **kwargs: {'status': legacy_status})
    def bind_execution(values, root, expected, *, admission_generation):
        executions.append((tuple(values), expected, admission_generation))
        return {'identity': 'MATCH', 'receipt_count': len(values)}
    monkeypatch.setattr(qualification.independent, 'bind_execution', bind_execution)
    monkeypatch.setattr(qualification, 'bind_p8_resources',
        lambda value: {key: deepcopy(value[key]) for key in qualification.RESOURCE_IDENTITY_FIELDS})
    ordinary = {'status': 'MATCH', 'scope': 'DEVELOPMENT_REPLAY_NOT_INDEPENDENT_QUALITY',
        'admission_policy_catalog': deepcopy(reports['gold']['runtime_profile']['admission_policy_catalog']),
        'versions': deepcopy(reports['gold']['versions']),
        'model_identity': reports['gold']['model_identity']}
    def bind_replay(report, root, expected):
        replay_calls.append((deepcopy(report), expected))
        return ordinary
    monkeypatch.setattr(qualification, 'replay_driver',
                        lambda root: SimpleNamespace(bind_completed_replay=bind_replay))
    visited = install_quality_audit(monkeypatch, set(failing))
    return SimpleNamespace(primary=primary, reports=reports, records=records, preserved=preserved,
        verified=verified, executions=executions, replay_calls=replay_calls,
        ordinary=ordinary, visited=visited)


@pytest.mark.parametrize('failing,legacy_status,expected', [
    ((), 'PASS', qualification.PASS),
    (('regression-v3-selected',), 'PASS', 'FAIL'),
    (('independent-selected',), 'PASS', 'FAIL'),
    (('regression-v5-topic',), 'PASS', 'FAIL'),
    (('regression-v5-selected',), 'PASS', 'FAIL'),
    ((), 'FAIL', 'FAIL'),
])
def test_complete_assessment_visits_all_scopes_without_claiming_fresh_acceptance(
        monkeypatch, tmp_path, failing, legacy_status, expected):
    state = prepare_assessment(monkeypatch, tmp_path, failing=failing, legacy_status=legacy_status)
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    result = qualification.assess_artifacts(qualification.ROOT, tmp_path, SOURCE)
    assert result['status'] == expected
    assert result['primary_report_count'] == 21 and result['quality_report_count'] == 15
    assert len(result['original_artifact_sha256']) == 31
    assert len({(axis, ranking) for axis, ranking, _ in state.verified}) == 21
    assert len(state.executions) == 1
    assert state.executions[0] == (qualification.QUALITY_AXES, SOURCE, 'p8')
    assert len(state.replay_calls) == 1 and state.replay_calls[0][1] == SOURCE
    assert len(state.visited) == 15
    assert result['scope'] == 'REGRESSION_ONLY' and result['fresh_cohorts'] == 0
    assert result['fresh_independent_quality'] == 'NOT_RUN'
    assert result['d12_b_acceptance'] == result['whole_plan_acceptance'] == 'NOT_DECIDED'
    assert result['independent_execution_review'] == 'PENDING'
    assert result['native_isolation']['network_attempt_measurement'] == 'NOT_MEASURED'
    assert result['production_activation'] is False
    assert before == {path.name: path.read_bytes() for path in tmp_path.iterdir()}


@pytest.mark.parametrize('key', ['admission_policy_catalog', 'versions', 'model_identity'])
def test_ordinary_replay_must_match_all_evaluation_runtime_identities(monkeypatch, tmp_path, key):
    state = prepare_assessment(monkeypatch, tmp_path)
    state.ordinary[key] = {'different': 'runtime'}
    with pytest.raises(ValueError, match='P8/model/runtime identity'):
        qualification.assess_artifacts(qualification.ROOT, tmp_path, SOURCE)


def test_preserved_preflight_mismatch_blocks_all_receipt_evaluation(monkeypatch, tmp_path):
    state = prepare_assessment(monkeypatch, tmp_path)
    record = deepcopy(state.preserved)
    record['source']['source_commit'] = 'a' * 40
    (tmp_path / qualification.PREFLIGHT_NAME).write_bytes(encode(record))
    with pytest.raises(ValueError, match='preserved pre-acquisition preflight'):
        qualification.assess_artifacts(qualification.ROOT, tmp_path, SOURCE)
    assert not state.verified and not state.executions and not state.replay_calls


def test_original_report_changed_during_assessment_is_rejected(monkeypatch, tmp_path):
    state = prepare_assessment(monkeypatch, tmp_path)
    original_audit = qualification.audit
    changed = False
    def audit(*args, **kwargs):
        nonlocal changed
        if not changed:
            path = tmp_path / 'retrieval-gold-relevance.json'
            path.write_bytes(path.read_bytes() + b'\n')
            changed = True
        return original_audit(*args, **kwargs)
    monkeypatch.setattr(qualification, 'audit', audit)
    with pytest.raises(ValueError, match='changed during assessment'):
        qualification.assess_artifacts(qualification.ROOT, tmp_path, SOURCE)


def test_preflight_admits_all_fixed_queries_before_any_model_acquisition(monkeypatch):
    source = {'source_commit': SOURCE, 'synthetic': 'source'}
    inputs = qualification.load_inputs(qualification.ROOT)
    monkeypatch.setattr(qualification, 'bind_source', lambda root, expected: source)
    monkeypatch.setattr(qualification, 'bind_fixed_inputs', lambda root, expected, files:
                        {name: sha256(raw).hexdigest() for name, raw in files.items()})
    calls = []
    def replay_preflight(expected):
        calls.append(expected)
        return {'schema': 'res11-p8-selected-preflight/1', 'status': 'PASS_PRE_MODEL',
            'source_commit': expected, 'model_instances': 0, 'expected_scopes': 384,
            'quality_acceptance': 'NOT_ASSESSED', 'production_activation': False,
            'master_fixture_sha256': sha256(inputs['calibration']).hexdigest()}
    monkeypatch.setattr(qualification, 'replay_driver',
                        lambda root: SimpleNamespace(preflight=replay_preflight))
    result = qualification.preflight(qualification.ROOT, SOURCE)
    assert calls == [SOURCE]
    assert result['cohort_query_admission']['total_queries'] == 360
    assert set(result['legacy_and_calibration_query_admission']['scopes']) == {
        'gold', 'holdout-topic', 'holdout-answer', 'frozen-topic', 'frozen-answer',
        'concept-calibration'}
    assert result['model_instances'] == result['model_calls'] == 0
    assert result['scope'] == 'REGRESSION_ONLY' and result['fresh_cohorts'] == 0


def test_preflight_collects_invalid_query_ordinals_without_rewriting_inputs():
    over = ' '.join('w' + str(i) for i in range(25))
    def fixture(query):
        return encode({'schema': 'carr-retrieval-gold/1',
            'documents': [{'id': 'a', 'text': 'Original A.'},
                          {'id': 'b', 'text': 'Original B.'}],
            'queries': [{'language': 'en', 'text': query, 'relevant': ['a']},
                        {'language': 'en', 'text': 'absent concept', 'relevant': []}]})
    raws = {'legacy': fixture(over), 'calibration': fixture('!!!')}
    before = dict(raws)
    with pytest.raises(ValueError) as caught:
        qualification.preflight_extra_queries(raws)
    assert 'legacy/query-1' in str(caught.value)
    assert 'calibration/query-1' in str(caught.value)
    assert raws == before


def test_failed_first_output_is_immutable_and_cannot_be_retried(monkeypatch, tmp_path):
    output = tmp_path / 'qualification.json'
    calls = []
    def failed(*args):
        calls.append(True)
        raise ValueError('Synthetic preflight failure.')
    monkeypatch.setattr(qualification, 'preflight', failed)
    argv = ['preflight', '--expected-source', SOURCE, '--output', str(output)]
    with pytest.raises(SystemExit) as result:
        qualification.main(argv)
    assert result.value.code == 2
    original = output.read_bytes()
    record = json.loads(original)
    assert record['status'] == 'INVALID' and record['fresh_cohorts'] == 0
    assert record['whole_plan_acceptance'] == 'NOT_DECIDED'
    with pytest.raises(FileExistsError):
        qualification.main(argv)
    assert calls == [True] and output.read_bytes() == original


def test_qualifier_has_no_model_or_search_execution_entry_point():
    tree = ast.parse(Path(qualification.__file__).read_text(encoding='utf-8'))
    forbidden = {'evaluate', 'replay', 'search', 'rank', 'rank_catalog', 'rank_selected_edition',
                 'P8OfflineSemanticRanker', 'OfflineSemanticRanker', 'SemanticRanker',
                 'hf_hub_download', 'TextEmbedding', 'InferenceSession', 'bind_fresh_source_inputs'}
    calls = {node.func.id if isinstance(node.func, ast.Name) else node.func.attr
             for node in ast.walk(tree) if isinstance(node, ast.Call)
             and isinstance(node.func, (ast.Name, ast.Attribute))}
    assert not calls.intersection(forbidden)


@pytest.mark.parametrize('key', qualification.RESOURCE_IDENTITY_FIELDS)
def test_ordinary_replay_cannot_substitute_either_resource_or_native_contract(monkeypatch, tmp_path, key):
    prepare_assessment(monkeypatch, tmp_path)
    path = tmp_path / qualification.REPLAY_NAME
    record = json.loads(path.read_bytes())
    record[key] = {'different': 'resource authority'}
    path.write_bytes(encode(record))
    with pytest.raises(ValueError, match='two-resource identity'):
        qualification.assess_artifacts(qualification.ROOT, tmp_path, SOURCE)


def test_resource_validator_visits_all_twenty_one_originals_and_the_ordinary_replay(monkeypatch):
    primary, _ = primary_reports()
    ordinary = {'synthetic': 'ordinary384', **deepcopy(synthetic_identity())}
    seen = []
    def validate(report):
        seen.append(report)
        return {key: deepcopy(report[key]) for key in qualification.RESOURCE_IDENTITY_FIELDS}
    monkeypatch.setattr(qualification, 'bind_p8_resources', validate)
    result = qualification.bind_all_p8_resources(primary, ordinary)
    assert result['status'] == 'MATCH' and result['primary_report_count'] == 21
    assert result['ordinary_replay_count'] == 1 and len(seen) == 23
    assert {id(row) for row in seen} == {id(row) for row in primary.values()} | {id(ordinary)}


def legacy_p8_adapter_fixture(monkeypatch):
    """Exercise the real profile adapter and unchanged legacy quality math.

    Receipt arithmetic/catalog validation have their own full suites; spies
    here isolate the actual retired-coverage compatibility regression.
    """
    inputs = qualification.load_inputs(qualification.ROOT)
    reference = deepcopy(inputs['reference'])
    reports = {}
    profile = {
        'admission_generation': 'p8',
        'admission_policy_catalog': {'synthetic': 'already authenticated P8 catalog'},
        'minimum_similarity': .25,
        'diagnostic_threshold_override': False,
        'minimum_query_similarity': .435,
        'diagnostic_query_similarity_override': False,
        'minimum_prominence': None,
        'diagnostic_numeric_evidence': False,
        'requested_provider': 'CPUExecutionProvider',
        'threads': 2,
    }
    for axis in qualification.LEGACY_AXES:
        baseline = reference['axes'][axis]
        metrics = {key: deepcopy(baseline[key]) for key in ('overall', 'by_language')}
        for row in [metrics['overall'], *metrics['by_language'].values()]:
            row['negative_false_positive_rate'] = 0.0
        reports[axis] = {
            **deepcopy(synthetic_identity()),
            'model_identity': reference['model_identity'],
            'runtime_profile': deepcopy(profile),
            'synthetic_axis': axis,
            'k': 5,
            'ranking': 'diverse',
            'semantic_status': 'EXECUTED',
            'source_evidence': {'semantic': {'status': 'PASS'}},
            'modes': {'semantic': metrics},
        }
    verified, catalogs, comparisons = [], [], []
    def receipt(raw, report):
        verified.append((raw, report['synthetic_axis']))
    def catalog(report):
        catalogs.append(report['synthetic_axis'])
    def compare(first_raw, first, second_raw, second):
        comparisons.append((first['synthetic_axis'], second['synthetic_axis']))
        return {'semantic': [], 'thematic': []}
    monkeypatch.setattr(qualification, 'verify', receipt)
    monkeypatch.setattr(qualification, 'bind_p8_catalog', catalog)
    monkeypatch.setattr(qualification, 'compare_axes', compare)
    return SimpleNamespace(raws=inputs['legacy'], reports=reports, reference=reference,
                           verified=verified, catalogs=catalogs, comparisons=comparisons)


def test_legacy_p8_adapter_fixes_real_retired_coverage_rejection_without_changing_quality(monkeypatch):
    state = legacy_p8_adapter_fixture(monkeypatch)
    before = deepcopy(state.reports)
    # Reproduce the original e719 incompatibility with the old validator.
    monkeypatch.setattr(qualification.legacy, 'verify', lambda raw, report: None)
    with pytest.raises(ValueError, match='frozen ordinary product profile'):
        qualification.legacy.validate_reports(
            state.raws, state.reports, state.reference, query_floor=.435)
    def forbidden(*args, **kwargs):
        pytest.fail('P8 must not call the incompatible historical profile validator.')
    monkeypatch.setattr(qualification.legacy, 'validate_reports', forbidden)
    result = qualification.validate_legacy_p8_reports(
        state.raws, state.reports, state.reference, query_floor=.435)
    assert result['status'] == 'PASS'
    assert result['pooled_topic_negative_queries'] == 18
    assert result['pooled_topic_negative_queries_with_results'] == 0
    assert state.catalogs == list(qualification.LEGACY_AXES)
    assert [axis for _, axis in state.verified] == list(qualification.LEGACY_AXES)
    assert state.comparisons == [('holdout-topic', 'holdout-answer'),
                                 ('frozen-topic', 'frozen-answer')]
    assert state.reports == before
    assert all('minimum_concept_coverage' not in row['runtime_profile']
               and 'concept_coverage_protocol' not in row['runtime_profile']
               for row in state.reports.values())
    assert result['independent_cohort'] == 'NOT_RUN'
    assert result['d12_b_acceptance'] == 'NOT_DECIDED'


@pytest.mark.parametrize('mutation', [
    'fixture', 'generation', 'class', 'cpu', 'threads_bool',
    'threshold_override', 'query_override', 'query_floor',
    'mode_order', 'source_evidence', 'pair_resource', 'whole_resource',
])
def test_legacy_p8_adapter_rejects_changed_original_or_product_execution(monkeypatch, mutation):
    state = legacy_p8_adapter_fixture(monkeypatch)
    raw = dict(state.raws)
    row = state.reports['frozen-answer']
    profile = row['runtime_profile']
    if mutation == 'fixture':
        raw['frozen-answer'] += b'\n'
    elif mutation == 'generation':
        profile['admission_generation'] = 'p5'
    elif mutation == 'class':
        row['candidate_class'] = 'carr_library.semantic_p5_runtime.P5OfflineSemanticRanker'
    elif mutation == 'cpu':
        profile['requested_provider'] = 'CUDAExecutionProvider'
    elif mutation == 'threads_bool':
        profile['threads'] = True
    elif mutation == 'threshold_override':
        profile['diagnostic_threshold_override'] = True
    elif mutation == 'query_override':
        profile['diagnostic_query_similarity_override'] = True
    elif mutation == 'query_floor':
        profile['minimum_query_similarity'] = .25
    elif mutation == 'mode_order':
        row['executed_modes'].reverse()
    elif mutation == 'source_evidence':
        row['source_evidence']['semantic']['status'] = 'FAIL'
    elif mutation == 'pair_resource':
        row['pair_model_identity'] = 'different-pair-resource'
    elif mutation == 'whole_resource':
        row['model']['synthetic'] = 'different-whole-resource'
    with pytest.raises(ValueError, match='ordinary P8 product profile|two-resource execution identity'):
        qualification.validate_legacy_p8_reports(
            raw, state.reports, state.reference, query_floor=.435)


def test_legacy_p8_adapter_preserves_the_original_paired_label_order_gate(monkeypatch):
    state = legacy_p8_adapter_fixture(monkeypatch)
    monkeypatch.setattr(qualification, 'compare_axes',
                        lambda *args: {'semantic': ['changed-order'], 'thematic': []})
    with pytest.raises(ValueError, match='actual retrieval order'):
        qualification.validate_legacy_p8_reports(
            state.raws, state.reports, state.reference, query_floor=.435)


@pytest.mark.parametrize('failure', ['topic_fpr', 'recall_loss'])
def test_legacy_p8_adapter_uses_unchanged_real_quality_math_and_limits(monkeypatch, failure):
    state = legacy_p8_adapter_fixture(monkeypatch)
    row = state.reports['gold']['modes']['semantic']['overall']
    if failure == 'topic_fpr':
        row['negative_false_positive_rate'] = 2 / 6
    else:
        row['recall'] = state.reference['axes']['gold']['overall']['recall'] - .1
    original_limits = deepcopy(state.reference['limits'])
    result = qualification.validate_legacy_p8_reports(
        state.raws, state.reports, state.reference, query_floor=.435)
    assert result['status'] == 'FAIL'
    assert result['limits'] == original_limits
    if failure == 'topic_fpr':
        assert result['pooled_topic_negative_queries_with_results'] == 2
        assert any(item['axis'] == 'gold'
                   and item['metric'] == 'negative_false_positive_rate'
                   for item in result['failures'])
        assert any(item['axis'] == 'pooled-topic' for item in result['failures'])
    else:
        assert any(item['axis'] == 'gold' and item['metric'] == 'recall'
                   for item in result['failures'])


def test_legacy_p8_adapter_propagates_arithmetic_and_resource_rejections(monkeypatch):
    state = legacy_p8_adapter_fixture(monkeypatch)
    def reject_receipt(raw, report):
        raise ValueError('Synthetic original receipt arithmetic mismatch.')
    monkeypatch.setattr(qualification, 'verify', reject_receipt)
    with pytest.raises(ValueError, match='receipt arithmetic mismatch'):
        qualification.validate_legacy_p8_reports(
            state.raws, state.reports, state.reference, query_floor=.435)
    assert not state.catalogs
    monkeypatch.setattr(qualification, 'verify', lambda raw, report: None)
    def reject_catalog(report):
        raise ValueError('Synthetic GTE resource binding mismatch.')
    monkeypatch.setattr(qualification, 'bind_p8_catalog', reject_catalog)
    with pytest.raises(ValueError, match='GTE resource binding mismatch'):
        qualification.validate_legacy_p8_reports(
            state.raws, state.reports, state.reference, query_floor=.435)


def test_parity_only_failure_keeps_all_twenty_one_reports_and_fifteen_quality_scopes(monkeypatch, tmp_path):
    state = prepare_assessment(monkeypatch, tmp_path)
    state.ordinary.update(status='FAIL_PREDICTION_PARITY_ONLY', decision={'prediction_mismatches': [155]})
    originals = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    result = qualification.assess_artifacts(qualification.ROOT, tmp_path, SOURCE)
    assert result['status'] == 'FAIL'
    assert result['primary_report_count'] == 21 and result['quality_report_count'] == 15
    assert len(state.verified) == 22 and len(state.visited) == 15
    assert result['decision']['failures'] == [{
        'scope': 'ordinary-replay', 'metric': 'exact_prediction_parity', 'actual': [155], 'expected': []}]
    assert result['selected_development_replay']['status'] == 'FAIL_PREDICTION_PARITY_ONLY'
    assert result['d12_b_acceptance'] == result['whole_plan_acceptance'] == 'NOT_DECIDED'
    assert result['production_activation'] is False
    assert originals == {path.name: path.read_bytes() for path in tmp_path.iterdir()}


def test_v5_preflight_collects_all_ten_scopes_and_preserves_bad_originals(monkeypatch):
    inputs = qualification.load_inputs(qualification.ROOT)
    originals = {role + '-' + scope: raw[scope]
                 for role, raw in inputs['cohorts'].items() for scope in ('topic', 'selected')}
    calls = []
    real = qualification.independent.verify_product_query_admission
    def observe(pair, *, with_concepts=False):
        calls.append(tuple(pair.values()))
        return real(pair, with_concepts=with_concepts)
    monkeypatch.setattr(qualification.independent, 'verify_product_query_admission', observe)
    result = qualification.preflight_cohort_queries(originals)
    assert len(calls) == 5 and len(result['scopes']) == 10
    assert result['total_queries'] == 360 and result['model_execution'] == 'NOT_EXECUTED'
    assert set(result['scopes']) == set(qualification.COHORT_AXES)
    bad = dict(originals)
    fixture = json.loads(bad['regression-v5-topic'])
    fixture['queries'][0]['text'] = '!!!'
    bad['regression-v5-topic'] = encode(fixture)
    before = dict(bad)
    with pytest.raises(ValueError, match='regression-v5-topic/query-1'):
        qualification.preflight_cohort_queries(bad)
    assert bad == before


def test_v5_registry_and_label_provenance_remain_immutable_exposed_inputs():
    inputs = qualification.load_inputs(qualification.ROOT)
    history = inputs['history_v5']
    assert history['historical_workflow_run_id'] == 48420576918
    assert history['historical_runtime_freeze_source'] == '6030c98dddf6d07d7bf4343df255c0a8d13dbd9d'
    assert history['registry_sha256'] == qualification.V5_REGISTRY_SHA256
    assert history['provenance_sha256'] == qualification.V5_PROVENANCE_SHA256
    assert history['label_review_sha256'] == qualification.V5_LABEL_REVIEW_SHA256
    assert history['original_labels_rewritten'] is False
    assert history['fresh_cohort_credit'] is False
    for key, (name, digest) in qualification.V5_COHORTS.items():
        assert sha256(inputs['cohorts']['regression-v5'][key]).hexdigest() == digest
        assert inputs['files']['tests/search/fixtures/' + name] == inputs['cohorts']['regression-v5'][key]
