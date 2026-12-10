"""Apply the frozen Plan 6 policy to actual ordinary-profile retrieval receipts.

This program cannot run a model, tune a threshold or change a cohort. It binds
thirteen receipts and the fixed P3 replay to the current source, exact model/profile and native isolation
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
EXPOSED_V2_COHORTS = {
    'topic': ('plan6_independent_v2_topic.json',
              'bffd5d9c573506df5c22ca71244c4434d62d488825858d62b3d1a91cded2ef88'),
    'selected': ('plan6_independent_v2_selected.json',
                 '8ce2824118617ff9ee18927deb636887b3a14467c3d959154e8d4c084c2d6182'),
    'selection': ('plan6_independent_v2_selected_selections.json',
                  'e284a54677b8c26ce4b99d775d7cc59b740521353e8bfa44034252bb3d47ca24'),
}
EXPOSED_V3_COHORTS = {
    'topic': ('plan6_regression_v3_topic_format2.json',
              '76e2d02780f64704d1bf6bb8ce8cc58dfcd3e5b73b62bfe67eb312bb7fa4b9d3'),
    'selected': ('plan6_regression_v3_selected_format2.json',
                 'b47bcccab2657a9b12c453fe9c3c67176c9e95381628a59ec3fbe5efabf0b752'),
    'selection': ('plan6_regression_v3_selected_selections_format2.json',
                  '562eff41ef92a20664e5c04db581cd52b88886d2906d31341c04ad23b41e8749'),
}
# Original v3 inputs remain exposed even though their overlong queries could
# not reach a ranker. Neither those bytes nor format2 may become the fresh v4.
EXPOSED_V3_ORIGINAL_SHA256 = {
    'topic': '8e319736ccdaf41cbc551d9eac50521f02c0a17b5ab0caa044f777c67c409511',
    'selected': 'ae3b9a28adda52da7153513852718256384816c1ca2c3823161daad74123785f',
    'selection': '9510f877a5a24400dd10db5cf4a8b427fa15c4dcb87c36f37415bf73e5779be7',
}
FRESH_REGISTRY_NAME = 'plan6_independent_v4_registry.json'
FRESH_RUNTIME_SOURCE = '0008533919067a984fab93e3b64283f90f40ca77'
FRESH_FILES = {
    'topic': 'plan6_independent_v4_topic.json',
    'selected': 'plan6_independent_v4_selected.json',
    'selection': 'plan6_independent_v4_selected_selections.json',
}
COHORT_REPORT_AXES = tuple(role + '-' + scope
    for role in ('regression', 'regression-v2', 'regression-v3', 'independent')
    for scope in ('topic', 'selected'))
REQUIRED_REPORT_AXES = (*ALL_AXES, *COHORT_REPORT_AXES)
AUTOMATIC_PASS = 'AUTOMATIC_CRITERIA_PASS_PENDING_INDEPENDENT_EXECUTION_REVIEW'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_policy(raw):
    require(type(raw) is bytes and sha256(raw).hexdigest() == POLICY_SHA256,
            'The pre-inference policy bytes or thresholds changed.')
    return json.loads(raw, object_pairs_hook=unique_object)


def load_fresh_cohorts(raw):
    """Read the committed author-frozen v4 identities, without reading its facts."""
    require(type(FRESH_RUNTIME_SOURCE) is str
            and re.fullmatch(r'[0-9a-f]{40}', FRESH_RUNTIME_SOURCE)
            and FRESH_RUNTIME_SOURCE != '0' * 40,
            'The public runtime freeze is still pending or invalid.')
    require(type(raw) is bytes and 0 < len(raw) <= 65536, 'Invalid fresh cohort registry size.')
    record = json.loads(raw, object_pairs_hook=unique_object)
    require(type(record) is dict and set(record) == {'schema', 'runtime_freeze_source', 'cohorts'}
            and record['schema'] == 'carr-independent-retrieval-cohort-freeze/1'
            and record['runtime_freeze_source'] == FRESH_RUNTIME_SOURCE,
            'The fresh registry does not bind the frozen P3 representation.')
    entries = record['cohorts']
    require(type(entries) is dict and set(entries) == set(FRESH_FILES),
            'The fresh topic/selected/selection registry is incomplete.')
    exposed_hashes = {digest for cohort in (COHORTS, EXPOSED_V2_COHORTS, EXPOSED_V3_COHORTS)
                      for _, digest in cohort.values()}
    exposed_hashes.update(EXPOSED_V3_ORIGINAL_SHA256.values())
    result = {}
    for key, name in FRESH_FILES.items():
        value = entries[key]
        require(type(value) is dict and set(value) == {'file', 'sha256'}
                and value['file'] == name and type(value['sha256']) is str
                and re.fullmatch(r'[0-9a-f]{64}', value['sha256'])
                and value['sha256'] != '0' * 64 and value['sha256'] not in exposed_hashes,
                'Invalid or reused fresh cohort identity: ' + key)
        result[key] = (name, value['sha256'])
    require(len({value[1] for value in result.values()}) == 3,
            'Distinct fresh scope files require distinct identities.')
    return result


def bind_fresh_source_inputs(registry_raw, cohort_raws, root, expected_source, *,
                             registry_name=FRESH_REGISTRY_NAME, files=FRESH_FILES):
    """Require the registry and its inputs to be exact committed source bytes."""
    require(type(expected_source) is str and re.fullmatch(r'[0-9a-f]{40}', expected_source),
            'An exact fresh-cohort source commit is required.')
    require(set(cohort_raws) == set(files), 'Fresh source inputs are incomplete.')
    require(len(set(files.values())) == len(files) and registry_name not in files.values(),
            'Committed registry and cohort input names must be distinct.')
    inputs = {registry_name: registry_raw, **{files[key]: raw for key, raw in cohort_raws.items()}}
    for name, raw in inputs.items():
        require(type(name) is str and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*\.json', name),
                'Invalid committed cohort input name.')
        path = 'carr-library/tests/search/fixtures/' + name
        try:
            committed = subprocess.check_output(
                ['git', 'cat-file', 'blob', expected_source + ':' + path],
                cwd=root, stderr=subprocess.PIPE)
        except subprocess.CalledProcessError as exc:
            raise ValueError('Fresh input is not committed at the expected source: ' + name) from exc
        require(type(raw) is bytes and raw == committed,
                'Fresh input differs from its committed source: ' + name)
    return {name: sha256(raw).hexdigest() for name, raw in inputs.items()}


def verify_cohorts(raws, policy, *, cohorts=COHORTS):
    require(set(raws) == set(cohorts), 'Both independent cohorts and the selection sidecar are required.')
    for key, (_, digest) in cohorts.items():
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


def verify_product_query_admission(raws, *, with_concepts=False):
    """Fail before inference on the exact production thematic-query contract.

    Keep historical qualification arithmetic independent of this preflight.
    Invalid fixtures are not shortened, reclassified or silently skipped.
    """
    from carr_library.search import thematic

    counts, concepts, failures = {}, {}, []
    for scope in ('topic', 'selected'):
        _, queries, _ = load_gold(raws[scope], with_works=True)
        counts[scope] = len(queries)
        concepts[scope] = []
        for ordinal, (_, query, _) in enumerate(queries, 1):
            try:
                groups = thematic._groups(query)
                if not groups:
                    raise ValueError('Gold query must contain a production search concept.')
                concepts[scope].append(len(groups))
            except ValueError as exc:
                failures.append(f'{scope}/{ordinal}: {exc}')
    if failures:
        raise ValueError('Production query admission failed: ' + '; '.join(failures))
    return (counts, concepts) if with_concepts else counts


def preflight_query_admission(raws):
    """Apply the received production parser preflight to all eight scopes.

    The #3731 helper retains its public counts-only result by default. This
    wrapper requests concept-count detail without parsing a query twice and
    aggregates every bad scope before model acquisition. Inputs stay exact.
    """
    require(type(raws) is dict and set(raws) == set(COHORT_REPORT_AXES),
            'All eight cohort scopes are required for admission preflight.')
    scopes, failures = {}, []
    for role in ('regression', 'regression-v2', 'regression-v3', 'independent'):
        pair = {scope: raws[role + '-' + scope] for scope in ('topic', 'selected')}
        try:
            counts, concepts = verify_product_query_admission(pair, with_concepts=True)
        except ValueError as exc:
            message = str(exc)
            for scope in ('topic', 'selected'):
                message = message.replace(scope + '/', role + '-' + scope + '/query-')
            failures.append(message)
            continue
        for scope in ('topic', 'selected'):
            scopes[role + '-' + scope] = {'fixture_sha256': sha256(pair[scope]).hexdigest(),
                'query_count': counts[scope], 'concept_counts': concepts[scope]}
    if failures:
        raise ValueError('Cohort query admission failed: ' + '; '.join(failures))
    return {'schema': 'carr-retrieval-query-admission-preflight/1',
            'status': 'PASS', 'parser': 'carr_library.search.thematic._groups',
            'model_execution': 'NOT_EXECUTED', 'scopes': scopes,
            'total_queries': sum(row['query_count'] for row in scopes.values())}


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


def combine_decisions(fresh, *, regressions):
    """Retain each exposed cohort failure even when a fresh cohort passes."""
    combined = dict(fresh, failures=list(fresh['failures']))
    for role, decision in regressions.items():
        combined['failures'].extend({**failure, 'scope': role + '/' + failure['scope']}
                                   for failure in decision['failures'])
    return combined


def bind_execution(reports, root, expected_source):
    require(type(expected_source) is str and re.fullmatch(r'[0-9a-f]{40}', expected_source),
            'An exact source commit is required.')
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    require(actual == expected_source, 'The execution checkout is not the expected source.')
    # These are the production and evaluation paths, not generated report files.
    subprocess.check_call(['git', 'diff', '--quiet', 'HEAD', '--', 'src', 'scripts',
                           'tests', 'packaging', '../.github/workflows'], cwd=root)
    source_tree = subprocess.check_output(['git', 'rev-parse', 'HEAD:carr-library/src'],
                                           cwd=root, text=True).strip()
    from carr_library.semantic import APPROVED_MANIFEST, admission_policy_catalog
    from carr_library.semantic_cache import model_identity
    harness = sha256((root / 'scripts/evaluate_retrieval.py').read_bytes()).hexdigest()
    required_modules = {'carr_library.application', 'carr_library.semantic',
                        'carr_library.semantic_cache', 'carr_library.search.thematic',
                        'carr_library.search.ranking', 'carr_library.search.semantic_windows',
                        'carr_library.search.semantic_coverage', 'carr_library.search.question_terms'}
    identity = None
    for name, report in reports.items():
        require(report['k'] == 5 and report['semantic_status'] == 'EXECUTED'
                and report['executed_modes'] == ['thematic', 'semantic']
                and report.get('ranking', 'diverse') == 'diverse'
                and report['model'] == APPROVED_MANIFEST
                and report['model_identity'] == model_identity(APPROVED_MANIFEST)
                and report['harness_sha256'] == harness
                and same_execution_identity(report['runtime_profile'].get('admission_policy_catalog'),
                                            admission_policy_catalog())
                and report['source_evidence']['semantic']['status'] == 'PASS',
                'Receipt is not the actual ordinary source-search profile: ' + name)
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


def bind_product_replay(report, root, expected_source, *, successor_protocol=None):
    """Recompute all384 ordinary replay outcomes; no model or threshold search."""
    import replay_selected_query_development as replay
    from carr_library.semantic import APPROVED_MANIFEST, admission_policy_catalog
    from carr_library.semantic_cache import model_identity
    base = root / replay.P3_BASE.relative_to(replay.ROOT)
    fixture = root / 'tests/search/fixtures/res11_threshold_calibration_uk_en_sk.json'
    predictions, selection, protocol = (base / name for name in
        ('predictions.json', 'selection.json', 'protocol-before-selection.json'))
    projected, frozen, policies = replay.frozen_inputs(fixture.read_bytes(), predictions.read_bytes(),
                                                      selection.read_bytes(), protocol.read_bytes())
    input_paths = (fixture, predictions, selection, protocol)
    schema, status = 'res11-selected-product-replay/2', 'MATCH'
    if successor_protocol is not None:
        import retrieval_successor_protocol as successor
        runtime_binding = successor.bind_runtime(root, expected_source, successor_protocol)
        input_paths += (root / successor.PROTOCOL_PATH, root / successor_protocol['independent_label_review']['file'])
        schema, status = 'res11-selected-product-comparison/1', successor.COMPARISON_COMPLETE
        require(type(report) is dict
                and report.get('successor_protocol_sha256') == successor.PROTOCOL_SHA256
                and same_execution_identity(report.get('runtime_freeze_binding'), runtime_binding)
                and 'error' not in report and 'model_after_error' not in report,
                'Successor comparison does not bind its frozen runtime or retained failure.')
    expected_inventory = replay.source_inventory(input_paths)
    require(type(report) is dict and report.get('schema') == schema
            and report.get('status') == status and report.get('source_commit') == expected_source
            and report.get('master_fixture_sha256') == replay.development.FIXTURE_SHA256
            and report.get('prediction_sha256') == replay.PREDICTION_SHA256
            and report.get('selection_sha256') == replay.SELECTION_SHA256
            and report.get('protocol_sha256') == replay.PROTOCOL_SHA256
            and report.get('canonical_source_commit') == replay.CANONICAL_SOURCE
            and report.get('model_manifest') == APPROVED_MANIFEST
            and report.get('model_identity') == model_identity(APPROVED_MANIFEST)
            and report.get('model_after_verified') is True
            and report.get('source_unchanged') is True
            and report.get('automatic_retry') is False
            and type(report.get('model_instances')) is int and report['model_instances'] == 1
            and type(report.get('rank_observers')) is int and report['rank_observers'] == 0
            and type(report.get('extra_rank_calls')) is int and report['extra_rank_calls'] == 0
            and report.get('diagnostic_overrides') is False
            and report.get('total_deadline_exceeded') is False
            and type(report.get('elapsed_seconds')) in (int, float)
            and math.isfinite(report['elapsed_seconds']) and 0 <= report['elapsed_seconds'] < replay.TOTAL_SECONDS
            and same_execution_identity(report.get('admission_policy_catalog'), policies)
            and same_execution_identity(report.get('source_sha256'), expected_inventory)
            and same_execution_identity(report.get('source_after_sha256'), expected_inventory),
            'Ordinary selected replay execution identity is incomplete or changed.')
    rows = report.get('scopes')
    require(type(rows) is list and len(rows) == 384, 'Ordinary replay does not contain all384 scopes.')
    for row, expected, prediction in zip(rows, projected['scopes'], frozen['cases']):
        require(type(row) is dict and all(same_execution_identity(row.get(k), v)
                for k, v in expected.items()) and row.get('status') == 'COMPLETE',
                'Ordinary replay scope/projection identity changed.')
        returned = row.get('returned_document_ids')
        require(type(returned) is list and len(returned) <= 100
                and all(value == expected['document_id'] for value in returned)
                and type(row.get('source_verified_hits')) is int and row['source_verified_hits'] == len(returned)
                and type(row.get('admitted')) is bool and row['admitted'] is bool(returned)
                and type(row.get('predicted_admission')) is bool
                and row['predicted_admission'] is prediction['admitted']
                and row.get('selected_profile_identity') == policies['selected_edition']['identity']
                and row.get('edition_id') == sha256(('res11-gold-edition\0' + expected['document_id']).encode()).hexdigest()[:32]
                and type(row.get('revision_id')) is str and bool(row['revision_id'])
                and type(row.get('search_milliseconds')) in (int, float)
                and math.isfinite(row['search_milliseconds']) and row['search_milliseconds'] >= 0,
                'Ordinary replay result/source/profile evidence is inconsistent.')
    summary = replay.decision_summary(rows)
    require(same_execution_identity(report.get('decision'), summary)
            and summary['complete_scopes'] == 384,
            'Actual ordinary summary differs from its complete retained decisions.')
    if successor_protocol is not None:
        comparison = successor.historical_comparison(rows)
        require(same_execution_identity(report.get('historical_comparison'), comparison),
                'The successor historical comparison conceals or changes a decision.')
        return {'status': successor.COMPARISON_COMPLETE,
                'scope': 'EXPOSED_DEVELOPMENT_COMPARISON_NOT_QUALITY',
                'decision': summary, 'historical_comparison': comparison,
                'runtime_freeze_binding': runtime_binding,
                'admission_policy_catalog': admission_policy_catalog()}
    require(not summary['prediction_mismatches'],
            'Actual ordinary results disagree with the fixed development prediction.')
    return {'status': 'MATCH', 'scope': 'DEVELOPMENT_REPLAY_NOT_INDEPENDENT_QUALITY',
            'decision': summary, 'admission_policy_catalog': admission_policy_catalog()}


def read(path, maximum):
    with path.open('rb') as stream:
        raw = stream.read(maximum + 1)
    require(0 < len(raw) <= maximum, 'Qualification input size outside bound.')
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reports', required=True, type=Path)
    parser.add_argument('--expected-source', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--successor-protocol', type=Path,
                        help='Explicit exposed-regression successor; cannot establish independent acceptance.')
    parser.add_argument('--independent-registry', type=Path,
                        help='Author-frozen new cohort for the explicit successor; all old gates remain required.')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    require(args.independent_registry is None or args.successor_protocol is not None,
            'An independent successor registry requires its explicit frozen protocol.')
    successor_protocol = None
    if args.successor_protocol is not None:
        import retrieval_successor_protocol as successor
        successor_protocol = successor.canonical_protocol(root, args.successor_protocol)
        successor.bind_runtime(root, args.expected_source, successor_protocol)
    fixtures = root / 'tests/search/fixtures'
    policy = load_policy(read(fixtures / 'plan6_acceptance_policy_v1.json', 1024 * 1024))
    fresh_registry_raw = read(fixtures / FRESH_REGISTRY_NAME, 65536)
    fresh_cohorts = load_fresh_cohorts(fresh_registry_raw)
    independent_raws = {key: read(fixtures / spec[0], 1024 * 1024) for key, spec in fresh_cohorts.items()}
    fresh_source_inputs = bind_fresh_source_inputs(fresh_registry_raw, independent_raws,
                                                   root, args.expected_source)
    regression_raws = {key: read(fixtures / spec[0], 1024 * 1024) for key, spec in COHORTS.items()}
    regression_v2_raws = {key: read(fixtures / spec[0], 1024 * 1024)
                          for key, spec in EXPOSED_V2_COHORTS.items()}
    regression_v3_raws = {key: read(fixtures / spec[0], 1024 * 1024)
                          for key, spec in EXPOSED_V3_COHORTS.items()}
    layout = verify_cohorts(independent_raws, policy, cohorts=fresh_cohorts)
    regression_layout = verify_cohorts(regression_raws, policy)
    regression_v2_layout = verify_cohorts(regression_v2_raws, policy, cohorts=EXPOSED_V2_COHORTS)
    regression_v3_layout = verify_cohorts(regression_v3_raws, policy, cohorts=EXPOSED_V3_COHORTS)
    cohort_raws = {'regression': regression_raws, 'regression-v2': regression_v2_raws,
                   'regression-v3': regression_v3_raws, 'independent': independent_raws}
    admission = preflight_query_admission({role + '-' + scope: raws[scope]
        for role, raws in cohort_raws.items() for scope in ('topic', 'selected')})
    new_cohorts = None
    if args.independent_registry is not None:
        exposed_hashes = {digest for cohort in (COHORTS, EXPOSED_V2_COHORTS, EXPOSED_V3_COHORTS, fresh_cohorts)
                          for _, digest in cohort.values()} | set(EXPOSED_V3_ORIGINAL_SHA256.values())
        new_registry_raw, new_cohorts = successor.canonical_independent_registry(
            root, args.independent_registry, successor_protocol, exposed_hashes)
        new_raws = {key: read(fixtures / spec[0], 1024 * 1024) for key, spec in new_cohorts.items()}
        new_layout = verify_cohorts(new_raws, policy, cohorts=new_cohorts)
        new_source_inputs = bind_fresh_source_inputs(new_registry_raw, new_raws, root, args.expected_source,
            registry_name=args.independent_registry.name, files={key: spec[0] for key, spec in new_cohorts.items()})
        admission = successor.extend_query_preflight(admission, new_raws)
        cohort_raws[successor.INDEPENDENT_ROLE] = new_raws
    dual = read(fixtures / 'res11_uk_morphology_revision_holdout_20261205.json', 1024 * 1024)
    legacy_raws = {
        'gold': read(fixtures / 'res11_retrieval_gold_v1.json', 1024 * 1024),
        'holdout-topic': project(dual, 'topic')[0], 'holdout-answer': project(dual, 'answer')[0],
        'frozen-topic': read(fixtures / 'retrieval_edition_unseen_topic_uk_en_sk.json', 1024 * 1024),
        'frozen-answer': read(fixtures / 'retrieval_edition_unseen_answer_uk_en_sk.json', 1024 * 1024),
    }
    required_axes = REQUIRED_REPORT_AXES + (successor.EXTRA_REPORT_AXES if new_cohorts is not None else ())
    report_bytes = {axis: read(args.reports / ('retrieval-' + axis + '.json'), 4 * 1024 * 1024)
                    for axis in required_axes}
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
    qualities = {}
    for role, raws in cohort_raws.items():
        qualities[role] = {}
        for scope in ('topic', 'selected'):
            sidecar = raws['selection'] if scope == 'selected' else None
            report = reports[role + '-' + scope]
            verify(raws[scope], report, selection_raw=sidecar)
            qualities[role][scope] = audit(raws[scope], report, label_intent='topic', selection_raw=sidecar)
    execution = bind_execution(reports, root, args.expected_source)
    isolation = bind_native_isolation(*(json.loads(read(args.reports / name, 65536), object_pairs_hook=unique_object)
                                       for name in ('firewall-before.json', 'firewall-after.json', 'firewall-cleanup.json')))
    independent_decision = assess(qualities['independent']['topic'], qualities['independent']['selected'],
                                  reports['independent-topic'], reports['independent-selected'], policy)
    regression_decision = assess(qualities['regression']['topic'], qualities['regression']['selected'],
                                 reports['regression-topic'], reports['regression-selected'], policy)
    regression_v2_decision = assess(qualities['regression-v2']['topic'], qualities['regression-v2']['selected'],
                                    reports['regression-v2-topic'], reports['regression-v2-selected'], policy)
    regression_v3_decision = assess(qualities['regression-v3']['topic'], qualities['regression-v3']['selected'],
                                    reports['regression-v3-topic'], reports['regression-v3-selected'], policy)
    decision = combine_decisions(independent_decision,
        regressions={'regression': regression_decision, 'regression-v2': regression_v2_decision,
                     'regression-v3': regression_v3_decision})
    if successor_protocol is not None:
        # All four cohorts are exposed for this new representation. Preserve
        # every existing threshold/failure while naming the fourth scope honestly.
        new_decision = (assess(qualities[successor.INDEPENDENT_ROLE]['topic'],
            qualities[successor.INDEPENDENT_ROLE]['selected'],
            reports[successor.INDEPENDENT_ROLE + '-topic'], reports[successor.INDEPENDENT_ROLE + '-selected'], policy)
            if new_cohorts is not None else dict(independent_decision, failures=[]))
        decision = combine_decisions(new_decision,
            regressions={'regression': regression_decision, 'regression-v2': regression_v2_decision,
                         'regression-v3': regression_v3_decision, 'regression-v4': independent_decision})
    replay_raw = read(args.reports / 'selected-product-replay.json', 4 * 1024 * 1024)
    replay_options = {} if successor_protocol is None else {'successor_protocol': successor_protocol}
    product_replay = bind_product_replay(json.loads(replay_raw, object_pairs_hook=unique_object),
                                        root, args.expected_source, **replay_options)
    if legacy['status'] != 'PASS':
        decision['failures'].append({'scope': 'legacy', 'metric': 'legacy_topic_gate', 'actual': 'FAIL'})
    result = {'schema': 'carr-independent-retrieval-qualification/1',
              'status': 'FAIL' if decision['failures'] else AUTOMATIC_PASS,
              'policy_id': policy['policy_id'], 'policy_sha256': POLICY_SHA256,
              'frozen_cohort_sha256': {key: spec[1] for key, spec in fresh_cohorts.items()},
              'fresh_registry_sha256': sha256(fresh_registry_raw).hexdigest(),
              'fresh_runtime_freeze_source': FRESH_RUNTIME_SOURCE,
              'fresh_source_input_sha256': fresh_source_inputs,
              'exposed_regression_sha256': {key: spec[1] for key, spec in COHORTS.items()},
              'exposed_regression_v2_sha256': {key: spec[1] for key, spec in EXPOSED_V2_COHORTS.items()},
              'exposed_regression_v3_sha256': {key: spec[1] for key, spec in EXPOSED_V3_COHORTS.items()},
              'report_sha256': {axis: sha256(raw).hexdigest() for axis, raw in report_bytes.items()},
              'query_admission_preflight': admission,
              'source_execution': execution, 'native_isolation': isolation,
              'cohort_layout': layout, 'exposed_regression_layout': regression_layout,
              'exposed_regression_v2_layout': regression_v2_layout,
              'exposed_regression_v3_layout': regression_v3_layout,
              'decision': decision, 'independent': qualities['independent'],
              'exposed_regression': qualities['regression'], 'exposed_regression_decision': regression_decision,
              'exposed_regression_v2': qualities['regression-v2'],
              'exposed_regression_v2_decision': regression_v2_decision,
              'exposed_regression_v3': qualities['regression-v3'],
              'exposed_regression_v3_decision': regression_v3_decision,
              'selected_development_replay': product_replay,
              'selected_development_replay_sha256': sha256(replay_raw).hexdigest(),
              'legacy_gate': legacy,
              'legacy_displayed_quality': {axis: audit(legacy_raws[axis], reports[axis],
                        label_intent='answer-evidence' if axis.endswith('-answer') else 'topic')
                        for axis in ALL_AXES},
              'independent_execution_review': 'PENDING', 'd12_b_acceptance': 'NOT_DECIDED',
              'factual_answer_support': 'NOT_ASSESSED'}
    if successor_protocol is not None:
        result = successor.exposed_result(result, successor_protocol, independent_decision)
        if new_cohorts is not None:
            result.update(schema='carr-independent-retrieval-successor-qualification/1',
                status='FAIL' if decision['failures'] else AUTOMATIC_PASS,
                campaign_scope='ALL_FOUR_EXPOSED_REGRESSIONS_AND_AUTHOR_FROZEN_INDEPENDENT_V5',
                new_independent_cohort='EXECUTED_PENDING_INDEPENDENT_EXECUTION_REVIEW',
                independent_execution_review='PENDING',
                independent_v5=qualities[successor.INDEPENDENT_ROLE], independent_v5_decision=new_decision,
                independent_v5_layout=new_layout,
                independent_v5_registry_sha256=sha256(new_registry_raw).hexdigest(),
                independent_v5_source_input_sha256=new_source_inputs,
                independent_v5_cohort_sha256={key: spec[1] for key, spec in new_cohorts.items()})
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, allow_nan=False, sort_keys=True)
        stream.write('\n')
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, sort_keys=True))
    raise SystemExit(2 if decision['failures'] else 0)


if __name__ == '__main__':
    main()
