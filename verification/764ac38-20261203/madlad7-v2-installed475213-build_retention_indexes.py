from pathlib import Path
from collections import defaultdict
import base64, hashlib, json

ROOT = Path('/tmp/resonance-completion25-764ac38')

def identity(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
            'git_blob_computed': hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()}

def read(name):
    return json.loads((ROOT / name).read_bytes())

def save(name, value):
    raw = (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    (ROOT / name).write_bytes(raw)
    return identity(raw)

created_rows = [json.loads(line) for line in (ROOT / 'git-created.jsonl').read_text().splitlines()]
created = {row['git_blob']: row for row in created_rows}
plan = read('retention-create-plan.json')
assert len(created) == len(created_rows) == len(plan) == 694
assert set(created) == {row['git_blob'] for row in plan}
for row in plan:
    stored = created[row['git_blob']]
    assert stored['created'] is True
    assert stored['readback'] in ('EXACT_COMPLETE_UTF8_BYTES', 'EXACT_COMPLETE_BASE64_TEXT', 'EXACT_PRIOR_IMMUTABLE_READBACK')
    raw = Path(row['local_path']).read_bytes()
    actual = identity(raw)
    assert actual['bytes'] == row['bytes'] == stored['bytes']
    assert actual['sha256'] == row['sha256'] == stored['sha256']
    assert actual['git_blob_computed'] == row['git_blob'] == stored['git_blob']

archive_plan = read('archive-chunk-plan.json')
assert len(archive_plan) == 292
parts = []
whole_parts = []
offset = 0
for part, row in enumerate(archive_plan):
    assert row['part'] == part and row['offset'] == offset
    encoded = Path(row['local_path']).read_bytes()
    assert len(encoded) == row['bytes'] <= 190000
    raw = base64.b64decode(encoded, validate=True)
    assert base64.b64encode(raw) == encoded
    assert len(raw) == row['raw_bytes'] and hashlib.sha256(raw).hexdigest() == row['raw_sha256']
    whole_parts.append(raw)
    offset += len(raw)
    parts.append({'part': part, 'offset': row['offset'], 'raw_bytes': row['raw_bytes'],
        'raw_sha256': row['raw_sha256'], 'blob': row['git_blob'], 'bytes': row['bytes'],
        'sha256': row['sha256'], 'encoding': 'base64', 'readback': created[row['git_blob']]['readback']})
archive_raw = b''.join(whole_parts)
assert archive_raw == (ROOT / 'native475213.zip').read_bytes()
assert len(archive_raw) == 40868593
assert hashlib.sha256(archive_raw).hexdigest() == '3ce2864ff35b326ee7c5c99116f702c07fa07122f257c1756de07323a13223bb'
archive = {'schema': 'resonance-lossless-original-zip-chunks/1', 'status': 'COMPLETE_EXACT_READBACK',
    'repository': 'Oleksii-debug/AudioTacticalFPS', 'run': 47521320880, 'job': 145678115744,
    'artifact_id': 15937271388, 'actual_run_conclusion': 'success', 'archive': identity(archive_raw),
    'whole_git_blob_created_by_this_recovery': False, 'maximum_encoded_chunk_bytes': 190000,
    'parts': parts,
    'reconstruction': 'Fetch each exact ASCII Git blob in part order, verify encoded bytes/SHA256, strictly base64-decode each complete part, verify raw bytes/SHA256 and contiguous offsets, concatenate and verify whole bytes/SHA256/Git identity. Open the exact ZIP and verify every original member against its unchanged evidence-inventory.json.',
    'scope': 'Complete original archive including all310 original members and the unchanged sole nested owner kit. No projection, recompression, repair or acceptance.'}
archive_id = save('archive-chunk-index.json', archive)

groups = defaultdict(list)
text_plan = read('text-chunk-plan.json')
assert len(text_plan) == 141
for row in text_plan:
    groups[row['original_path']].append(row)
text_files = []
for name, rows in sorted(groups.items()):
    rows.sort(key=lambda row: row['part'])
    offset = 0
    raw_parts = []
    parts = []
    for part, row in enumerate(rows):
        assert row['part'] == part and row['offset'] == offset
        raw = Path(row['local_path']).read_bytes()
        raw.decode('utf-8')
        assert len(raw) == row['bytes'] <= 190000
        raw_parts.append(raw)
        offset += len(raw)
        parts.append({'part': part, 'offset': row['offset'], 'blob': row['git_blob'], 'bytes': row['bytes'],
            'sha256': row['sha256'], 'encoding': 'utf-8', 'readback': created[row['git_blob']]['readback']})
    raw = b''.join(raw_parts)
    original = ROOT / 'job.log' if name == '@terminal/job.log' else ROOT / 'originals' / name
    assert raw == original.read_bytes()
    text_files.append({'path': name, **identity(raw), 'whole_git_blob_created_by_this_recovery': False, 'parts': parts})
text = {'schema': 'resonance-lossless-original-text-chunks/1', 'status': 'COMPLETE_EXACT_READBACK',
    'repository': 'Oleksii-debug/AudioTacticalFPS', 'run': 47521320880, 'job': 145678115744,
    'actual_run_conclusion': 'success', 'maximum_chunk_bytes': 190000, 'files': text_files,
    'reconstruction': 'Fetch and verify each exact UTF8 Git blob in part order. Concatenate its original bytes with no newline/BOM normalization or JSON parsing/reserialization. Verify whole original bytes/SHA256/Git identity.',
    'scope': 'Complete raw original text, including both complete live/settled native journals and the full terminal log. No repair, truncation or acceptance.'}
text_id = save('text-chunk-index.json', text)

member_rows = read('original-members.json')
represented = []
for row in member_rows:
    value = dict(row)
    blob = value.pop('git_blob')
    value['git_blob_computed'] = blob
    if blob in created:
        value.update({'durable_representation': 'EXACT_WHOLE_GIT_BLOB', 'blob': blob,
            'readback': created[blob]['readback']})
    elif row['path'] in groups:
        value.update({'durable_representation': 'EXACT_UTF8_CHUNK_REASSEMBLY',
            'whole_git_blob_created_by_this_recovery': False, 'text_index': text_id,
            'part_count': len(groups[row['path']])})
    else:
        assert row['path'] == 'delivered-kit/Resonance-MADLAD7-V2-Owner-Kit.zip'
        value.update({'durable_representation': 'EXACT_MEMBER_OF_LOSSLESS_ORIGINAL_ZIP',
            'whole_git_blob_created_by_this_recovery': False, 'archive_index': archive_id,
            'archive_member_path': row['path']})
    represented.append(value)
assert len(represented) == 310 and sum(row['bytes'] for row in represented) == 60133231
manifest = {'schema': 'resonance-native-original-durability-manifest/1', 'status': 'COMPLETE_LOSSLESS_ORIGINALS_NOT_ACCEPTANCE',
    'actual_run_conclusion': 'success', 'repository': 'Oleksii-debug/AudioTacticalFPS',
    'run': 47521320880, 'job': 145678115744, 'artifact_id': 15937271388,
    'original_members': len(represented), 'original_bytes': sum(row['bytes'] for row in represented),
    'archive_index': archive_id, 'text_index': text_id, 'members': represented,
    'important': 'Whole archive/large-original Git IDs are computed content identities only. Actual created/readback blobs are explicitly named in whole-file or chunk rows; no computed huge identity is a tree row. Every original byte is recoverable through the stated complete representation.'}
manifest_id = save('original-durability-manifest.json', manifest)
print(json.dumps({'archive_index': archive_id, 'text_index': text_id, 'manifest': manifest_id,
    'unique_blobs': len(created), 'archive_parts': len(archive_plan), 'text_parts': len(text_plan),
    'direct_member_rows': sum('blob' in row for row in represented), 'large_text_files': len(groups)}))
