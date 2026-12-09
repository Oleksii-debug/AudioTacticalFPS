"""Original-five gate wiring with synthetic receipts; never model-quality evidence."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import evaluate_retrieval as evaluation
import evaluate_selected_query_cascade as candidate
import qualify_legacy_retrieval as legacy
import qualify_selected_query_cascade as gate


COMMIT = '1' * 40


def metrics(raw, order=(1, 2), negative=()):
    docs, queries = evaluation.load_gold(raw)
    names = tuple(docs)
    rows = []
    for ordinal, ((language, _, relevant), ranks) in enumerate(zip(queries, (order, negative)), 1):
        rows.append({'ordinal': ordinal, 'language': language, 'milliseconds': 1.,
                     'returned_document_ordinals': list(ranks), 'source_verified_hits': len(ranks),
                     **evaluation.score([names[i - 1] for i in ranks], relevant, 5)})
    return {'cases': rows, 'overall': evaluation.aggregate(rows),
            'by_language': {'en': evaluation.aggregate(rows)}}


def receipt(raw, axis, identities):
    modes = {mode: metrics(raw) for mode in ('thematic', 'semantic')}
    return {
        'schema': 'carr-retrieval-evaluation/1', 'ranking_evidence': 'FIXTURE_DOCUMENT_ORDINALS_V1',
        'fixture_sha256': sha256(raw).hexdigest(), 'documents': 2, 'k': 5,
        'fixture_schema': 'carr-retrieval-gold/1', 'fixture_work_count': 2,
        'document_work_ordinals': [1, 2],
        'model': deepcopy(candidate.FROZEN['minilm']), 'model_identity': candidate.FROZEN['minilm_identity'],
        'harness_sha256': candidate.FROZEN['harness_sha256'],
        'module_sha256': deepcopy(candidate.FROZEN['runtime_module_sha256']),
        'versions': deepcopy(candidate.RUNTIME_VERSIONS), 'runtime_profile': deepcopy(candidate.EXPECTED_RUNTIME),
        'executed_modes': ['thematic', 'semantic'], 'semantic_status': 'EXECUTED',
        'source_checks': 'PASS', 'executed_source_checks': 'PASS',
        'source_evidence': {mode: evaluation.source_summary(data['cases']) for mode, data in modes.items()},
        'python_socket_policy': 'BLOCKED', 'native_egress': 'NOT_MEASURED', 'modes': modes,
        'diagnostic_selected_query_cascade': {
            'profile': deepcopy(candidate.PROFILE), 'profile_sha256': candidate.PROFILE_SHA256,
            'development': deepcopy(candidate.FROZEN['development']),
            'reranker': deepcopy(candidate.FROZEN['reranker']), 'source_commit': COMMIT,
            'source_sha256': identities, 'fixture': axis, 'production_activation': False,
            'cases': [
                {'minilm_admitted_windows': 2, 'reranker_executed_pairs': 1, 'executed_logits': [0.],
                 'query_admitted': True, 'returned_minilm_windows': 2},
                {'minilm_admitted_windows': 1, 'reranker_executed_pairs': 1, 'executed_logits': [-9.],
                 'query_admitted': False, 'returned_minilm_windows': 0},
            ],
        },
        'diagnostic_execution': {'metric_audit': 'MATCH', 'process_peak_rss_bytes': 123,
                                 'elapsed_seconds': .1, 'peak_rss_method': 'synthetic contract only',
                                 'qualification': 'NOT_DECIDED', 'independent_cohort': 'NOT_RUN',
                                 'production_activation': False},
    }


def synthetic_five(monkeypatch):
    raws = {}
    for axis in legacy.ALL_AXES:
        prefix = axis.split('-')[0]
        data = {'schema': 'carr-retrieval-gold/1',
                'documents': [{'id': 'a', 'text': prefix + ' alpha source'},
                              {'id': 'b', 'text': prefix + ' beta source'}],
                'queries': [{'language': 'en', 'text': prefix + ' useful query',
                             'relevant': ['a'] if axis.endswith('answer') else ['a', 'b']},
                            {'language': 'en', 'text': prefix + ' missing query', 'relevant': []}]}
        raws[axis] = json.dumps(data).encode()
    monkeypatch.setattr(candidate, 'FIXTURES', {sha256(raw).hexdigest(): axis for axis, raw in raws.items()})
    identities = candidate.source_identity()
    reports = {axis: receipt(raw, axis, identities) for axis, raw in raws.items()}
    reference = {
        'model_identity': candidate.FROZEN['minilm_identity'],
        'reference_source_commit': candidate.FROZEN['legacy']['reference_source_commit'],
        'reference_workflow_run': candidate.FROZEN['legacy']['reference_workflow_run'],
        'policy_id': candidate.FROZEN['legacy']['policy_id'],
        'limits': deepcopy(candidate.FROZEN['legacy']['limits']),
        'axes': {axis: {'fixture_sha256': sha256(raws[axis]).hexdigest(),
                        'overall': deepcopy(report['modes']['semantic']['overall']),
                        'by_language': deepcopy(report['modes']['semantic']['by_language'])}
                 for axis, report in reports.items()},
    }
    return raws, reports, reference, {'commit': COMMIT, 'identities': identities}


def test_uses_the_byte_identical_existing_numeric_gate_and_reference():
    assert gate.assess is legacy.assess and gate.load_reference is legacy.load_reference
    assert sha256(Path(legacy.__file__).read_bytes()).hexdigest() == candidate.FROZEN['legacy']['numeric_gate_sha256']
    reference = legacy.load_reference((candidate.ROOT / 'tests/search/fixtures/res11_qualified_3606_reference.json').read_bytes())
    assert reference['limits'] == candidate.FROZEN['legacy']['limits']


def test_five_real_metric_audits_and_both_label_pairings_reach_unchanged_gate(monkeypatch):
    raws, reports, reference, identity = synthetic_five(monkeypatch)
    result = gate.validate_reports(raws, reports, reference, **identity)
    assert result['status'] == 'PASS'
    assert result['selected_query_diagnostic']['paired_rank_identity'] == {'holdout': 'MATCH', 'frozen': 'MATCH'}
    assert result['independent_cohort'] == 'NOT_RUN' and result['d12_b_acceptance'] == 'NOT_DECIDED'
    assert set(result['all_original_axes']) == set(legacy.ALL_AXES)


def test_missing_original_axis_cannot_run_a_partial_gate(monkeypatch):
    raws, reports, reference, identity = synthetic_five(monkeypatch)
    del reports['frozen-answer']
    with pytest.raises(ValueError, match='All five'):
        gate.validate_reports(raws, reports, reference, **identity)


@pytest.mark.parametrize('change', ['threshold', 'fallback', 'model', 'source', 'runtime_type',
                                  'production', 'harness', 'module', 'ranking', 'resource'])
def test_changed_identity_is_rejected_before_quality_assessment(monkeypatch, change):
    raws, reports, reference, identity = synthetic_five(monkeypatch)
    report = reports['frozen-answer']
    diagnostic = report['diagnostic_selected_query_cascade']
    if change == 'threshold':
        diagnostic['profile']['minimum_logit'] -= .01
    elif change == 'fallback':
        diagnostic['profile']['minimum_fallback_similarity'] = .65
    elif change == 'model':
        report['model']['revision'] = '0' * 40
    elif change == 'source':
        diagnostic['source_commit'] = '2' * 40
    elif change == 'runtime_type':
        report['runtime_profile']['threads'] = 2.
    elif change == 'production':
        diagnostic['production_activation'] = True
    elif change == 'harness':
        report['harness_sha256'] = '0' * 64
    elif change == 'module':
        report['module_sha256']['carr_library.semantic'] = '0' * 64
    elif change == 'ranking':
        report['ranking'] = 'relevance'
    else:
        report['diagnostic_execution']['process_peak_rss_bytes'] = False
    with pytest.raises(ValueError):
        gate.validate_reports(raws, reports, reference, **identity)


def test_plausible_but_unrecomputed_metrics_are_rejected(monkeypatch):
    raws, reports, reference, identity = synthetic_five(monkeypatch)
    reports['gold']['modes']['semantic']['overall']['recall'] = .99
    with pytest.raises(ValueError, match='Overall metrics mismatch'):
        gate.validate_reports(raws, reports, reference, **identity)


def test_individually_valid_answer_ranks_cannot_differ_from_topic_ranks(monkeypatch):
    raws, reports, reference, identity = synthetic_five(monkeypatch)
    reports['holdout-answer']['modes']['semantic'] = metrics(raws['holdout-answer'], order=(2, 1))
    with pytest.raises(ValueError, match='Answer labels changed'):
        gate.validate_reports(raws, reports, reference, **identity)


def test_existing_pooled_two_of_eighteen_failure_remains_a_failure():
    reference = legacy.load_reference((candidate.ROOT / 'tests/search/fixtures/res11_qualified_3606_reference.json').read_bytes())
    current = {axis: deepcopy({k: row[k] for k in ('overall', 'by_language')})
               for axis, row in reference['axes'].items()}
    for axis in legacy.TOPIC_AXES:
        current[axis]['overall']['negative_false_positive_rate'] = 0.
    current['gold']['overall']['negative_false_positive_rate'] = 1 / 6
    current['holdout-topic']['overall']['negative_false_positive_rate'] = 1 / 8
    result = gate.assess(current, reference)
    assert result['status'] == 'FAIL'
    assert result['pooled_topic_negative_queries_with_results'] == 2
    assert result['pooled_topic_negative_queries'] == 18
    assert result['failures'] == [{'axis': 'pooled-topic', 'metric': 'negative_false_positive_rate',
                                   'actual': 2 / 18, 'maximum': .1}]


def write_native(directory, reports):
    receipts = []
    for axis, raw in reports.items():
        receipts.append({'axis': axis, 'source_commit': COMMIT,
                         'fixture_sha256': candidate.FROZEN['legacy']['fixtures'][axis],
                         'report_sha256': sha256(raw).hexdigest(), 'report_bytes': len(raw),
                         'exit_code': 0, 'profile_sha256': candidate.PROFILE_SHA256,
                         'stage': 'FROZEN_ORIGINAL_FIVE_QUALIFICATION', 'fresh_acceptance': 'NOT_RUN',
                         'production_activation': False})
    (directory / 'evaluation-run-receipts.json').write_text(json.dumps(receipts))
    firewall = {'status': 'PASS', 'scope': 'actual interpreter processes; ONNX in-process',
                'programs': ['venv-python', 'base-python'], 'rules': ['owned-0', 'owned-1'],
                'attempt_measurement': 'NOT_MEASURED'}
    for phase in ('before', 'after', 'cleanup'):
        (directory / ('firewall-' + phase + '.json')).write_text(json.dumps(firewall))
    return receipts


def test_native_process_hashes_and_owned_boundary_are_required(tmp_path):
    reports = {axis: json.dumps({'synthetic_contract_axis': axis}).encode() for axis in legacy.ALL_AXES}
    write_native(tmp_path, reports)
    assert gate.audit_native_receipts(tmp_path, reports, commit=COMMIT)['owned_firewall_cleanup'] == 'PASS'


@pytest.mark.parametrize('change', ['nonzero_exit', 'bool_exit', 'source', 'report_hash',
                                  'profile', 'duplicate', 'missing', 'firewall', 'cleanup'])
def test_native_execution_and_boundary_defects_cannot_be_quality_passes(tmp_path, change):
    reports = {axis: b'{}' for axis in legacy.ALL_AXES}
    receipts = write_native(tmp_path, reports)
    if change == 'nonzero_exit':
        receipts[0]['exit_code'] = 1
    elif change == 'bool_exit':
        receipts[0]['exit_code'] = False
    elif change == 'source':
        receipts[0]['source_commit'] = '2' * 40
    elif change == 'report_hash':
        receipts[0]['report_sha256'] = '0' * 64
    elif change == 'profile':
        receipts[0]['profile_sha256'] = '0' * 64
    elif change == 'duplicate':
        receipts[1] = receipts[0]
    elif change == 'missing':
        receipts.pop()
    elif change == 'firewall':
        path = tmp_path / 'firewall-after.json'
        value = json.loads(path.read_text())
        value['rules'][0] = 'different-rule'
        path.write_text(json.dumps(value))
    else:
        (tmp_path / 'firewall-cleanup.json').write_text('{"status":"FAIL"}')
    (tmp_path / 'evaluation-run-receipts.json').write_text(json.dumps(receipts))
    with pytest.raises(ValueError):
        gate.audit_native_receipts(tmp_path, reports, commit=COMMIT)
