"""Independent read-only review of retained 22cc Windows native artifacts.

No product imports, executable payloads, network requests or model calls.
Run: python review_native.py PATH_TO_THIS_EVIDENCE_DIRECTORY
"""
import base64
from collections import Counter
import gzip
from hashlib import sha1, sha256
import io
import json
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import zipfile

SOURCE = '22cc52c857de60a6ffe542d3eca80b6d3e693cf1'
ROOT = Path(sys.argv[1]).resolve()

def load(raw):
    return json.loads(raw.decode('utf-8-sig'))

def blob(raw):
    return sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()

def read(z, member):
    return load(z.read(member))

def archive(name, size, digest, count):
    raw = (ROOT / name).read_bytes()
    assert len(raw) == size and sha256(raw).hexdigest() == digest, name
    z = zipfile.ZipFile(io.BytesIO(raw))
    assert z.testzip() is None and len(z.infolist()) == len(set(z.namelist())) == count
    return z, dict(file=name, bytes=size, sha256=digest, members=count, crc='PASS')

pre, pre_id = archive('prerequisites.zip', 44705, '38c606e5a3429b2f5c7c54c1ea52b13bd2204c329d05b29cb335df75835cfa98', 20)
actual, actual_id = archive('ordinary.zip', 63348, '29bb4f93aef008933422c10ac710374fdb6a8938482f0e175243835fca052638', 52)
old, old_id = archive('historical-original.zip', 72044, 'f850ddda2787aa9b138a5077915d02739321f5fcedd891e132af042f7e4b01cc', 55)
execution = read(actual, 'ordinary-route/execution.json')
preflight = read(pre, 'preflight/preflight.json')
assert preflight['status'] == execution['status'] == 'PASS' and preflight['model_calls'] == 0
assert execution['preflight'] == dict(bytes=len(pre.read('preflight/preflight.json')), sha256=sha256(pre.read('preflight/preflight.json')).hexdigest())
assert execution['source_before'] == execution['source_after'] and execution['source_before']['source_commit'] == SOURCE

sources, source_hashes = [], {}
for entry in load(gzip.decompress((ROOT / 'source-readback.json.gz').read_bytes())):
    assert entry['encoding'] == 'base64'
    raw = base64.b64decode(entry['content'])
    digest = sha256(raw).hexdigest()
    assert blob(raw) == entry['sha'] and digest == entry['expected_sha256'], entry['path']
    source_hashes[entry['path']] = digest
    sources.append(dict(path=entry['path'], bytes=len(raw), git_blob=entry['sha'], sha256=digest))
assert len(sources) == 13 and source_hashes == execution['source_before']['source_sha256']

tests = []
for member, total in [('observer-controls.txt', 70), ('dynamic-menu-controls.txt', 228)]:
    text = pre.read(member).decode('utf-8-sig')
    passed = re.findall(r'^(.+?) PASSED(?: |$)', text, re.M)
    assert len(passed) == len(set(passed)) == total
    assert re.search(rf'=+ {total} passed in [0-9.]+s =+', text)
    assert not re.search(r'^.* (?:FAILED|ERROR|SKIPPED|XFAIL|XPASS)(?: |$)', text, re.M)
    tests.append(dict(member=member, passed=total, failed=0, skipped=0))

native = []
for z, member, total, transport in [(pre, 'native-en.json', 113, 'SYNTHETIC_NO_NETWORK'), (pre, 'native-uk.json', 113, 'SYNTHETIC_NO_NETWORK'), (actual, 'ordinary-route/native-route.json', 116, 'ORDINARY_DIRECTTRANSPORT_LOOPBACK')]:
    d = read(z, member)
    assert d['status'] == d['windows_native'] == 'PASS' and not d['errors']
    assert len(d['checks']) == total and len(d['keyboard_events']) == 82 and d['model_transport'] == transport
    assert d['physical_keyboard'] == d['nvda'] == 'NOT_RUN'
    assert len(d['native_providers']) == 11 and len(d['native_menus']) == 4
    assert all(m['opened'] and m['closed'] and m['selected'] == m['target'] for m in d['native_menus'])
    assert all(a['observed'] for a in d['button_key_activations'])
    for provider in d['native_providers']:
        assert provider['status'] == 'PASS'
        for row in provider['rows']:
            for kind in ['uia', 'msaa']:
                seen = row[kind]
                assert seen['result'] == 'OBSERVED' and seen['name'] == row['expected_name'] and seen['role'] == row['expected_' + kind + '_role']
                if 'expected_value' in row:
                    value = seen['value_observation']
                    # The pinned native validator explicitly permits Win32
                    # CRLF in multiline display values. Raw archive bytes and
                    # the original source/notes are never normalized.
                    text = value['value']
                    if row['value_pattern'] == 'multiline':
                        text = text.replace('\r\n', '\n')
                    assert value['result'] == 'OBSERVED' and value['complete'] and text == row['expected_value']
            if row.get('expected_focus'):
                assert row['uia']['has_focus'] and row['msaa']['state'] & 4
    for key, digest in d['source_sha256'].items():
        assert source_hashes['src/' + key.replace('.', '/') + '.py'] == digest
    native.append(dict(member=member, language=d['language'], checks=total, keyboard_events=82, native_provider_states=11, menu_selections=4, seconds=d['native_scenario_seconds'], model_transport=transport))

assert execution['model_posts'] == execution['model_posts_sent'] == execution['maximum_model_posts'] == 2
assert not execution['automatic_retry'] and not execution['observer_violations']
calls = [read(actual, 'ordinary-route/call-%d.json' % n) for n in [1, 2]]
approvals = [read(actual, 'ordinary-route/approval-%d.json' % n) for n in [1, 2]]
assert calls == execution['original_calls'] and approvals == execution['original_approvals']
for n, (call, approval) in enumerate(zip(calls, approvals), 1):
    assert call['ordinal'] == n and call['sent'] and call['peer'] == ['127.0.0.1', 18089]
    assert call['profile']['local'] and call['profile']['credential_ref'] is None
    raw = actual.read('ordinary-route/' + call['request']['file'])
    assert len(raw) == call['request']['bytes'] and sha256(raw).hexdigest() == call['request']['sha256']
    a = approval['approval']
    assert a['mode'] == 'LOCAL_ONLY' and a['allow_loopback'] and a['max_calls'] == 1 and a['budget_micros'] == 0
    assert a['request_hashes'] == [approval['request_fingerprint']] and a['profile_fingerprint'] == approval['profile_fingerprint']
response = actual.read('ordinary-route/response-1.json')
assert len(response) == calls[0]['response']['bytes'] and sha256(response).hexdigest() == calls[0]['response']['sha256']
assert calls[0]['status'] == 'RETURNED_ORIGINAL_BYTES' and calls[0]['original_response_retained']
assert load(response)['choices'][0]['finish_reason'] == 'stop' and 'ordinary-route/response-2.json' not in actual.namelist()
stop = read(actual, 'ordinary-route/first-stop-outcome.json')
elapsed = stop['settled_at'] - stop['stop_click_started']
assert stop['call'] == calls[1] and not stop['retry'] and stop['saved_note_count'] == 2
assert calls[1]['cancelled_observed'] and calls[1]['sent_at'] <= stop['stop_click_started'] <= calls[1]['finished'] <= stop['settled_at'] and 0 <= elapsed <= 30

saved = read(actual, 'ordinary-route/save-and-reopen.json')
original = read(actual, 'ordinary-route/original-evidence.json')
assert saved['saved_note_count'] == 2 and saved['original_note_preserved'] and saved['reopened_rows_equal']
assert saved['model_posts_before_reopen'] == saved['model_posts_after_reopen'] == 1
with tempfile.TemporaryDirectory(prefix='native-retained-review-') as name:
    tmp = Path(name)
    def rows(filename, table):
        path = tmp / filename
        path.write_bytes(actual.read('ordinary-route/synthetic-library-parent/library/' + filename))
        with sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True) as db:
            db.row_factory = sqlite3.Row
            assert db.execute('pragma integrity_check').fetchone()[0] == 'ok'
            return [dict(row) for row in db.execute('select * from ' + table)]
    evidence = rows('library.sqlite', 'research_evidence')
    operations = rows('api-operations.sqlite', 'operation')
    assert len(evidence) == 2 and Counter(x['note'] for x in evidence) == Counter(saved['notes'])
    retained = next(x for x in evidence if x['note'] == original['original_note'])
    generated = next(x for x in evidence if x is not retained)
    before, after = json.loads(retained['payload']), json.loads(generated['payload'])
    assert after['primary'] == before and after['references'][0]['snapshot'] == before and after['references'][0]['evidence'] == retained['id']
    for row in evidence:
        assert sha256(row['payload'].encode()).hexdigest() == row['checksum']
    for anchor in before['anchors']:
        raw = actual.read('ordinary-route/synthetic-library-parent/library/originals/' + anchor['identity']['asset_sha256'] + '.txt')
        assert sha256(raw).hexdigest() == anchor['identity']['asset_sha256']
        assert raw.decode()[anchor['start']:anchor['end']] == anchor['quote']
        assert anchor['metadata']['title'] == original['title'] and anchor['metadata']['edition'] == original['edition']
    expected = [row for n in [1, 2] for row in read(actual, 'ordinary-route/ledger-%d.json' % n)]
    assert sorted(operations, key=lambda x:x['id']) == sorted(expected, key=lambda x:x['id'])
    assert [row['state'] for row in expected] == ['complete', 'uncertain']
    for row, approval in zip(expected, approvals):
        assert row['id'] == approval['operation_id'] and row['job'] == approval['approval']['job_id'] and row['request_hash'] == approval['request_fingerprint']

owner = read(actual, 'ordinary-route/firewall-owned.json')
for stage in ['before', 'after']:
    d = read(actual, 'ordinary-route/firewall-' + stage + '.json')
    assert d['status'] == 'PASS' and d['programs'] == [owner['program']] and d['rules'] == [owner['name']]
cleanup = read(actual, 'ordinary-route/firewall-cleanup-worker.json')
assert cleanup['status'] == 'PASS' and cleanup['owned_program_quiescent'] and cleanup['program'] == owner['program'] and cleanup['name'] == owner['name']
assert read(actual, 'ordinary-route/firewall-cleanup-liveness-worker.json') == dict(status='QUIESCENT', processes=[], error=None)
process = read(actual, 'ordinary-route/process.json')
assert process['status'] == 'PASS' and process['original_exit_code'] == 0 and process['native_firewall_cleanup']['status'] == 'ALREADY_RESTORED'
controller = read(actual, 'ordinary-route/ordinary-controller-cleanup.json')
assert controller['status'] == 'PASS' and controller['controller_thread_stopped'] and controller['owned_family_quiescent'] and controller['controller_result']['owned_family_stopped']

aliases = load(gzip.decompress((ROOT / 'storage-aliases.json.gz').read_bytes()))
for alias in aliases['aliases']:
    raw = old.read(alias['original_zip_path'])
    assert raw == (ROOT / 'library-original.txt').read_bytes() and blob(raw) == alias['blob_sha'] and sha256(raw).hexdigest() == alias['sha256']
intake = gzip.decompress((ROOT / 'historical-intake.json.gz').read_bytes())
assert sha256(intake).hexdigest() == aliases['original_archive']['intake_sha256'] and blob(intake) == aliases['original_archive']['intake_blob']

result = dict(schema='resonance-independent-native-evidence-review/1', verdict='PASS_SCOPED_EXECUTION_ONLY', executed_sha=SOURCE, run_id=48494028950,
    archives=[pre_id, actual_id, old_id], source_readback=sources, source_contracts=tests, native_observations=native,
    actual_model_posts=2, saved_notes_read_back_from_sqlite=2, ledger_states_read_back_from_sqlite=['complete','uncertain'],
    stop_settlement_seconds=round(elapsed, 6), firewall_restoration='PASS exact owned rule and original-profile restoration guarded by the source',
    wrapper_exit_code=0, owned_server_exit_code=controller['process_exit_code'], owned_process_family='QUIESCENT',
    prior_failed_runs_preserved=[48487454010,48492692065], historical_alias='EXACT_BYTES_ORIGINAL_ZIP_NAMES_RETAINED',
    closed_original_scope='V3-08 ordinary Windows local-answer consent, actual Qwen3 completion, generated-note save/reopen, first native Stop, preserved source/earlier note, owned process and firewall cleanup at this exact revision.',
    not_established=['semantic or linguistic quality','fresh holdout qualification','NVDA','physical keyboard or listening','installed or final package','whole D13 or D16 direction','common candidate compatibility','whole Plan 6 or product release'],
    new_ceu_done=[], new_model_calls_by_reviewer=0, application_execution_by_reviewer=False)
print(json.dumps(result, indent=2, ensure_ascii=False))
