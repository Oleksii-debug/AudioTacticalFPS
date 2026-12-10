"""One frozen P8 DEVELOPMENT replay through ordinary LibraryApp search.

The P3 replay and all historical predictions remain unchanged. This driver
constructs the explicit frozen P8 class and performs one app.search per scope.
No rank/score/model observer, diagnostic override or additional rank call is
installed. The selected prediction vector comes from the original immutable
development selection; the driver does not recompute or select thresholds.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from hashlib import sha256
import importlib.metadata
import json
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from time import monotonic, perf_counter
from unittest.mock import patch

import evaluate_retrieval as evaluation
import observe_selected_query_development as development
import replay_selected_query_development as historical
from verify_retrieval_receipt import same_execution_identity as same

ROOT = Path(__file__).resolve().parents[1]
SELECTION_PATH = "docs/release-control/evidence/plan6-first-p8-development-20261210/firstf4e005/selection.json"
PROTOCOL_PATH = 'docs/acceptance/res11-p8-development-20261209/PROTOCOL.json'
INTEGRATION_PATH = 'docs/acceptance/res11-p8-runtime-20261210/INTEGRATION.json'
DEVELOPMENT_SOURCE = "f4e0052574ac093ae83183fc533265a815c8dcd2"
P4_SELECTION_PATH = ('docs/release-control/evidence/plan6-first-p4-development-20261209/'
                     'first029cf/selection.json')
P5_SELECTION_PATH = ('docs/release-control/evidence/plan6-first-p5-development-20261209/'
                     'first13ebb/selection.json')
P6_SELECTION_PATH = ('docs/release-control/evidence/plan6-first-p6-development-20261209/'
                     'first95f4/selection.json')
P7_SELECTION_PATH = ('docs/release-control/evidence/plan6-first-p7-development-20261209/'
                     'first94dc/selection.json')
CANDIDATE_CLASS = 'carr_library.semantic_p8_runtime.P8OfflineSemanticRanker'
SCOPE_SECONDS = 60.0
TOTAL_SECONDS = 1200.0
decision_summary = historical.decision_summary


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path, maximum=1024 * 1024):
    with path.open('rb') as stream:
        raw = stream.read(maximum + 1)
    require(0 < len(raw) <= maximum, 'P8 replay input exceeds its declared bound.')
    return raw


def input_paths(root=ROOT):
    p3 = root / historical.P3_BASE.relative_to(historical.ROOT)
    return {
        'fixture': root / development.FIXTURE.relative_to(development.ROOT),
        'p3_predictions': p3 / 'predictions.json',
        'p3_selection': p3 / 'selection.json',
        'p3_protocol': p3 / 'protocol-before-selection.json',
        'p4_selection': root / P4_SELECTION_PATH,
        'p5_selection': root / P5_SELECTION_PATH,
        'p6_selection': root / P6_SELECTION_PATH,
        'p7_selection': root / P7_SELECTION_PATH,
        'p8_selection': root / SELECTION_PATH,
        'p8_protocol': root / PROTOCOL_PATH,
        'integration': root / INTEGRATION_PATH,
    }


def comparison(rows, *, prior='p3'):
    require(prior in ('p3', 'p4', 'p5', 'p6', 'p7'), 'Unknown historical prediction generation.')
    if len(rows) != 384 or any(row.get('status') != 'COMPLETE' for row in rows):
        return None
    old = [row['old_' + prior + '_predicted_admission'] for row in rows]
    new = [row['admitted'] for row in rows]
    return {'old_admitted': sum(old), 'new_admitted': sum(new),
            'old_rejected': len(old) - sum(old), 'new_rejected': len(new) - sum(new),
            'changed_ordinals': [row['ordinal'] for row, a, b in zip(rows, old, new) if a != b]}


def frozen_inputs(raws):
    """Bind the immutable first P8 prediction vector; never select or run a model."""
    from carr_library.semantic_p8_runtime import (
        DEVELOPMENT_FEATURES_SHA256, DEVELOPMENT_SELECTION_SHA256,
        DEVELOPMENT_PROTOCOL_SHA256, PAIR_SCORE_CUTOFF, PAIR_SCORE_CUTOFF_HEX,
        DEVELOPMENT_CUTOFF_WITNESS_ORDINALS, DEVELOPMENT_SELECTED_COUNTS,
        DEVELOPMENT_NEGATIVE_SUBGROUPS, DEVELOPMENT_CUTOFF_INTERVAL,
        DEVELOPMENT_LOWER_WITNESS_ORDINALS, admission_policy_catalog)
    from carr_library.semantic_p5_runtime import DEVELOPMENT_SELECTION_SHA256 as P5_SELECTION_SHA256
    from carr_library.semantic_p6_runtime import DEVELOPMENT_SELECTION_SHA256 as P6_SELECTION_SHA256
    from carr_library.semantic_p7_runtime import DEVELOPMENT_SELECTION_SHA256 as P7_SELECTION_SHA256
    from carr_library.semantic_p4 import DEVELOPMENT_SELECTION_SHA256 as P4_SELECTION_SHA256
    from carr_library import semantic_p8 as joint, semantic_p8_registry as registry

    projected, old, _ = historical.frozen_inputs(
        raws['fixture'], raws['p3_predictions'], raws['p3_selection'], raws['p3_protocol'])
    require(sha256(raws['p8_selection']).hexdigest() == DEVELOPMENT_SELECTION_SHA256
            and sha256(raws['p8_protocol']).hexdigest() == DEVELOPMENT_PROTOCOL_SHA256
            and sha256(raws['p4_selection']).hexdigest() == P4_SELECTION_SHA256
            and sha256(raws['p5_selection']).hexdigest() == P5_SELECTION_SHA256
            and sha256(raws['p6_selection']).hexdigest() == P6_SELECTION_SHA256
            and sha256(raws['p7_selection']).hexdigest() == P7_SELECTION_SHA256,
            'P8 replay requires exact original development and historical bytes.')
    selection = json.loads(raws['p8_selection'], object_pairs_hook=evaluation.unique_object)
    previous_p4 = json.loads(raws['p4_selection'], object_pairs_hook=evaluation.unique_object)['selected']['predictions']
    previous_p5 = json.loads(raws['p5_selection'], object_pairs_hook=evaluation.unique_object)['predictions']
    previous_p6 = json.loads(raws['p6_selection'], object_pairs_hook=evaluation.unique_object)['predictions']
    previous_p7 = json.loads(raws['p7_selection'], object_pairs_hook=evaluation.unique_object)['predictions']
    policies = admission_policy_catalog()
    require(selection['schema'] == 'plan6-p8-development-selection/1'
            and selection['source_commit'] == DEVELOPMENT_SOURCE
            and selection['status'] == 'CANDIDATE_REQUIRES_ACTUAL_REPLAY'
            and selection['protocol_sha256'] == DEVELOPMENT_PROTOCOL_SHA256
            and selection['features_sha256'] == DEVELOPMENT_FEATURES_SHA256
            and selection['model_identity'] == registry.manifest_identity()
            and same(selection['candidate'], joint.descriptor())
            and selection['model_inference_performed_by_selector'] is False
            and selection['automatic_retry'] is False
            and selection['production_activation'] is False
            and selection['production_readiness'] == 'NOT_READY_FOR_PRODUCTION'
            and selection['quality_acceptance'] == 'NOT_ASSESSED'
            and same(selection['cutoff'], PAIR_SCORE_CUTOFF)
            and selection['cutoff_hex'] == PAIR_SCORE_CUTOFF_HEX
            and selection['cutoff_witness_ordinals'] == DEVELOPMENT_CUTOFF_WITNESS_ORDINALS
            and selection['lower_witness_ordinals'] == DEVELOPMENT_LOWER_WITNESS_ORDINALS
            and same(selection['interval'], DEVELOPMENT_CUTOFF_INTERVAL)
            and selection['interval']['strict_interior'] is True
            and selection['interval']['low'] < PAIR_SCORE_CUTOFF < selection['interval']['high']
            and selection['interval']['midpoint'] == PAIR_SCORE_CUTOFF
            and selection['interval']['midpoint_hex'] == PAIR_SCORE_CUTOFF_HEX
            and selection['selection_failure'] is None
            and selection['exact_mask_equality'] is True
            and selection['negative_labels_choose_numeric_midpoint'] is True
            and selection['exposed_scores_used'] is False and selection['epsilon'] is None,
            'P8 first development selection identity changed.')
    bits = selection['predictions']
    reference_raw, midpoint_raw = (selection['reference_raw_predictions'],
                                   selection['midpoint_raw_predictions'])
    require(type(reference_raw) is list and len(reference_raw) == 384
            and all(type(value) is bool for value in reference_raw)
            and type(midpoint_raw) is list and len(midpoint_raw) == 384
            and all(type(value) is bool for value in midpoint_raw)
            and reference_raw == midpoint_raw
            and type(selection['midpoint_predictions']) is list
            and all(type(value) is bool for value in selection['midpoint_predictions'])
            and selection['midpoint_predictions'] == bits,
            'P8 first midpoint must preserve every raw and product development prediction.')
    require(type(bits) is list and len(bits) == 384 and all(type(v) is bool for v in bits)
            and type(previous_p4) is list and len(previous_p4) == 384
            and all(type(v) is bool for v in previous_p4)
            and type(previous_p5) is list and len(previous_p5) == 384
            and all(type(v) is bool for v in previous_p5)
            and type(previous_p6) is list and len(previous_p6) == 384
            and all(type(v) is bool for v in previous_p6)
            and type(previous_p7) is list and len(previous_p7) == 384
            and all(type(v) is bool for v in previous_p7),
            'P8 selected and historical decisions require every original Boolean scope.')
    expected = [dict(scope, status='COMPLETE', admitted=bit, predicted_admission=bit,
                     old_p3_predicted_admission=previous['admitted'], old_p4_predicted_admission=p4,
                     old_p5_predicted_admission=p5, old_p6_predicted_admission=p6,
                     old_p7_predicted_admission=p7)
                for scope, bit, previous, p4, p5, p6, p7 in zip(projected['scopes'], bits,
                    old['cases'], previous_p4, previous_p5, previous_p6, previous_p7)]
    summary = decision_summary(expected)
    counts = {group: {key: value for key, value in values.items()
                      if key != 'negative_false_positive_rate'}
              for group, values in summary['counts'].items()}
    delta = comparison(expected)
    p4_delta, p5_delta = comparison(expected, prior='p4'), comparison(expected, prior='p5')
    p6_delta = comparison(expected, prior='p6')
    p7_delta = comparison(expected, prior='p7')
    admitted = sum(bits)
    require(same(selection['counts'], counts)
            and same(counts, DEVELOPMENT_SELECTED_COUNTS)
            and counts['overall']['positive'] == counts['overall']['retained_positive'] == 36
            and counts['overall']['negative'] == 348
            and counts['overall']['admitted_negative'] <= 53
            and all(counts[language]['retained_positive'] == 12 for language in ('uk', 'en', 'sk'))
            and same(selection['original_negative_queries'],
                     summary['query_negative_subgroups']['overall']['original-negative']['queries_with_any_admission'])
            and same(selection['wrong_edition_queries'],
                     summary['query_negative_subgroups']['overall']['wrong-edition']['queries_with_any_admission'])
            and same(selection['negative_by_subgroup'], DEVELOPMENT_NEGATIVE_SUBGROUPS)
            and selection['negative_by_subgroup'] == {
                group: summary['negative_subgroups'][group]['admitted_negative']
                for group in ('original-negative', 'wrong-edition')}
            and delta == {'old_admitted': 89, 'new_admitted': admitted, 'old_rejected': 295,
                          'new_rejected': 384 - admitted, 'changed_ordinals': selection['p3_difference_ordinals']}
            and p4_delta == {'old_admitted': 88, 'new_admitted': admitted, 'old_rejected': 296,
                             'new_rejected': 384 - admitted, 'changed_ordinals': selection['p4_difference_ordinals']}
            and p5_delta == {'old_admitted': 65, 'new_admitted': admitted, 'old_rejected': 319,
                             'new_rejected': 384 - admitted, 'changed_ordinals': selection['p5_difference_ordinals']}
            and p6_delta == {'old_admitted': 75, 'new_admitted': admitted, 'old_rejected': 309,
                             'new_rejected': 384 - admitted, 'changed_ordinals': selection['p6_difference_ordinals']}
            and p7_delta == {'old_admitted': 88, 'new_admitted': admitted, 'old_rejected': 296,
                             'new_rejected': 384 - admitted, 'changed_ordinals': selection['p7_difference_ordinals']}
            and selection['admitted'] == admitted and selection['rejected'] == 384 - admitted,
            'P8 selected decisions differ from the frozen first384 and P3/P4/P5/P6/P7 comparisons.')
    integration = json.loads(raws['integration'], object_pairs_hook=evaluation.unique_object)
    require(integration.get('schema') == 'res11-p8-runtime-integration-protocol/1'
            and integration.get('candidate_class') == CANDIDATE_CLASS
            and same(integration.get('admission_profiles'), policies)
            and integration.get('production_default_activation') is False
            and integration.get('selected_cutoff_hex') == PAIR_SCORE_CUTOFF_HEX
            and same(integration.get('development_cutoff_interval'), DEVELOPMENT_CUTOFF_INTERVAL),
            'P8 runtime integration declaration or profile identity changed.')
    return projected, expected, policies, delta


def source_inventory(root=ROOT):
    paths = set((root / 'src/carr_library').rglob('*.py'))
    paths.update(root / 'scripts' / name for name in (
        'replay_p8_selected_development.py', 'replay_p5_selected_development.py',
        'replay_selected_query_development.py',
        'observe_selected_query_development.py', 'evaluate_retrieval.py',
        'verify_retrieval_receipt.py'))
    paths.update(input_paths(root).values())
    return {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in sorted(paths)}


def preflight(expected_source):
    require(type(expected_source) is str and re.fullmatch(r'[0-9a-f]{40}', expected_source),
            'P8 replay requires an exact committed source.')
    paths = input_paths()
    raws = {name: read(path) for name, path in paths.items()}
    projected, expected, policies, delta = frozen_inputs(raws)
    inventory = source_inventory()
    historical.require_committed(inventory, expected_source)
    return {
        'schema': 'res11-p8-selected-preflight/1', 'status': 'PASS_PRE_MODEL',
        'source_commit': expected_source, 'source_sha256': inventory,
        'model_instances': 0, 'candidate_class': CANDIDATE_CLASS,
        'master_fixture_sha256': development.FIXTURE_SHA256,
        'input_sha256': {name: sha256(raw).hexdigest() for name, raw in raws.items()},
        'admission_policy_catalog': policies, 'expected_decision': decision_summary(expected),
        'expected_p3_comparison': delta,
        'expected_p4_comparison': comparison(expected, prior='p4'),
        'expected_p5_comparison': comparison(expected, prior='p5'),
        'expected_p6_comparison': comparison(expected, prior='p6'),
        'expected_p7_comparison': comparison(expected, prior='p7'),
        'expected_scopes': len(projected['scopes']),
        'quality_acceptance': 'NOT_ASSESSED', 'production_activation': False,
    }


def bind_completed_replay(report, root, expected_source):
    """Recompute all actual ordinary decisions without any model access."""
    from carr_library.semantic import APPROVED_MANIFEST
    from carr_library.semantic_cache import model_identity
    from verify_retrieval_receipt import verify_p8_resources
    from carr_library.semantic_p8_runtime import (
        DEVELOPMENT_FEATURES_SHA256, DEVELOPMENT_SELECTION_SHA256, DEVELOPMENT_PROTOCOL_SHA256)

    raws = {name: read(path) for name, path in input_paths(root).items()}
    projected, expected, policies, delta = frozen_inputs(raws)
    inventory = source_inventory(root)
    require(type(report) is dict and report.get('schema') == 'res11-p8-selected-product-replay/1'
            and report.get('status') in ('MATCH', 'FAIL') and report.get('source_commit') == expected_source
            and report.get('candidate_class') == CANDIDATE_CLASS
            and report.get('admission_generation') == 'p8'
            and report.get('master_fixture_sha256') == development.FIXTURE_SHA256
            and report.get('selection_sha256') == DEVELOPMENT_SELECTION_SHA256
            and report.get('features_sha256') == DEVELOPMENT_FEATURES_SHA256
            and report.get('protocol_sha256') == DEVELOPMENT_PROTOCOL_SHA256
            and report.get('p3_prediction_sha256') == historical.PREDICTION_SHA256
            and report.get('model') == APPROVED_MANIFEST
            and report.get('model_identity') == model_identity(APPROVED_MANIFEST)
            and report.get('model_after_verified') is True
            and report.get('source_unchanged') is True
            and report.get('automatic_retry') is False
            and report.get('quality_acceptance') == 'NOT_ASSESSED'
            and report.get('production_activation') is False
            and report.get('python_socket_policy') == 'BLOCKED'
            and report.get('native_egress') == 'NOT_MEASURED'
            and type(report.get('model_instances')) is int and report['model_instances'] == 2
            and report.get('model_initialization_state') == 'COMPLETE_TWO_RESOURCES'
            and type(report.get('ranker_instances')) is int and report['ranker_instances'] == 1
            and type(report.get('ranker_constructor_attempts')) is int and report['ranker_constructor_attempts'] == 1
            and report.get('pair_runtime_released') is True
            and type(report.get('rank_observers')) is int and report['rank_observers'] == 0
            and type(report.get('score_observers')) is int and report['score_observers'] == 0
            and type(report.get('extra_rank_calls')) is int and report['extra_rank_calls'] == 0
            and report.get('diagnostic_overrides') is False
            and report.get('total_deadline_exceeded') is False
            and type(report.get('elapsed_seconds')) in (int, float)
            and math.isfinite(report['elapsed_seconds']) and 0 <= report['elapsed_seconds'] < TOTAL_SECONDS
            and same(report.get('admission_policy_catalog'), policies)
            and same(report.get('input_sha256'), {name: sha256(raw).hexdigest() for name, raw in raws.items()})
            and same(report.get('source_sha256'), inventory)
            and same(report.get('source_after_sha256'), inventory),
            'P8 ordinary replay execution identity is incomplete or changed.')
    resource_identity = verify_p8_resources(report)
    versions = report['versions']
    require(not any(name in report for name in ('error', 'model_after_error', 'pair_model_after_error',
            'source_after_error', 'pair_cleanup_error', 'deadline_error', 'binding_error')),
            'A first failure cannot be promoted to a complete P8 ordinary replay.')
    rows = report.get('scopes')
    require(type(rows) is list and len(rows) == 384, 'P8 ordinary replay requires all384 scopes.')
    for row, original, predicted in zip(rows, projected['scopes'], expected):
        require(type(row) is dict and all(same(row.get(key), value) for key, value in original.items())
                and row.get('status') == 'COMPLETE', 'P8 ordinary replay scope identity changed.')
        returned = row.get('returned_document_ids')
        require(type(returned) is list and len(returned) <= 100
                and all(value == original['document_id'] for value in returned)
                and type(row.get('source_verified_hits')) is int
                and row['source_verified_hits'] == len(returned)
                and type(row.get('admitted')) is bool and row['admitted'] is bool(returned)
                and type(row.get('predicted_admission')) is bool
                and row['predicted_admission'] is predicted['predicted_admission']
                and type(row.get('old_p3_predicted_admission')) is bool
                and row['old_p3_predicted_admission'] is predicted['old_p3_predicted_admission']
                and type(row.get('old_p4_predicted_admission')) is bool
                and row['old_p4_predicted_admission'] is predicted['old_p4_predicted_admission']
                and type(row.get('old_p5_predicted_admission')) is bool
                and row['old_p5_predicted_admission'] is predicted['old_p5_predicted_admission']
                and type(row.get('old_p6_predicted_admission')) is bool
                and row['old_p6_predicted_admission'] is predicted['old_p6_predicted_admission']
                and type(row.get('old_p7_predicted_admission')) is bool
                and row['old_p7_predicted_admission'] is predicted['old_p7_predicted_admission']
                and row.get('selected_profile_identity') == policies['selected_edition']['identity']
                and row.get('edition_id') == sha256(('res11-gold-edition\0' + original['document_id']).encode()).hexdigest()[:32]
                and type(row.get('revision_id')) is str and bool(row['revision_id'])
                and type(row.get('search_milliseconds')) in (int, float)
                and math.isfinite(row['search_milliseconds']) and row['search_milliseconds'] >= 0,
                'P8 ordinary replay result/source/profile evidence is inconsistent.')
    summary = decision_summary(rows)
    actual_delta = comparison(rows)
    require(same(report.get('decision'), summary)
            and summary['complete_scopes'] == 384
            and same(report.get('p3_comparison'), actual_delta)
            and all(same(report.get(prior + '_comparison'), comparison(rows, prior=prior))
                    for prior in ('p4', 'p5', 'p6', 'p7'))
            and all(same(report.get('expected_' + prior + '_comparison'), comparison(expected, prior=prior))
                    for prior in ('p3', 'p4', 'p5', 'p6', 'p7')),
            'P8 complete replay summary or preserved historical comparisons changed.')
    parity_match = not summary['prediction_mismatches']
    require(report['status'] == ('MATCH' if parity_match else 'FAIL'),
            'P8 replay status does not match its recomputed prediction parity.')
    if parity_match:
        require(same(actual_delta, delta)
                and all(same(comparison(rows, prior=prior), comparison(expected, prior=prior))
                        for prior in ('p4', 'p5', 'p6', 'p7')),
                'Actual ordinary P8 search disagrees with the frozen selected decisions.')
    return {'status': 'MATCH' if parity_match else 'FAIL_PREDICTION_PARITY_ONLY',
            'scope': 'DEVELOPMENT_REPLAY_NOT_INDEPENDENT_QUALITY',
            'decision': summary, 'admission_policy_catalog': policies,
            'p3_comparison': actual_delta,
            'p4_comparison': comparison(rows, prior='p4'),
            'p5_comparison': comparison(rows, prior='p5'),
            'p6_comparison': comparison(rows, prior='p6'),
            'p7_comparison': comparison(rows, prior='p7'), 'versions': versions,
            'model_identity': model_identity(APPROVED_MANIFEST), 'resource_identity': resource_identity}


def bind_product_replay(report, root, expected_source):
    """The acceptance binder still requires exact first-development parity."""
    bound = bind_completed_replay(report, root, expected_source)
    require(bound['status'] == 'MATCH',
            'Actual ordinary P8 search disagrees with the frozen selected decisions.')
    return bound


def continuation_decision(report, root, expected_source, process_exit_code):
    """Authorize remaining diagnostics only after every non-parity check passes."""
    require(type(process_exit_code) is int and process_exit_code in (0, 2),
            'Only a completed first replay exit0 or exit2 may be inspected.')
    bound = bind_completed_replay(report, root, expected_source)
    parity_failure = bound['status'] == 'FAIL_PREDICTION_PARITY_ONLY'
    require(process_exit_code == (2 if parity_failure else 0),
            'First replay exit code differs from its fully validated result.')
    return {'schema': 'res11-p8-replay-continuation/1',
            'status': 'DIAGNOSTIC_CONTINUATION_PARITY_FAIL' if parity_failure else 'COMPLETE_REPLAY_MATCH',
            'source_commit': expected_source, 'replay_status': report['status'],
            'original_process_exit_code': process_exit_code,
            'remaining_reports_permitted': True, 'qualification_must_fail': parity_failure,
            'required_primary_reports': 21, 'required_quality_scopes': 15,
            'automatic_retry': False, 'production_activation': False,
            'quality_acceptance': 'NOT_ASSESSED', 'validated_replay': bound}


def replay(model_dir, *, pair_model_dir, expected_source, checkpoint=lambda report: None):
    start = monotonic()
    before = preflight(expected_source)
    paths = input_paths()
    raws = {name: read(path) for name, path in paths.items()}
    projected, expected, policies, expected_delta = frozen_inputs(raws)
    docs, queries = evaluation.load_gold(raws['fixture'])
    from carr_library.semantic_p8_runtime import (
        DEVELOPMENT_FEATURES_SHA256, DEVELOPMENT_SELECTION_SHA256, DEVELOPMENT_PROTOCOL_SHA256)
    report = {
        'schema': 'res11-p8-selected-product-replay/1', 'status': 'INCOMPLETE',
        'source_commit': expected_source, 'source_sha256': before['source_sha256'],
        'input_sha256': before['input_sha256'], 'candidate_class': CANDIDATE_CLASS,
        'admission_generation': 'p8', 'admission_policy_catalog': policies,
        'master_fixture_sha256': development.FIXTURE_SHA256,
        'features_sha256': DEVELOPMENT_FEATURES_SHA256,
        'selection_sha256': DEVELOPMENT_SELECTION_SHA256,
        'protocol_sha256': DEVELOPMENT_PROTOCOL_SHA256,
        'p3_prediction_sha256': historical.PREDICTION_SHA256,
        'expected_p3_comparison': expected_delta,
        'expected_p4_comparison': comparison(expected, prior='p4'),
        'expected_p5_comparison': comparison(expected, prior='p5'),
        'expected_p6_comparison': comparison(expected, prior='p6'),
        'expected_p7_comparison': comparison(expected, prior='p7'),
        'scopes': [dict(scope, status='NOT_RUN', predicted_admission=prediction['predicted_admission'],
                        old_p3_predicted_admission=prediction['old_p3_predicted_admission'],
                        old_p4_predicted_admission=prediction['old_p4_predicted_admission'],
                        old_p5_predicted_admission=prediction['old_p5_predicted_admission'],
                        old_p6_predicted_admission=prediction['old_p6_predicted_admission'],
                        old_p7_predicted_admission=prediction['old_p7_predicted_admission'])
                   for scope, prediction in zip(projected['scopes'], expected)],
        'automatic_retry': False, 'model_instances': 0, 'ranker_instances': 0,
        'model_initialization_state': 'NOT_STARTED',
        'ranker_constructor_attempts': 0, 'rank_observers': 0,
        'score_observers': 0, 'extra_rank_calls': 0, 'diagnostic_overrides': False,
        'python_socket_policy': 'BLOCKED', 'native_egress': 'NOT_MEASURED',
        'timing_scope': 'complete ordinary app.search including whole-query and full query/window pair work; sequential cache; source reopening excluded',
        'quality_acceptance': 'NOT_ASSESSED', 'production_activation': False,
    }
    ranker = None

    def check():
        if monotonic() - start >= TOTAL_SECONDS:
            raise TimeoutError('P8 ordinary replay total deadline exceeded.')

    def no_network(*args, **kwargs):
        raise AssertionError('Network is forbidden during P8 ordinary replay.')

    def failure(key, exc):
        report.update(status='FAIL')
        report[key] = {'type': type(exc).__name__, 'message': str(exc)}

    try:
        checkpoint(report)
        from carr_library.application import LibraryApp
        from carr_library import semantic, semantic_p8_runtime, semantic_p8, semantic_p8_registry
        from carr_library.semantic_cache import model_identity
        with ExitStack() as stack:
            for name in ('socket.connect', 'socket.connect_ex', 'create_connection', 'getaddrinfo'):
                stack.enter_context(patch('socket.' + name, no_network))
            tmp = Path(stack.enter_context(TemporaryDirectory(prefix='res11-p8-replay-')))
            check()
            loading = perf_counter()
            report['ranker_constructor_attempts'] = 1
            ranker = semantic_p8_runtime.P8OfflineSemanticRanker(model_dir, pair_model_dir=pair_model_dir)
            require(type(ranker) is semantic_p8_runtime.P8OfflineSemanticRanker,
                    'P8 replay did not construct the exact ordinary candidate class.')
            report.update(model_instances=2, ranker_instances=1,
                          model_initialization_state='COMPLETE_TWO_RESOURCES', model_load_ms=(perf_counter() - loading) * 1000,
                          model=semantic.APPROVED_MANIFEST,
                          pair_model=semantic_p8_registry.manifest(),
                          pair_model_identity=semantic_p8_registry.manifest_identity(),
                          pair_graph_contract=ranker.pair_scorer.graph_contract,
                          model_resource_paths={'whole_query': str(ranker.directory),
                                                'joint_pair': str(ranker.pair_scorer.directory)},
                          model_identity=model_identity(semantic.APPROVED_MANIFEST))
            require(same(evaluation.admission_catalog(ranker), policies),
                    'Actual P8 ordinary ranker configuration changed.')
            app = LibraryApp(tmp / 'library', semantic_ranker=ranker)
            workspace = app.create_workspace('Frozen P8 selected product replay')
            editions, revisions, by_edition = {}, {}, {}
            for identity, original in docs.items():
                check()
                edition = sha256(('res11-gold-edition\0' + identity).encode()).hexdigest()[:32]
                work = sha256(('res11-gold-work\0' + identity).encode()).hexdigest()[:32]
                imported = app.add_text(workspace, identity, original, work_id=work, edition_id=edition)
                require(imported['edition'] == edition and imported['asset'] == sha256(original.encode()).hexdigest(),
                        'P8 replay import changed the original source identity.')
                editions[identity], revisions[edition], by_edition[edition] = edition, imported['id'], identity
            for scope, row in zip(projected['scopes'], report['scopes']):
                check()
                row['status'] = 'INCOMPLETE'
                checkpoint(report)
                edition = editions[scope['document_id']]
                statuses = []
                began = perf_counter()
                hits = app.search(workspace, queries[scope['query_ordinal'] - 1][1],
                    mode='semantic', edition_id=edition, limit=100, on_status=statuses.append,
                    timeout=min(SCOPE_SECONDS, TOTAL_SECONDS - (monotonic() - start)))
                elapsed = (perf_counter() - began) * 1000
                require(not statuses, 'P8 ordinary search degraded instead of completing the model route.')
                result = development._hits(app, workspace, docs, by_edition, revisions, edition, hits)
                row.update(result, status='COMPLETE', admitted=bool(result['returned_document_ids']),
                           search_milliseconds=elapsed,
                           selected_profile_identity=policies['selected_edition']['identity'],
                           edition_id=edition, revision_id=revisions[edition])
                checkpoint(report)
                check()
            report['versions'] = {p: importlib.metadata.version(p) for p in
                                  ('fastembed', 'onnxruntime', 'tokenizers', 'numpy')}
            report['decision'] = decision_summary(report['scopes'])
            report['p3_comparison'] = comparison(report['scopes'])
            report['p4_comparison'] = comparison(report['scopes'], prior='p4')
            report['p5_comparison'] = comparison(report['scopes'], prior='p5')
            report['p6_comparison'] = comparison(report['scopes'], prior='p6')
            report['p7_comparison'] = comparison(report['scopes'], prior='p7')
            check()
            report['status'] = ('MATCH' if report['decision']['complete_scopes'] == 384
                                and not report['decision']['prediction_mismatches'] else 'FAIL')
    except (Exception, KeyboardInterrupt) as exc:
        if ranker is None and report['ranker_constructor_attempts']:
            # A constructor can complete the first native resource then fail in
            # the second. No returned object means its partial count is unknown.
            report.update(model_instances=None, model_initialization_state='UNKNOWN_PARTIAL')
        failure('error', exc)
    finally:
        report['decision'] = decision_summary(report['scopes'])
        report['p3_comparison'] = comparison(report['scopes'])
        report['p4_comparison'] = comparison(report['scopes'], prior='p4')
        report['p5_comparison'] = comparison(report['scopes'], prior='p5')
        report['p6_comparison'] = comparison(report['scopes'], prior='p6')
        report['p7_comparison'] = comparison(report['scopes'], prior='p7')
        if ranker is not None:
            try:
                semantic.verify_model_bundle(model_dir)
                report['model_after_verified'] = True
            except Exception as exc:
                report['model_after_verified'] = False
                failure('model_after_error', exc)
            try:
                semantic_p8.verify_bundle(ranker.pair_scorer.directory)
                report['pair_model_after_verified'] = True
            except Exception as exc:
                report['pair_model_after_verified'] = False
                failure('pair_model_after_error', exc)
            try:
                ranker.pair_scorer.close()
                report['pair_runtime_released'] = True
            except Exception as exc:
                report['pair_runtime_released'] = False
                failure('pair_cleanup_error', exc)
        try:
            report['source_after_sha256'] = source_inventory()
            report['source_unchanged'] = same(report['source_after_sha256'], before['source_sha256'])
            if not report['source_unchanged']:
                raise ValueError('P8 ordinary replay source changed during execution.')
        except Exception as exc:
            report['source_unchanged'] = False
            failure('source_after_error', exc)
        report['elapsed_seconds'] = monotonic() - start
        report['total_deadline_exceeded'] = report['elapsed_seconds'] >= TOTAL_SECONDS
        if report['total_deadline_exceeded']:
            failure('deadline_error', TimeoutError('P8 ordinary replay total deadline exceeded.'))
        if report['status'] == 'MATCH':
            try:
                bind_product_replay(report, ROOT, expected_source)
            except Exception as exc:
                failure('binding_error', exc)
        elif (report['status'] == 'FAIL' and report['decision']['complete_scopes'] == 384
              and report['decision']['prediction_mismatches']
              and not any(name in report for name in ('error', 'model_after_error', 'pair_model_after_error',
                  'source_after_error', 'pair_cleanup_error', 'deadline_error', 'binding_error'))):
            try:
                bind_completed_replay(report, ROOT, expected_source)
            except Exception as exc:
                failure('binding_error', exc)
        report['elapsed_seconds'] = monotonic() - start
        report['total_deadline_exceeded'] = report['elapsed_seconds'] >= TOTAL_SECONDS
        if report['total_deadline_exceeded']:
            failure('deadline_error', TimeoutError('P8 ordinary replay total deadline exceeded.'))
        checkpoint(report)
        # Preserve FAIL if final serialization itself crossed the overall budget.
        if monotonic() - start >= TOTAL_SECONDS:
            report['elapsed_seconds'] = monotonic() - start
            report['total_deadline_exceeded'] = True
            failure('deadline_error', TimeoutError('P8 replay final checkpoint exceeded its deadline.'))
            checkpoint(report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('preflight', 'replay', 'continue'))
    parser.add_argument('--expected-source', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--model-dir', type=Path)
    parser.add_argument('--pair-model-dir', type=Path)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--exit-code', type=int, choices=(0, 2))
    args = parser.parse_args()
    if any((args.mode == 'replay') != (value is not None)
           for value in (args.model_dir, args.pair_model_dir)):
        parser.error('both --model-dir and --pair-model-dir are required only for replay')
    if any((args.mode == 'continue') != (value is not None)
           for value in (args.report, args.exit_code)):
        parser.error('--report and --exit-code are required only for continue')
    if args.mode == 'continue':
        preflight(args.expected_source)
        original = read(args.report, 4 * 1024 * 1024)
        report = json.loads(original, object_pairs_hook=evaluation.unique_object)
        result = continuation_decision(report, ROOT, args.expected_source, args.exit_code)
        result['original_replay_sha256'] = sha256(original).hexdigest()
        with args.output.open('x', encoding='utf-8') as stream:
            json.dump(result, stream, sort_keys=True, ensure_ascii=False, allow_nan=False)
            stream.write('\n')
        print(json.dumps({key: result[key] for key in (
            'schema', 'status', 'replay_status', 'qualification_must_fail', 'original_process_exit_code')}, sort_keys=True))
        return
    if args.mode == 'preflight':
        result = preflight(args.expected_source)
        with args.output.open('x', encoding='utf-8') as stream:
            json.dump(result, stream, sort_keys=True, ensure_ascii=False, allow_nan=False)
            stream.write('\n')
        print(json.dumps({key: result[key] for key in (
            'schema', 'status', 'source_commit', 'expected_scopes', 'expected_p3_comparison')}, sort_keys=True))
        return
    # Refuse changed inputs before reserving or constructing a model.
    preflight(args.expected_source)
    with args.output.open('x', encoding='utf-8') as stream:
        stream.write('{}\n')

    def checkpoint(report):
        staging = args.output.with_name(args.output.name + '.partial')
        with staging.open('w', encoding='utf-8') as stream:
            json.dump(report, stream, sort_keys=True, ensure_ascii=False, allow_nan=False)
            stream.write('\n')
        staging.replace(args.output)

    result = replay(args.model_dir, pair_model_dir=args.pair_model_dir, expected_source=args.expected_source, checkpoint=checkpoint)
    print(json.dumps({key: result[key] for key in (
        'schema', 'status', 'source_commit', 'decision', 'p3_comparison', 'elapsed_seconds')}, sort_keys=True))
    raise SystemExit(0 if result['status'] == 'MATCH' else 2)


if __name__ == '__main__':
    main()
