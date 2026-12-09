"""Apply the predeclared legacy-topic gate before exposing an independent cohort.

All five original receipts remain required and are independently recomputed.
Only the three topic axes determine this regression gate. Answer-label failures
remain in the output and cannot establish factual answer support. This program
accepts no new-cohort fixture, query, label or acceptance-threshold argument.
"""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path

from evaluate_retrieval import unique_object
from project_retrieval_intents import project
from verify_retrieval_receipt import compare_axes, same_execution_identity, verify


REFERENCE_SHA256 = '444468db431c8654cf95dbf482860ead676c89bc883426f6c725c94954af9ece'
TOPIC_AXES = ('gold', 'holdout-topic', 'frozen-topic')
ALL_AXES = ('gold', 'holdout-topic', 'holdout-answer', 'frozen-topic', 'frozen-answer')


def load_reference(raw):
    if type(raw) is not bytes or sha256(raw).hexdigest() != REFERENCE_SHA256:
        raise ValueError('The qualified #3606 reference and frozen limits changed.')
    return json.loads(raw, object_pairs_hook=unique_object)


def assess(metrics, reference):
    if set(metrics) != set(ALL_AXES) or set(reference['axes']) != set(ALL_AXES):
        raise ValueError('All five unchanged legacy axes are required.')
    limits = reference['limits']
    failures, observations = [], {}
    negative_count = false_positives = 0
    for axis in ALL_AXES:
        current, previous = metrics[axis], reference['axes'][axis]
        if set(current['by_language']) != set(previous['by_language']):
            raise ValueError('Legacy language scope changed.')
        pairs = [('overall', current['overall'], previous['overall'])]
        pairs.extend((language, current['by_language'][language], baseline)
                     for language, baseline in previous['by_language'].items())
        for language, row, baseline in pairs:
            for name in ('positive_queries', 'negative_queries'):
                if type(row.get(name)) is not int or row[name] != baseline[name]:
                    raise ValueError('Legacy query counts changed.')
            for name in ('recall', 'mrr', 'precision', 'ndcg', 'negative_false_positive_rate'):
                if type(row.get(name)) not in (int, float) or not 0 <= row[name] <= 1:
                    raise ValueError('Legacy metric is invalid.')
            if axis in TOPIC_AXES:
                for name in ('recall', 'mrr'):
                    loss = baseline[name] - row[name]
                    if loss > limits['maximum_recall_mrr_loss'] + 1e-12:
                        failures.append({'axis': axis, 'language': language,
                                         'metric': name, 'loss': loss,
                                         'maximum_loss': limits['maximum_recall_mrr_loss']})
        row = current['overall']
        observations[axis] = {'overall': row, 'by_language': current['by_language']}
        if axis in TOPIC_AXES:
            count = row['negative_queries']
            number = row['negative_false_positive_rate'] * count
            if not math.isclose(number, round(number), rel_tol=0, abs_tol=1e-9):
                raise ValueError('Negative rate does not represent a whole query count.')
            false_positives += round(number)
            negative_count += count
            if row['negative_false_positive_rate'] > limits['maximum_individual_topic_fpr'] + 1e-12:
                failures.append({'axis': axis, 'metric': 'negative_false_positive_rate',
                                 'actual': row['negative_false_positive_rate'],
                                 'maximum': limits['maximum_individual_topic_fpr']})
    pooled = false_positives / negative_count
    if pooled > limits['maximum_pooled_topic_fpr'] + 1e-12:
        failures.append({'axis': 'pooled-topic', 'metric': 'negative_false_positive_rate',
                         'actual': pooled, 'maximum': limits['maximum_pooled_topic_fpr']})
    return {'schema': 'carr-legacy-retrieval-gate/1',
            'status': 'FAIL' if failures else 'PASS',
            'reference_sha256': REFERENCE_SHA256,
            'reference_source_commit': reference['reference_source_commit'],
            'reference_workflow_run': reference['reference_workflow_run'],
            'policy_id': reference['policy_id'], 'limits': limits,
            'pooled_topic_negative_queries': negative_count,
            'pooled_topic_negative_queries_with_results': false_positives,
            'pooled_topic_negative_false_positive_rate': pooled,
            'failures': failures, 'all_original_axes': observations,
            'independent_cohort': 'NOT_RUN', 'factual_answer_support': 'NOT_ASSESSED',
            'd12_b_acceptance': 'NOT_DECIDED'}


def validate_reports(raws, reports, reference, *, query_floor):
    from carr_library.search import semantic_coverage
    if set(raws) != set(ALL_AXES) or set(reports) != set(ALL_AXES):
        raise ValueError('All five original fixture and receipt pairs are required.')
    identity = None
    for axis in ALL_AXES:
        raw, report = raws[axis], reports[axis]
        verify(raw, report)
        profile = report['runtime_profile']
        if (sha256(raw).hexdigest() != reference['axes'][axis]['fixture_sha256']
                or report['model_identity'] != reference['model_identity']
                or report['k'] != 5 or report['semantic_status'] != 'EXECUTED'
                or report['executed_modes'] != ['thematic', 'semantic']
                or report['source_evidence']['semantic']['status'] != 'PASS'
                or profile.get('minimum_similarity') != .25
                or profile.get('diagnostic_threshold_override') is not False
                or profile.get('minimum_query_similarity') != query_floor
                or profile.get('diagnostic_query_similarity_override') is not False
                or profile.get('minimum_concept_coverage') != semantic_coverage.DEFAULT_CONCEPT_COVERAGE
                or not same_execution_identity(profile.get('concept_coverage_protocol'), semantic_coverage.protocol())
                or profile.get('diagnostic_concept_coverage_override') is not False
                or 'carr_library.search.semantic_coverage' not in report.get('module_sha256', {})
                or 'carr_library.search.question_terms' not in report.get('module_sha256', {})
                or profile.get('minimum_prominence') is not None
                or profile.get('diagnostic_numeric_evidence') is not False
                or profile.get('diagnostic_score_observation', False) is not False
                or report.get('ranking', 'diverse') != 'diverse'
                or profile.get('requested_provider') != 'CPUExecutionProvider'
                or type(profile.get('threads')) is not int or profile['threads'] != 2):
            raise ValueError('Legacy receipt is not the frozen ordinary product profile.')
        current = [report[key] for key in ('model', 'model_identity', 'harness_sha256',
                                           'module_sha256', 'versions', 'runtime_profile',
                                           'executed_modes')]
        if (not same_execution_identity(current, current)
                or (identity is not None and not same_execution_identity(identity, current))):
            raise ValueError('Legacy execution identity changed across axes.')
        identity = current
    for prefix in ('holdout', 'frozen'):
        first, second = prefix + '-topic', prefix + '-answer'
        differences = compare_axes(raws[first], reports[first], raws[second], reports[second])
        if any(differences.values()):
            raise ValueError('Legacy answer labels changed the actual retrieval order.')
    return assess({axis: report['modes']['semantic'] for axis, report in reports.items()}, reference)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reports', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    fixtures = Path(__file__).resolve().parents[1] / 'tests/search/fixtures'
    reference = load_reference((fixtures / 'res11_qualified_3606_reference.json').read_bytes())
    dual = (fixtures / 'res11_uk_morphology_revision_holdout_20261205.json').read_bytes()
    raws = {
        'gold': (fixtures / 'res11_retrieval_gold_v1.json').read_bytes(),
        'holdout-topic': project(dual, 'topic')[0],
        'holdout-answer': project(dual, 'answer')[0],
        'frozen-topic': (fixtures / 'retrieval_edition_unseen_topic_uk_en_sk.json').read_bytes(),
        'frozen-answer': (fixtures / 'retrieval_edition_unseen_answer_uk_en_sk.json').read_bytes(),
    }
    reports = {}
    for axis in ALL_AXES:
        with (args.reports / ('retrieval-' + axis + '.json')).open('rb') as stream:
            raw = stream.read(4 * 1024 * 1024 + 1)
        if not 0 < len(raw) <= 4 * 1024 * 1024:
            raise ValueError('Legacy receipt size outside bound.')
        reports[axis] = json.loads(raw, object_pairs_hook=unique_object)
    from carr_library.semantic import DEFAULT_QUERY_SIMILARITY
    result = validate_reports(raws, reports, reference, query_floor=DEFAULT_QUERY_SIMILARITY)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, allow_nan=False, sort_keys=True)
        stream.write('\n')
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    if result['status'] != 'PASS':
        raise SystemExit(2)


if __name__ == '__main__':
    main()
