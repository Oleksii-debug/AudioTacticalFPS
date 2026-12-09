"""Apply the frozen Plan 6 policy to actual ordinary-profile retrieval receipts.

This program cannot run a model, tune a threshold or change a cohort. It binds
the required receipts to the current source, exact model/profile and native isolation
records, and recomputes their arithmetic. A passing result still requires an
independent review of the workflow execution and original-source checks.
"""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import statistics
import subprocess

from evaluate_retrieval import load_gold, load_selections, unique_object
from project_retrieval_intents import project
from qualify_legacy_retrieval import ALL_AXES, load_reference, validate_reports
from retrieval_quality_contract import audit
from verify_retrieval_receipt import same_execution_identity, verify


POLICY_SHA256 = '09aea2fd80e0b92ba57e8af4f9a698e22bbce0bc4683de2db7d3f31082282d62'
COHORTS = {
    'topic': ('plan6_independent_topic_20261209.json',
              '23ad07831f5db4cd17e1e61bea7548aa93864174122053339c92b7adc8325134'),
    'selected': ('plan6_independent_selected_20261209.json',
                 '80f4534634c4cfe9bb11865f8a581fb71f03941922b8d1e6829868efbdcf6450'),
    'selection': ('plan6_independent_selection_20261209.json',
                  '7c390c44df46301322098299fc6de29597ea7e25bc014c315486d0aab2715657'),
}
# Filled only from the independent author's post-runtime-freeze receipt.  Until
# the exact bytes are frozen, this registry deliberately cannot qualify a run.
COHORTS_V2 = {
    'topic': ('plan6_independent_topic_v2_20261209.json', '0' * 64),
    'selected': ('plan6_independent_selected_v2_20261209.json', '0' * 64),
    'selection': ('plan6_independent_selection_v2_20261209.json', '0' * 64),
}
AUTOMATIC_PASS = 'AUTOMATIC_CRITERIA_PASS_PENDING_INDEPENDENT_EXECUTION_REVIEW'
REGRESSION_PASS = 'REGRESSION_PASS_INDEPENDENT_COHORT_NOT_RUN'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_policy(raw):
    require(type(raw) is bytes and sha256(raw).hexdigest() == POLICY_SHA256,
            'The pre-inference policy bytes or thresholds changed.')
    return json.loads(raw, object_pairs_hook=unique_object)


def verify_cohorts(raws, policy, *, expected_cohorts=None):
    expected_cohorts = COHORTS if expected_cohorts is None else expected_cohorts
    require(set(raws) == set(expected_cohorts) == {'topic', 'selected', 'selection'},
            'Both independent cohorts and the selection sidecar are required.')
    for key, (_, digest) in expected_cohorts.items():
        require(type(raws[key]) is bytes and sha256(raws[key]).hexdigest() == digest,
                'The frozen independent ' + key + ' bytes changed.')
    topic = load_gold(raws['topic'], with_works=True)
    selected = load_gold(raws['selected'], with_works=True)
    require(list(topic[0].items()) == list(selected[0].items()) and topic[2] == selected[2],
            'Independent scopes do not use the same original sources and editions.')
    limits = policy['independent_cohort']
    for docs, queries, metadata in (topic, selected):
        require(len(docs) >= limits['minimum_editions']
                and len({value[0] for value in metadata.values()}) >= limits['minimum_works'],
                'Independent source coverage is incomplete.')
        require({row[0] for row in queries} == set(limits['languages']),
                'Independent language coverage changed.')
        for language in limits['languages']:
            rows = [row for row in queries if row[0] == language]
            require(sum(bool(row[2]) for row in rows) >= limits['minimum_positive_queries_per_language']
                    and sum(not row[2] for row in rows) >= limits['minimum_negative_queries_per_language'],
                    'Independent positive or negative language coverage is incomplete.')
    choices = load_selections(raws['selection'], raws['selected'], selected[0], selected[1])
    require(choices is not None and all(choice is not None for choice in choices)
            and len(choices) >= limits['minimum_selected_edition_queries'],
            'The independent selected-edition scope is incomplete.')
    return {'works': len({value[0] for value in topic[2].values()}),
            'editions': len(topic[0]), 'topic_queries': len(topic[1]),
            'selected_edition_queries': len(choices)}


def assess(topic, selected, topic_report, selected_report, policy):
    """Arithmetic only. The caller must separately bind actual execution evidence."""
    limits = policy['independent_cohort']
    failures = []

    def bound(scope, name, actual, threshold, minimum=True):
        require(type(actual) in (int, float) and math.isfinite(actual),
                'Missing or invalid metric: ' + scope + '/' + name)
        failed = actual + 1e-12 < threshold if minimum else actual > threshold + 1e-12
        if failed:
            failures.append({'scope': scope, 'metric': name, 'actual': actual,
                             'minimum' if minimum else 'maximum': threshold})

    topic_mode = topic['modes']['semantic']
    require(set(topic_mode['by_language']) == set(limits['languages']),
            'Independent metric language coverage changed.')
    metric_names = ('work_recall_at_k', 'work_mrr_at_k', 'positive_first_row_relevant_work_rate')
    policy_names = ('work_recall_at_5_minimum', 'work_mrr_at_5_minimum', 'precision_at_1_minimum')
    for metric, threshold in zip(metric_names, policy_names):
        bound('topic/overall', metric, topic_mode['overall'][metric], limits[threshold])
        for language, row in topic_mode['by_language'].items():
            bound('topic/' + language, metric, row[metric], limits['per_language_' + threshold])
    bound('topic/overall', 'negative_false_positive_rate',
          topic_mode['overall']['negative_false_positive_rate'],
          limits['negative_false_positive_rate_maximum'], minimum=False)

    scoped = selected['modes']['semantic']['selected_edition']
    require(scoped['status'] == 'SCOPE_MATCH', 'Selected editions were not exercised.')
    selected_rows = selected['modes']['semantic']['cases']
    positives = [row for row in selected_rows if row['selected_edition'] is not None
                 and row['relevant_edition_count']]
    require(positives and all(row['relevant_edition_count'] == 1 for row in positives),
            'Selected positive cases must identify exactly one selected edition.')
    selected_recall = statistics.mean(row['displayed_relevant_editions'] for row in positives)
    bound('selected/positive', 'selected_edition_recall_at_5', selected_recall,
          limits['selected_edition_recall_at_5_minimum'])
    bound('selected', 'wrong_workspace_or_edition_results', scoped['scope_violations'],
          limits['wrong_workspace_or_edition_results_maximum'], minimum=False)
    # The frozen policy includes no-topic abstention in the selected scope too.
    # Apply its existing overall FPR limit; no per-language FPR gate is added.
    bound('selected/overall', 'negative_false_positive_rate',
          selected['modes']['semantic']['overall']['negative_false_positive_rate'],
          limits['negative_false_positive_rate_maximum'], minimum=False)
    source_checks = {}
    for scope, report in (('topic', topic_report), ('selected', selected_report)):
        rows = report['modes']['semantic']['cases']
        returned = sum(len(row['returned_document_ordinals']) for row in rows)
        verified = sum(row['source_verified_hits'] for row in rows)
        require(returned > 0 and verified <= returned, 'Original-source checks were not exercised.')
        rate = verified / returned
        bound(scope, 'source_identity_and_exact_quote_success_rate', rate,
              limits['source_identity_and_exact_quote_success_rate'])
        source_checks[scope] = {'returned_hits': returned, 'verified_hits': verified,
                                'reported_success_rate': rate}
        bound(scope, 'p95_search_milliseconds', report['modes']['semantic']['overall']['p95_ms'],
              limits['p95_search_milliseconds_maximum'], minimum=False)
    return {'failures': failures, 'selected_positive_queries': len(positives),
            'selected_edition_recall_at_5': selected_recall,
            'reported_source_checks': source_checks}


def bind_execution(reports, root, expected_source, *, require_selected_profile=False):
    require(type(expected_source) is str and re.fullmatch(r'[0-9a-f]{40}', expected_source),
            'An exact source commit is required.')
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    require(actual == expected_source, 'The execution checkout is not the expected source.')
    # These are the production and evaluation paths, not generated report files.
    subprocess.check_call(['git', 'diff', '--quiet', 'HEAD', '--', 'src', 'scripts',
                           'tests', 'packaging', '../.github/workflows'], cwd=root)
    source_tree = subprocess.check_output(['git', 'rev-parse', 'HEAD:carr-library/src'],
                                           cwd=root, text=True).strip()
    from carr_library.semantic import APPROVED_MANIFEST
    from carr_library.semantic_cache import model_identity
    harness = sha256((root / 'scripts/evaluate_retrieval.py').read_bytes()).hexdigest()
    required_modules = {'carr_library.application', 'carr_library.semantic',
                        'carr_library.semantic_cache', 'carr_library.search.thematic',
                        'carr_library.search.ranking', 'carr_library.search.semantic_windows',
                        'carr_library.search.semantic_coverage', 'carr_library.search.question_terms'}
    selected_profile = None
    if require_selected_profile:
        from carr_library.semantic import selected_admission_profile
        selected_profile = selected_admission_profile()
        required_modules.add('carr_library.search.pagination')
    identity = None
    for name, report in reports.items():
        require(report['k'] == 5 and report['semantic_status'] == 'EXECUTED'
                and report['executed_modes'] == ['thematic', 'semantic']
                and report.get('ranking', 'diverse') == 'diverse'
                and report['model'] == APPROVED_MANIFEST
                and report['model_identity'] == model_identity(APPROVED_MANIFEST)
                and report['harness_sha256'] == harness
                and report['source_evidence']['semantic']['status'] == 'PASS',
                'Receipt is not the actual ordinary source-search profile: ' + name)
        if require_selected_profile:
            require(same_execution_identity(report['runtime_profile'].get('selected_admission_profile'),
                                            selected_profile),
                    'Receipt does not bind the frozen explicit-edition admission profile: ' + name)
        hashes = report['module_sha256']
        require(required_modules <= hashes.keys() and len(hashes) <= 40,
                'Production module identities are incomplete.')
        for module, digest in hashes.items():
            require(type(module) is str and re.fullmatch(r'carr_library(?:\.[A-Za-z_][A-Za-z0-9_]*)+', module),
                    'Invalid production module identity.')
            path = root.joinpath('src', *module.split('.')).with_suffix('.py')
            require(sha256(path.read_bytes()).hexdigest() == digest,
                    'Receipt module does not match the execution checkout: ' + module)
        current = [report[key] for key in ('model', 'model_identity', 'harness_sha256',
                                           'module_sha256', 'versions', 'runtime_profile', 'executed_modes')]
        require(same_execution_identity(current, current)
                and (identity is None or same_execution_identity(identity, current)),
                'Receipt execution identities differ across old or independent cohorts.')
        identity = current
    proof_trees = {name: subprocess.check_output(['git', 'rev-parse', 'HEAD:' + path],
                                                 cwd=root, text=True).strip()
                   for name, path in (('scripts', 'carr-library/scripts'),
                                      ('tests', 'carr-library/tests'),
                                      ('packaging', 'carr-library/packaging'),
                                      ('workflows', '.github/workflows'))}
    return {'source_commit': actual, 'source_tree': source_tree, 'proof_trees': proof_trees,
            'harness_sha256': harness,
            'receipt_count': len(reports), 'identity': 'MATCH'}


def bind_native_isolation(before, after, cleanup):
    for record in (before, after):
        require(record.get('status') == 'PASS' and record.get('attempt_measurement') == 'NOT_MEASURED'
                and type(record.get('programs')) is list and len(record['programs']) == 2
                and all(type(value) is str and value.lower().endswith('.exe') for value in record['programs'])
                and len(set(record['programs'])) == 2
                and type(record.get('rules')) is list and len(record['rules']) == 2
                and all(type(value) is str and re.fullmatch(r'RES11-minilm-job-[0-9a-f]{32}-[01]', value)
                        for value in record['rules'])
                and len(set(record['rules'])) == 2, 'Native outbound-isolation receipt is incomplete.')
    require(set(before['programs']) == set(after['programs']) and set(before['rules']) == set(after['rules'])
            and cleanup.get('status') == 'PASS', 'Native isolation changed or owned cleanup failed.')
    return {'policy_before_and_after': 'PASS', 'owned_cleanup': 'PASS',
            'network_attempt_measurement': 'NOT_MEASURED',
            'scope': 'process-scoped native outbound rules for actual Python/ONNX execution'}


def read(path, maximum):
    with path.open('rb') as stream:
        raw = stream.read(maximum + 1)
    require(0 < len(raw) <= maximum, 'Qualification input size outside bound.')
    return raw


def cohort_plan(generation, regression_only=False):
    """The first exposed cohort remains mandatory after a runtime change."""
    require(generation in ('v1', 'v2') and type(regression_only) is bool,
            'Unsupported cohort qualification phase.')
    require(not regression_only or generation == 'v2',
            'A regression-only gate requires a later independent generation.')
    if generation == 'v1':
        return [('independent', 'independent', COHORTS)]
    plan = [('exposed-v1', 'regression', COHORTS)]
    if not regression_only:
        plan.append(('independent-v2', 'independent', COHORTS_V2))
    return plan


def combine_decisions(cohorts, legacy, *, generation, regression_only):
    """No new success can erase a failed exposed-cohort regression."""
    expected = {name for name, _, _ in cohort_plan(generation, regression_only)}
    require(set(cohorts) == expected, 'A required cohort decision is missing or substituted.')
    failures = []
    for name, result in cohorts.items():
        require(type(result) is dict and type(result.get('failures')) is list,
                'Invalid cohort decision.')
        for failure in result['failures']:
            require(type(failure) is dict and type(failure.get('scope')) is str,
                    'Invalid cohort failure.')
            failures.append(dict(failure, scope=(name + '/' if generation == 'v2' else '') + failure['scope']))
    require(legacy.get('status') in ('PASS', 'FAIL'), 'Missing legacy regression decision.')
    if legacy['status'] != 'PASS':
        failures.append({'scope': 'legacy', 'metric': 'legacy_topic_gate', 'actual': 'FAIL'})
    return {'status': 'FAIL' if failures else (REGRESSION_PASS if regression_only else AUTOMATIC_PASS),
            'failures': failures,
            'independent_cohort': 'NOT_RUN' if regression_only else 'EXECUTED_PENDING_REVIEW'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reports', required=True, type=Path)
    parser.add_argument('--expected-source', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--cohort-generation', choices=('v1', 'v2'), default='v1')
    parser.add_argument('--regression-only', action='store_true',
                        help='Gate the exposed v1 regression before executing untouched v2; never accepts D12-B.')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    fixtures = root / 'tests/search/fixtures'
    policy = load_policy(read(fixtures / 'plan6_acceptance_policy_v1.json', 1024 * 1024))
    plan = cohort_plan(args.cohort_generation, args.regression_only)
    cohorts = {}
    for name, role, registry in plan:
        raws = {key: read(fixtures / spec[0], 1024 * 1024) for key, spec in registry.items()}
        cohorts[name] = {'role': role, 'raws': raws,
                         'layout': verify_cohorts(raws, policy, expected_cohorts=registry),
                         'sha256': {key: spec[1] for key, spec in registry.items()}}
    dual = read(fixtures / 'res11_uk_morphology_revision_holdout_20261205.json', 1024 * 1024)
    legacy_raws = {
        'gold': read(fixtures / 'res11_retrieval_gold_v1.json', 1024 * 1024),
        'holdout-topic': project(dual, 'topic')[0], 'holdout-answer': project(dual, 'answer')[0],
        'frozen-topic': read(fixtures / 'retrieval_edition_unseen_topic_uk_en_sk.json', 1024 * 1024),
        'frozen-answer': read(fixtures / 'retrieval_edition_unseen_answer_uk_en_sk.json', 1024 * 1024),
    }
    report_names = list(ALL_AXES) + [name + '-' + scope for name, _, _ in plan
                                   for scope in ('topic', 'selected')]
    report_bytes = {axis: read(args.reports / ('retrieval-' + axis + '.json'), 4 * 1024 * 1024)
                    for axis in report_names}
    # The composition exercises both public ranking choices. These aliases are
    # explicit byte copies of the ordinary default, never a fallback to whichever
    # ranking happened to pass or a second model execution.
    for axis in ALL_AXES:
        require(report_bytes[axis] == read(args.reports / ('retrieval-' + axis + '-diverse.json'),
                                           4 * 1024 * 1024),
                'The ordinary default receipt alias differs from its diverse execution.')
    reports = {axis: json.loads(raw, object_pairs_hook=unique_object) for axis, raw in report_bytes.items()}
    reference = load_reference(read(fixtures / 'res11_qualified_3606_reference.json', 1024 * 1024))
    from carr_library.semantic import DEFAULT_QUERY_SIMILARITY
    legacy = validate_reports(legacy_raws, {axis: reports[axis] for axis in ALL_AXES},
                              reference, query_floor=DEFAULT_QUERY_SIMILARITY)
    qualities, decisions = {}, {}
    for name, cohort in cohorts.items():
        independent_raws = cohort['raws']
        qualities[name] = {}
        for scope in ('topic', 'selected'):
            sidecar = independent_raws['selection'] if scope == 'selected' else None
            report = reports[name + '-' + scope]
            verify(independent_raws[scope], report, selection_raw=sidecar)
            qualities[name][scope] = audit(independent_raws[scope], report, label_intent='topic', selection_raw=sidecar)
        decisions[name] = assess(qualities[name]['topic'], qualities[name]['selected'],
                                  reports[name + '-topic'], reports[name + '-selected'], policy)
    execution = bind_execution(reports, root, args.expected_source,
                               require_selected_profile=args.cohort_generation == 'v2')
    isolation = ({'status': 'PENDING_POST_EXECUTION_REVIEW'} if args.regression_only else
        bind_native_isolation(*(json.loads(read(args.reports / name, 65536), object_pairs_hook=unique_object)
                                for name in ('firewall-before.json', 'firewall-after.json', 'firewall-cleanup.json'))))
    combined = combine_decisions(decisions, legacy, generation=args.cohort_generation,
                                 regression_only=args.regression_only)
    # Preserve the original v1 output shape.  V2 explicitly separates exposed
    # regression from independent evidence; neither replaces the other.
    old_shape = args.cohort_generation == 'v1'
    decision = dict(decisions['independent'], failures=combined['failures']) if old_shape else combined
    result = {'schema': 'carr-independent-retrieval-qualification/1',
              'status': combined['status'],
              'policy_id': policy['policy_id'], 'policy_sha256': POLICY_SHA256,
              'frozen_cohort_sha256': (cohorts['independent']['sha256'] if old_shape else
                                       {name: cohort['sha256'] for name, cohort in cohorts.items()}),
              'report_sha256': {axis: sha256(raw).hexdigest() for axis, raw in report_bytes.items()},
              'source_execution': execution, 'native_isolation': isolation,
              'cohort_layout': (cohorts['independent']['layout'] if old_shape else
                                {name: cohort['layout'] for name, cohort in cohorts.items()}),
              'decision': decision, 'independent': qualities['independent'] if old_shape else qualities,
              'legacy_gate': legacy,
              'legacy_displayed_quality': {axis: audit(legacy_raws[axis], reports[axis],
                        label_intent='answer-evidence' if axis.endswith('-answer') else 'topic')
                        for axis in ALL_AXES},
              'independent_execution_review': 'PENDING', 'd12_b_acceptance': 'NOT_DECIDED',
              'factual_answer_support': 'NOT_ASSESSED'}
    if not old_shape:
        result.update(schema='carr-independent-retrieval-qualification/2',
                      cohort_roles={name: cohort['role'] for name, cohort in cohorts.items()},
                      cohort_decisions=decisions, independent_cohort=combined['independent_cohort'])
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, allow_nan=False, sort_keys=True)
        stream.write('\n')
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, sort_keys=True))
    raise SystemExit(2 if decision['failures'] else 0)


if __name__ == '__main__':
    main()
