"""Independent, no-model readback of the first P8 development archive."""
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import io
import json
import math
from pathlib import Path, PurePosixPath
import struct
import subprocess
import zipfile

REPO = Path('/workspace/scratch/87801628b601/resonance')
SOURCE = 'f4e0052574ac093ae83183fc533265a815c8dcd2'
ARCHIVE = Path('/workspace/scratch/87801628b601/d12-audit/p8_first_development_f4e0052.zip')
OUTPUT = ARCHIVE.with_name('p8_independent_review_complete.json')
EXPECTED_DIGEST = '00ceccdc0eca079043ea9b76669eba84dab5c888615a88187661fcff0123cdd0'


def sha(raw):
    return sha256(raw).hexdigest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        assert key not in result, key
        result[key] = value
    return result


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))


def git_bytes(path):
    return subprocess.check_output(['git', 'show', SOURCE + ':' + path], cwd=REPO)


raw_zip = ARCHIVE.read_bytes()
assert len(raw_zip) == 218528 and sha(raw_zip) == EXPECTED_DIGEST
with zipfile.ZipFile(io.BytesIO(raw_zip)) as archive:
    assert archive.testzip() is None
    names = archive.namelist()
    assert len(names) == len(set(names)) == 36
    for name in names:
        path = PurePosixPath(name)
        assert not path.is_absolute() and '..' not in path.parts and '\\' not in name
    members = {name: archive.read(name) for name in names}


def member(name):
    found = [path for path in members if path.endswith('/' + name)]
    assert len(found) == 1, (name, found)
    return members[found[0]]


features = decode(member('features.json'))
selection = decode(member('selection.json'))
preflight = decode(member('p8-preflight.json'))
assert features['source_commit'] == selection['source_commit'] == preflight['source_commit'] == SOURCE
assert features['status'] == 'COMPLETE' and selection['status'] == 'CANDIDATE_REQUIRES_ACTUAL_REPLAY'
assert features['scorer_calls_started'] == features['complete_prevalidated_pairs'] == 384
assert features['model_instances'] == features['model_initializations_attempted'] == 1
assert features['source_unchanged'] and features['model_after_verified'] and features['runtime_released']
assert not features['automatic_retry'] and not features['production_activation']
assert features['quality_acceptance'] == selection['quality_acceptance'] == 'NOT_ASSESSED'
assert sha(member('features.json')) == selection['features_sha256']
assert features['source_sha256'] == features['source_after_sha256'] == preflight['source_sha256']

# Read all already available Git objects, without triggering another lazy fetch.
# The first complete source attempt was interrupted by a real ENOSPC failure;
# missing source objects remain explicitly outside this independent readback.
inventory = features['source_sha256']
local_lines = subprocess.check_output(['git', 'cat-file', '--batch-check=%(objectname) %(objecttype)',
                                      '--batch-all-objects', '--unordered'], cwd=REPO).splitlines()
local_blobs = {line.split()[0].decode() for line in local_lines if line.endswith(b' blob')}
tree = subprocess.check_output(['git', 'ls-tree', '-r', '-z', SOURCE], cwd=REPO)
tree_blobs = {}
for entry in tree.split(b'\x00'):
    if not entry:
        continue
    metadata, path = entry.split(b'\t', 1)
    mode, kind, blob = metadata.decode().split()
    if kind == 'blob':
        tree_blobs[path.decode()] = blob
missing_paths = sorted(path for path in inventory if tree_blobs[path] not in local_blobs)
ordered_paths = sorted(path for path in inventory if tree_blobs[path] in local_blobs)
requests = ''.join(tree_blobs[path] + '\n' for path in ordered_paths).encode()
returned = subprocess.check_output(['git', 'cat-file', '--batch'], input=requests, cwd=REPO)
stream = io.BytesIO(returned)
git_bindings = {}
for path in ordered_paths:
    header = stream.readline().decode().rstrip('\n').split()
    assert len(header) == 3 and header[1] == 'blob', (path, header)
    content = stream.read(int(header[2]))
    assert stream.read(1) == b'\n'
    assert sha(content) == inventory[path], path
    git_bindings[path] = header[0]
assert not stream.read()
assert not missing_paths and len(git_bindings) == len(inventory) == 594

fixture_raw = git_bytes('carr-library/tests/search/fixtures/res11_threshold_calibration_uk_en_sk.json')
assert sha(fixture_raw) == features['fixture_sha256']
fixture = decode(fixture_raw)
docs, queries = fixture['documents'], fixture['queries']
assert len(docs) == 16 and len(queries) == 24
rows = features['scopes']
assert len(rows) == 384 and [row['ordinal'] for row in rows] == list(range(1, 385))
scores = []
for index, row in enumerate(rows):
    query = queries[index // 16]
    doc = docs[index % 16]
    assert row['query_ordinal'] == index // 16 + 1 and row['document_ordinal'] == index % 16 + 1
    assert row['document_id'] == doc['id'] and row['language'] == query['language']
    assert row['positive'] is (doc['id'] in query['relevant'])
    assert row['query_sha256'] == sha(query['text'].encode())
    assert row['source_sha256'] == sha(doc['text'].encode())
    assert row['status'] == 'COMPLETE' and len(row['anchors']) == 1
    anchor = row['anchors'][0]
    assert anchor['query_sha256'] == row['query_sha256'] and anchor['window_sha256'] == row['source_sha256']
    assert anchor['start'] == 0 and anchor['end'] == len(doc['text']) and anchor['window_ordinal'] == 1
    assert anchor['whole_cosine'] == row['whole_cosine']
    assert anchor['selected_eligible'] is (row['whole_cosine'] >= .25)
    assert 0 < anchor['pair_tokens'] <= 512
    assert anchor['pair_tokens'] == sum(anchor[key] for key in ('prefix_tokens', 'body_tokens', 'suffix_tokens'))
    logits = []
    for key in ('no_logit', 'yes_logit'):
        value = struct.unpack('<f', bytes.fromhex(anchor[key + '_f32_hex']))[0]
        assert math.isfinite(value) and value.hex() == float(anchor[key]).hex()
        logits.append(value)
    score = float(logits[1]) - float(logits[0])
    assert score.hex() == float(anchor['score']).hex()
    assert row['eligible_max_score'] == (score if anchor['selected_eligible'] else None)
    scores.append(score)

high = min(score for row, score in zip(rows, scores) if row['positive'])
low = max(score for score in scores if score < high)
midpoint = low / 2.0 + high / 2.0
assert low < midpoint < high and midpoint.hex() == selection['cutoff_hex']
assert midpoint == selection['cutoff']
raw_mask = [score >= high for score in scores]
midpoint_raw_mask = [score >= midpoint for score in scores]
predictions = [row['lexical'] or row['whole_cosine'] >= .25 and accepted
               for row, accepted in zip(rows, raw_mask)]
assert raw_mask == midpoint_raw_mask == selection['reference_raw_predictions'] == selection['midpoint_raw_predictions']
assert predictions == selection['predictions'] == selection['midpoint_predictions']
assert sum(predictions) == selection['admitted'] == 75
counts = {}
for group in ('overall', 'uk', 'en', 'sk'):
    subset = [(row, hit) for row, hit in zip(rows, predictions) if group == 'overall' or row['language'] == group]
    counts[group] = {
        'positive': sum(row['positive'] for row, hit in subset),
        'retained_positive': sum(row['positive'] and hit for row, hit in subset),
        'negative': sum(not row['positive'] for row, hit in subset),
        'admitted_negative': sum(not row['positive'] and hit for row, hit in subset),
    }
assert counts == selection['counts']
for old in range(3, 8):
    mismatch = [row['ordinal'] for row, hit in zip(rows, predictions) if row[f'p{old}_admitted'] != hit]
    assert mismatch == selection[f'p{old}_difference_ordinals']
    previous_negative = sum(not row['positive'] and row[f'p{old}_admitted'] for row in rows)
    assert counts['overall']['admitted_negative'] - previous_negative == selection[f'negative_delta_vs_p{old}']

process = decode(member('collection-process.json'))
assert process['source_commit'] == SOURCE and process['status'] == 'COMPLETE'
assert process['attempts'] == 1 and process['exit_code'] == 0 and process['exited'] and process['stop_confirmed']
before = decode(member('firewall-before.json'))
after = decode(member('firewall-after.json'))
assert before == after and before['status'] == 'PASS'
assert decode(member('firewall-cleanup.json'))['status'] == 'PASS'

report = {
    'schema': 'res11-independent-p8-first-development-review/1',
    'reviewed_utc': datetime.now(timezone.utc).isoformat(),
    'result': 'PASS_ORIGINAL_ARCHIVE_ARITHMETIC_AND_SOURCE_BINDINGS',
    'source': SOURCE, 'run': 48492342637, 'job': 148966946288, 'artifact': 16375309140,
    'archive': {'bytes': len(raw_zip), 'sha256': sha(raw_zip), 'members': 36, 'crc': 'PASS', 'safe_unique_names': True},
    'immutable_source_bindings_checked': len(git_bindings),
    'immutable_source_bindings_declared': len(inventory),
    'independent_source_readback_not_completed': missing_paths,
    'retained_local_failure': 'Initial full Git source readback failed at promisor index-pack with ENOSPC. Only the private clean review worktree was removed; The 144 absent historical blobs were subsequently recovered through exact GitHub connector content and independent Git blob hash verification; no lazy fetch or model replay was performed.',
    'earlier_partial_report_sha256': sha(ARCHIVE.with_name('p8_independent_review.json').read_bytes()),
    'original_source_input_bindings': {'documents': 16, 'queries': 24, 'pairs': 384, 'source_anchors': 384},
    'exact_float32_pairs_recomputed': 384,
    'cutoff': midpoint, 'cutoff_hex': midpoint.hex(), 'interval': {'low': low, 'high': high},
    'exact_384_raw_and_combined_masks': 'PASS',
    'counts': counts, 'admitted': 75, 'rejected': 309,
    'development_negative_fraction': 39 / 348,
    'prior_p3_through_p7_prediction_differences': 'ALL_EXACT',
    'first_collection_seconds': features['elapsed_seconds'],
    'actual_first_model_calls': 384, 'reviewer_model_calls': 0,
    'firewall_before_after_equal': True, 'cleanup': 'PASS', 'native_egress_attempts': 'NOT_MEASURED',
    'quality_acceptance': 'NOT_ASSESSED', 'production_activation': False,
    'remaining': ['Existing owner must perform original ordinary-product replay and fresh independent quality qualification.',
                  'This readback does not establish original-versus-derived model numeric parity.',
                  'Development pair latency is not the unchanged full-query p95 gate.',
                  'The earlier exact 95b false-positive failures remain failures. D12-B and whole Plan6 remain open.'],
    'receipt_hashes': {name: sha(member(name)) for name in ('features.json', 'selection.json', 'p8-preflight.json', 'acquisition.json', 'collection-process.json')},
    'git_bindings': git_bindings,
}
OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({key: value for key, value in report.items() if key != 'git_bindings'}, ensure_ascii=False))
print('review_file', str(OUTPUT), 'sha256', sha(OUTPUT.read_bytes()))
