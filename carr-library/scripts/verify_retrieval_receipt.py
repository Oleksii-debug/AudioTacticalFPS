"""Audit retrieval receipts against their exact gold fixture without model access.

Document ordinals refer to fixture insertion order. They are not source text,
quotation offsets or proof of engine execution. This verifies reported ranking
metrics and counts, not the authenticity of the underlying retrieval or citations.
"""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path, PureWindowsPath, PurePosixPath

from evaluate_retrieval import aggregate, load_gold, load_selections, score, source_summary, unique_object


def require(condition, message):
    if not condition:
        raise ValueError(message)


def finite(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def same(actual, expected):
    # Python equates bool with int, so validate the JSON type separately.
    if expected is None or type(expected) is bool or type(expected) is int:
        return type(actual) is type(expected) and actual == expected
    if type(expected) is float:
        return (finite(actual)
                and math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-12))
    if type(expected) is dict:
        return (type(actual) is dict and actual.keys() == expected.keys()
                and all(same(actual[k], v) for k, v in expected.items()))
    return type(actual) is type(expected) and actual == expected


_UNIT_METRICS = {'recall', 'mrr', 'precision', 'ndcg', 'negative_false_positive_rate'}
_DURATION_METRICS = {'p50_ms', 'p95_ms'}


def same_metric(actual, expected, key):
    # Numerical tolerance accommodates representation differences, not impossible
    # probabilities or negative durations. Keep None/bool/count semantics in same().
    if expected is not None and key in _UNIT_METRICS:
        if not finite(actual) or not 0 <= actual <= 1:
            return False
    if key in _DURATION_METRICS and (not finite(actual) or actual < 0):
        return False
    return same(actual, expected)


def same_metrics(actual, expected):
    return (type(actual) is dict and actual.keys() == expected.keys()
            and all(same_metric(actual[k], v, k) for k, v in expected.items()))


def verify_coverage_profile(report):
    """Bind optional concept evidence without upgrading historical receipts."""
    profile = report.get('runtime_profile')
    fields = {'minimum_concept_coverage', 'concept_coverage_protocol',
              'diagnostic_concept_coverage_override'}
    if type(profile) is not dict or not fields.intersection(profile):
        return False
    require(fields <= profile.keys() and report.get('semantic_status') == 'EXECUTED',
            'Incomplete semantic concept coverage profile.')
    floor = profile['minimum_concept_coverage']
    require(type(profile['diagnostic_concept_coverage_override']) is bool,
            'Invalid semantic concept coverage override.')
    from carr_library.search import semantic_coverage
    semantic_coverage.validate_coverage(floor)
    if floor is None:
        require(profile['concept_coverage_protocol'] is None
                and profile['diagnostic_concept_coverage_override'] is True,
                'Disabled concept coverage is not an explicit diagnostic profile.')
    else:
        require(same_execution_identity(profile['concept_coverage_protocol'], semantic_coverage.protocol()),
                'Semantic concept phrase protocol mismatch.')
    hashes = report.get('module_sha256')
    required = ('carr_library.search.semantic_coverage', 'carr_library.search.question_terms')
    require(type(hashes) is dict and all(type(hashes.get(name)) is str
            and len(hashes[name]) == 64 and all(c in '0123456789abcdef' for c in hashes[name])
            for name in required), 'Semantic concept module identity is missing.')
    return floor is not None


def verify_admission_catalog(report):
    """Validate new policy evidence while retaining explicitly historical shapes."""
    runtime = report.get('runtime_profile')
    if type(runtime) is dict and 'admission_generation' in runtime:
        if runtime['admission_generation'] == 'p6':
            return verify_p6_admission_catalog(report)
        if runtime['admission_generation'] == 'p7':
            return verify_p7_admission_catalog(report)
        if runtime['admission_generation'] == 'p8':
            return verify_p8_admission_catalog(report)
        if runtime['admission_generation'] == 'p5':
            return verify_p5_admission_catalog(report)
        return verify_p4_admission_catalog(report)
    catalog = runtime.get('admission_policy_catalog') if type(runtime) is dict else None
    if catalog is None:
        require(type(runtime) is not dict or 'admission_policy_catalog' not in runtime,
                'Admission policy catalog cannot be null.')
        return None
    require(type(catalog) is dict and set(catalog) == {'catalog', 'selected_edition'}
            and report.get('semantic_status') == 'EXECUTED', 'Invalid admission policy catalog.')
    fields = {'schema', 'scope', 'minimum_similarity', 'minimum_query_similarity',
              'minimum_concept_coverage', 'selection_sha256', 'protocol_sha256'}
    for scope, item in catalog.items():
        require(type(item) is dict and set(item) == {'identity', 'profile'},
                'Invalid admission policy identity.')
        profile = item['profile']
        require(type(profile) is dict and set(profile) == fields
                and profile['schema'] == 'carr-semantic-admission-profile/1'
                and profile['scope'] == scope, 'Invalid admission policy descriptor.')
        require(finite(profile['minimum_similarity']) and 0 <= profile['minimum_similarity'] <= 1,
                'Invalid admission hit floor.')
        for key in ('minimum_query_similarity', 'minimum_concept_coverage'):
            value = profile[key]
            require(value is None or finite(value) and 0 <= value <= 1,
                    'Invalid admission query or coverage floor.')
        for key in ('selection_sha256', 'protocol_sha256'):
            value = profile[key]
            require(value is None if scope == 'catalog' else
                    type(value) is str and len(value) == 64
                    and all(c in '0123456789abcdef' for c in value),
                    'Invalid selected admission provenance.')
        encoded = json.dumps(profile, ensure_ascii=False, sort_keys=True,
                             separators=(',', ':'), allow_nan=False).encode('utf-8')
        require(item['identity'] == sha256(encoded).hexdigest(),
                'Admission policy hash mismatch.')
    global_profile = catalog['catalog']['profile']
    require(all(same_execution_identity(global_profile[key], runtime.get(key))
                for key in ('minimum_similarity', 'minimum_query_similarity',
                            'minimum_concept_coverage')),
            'Admission catalog differs from the declared global profile.')
    return catalog


def verify_p4_admission_catalog(report):
    """Bind the explicit frozen candidate; historical schema1 stays separate."""
    from carr_library.semantic_p4 import (
        ATOMIC_FLOOR, admission_policy_catalog, atomic_runtime_protocol)

    runtime = report['runtime_profile']
    expected = admission_policy_catalog()
    require(runtime.get('admission_generation') == 'p4'
            and report.get('candidate_class') == 'carr_library.semantic_p4.P4OfflineSemanticRanker'
            and report.get('semantic_status') == 'EXECUTED'
            and same_execution_identity(runtime.get('admission_policy_catalog'), expected),
            'P4 admission generation or complete frozen profile mismatch.')
    global_profile = expected['catalog']['profile']
    require(all(same_execution_identity(global_profile[key], runtime.get(key)) for key in (
                'minimum_similarity', 'minimum_query_similarity', 'minimum_concept_coverage'))
            and same_execution_identity(runtime.get('minimum_atomic_coverage'), ATOMIC_FLOOR)
            and same_execution_identity(runtime.get('atomic_coverage_protocol'), atomic_runtime_protocol()),
            'P4 atomic configuration or runtime protocol mismatch.')
    require(all(runtime.get(key) is False for key in (
                'diagnostic_threshold_override', 'diagnostic_query_similarity_override',
                'diagnostic_concept_coverage_override', 'diagnostic_numeric_evidence'))
            and runtime.get('diagnostic_score_observation', False) is False
            and runtime.get('minimum_prominence') is None
            and runtime.get('diagnostic_numeric_cutoff') is None,
            'P4 receipt contains a diagnostic profile.')
    require(same_execution_identity(report.get('passive_rank_measurement'), {
        'mechanism': 'existing-patch.object-wraps-rank',
        'purpose': 'call-count-and-explicit-edition-intent-only',
        'rank_calls_per_semantic_case': 1, 'score_observers': 0,
        'behavior_replacement': False, 'included_in_search_timing': True}),
        'P4 receipt does not disclose the unchanged passive rank measurement.')
    hashes = report.get('module_sha256')
    required = ('carr_library.semantic_p4', 'carr_library.search.semantic_atomic_coverage')
    require(type(hashes) is dict and all(type(hashes.get(name)) is str
            and len(hashes[name]) == 64 and all(c in '0123456789abcdef' for c in hashes[name])
            for name in required), 'P4 implementation module identity is missing.')
    return expected


def verify_p5_resources(report):
    """Pure shared binding of BOTH ordinary resources, with no model access.

    Paths document the actual call and never authorize a source or replace the
    two immutable manifests. Their equality across reports is checked by the
    qualification orchestrator, independently of the temporary library paths.
    """
    from carr_library.semantic import APPROVED_MANIFEST
    from carr_library.semantic_cache import model_identity
    from carr_library import semantic_p5 as joint, semantic_p5_registry as registry

    require(type(report) is dict
            and same_execution_identity(report.get('model'), APPROVED_MANIFEST)
            and report.get('model_identity') == model_identity(APPROVED_MANIFEST)
            and report.get('model_after_verified') is True
            and same_execution_identity(report.get('pair_model'), registry.manifest())
            and report.get('pair_model_identity') == registry.manifest_identity()
            and report.get('pair_model_after_verified') is True,
            'P5 receipt must authenticate both exact model resources before and after execution.')
    from carr_library.semantic_p5_runtime import pair_graph_contract
    graph = joint.validate_graph_contract(report.get('pair_graph_contract'))
    require(same_execution_identity(graph, pair_graph_contract()),
            'P5 graph ABI differs from the first hash-pinned publisher execution.')
    paths = report.get('model_resource_paths')
    require(type(paths) is dict and set(paths) == {'whole_query', 'joint_pair'},
            'P5 requires two explicitly identified local resource paths.')
    for value in paths.values():
        require(type(value) is str and 0 < len(value) <= 4096
                and all(character.isprintable() for character in value)
                and not value.startswith(('\\\\', '//'))
                and (PureWindowsPath(value).is_absolute() or PurePosixPath(value).is_absolute())
                and '..' not in PureWindowsPath(value).parts and '..' not in PurePosixPath(value).parts,
                'P5 resource path is missing or not an absolute unambiguous local path.')
    windows = [PureWindowsPath(value).is_absolute() for value in paths.values()]
    require(windows[0] == windows[1], 'P5 resource directories must belong to one local path syntax.')
    path_type = PureWindowsPath if windows[0] else PurePosixPath
    require(path_type(paths['whole_query']) != path_type(paths['joint_pair']),
            'P5 model roles cannot share one resource directory.')
    versions = report.get('versions')
    require(type(versions) is dict and set(versions) == {'fastembed', *joint.RUNTIME_VERSIONS}
            and versions.get('fastembed') == '0.9.1'
            and all(versions.get(name) == value for name, value in joint.RUNTIME_VERSIONS.items()),
            'P5 two-resource runtime versions changed.')
    return {name: report[name] for name in ('model', 'model_identity', 'model_after_verified',
        'pair_model', 'pair_model_identity', 'pair_model_after_verified', 'pair_graph_contract', 'model_resource_paths')}


def verify_p5_admission_catalog(report):
    from carr_library.semantic_p5_runtime import (
        PAIR_SCORE_CUTOFF, PAIR_SCORE_CUTOFF_HEX, admission_policy_catalog, joint_runtime_protocol)

    runtime = report.get('runtime_profile')
    expected = admission_policy_catalog()
    require(type(runtime) is dict and runtime.get('admission_generation') == 'p5'
            and report.get('candidate_class') == 'carr_library.semantic_p5_runtime.P5OfflineSemanticRanker'
            and report.get('semantic_status') == 'EXECUTED'
            and same_execution_identity(runtime.get('admission_policy_catalog'), expected),
            'P5 actual class or complete frozen admission catalog changed.')
    global_profile = expected['catalog']['profile']
    require(all(same_execution_identity(global_profile[name], runtime.get(name))
                for name in ('minimum_similarity', 'minimum_query_similarity'))
            and same_execution_identity(runtime.get('minimum_pair_score'), PAIR_SCORE_CUTOFF)
            and runtime.get('minimum_pair_score_hex') == PAIR_SCORE_CUTOFF_HEX
            and same_execution_identity(runtime.get('joint_pair_protocol'), joint_runtime_protocol())
            and not {'minimum_concept_coverage', 'concept_coverage_protocol',
                     'diagnostic_concept_coverage_override', 'minimum_atomic_coverage',
                     'atomic_coverage_protocol'}.intersection(runtime),
            'P5 replaced admission must not claim an executed atom/context gate.')
    require(all(runtime.get(name) is False for name in ('diagnostic_threshold_override',
                'diagnostic_query_similarity_override', 'diagnostic_numeric_evidence'))
            and runtime.get('diagnostic_score_observation', False) is False
            and runtime.get('minimum_prominence') is None and runtime.get('diagnostic_numeric_cutoff') is None,
            'P5 receipt contains a diagnostic override.')
    require(same_execution_identity(report.get('passive_rank_measurement'), {
        'mechanism': 'existing-patch.object-wraps-rank',
        'purpose': 'call-count-and-explicit-edition-intent-only',
        'rank_calls_per_semantic_case': 1, 'score_observers': 0,
        'behavior_replacement': False, 'included_in_search_timing': True}),
        'P5 receipt must disclose the unchanged passive ordinary rank measurement.')
    hashes = report.get('module_sha256')
    required = ('carr_library.semantic_p5_runtime', 'carr_library.semantic_p5',
                'carr_library.semantic_p5_registry', 'carr_library.semantic_p4',
                'carr_library.search.semantic_atomic_coverage')
    require(type(hashes) is dict and all(type(hashes.get(name)) is str
            and len(hashes[name]) == 64 and all(character in '0123456789abcdef' for character in hashes[name])
            for name in required), 'P5 runtime/resource module identity is missing.')
    verify_p5_resources(report)
    return expected


def verify_p6_resources(report):
    """Pure shared binding of BOTH ordinary resources, with no model access.

    Paths document the actual call and never authorize a source or replace the
    two immutable manifests. Their equality across reports is checked by the
    qualification orchestrator, independently of the temporary library paths.
    """
    from carr_library.semantic import APPROVED_MANIFEST
    from carr_library.semantic_cache import model_identity
    from carr_library import semantic_p6 as joint, semantic_p6_registry as registry

    require(type(report) is dict
            and same_execution_identity(report.get('model'), APPROVED_MANIFEST)
            and report.get('model_identity') == model_identity(APPROVED_MANIFEST)
            and report.get('model_after_verified') is True
            and same_execution_identity(report.get('pair_model'), registry.manifest())
            and report.get('pair_model_identity') == registry.manifest_identity()
            and report.get('pair_model_after_verified') is True,
            'P6 receipt must authenticate both exact model resources before and after execution.')
    from carr_library.semantic_p6_runtime import pair_graph_contract
    graph = joint.validate_graph_contract(report.get('pair_graph_contract'))
    require(same_execution_identity(graph, pair_graph_contract()),
            'P6 graph ABI differs from the first hash-pinned publisher execution.')
    paths = report.get('model_resource_paths')
    require(type(paths) is dict and set(paths) == {'whole_query', 'joint_pair'},
            'P6 requires two explicitly identified local resource paths.')
    for value in paths.values():
        require(type(value) is str and 0 < len(value) <= 4096
                and all(character.isprintable() for character in value)
                and not value.startswith(('\\\\', '//'))
                and (PureWindowsPath(value).is_absolute() or PurePosixPath(value).is_absolute())
                and '..' not in PureWindowsPath(value).parts and '..' not in PurePosixPath(value).parts,
                'P6 resource path is missing or not an absolute unambiguous local path.')
    windows = [PureWindowsPath(value).is_absolute() for value in paths.values()]
    require(windows[0] == windows[1], 'P6 resource directories must belong to one local path syntax.')
    path_type = PureWindowsPath if windows[0] else PurePosixPath
    require(path_type(paths['whole_query']) != path_type(paths['joint_pair']),
            'P6 model roles cannot share one resource directory.')
    versions = report.get('versions')
    require(type(versions) is dict and set(versions) == {'fastembed', *joint.RUNTIME_VERSIONS}
            and versions.get('fastembed') == '0.9.1'
            and all(versions.get(name) == value for name, value in joint.RUNTIME_VERSIONS.items()),
            'P6 two-resource runtime versions changed.')
    return {name: report[name] for name in ('model', 'model_identity', 'model_after_verified',
        'pair_model', 'pair_model_identity', 'pair_model_after_verified', 'pair_graph_contract', 'model_resource_paths')}


def verify_p6_admission_catalog(report):
    from carr_library.semantic_p6_runtime import (
        PAIR_SCORE_CUTOFF, PAIR_SCORE_CUTOFF_HEX, admission_policy_catalog, joint_runtime_protocol)

    runtime = report.get('runtime_profile')
    expected = admission_policy_catalog()
    require(type(runtime) is dict and runtime.get('admission_generation') == 'p6'
            and report.get('candidate_class') == 'carr_library.semantic_p6_runtime.P6OfflineSemanticRanker'
            and report.get('semantic_status') == 'EXECUTED'
            and runtime.get('requested_provider') == 'CPUExecutionProvider'
            and type(runtime.get('threads')) is int and runtime['threads'] == 2
            and runtime.get('gpu_qualification') == 'NOT_RUN'
            and same_execution_identity(runtime.get('admission_policy_catalog'), expected),
            'P6 actual class or complete frozen admission catalog changed.')
    global_profile = expected['catalog']['profile']
    require(all(same_execution_identity(global_profile[name], runtime.get(name))
                for name in ('minimum_similarity', 'minimum_query_similarity'))
            and same_execution_identity(runtime.get('minimum_pair_score'), PAIR_SCORE_CUTOFF)
            and runtime.get('minimum_pair_score_hex') == PAIR_SCORE_CUTOFF_HEX
            and same_execution_identity(runtime.get('joint_pair_protocol'), joint_runtime_protocol())
            and not {'minimum_concept_coverage', 'concept_coverage_protocol',
                     'diagnostic_concept_coverage_override', 'minimum_atomic_coverage',
                     'atomic_coverage_protocol'}.intersection(runtime),
            'P6 replaced admission must not claim an executed atom/context gate.')
    require(all(runtime.get(name) is False for name in ('diagnostic_threshold_override',
                'diagnostic_query_similarity_override', 'diagnostic_numeric_evidence'))
            and runtime.get('diagnostic_score_observation', False) is False
            and runtime.get('minimum_prominence') is None and runtime.get('diagnostic_numeric_cutoff') is None,
            'P6 receipt contains a diagnostic override.')
    require(same_execution_identity(report.get('passive_rank_measurement'), {
        'mechanism': 'existing-patch.object-wraps-rank',
        'purpose': 'call-count-and-explicit-edition-intent-only',
        'rank_calls_per_semantic_case': 1, 'score_observers': 0,
        'behavior_replacement': False, 'included_in_search_timing': True}),
        'P6 receipt must disclose the unchanged passive ordinary rank measurement.')
    hashes = report.get('module_sha256')
    required = ('carr_library.semantic_p6_runtime', 'carr_library.semantic_p6',
                'carr_library.semantic_p6_registry', 'carr_library.semantic_p5_runtime',
                'carr_library.semantic_p5', 'carr_library.semantic_p5_registry',
                'carr_library.semantic_p4',
                'carr_library.search.semantic_atomic_coverage')
    require(type(hashes) is dict and all(type(hashes.get(name)) is str
            and len(hashes[name]) == 64 and all(character in '0123456789abcdef' for character in hashes[name])
            for name in required), 'P6 runtime/resource module identity is missing.')
    verify_p6_resources(report)
    return expected


def verify_p7_resources(report):
    """Pure shared binding of BOTH ordinary resources, with no model access.

    Paths document the actual call and never authorize a source or replace the
    two immutable manifests. Their equality across reports is checked by the
    qualification orchestrator, independently of the temporary library paths.
    """
    from carr_library.semantic import APPROVED_MANIFEST
    from carr_library.semantic_cache import model_identity
    from carr_library import semantic_p7 as joint, semantic_p7_registry as registry

    require(type(report) is dict
            and same_execution_identity(report.get('model'), APPROVED_MANIFEST)
            and report.get('model_identity') == model_identity(APPROVED_MANIFEST)
            and report.get('model_after_verified') is True
            and same_execution_identity(report.get('pair_model'), registry.manifest())
            and report.get('pair_model_identity') == registry.manifest_identity()
            and report.get('pair_model_after_verified') is True,
            'P7 receipt must authenticate both exact model resources before and after execution.')
    from carr_library.semantic_p7_runtime import pair_graph_contract
    graph = joint.validate_graph_contract(report.get('pair_graph_contract'))
    require(same_execution_identity(graph, pair_graph_contract()),
            'P7 graph ABI differs from the first hash-pinned publisher execution.')
    paths = report.get('model_resource_paths')
    require(type(paths) is dict and set(paths) == {'whole_query', 'joint_pair'},
            'P7 requires two explicitly identified local resource paths.')
    for value in paths.values():
        require(type(value) is str and 0 < len(value) <= 4096
                and all(character.isprintable() for character in value)
                and not value.startswith(('\\\\', '//'))
                and (PureWindowsPath(value).is_absolute() or PurePosixPath(value).is_absolute())
                and '..' not in PureWindowsPath(value).parts and '..' not in PurePosixPath(value).parts,
                'P7 resource path is missing or not an absolute unambiguous local path.')
    windows = [PureWindowsPath(value).is_absolute() for value in paths.values()]
    require(windows[0] == windows[1], 'P7 resource directories must belong to one local path syntax.')
    path_type = PureWindowsPath if windows[0] else PurePosixPath
    require(path_type(paths['whole_query']) != path_type(paths['joint_pair']),
            'P7 model roles cannot share one resource directory.')
    versions = report.get('versions')
    require(type(versions) is dict and set(versions) == {'fastembed', *joint.RUNTIME_VERSIONS}
            and versions.get('fastembed') == '0.9.1'
            and all(versions.get(name) == value for name, value in joint.RUNTIME_VERSIONS.items()),
            'P7 two-resource runtime versions changed.')
    return {name: report[name] for name in ('model', 'model_identity', 'model_after_verified',
        'pair_model', 'pair_model_identity', 'pair_model_after_verified', 'pair_graph_contract', 'model_resource_paths')}


def verify_p7_admission_catalog(report):
    from carr_library.semantic_p7_runtime import (
        PAIR_SCORE_CUTOFF, PAIR_SCORE_CUTOFF_HEX, admission_policy_catalog, joint_runtime_protocol)

    runtime = report.get('runtime_profile')
    expected = admission_policy_catalog()
    require(type(runtime) is dict and runtime.get('admission_generation') == 'p7'
            and report.get('candidate_class') == 'carr_library.semantic_p7_runtime.P7OfflineSemanticRanker'
            and report.get('semantic_status') == 'EXECUTED'
            and runtime.get('requested_provider') == 'CPUExecutionProvider'
            and type(runtime.get('threads')) is int and runtime['threads'] == 2
            and runtime.get('gpu_qualification') == 'NOT_RUN'
            and same_execution_identity(runtime.get('admission_policy_catalog'), expected),
            'P7 actual class or complete frozen admission catalog changed.')
    global_profile = expected['catalog']['profile']
    require(all(same_execution_identity(global_profile[name], runtime.get(name))
                for name in ('minimum_similarity', 'minimum_query_similarity'))
            and same_execution_identity(runtime.get('minimum_pair_score'), PAIR_SCORE_CUTOFF)
            and runtime.get('minimum_pair_score_hex') == PAIR_SCORE_CUTOFF_HEX
            and same_execution_identity(runtime.get('joint_pair_protocol'), joint_runtime_protocol())
            and not {'minimum_concept_coverage', 'concept_coverage_protocol',
                     'diagnostic_concept_coverage_override', 'minimum_atomic_coverage',
                     'atomic_coverage_protocol'}.intersection(runtime),
            'P7 replaced admission must not claim an executed atom/context gate.')
    require(all(runtime.get(name) is False for name in ('diagnostic_threshold_override',
                'diagnostic_query_similarity_override', 'diagnostic_numeric_evidence'))
            and runtime.get('diagnostic_score_observation', False) is False
            and runtime.get('minimum_prominence') is None and runtime.get('diagnostic_numeric_cutoff') is None,
            'P7 receipt contains a diagnostic override.')
    require(same_execution_identity(report.get('passive_rank_measurement'), {
        'mechanism': 'existing-patch.object-wraps-rank',
        'purpose': 'call-count-and-explicit-edition-intent-only',
        'rank_calls_per_semantic_case': 1, 'score_observers': 0,
        'behavior_replacement': False, 'included_in_search_timing': True}),
        'P7 receipt must disclose the unchanged passive ordinary rank measurement.')
    hashes = report.get('module_sha256')
    required = ('carr_library.semantic_p7_runtime', 'carr_library.semantic_p7',
                'carr_library.semantic_p7_registry', 'carr_library.semantic_p5_runtime',
                'carr_library.semantic_p5', 'carr_library.semantic_p5_registry',
                'carr_library.semantic_p4',
                'carr_library.search.semantic_atomic_coverage')
    require(type(hashes) is dict and all(type(hashes.get(name)) is str
            and len(hashes[name]) == 64 and all(character in '0123456789abcdef' for character in hashes[name])
            for name in required), 'P7 runtime/resource module identity is missing.')
    verify_p7_resources(report)
    return expected


def verify_p8_resources(report):
    """Pure shared binding of BOTH ordinary resources, with no model access.

    Paths document the actual call and never authorize a source or replace the
    two immutable manifests. Their equality across reports is checked by the
    qualification orchestrator, independently of the temporary library paths.
    """
    from carr_library.semantic import APPROVED_MANIFEST
    from carr_library.semantic_cache import model_identity
    from carr_library import semantic_p8 as joint, semantic_p8_registry as registry

    require(type(report) is dict
            and same_execution_identity(report.get('model'), APPROVED_MANIFEST)
            and report.get('model_identity') == model_identity(APPROVED_MANIFEST)
            and report.get('model_after_verified') is True
            and same_execution_identity(report.get('pair_model'), registry.manifest())
            and report.get('pair_model_identity') == registry.manifest_identity()
            and report.get('pair_model_after_verified') is True,
            'P8 receipt must authenticate both exact model resources before and after execution.')
    from carr_library.semantic_p8_runtime import pair_graph_contract
    graph = joint.validate_graph_contract(report.get('pair_graph_contract'))
    require(same_execution_identity(graph, pair_graph_contract()),
            'P8 graph ABI differs from the first hash-pinned derived-resource execution.')
    paths = report.get('model_resource_paths')
    require(type(paths) is dict and set(paths) == {'whole_query', 'joint_pair'},
            'P8 requires two explicitly identified local resource paths.')
    for value in paths.values():
        require(type(value) is str and 0 < len(value) <= 4096
                and all(character.isprintable() for character in value)
                and not value.startswith(('\\\\', '//'))
                and (PureWindowsPath(value).is_absolute() or PurePosixPath(value).is_absolute())
                and '..' not in PureWindowsPath(value).parts and '..' not in PurePosixPath(value).parts,
                'P8 resource path is missing or not an absolute unambiguous local path.')
    windows = [PureWindowsPath(value).is_absolute() for value in paths.values()]
    require(windows[0] == windows[1], 'P8 resource directories must belong to one local path syntax.')
    path_type = PureWindowsPath if windows[0] else PurePosixPath
    require(path_type(paths['whole_query']) != path_type(paths['joint_pair']),
            'P8 model roles cannot share one resource directory.')
    versions = report.get('versions')
    require(type(versions) is dict and set(versions) == {'fastembed', *joint.RUNTIME_VERSIONS}
            and versions.get('fastembed') == '0.9.1'
            and all(versions.get(name) == value for name, value in joint.RUNTIME_VERSIONS.items()),
            'P8 two-resource runtime versions changed.')
    return {name: report[name] for name in ('model', 'model_identity', 'model_after_verified',
        'pair_model', 'pair_model_identity', 'pair_model_after_verified', 'pair_graph_contract', 'model_resource_paths')}


def verify_p8_admission_catalog(report):
    from carr_library.semantic_p8_runtime import (
        PAIR_SCORE_CUTOFF, PAIR_SCORE_CUTOFF_HEX, admission_policy_catalog, joint_runtime_protocol)

    runtime = report.get('runtime_profile')
    expected = admission_policy_catalog()
    require(type(runtime) is dict and runtime.get('admission_generation') == 'p8'
            and report.get('candidate_class') == 'carr_library.semantic_p8_runtime.P8OfflineSemanticRanker'
            and report.get('semantic_status') == 'EXECUTED'
            and runtime.get('requested_provider') == 'CPUExecutionProvider'
            and type(runtime.get('threads')) is int and runtime['threads'] == 2
            and runtime.get('gpu_qualification') == 'NOT_RUN'
            and same_execution_identity(runtime.get('admission_policy_catalog'), expected),
            'P8 actual class or complete frozen admission catalog changed.')
    global_profile = expected['catalog']['profile']
    require(all(same_execution_identity(global_profile[name], runtime.get(name))
                for name in ('minimum_similarity', 'minimum_query_similarity'))
            and same_execution_identity(runtime.get('minimum_pair_score'), PAIR_SCORE_CUTOFF)
            and runtime.get('minimum_pair_score_hex') == PAIR_SCORE_CUTOFF_HEX
            and same_execution_identity(runtime.get('joint_pair_protocol'), joint_runtime_protocol())
            and not {'minimum_concept_coverage', 'concept_coverage_protocol',
                     'diagnostic_concept_coverage_override', 'minimum_atomic_coverage',
                     'atomic_coverage_protocol'}.intersection(runtime),
            'P8 replaced admission must not claim an executed atom/context gate.')
    require(all(runtime.get(name) is False for name in ('diagnostic_threshold_override',
                'diagnostic_query_similarity_override', 'diagnostic_numeric_evidence'))
            and runtime.get('diagnostic_score_observation', False) is False
            and runtime.get('minimum_prominence') is None and runtime.get('diagnostic_numeric_cutoff') is None,
            'P8 receipt contains a diagnostic override.')
    require(same_execution_identity(report.get('passive_rank_measurement'), {
        'mechanism': 'existing-patch.object-wraps-rank',
        'purpose': 'call-count-and-explicit-edition-intent-only',
        'rank_calls_per_semantic_case': 1, 'score_observers': 0,
        'behavior_replacement': False, 'included_in_search_timing': True}),
        'P8 receipt must disclose the unchanged passive ordinary rank measurement.')
    hashes = report.get('module_sha256')
    required = ('carr_library.semantic_p8_runtime', 'carr_library.semantic_p8',
                'carr_library.semantic_p8_registry', 'carr_library.semantic_p5_runtime',
                'carr_library.semantic_p5', 'carr_library.semantic_p5_registry',
                'carr_library.semantic_p4',
                'carr_library.search.semantic_atomic_coverage')
    require(type(hashes) is dict and all(type(hashes.get(name)) is str
            and len(hashes[name]) == 64 and all(character in '0123456789abcdef' for character in hashes[name])
            for name in required), 'P8 runtime/resource module identity is missing.')
    verify_p8_resources(report)
    return expected


def verify(raw, report, *, selection_raw=None):
    require(type(report) is dict, 'Invalid receipt object.')
    # Historical receipts were produced before ordering became selectable.
    # Missing means the original work-diversity order, never relevance order.
    ranking = report.get('ranking', 'diverse')
    require(type(ranking) is str and ranking in ('diverse', 'relevance'),
            'Invalid ranking identity.')
    verify_coverage_profile(report)
    admission_catalog = verify_admission_catalog(report)
    docs, queries, works = load_gold(raw, with_works=True)
    identities = tuple(docs)
    selections = load_selections(selection_raw, raw, docs, queries)
    scoped_fields = {'selection_sha256', 'selected_edition_ordinals'}
    if selections is None:
        require(not scoped_fields.intersection(report),
                'Scoped receipt requires its exact selection sidecar.')
    else:
        ordinals = {identity: i for i, identity in enumerate(identities, 1)}
        expected = [ordinals[key] if key is not None else None for key in selections]
        require(report.get('selection_sha256') == sha256(selection_raw).hexdigest()
                and same_execution_identity(report.get('selected_edition_ordinals'), expected),
                'Selection receipt identity mismatch.')
    require(report.get('schema') == 'carr-retrieval-evaluation/1'
            and report.get('ranking_evidence') == 'FIXTURE_DOCUMENT_ORDINALS_V1',
            'Ranking evidence missing or unsupported.')
    require(report.get('fixture_sha256') == sha256(raw).hexdigest()
            and same(report.get('documents'), len(docs)), 'Fixture identity mismatch.')
    # Historical V1 receipts predate grouping evidence. New receipts and all
    # V2 receipts must bind the complete explicit group layout, not merely
    # the number of documents or their texts.
    grouping_fields = {'fixture_schema', 'fixture_work_count', 'document_work_ordinals'}
    if works or grouping_fields.intersection(report):
        groups, ordinals = {}, []
        for identity in identities:
            title = works.get(identity, (identity, None))[0]
            groups.setdefault(title, len(groups) + 1)
            ordinals.append(groups[title])
        expected_schema = 'carr-retrieval-gold/2' if works else 'carr-retrieval-gold/1'
        require(report.get('fixture_schema') == expected_schema
                and same(report.get('fixture_work_count'), len(groups))
                and same_execution_identity(report.get('document_work_ordinals'), ordinals),
                'Fixture work grouping mismatch.')
    k = report.get('k')
    require(type(k) is int and 1 <= k <= 20, 'Invalid cutoff.')
    modes = report.get('executed_modes')
    require(modes in (['thematic'], ['thematic', 'semantic'])
            and type(report.get('modes')) is dict and set(report['modes']) == set(modes)
            and report.get('semantic_status') == ('EXECUTED' if 'semantic' in modes else 'NOT_RUN'),
            'Mode evidence mismatch.')
    evidence = {}
    rankings = {}
    for mode in modes:
        data = report['modes'][mode]
        require(type(data) is dict, 'Invalid mode object.')
        rows = data.get('cases')
        require(type(rows) is list and len(rows) == len(queries), 'Case count mismatch.')
        rankings[mode] = []
        canonical_rows = []
        for i, (row, (lang, _, relevant)) in enumerate(zip(rows, queries), 1):
            require(type(row) is dict, 'Invalid case object.')
            if mode != 'semantic' or admission_catalog is None:
                require('admission_policy' not in row,
                        'Admission case evidence has no semantic policy catalog.')
            else:
                selected = selections[i - 1] if selections is not None else None
                selected_ordinal = identities.index(selected) + 1 if selected is not None else None
                scope = 'selected_edition' if selected is not None else 'catalog'
                expected_policy = {**admission_catalog[scope],
                                   'selected_edition_ordinal': selected_ordinal}
                require(same_execution_identity(row.get('admission_policy'), expected_policy),
                        'Actual case admission policy or explicit selection mismatch.')
            require(same(row.get('ordinal'), i) and row.get('language') == lang,
                    'Case identity mismatch.')
            order = row.get('returned_document_ordinals')
            require(type(order) is list and len(order) <= 100
                    and all(type(n) is int and 1 <= n <= len(docs) for n in order),
                    'Invalid returned document ordinals.')
            if selections is not None and selections[i - 1] is not None:
                require(all(identities[n - 1] == selections[i - 1] for n in order),
                        'Reported ranking escaped the selected edition.')
            require(same(row.get('source_verified_hits'), len(order)), 'Source hit count mismatch.')
            ms = row.get('milliseconds')
            require(finite(ms) and ms >= 0,
                    'Invalid case duration.')
            expected = score([identities[n - 1] for n in order], relevant, k)
            require(all(key in row and same_metric(row[key], value, key)
                        for key, value in expected.items()), 'Case ranking metric mismatch.')
            rankings[mode].append(tuple(order))
            # Never aggregate tolerance-admitted reported scores. Recompute from
            # fixture ranks so the comparison tolerance cannot compound twice.
            canonical_rows.append(dict(language=lang, milliseconds=ms,
                                       source_verified_hits=len(order), **expected))
        require(same_metrics(data.get('overall'), aggregate(canonical_rows)),
                'Overall metrics mismatch.')
        grouped = {lang: aggregate([r for r in canonical_rows if r['language'] == lang])
                   for lang in sorted({q[0] for q in queries})}
        by_language = data.get('by_language')
        require(type(by_language) is dict and by_language.keys() == grouped.keys()
                and all(same_metrics(by_language[lang], metrics)
                        for lang, metrics in grouped.items()), 'Language metrics mismatch.')
        evidence[mode] = source_summary(canonical_rows)
    executed = 'PASS' if all(v['status'] == 'PASS' for v in evidence.values()) else 'NOT_EXERCISED'
    if 'semantic' not in modes:
        evidence['semantic'] = {'status': 'NOT_RUN', 'verified_hits': 0, 'cases_with_hits': 0}
    require(same(report.get('source_evidence'), evidence)
            and report.get('executed_source_checks') == executed
            and report.get('source_checks') == (executed if 'semantic' in modes else 'NOT_RUN'),
            'Source summary mismatch.')
    return rankings


def same_execution_identity(a, b):
    """Exact JSON identity, not tolerant numeric metric comparison."""
    if type(a) is not type(b):
        return False
    if type(a) is dict:
        return (a.keys() == b.keys() and all(type(k) is str for k in a)
                and all(same_execution_identity(v, b[k]) for k, v in a.items()))
    if type(a) is list:
        return len(a) == len(b) and all(same_execution_identity(x, y) for x, y in zip(a, b))
    if type(a) is float:
        return math.isfinite(a) and math.isfinite(b) and a == b
    return (a is None or type(a) in (str, bool, int)) and a == b


def compare_axes(first_raw, first, second_raw, second, *,
                 first_selection_raw=None, second_selection_raw=None):
    docs_a, queries_a, works_a = load_gold(first_raw, with_works=True)
    docs_b, queries_b, works_b = load_gold(second_raw, with_works=True)
    require(list(docs_a.items()) == list(docs_b.items())
            and works_a == works_b
            and [(l, q) for l, q, _ in queries_a] == [(l, q) for l, q, _ in queries_b],
            'Axes have different document or query order/content or work/edition metadata.')
    a = verify(first_raw, first, selection_raw=first_selection_raw)
    b = verify(second_raw, second, selection_raw=second_selection_raw)
    require(first.get('ranking', 'diverse') == second.get('ranking', 'diverse'),
            'Axes have different execution identity: ranking')
    require(same_execution_identity(first.get('selected_edition_ordinals'),
                                    second.get('selected_edition_ordinals')),
            'Axes have different explicit edition selections.')
    # Timing and cache observations are not identity or ranking invariants.
    for key in ('k', 'model_identity', 'model', 'harness_sha256', 'module_sha256',
                'versions', 'runtime_profile', 'executed_modes'):
        require(key in first and key in second and same_execution_identity(first[key], second[key]),
                'Axes have different execution identity: ' + key)
    if first.get('runtime_profile', {}).get('admission_generation') == 'p5':
        require(same_execution_identity(verify_p5_resources(first), verify_p5_resources(second)),
                'Axes have different P5 two-resource execution identity.')
    elif first.get('runtime_profile', {}).get('admission_generation') == 'p6':
        require(same_execution_identity(verify_p6_resources(first), verify_p6_resources(second)),
                'Axes have different P6 two-resource execution identity.')
    elif first.get('runtime_profile', {}).get('admission_generation') == 'p7':
        require(same_execution_identity(verify_p7_resources(first), verify_p7_resources(second)),
                'Axes have different P7 two-resource execution identity.')
    elif first.get('runtime_profile', {}).get('admission_generation') == 'p8':
        require(same_execution_identity(verify_p8_resources(first), verify_p8_resources(second)),
                'Axes have different P8 two-resource execution identity.')
    for mode in a:
        require(same_execution_identity(
                    [row.get('admission_policy') for row in first['modes'][mode]['cases']],
                    [row.get('admission_policy') for row in second['modes'][mode]['cases']]),
                'Axes have different actual case admission policies.')
    return {mode: [i for i, (x, y) in enumerate(zip(a[mode], b[mode]), 1) if x != y]
            for mode in a}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--other-fixture', type=Path)
    parser.add_argument('--other-report', type=Path)
    parser.add_argument('--selections', type=Path)
    parser.add_argument('--other-selections', type=Path)
    args = parser.parse_args()
    if (args.other_fixture is None) != (args.other_report is None):
        parser.error('Supply both other fixture and other report.')
    if args.other_selections is not None and args.other_fixture is None:
        parser.error('--other-selections requires the other fixture and report.')

    def read(path, maximum):
        with path.open('rb') as stream:
            raw = stream.read(maximum + 1)
        require(0 < len(raw) <= maximum, 'Input size outside bound.')
        return raw

    def report(path):
        data = json.loads(read(path, 4 * 1024 * 1024), object_pairs_hook=unique_object)
        require(type(data) is dict, 'Invalid receipt object.')
        return data

    raw, receipt = read(args.fixture, 1024 * 1024), report(args.report)
    selections = read(args.selections, 1024 * 1024) if args.selections else None
    ranks = verify(raw, receipt, selection_raw=selections)
    result = {'ranking_metrics': 'MATCH', 'cases': {m: len(r) for m, r in ranks.items()},
              'ranking': receipt.get('ranking', 'diverse'),
              'engine_execution': 'NOT_REVERIFIED', 'source_integrity': 'NOT_REVERIFIED'}
    if args.other_fixture is not None:
        differences = compare_axes(raw, receipt, read(args.other_fixture, 1024 * 1024),
                                   report(args.other_report), first_selection_raw=selections,
                                   second_selection_raw=(read(args.other_selections, 1024 * 1024)
                                                         if args.other_selections else None))
        result['different_rank_ordinals'] = differences
        result['axis_rank_identity'] = 'DIFFERENT' if any(differences.values()) else 'MATCH'
    print(json.dumps(result, allow_nan=False))
    if result.get('axis_rank_identity') == 'DIFFERENT':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
