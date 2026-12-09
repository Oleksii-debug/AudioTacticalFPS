"""Apply the unchanged original five-receipt prerequisite to one frozen profile.

Only execution/profile admission is specific to the dev24-selected BGE query
gate. Numeric assessment and its reference are copied byte-for-byte from the
existing #3652 gate. No model inference, independent-cohort input, threshold
argument, or release-acceptance promotion is available here.
"""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path

import evaluate_selected_query_cascade as candidate
from evaluate_retrieval import unique_object
from project_retrieval_intents import project
from qualify_legacy_retrieval import ALL_AXES, assess, load_reference
from verify_retrieval_receipt import compare_axes, same_execution_identity


def load_fixtures():
    fixtures = candidate.ROOT / 'tests/search/fixtures'
    dual = (fixtures / 'res11_uk_morphology_revision_holdout_20261205.json').read_bytes()
    return {
        'gold': (fixtures / 'res11_retrieval_gold_v1.json').read_bytes(),
        'holdout-topic': project(dual, 'topic')[0],
        'holdout-answer': project(dual, 'answer')[0],
        'frozen-topic': (fixtures / 'retrieval_edition_unseen_topic_uk_en_sk.json').read_bytes(),
        'frozen-answer': (fixtures / 'retrieval_edition_unseen_answer_uk_en_sk.json').read_bytes(),
    }


def validate_reports(raws, reports, reference, *, commit, identities):
    if set(raws) != set(ALL_AXES) or set(reports) != set(ALL_AXES):
        raise ValueError('All five unchanged original fixture and receipt pairs are required.')
    identity = None
    for axis in ALL_AXES:
        raw, report = raws[axis], reports[axis]
        candidate.validate_report(raw, report, commit=commit, identities=identities)
        if (sha256(raw).hexdigest() != reference['axes'][axis]['fixture_sha256']
                or report['model_identity'] != reference['model_identity']
                or report['diagnostic_selected_query_cascade']['fixture'] != axis):
            raise ValueError('Original fixture, model, or axis identity changed.')
        current = [report[key] for key in ('model', 'model_identity', 'harness_sha256',
                                           'module_sha256', 'versions', 'runtime_profile',
                                           'executed_modes')]
        if (not same_execution_identity(current, current)
                or (identity is not None and not same_execution_identity(identity, current))):
            raise ValueError('Original execution identity changed across axes.')
        identity = current
        execution = report.get('diagnostic_execution', {})
        if (execution.get('metric_audit') != 'MATCH'
                or type(execution.get('process_peak_rss_bytes')) is not int
                or execution['process_peak_rss_bytes'] <= 0
                or type(execution.get('elapsed_seconds')) not in (int, float)
                or not math.isfinite(execution['elapsed_seconds']) or execution['elapsed_seconds'] < 0
                or type(execution.get('peak_rss_method')) is not str or not execution['peak_rss_method']
                or execution.get('qualification') != 'NOT_DECIDED'
                or execution.get('independent_cohort') != 'NOT_RUN'
                or execution.get('production_activation') is not False):
            raise ValueError('Native execution/resource evidence is missing or changed.')
    paired = {}
    for prefix in ('holdout', 'frozen'):
        first, second = prefix + '-topic', prefix + '-answer'
        differences = compare_axes(raws[first], reports[first], raws[second], reports[second])
        if any(differences.values()):
            raise ValueError('Answer labels changed the actual retrieval order.')
        paired[prefix] = 'MATCH'
    result = assess({axis: report['modes']['semantic'] for axis, report in reports.items()}, reference)
    result['selected_query_diagnostic'] = {
        'source_commit': commit, 'source_sha256': identities,
        'profile_sha256': candidate.PROFILE_SHA256, 'profile': candidate.PROFILE,
        'development': candidate.FROZEN['development'],
        'all_five_metric_source_audits': 'MATCH', 'paired_rank_identity': paired,
        'production_activation': False,
        'scope': 'original prerequisite only; independent cohort and ordinary product admission remain separate',
    }
    return result


def read_json(path, maximum):
    with path.open('rb') as stream:
        raw = stream.read(maximum + 1)
    if not 0 < len(raw) <= maximum:
        raise ValueError('Qualification receipt size outside bound.')
    return raw, json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique_object)


def audit_native_receipts(directory, report_bytes, *, commit):
    _, receipts = read_json(directory / 'evaluation-run-receipts.json', 1024 * 1024)
    if type(receipts) is not list or len(receipts) != len(ALL_AXES):
        raise ValueError('All five native process receipts are required.')
    seen = set()
    for receipt in receipts:
        if type(receipt) is not dict:
            raise ValueError('Invalid native process receipt.')
        axis = receipt.get('axis')
        if axis not in ALL_AXES or axis in seen:
            raise ValueError('Duplicate or foreign native process receipt.')
        seen.add(axis)
        expected = {
            'source_commit': commit, 'fixture_sha256': candidate.FROZEN['legacy']['fixtures'][axis],
            'report_sha256': sha256(report_bytes[axis]).hexdigest(), 'report_bytes': len(report_bytes[axis]),
            'exit_code': 0, 'profile_sha256': candidate.PROFILE_SHA256,
            'stage': 'FROZEN_ORIGINAL_FIVE_QUALIFICATION', 'fresh_acceptance': 'NOT_RUN',
            'production_activation': False,
        }
        if any(not same_execution_identity(receipt.get(key), value) for key, value in expected.items()):
            raise ValueError('Native process did not execute the frozen source, fixture, and report.')
    firewall = {}
    for phase in ('before', 'after', 'cleanup'):
        _, evidence = read_json(directory / ('firewall-' + phase + '.json'), 64 * 1024)
        if type(evidence) is not dict or evidence.get('status') != 'PASS':
            raise ValueError('Native outbound boundary or owned cleanup is incomplete.')
        if phase != 'cleanup':
            if (evidence.get('scope') != 'actual interpreter processes; ONNX in-process'
                    or evidence.get('attempt_measurement') != 'NOT_MEASURED'
                    or any(type(evidence.get(key)) is not list or len(evidence[key]) != 2
                           or any(type(value) is not str for value in evidence[key])
                           or len(set(evidence[key])) != 2 for key in ('programs', 'rules'))):
                raise ValueError('Native outbound boundary has the wrong scope.')
            firewall[phase] = {key: sorted(evidence[key]) for key in ('programs', 'rules')}
    if not same_execution_identity(firewall['before'], firewall['after']):
        raise ValueError('Native outbound boundary changed during inference.')
    return {'native_process_receipts': 'MATCH', 'native_outbound_policy': 'ACTIVE_BEFORE_AND_AFTER_INFERENCE',
            'native_connection_attempts': 'NOT_MEASURED', 'owned_firewall_cleanup': 'PASS'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reports', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    identities, commit = candidate.source_identity(), candidate.source_commit()
    reference = load_reference((candidate.ROOT / 'tests/search/fixtures/res11_qualified_3606_reference.json').read_bytes())
    raws = load_fixtures()
    report_bytes, reports = {}, {}
    for axis in ALL_AXES:
        report_bytes[axis], reports[axis] = read_json(args.reports / ('retrieval-' + axis + '.json'), 4 * 1024 * 1024)
    boundary = audit_native_receipts(args.reports, report_bytes, commit=commit)
    result = validate_reports(raws, reports, reference, commit=commit, identities=identities)
    result['native_execution'] = boundary
    result['original_report_sha256'] = {axis: sha256(raw).hexdigest() for axis, raw in report_bytes.items()}
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, allow_nan=False, sort_keys=True)
        stream.write('\n')
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, sort_keys=True))
    if result['status'] != 'PASS':
        raise SystemExit(2)


if __name__ == '__main__':
    main()
