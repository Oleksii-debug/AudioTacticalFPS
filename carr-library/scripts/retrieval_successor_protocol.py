"""One frozen source-boundary successor; no threshold or corpus selection API."""
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from evaluate_retrieval import unique_object
from verify_retrieval_receipt import same_execution_identity


PROTOCOL_PATH = Path('docs/acceptance/res11-source-phrase-boundaries-20261209/successor-protocol.json')
PROTOCOL_SHA256 = '7cd572ee49c47fa38effa5911632c6fb399a947d3af5f7d0b5761e859daf50ee'
COMPARISON_COMPLETE = 'COMPARISON_COMPLETE'
REGRESSION_PASS = 'EXPOSED_REGRESSION_CRITERIA_PASS_FRESH_QUALIFICATION_NOT_RUN'
INDEPENDENT_ROLE = 'independent-v5'
EXTRA_REPORT_AXES = tuple(INDEPENDENT_ROLE + '-' + scope for scope in ('topic', 'selected'))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_protocol(raw):
    require(type(raw) is bytes and sha256(raw).hexdigest() == PROTOCOL_SHA256,
            'The declared source-boundary successor protocol changed.')
    record = json.loads(raw, object_pairs_hook=unique_object)
    require(record['schema'] == 'carr-source-boundary-successor-protocol/1'
            and re.fullmatch(r'[0-9a-f]{40}', record['runtime_freeze_source'])
            and re.fullmatch(r'[0-9a-f]{40}', record['runtime_source_tree'])
            and record['replay_scopes'] == 384,
            'The successor runtime freeze is incomplete.')
    return record


def canonical_protocol(root, path):
    require(Path(path).resolve() == (root / PROTOCOL_PATH).resolve(),
            'Only the committed successor protocol path is supported.')
    with Path(path).open('rb') as stream:
        raw = stream.read(65537)
    return load_protocol(raw)


def load_independent_registry(raw, record, exposed_hashes):
    """Only author-frozen new identities; this loader never reads source facts."""
    expected = record.get('independent_registry', {})
    require(type(raw) is bytes and sha256(raw).hexdigest() == expected.get('sha256'),
            'The independently authored successor registry is missing or changed.')
    registry = json.loads(raw, object_pairs_hook=unique_object)
    require(type(registry) is dict and set(registry) == {'schema', 'runtime_freeze_source', 'cohorts'}
            and registry['schema'] == 'carr-independent-retrieval-cohort-freeze/1'
            and registry['runtime_freeze_source'] == record['runtime_freeze_source'],
            'The new cohort does not bind the public successor source freeze.')
    entries = registry['cohorts']
    require(type(entries) is dict and set(entries) == {'topic', 'selected', 'selection'},
            'The independently authored successor scopes are incomplete.')
    result = {}
    for key, entry in entries.items():
        require(type(entry) is dict and set(entry) == {'file', 'sha256'}
                and type(entry['file']) is str
                and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*\.json', entry['file'])
                and entry['file'] != expected.get('file')
                and type(entry['sha256']) is str and re.fullmatch(r'[0-9a-f]{64}', entry['sha256'])
                and entry['sha256'] != '0' * 64 and entry['sha256'] not in exposed_hashes,
                'Invalid or exposed successor cohort identity: ' + key)
        result[key] = (entry['file'], entry['sha256'])
    require(len({name for name, _ in result.values()}) == len({digest for _, digest in result.values()}) == 3,
            'Independent successor scopes require three distinct files and hashes.')
    return result


def canonical_independent_registry(root, path, record, exposed_hashes):
    name = record.get('independent_registry', {}).get('file')
    require(type(name) is str and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*\.json', name)
            and Path(path).resolve() == (root / 'tests/search/fixtures' / name).resolve(),
            'Only the declared independent successor registry path is supported.')
    with Path(path).open('rb') as stream:
        raw = stream.read(65537)
    return raw, load_independent_registry(raw, record, exposed_hashes)


def extend_query_preflight(admission, independent_raws):
    """Require ordinary parser admission for the new pair as well as all old eight."""
    from qualify_independent_retrieval import verify_product_query_admission
    counts, concepts = verify_product_query_admission(independent_raws, with_concepts=True)
    admission = dict(admission, scopes=dict(admission['scopes']))
    for scope in ('topic', 'selected'):
        name = INDEPENDENT_ROLE + '-' + scope
        require(name not in admission['scopes'], 'The new cohort was already included in preflight.')
        admission['scopes'][name] = {'fixture_sha256': sha256(independent_raws[scope]).hexdigest(),
            'query_count': counts[scope], 'concept_counts': concepts[scope]}
    admission['total_queries'] += sum(counts.values())
    return admission


def bind_runtime(root, expected_source, record):
    """The harness may change; every production byte must equal the public freeze."""
    require(type(expected_source) is str and re.fullmatch(r'[0-9a-f]{40}', expected_source),
            'The successor requires an exact execution source.')
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    require(actual == expected_source, 'The successor checkout differs from the execution source.')
    freeze = record['runtime_freeze_source']
    trees = [subprocess.check_output(['git', 'rev-parse', ref + ':carr-library/src'],
                                    cwd=root, text=True).strip() for ref in (freeze, expected_source)]
    require(trees == [record['runtime_source_tree']] * 2,
            'Production changed after the declared successor freeze.')
    from carr_library.search.semantic_coverage import protocol
    require(same_execution_identity(protocol(), record['concept_protocol']),
            'The actual concept representation differs from the successor protocol.')
    review = record['independent_label_review']
    raw = (root / review['file']).read_bytes()
    require(sha256(raw).hexdigest() == review['sha256'],
            'The independent label-review bytes changed.')
    committed = subprocess.check_output(['git', 'cat-file', 'blob',
        expected_source + ':carr-library/' + review['file']], cwd=root)
    require(raw == committed, 'The independent label review is not committed at the execution source.')
    return {'runtime_freeze_source': freeze, 'runtime_source_tree': trees[0],
            'execution_source': expected_source, 'production_identity': 'MATCH',
            'independent_label_review_sha256': review['sha256']}


def historical_comparison(rows):
    """Retain every changed decision; never turn a partial replay into abstention."""
    require(type(rows) is list and len(rows) == 384,
            'The successor comparison requires all384 original scopes.')
    changed = []
    retained_positive = lost_positive = removed_negative = added_negative = 0
    for ordinal, row in enumerate(rows, 1):
        require(type(row) is dict and row.get('ordinal') == ordinal
                and row.get('status') == 'COMPLETE'
                and all(type(row.get(key)) is bool for key in ('positive', 'predicted_admission', 'admitted')),
                'The successor comparison has incomplete or invalid original decisions.')
        old, new, positive = row['predicted_admission'], row['admitted'], row['positive']
        retained_positive += int(positive and new)
        lost_positive += int(positive and old and not new)
        removed_negative += int(not positive and old and not new)
        added_negative += int(not positive and not old and new)
        if old is not new:
            changed.append({key: row[key] for key in ('ordinal', 'query_ordinal', 'document_ordinal',
                'language', 'subgroup', 'positive', 'predicted_admission', 'admitted')})
    return {'historical_equality': 'FAIL' if changed else 'MATCH',
            'changed_decisions': changed, 'changed_decision_count': len(changed),
            'retained_positive_scopes': retained_positive, 'lost_positive_scopes': lost_positive,
            'removed_negative_admissions': removed_negative, 'added_negative_admissions': added_negative,
            'scope': 'EXPOSED_DEVELOPMENT_COMPARISON_NOT_QUALITY',
            'original_predictions_rewritten': False, 'quality_acceptance': 'NOT_DECIDED'}


def exposed_result(result, record, fourth_decision):
    """Historic v4 filenames do not make that now-exposed cohort independent."""
    result = dict(result)
    for old, new in (
            ('frozen_cohort_sha256', 'exposed_regression_v4_sha256'),
            ('fresh_registry_sha256', 'exposed_v4_registry_sha256'),
            ('fresh_runtime_freeze_source', 'exposed_v4_original_runtime_freeze'),
            ('fresh_source_input_sha256', 'exposed_v4_source_input_sha256'),
            ('cohort_layout', 'exposed_regression_v4_layout'),
            ('independent', 'exposed_regression_v4')):
        result[new] = result.pop(old)
    result.update(schema='carr-exposed-retrieval-regression/1',
        status='FAIL' if result['decision']['failures'] else REGRESSION_PASS,
        campaign_scope='EXPOSED_REGRESSIONS_ONLY',
        successor_protocol_sha256=PROTOCOL_SHA256,
        runtime_freeze_source=record['runtime_freeze_source'],
        runtime_source_tree=record['runtime_source_tree'],
        cohort_roles=record['cohort_roles'], exposed_regression_v4_decision=fourth_decision,
        new_independent_cohort='NOT_RUN', execution_review='PENDING',
        independent_execution_review='NOT_RUN_FRESH_COHORT_REQUIRED')
    return result
