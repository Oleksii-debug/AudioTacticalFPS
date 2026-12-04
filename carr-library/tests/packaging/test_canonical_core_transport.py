"""Real-byte transport regressions; synthetic receipts make no product PASS claim."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / '.github/scripts/split_canonical_core.py'
spec = importlib.util.spec_from_file_location('canonical_core_transport_tests', SCRIPT)
splitter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(splitter)


def raw(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()


def sha(value):
    return hashlib.sha256(value).hexdigest()


@pytest.fixture
def admitted(tmp_path, monkeypatch):
    """An explicitly synthetic successful receiver receipt around opaque bytes."""
    work = tmp_path / 'resonance-current-core-123-1'
    work.mkdir(mode=0o700)
    (work / 'evidence').mkdir(mode=0o700)
    (work / 'firstparty').mkdir(mode=0o700)
    monkeypatch.setenv('RUNNER_TEMP', str(tmp_path))
    monkeypatch.setenv('GITHUB_REPOSITORY', splitter.receiver.REPOSITORY)
    monkeypatch.setenv('GITHUB_RUN_ID', '123')
    monkeypatch.setenv('GITHUB_RUN_ATTEMPT', '1')
    monkeypatch.setenv('GITHUB_SHA', 'e' * 40)
    monkeypatch.setattr(splitter, 'PART_BYTES', 32)
    original_profile = splitter.receiver.profile
    selected = original_profile(require_artifact=False)
    profile_path = tmp_path / 'synthetic-profile.json'
    monkeypatch.setattr(splitter.receiver, 'profile', lambda **kw: original_profile(profile_path, **kw))
    report_path = work / 'evidence/receiver.json'
    source = work / 'canonical-core-artifact.zip'

    def bind(body):
        source.write_bytes(body)
        selected['artifact'] = {'id': 42, 'bytes': len(body), 'sha256': sha(body)}
        selected['core_manifest_sha256'] = 'a' * 64
        profile_path.write_bytes(raw(selected))
        gates = {}
        for role in ('producer', 'completion'):
            chosen = selected[role]
            gates[role] = {'status': 'PASS', 'run_status': 'completed', 'conclusion': 'success',
                           'run_id': chosen['run_id'], 'run_attempt': chosen['run_attempt'],
                           'source_commit': splitter.receiver.SOURCE, 'workflow_path': chosen['path'],
                           'workflow_blob': selected['source_pins'][chosen['path']]}
        report = {'schema': 'resonance.canonical-core-receiver/1',
                  'status': 'EXACT_CURRENT_CORE_TRANSFER_VERIFIED', 'phase': 'complete',
                  'process_exit': 0, 'source_commit': splitter.receiver.SOURCE,
                  'source_tree': splitter.receiver.TREE, 'product_tree': splitter.receiver.PRODUCT_TREE,
                  'producer_run_id': splitter.receiver.PRODUCER_RUN,
                  'core_manifest_sha256': selected['core_manifest_sha256'],
                  'artifact': copy.deepcopy(selected['artifact']),
                  'download': {'bytes': len(body), 'sha256': sha(body)},
                  'reused_source_blobs': splitter.receiver.REUSED,
                  'receiver_control_commit': 'e' * 40, 'current_execution_gates': gates,
                  'fixture': 'Synthetic metadata only; no actual Windows or product acceptance.'}
        report_path.write_bytes(raw(report))
        for name, value in {'receiver.json': raw(report), 'application-source.json': b'fixture',
                            'bundle-manifest.json': b'fixture', splitter.receiver.WHEEL: b'fixture'}.items():
            (work / 'firstparty' / name).write_bytes(value)
        return report

    report = bind(bytes(range(96)))
    return {'work': work, 'source': source, 'report_path': report_path, 'report': report,
            'selected': selected, 'profile': profile_path, 'bind': bind}


def manifest_path(case):
    return case['work'] / 'transport' / splitter.MANIFEST


def expect_refusal(case):
    with pytest.raises((ValueError, OSError)):
        splitter.split(case['work'])
    assert not manifest_path(case).exists()


def test_fixed_production_limit_covers_maximum_archive_in_six_parts():
    assert splitter.PART_BYTES == 400 * 1024 * 1024
    assert splitter.MAX_PARTS == 6 and splitter.TOTAL_SECONDS == 180
    assert (splitter.receiver.MAX_ARCHIVE + splitter.PART_BYTES - 1) // splitter.PART_BYTES == 6


@pytest.mark.parametrize('size', [1, 31, 32, 33, 64, 65, 191, 192])
def test_real_opaque_bytes_reassemble_across_part_boundaries(admitted, size):
    body = bytes(index % 251 for index in range(size))
    admitted['bind'](body)
    originals = {p.name: p.read_bytes() for p in (admitted['work'] / 'firstparty').iterdir()}
    receipt = admitted['report_path'].read_bytes()
    result = splitter.split(admitted['work'])
    assert result == json.loads(manifest_path(admitted).read_bytes())
    assert result['part_count'] == (size + 31) // 32
    parts = result['parts']
    assert len(parts) == result['part_count']
    assert [row['name'] for row in parts] == [splitter.PART_PREFIX + str(n) for n in range(1, len(parts) + 1)]
    readback = [((admitted['work'] / 'transport' / row['name']).read_bytes(), row) for row in parts]
    assert b''.join(data for data, _ in readback) == body
    assert all(0 < len(data) == row['bytes'] <= 32 and sha(data) == row['sha256'] for data, row in readback)
    assert result['original'] == admitted['selected']['artifact']
    assert result['receiver_receipt_sha256'] == sha(receipt)
    assert result['new_build'] is False and result['installer_executed'] is False
    assert result['application_execution'] == 'NOT_RUN'
    assert result['whole_product_readiness'] == 'NOT_ESTABLISHED_BY_CORE_ARTIFACT_VERIFICATION'
    assert admitted['source'].read_bytes() == body and admitted['report_path'].read_bytes() == receipt
    assert {p.name: p.read_bytes() for p in (admitted['work'] / 'firstparty').iterdir()} == originals


def test_stream_read_boundary_crosses_both_chunk_and_part_limits(admitted, monkeypatch):
    limit = splitter.receiver.CHUNK + 5
    monkeypatch.setattr(splitter, 'PART_BYTES', limit)
    body = b'\x00\xffz' * (2 * splitter.receiver.CHUNK // 3 + 5)
    admitted['bind'](body)
    result = splitter.split(admitted['work'])
    assert [part['bytes'] for part in result['parts']] == [limit, limit, len(body) - 2 * limit]
    assert b''.join((admitted['work'] / 'transport' / part['name']).read_bytes()
                    for part in result['parts']) == body


def test_seventh_part_refuses_without_creating_output(admitted):
    admitted['bind'](b'x' * 193)
    expect_refusal(admitted)
    assert not (admitted['work'] / 'transport').exists()


@pytest.mark.parametrize('change', ['truncated', 'longer', 'wrong-hash'])
def test_unqualified_original_bytes_never_get_a_success_manifest(admitted, change):
    before = admitted['source'].read_bytes()
    body = before[:-1] if change == 'truncated' else before + b'x' if change == 'longer' else before[::-1]
    admitted['source'].write_bytes(body)
    expect_refusal(admitted)
    assert admitted['source'].read_bytes() == body


@pytest.mark.parametrize('field,value', [
    ('schema', 'old-receiver/1'), ('status', 'PASS'), ('phase', 'download'),
    ('process_exit', 2), ('process_exit', False), ('source_commit', '0' * 40),
    ('source_tree', '0' * 40), ('product_tree', '0' * 40), ('producer_run_id', 7),
    ('core_manifest_sha256', '0' * 64), ('receiver_control_commit', '0' * 40),
    ('artifact', {'id': 43, 'bytes': 96, 'sha256': '0' * 64}),
    ('download', {'bytes': 95, 'sha256': '0' * 64}), ('reused_source_blobs', {}),
    ('current_execution_gates', {}),
])
def test_wrong_or_incomplete_receiver_receipt_refuses_before_output(admitted, field, value):
    report = admitted['report']
    report[field] = value
    admitted['report_path'].write_bytes(raw(report))
    expect_refusal(admitted)
    assert not (admitted['work'] / 'transport').exists()


@pytest.mark.parametrize('field,value', [('status', 'PENDING'), ('run_id', 7), ('run_attempt', True),
                                       ('workflow_path', 'another.yml'), ('workflow_blob', '0' * 40),
                                       ('conclusion', 'failure'), ('source_commit', '0' * 40)])
def test_wrong_execution_gate_cannot_relabel_the_archive(admitted, field, value):
    admitted['report']['current_execution_gates']['producer'][field] = value
    admitted['report_path'].write_bytes(raw(admitted['report']))
    expect_refusal(admitted)


@pytest.mark.parametrize('field,value', [('artifact', None), ('core_manifest_sha256', None),
                                       ('source_commit', '0' * 40)])
def test_unbound_or_wrong_profile_refuses_before_loading_any_transport(admitted, monkeypatch, field, value):
    admitted['selected'][field] = value
    admitted['profile'].write_bytes(raw(admitted['selected']))
    monkeypatch.setattr(splitter.receiver, 'reused_sources', lambda: pytest.fail('Unbound transport was loaded'))
    expect_refusal(admitted)
    assert not (admitted['work'] / 'transport').exists()


@pytest.mark.parametrize('which', ['source', 'report_path'])
def test_linked_inputs_are_not_followed(admitted, tmp_path, which):
    path = admitted[which]
    foreign = tmp_path / 'foreign-input'
    foreign.write_bytes(path.read_bytes())
    path.unlink()
    path.symlink_to(foreign)
    expect_refusal(admitted)
    assert path.is_symlink() and foreign.exists()


@pytest.mark.parametrize('kind', ['directory', 'file', 'symlink'])
def test_foreign_transport_destination_is_never_reused_or_removed(admitted, tmp_path, kind):
    output = admitted['work'] / 'transport'
    foreign = tmp_path / 'foreign'
    foreign.mkdir()
    (foreign / 'keep').write_bytes(b'foreign bytes')
    if kind == 'directory':
        output.mkdir()
        (output / 'keep').write_bytes(b'foreign bytes')
    elif kind == 'file':
        output.write_bytes(b'foreign file')
    else:
        output.symlink_to(foreign, target_is_directory=True)
    expect_refusal(admitted)
    assert (foreign / 'keep').read_bytes() == b'foreign bytes'
    if kind == 'directory': assert list(output.iterdir()) == [output / 'keep']
    if kind == 'file': assert output.read_bytes() == b'foreign file'
    if kind == 'symlink': assert output.is_symlink()


@pytest.mark.parametrize('phase', ['first-part', 'manifest'])
@pytest.mark.parametrize('change', ['same-size-restored-mtime', 'replacement', 'truncation'])
def test_source_changes_during_flush_refuse_without_deleting_replacements(admitted, monkeypatch, phase, change):
    source = admitted['source']
    old = source.read_bytes()
    before = source.stat()
    actual_fsync = os.fsync
    calls = 0
    trigger = 1 if phase == 'first-part' else 4
    changed = old[::-1] if change != 'truncation' else old[:-1]

    def fsync(fd):
        nonlocal calls
        actual_fsync(fd)
        calls += 1
        if calls == trigger:
            if change == 'replacement':
                replacement = source.with_suffix('.foreign')
                replacement.write_bytes(changed)
                replacement.replace(source)
            else:
                source.write_bytes(changed)
            os.utime(source, ns=(before.st_atime_ns, before.st_mtime_ns))

    monkeypatch.setattr(splitter.os, 'fsync', fsync)
    expect_refusal(admitted)
    assert calls >= trigger and source.read_bytes() == changed


@pytest.mark.parametrize('target', ['receipt', 'part', 'pending'])
def test_last_manifest_flush_rechecks_all_retained_authorities(admitted, monkeypatch, target):
    actual_fsync = os.fsync
    calls = 0

    def fsync(fd):
        nonlocal calls
        actual_fsync(fd)
        calls += 1
        if calls == 4:
            path = (admitted['report_path'] if target == 'receipt' else admitted['work'] / 'transport' /
                    (splitter.PART_PREFIX + '1' if target == 'part' else '.download-parts.pending'))
            before = path.stat()
            data = path.read_bytes()
            path.write_bytes(bytes(byte ^ 1 for byte in data))
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))

    monkeypatch.setattr(splitter.os, 'fsync', fsync)
    expect_refusal(admitted)
    assert calls == 4


def test_foreign_manifest_created_at_commit_boundary_is_never_overwritten(admitted, monkeypatch):
    actual_fsync = os.fsync
    calls = 0

    def fsync(fd):
        nonlocal calls
        actual_fsync(fd)
        calls += 1
        if calls == 4:
            manifest_path(admitted).write_bytes(b'foreign manifest')

    monkeypatch.setattr(splitter.os, 'fsync', fsync)
    with pytest.raises(FileExistsError):
        splitter.split(admitted['work'])
    assert manifest_path(admitted).read_bytes() == b'foreign manifest'


def test_replaced_output_directory_cannot_redirect_writes(admitted, monkeypatch):
    actual_fsync = os.fsync
    output = admitted['work'] / 'transport'
    moved = admitted['work'] / 'moved-owned-output'

    def fsync(fd):
        actual_fsync(fd)
        if not moved.exists():
            output.rename(moved)
            output.mkdir(mode=0o700)
            (output / 'foreign').write_bytes(b'keep')

    monkeypatch.setattr(splitter.os, 'fsync', fsync)
    expect_refusal(admitted)
    assert {p.name: p.read_bytes() for p in output.iterdir()} == {'foreign': b'keep'}
    assert not (moved / splitter.MANIFEST).exists()


def test_deadline_refuses_before_creating_output(admitted, monkeypatch):
    times = iter([0.0, 181.0])
    monkeypatch.setattr(splitter.time, 'monotonic', lambda: next(times))
    with pytest.raises(TimeoutError):
        splitter.split(admitted['work'])
    assert not (admitted['work'] / 'transport').exists()


def test_real_isolated_cli_uses_production_limit_without_unpacking_payload(admitted, tmp_path):
    control = tmp_path / 'isolated-control'
    control.mkdir()
    for name in ['split_canonical_core.py', 'receive_canonical_core.py']:
        shutil.copyfile(ROOT / '.github/scripts' / name, control / name)
    shutil.copytree(ROOT / '.github/scripts/receiver_sources', control / 'receiver_sources')
    shutil.copyfile(admitted['profile'], control / 'canonical_core_receiver_profile.json')
    result = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8',
                             str(control / 'split_canonical_core.py'), '--work', str(admitted['work'])],
                            cwd=tmp_path, text=True, capture_output=True, timeout=15, check=False)
    assert result.returncode == 0, result.stderr
    record = json.loads(result.stdout)
    assert record['part_limit_bytes'] == 400 * 1024 * 1024 and record['part_count'] == 1
    assert record == json.loads(manifest_path(admitted).read_bytes())
    assert (admitted['work'] / 'transport' / (splitter.PART_PREFIX + '1')).read_bytes() == bytes(range(96))
