"""Frozen successor comparison integrity; synthetic receipts, no neural quality."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import qualify_independent_retrieval as qualification
import replay_selected_query_development as replay
import retrieval_successor_protocol as successor
from tests.search.test_selected_replay_binding import arithmetic_receipt
from tests.search.test_plan6_independent_qualification import prepare_synthetic_main, observations


def protocol():
    return successor.load_protocol((ROOT / successor.PROTOCOL_PATH).read_bytes())


def comparison_receipt(monkeypatch, *, positive=False):
    record = protocol()
    binding = {'runtime_freeze_source': record['runtime_freeze_source'],
               'runtime_source_tree': record['runtime_source_tree'],
               'execution_source': 'a' * 40, 'production_identity': 'MATCH'}
    monkeypatch.setattr(successor, 'bind_runtime', lambda *args: binding)
    report = arithmetic_receipt()
    row = next(row for row in report['scopes'] if row['admitted'] and row['positive'] is positive)
    row.update(admitted=False, returned_document_ids=[], source_verified_hits=0)
    report.update(schema='res11-selected-product-comparison/1', status=successor.COMPARISON_COMPLETE,
        successor_protocol_sha256=successor.PROTOCOL_SHA256, runtime_freeze_binding=binding,
        decision=replay.decision_summary(report['scopes']),
        historical_comparison=successor.historical_comparison(report['scopes']))
    paths = (replay.development.FIXTURE,
        *(replay.P3_BASE / name for name in ('predictions.json', 'selection.json', 'protocol-before-selection.json')),
        ROOT / successor.PROTOCOL_PATH, ROOT / record['independent_label_review']['file'])
    report['source_sha256'] = replay.source_inventory(paths)
    report['source_after_sha256'] = dict(report['source_sha256'])
    return report


def test_protocol_is_one_explicit_hash_bound_successor_without_new_thresholds():
    raw = (ROOT / successor.PROTOCOL_PATH).read_bytes()
    record = protocol()
    assert sha256(raw).hexdigest() == successor.PROTOCOL_SHA256
    assert record['policy_sha256'] == qualification.POLICY_SHA256
    assert record['original_prediction_sha256'] == replay.PREDICTION_SHA256
    assert record['cohort_roles']['independent'] == 'EXPOSED_V4_HISTORICAL_FILENAME_ONLY'
    with pytest.raises(ValueError, match='protocol changed'):
        successor.load_protocol(raw + b'\n')
    with pytest.raises(ValueError, match='protocol path'):
        successor.canonical_protocol(ROOT, ROOT / 'different.json')


@pytest.mark.parametrize('bad_tree', ['freeze', 'execution'])
def test_runtime_freeze_cannot_be_substituted_after_source_publication(monkeypatch, bad_tree):
    record = protocol()
    outputs = ['a' * 40, record['runtime_source_tree'], record['runtime_source_tree']]
    outputs[1 if bad_tree == 'freeze' else 2] = 'b' * 40
    monkeypatch.setattr(successor.subprocess, 'check_output', lambda *args, **kwargs: outputs.pop(0))
    with pytest.raises(ValueError, match='Production changed'):
        successor.bind_runtime(ROOT, 'a' * 40, record)


@pytest.mark.parametrize('bad_review', ['digest', 'uncommitted'])
def test_model_admission_requires_the_exact_committed_independent_label_review(monkeypatch, bad_review):
    record = protocol()
    if bad_review == 'digest':
        record['independent_label_review']['sha256'] = '0' * 64
    outputs = ['a' * 40, record['runtime_source_tree'], record['runtime_source_tree'], b'not the review']
    monkeypatch.setattr(successor.subprocess, 'check_output', lambda *args, **kwargs: outputs.pop(0))
    with pytest.raises(ValueError, match='label.review'):
        successor.bind_runtime(ROOT, 'a' * 40, record)


@pytest.mark.parametrize('positive', [False, True])
def test_successor_keeps_every_changed_decision_and_historical_failure(monkeypatch, positive):
    report = comparison_receipt(monkeypatch, positive=positive)
    original = deepcopy(report)
    result = qualification.bind_product_replay(report, ROOT, 'a' * 40, successor_protocol=protocol())
    comparison = result['historical_comparison']
    assert result['status'] == 'COMPARISON_COMPLETE'
    assert result['scope'] == 'EXPOSED_DEVELOPMENT_COMPARISON_NOT_QUALITY'
    assert comparison['historical_equality'] == 'FAIL'
    assert comparison['changed_decision_count'] == len(comparison['changed_decisions']) == 1
    assert comparison['changed_decisions'][0]['positive'] is positive
    assert comparison['lost_positive_scopes'] == int(positive)
    assert comparison['removed_negative_admissions'] == int(not positive)
    assert comparison['quality_acceptance'] == 'NOT_DECIDED'
    assert report == original
    # Explicit successor authorization is mandatory. The default legacy binder
    # must continue rejecting a changed decision, even for an improved negative.
    with pytest.raises(ValueError):
        qualification.bind_product_replay(report, ROOT, 'a' * 40)


@pytest.mark.parametrize('mutation', ['missing', 'incomplete', 'foreign', 'hidden-change',
    'false-match', 'protocol', 'runtime', 'source', 'late', 'error', 'model-error', 'failed-status'])
def test_successor_comparison_cannot_ignore_failed_or_forged_evidence(monkeypatch, mutation):
    report = comparison_receipt(monkeypatch)
    if mutation == 'missing':
        report['scopes'].pop()
    elif mutation == 'incomplete':
        report['scopes'][0]['status'] = 'INCOMPLETE'
    elif mutation == 'foreign':
        row = next(row for row in report['scopes'] if row['admitted'])
        row['returned_document_ids'] = ['unselected-source']
    elif mutation == 'hidden-change':
        report['historical_comparison']['changed_decisions'] = []
    elif mutation == 'false-match':
        report['historical_comparison']['historical_equality'] = 'MATCH'
    elif mutation == 'protocol':
        report['successor_protocol_sha256'] = '0' * 64
    elif mutation == 'runtime':
        report['runtime_freeze_binding'] = {}
    elif mutation == 'source':
        report['source_after_sha256'][next(iter(report['source_after_sha256']))] = '0' * 64
    elif mutation == 'late':
        report['elapsed_seconds'] = replay.TOTAL_SECONDS
    elif mutation == 'error':
        report['error'] = {'type': 'TimeoutError', 'message': 'retained failure'}
    elif mutation == 'model-error':
        report['model_after_error'] = {'type': 'ValueError', 'message': 'model changed'}
    else:
        report['status'] = 'FAIL'
    with pytest.raises(ValueError):
        qualification.bind_product_replay(report, ROOT, 'a' * 40, successor_protocol=protocol())


@pytest.mark.parametrize('failed', [False, True])
def test_successor_main_retains_frozen_failure_and_cannot_promote_exposed_v4(monkeypatch, tmp_path, failed):
    source = '1234567890abcdef1234567890abcdef12345678'
    monkeypatch.setattr(qualification, 'FRESH_RUNTIME_SOURCE', source)
    output, _, _ = prepare_synthetic_main(monkeypatch, tmp_path, source)
    # The existing helper retains a synthetic v3 selected-recall failure.
    # The all-pass variant exercises output classification, not model evidence.
    if not failed:
        monkeypatch.setattr(qualification, 'assess', lambda *args: {'failures': []})
    monkeypatch.setattr(successor, 'bind_runtime', lambda *args: {'synthetic_binding': True})
    monkeypatch.setattr(qualification, 'bind_product_replay',
        lambda *args, **kwargs: {'status': 'COMPARISON_COMPLETE', 'synthetic_binding': True})
    monkeypatch.setattr(sys, 'argv', [*sys.argv, '--successor-protocol', str(ROOT / successor.PROTOCOL_PATH)])
    with pytest.raises(SystemExit) as stopped:
        qualification.main()
    result = json.loads(output.read_text())
    assert stopped.value.code == (2 if failed else 0)
    assert result['schema'] == 'carr-exposed-retrieval-regression/1'
    assert result['status'] == ('FAIL' if failed else successor.REGRESSION_PASS)
    assert result['new_independent_cohort'] == 'NOT_RUN'
    assert result['d12_b_acceptance'] == 'NOT_DECIDED'
    assert result['exposed_v4_original_runtime_freeze'] == source
    assert result['cohort_roles']['independent'] == 'EXPOSED_V4_HISTORICAL_FILENAME_ONLY'
    assert not {'independent', 'fresh_runtime_freeze_source', 'fresh_source_input_sha256'}.intersection(result)
    if failed:
        assert result['decision']['failures'][0]['scope'] == 'regression-v3/selected/positive'


def registry_example():
    record = protocol()
    registry = {'schema': 'carr-independent-retrieval-cohort-freeze/1',
        'runtime_freeze_source': record['runtime_freeze_source'],
        'cohorts': {key: {'file': 'synthetic-' + key + '.json', 'sha256': sha256(key.encode()).hexdigest()}
                    for key in ('topic', 'selected', 'selection')}}
    return record, registry


@pytest.mark.parametrize('mutation', ['runtime', 'missing', 'path', 'digest', 'exposed',
                                     'duplicate', 'registry-alias', 'extra'])
def test_new_independent_registry_refuses_exposed_or_substituted_identities(mutation):
    record, registry = registry_example()
    exposed = {'e' * 64}
    if mutation == 'runtime':
        registry['runtime_freeze_source'] = 'f' * 40
    elif mutation == 'missing':
        del registry['cohorts']['selection']
    elif mutation == 'path':
        registry['cohorts']['topic']['file'] = '../escape.json'
    elif mutation == 'digest':
        registry['cohorts']['topic']['sha256'] = True
    elif mutation == 'exposed':
        registry['cohorts']['topic']['sha256'] = 'e' * 64
    elif mutation == 'duplicate':
        registry['cohorts']['topic'] = dict(registry['cohorts']['selected'])
    elif mutation == 'registry-alias':
        registry['cohorts']['topic']['file'] = 'synthetic-registry.json'
    else:
        registry['unbound'] = 'extra'
    raw = json.dumps(registry).encode()
    # Synthetic protocol binding isolates structural checks from the separate
    # immutable real-protocol hash check. These bytes contain no source facts.
    record['independent_registry'] = {'file': 'synthetic-registry.json', 'sha256': sha256(raw).hexdigest()}
    with pytest.raises(ValueError):
        successor.load_independent_registry(raw, record, exposed)


def test_new_registry_requires_exact_bytes_and_complete_new_scope_identities():
    record, registry = registry_example()
    raw = json.dumps(registry).encode()
    record['independent_registry'] = {'file': 'synthetic-registry.json', 'sha256': sha256(raw).hexdigest()}
    result = successor.load_independent_registry(raw, record, set())
    assert result == {key: (row['file'], row['sha256']) for key, row in registry['cohorts'].items()}
    with pytest.raises(ValueError, match='registry is missing or changed'):
        successor.load_independent_registry(raw + b'\n', record, set())


@pytest.mark.parametrize('failure_role', [None, 'regression', 'regression-v2', 'regression-v3',
                                       'independent', 'independent-v5'])
def test_new_independent_qualification_requires_all_five_unchanged_gates(monkeypatch, tmp_path, failure_role):
    source = '1234567890abcdef1234567890abcdef12345678'
    monkeypatch.setattr(qualification, 'FRESH_RUNTIME_SOURCE', source)
    output, _, executions = prepare_synthetic_main(monkeypatch, tmp_path, source)
    original_read = qualification.read

    def read(path, limit):
        for axis in successor.EXTRA_REPORT_AXES:
            if path.name == 'retrieval-' + axis + '.json':
                report = observations()[3 if axis.endswith('-selected') else 2]
                return json.dumps(dict(report, synthetic_axis=axis)).encode()
        return original_read(path, limit)

    def audit(raw, report, *, label_intent, selection_raw=None):
        axis = report['synthetic_axis']
        if axis in qualification.ALL_AXES:
            return {'synthetic_legacy_quality': True}
        topic, selected, _, _ = observations()
        if failure_role is not None and axis == failure_role + '-selected':
            # One missing selected positive must still fail the original 1.0
            # threshold independently for each old cohort and the new cohort.
            selected['modes']['semantic']['cases'][0]['displayed_relevant_editions'] = 0
        return selected if axis.endswith('-selected') else topic

    monkeypatch.setattr(qualification, 'read', read)
    monkeypatch.setattr(qualification, 'audit', audit)
    monkeypatch.setattr(successor, 'bind_runtime', lambda *args: {'synthetic_binding': True})
    # Explicit synthetic orchestration: reuse already exposed fixture bytes and
    # mocked source bindings here; this is never an independently authored cohort.
    monkeypatch.setattr(successor, 'canonical_independent_registry',
        lambda *args: (b'{"synthetic_registry":true}', qualification.COHORTS))
    monkeypatch.setattr(qualification, 'bind_fresh_source_inputs',
        lambda *args, **kwargs: {'synthetic_source_binding': True})
    monkeypatch.setattr(qualification, 'bind_product_replay',
        lambda *args, **kwargs: {'status': 'COMPARISON_COMPLETE', 'synthetic_binding': True})
    monkeypatch.setattr(sys, 'argv', [*sys.argv, '--successor-protocol', str(ROOT / successor.PROTOCOL_PATH),
        '--independent-registry', str(ROOT / 'tests/search/fixtures/synthetic-registry.json')])
    with pytest.raises(SystemExit) as stopped:
        qualification.main()
    result = json.loads(output.read_text())
    assert stopped.value.code == (2 if failure_role else 0)
    assert result['status'] == ('FAIL' if failure_role else qualification.AUTOMATIC_PASS)
    assert result['schema'] == 'carr-independent-retrieval-successor-qualification/1'
    assert result['new_independent_cohort'] == 'EXECUTED_PENDING_INDEPENDENT_EXECUTION_REVIEW'
    assert result['d12_b_acceptance'] == 'NOT_DECIDED'
    assert executions == [{*qualification.REQUIRED_REPORT_AXES, *successor.EXTRA_REPORT_AXES}]
    assert len(result['report_sha256']) == 15
    assert result['query_admission_preflight']['total_queries'] == 360
    if failure_role:
        assert result['decision']['failures'][0]['metric'] == 'selected_edition_recall_at_5'
