"""One first, finite P5 joint-score collection on the immutable old 384 pairs.

No held-out corpus, fitting, grid, automatic retry, product qualification or
default activation. Resource acquisition is a separate, explicitly invoked job.
"""
from collections import Counter
from contextlib import ExitStack
from hashlib import sha1, sha256
import argparse
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import re
import subprocess
from tempfile import NamedTemporaryFile
from time import monotonic, perf_counter
from unittest.mock import patch

from carr_library import semantic_p5 as candidate
from carr_library import semantic_p5_registry as registry

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = ROOT.parent
FIXTURE = 'tests/search/fixtures/res11_threshold_calibration_uk_en_sk.json'
FIXTURE_SHA256 = '3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683'
OLD_DIRECTORY = 'docs/release-control/evidence/plan6-first-p4-development-20261209/first029cf/'
OLD_FEATURES = OLD_DIRECTORY + 'features.json'
OLD_FEATURES_SHA256 = '3f415d80e5ef7f9a9471e3f3e34b93e01906930544d0e6419c9dfc7a5da367bb'
OLD_SELECTION = OLD_DIRECTORY + 'selection.json'
OLD_SELECTION_SHA256 = 'd163b4fc8aa04e00375fdb487d12e6ade78240c89d056a2bcb2d6245d2c8cdce'
PROTOCOL = 'docs/acceptance/res11-p5-development-20261209/PROTOCOL.json'
WORKFLOW = '.github/workflows/res11-p5-joint-development.yml'
DEADLINE = 1200.0
MAX_REPORT_BYTES = 4 * 1024 * 1024


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_bytes(path, maximum=MAX_REPORT_BYTES, *, allow_empty=False):
    require(path.is_file() and not path.is_symlink(), 'Missing regular P5 input: ' + str(path))
    require((0 if allow_empty else 1) <= path.stat().st_size <= maximum, 'P5 input exceeds its fixed byte bound.')
    value = path.read_bytes()
    require((0 if allow_empty else 1) <= len(value) <= maximum, 'P5 input changed size during reading.')
    return value


def decode(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'Duplicate P5 JSON key: ' + key)
            result[key] = value
        return result

    def numeric(value):
        number = float(value)
        require(math.isfinite(number), 'Nonfinite P5 JSON number.')
        return number

    value = json.loads(raw, object_pairs_hook=unique, parse_float=numeric,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Nonfinite P5 JSON literal.')))
    canonical(value)
    return value


def protocol():
    return {
        'schema': 'plan6-p5-joint-development-protocol/1',
        'status': 'FROZEN_BEFORE_FIRST_P5_MODEL_INFERENCE',
        'source_base': '9f0bdb81fe39be00d40fde9d22b8bd9d82fdd645',
        'architecture': 'Replace P4 atomic AND context admission with one full query/exact-window joint logit; preserve original lexical OR, whole-query gates, first4 anchors, source authorization and final ordering.',
        'candidate': candidate.descriptor(),
        'publisher_manifest': registry.manifest(),
        'metadata_checkpoint_commit': '7ed5b2e64809269228be4882c4344f4511bf0bd9',
        'acquisition': {
            'helper_cooperative_deadline_seconds': 300,
            'external_hard_timeout_seconds': 330,
            'hard_bound': 'The frozen Windows workflow must supervise the acquisition process with a hard timeout and retain the original INCOMPLETE receipt/partial files and separate supervisor outcome on termination.',
            'retries': False, 'overwrite': False, 'model_loads_or_calls': 0,
            'bundle_bytes': 135706519,
            'resource_policy': 'Only the exact six publisher files and revision in the sealed registry; verify all bytes before any inference import/load.',
        },
        'empirical_risks': ['Publisher mMARCO training-language list does not explicitly include UK or SK; transfer remains unqualified.',
                            'Listwise ranking logits are not answerability probabilities; one conservative global cutoff may be infeasible.',
                            'At most4 serial CPU pairs must later pass unchanged complete ordinary-search p95<=2000ms; development timings do not establish that gate.'],
        'fixture_sha256': FIXTURE_SHA256,
        'old_features_sha256': OLD_FEATURES_SHA256,
        'old_selection_sha256': OLD_SELECTION_SHA256,
        'old_feature_source': '029cf0d5b2d96f5f927485bd6c7d32fbc23bdf66',
        'old_model_identity': '5d1d26d946cfc8068133cdc0239b7f47cc31e346bc400ddcb48a494adb7880d8',
        'window_authority': 'The hash-pinned first P4 collector validated ordinary source_windows == ((0,len(original)),) for all16 sources before producing these exact old features. Every P5 record binds that same complete source window; no whole-document replacement or new segmentation.',
        'counts': {'queries': 24, 'sources': 16, 'scopes': 384, 'positive': 36, 'negative': 348,
                   'positive_per_language': 12, 'original_negative': 192, 'wrong_edition': 156},
        'collection': {
            'order': 'Original query-major/source-minor order, one original source window per scope.',
            'native_batch': 1, 'planned_native_pairs': 384, 'model_initializations': 1,
            'score_every_original_pair': True,
            'ineligible_pairs': 'Also retain their first diagnostic raw joint scores; they never enter selected-scope admission or the eligible document maximum.',
            'selected_query_and_hit_floor': .25, 'catalog_query_floor': .435,
            'maximum_eligible_anchors_in_future_runtime': 4,
            'pair_limit_with_specials': 512, 'truncation': False, 'padding': False,
            'pre_inference_validation': 'All384 complete pair encodings are validated before the first score; runtime revalidates every pair before its native call.',
            'deadline_seconds_including_load_validation_cleanup': DEADLINE,
            'external_hard_timeout_seconds': 1230,
            'timing': 'Retain first full scorer-call milliseconds and full collection/load time; these are DEVELOPMENT observations, not product p95 qualification.',
            'python_socket_policy': 'BLOCKED',
            'native_isolation': 'Required external existing Windows native before/after/cleanup proofs; Python blocking alone is not OS isolation.',
        },
        'selection': {
            'rule': 'One shared inclusive tau = minimum raw logit over all36 fixed positive pairs; the highest cutoff retaining every positive at the scalar gate, including any lexical positive.',
            'negative_labels_choose_tau': False, 'grid': False, 'fitting': False,
            'projection': 'strict lexical OR (whole cosine >= .25 AND eligible maximum joint logit >= tau)',
            'required_positive': 36, 'required_positive_each_language': 12,
            'original_negative_bound': 53,
            'history': {'p3': {'admitted': 89, 'rejected': 295, 'negative': 53},
                        'p4': {'admitted': 88, 'rejected': 296, 'negative': 52}},
            'report': 'All384 raw scores/anchor identities, every predicted bit, per-language/subgroup counts, cutoff witnesses and every difference from immutable P3 and P4.',
            'failure': 'Retain NO_FEASIBLE_CANDIDATE or first error; never search another threshold, alter labels, retry model calls or promote this experiment.',
        },
        'acceptance_policy_sha256': '09aea2fd80e0b92ba57e8af4f9a698e22bbce0bc4683de2db7d3f31082282d62',
        'untouched': ['P3 default and profiles', 'P4 .335 historical implementation and originals',
                      'all old/exposed labels and first failures', 'original quality and 2000ms p95 gates'],
        'forbidden': ['No exposed v1-v4 input or label calibration.', 'No fresh-v5 authoring or execution.',
                      'No default activation, package installation, Torch, remote code or automatic download.',
                      'No model/grid retry or selective denominator.'],
        'next': ['Independent immutable source/resource review, then one finite old384 collection.',
                 'Independent arithmetic over original first outputs.',
                 'Freeze tau and explicit P5 runtime/profile; ordinary384 and all old/exposed regressions.',
                 'Only after unchanged prerequisites pass, independently freeze fresh qualification.',
                 'Production activation remains a separate required accepted product step.'],
        'production_activation': False, 'quality_acceptance': 'NOT_ASSESSED',
    }


def original_inputs():
    payloads = {}
    for name, expected in ((FIXTURE, FIXTURE_SHA256), (OLD_FEATURES, OLD_FEATURES_SHA256),
                           (OLD_SELECTION, OLD_SELECTION_SHA256)):
        raw = read_bytes(ROOT / name)
        require(sha256(raw).hexdigest() == expected, 'Only frozen original P5 development inputs are allowed: ' + name)
        payloads[name] = decode(raw)
    fixture, features, selection = (payloads[name] for name in (FIXTURE, OLD_FEATURES, OLD_SELECTION))
    docs, queries = fixture['documents'], fixture['queries']
    require(fixture['schema'] == 'carr-retrieval-gold/1' and len(docs) == 16 and len(queries) == 24,
            'Original P5 projection shape changed.')
    require(features['schema'] == 'plan6-p4-development-features/1' and features['status'] == 'COMPLETE'
            and features['source_commit'] == '029cf0d5b2d96f5f927485bd6c7d32fbc23bdf66'
            and features['model_identity'] == protocol()['old_model_identity']
            and features['p3_prediction_parity'] == {'status': 'MATCH', 'complete': 384, 'admitted': 89, 'rejected': 295},
            'Missing original full-token feature/window authority.')
    rows = []
    for qi, query in enumerate(queries, 1):
        for di, doc in enumerate(docs, 1):
            positive = doc['id'] in query['relevant']
            row = dict(ordinal=len(rows) + 1, query_ordinal=qi, document_ordinal=di,
                document_id=doc['id'], language=query['language'], positive=positive,
                query_sha256=sha256(query['text'].encode()).hexdigest(),
                source_sha256=sha256(doc['text'].encode()).hexdigest(),
                subgroup='positive' if positive else 'wrong-edition' if query['relevant'] else 'original-negative')
            old = features['scopes'][row['ordinal'] - 1]
            require(all(old[key] == value and type(old[key]) is type(value) for key, value in row.items())
                    and old['status'] == 'COMPLETE' and type(old['lexical']) is bool,
                    'Original P5 projection/source binding differs from first feature evidence.')
            row.update(lexical=old['lexical'], whole_cosine=old['whole_cosine'],
                       p3_admitted=bool(old['lexical'] or old['whole_cosine'] >= .25 and old['context_coverage'] >= .21),
                       p4_admitted=bool(old['lexical'] or old['whole_cosine'] >= .25
                                        and old['context_coverage'] >= .21 and old['atomic_coverage'] >= .335))
            rows.append(row)
    require(Counter(row['subgroup'] for row in rows) == {'positive': 36, 'wrong-edition': 156, 'original-negative': 192}
            and all(sum(row['positive'] and row['language'] == language for row in rows) == 12
                    for language in ('uk', 'en', 'sk')), 'Original P5 denominators changed.')
    require(sum(row['p3_admitted'] for row in rows) == 89 and sum(row['p4_admitted'] for row in rows) == 88
            and [row['p4_admitted'] for row in rows] == selection['selected']['predictions'],
            'P5 cannot rewrite original P3/P4 historical decisions.')
    return docs, queries, rows


def source_inventory():
    files = set((ROOT / 'src/carr_library').rglob('*.py'))
    files.update(ROOT / path for path in (FIXTURE, OLD_FEATURES, OLD_SELECTION, PROTOCOL,
        'scripts/plan6_p5_development.py', 'scripts/acquire_p5_development.py',
        'scripts/plan6_p4_development.py', 'scripts/observe_selected_query_development.py',
        'tests/search/test_plan6_p5_pair_scorer.py', 'tests/search/test_plan6_p5_development.py',
        'tests/search/test_plan6_p5_acquisition.py'))
    files.add(REPOSITORY / WORKFLOW)
    return {path.relative_to(REPOSITORY).as_posix(): sha256(read_bytes(path, allow_empty=path.suffix == '.py')).hexdigest()
            for path in sorted(files)}


def preflight(expected_source):
    require(type(expected_source) is str and re.fullmatch('[0-9a-f]{40}', expected_source),
            'P5 requires an exact published source commit.')
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=REPOSITORY, text=True).strip()
    require(actual == expected_source, 'P5 execution source differs from its publication.')
    registry.assert_sealed()
    require(decode(read_bytes(ROOT / PROTOCOL)) == protocol(), 'Frozen P5 protocol differs from source.')
    _, _, rows = original_inputs()
    inventory = source_inventory()
    entries = subprocess.check_output(['git', 'ls-tree', '-rz', 'HEAD'], cwd=REPOSITORY)
    blobs = {}
    for entry in entries.split(b'\0'):
        if entry:
            meta, name = entry.split(b'\t', 1)
            blobs[name.decode()] = meta.split()[2].decode()
    for name, digest in inventory.items():
        raw = read_bytes(REPOSITORY / name, allow_empty=name.endswith('.py'))
        require(sha256(raw).hexdigest() == digest
                and blobs.get(name) == sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest(),
                'Uncommitted or altered P5 source/input: ' + name)
    return dict(schema='plan6-p5-preflight/1', status='PASS_PRE_MODEL', source_commit=actual,
        source_sha256=inventory, protocol_sha256=sha256(read_bytes(ROOT / PROTOCOL)).hexdigest(),
        fixture_sha256=FIXTURE_SHA256, old_features_sha256=OLD_FEATURES_SHA256,
        old_selection_sha256=OLD_SELECTION_SHA256, projection_sha256=sha256(canonical(rows)).hexdigest(),
        candidate=candidate.descriptor(), model_manifest=registry.manifest(),
        model_identity=registry.manifest_identity(), model_initializations_attempted=0, model_instances=0,
        production_activation=False, quality_acceptance='NOT_ASSESSED')


def finite(value, *, minimum=None, maximum=None):
    require(type(value) in (int, float) and math.isfinite(value)
            and (minimum is None or value >= minimum) and (maximum is None or value <= maximum),
            'Invalid finite P5 observation.')
    return float(value)


def anchor_identity(row, source):
    return dict(window_ordinal=1, start=0, end=len(source), window_sha256=row['source_sha256'],
                query_sha256=row['query_sha256'], whole_cosine=row['whole_cosine'],
                selected_eligible=row['whole_cosine'] >= .25)


def validate_features(report, expected_source):
    expected = preflight(expected_source)
    require(type(report) is dict and report.get('schema') == 'plan6-p5-development-features/1'
            and report.get('status') == 'COMPLETE', 'Only a complete first P5 feature receipt can be selected.')
    for key in ('source_commit', 'source_sha256', 'protocol_sha256', 'fixture_sha256', 'old_features_sha256',
                'old_selection_sha256', 'projection_sha256', 'candidate', 'model_manifest', 'model_identity'):
        require(report.get(key) == expected[key], 'P5 feature provenance mismatch: ' + key)
    for name, number in (('model_initializations_attempted', 1), ('model_instances', 1),
                         ('scorer_calls_started', 384), ('complete_prevalidated_pairs', 384)):
        require(type(report.get(name)) is int and report[name] == number, 'Incomplete P5 count: ' + name)
    require(report.get('source_after_sha256') == expected['source_sha256']
            and report.get('source_unchanged') is True and report.get('model_after_verified') is True
            and report.get('runtime_released') is True and report.get('automatic_retry') is False
            and report.get('production_activation') is False and report.get('quality_acceptance') == 'NOT_ASSESSED'
            and report.get('versions') == candidate.RUNTIME_VERSIONS
            and report.get('python_socket_policy') == 'BLOCKED'
            and report.get('native_egress') == 'NOT_MEASURED'
            and report.get('timing_scope') == 'DEVELOPMENT_NOT_PRODUCT_LATENCY', 'P5 completion/resource contract changed.')
    require(not any(name in report for name in ('error', 'resource_cleanup_error', 'source_after_error',
                                                'completion_validation_error', 'deadline_error')),
            'A retained first P5 failure cannot be promoted to complete.')
    candidate.validate_graph_contract(report.get('graph_contract'))
    resources = report.get('resource_sizes')
    require(type(resources) is dict and set(resources) == {row['local'] for row in registry.manifest()['files']},
            'P5 resource size inventory differs from the sealed bundle.')
    for row in registry.manifest()['files']:
        size = resources[row['local']]
        require(type(size) is int and 0 < size <= row['maximum_bytes']
                and (row['bytes'] is None or size == row['bytes']), 'P5 resource byte size changed.')
    host = report.get('host')
    require(type(host) is dict and set(host) == {'system', 'machine', 'logical_cpu_count'}
            and host['system'] == 'Windows' and host['machine'] in ('AMD64', 'x86_64')
            and type(host['logical_cpu_count']) is int and 1 <= host['logical_cpu_count'] <= 256,
            'First P5 development requires the declared Windows CPU host.')
    elapsed = finite(report.get('elapsed_seconds'), minimum=0)
    require(elapsed < DEADLINE, 'Late P5 completion is not a complete finite run.')
    finite(report.get('load_seconds'), minimum=0, maximum=elapsed)
    docs, _, original = original_inputs()
    rows = report.get('scopes')
    require(type(rows) is list and len(rows) == 384, 'P5 must retain all384 first pair records.')
    measured = 0.0
    for row, old in zip(rows, original):
        require(type(row) is dict and set(row) == set(old) | {'status', 'anchors', 'eligible_max_score'}
                and all(row.get(key) == value and type(row.get(key)) is type(value)
                                         for key, value in old.items()) and row.get('status') == 'COMPLETE',
                'P5 source/query/label/history changed or a first pair is incomplete.')
        anchors = row.get('anchors')
        require(type(anchors) is list and len(anchors) == 1 and type(anchors[0]) is dict,
                'P5 frozen source must retain its one exact original window.')
        anchor = anchors[0]
        expected_anchor = anchor_identity(old, docs[old['document_ordinal'] - 1]['text'])
        require(set(anchor) == set(expected_anchor) | {'score', 'query_tokens', 'source_tokens',
                                                     'pair_tokens', 'elapsed_milliseconds'}
                and all(anchor.get(key) == value and type(anchor.get(key)) is type(value)
                    for key, value in expected_anchor.items()), 'P5 scored a different query/source window.')
        score = finite(anchor.get('score'))
        for name in ('query_tokens', 'source_tokens', 'pair_tokens'):
            require(type(anchor.get(name)) is int and 0 < anchor[name] <= candidate.MAX_PAIR_TOKENS,
                    'Invalid complete P5 pair token count.')
        require(anchor['pair_tokens'] == anchor['query_tokens'] + anchor['source_tokens'] + 4,
                'P5 pair template count lost complete component tokens.')
        measured += finite(anchor.get('elapsed_milliseconds'), minimum=0, maximum=elapsed * 1000)
        expected_max = score if expected_anchor['selected_eligible'] else None
        require(row.get('eligible_max_score') == expected_max
                and (expected_max is None or type(row.get('eligible_max_score')) in (int, float)),
                'P5 document maximum included an ineligible anchor or altered its score.')
    require(measured <= elapsed * 1000 + .001, 'P5 scorer-call time exceeds complete collection time.')
    return rows


def select_rows(rows):
    """One analytic cutoff. Negative outcomes are reported, never optimized."""
    require(type(rows) is list and len(rows) == 384, 'P5 selection requires its full384 denominator.')
    require([row['ordinal'] for row in rows] == list(range(1, 385))
            and all(type(row['positive']) is bool and type(row['lexical']) is bool
                    and row['language'] in ('uk', 'en', 'sk') and type(row['p3_admitted']) is bool
                    and type(row['p4_admitted']) is bool
                    and row['subgroup'] in (('positive',) if row['positive'] else ('wrong-edition', 'original-negative'))
                    and type(row['anchors']) is list and len(row['anchors']) == 1 for row in rows)
            and sum(row['positive'] for row in rows) == 36
            and all(sum(row['positive'] and row['language'] == language for row in rows) == 12
                    for language in ('uk', 'en', 'sk')), 'P5 selection labels/order/denominators changed.')
    for row in rows:
        finite(row['whole_cosine'], minimum=-1.000001, maximum=1.000001)
    scores = [finite(row['anchors'][0]['score']) for row in rows]
    cutoff = min(score for row, score in zip(rows, scores) if row['positive'])
    predictions = [bool(row['lexical'] or row['whole_cosine'] >= .25 and score >= cutoff)
                   for row, score in zip(rows, scores)]
    counts = {}
    for group in ('overall', 'uk', 'en', 'sk'):
        pairs = [(row, hit) for row, hit in zip(rows, predictions) if group == 'overall' or row['language'] == group]
        counts[group] = dict(positive=sum(row['positive'] for row, _ in pairs),
            retained_positive=sum(row['positive'] and hit for row, hit in pairs),
            negative=sum(not row['positive'] for row, _ in pairs),
            admitted_negative=sum(not row['positive'] and hit for row, hit in pairs))
    negative_by_subgroup = {group: sum(hit and row['subgroup'] == group for row, hit in zip(rows, predictions))
                            for group in ('original-negative', 'wrong-edition')}
    feasible = counts['overall']['retained_positive'] == 36 and counts['overall']['admitted_negative'] <= 53
    return dict(schema='plan6-p5-development-selection/1',
        status='CANDIDATE_REQUIRES_ACTUAL_REPLAY' if feasible else 'NO_FEASIBLE_CANDIDATE',
        rule='highest inclusive scalar cutoff retaining all36 old positives; no negative-label choice',
        cutoff=cutoff, cutoff_hex=cutoff.hex(),
        cutoff_witness_ordinals=[row['ordinal'] for row, score in zip(rows, scores) if row['positive'] and score == cutoff],
        counts=counts, negative_by_subgroup=negative_by_subgroup,
        original_negative_queries=len({row['query_ordinal'] for row, hit in zip(rows, predictions)
                                       if hit and row['subgroup'] == 'original-negative'}),
        wrong_edition_queries=len({row['query_ordinal'] for row, hit in zip(rows, predictions)
                                  if hit and row['subgroup'] == 'wrong-edition'}),
        predictions=predictions, admitted=sum(predictions), rejected=384 - sum(predictions),
        p3_difference_ordinals=[row['ordinal'] for row, hit in zip(rows, predictions) if row['p3_admitted'] != hit],
        p4_difference_ordinals=[row['ordinal'] for row, hit in zip(rows, predictions) if row['p4_admitted'] != hit],
        negative_delta_vs_p3=counts['overall']['admitted_negative'] - 53,
        negative_delta_vs_p4=counts['overall']['admitted_negative'] - 52,
        production_readiness='NOT_READY_FOR_PRODUCTION', production_activation=False,
        quality_acceptance='NOT_ASSESSED', model_inference_performed_by_selector=False,
        automatic_retry=False)


def collect(model_directory, expected_source, checkpoint):
    began = monotonic()
    result = dict(schema='plan6-p5-development-features/1', status='INCOMPLETE',
        source_commit=expected_source, scopes=[], model_initializations_attempted=0,
        model_instances=0, scorer_calls_started=0, complete_prevalidated_pairs=0,
        automatic_retry=False, production_activation=False, quality_acceptance='NOT_ASSESSED',
        timing_scope='DEVELOPMENT_NOT_PRODUCT_LATENCY', native_egress='NOT_MEASURED',
        python_socket_policy='BLOCKED', runtime_released=False, model_after_verified=False)
    scorer = None

    def check():
        if monotonic() - began >= DEADLINE:
            raise TimeoutError('First finite P5 development deadline exceeded.')

    def failure(exc, field='error'):
        result['status'] = 'FAIL'
        value = dict(type=type(exc).__name__, message=str(exc))
        if 'error' not in result:
            result['error'] = value
        elif field != 'error':
            result[field] = value

    def no_network(*args, **kwargs):
        raise AssertionError('Network prohibited during first P5 score collection.')

    checkpoint(result)
    try:
        checked = preflight(expected_source)
        checked.pop('schema'); checked.pop('status')
        result.update(checked)
        docs, queries, rows = original_inputs()
        result['scopes'] = [{**row, 'status': 'NOT_RUN', 'anchors': [], 'eligible_max_score': None} for row in rows]
        result['host'] = dict(system=platform.system(), machine=platform.machine(), logical_cpu_count=os.cpu_count())
        result['versions'] = {name: importlib.metadata.version(name) for name in candidate.RUNTIME_VERSIONS}
        with ExitStack() as blocked:
            for name in ('socket.connect', 'socket.connect_ex', 'create_connection', 'getaddrinfo'):
                blocked.enter_context(patch('socket.' + name, no_network))
            check()
            result['model_initializations_attempted'] = 1
            started = monotonic()
            scorer = candidate.P5PairScorer(model_directory)
            result['load_seconds'] = monotonic() - started
            result['model_instances'] = 1
            result['graph_contract'] = scorer.graph_contract
            result['resource_sizes'] = {row['local']: (scorer.directory / row['local']).stat().st_size
                                        for row in registry.manifest()['files']}
            # Before ANY score, reject even a late source/query overflow. The
            # scorer then revalidates every actual pair at the native boundary.
            for row in result['scopes']:
                query = queries[row['query_ordinal'] - 1]['text']
                source = docs[row['document_ordinal'] - 1]['text']
                candidate.encode_pair(scorer.tokenizer, query, source, check=check)
                result['complete_prevalidated_pairs'] += 1
            checkpoint(result)
            for row in result['scopes']:
                check()
                query = queries[row['query_ordinal'] - 1]['text']
                source = docs[row['document_ordinal'] - 1]['text']
                row['status'] = 'STARTED'
                result['scorer_calls_started'] += 1
                checkpoint(result)
                started = perf_counter()
                values = scorer.score_pairs([(query, source)], check=check)
                elapsed_ms = (perf_counter() - started) * 1000
                require(type(values) is list and len(values) == 1, 'P5 first pair result missing.')
                anchor = {**anchor_identity(row, source), **values[0], 'elapsed_milliseconds': elapsed_ms}
                row.update(status='COMPLETE', anchors=[anchor],
                           eligible_max_score=anchor['score'] if anchor['selected_eligible'] else None)
                checkpoint(result)
            result['status'] = 'COMPLETE'
    except (Exception, KeyboardInterrupt) as exc:
        failure(exc)
    finally:
        if scorer is not None:
            try:
                scorer.close()
                result['runtime_released'] = True
                candidate.verify_bundle(model_directory)
                result['model_after_verified'] = True
            except Exception as exc:
                failure(exc, 'resource_cleanup_error')
        try:
            result['source_after_sha256'] = source_inventory()
            result['source_unchanged'] = result['source_after_sha256'] == result.get('source_sha256')
            require(result['source_unchanged'], 'P5 source or original inputs changed during collection.')
        except Exception as exc:
            failure(exc, 'source_after_error')
        result['elapsed_seconds'] = monotonic() - began
        try:
            check()
            if result['status'] == 'COMPLETE':
                validate_features(result, expected_source)
            check()
        except Exception as exc:
            failure(exc, 'completion_validation_error')
        result['elapsed_seconds'] = monotonic() - began
        if result['elapsed_seconds'] >= DEADLINE:
            failure(TimeoutError('P5 completion including cleanup/validation exceeded its fixed deadline.'), 'deadline_error')
        checkpoint(result)
        # Publishing a receipt is part of this attempt. A late final write must
        # not leave a selectable COMPLETE result within the outer hard bound.
        if monotonic() - began >= DEADLINE and result['status'] == 'COMPLETE':
            failure(TimeoutError('P5 final receipt publication exceeded its fixed deadline.'), 'deadline_error')
            result['elapsed_seconds'] = monotonic() - began
            checkpoint(result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('preflight', 'collect', 'select'))
    parser.add_argument('--expected-source', required=True)
    parser.add_argument('--model-dir', type=Path)
    parser.add_argument('--features', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if (args.action == 'collect') != (args.model_dir is not None) or (args.action == 'select') != (args.features is not None):
        parser.error('Collect takes only model-dir; select takes only features; preflight takes neither.')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.action == 'collect':
        with args.output.open('xb') as stream:
            stream.write(b'{"status":"INCOMPLETE"}\n')

        def checkpoint(value):
            with NamedTemporaryFile(dir=args.output.parent, prefix=args.output.name + '.', delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(canonical(value) + b'\n')
            try:
                os.replace(temporary, args.output)
            finally:
                temporary.unlink(missing_ok=True)

        result = collect(args.model_dir, args.expected_source, checkpoint)
    else:
        require(not args.output.exists(), 'Preserve the original first P5 output.')
        if args.action == 'preflight':
            result = preflight(args.expected_source)
        else:
            raw = read_bytes(args.features)
            rows = validate_features(decode(raw), args.expected_source)
            result = select_rows(rows)
            result.update(source_commit=args.expected_source, features_sha256=sha256(raw).hexdigest(),
                protocol_sha256=sha256(read_bytes(ROOT / PROTOCOL)).hexdigest(),
                model_identity=registry.manifest_identity(), candidate=candidate.descriptor())
        with args.output.open('xb') as stream:
            stream.write(canonical(result) + b'\n')
    print(json.dumps({'status': result['status'], 'output': str(args.output), 'production_activation': False}))
    return 1 if result['status'] in ('FAIL', 'NO_FEASIBLE_CANDIDATE') else 0


if __name__ == '__main__':
    raise SystemExit(main())
