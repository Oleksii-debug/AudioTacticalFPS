"""One finite first P8 collection on the unchanged original384 development pairs.

The scorer consumes only the sealed prior derived bundle. This program performs
no acquisition, export, threshold sweep, exposed-case tuning or default activation.
"""
from collections import Counter
from contextlib import ExitStack
from hashlib import sha1, sha256
import argparse
import base64
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import re
import struct
import subprocess
from tempfile import NamedTemporaryFile
from time import monotonic, perf_counter
from unittest.mock import patch

import plan6_p7_development as previous
from carr_library import semantic_p8 as candidate
from carr_library import semantic_p8_registry as registry

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = ROOT.parent
FIXTURE = 'tests/search/fixtures/res11_threshold_calibration_uk_en_sk.json'
FIXTURE_SHA256 = '3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683'
OLD_DIRECTORY = 'docs/release-control/evidence/plan6-first-p4-development-20261209/first029cf/'
OLD_FEATURES = OLD_DIRECTORY + 'features.json'
OLD_FEATURES_SHA256 = '3f415d80e5ef7f9a9471e3f3e34b93e01906930544d0e6419c9dfc7a5da367bb'
OLD_SELECTION = OLD_DIRECTORY + 'selection.json'
OLD_SELECTION_SHA256 = 'd163b4fc8aa04e00375fdb487d12e6ade78240c89d056a2bcb2d6245d2c8cdce'
PRIOR_P5_DIRECTORY = 'docs/release-control/evidence/plan6-first-p5-development-20261209/first13ebb/'
PRIOR_P5_FEATURES = PRIOR_P5_DIRECTORY + 'features.json'
PRIOR_P5_FEATURES_SHA256 = '1bccebdca32d41e923de8ad0aa059bb16273085d190619f15e10a621447f96c5'
PRIOR_P5_SELECTION = PRIOR_P5_DIRECTORY + 'selection.json'
PRIOR_P5_SELECTION_SHA256 = '0bf7d019e2f429a5fcfb6d2648113adb317dbb62d3cdcfdf1a42ffb1895a21ae'
PRIOR_P5_MODEL_IDENTITY = '7f6b158a51e1e7de0087ecd6f929c8376aeaf6bb4d1025517e93f0016f2bd6b9'
METADATA_RECEIPT = 'docs/release-control/evidence/plan6-first-p6-publisher-metadata-20261209/receipt-from-job-log.json'
PRIOR_P6_DIRECTORY = 'docs/release-control/evidence/plan6-first-p6-development-20261209/first95f4/'
PRIOR_P6_FEATURES = PRIOR_P6_DIRECTORY + 'features.json'
PRIOR_P6_FEATURES_SHA256 = '5eb5b11e237889dcf4fe4085f87af90eb21204477d15a95b64020bd2cc4b937b'
PRIOR_P6_SELECTION = PRIOR_P6_DIRECTORY + 'selection.json'
PRIOR_P6_SELECTION_SHA256 = 'ee84018f50f2abeb12e318156957ea23178c63283c6a331244a7df357f8d23c9'
PRIOR_P6_MODEL_IDENTITY = '414d59cc51b912b1d36504a0632b3bc829b0672dd7db8ce6024e1a75fe75a2c0'
PRIOR_P6_REPLAY = 'docs/release-control/evidence/plan6-first-p6-ordinary-20261209/firstff4a/selected-product-replay.json'
PRIOR_P6_REPLAY_SHA256 = '855c9498947c49c17eb87183b482d898eb1af0397d38a28561c4e6388f964d8e'
PRIOR_P6_QUALIFICATION = 'docs/release-control/evidence/plan6-first-p6-ordinary-20261209/firstff4a/p6-regression-qualification.json'
PRIOR_P6_QUALIFICATION_SHA256 = 'd685eb3271fb67078ad584f6ae25a14a3399770cbe4ea0170c54a42d20022cb5'
PRIOR_P6_DIAGNOSTIC = 'docs/release-control/evidence/plan6-first-p6-native-diagnostic-20261209/first5ade/native-diagnostic.json'
PRIOR_P6_DIAGNOSTIC_SHA256 = '6058ffbe05c8f9a14e1675a2159effea8dae97b7c9dac7d29bd03290ac4dfac8'
GRAPH_INSPECTION_RECEIPT = 'docs/release-control/evidence/plan6-first-p6-graph-inspection-20261209/graph-inspection.json'
GRAPH_INSPECTION_SHA256 = '18fc2d7caef82ffbeba3acebd85c911023ea7903739fdfd02aa4575a5f69039b'
PROSPECTIVE_SELECTION = 'docs/acceptance/res11-p7-development-20261209/resource-selection.json'
PROSPECTIVE_SELECTION_SHA256 = '8a8dbc09a55a8b6ac846d8411d25c9c057103832bcf3f669808c00abb6847e90'
FROZEN_PREREQUISITES = (
    ('graph_inspection_receipt_sha256', GRAPH_INSPECTION_RECEIPT, GRAPH_INSPECTION_SHA256),
    ('prospective_selection_sha256', PROSPECTIVE_SELECTION, PROSPECTIVE_SELECTION_SHA256),
    ('prior_p6_replay_sha256', PRIOR_P6_REPLAY, PRIOR_P6_REPLAY_SHA256),
    ('prior_p6_qualification_sha256', PRIOR_P6_QUALIFICATION, PRIOR_P6_QUALIFICATION_SHA256),
    ('prior_p6_native_diagnostic_sha256', PRIOR_P6_DIAGNOSTIC, PRIOR_P6_DIAGNOSTIC_SHA256),
)

PRIOR_P7_DIRECTORY = 'docs/release-control/evidence/plan6-first-p7-development-20261209/first94dc/'
PRIOR_P7_FEATURES = PRIOR_P7_DIRECTORY + 'features.json'
PRIOR_P7_FEATURES_SHA256 = '1f2bb095a2f22df3fa7fd19a5e0b32e9dae9b90467092fb5f1128e70149d7c6b'
PRIOR_P7_SELECTION = PRIOR_P7_DIRECTORY + 'selection.json'
PRIOR_P7_SELECTION_SHA256 = 'cd2ce791741e0ff4b188b0ef8dea6482adeb87543fab874ad9b5e739431f92de'
PRIOR_P7_MODEL_IDENTITY = '581f73fd53fb26ab018da5a70b6317917eef7c490776636ce3222e864bc4ed6b'
PRIOR_P7_INTAKE = 'docs/release-control/evidence/plan6-first-p7-ordinary-20261209/root-intake.json'
PRIOR_P7_INTAKE_SHA256 = 'bd89f9e17e21f91b2f30f316eac8b657fc14ac29cab358999ea0f072c6922aaf'
PREPARATION_DIRECTORY = 'docs/release-control/evidence/plan6-first-p8-qwen3-preparation-20261209/'
PREPARATION_INDEX = PREPARATION_DIRECTORY + 'preparation-receipt-index.json'
PREPARATION_INDEX_SHA256 = '5f82540b34b06a4157989ce1dc5cbaaa0f8316ebe74ec37c82f8f42b93150c49'
PREPARATION_INTAKE = PREPARATION_DIRECTORY + 'root-intake.json'
PREPARATION_INTAKE_SHA256 = '35cc5e61f7e312c310fc0f550492c668a96ce92bc5b61af31faa210d81c6db4c'
PREPARATION_RECEIPT_SHA256 = '3ba340f0725aa0292b3accee777de02965d9ccc031970d6b01a0d23a80acb894'
BASE_PREREQUISITES = FROZEN_PREREQUISITES
FROZEN_PREREQUISITES = BASE_PREREQUISITES + (
    ('prior_p7_intake_sha256', PRIOR_P7_INTAKE, PRIOR_P7_INTAKE_SHA256),
    ('preparation_index_sha256', PREPARATION_INDEX, PREPARATION_INDEX_SHA256),
    ('preparation_intake_sha256', PREPARATION_INTAKE, PREPARATION_INTAKE_SHA256),
)
PROTOCOL = 'docs/acceptance/res11-p8-development-20261209/PROTOCOL.json'
PROTOCOL_SHA256 = '1380744b23421c0574b5847643674128dd041145aaf5cf14397ed0a3db4b7330'
WORKFLOW = '.github/workflows/res11-p8-joint-development.yml'
DEADLINE = 1200.0
MAX_REPORT_BYTES = 4 * 1024 * 1024

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')



def require(condition, message):
    if not condition:
        raise ValueError(message)



def read_bytes(path, maximum=MAX_REPORT_BYTES, *, allow_empty=False):
    require(path.is_file() and not path.is_symlink(), 'Missing regular P8 input: ' + str(path))
    require((0 if allow_empty else 1) <= path.stat().st_size <= maximum, 'P8 input exceeds its fixed byte bound.')
    value = path.read_bytes()
    require((0 if allow_empty else 1) <= len(value) <= maximum, 'P8 input changed size during reading.')
    return value



def decode(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'Duplicate P8 JSON key: ' + key)
            result[key] = value
        return result

    def numeric(value):
        number = float(value)
        require(math.isfinite(number), 'Nonfinite P8 JSON number.')
        return number

    value = json.loads(raw, object_pairs_hook=unique, parse_float=numeric,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Nonfinite P8 JSON literal.')))
    canonical(value)
    return value




def protocol():
    raw = read_bytes(ROOT / PROTOCOL)
    require(sha256(raw).hexdigest() == PROTOCOL_SHA256, 'Frozen P8 protocol bytes changed.')
    value = decode(raw)
    require(value['candidate'] == candidate.descriptor()
            and value['publisher_manifest'] == registry.manifest()
            and value['counts'] == previous.protocol()['counts']
            and value['collection']['deadline_seconds_including_load_validation_cleanup'] == DEADLINE,
            'P8 protocol differs from its exact source/resource contract.')
    return value


def original_inputs():
    # Reuse all original P3-P6 projection checks without changing their code.
    # These local checks also bind the wrapper's exact input-read boundary.
    for name, expected in ((FIXTURE, FIXTURE_SHA256), (OLD_FEATURES, OLD_FEATURES_SHA256),
                           (OLD_SELECTION, OLD_SELECTION_SHA256),
                           (PRIOR_P5_FEATURES, PRIOR_P5_FEATURES_SHA256),
                           (PRIOR_P5_SELECTION, PRIOR_P5_SELECTION_SHA256),
                           (PRIOR_P6_FEATURES, PRIOR_P6_FEATURES_SHA256),
                           (PRIOR_P6_SELECTION, PRIOR_P6_SELECTION_SHA256),
                           (PRIOR_P7_FEATURES, PRIOR_P7_FEATURES_SHA256),
                           (PRIOR_P7_SELECTION, PRIOR_P7_SELECTION_SHA256)):
        require(sha256(read_bytes(ROOT / name)).hexdigest() == expected,
                'Only frozen original P8 development inputs are allowed: ' + name)
    docs, queries, rows = previous.original_inputs()
    features = decode(read_bytes(ROOT / PRIOR_P7_FEATURES))
    selection = decode(read_bytes(ROOT / PRIOR_P7_SELECTION))
    require(features['schema'] == 'plan6-p7-development-features/1'
            and features['status'] == 'COMPLETE'
            and selection['schema'] == 'plan6-p7-development-selection/1'
            and selection['status'] == 'CANDIDATE_REQUIRES_ACTUAL_REPLAY'
            and features['source_commit'] == selection['source_commit']
                == '94dc025c65dd21a171da662b5e81ba1e6c1c5335'
            and features['model_identity'] == selection['model_identity'] == PRIOR_P7_MODEL_IDENTITY
            and selection['features_sha256'] == PRIOR_P7_FEATURES_SHA256
            and len(features['scopes']) == len(selection['predictions']) == 384,
            'The original complete P7 development history changed.')
    cutoff = finite(selection['cutoff'])
    require(cutoff.hex() == selection['cutoff_hex'] == '-0x1.8dc1cc0000000p+1',
            'Original P7 scalar cutoff changed.')
    scores = []
    for row, old, predicted in zip(rows, features['scopes'], selection['predictions']):
        require(all(old[key] == value and type(old[key]) is type(value) for key, value in row.items())
                and old['status'] == 'COMPLETE' and type(old['anchors']) is list and len(old['anchors']) == 1
                and type(predicted) is bool, 'P7 historical query/source/label binding changed.')
        anchor = old['anchors'][0]
        expected = anchor_identity(row, docs[row['document_ordinal'] - 1]['text'])
        require(all(anchor[key] == value and type(anchor[key]) is type(value) for key, value in expected.items()),
                'P7 historical source window changed.')
        score = finite(anchor['score'])
        require(predicted == bool(row['lexical'] or row['whole_cosine'] >= .25 and score >= cutoff),
                'P7 original predicted bit differs from its retained first score.')
        row['p7_admitted'] = predicted
        scores.append(score)
    require(sum(row['p7_admitted'] for row in rows) == 88
            and sum(row['positive'] and row['p7_admitted'] for row in rows) == 36
            and min(score for row, score in zip(rows, scores) if row['positive']) == cutoff,
            'P8 cannot rewrite P7 historical decisions.')
    return docs, queries, rows


def preparation_receipt():
    """Reassemble bounded Git parts; never download or re-export the graph."""
    raw_index = read_bytes(ROOT / PREPARATION_INDEX)
    require(sha256(raw_index).hexdigest() == PREPARATION_INDEX_SHA256,
            'Frozen P8 prerequisite bytes changed: ' + PREPARATION_INDEX)
    index = decode(raw_index)
    provenance = registry.manifest()['preparation_provenance']
    require(index['schema'] == 'res11-p8-original-preparation-receipt-parts/1'
            and index['source_commit'] == provenance['source_commit']
            and index['run_id'] == provenance['run_id'] and index['run_attempt'] == 1
            and index['job_id'] == provenance['job_id']
            and len(index['parts']) == provenance['original_receipt']['ordered_parts'] == 23,
            'P8 original preparation index is incomplete or foreign.')
    blocks = []
    for ordinal, row in enumerate(index['parts'], 1):
        expected_path = PREPARATION_DIRECTORY + 'receipt-parts/part-%03d.base64' % ordinal
        require(row['index'] == ordinal and row['path'] == expected_path,
                'P8 receipt parts changed order or path.')
        encoded = read_bytes(ROOT / expected_path)
        require(len(encoded) == row['encoded_bytes']
                and sha256(encoded).hexdigest() == row['encoded_sha256']
                and encoded.endswith(b'\n'), 'P8 original receipt part bytes changed.')
        block = base64.b64decode(encoded[:-1], validate=True)
        require(base64.b64encode(block) + b'\n' == encoded
                and len(block) == row['bytes'] and sha256(block).hexdigest() == row['sha256'],
                'P8 original receipt part decoding changed its byte identity.')
        blocks.append(block)
    raw = b''.join(blocks)
    require(len(raw) == provenance['original_receipt']['bytes']
            and len(raw) <= provenance['original_receipt']['maximum_bytes'] == 16 * 1024 * 1024
            and sha256(raw).hexdigest() == PREPARATION_RECEIPT_SHA256
                == provenance['original_receipt']['sha256'],
            'Complete original P8 receipt identity differs.')
    value = decode(raw)
    require(value['schema'] == 'res11-p8-qwen3-scoring-head-preparation/1'
            and value['status'] == 'PREPARATION_ONLY' and value['execution_status'] == 'COMPLETE'
            and value['source_commit'] == provenance['source_commit']
            and value['source_unchanged'] is True and value['source_before'] == value['source_after']
            and value['source_graph_before'] == value['source_graph_after']
            and value['model_calls'] == value['native_model_operator_executions'] == value['quality_evaluations'] == 0
            and value['quality_acceptance'] == 'NOT_ASSESSED'
            and value['production_activation'] is False and value['prior_results_replaced'] is False,
            'P8 structural preparation cannot be replaced or promoted to native quality.')
    for actual, expected in ((value['derived_graph'], registry.manifest()['files'][0]),
                             (value['tokenizer_after'], registry.manifest()['files'][1])):
        require(actual['bytes'] == expected['bytes'] and actual['sha256'] == expected['sha256'],
                'P8 derived resource differs from its original preparation.')
    require(sha256(read_bytes(ROOT / provenance['derivation_source']['script_path'])).hexdigest()
                == provenance['derivation_source']['script_sha256']
            and sha256(read_bytes(REPOSITORY / '.github/workflows/res11-p8-qwen3-resource-preparation.yml')).hexdigest()
                == provenance['derivation_source']['workflow_sha256'],
            'P8 original derivation source bytes changed.')
    return value


def prerequisite_evidence():
    payloads, identities = {}, {}
    for key, name, expected in FROZEN_PREREQUISITES:
        raw = read_bytes(ROOT / name)
        require(sha256(raw).hexdigest() == expected, 'Frozen P8 prerequisite bytes changed: ' + name)
        payloads[key], identities[key] = decode(raw), expected
    # P7's exact old graph selection and P6 failure checks are historical authority.
    require(previous.prerequisite_evidence()
            == {key: identities[key] for key, _, _ in BASE_PREREQUISITES},
            'Original P7 prerequisite history changed.')
    prior = payloads['prior_p7_intake_sha256']
    require(prior['schema'] == 'res11-p7-first-ordinary-original-intake/1'
            and prior['status'] == 'COMPLETE_ORIGINAL_BYTES_VERIFIED'
            and prior['original']['source'] == '8812860db7ba03cc9dc9fe213017eabbeba1bf50'
            and prior['original']['run'] == 48468655819 and prior['original']['attempt'] == 1
            and prior['original']['conclusion'] == 'failure'
            and prior['original_quality']['status'] == 'FAIL'
            and prior['original_quality']['failure_count'] == 8
            and prior['original_quality']['ordinary_replay']['prediction_mismatches'] == [132, 336]
            and prior['original_model_outputs_replaced'] is False,
            'P7 first ordinary failure must remain unchanged.')
    intake = payloads['preparation_intake_sha256']
    require(intake['schema'] == 'carr-p8-preparation-original-intake/1'
            and intake['status'] == 'COMPLETE_ORIGINAL_METADATA_INTAKE'
            and intake['controls']['controls'] == 37 and intake['controls']['execution_status'] == 'PASS'
            and intake['prior_failure']['status'] == 'FAIL'
            and intake['prior_failure']['publisher_requests'] == 0
            and intake['prior_failure']['outputs_replaced'] is False
            and intake['original_receipt']['sha256'] == PREPARATION_RECEIPT_SHA256,
            'P8 original successful preparation and prior zero-acquisition failure are required.')
    preparation_receipt()
    return identities


def source_inventory():
    inventory = previous.source_inventory()
    files = {ROOT / name for name in (
        PRIOR_P7_FEATURES, PRIOR_P7_SELECTION, PRIOR_P7_INTAKE,
        PREPARATION_INDEX, PREPARATION_INTAKE, PROTOCOL,
        'scripts/plan6_p8_development.py', 'scripts/acquire_p8_development.py',
        'scripts/prepare_p8_qwen3_scoring_head.py',
        'tests/search/test_plan6_p8_pair_scorer.py',
        'tests/search/test_plan6_p8_development.py', 'tests/search/test_plan6_p8_acquisition.py')}
    files.update(ROOT / (PREPARATION_DIRECTORY + 'receipt-parts/part-%03d.base64' % ordinal)
                 for ordinal in range(1, 24))
    files.add(REPOSITORY / WORKFLOW)
    files.add(REPOSITORY / '.github/workflows/res11-p8-qwen3-resource-preparation.yml')
    for path in sorted(files):
        inventory[path.relative_to(REPOSITORY).as_posix()] = sha256(read_bytes(path)).hexdigest()
    return dict(sorted(inventory.items()))


def preflight(expected_source):
    require(type(expected_source) is str and re.fullmatch('[0-9a-f]{40}', expected_source),
            'P8 requires an exact published source commit.')
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=REPOSITORY, text=True).strip()
    require(actual == expected_source, 'P8 execution source differs from its publication.')
    registry.assert_sealed()
    require(sha256(read_bytes(ROOT / METADATA_RECEIPT)).hexdigest()
            == previous.registry.manifest()['metadata_provenance']['original_receipt_sha256'],
            'The original P6 companion-file publisher metadata receipt changed.')
    prerequisites = prerequisite_evidence()
    require(decode(read_bytes(ROOT / PROTOCOL)) == protocol(), 'Frozen P8 protocol differs from source.')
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
                'Uncommitted or altered P8 source/input: ' + name)
    return dict(schema='plan6-p8-preflight/1', status='PASS_PRE_MODEL', source_commit=actual,
        source_sha256=inventory, protocol_sha256=sha256(read_bytes(ROOT / PROTOCOL)).hexdigest(),
        fixture_sha256=FIXTURE_SHA256, old_features_sha256=OLD_FEATURES_SHA256,
        old_selection_sha256=OLD_SELECTION_SHA256,
        prior_p5_features_sha256=PRIOR_P5_FEATURES_SHA256,
        prior_p5_selection_sha256=PRIOR_P5_SELECTION_SHA256,
        prior_p5_model_identity=PRIOR_P5_MODEL_IDENTITY,
        prior_p6_features_sha256=PRIOR_P6_FEATURES_SHA256,
        prior_p6_selection_sha256=PRIOR_P6_SELECTION_SHA256,
        prior_p6_model_identity=PRIOR_P6_MODEL_IDENTITY,
        prior_p7_features_sha256=PRIOR_P7_FEATURES_SHA256,
        prior_p7_selection_sha256=PRIOR_P7_SELECTION_SHA256,
        prior_p7_model_identity=PRIOR_P7_MODEL_IDENTITY,
        projection_sha256=sha256(canonical(rows)).hexdigest(),
        candidate=candidate.descriptor(), model_manifest=registry.manifest(),
        model_identity=registry.manifest_identity(), model_initializations_attempted=0, model_instances=0,
        production_activation=False, quality_acceptance='NOT_ASSESSED', **prerequisites)



def finite(value, *, minimum=None, maximum=None):
    require(type(value) in (int, float) and math.isfinite(value)
            and (minimum is None or value >= minimum) and (maximum is None or value <= maximum),
            'Invalid finite P8 observation.')
    return float(value)



def anchor_identity(row, source):
    return dict(window_ordinal=1, start=0, end=len(source), window_sha256=row['source_sha256'],
                query_sha256=row['query_sha256'], whole_cosine=row['whole_cosine'],
                selected_eligible=row['whole_cosine'] >= .25)



def validate_features(report, expected_source):
    expected = preflight(expected_source)
    require(type(report) is dict and report.get('schema') == 'plan6-p8-development-features/1'
            and report.get('status') == 'COMPLETE', 'Only a complete first P8 feature receipt can be selected.')
    for key in ('source_commit', 'source_sha256', 'protocol_sha256', 'fixture_sha256', 'old_features_sha256',
                'old_selection_sha256', 'prior_p5_features_sha256', 'prior_p5_selection_sha256',
                'prior_p5_model_identity', 'prior_p6_features_sha256', 'prior_p6_selection_sha256',
                'prior_p6_model_identity', 'prior_p7_features_sha256', 'prior_p7_selection_sha256',
                'prior_p7_model_identity', 'projection_sha256', 'candidate', 'model_manifest', 'model_identity',
                *(key for key, _, _ in FROZEN_PREREQUISITES)):
        require(report.get(key) == expected[key], 'P8 feature provenance mismatch: ' + key)
    for name, number in (('model_initializations_attempted', 1), ('model_instances', 1),
                         ('scorer_calls_started', 384), ('complete_prevalidated_pairs', 384)):
        require(type(report.get(name)) is int and report[name] == number, 'Incomplete P8 count: ' + name)
    require(report.get('source_after_sha256') == expected['source_sha256']
            and report.get('source_unchanged') is True and report.get('model_after_verified') is True
            and report.get('runtime_released') is True and report.get('automatic_retry') is False
            and report.get('production_activation') is False and report.get('quality_acceptance') == 'NOT_ASSESSED'
            and report.get('versions') == candidate.RUNTIME_VERSIONS
            and report.get('python_socket_policy') == 'BLOCKED'
            and report.get('native_egress') == 'NOT_MEASURED'
            and report.get('timing_scope') == 'DEVELOPMENT_NOT_PRODUCT_LATENCY', 'P8 completion/resource contract changed.')
    require(not any(name in report for name in ('error', 'resource_cleanup_error', 'source_after_error',
                                                'completion_validation_error', 'deadline_error')),
            'A retained first P8 failure cannot be promoted to complete.')
    candidate.validate_graph_contract(report.get('graph_contract'))
    resources = report.get('resource_sizes')
    require(type(resources) is dict and set(resources) == {row['local'] for row in registry.manifest()['files']},
            'P8 resource size inventory differs from the sealed bundle.')
    for row in registry.manifest()['files']:
        size = resources[row['local']]
        require(type(size) is int and 0 < size <= row['maximum_bytes']
                and (row['bytes'] is None or size == row['bytes']), 'P8 resource byte size changed.')
    host = report.get('host')
    require(type(host) is dict and set(host) == {'system', 'machine', 'logical_cpu_count'}
            and host['system'] == 'Windows' and host['machine'] in ('AMD64', 'x86_64')
            and type(host['logical_cpu_count']) is int and 1 <= host['logical_cpu_count'] <= 256,
            'First P8 development requires the declared Windows CPU host.')
    elapsed = finite(report.get('elapsed_seconds'), minimum=0)
    require(elapsed < DEADLINE, 'Late P8 completion is not a complete finite run.')
    finite(report.get('load_seconds'), minimum=0, maximum=elapsed)
    docs, _, original = original_inputs()
    rows = report.get('scopes')
    require(type(rows) is list and len(rows) == 384, 'P8 must retain all384 first pair records.')
    measured = 0.0
    for row, old in zip(rows, original):
        require(type(row) is dict and set(row) == set(old) | {'status', 'anchors', 'eligible_max_score'}
                and all(row.get(key) == value and type(row.get(key)) is type(value)
                                         for key, value in old.items()) and row.get('status') == 'COMPLETE',
                'P8 source/query/label/history changed or a first pair is incomplete.')
        anchors = row.get('anchors')
        require(type(anchors) is list and len(anchors) == 1 and type(anchors[0]) is dict,
                'P8 frozen source must retain its one exact original window.')
        anchor = anchors[0]
        expected_anchor = anchor_identity(old, docs[old['document_ordinal'] - 1]['text'])
        require(set(anchor) == set(expected_anchor) | {
                    'score', 'query_tokens', 'source_tokens', 'prefix_tokens', 'body_tokens',
                    'suffix_tokens', 'pair_tokens', 'input_ids_sha256', 'no_logit', 'yes_logit',
                    'no_logit_f32_hex', 'yes_logit_f32_hex', 'elapsed_milliseconds'}
                and all(anchor.get(key) == value and type(anchor.get(key)) is type(value)
                    for key, value in expected_anchor.items()), 'P8 scored a different query/source window.')
        score = finite(anchor.get('score'))
        for name in ('query_tokens', 'source_tokens', 'prefix_tokens', 'body_tokens', 'suffix_tokens', 'pair_tokens'):
            require(type(anchor.get(name)) is int and 0 < anchor[name] <= candidate.MAX_PAIR_TOKENS,
                    'Invalid complete P8 template token count.')
        require(anchor['pair_tokens'] == anchor['prefix_tokens'] + anchor['body_tokens'] + anchor['suffix_tokens'],
                'P8 complete official template token equation changed.')
        require(type(anchor.get('input_ids_sha256')) is str
                and re.fullmatch('[0-9a-f]{64}', anchor['input_ids_sha256']),
                'P8 exact native input ID identity is missing.')
        for name in ('no_logit', 'yes_logit'):
            value = finite(anchor.get(name))
            encoded = anchor.get(name + '_f32_hex')
            require(type(encoded) is str and re.fullmatch('[0-9a-f]{8}', encoded),
                    'P8 original float32 output bytes are missing.')
            require(float(struct.unpack('<f', bytes.fromhex(encoded))[0]).hex() == value.hex()
                    and struct.pack('<f', value).hex() == encoded,
                    'P8 raw no/yes number differs from its exact float32 output bytes.')
        require(score.hex() == (float(anchor['yes_logit']) - float(anchor['no_logit'])).hex(),
                'P8 score differs from the exact binary64 yes-minus-no arithmetic.')
        measured += finite(anchor.get('elapsed_milliseconds'), minimum=0, maximum=elapsed * 1000)
        expected_max = score if expected_anchor['selected_eligible'] else None
        require(row.get('eligible_max_score') == expected_max
                and (expected_max is None or type(row.get('eligible_max_score')) in (int, float)),
                'P8 document maximum included an ineligible anchor or altered its score.')
    require(measured <= elapsed * 1000 + .001, 'P8 scorer-call time exceeds complete collection time.')
    return rows



def select_rows(rows):
    """One predeclared midpoint; every original raw and product prediction is retained."""
    require(type(rows) is list and len(rows) == 384, 'P8 selection requires its full384 denominator.')
    require([row['ordinal'] for row in rows] == list(range(1, 385))
            and all(type(row['positive']) is bool and type(row['lexical']) is bool
                    and row['language'] in ('uk', 'en', 'sk') and type(row['p3_admitted']) is bool
                    and type(row['p4_admitted']) is bool and type(row['p5_admitted']) is bool
                    and type(row['p6_admitted']) is bool and type(row['p7_admitted']) is bool
                    and row['subgroup'] in (('positive',) if row['positive'] else ('wrong-edition', 'original-negative'))
                    and type(row['anchors']) is list and len(row['anchors']) == 1 for row in rows)
            and sum(row['positive'] for row in rows) == 36
            and all(sum(row['positive'] and row['language'] == language for row in rows) == 12
                    for language in ('uk', 'en', 'sk')), 'P8 selection labels/order/denominators changed.')
    for row in rows:
        finite(row['whole_cosine'], minimum=-1.000001, maximum=1.000001)
    scores = [finite(row['anchors'][0]['score']) for row in rows]
    high = min(score for row, score in zip(rows, scores) if row['positive'])
    lower_scores = [score for score in scores if score < high]
    low = max(lower_scores) if lower_scores else None
    midpoint = None if low is None else low / 2.0 + high / 2.0
    interval_valid = low is not None and math.isfinite(midpoint) and low < midpoint < high
    raw_mask = [score >= high for score in scores]
    predictions = [bool(row['lexical'] or row['whole_cosine'] >= .25 and accepted)
                   for row, accepted in zip(rows, raw_mask)]
    midpoint_raw_mask = [score >= midpoint for score in scores] if interval_valid else None
    midpoint_predictions = [bool(row['lexical'] or row['whole_cosine'] >= .25 and accepted)
                            for row, accepted in zip(rows, midpoint_raw_mask)] if interval_valid else None
    mask_equal = interval_valid and midpoint_raw_mask == raw_mask and midpoint_predictions == predictions
    cutoff = midpoint if mask_equal else None
    counts = {}
    for group in ('overall', 'uk', 'en', 'sk'):
        pairs = [(row, hit) for row, hit in zip(rows, predictions) if group == 'overall' or row['language'] == group]
        counts[group] = dict(positive=sum(row['positive'] for row, _ in pairs),
            retained_positive=sum(row['positive'] and hit for row, hit in pairs),
            negative=sum(not row['positive'] for row, _ in pairs),
            admitted_negative=sum(not row['positive'] and hit for row, hit in pairs))
    negative_by_subgroup = {group: sum(hit and row['subgroup'] == group for row, hit in zip(rows, predictions))
                            for group in ('original-negative', 'wrong-edition')}
    feasible = mask_equal and counts['overall']['retained_positive'] == 36 and counts['overall']['admitted_negative'] <= 53
    return dict(schema='plan6-p8-development-selection/1',
        status='CANDIDATE_REQUIRES_ACTUAL_REPLAY' if feasible else 'NO_FEASIBLE_CANDIDATE',
        rule='fixed all-positive inclusive mask, strict midpoint to its adjacent lower development score',
        cutoff=cutoff, cutoff_hex=cutoff.hex() if cutoff is not None else None,
        interval=dict(low=low, low_hex=low.hex() if low is not None else None,
                      high=high, high_hex=high.hex(),
                      midpoint=midpoint, midpoint_hex=midpoint.hex() if midpoint is not None else None,
                      strict_interior=interval_valid),
        selection_failure=None if mask_equal else 'NO_DISTINCT_LOWER_SCORE_OR_NO_EXACT_MASK_PRESERVING_INTERIOR',
        reference_raw_predictions=raw_mask, midpoint_raw_predictions=midpoint_raw_mask,
        midpoint_predictions=midpoint_predictions, exact_mask_equality=mask_equal,
        lower_witness_ordinals=[row['ordinal'] for row, score in zip(rows, scores) if score == low],
        negative_labels_choose_numeric_midpoint=True, exposed_scores_used=False, epsilon=None,
        cutoff_witness_ordinals=[row['ordinal'] for row, score in zip(rows, scores) if row['positive'] and score == high],
        counts=counts, negative_by_subgroup=negative_by_subgroup,
        original_negative_queries=len({row['query_ordinal'] for row, hit in zip(rows, predictions)
                                       if hit and row['subgroup'] == 'original-negative'}),
        wrong_edition_queries=len({row['query_ordinal'] for row, hit in zip(rows, predictions)
                                  if hit and row['subgroup'] == 'wrong-edition'}),
        predictions=predictions, admitted=sum(predictions), rejected=384 - sum(predictions),
        p3_difference_ordinals=[row['ordinal'] for row, hit in zip(rows, predictions) if row['p3_admitted'] != hit],
        p4_difference_ordinals=[row['ordinal'] for row, hit in zip(rows, predictions) if row['p4_admitted'] != hit],
        p5_difference_ordinals=[row['ordinal'] for row, hit in zip(rows, predictions) if row['p5_admitted'] != hit],
        p6_difference_ordinals=[row['ordinal'] for row, hit in zip(rows, predictions) if row['p6_admitted'] != hit],
        p7_difference_ordinals=[row['ordinal'] for row, hit in zip(rows, predictions) if row['p7_admitted'] != hit],
        negative_delta_vs_p7=counts['overall']['admitted_negative'] - 52,
        negative_delta_vs_p3=counts['overall']['admitted_negative'] - 53,
        negative_delta_vs_p4=counts['overall']['admitted_negative'] - 52,
        negative_delta_vs_p5=counts['overall']['admitted_negative'] - 29,
        negative_delta_vs_p6=counts['overall']['admitted_negative'] - 39,
        production_readiness='NOT_READY_FOR_PRODUCTION', production_activation=False,
        quality_acceptance='NOT_ASSESSED', model_inference_performed_by_selector=False,
        automatic_retry=False)



def collect(model_directory, expected_source, checkpoint):
    began = monotonic()
    result = dict(schema='plan6-p8-development-features/1', status='INCOMPLETE',
        source_commit=expected_source, scopes=[], model_initializations_attempted=0,
        model_instances=0, scorer_calls_started=0, complete_prevalidated_pairs=0,
        automatic_retry=False, production_activation=False, quality_acceptance='NOT_ASSESSED',
        timing_scope='DEVELOPMENT_NOT_PRODUCT_LATENCY', native_egress='NOT_MEASURED',
        python_socket_policy='BLOCKED', runtime_released=False, model_after_verified=False)
    scorer = None

    def check():
        if monotonic() - began >= DEADLINE:
            raise TimeoutError('First finite P8 development deadline exceeded.')

    def failure(exc, field='error'):
        result['status'] = 'FAIL'
        value = dict(type=type(exc).__name__, message=str(exc))
        if 'error' not in result:
            result['error'] = value
        elif field != 'error':
            result[field] = value

    def no_network(*args, **kwargs):
        raise AssertionError('Network prohibited during first P8 score collection.')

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
            scorer = candidate.P8PairScorer(model_directory)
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
                require(type(values) is list and len(values) == 1, 'P8 first pair result missing.')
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
            require(result['source_unchanged'], 'P8 source or original inputs changed during collection.')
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
            failure(TimeoutError('P8 completion including cleanup/validation exceeded its fixed deadline.'), 'deadline_error')
        checkpoint(result)
        # Publishing a receipt is part of this attempt. A late final write must
        # not leave a selectable COMPLETE result within the outer hard bound.
        if monotonic() - began >= DEADLINE and result['status'] == 'COMPLETE':
            failure(TimeoutError('P8 final receipt publication exceeded its fixed deadline.'), 'deadline_error')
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
        require(not args.output.exists(), 'Preserve the original first P8 output.')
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
