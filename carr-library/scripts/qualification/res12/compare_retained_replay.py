"""Compare frozen passing OS receipts with the unchanged actual primary data.

The original replay run's comparison failure was CRLF versus LF in generated
intake JSON. This audit retains both original archives, checks every original
member again, and compares parsed manifests and every complete recovery field.
It executes no application, worker, model, transport or restore.
"""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import stat
import sys
import zipfile

PRIMARY = (16296090208, 36087827, 'a113c710ce94f1624bb5c90f81886aff82ee4837354079125664148fedbfb422')
REPLAYS = (
    ('windows', 16297467061, 35415, 'cfaed3e2f8c88c9cadcc835439132c2c5ffa2074bb94d060910013f4c32c8a54', 'win32'),
    ('linux', 16297242816, 36112, 'd30132c2cfbbcb2afbfaef87ea5f4b4175e74aacc8bddaa45aeed6efee60fea1', 'linux'),
)
CASES = ('v1-direct', 'v1-protected', 'v2-direct', 'v2-protected')
SOURCE = '73cbe40e7350e6a367efdd2d41273ecd6f84c6c2'
REPLAY_HEAD = 'e9cc5cf1d0fd50028b28527d751bd7e6f602d333'


def archive(path, size, digest, *, members, expanded):
    raw = Path(path).read_bytes()
    assert len(raw) == size and sha256(raw).hexdigest() == digest
    with zipfile.ZipFile(BytesIO(raw)) as source:
        rows = source.infolist()
        assert len(rows) == members and len({row.filename for row in rows}) == members
        assert sum(row.file_size for row in rows) <= expanded
        result = {}
        for row in rows:
            name = PurePosixPath(row.filename)
            assert not row.is_dir() and not name.is_absolute() and name.as_posix() == row.filename
            assert '..' not in name.parts and '\\' not in row.filename and not PureWindowsPath(row.filename).drive
            assert not stat.S_ISLNK(row.external_attr >> 16)
            result[row.filename] = source.read(row)
    return result


def compare(primary_path, windows_path, linux_path, output):
    original = archive(primary_path, PRIMARY[1], PRIMARY[2], members=602, expanded=60976334)
    assert sum(map(len, original.values())) == 60976334
    hashes = {name: sha256(value).hexdigest() for name, value in original.items()}
    expected_intake = dict(artifact_id=PRIMARY[0], run_id=48317896528,
        zip_sha256=PRIMARY[2], zip_bytes=PRIMARY[1], file_count=602,
        expanded_bytes=60976334, files=hashes)
    receipts, inventories, evidence = [], [], []
    for path, (system, artifact, size, digest, platform) in zip((windows_path, linux_path), REPLAYS):
        files = archive(path, size, digest, members=11, expanded=1024 * 1024)
        intake = json.loads(files['intake.json'])
        assert intake == expected_intake
        inventories.append(files['intake.json'])
        runtime = json.loads(files['runtime.json'])
        assert runtime['platform'] == platform and runtime['python'].startswith('3.11.18 ')
        assert runtime['source_tree'] == SOURCE and runtime['tested_commit'] == REPLAY_HEAD
        assert runtime['application_installation'] == runtime['model_runtime_installation'] == 'NOT_RUN'
        log = files['replay.txt'].decode('utf-8')
        assert 'junit_passed=4, failed=0, skipped=0, pytest_exit=0' in log
        assert 'Required suites complete: 1; passed=1; failed=0' in log
        rows = json.loads(files['verified-replay.json'])
        assert len(rows) == 4 and [row['case'] for row in rows] == list(CASES)
        for row, case in zip(rows, CASES):
            assert row == json.loads(files[case + '.json'])
            assert row['platform'] == platform and row['status'] == 'PASS'
            assert row['abrupt_exit'] == 73
            assert row['original_payload_unchanged'] is True
            assert row['original_artifact'] == PRIMARY[0] and row['original_zip_sha256'] == PRIMARY[2]
            assert row['original_run'] == 48317896528
            assert row['original_head'] == '19af54795b964e31cce5337248550e41f63af11c'
            assert row['original_replay'].startswith('FAIL: overly broad guard blocked source PDF rendering')
            assert row['fresh_inference'] == 'NOT_RUN'
            assert row['linguistic_quality'] == 'NOT_REVIEWED'
            assert row['human_listening'] == row['physical_power_cut'] == 'NOT_RUN'
            assert row['model_engines_installed_by_workflow'] is False
            assert row['model_runtime_permission_restored'] is False
            assert row['actual_asr_saved_inputs'] == 3 and row['actual_asr_saved_outputs'] == 12
            assert row['actual_translation_calls_previously_completed'] == 3
            assert row['actual_piper_calls_previously_completed'] == 2
            for key in ('restored_asr_inference_calls', 'restored_ocr_calls',
                        'restored_synthesis_calls', 'restored_translation_calls'):
                assert row[key] == 0
            for key in ('exact_audio', 'exact_citations', 'full_typed_graph', 'historical_asr',
                        'moved_permissions', 'retained_pdf_page_verification'):
                assert row[key] == 'PASS'
            assert len(row['retained_pdf_render_calls']) == 1
            render, = row['retained_pdf_render_calls']
            assert render['physical'] == 1 and render['renderer'] == '5.13.0/153.0.7999.0/rgb-scale2-v1'
            key = 'graphs/' + case + '/backup/originals/' + render['source_sha256'] + '.pdf'
            assert hashes[key] == render['source_sha256']
            assert len(row['translation_provenance']) == 2
            for translation in row['translation_provenance'].values():
                assert translation['status'] == 'PASS'
                assert translation['provider_ledger_restored'] is False
                assert translation['changed_field'] == 'decoded_receipt_evidence'
                assert len(translation['unchanged_files']) == 6
        if system == 'windows':
            before, after = (json.loads(files['firewall-' + part + '.json']) for part in ('before', 'after'))
            assert before == after and before['status'] == 'PASS'
            assert len(set(before['rules'])) == len(set(before['programs'])) == 2
        else:
            before, after = (json.loads(files['network-' + part + '.json']) for part in ('before', 'after'))
            assert before == after and before['status'] == 'PASS'
            assert before['policy'] == 'KERNEL_LOOPBACK_ONLY_NAMESPACE'
            assert [item['ifname'] for item in before['interfaces']] == ['lo']
            assert before['uid'] != 0 and before['gid'] != 0 and before['no_new_privileges'] is True
            assert before['capabilities'] and set(before['capabilities'].values()) == {0}
            assert all(item.get('dev') == 'lo' for key in ('routes4', 'routes6') for item in before[key])
        receipts.append(rows)
        evidence.append(dict(platform=platform, artifact=artifact, zip_bytes=size, zip_sha256=digest))
    for first, second in zip(*receipts):
        assert {k: v for k, v in first.items() if k != 'platform'} == {k: v for k, v in second.items() if k != 'platform'}
    # Verify the exact observed serialization difference; do not drop any field.
    assert inventories[0].count(b'\r\n') == 612 and b'\r' not in inventories[1]
    assert inventories[0].replace(b'\r\n', b'\n') == inventories[1]
    canonical = json.dumps(expected_intake, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')
    result = dict(status='PASS', source_tree=SOURCE, replay_run=48328006524,
        replay_head=REPLAY_HEAD, os_cases=8, distinct_graphs=4, source_files=602,
        original_artifact=PRIMARY[0], original_zip_sha256=PRIMARY[2],
        canonical_intake_sha256=sha256(canonical).hexdigest(),
        every_original_file_rehashed=True, complete_recovery_fields_equal=True,
        original_failed_comparison_preserved=True,
        original_intake_difference='Windows CRLF versus Linux LF; every JSON field and original file hash equal',
        previous_model_execution='Retained original actual model receipts; no new execution in this comparison',
        fresh_inference='NOT_RUN', physical_power_cut='NOT_RUN',
        artifacts=evidence, retained_receipts=receipts)
    Path(output).write_bytes((json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + '\n').encode('utf-8'))
    print('PASS: 8 exact saved-graph replays; 602 original files; full Windows/Linux results equal; no new inference')


if __name__ == '__main__':
    compare(*sys.argv[1:])
