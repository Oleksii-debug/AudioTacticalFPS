"""Bind the fixed P8 REGRESSION_ONLY campaign without running a model.

Read original reports only. Existing arithmetic, label axes and quality limits
remain authoritative. Historical v4 and v5 are exposed; no output here accepts D12-B,
Plan 6 or the product. This module has no evaluation or replay entry point.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import subprocess

from evaluate_retrieval import load_gold, unique_object
from project_retrieval_intents import project
import qualify_independent_retrieval as independent
import qualify_legacy_retrieval as legacy
from retrieval_quality_contract import audit
from verify_retrieval_receipt import compare_axes, same_execution_identity as same, verify


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = 'res11-p8-regression-qualification/1'
PREFLIGHT_SCHEMA = 'res11-p8-regression-preflight/1'
PASS = 'REGRESSION_ONLY_CRITERIA_PASS_PENDING_INDEPENDENT_EXECUTION_REVIEW'
PREFLIGHT_NAME = 'p8-frozen-preflight.json'
REPLAY_NAME = 'selected-product-replay.json'
PROTOCOL_PATH = 'docs/evidence/res11-plan6-remediation-20261209/p8-regression-qualification-protocol.json'
PROTOCOL_SHA256 = "bef773bb7cd04ea32f2717c59e5f772ef1b66288749338a5162e58222a91c24a"
P7_INTAKE_PATH = 'docs/release-control/evidence/plan6-first-p7-ordinary-20261209/root-intake.json'
P7_INTAKE_SHA256 = 'bd89f9e17e21f91b2f30f316eac8b657fc14ac29cab358999ea0f072c6922aaf'
HISTORICAL_SOURCE = '029cf0d5b2d96f5f927485bd6c7d32fbc23bdf66'
V4_REGISTRY_SHA256 = '2933f6d46542eb0dfe0770924557f1e7e8a87d649c478570059f45079b03a8fc'
V4_PROVENANCE_PATH = ('docs/evidence/res11-plan6-remediation-20261209/retrieval-v4/'
                      'author-originals/retrieval-v4-provenance.json')
V4_PROVENANCE_SHA256 = '0a5fb7b471663f77d9968afbcdf856b701554a7e2a3fa1e204583f0612868bff'
V5_REGISTRY_NAME = 'plan6_independent_v5_registry.json'
V5_REGISTRY_SHA256 = 'c86bbacb6c721ecb08e7772fb382be14e5b41353ba6340e17eef34aa2818861a'
V5_RUNTIME_FREEZE_SOURCE = '6030c98dddf6d07d7bf4343df255c0a8d13dbd9d'
V5_ORIGINAL_SOURCE = '95b4b0830f81cbb51fa653e390805137f19f9345'
V5_PROVENANCE_PATH = 'docs/acceptance/res11-source-phrase-boundaries-20261209/successor-protocol.json'
V5_PROVENANCE_SHA256 = '7cd572ee49c47fa38effa5911632c6fb399a947d3af5f7d0b5761e859daf50ee'
V5_LABEL_REVIEW_PATH = 'docs/acceptance/res11-source-phrase-boundaries-20261209/independent-v5-label-review.json'
V5_LABEL_REVIEW_SHA256 = '08f74d22805097128a44f76f580750f8993b3b9602386d794c352617b53ad7db'
V5_COHORTS = {
    'topic': ('plan6_independent_v5_topic.json',
              '09542528f0eb702652666e93349f8db14c6fb0a490a5bf50c4006ae0c709f8b3'),
    'selected': ('plan6_independent_v5_selected.json',
                 '7d042544be2c09d935dfd5af5c9f35ca7b446a9c1d613c5ea75985c9672a47b5'),
    'selection': ('plan6_independent_v5_selected_selections.json',
                  '2c48b14abdad9497d56a44a4d18a3c49045cbbee6a1444c912103a5408b79170'),
}
HISTORICAL_ROLES = ('regression', 'regression-v2', 'regression-v3', 'independent')
ROLES = (*HISTORICAL_ROLES, 'regression-v5')
EXPOSURES = dict(zip(ROLES, ('exposed-v1', 'exposed-v2', 'exposed-v3', 'exposed-v4', 'exposed-v5')))
LEGACY_AXES = ('gold', 'holdout-topic', 'holdout-answer', 'frozen-topic', 'frozen-answer')
HISTORICAL_COHORT_AXES = tuple(role + '-' + scope for role in HISTORICAL_ROLES for scope in ('topic', 'selected'))
COHORT_AXES = tuple(role + '-' + scope for role in ROLES for scope in ('topic', 'selected'))
QUALITY_AXES = (*LEGACY_AXES, *COHORT_AXES)
PRIMARY_REPORTS = {
    'retrieval-concept-calibration.json': ('concept-calibration', 'diverse'),
    **{'retrieval-' + axis + '-' + ranking + '.json': (axis, ranking)
       for ranking in ('diverse', 'relevance') for axis in LEGACY_AXES},
    **{'retrieval-' + axis + '.json': (axis, 'diverse') for axis in COHORT_AXES},
}
RESOURCE_IDENTITY_FIELDS = ('model', 'model_identity', 'model_after_verified',
                            'pair_model', 'pair_model_identity', 'pair_model_after_verified',
                            'pair_graph_contract', 'model_resource_paths')
IDENTITY_FIELDS = ('model', 'model_identity', 'harness_sha256', 'module_sha256',
                   'versions', 'runtime_profile', 'executed_modes', 'candidate_class',
                   'model_after_verified', 'pair_model', 'pair_model_identity',
                   'pair_model_after_verified', 'pair_graph_contract', 'model_resource_paths')
MAX_REPORT = 4 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path, maximum=1024 * 1024):
    with path.open('rb') as stream:
        raw = stream.read(maximum + 1)
    require(0 < len(raw) <= maximum, 'Input outside the declared byte bound: ' + path.name)
    return raw


def decode(raw):
    def invalid_constant(value):
        raise ValueError('Nonfinite JSON constant: ' + value)
    def finite_number(value):
        number = float(value)
        require(math.isfinite(number), 'Nonfinite JSON number.')
        return number
    value = json.loads(raw, object_pairs_hook=unique_object, parse_constant=invalid_constant,
                       parse_float=finite_number)
    require(type(value) is dict, 'A receipt must be one JSON object.')
    return value


def execution_context():
    # GitHub supplies this value. No argument or fallback may relabel a rerun.
    require(os.environ.get('GITHUB_RUN_ATTEMPT') == '1',
            'Only the first workflow attempt is eligible for this qualification.')
    return {'workflow_run_id': os.environ.get('GITHUB_RUN_ID'),
            'workflow_job': os.environ.get('GITHUB_JOB'), 'workflow_attempt': 1}


def bind_source(root, expected_source):
    context = execution_context()
    require(type(expected_source) is str and re.fullmatch(r'[0-9a-f]{40}', expected_source),
            'An exact source commit is required.')
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    require(actual == expected_source, 'The checkout differs from the declared source.')
    # Generated artifacts live outside these source directories. Reject tracked
    # changes anywhere, and untracked code/fixtures/protocols in the guarded paths.
    subprocess.check_call(['git', 'diff', '--quiet', 'HEAD', '--'], cwd=root)
    dirty = subprocess.check_output(['git', 'status', '--porcelain', '--untracked-files=all',
        '--', 'src', 'scripts', 'tests', 'packaging', 'docs', '../.github/workflows'],
        cwd=root, text=True)
    require(not dirty.strip(), 'The qualification checkout has dirty source or proof inputs.')
    trees = {name: subprocess.check_output(['git', 'rev-parse', 'HEAD:' + path],
                  cwd=root, text=True).strip()
             for name, path in (('src', 'carr-library/src'), ('scripts', 'carr-library/scripts'),
                ('tests', 'carr-library/tests'), ('packaging', 'carr-library/packaging'),
                ('workflows', '.github/workflows'))}
    return {'source_commit': actual, 'trees': trees, **context}


def bind_fixed_inputs(root, expected_source, files):
    inventory = {}
    for relative, raw in sorted(files.items()):
        committed = subprocess.check_output(
            ['git', 'cat-file', 'blob', expected_source + ':carr-library/' + relative],
            cwd=root, stderr=subprocess.PIPE)
        require(raw == committed, 'Fixed input differs from the current committed bytes: ' + relative)
        inventory[relative] = sha256(raw).hexdigest()
    return inventory


def load_exposed_v5(fixed):
    """Bind existing V5 originals as exposed history, never a fresh cohort."""
    registry_raw = fixed('tests/search/fixtures/' + V5_REGISTRY_NAME, 65536)
    require(sha256(registry_raw).hexdigest() == V5_REGISTRY_SHA256,
            'The original exposed V5 registry changed.')
    registry = decode(registry_raw)
    require(set(registry) == {'schema', 'runtime_freeze_source', 'cohorts'}
            and registry['schema'] == 'carr-independent-retrieval-cohort-freeze/1'
            and registry['runtime_freeze_source'] == V5_RUNTIME_FREEZE_SOURCE
            and same(registry['cohorts'], {key: {'file': name, 'sha256': digest}
                     for key, (name, digest) in V5_COHORTS.items()}),
            'The exposed V5 registry does not bind its exact original author freeze.')
    provenance_raw = fixed(V5_PROVENANCE_PATH, 65536)
    review_raw = fixed(V5_LABEL_REVIEW_PATH, 65536)
    require(sha256(provenance_raw).hexdigest() == V5_PROVENANCE_SHA256
            and sha256(review_raw).hexdigest() == V5_LABEL_REVIEW_SHA256,
            'The exposed V5 provenance or independent label review changed.')
    provenance, review = decode(provenance_raw), decode(review_raw)
    require(provenance.get('schema') == 'carr-source-boundary-successor-protocol/1'
            and provenance.get('runtime_freeze_source') == V5_RUNTIME_FREEZE_SOURCE
            and provenance.get('policy_sha256') == independent.POLICY_SHA256
            and provenance.get('independent_registry') == {
                'file': V5_REGISTRY_NAME, 'sha256': V5_REGISTRY_SHA256}
            and provenance.get('independent_cohort_sha256') == {
                key: digest for key, (_, digest) in V5_COHORTS.items()}
            and provenance.get('independent_label_review', {}).get('file') == V5_LABEL_REVIEW_PATH
            and provenance['independent_label_review'].get('sha256') == V5_LABEL_REVIEW_SHA256
            and review.get('schema') == 'carr-independent-retrieval-label-review/1'
            and review.get('runtime_freeze_source') == V5_RUNTIME_FREEZE_SOURCE
            and review.get('unchanged_policy_sha256') == independent.POLICY_SHA256
            and review.get('labels_passed') == 72 and review.get('labels_failed') == 0
            and review.get('unresolved_authoring_ambiguities') == [],
            'The exposed V5 original provenance and review are inconsistent.')
    records = {row['path']: row for row in review['input_artifacts']}
    for name, digest in ((V5_REGISTRY_NAME, V5_REGISTRY_SHA256), *V5_COHORTS.values()):
        require(records.get(name, {}).get('sha256') == digest,
                'The exposed V5 label review binds a different original artifact.')
    return dict(V5_COHORTS), {
        'classification': 'HISTORY_EXPOSED_REGRESSION',
        'historical_input_source': V5_ORIGINAL_SOURCE,
        'historical_workflow_run_id': 48420576918,
        'historical_runtime_freeze_source': V5_RUNTIME_FREEZE_SOURCE,
        'registry_sha256': V5_REGISTRY_SHA256,
        'provenance_sha256': V5_PROVENANCE_SHA256,
        'label_review_sha256': V5_LABEL_REVIEW_SHA256,
        'cohort_sha256': {key: digest for key, (_, digest) in V5_COHORTS.items()},
        'separate_author_files': 'Hashes retained in original label review; separate author-provenance and author-label-review bytes are not present in the original 95b4b083 tree.',
        'original_labels_rewritten': False, 'fresh_cohort_credit': False,
    }


def load_inputs(root):
    require(tuple(legacy.ALL_AXES) == LEGACY_AXES
            and tuple(independent.COHORT_REPORT_AXES) == HISTORICAL_COHORT_AXES
            and tuple(independent.REQUIRED_REPORT_AXES) == (*LEGACY_AXES, *HISTORICAL_COHORT_AXES),
            'The thirteen original historical report axes changed.')
    files = {}

    def fixed(relative, maximum=1024 * 1024):
        raw = read(root / relative, maximum)
        files[relative] = raw
        return raw

    def fixture(name):
        return fixed('tests/search/fixtures/' + name)

    protocol_raw = fixed(PROTOCOL_PATH, 65536)
    require(sha256(protocol_raw).hexdigest() == PROTOCOL_SHA256,
            'The fixed P8 qualification protocol changed.')
    protocol = decode(protocol_raw)
    require(protocol.get('schema') == 'res11-p8-regression-qualification-protocol/1'
            and protocol.get('scope') == 'REGRESSION_ONLY' and protocol.get('fresh_cohorts') == 0
            and protocol.get('primary_reports') == list(PRIMARY_REPORTS)
            and protocol.get('quality_reports') == ['retrieval-' + a + '.json' for a in QUALITY_AXES],
            'The qualification protocol has different scope or report inventory.')
    p7_raw = fixed(P7_INTAKE_PATH)
    require(sha256(p7_raw).hexdigest() == P7_INTAKE_SHA256,
            'The complete original P7 ordinary failure changed.')
    p7 = decode(p7_raw)
    require(p7['schema'] == 'res11-p7-first-ordinary-original-intake/1'
            and p7['status'] == 'COMPLETE_ORIGINAL_BYTES_VERIFIED'
            and p7['original']['source'] == '8812860db7ba03cc9dc9fe213017eabbeba1bf50'
            and p7['original']['run'] == 48468655819 and p7['original']['attempt'] == 1
            and p7['original']['conclusion'] == 'failure'
            and p7['original_quality']['status'] == 'FAIL'
            and p7['original_quality']['failure_count'] == 8
            and p7['original_quality']['ordinary_replay']['prediction_mismatches'] == [132, 336]
            and p7['original_model_outputs_replaced'] is False,
            'The P7 first ordinary failure must remain unchanged history.')
    p7_history = dict(protocol['preserved_p7_first_execution'],
                      classification='HISTORY_EXPOSED_FAILURE', intake_sha256=P7_INTAKE_SHA256)
    policy_raw = fixture('plan6_acceptance_policy_v1.json')
    policy = independent.load_policy(policy_raw)
    reference = legacy.load_reference(fixture('res11_qualified_3606_reference.json'))
    registry_raw = fixture(independent.FRESH_REGISTRY_NAME)
    require(sha256(registry_raw).hexdigest() == V4_REGISTRY_SHA256,
            'The original historical v4 registry changed.')
    # Reuse only the historical registry validator. Never invoke the old
    # bind_fresh_source_inputs function against the new P8 runtime.
    v4 = independent.load_fresh_cohorts(registry_raw)
    provenance_raw = fixed(V4_PROVENANCE_PATH, 65536)
    require(sha256(provenance_raw).hexdigest() == V4_PROVENANCE_SHA256,
            'The original historical v4 author/source provenance changed.')
    provenance = decode(provenance_raw)
    require(provenance.get('schema') == 'plan6-independent-retrieval-provenance/1'
            and provenance['implementation_freeze']['commit'] == independent.FRESH_RUNTIME_SOURCE
            and provenance['retrieval_policy_sha256'] == independent.POLICY_SHA256,
            'Historical v4 source or policy provenance is inconsistent.')
    v5, v5_history = load_exposed_v5(fixed)
    specifications = dict(zip(ROLES, (independent.COHORTS, independent.EXPOSED_V2_COHORTS,
                                      independent.EXPOSED_V3_COHORTS, v4, v5)))
    cohorts = {role: {key: fixture(spec[0]) for key, spec in specs.items()}
               for role, specs in specifications.items()}
    layouts = {role: independent.verify_cohorts(cohorts[role], policy, cohorts=specs)
               for role, specs in specifications.items()}
    records = {Path(row['path']).name: row for row in provenance['artifact_records']}
    for key, artifact in (('topic', 'retrieval-v4-topic.json'),
                          ('selected', 'retrieval-v4-selected.json'),
                          ('selection', 'retrieval-v4-selection.json')):
        raw = cohorts['independent'][key]
        require(records[artifact]['sha256'] == sha256(raw).hexdigest()
                and records[artifact]['bytes'] == len(raw),
                'Historical v4 authored source bytes differ from their recorded provenance.')
    dual = fixture('res11_uk_morphology_revision_holdout_20261205.json')
    legacy_raws = {
        'gold': fixture('res11_retrieval_gold_v1.json'),
        'holdout-topic': project(dual, 'topic')[0],
        'holdout-answer': project(dual, 'answer')[0],
        'frozen-topic': fixture('retrieval_edition_unseen_topic_uk_en_sk.json'),
        'frozen-answer': fixture('retrieval_edition_unseen_answer_uk_en_sk.json'),
    }
    for axis, raw in legacy_raws.items():
        require(sha256(raw).hexdigest() == reference['axes'][axis]['fixture_sha256'],
                'A fixed legacy input or projection changed: ' + axis)
    calibration = fixture('res11_threshold_calibration_uk_en_sk.json')
    history = {
        'classification': 'HISTORY_EXPOSED_REGRESSION',
        'historical_input_source': HISTORICAL_SOURCE,
        'historical_runtime_freeze_source': independent.FRESH_RUNTIME_SOURCE,
        'registry_sha256': V4_REGISTRY_SHA256, 'provenance_sha256': V4_PROVENANCE_SHA256,
        'cohort_sha256': {key: spec[1] for key, spec in v4.items()},
    }
    return {'files': files, 'policy': policy, 'reference': reference,
            'cohorts': cohorts, 'specifications': specifications, 'layouts': layouts,
            'legacy': legacy_raws, 'calibration': calibration, 'history': history,
            'history_v5': v5_history, 'history_p7': p7_history}


def replay_driver(root):
    import replay_p8_selected_development as replay
    require(root.resolve() == replay.ROOT.resolve(),
            'The replay metadata helper belongs to a different checkout.')
    return replay


def preflight_extra_queries(raws):
    from carr_library.search import thematic
    scopes, failures = {}, []
    for name, raw in raws.items():
        _, queries, _ = load_gold(raw, with_works=True)
        counts = []
        for ordinal, (_, query, _) in enumerate(queries, 1):
            try:
                groups = thematic._groups(query)
                require(bool(groups), 'No production search concept.')
                counts.append(len(groups))
            except ValueError as exc:
                failures.append(name + '/query-' + str(ordinal) + ': ' + str(exc))
        scopes[name] = {'fixture_sha256': sha256(raw).hexdigest(),
                        'query_count': len(queries), 'concept_counts': counts}
    require(not failures, 'Fixed legacy/calibration query admission failed: ' + '; '.join(failures))
    return {'status': 'PASS', 'parser': 'carr_library.search.thematic._groups',
            'model_execution': 'NOT_EXECUTED', 'scopes': scopes,
            'total_queries': sum(row['query_count'] for row in scopes.values())}


def preflight_cohort_queries(raws):
    """Apply the same production parser once to all ten exposed scopes."""
    require(type(raws) is dict and set(raws) == set(COHORT_AXES),
            'All ten cohort scopes are required for admission preflight.')
    scopes, failures = {}, []
    for role in ROLES:
        pair = {scope: raws[role + '-' + scope] for scope in ('topic', 'selected')}
        try:
            counts, concepts = independent.verify_product_query_admission(pair, with_concepts=True)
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



def preflight(root, expected_source):
    source = bind_source(root, expected_source)
    inputs = load_inputs(root)
    committed = bind_fixed_inputs(root, expected_source, inputs['files'])
    cohort_queries = preflight_cohort_queries({
        role + '-' + scope: raws[scope] for role, raws in inputs['cohorts'].items()
        for scope in ('topic', 'selected')})
    legacy_queries = preflight_extra_queries(
        {**inputs['legacy'], 'concept-calibration': inputs['calibration']})
    replay = replay_driver(root)
    ordinary = replay.preflight(expected_source)
    require(ordinary.get('schema') == 'res11-p8-selected-preflight/1'
            and ordinary.get('status') == 'PASS_PRE_MODEL'
            and ordinary.get('source_commit') == expected_source
            and type(ordinary.get('model_instances')) is int and ordinary['model_instances'] == 0
            and ordinary.get('expected_scopes') == 384
            and ordinary.get('quality_acceptance') == 'NOT_ASSESSED'
            and ordinary.get('production_activation') is False
            and ordinary.get('master_fixture_sha256') == sha256(inputs['calibration']).hexdigest(),
            'The ordinary P8 replay preflight has different frozen input/source metadata.')
    require(same(bind_source(root, expected_source), source),
            'Source or workflow context changed during preflight.')
    return {'schema': PREFLIGHT_SCHEMA, 'status': 'PASS_PRE_MODEL',
            'scope': 'REGRESSION_ONLY', 'fresh_cohorts': 0,
            'source': source, 'protocol_sha256': PROTOCOL_SHA256,
            'policy_sha256': independent.POLICY_SHA256,
            'legacy_reference_sha256': legacy.REFERENCE_SHA256,
            'fixed_input_sha256': committed, 'historical_v4': inputs['history'],
            'historical_v5': inputs['history_v5'], 'historical_p7': inputs['history_p7'],
            'cohort_layouts': inputs['layouts'], 'cohort_query_admission': cohort_queries,
            'legacy_and_calibration_query_admission': legacy_queries,
            'ordinary_replay_preflight': ordinary,
            'required_primary_reports': list(PRIMARY_REPORTS),
            'required_quality_reports': ['retrieval-' + axis + '.json' for axis in QUALITY_AXES],
            'model_instances': 0, 'model_calls': 0, 'production_activation': False,
            'd12_b_acceptance': 'NOT_DECIDED', 'whole_plan_acceptance': 'NOT_DECIDED'}


def read_artifacts(directory):
    names = set(PRIMARY_REPORTS)
    names.update('retrieval-' + axis + '.json' for axis in QUALITY_AXES)
    names.update((PREFLIGHT_NAME, REPLAY_NAME, 'firewall-before.json',
                  'firewall-after.json', 'firewall-cleanup.json'))
    raws = {name: read(directory / name, 65536 if name.startswith('firewall-') else MAX_REPORT)
            for name in sorted(names)}
    for axis in LEGACY_AXES:
        require(raws['retrieval-' + axis + '.json'] ==
                raws['retrieval-' + axis + '-diverse.json'],
                'Legacy alias differs from the original diverse bytes: ' + axis)
    records = {name: decode(raw) for name, raw in raws.items()}
    return raws, records


def fixture_for(inputs, axis):
    if axis == 'concept-calibration':
        return inputs['calibration'], None
    if axis in LEGACY_AXES:
        return inputs['legacy'][axis], None
    role, scope = axis.rsplit('-', 1)
    raws = inputs['cohorts'][role]
    return raws[scope], raws['selection'] if scope == 'selected' else None


def bind_all_primary(primary, quality_reports):
    require(set(primary) == set(PRIMARY_REPORTS) and set(quality_reports) == set(QUALITY_AXES),
            'Every original primary and quality report is required.')
    reference = quality_reports['gold']
    result = {}
    for name, (axis, ranking) in PRIMARY_REPORTS.items():
        report = primary[name]
        require(report.get('ranking') == ranking and type(report.get('k')) is int and report['k'] == 5
                and report.get('semantic_status') == 'EXECUTED'
                and report.get('source_evidence', {}).get('semantic', {}).get('status') == 'PASS'
                and all(key in report and key in reference and same(report[key], reference[key])
                        for key in IDENTITY_FIELDS),
                'A primary result has a different ordinary P8 execution identity: ' + name)
        result[name] = {'axis': axis, 'ranking': ranking, 'identity': 'MATCH',
                        'source_evidence': report['source_evidence'],
                        'aggregate_source_checks': report['source_checks']}
    return {'status': 'MATCH', 'primary_report_count': len(result), 'reports': result}



def bind_p8_resources(report):
    # The same pure validator authenticates the ordinary replay and every
    # calibration/relevance/cohort report. It does not construct a model.
    from verify_retrieval_receipt import verify_p8_resources
    return verify_p8_resources(report)


def bind_all_p8_resources(primary, ordinary_report):
    reference = bind_p8_resources(primary['retrieval-gold-diverse.json'])
    identities = {}
    for name in PRIMARY_REPORTS:
        current = bind_p8_resources(primary[name])
        require(same(current, reference),
                'Primary P8 two-resource identity differs: ' + name)
        identities[name] = 'MATCH'
    require(same(bind_p8_resources(ordinary_report), reference),
            'Ordinary replay P8 two-resource identity differs from the twenty-one evaluations.')
    return {'status': 'MATCH', 'primary_report_count': 21, 'ordinary_replay_count': 1,
            'identity': reference, 'reports': identities}


def check_paired_rankings(inputs, primary):
    results = {}
    for ranking in ('diverse', 'relevance'):
        for prefix in ('holdout', 'frozen'):
            first, second = prefix + '-topic', prefix + '-answer'
            differences = compare_axes(inputs['legacy'][first],
                primary['retrieval-' + first + '-' + ranking + '.json'],
                inputs['legacy'][second],
                primary['retrieval-' + second + '-' + ranking + '.json'])
            require(not any(differences.values()),
                    'Legacy label axes changed the actual ' + ranking + ' ranking: ' + prefix)
            results[prefix + '-' + ranking] = {
                'axis_rank_identity': 'MATCH', 'different_rank_ordinals': differences}
    return results


def calibration_decision(raw, report):
    # The unchanged earlier workflow gate:12 positive/12 negative, uk/en/sk,
    # recall/MRR1 overall and per language, and no more than3/12 negative hits.
    verify(raw, report)
    require('development_memory_overrides' not in report,
            'The calibration cannot use development-memory overrides.')
    metrics = report['modes']['semantic']
    row = metrics['overall']
    failures = []
    if row['positive_queries'] != 12 or row['negative_queries'] != 12:
        failures.append('Calibration query counts changed.')
    if set(metrics['by_language']) != {'uk', 'en', 'sk'}:
        failures.append('Calibration language scope changed.')
    for language, values in [('overall', row), *metrics['by_language'].items()]:
        if values['recall'] != 1 or values['mrr'] != 1:
            failures.append(language + ': the frozen candidate lost positive recall or MRR.')
    if row['negative_false_positive_rate'] > 3 / 12 + 1e-12:
        failures.append('The full product path did not confirm the calibration improvement.')
    return {'schema': 'carr-concept-calibration-confirmation/1',
            'status': 'FAIL' if failures else 'PASS', 'failures': failures,
            'fixture_sha256': sha256(raw).hexdigest(),
            'runtime_profile': report['runtime_profile'], 'overall': row,
            'by_language': metrics['by_language'], 'independent_cohort': 'NOT_RUN',
            'd12_b_acceptance': 'NOT_DECIDED'}


def assess_cohorts(inputs, reports):
    qualities, decisions, failures = {}, {}, []
    for role in ROLES:
        raws = inputs['cohorts'][role]
        qualities[role] = {}
        for scope in ('topic', 'selected'):
            sidecar = raws['selection'] if scope == 'selected' else None
            qualities[role][scope] = audit(raws[scope], reports[role + '-' + scope],
                                            label_intent='topic', selection_raw=sidecar)
        decision = independent.assess(qualities[role]['topic'], qualities[role]['selected'],
            reports[role + '-topic'], reports[role + '-selected'], inputs['policy'])
        decisions[role] = {'classification': 'EXPOSED_REGRESSION',
                           'exposure': EXPOSURES[role], **decision}
        failures.extend({**item, 'scope': EXPOSURES[role] + '/' + item['scope']}
                        for item in decision['failures'])
    return qualities, decisions, failures



def bind_p8_catalog(report):
    from verify_retrieval_receipt import verify_p8_admission_catalog
    return verify_p8_admission_catalog(report)


def validate_legacy_p8_reports(raws, reports, reference, *, query_floor):
    """Bind the P8 profile, retaining every legacy fixture/order/quality rule.

    The historical validator requires a retired concept-coverage execution.
    P8 authenticates its complete joint-pair catalog instead. Neither original
    report fields nor the historical validator or arithmetic are modified.
    """
    require(set(raws) == set(LEGACY_AXES) and set(reports) == set(LEGACY_AXES),
            'All five original fixture and receipt pairs are required.')
    identity = None
    for axis in LEGACY_AXES:
        raw, report = raws[axis], reports[axis]
        verify(raw, report)
        bind_p8_catalog(report)
        profile = report['runtime_profile']
        require(sha256(raw).hexdigest() == reference['axes'][axis]['fixture_sha256']
                and report['model_identity'] == reference['model_identity']
                and report['k'] == 5 and report['semantic_status'] == 'EXECUTED'
                and report['executed_modes'] == ['thematic', 'semantic']
                and report['source_evidence']['semantic']['status'] == 'PASS'
                and report.get('candidate_class') == 'carr_library.semantic_p8_runtime.P8OfflineSemanticRanker'
                and profile.get('admission_generation') == 'p8'
                and profile.get('minimum_similarity') == .25
                and profile.get('diagnostic_threshold_override') is False
                and profile.get('minimum_query_similarity') == query_floor
                and profile.get('diagnostic_query_similarity_override') is False
                and profile.get('minimum_prominence') is None
                and profile.get('diagnostic_numeric_evidence') is False
                and profile.get('diagnostic_score_observation', False) is False
                and report.get('ranking', 'diverse') == 'diverse'
                and profile.get('requested_provider') == 'CPUExecutionProvider'
                and type(profile.get('threads')) is int and profile['threads'] == 2,
                'Legacy receipt is not the frozen ordinary P8 product profile.')
        current = [report[key] for key in IDENTITY_FIELDS]
        require(same(current, current) and (identity is None or same(identity, current)),
                'Legacy P8 two-resource execution identity changed across axes.')
        identity = current
    for prefix in ('holdout', 'frozen'):
        first, second = prefix + '-topic', prefix + '-answer'
        differences = compare_axes(raws[first], reports[first], raws[second], reports[second])
        require(not any(differences.values()), 'Legacy answer labels changed the actual retrieval order.')
    return legacy.assess({axis: report['modes']['semantic'] for axis, report in reports.items()}, reference)


def assess_artifacts(root, directory, expected_source):
    current_preflight = preflight(root, expected_source)
    inputs = load_inputs(root)
    originals, records = read_artifacts(directory)
    require(same(records[PREFLIGHT_NAME], current_preflight),
            'The preserved pre-acquisition preflight does not match these fixed inputs/source/context.')
    primary = {name: records[name] for name in PRIMARY_REPORTS}
    reports = {axis: records['retrieval-' + axis + '.json'] for axis in QUALITY_AXES}
    for name, (axis, _) in PRIMARY_REPORTS.items():
        raw, selection = fixture_for(inputs, axis)
        verify(raw, primary[name], selection_raw=selection)
    # The existing binder validates all15 quality reports against actual source
    # and strict P8 metadata. Exact identity then extends that binding to every
    # calibration/relevance original, without weakening its requested ranking.
    execution = independent.bind_execution(reports, root, expected_source, admission_generation='p8')
    all_primary = bind_all_primary(primary, reports)
    resource_binding = bind_all_p8_resources(primary, records[REPLAY_NAME])
    paired = check_paired_rankings(inputs, primary)
    from carr_library.semantic import DEFAULT_QUERY_SIMILARITY
    legacy_gate = validate_legacy_p8_reports(inputs['legacy'],
        {axis: reports[axis] for axis in LEGACY_AXES}, inputs['reference'],
        query_floor=DEFAULT_QUERY_SIMILARITY)
    calibration = calibration_decision(inputs['calibration'],
                                      primary['retrieval-concept-calibration.json'])
    qualities, decisions, failures = assess_cohorts(inputs, reports)
    if legacy_gate['status'] != 'PASS':
        failures.append({'scope': 'legacy', 'metric': 'legacy_topic_gate', 'actual': 'FAIL'})
    if calibration['status'] != 'PASS':
        failures.append({'scope': 'calibration', 'metric': 'frozen_calibration_gate', 'actual': 'FAIL'})
    isolation = independent.bind_native_isolation(
        records['firewall-before.json'], records['firewall-after.json'], records['firewall-cleanup.json'])
    ordinary = replay_driver(root).bind_completed_replay(records[REPLAY_NAME], root, expected_source)
    require(ordinary.get('status') in ('MATCH', 'FAIL_PREDICTION_PARITY_ONLY')
            and ordinary.get('scope') == 'DEVELOPMENT_REPLAY_NOT_INDEPENDENT_QUALITY'
            and same(ordinary.get('admission_policy_catalog'),
                     reports['gold']['runtime_profile']['admission_policy_catalog'])
            and same(ordinary.get('versions'), reports['gold']['versions'])
            and same(ordinary.get('model_identity'), reports['gold']['model_identity']),
            'The ordinary384 replay and21 evaluations do not share the exact P8/model/runtime identity.')
    if ordinary['status'] == 'FAIL_PREDICTION_PARITY_ONLY':
        failures.append({'scope': 'ordinary-replay', 'metric': 'exact_prediction_parity',
                         'actual': ordinary['decision']['prediction_mismatches'], 'expected': []})
    legacy_quality = {axis: audit(inputs['legacy'][axis], reports[axis],
        label_intent='answer-evidence' if axis.endswith('-answer') else 'topic')
        for axis in LEGACY_AXES}
    # The script never rewrites an original. Detect an external writer too.
    for name, raw in originals.items():
        require(read(directory / name, 65536 if name.startswith('firewall-') else MAX_REPORT) == raw,
                'An original artifact changed during assessment: ' + name)
    require(same(bind_source(root, expected_source), current_preflight['source']),
            'Source or workflow context changed during assessment.')
    return {'schema': SCHEMA, 'status': 'FAIL' if failures else PASS,
            'scope': 'REGRESSION_ONLY', 'fresh_cohorts': 0, 'production_activation': False,
            'protocol_sha256': PROTOCOL_SHA256, 'policy_id': inputs['policy']['policy_id'],
            'policy_sha256': independent.POLICY_SHA256,
            'legacy_reference_sha256': legacy.REFERENCE_SHA256,
            'source_execution': execution, 'workflow_context': execution_context(),
            'preserved_preflight_sha256': sha256(originals[PREFLIGHT_NAME]).hexdigest(),
            'historical_v4': inputs['history'], 'historical_v5': inputs['history_v5'],
            'historical_p7': inputs['history_p7'],
            'cohort_layouts': inputs['layouts'],
            'original_artifact_sha256': {name: sha256(raw).hexdigest() for name, raw in originals.items()},
            'quality_report_count': len(reports), 'primary_report_count': len(primary),
            'legacy_aliases': 'EXACT_ORIGINAL_BYTES', 'all_primary_execution': all_primary,
            'two_model_resource_binding': resource_binding,
            'paired_rankings': paired, 'calibration_gate': calibration,
            'legacy_gate': legacy_gate, 'legacy_displayed_quality': legacy_quality,
            'exposed_regressions': qualities, 'exposed_regression_decisions': decisions,
            'decision': {'failures': failures},
            'selected_development_replay': ordinary,
            'selected_development_replay_sha256': sha256(originals[REPLAY_NAME]).hexdigest(),
            'native_isolation': isolation,
            'independent_execution_review': 'PENDING', 'fresh_independent_quality': 'NOT_RUN',
            'd12_b_acceptance': 'NOT_DECIDED', 'whole_plan_acceptance': 'NOT_DECIDED',
            'factual_answer_support': 'NOT_ASSESSED'}


def write_first(path, result):
    encoded = json.dumps(result, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2) + '\n'
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(encoded)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('preflight', 'assess'))
    parser.add_argument('--expected-source', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--artifactsdir', type=Path)
    args = parser.parse_args(argv)
    if (args.mode == 'assess') != (args.artifactsdir is not None):
        parser.error('--artifactsdir is required only for assess.')
    if args.output.exists():
        raise FileExistsError('The first qualification output already exists: ' + str(args.output))
    try:
        result = (preflight(ROOT, args.expected_source) if args.mode == 'preflight' else
                  assess_artifacts(ROOT, args.artifactsdir, args.expected_source))
    except (Exception, KeyboardInterrupt) as exc:
        result = {'schema': PREFLIGHT_SCHEMA if args.mode == 'preflight' else SCHEMA,
                  'status': 'INVALID', 'scope': 'REGRESSION_ONLY', 'fresh_cohorts': 0,
                  'mode': args.mode, 'expected_source': args.expected_source,
                  'protocol_sha256': PROTOCOL_SHA256,
                  'error': {'type': type(exc).__name__, 'message': str(exc)[:4000]},
                  'qualifier_model_calls': 0, 'production_activation': False,
                  'd12_b_acceptance': 'NOT_DECIDED', 'whole_plan_acceptance': 'NOT_DECIDED'}
    write_first(args.output, result)
    summary = {key: result[key] for key in
               ('schema', 'status', 'scope', 'fresh_cohorts', 'd12_b_acceptance')}
    summary['mode'] = args.mode
    if 'decision' in result:
        summary['failure_count'] = len(result['decision']['failures'])
        summary['primary_report_count'] = result['primary_report_count']
        summary['quality_report_count'] = result['quality_report_count']
    if 'error' in result:
        summary['error'] = result['error']
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True, allow_nan=False))
    raise SystemExit(0 if result['status'] in ('PASS_PRE_MODEL', PASS) else 2)


if __name__ == '__main__':
    main()
