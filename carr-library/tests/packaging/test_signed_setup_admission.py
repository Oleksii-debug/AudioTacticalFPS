"""Inert PE/filesystem fixtures; no signing or native trust is claimed here."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
from pathlib import Path
import struct

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('signed_setup_test', ROOT / 'packaging/windows_installer/verify_signed_setup.py')
service = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(service)
SOURCE = 'a' * 40
CERT = 'b' * 64
SUBJECT = 'CN=Explicit test publisher, O=Inert fixture'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def image(magic=0x20b, overlay=b'INERT original installer data: do not execute'):
    data = bytearray(512)
    data[:2] = b'MZ'
    struct.pack_into('<I', data, 60, 128)
    data[128:132] = b'PE\0\0'
    struct.pack_into('<H', data, 148, 240 if magic == 0x20b else 224)
    struct.pack_into('<H', data, 152, magic)
    directory = 152 + (112 if magic == 0x20b else 96)
    struct.pack_into('<I', data, directory - 4, 16)
    return bytes(data) + overlay


def signed_image(original):
    result = bytearray(original)
    checksum, directory, _, _ = service._pe(io.BytesIO(original), len(original))
    result.extend(bytes((-len(result)) % 8))
    offset = len(result)
    certificate = b'INERT certificate fixture, not PKCS7'
    length = 8 + len(certificate)
    count = (length + 7) & ~7
    result.extend(struct.pack('<IHH', length, 0x200, 2) + certificate + bytes(count - length))
    struct.pack_into('<II', result, directory, offset, count)
    struct.pack_into('<I', result, checksum, 12345)
    return bytes(result)


def record(original):
    lock = json.loads((service.HERE / 'toolchain.lock.json').read_bytes())
    return dict(schema=1, status='BUILT_NOT_INSTALLED', source_commit=SOURCE,
        bundle_manifest_sha256='c' * 64, application_version='3.0.0',
        managed_upgrade_protocol=service.files.upgrade_protocol.PROOF_SCHEMA,
        template_sha256='d' * 64, maintenance_sha256={name: 'e' * 64 for name in service.files.HELPERS},
        release_status='unsigned-private-candidate', authenticode_verified=False,
        windows_installation_verified=False, nvda_verified=False,
        setup_sha256=sha(original), setup_bytes=len(original),
        toolchain=dict(schema=1, version=lock['version'], archive_sha256=lock['sha256'],
                       iscc_sha256='f' * 64, upstream_signature='Valid', publisher='Pyrsys B.V.'))


def signature():
    return dict(status='Valid', signature_type='Authenticode', certificate_sha256=CERT, subject=SUBJECT)


@pytest.fixture
def artifact(tmp_path, monkeypatch):
    original, signed, receipt = [tmp_path / name for name in ('unsigned.exe', 'signed.exe', 'build.json')]
    data = image()
    original.write_bytes(data)
    signed.write_bytes(signed_image(data))
    receipt.write_text(json.dumps(record(data)), encoding='utf-8')
    calls = []
    def native(path):
        calls.append(path)
        return signature()
    monkeypatch.setattr(service, '_signature', native)
    return original, signed, receipt, calls


def verify(artifact, **overrides):
    original, signed, receipt, _ = artifact
    args = dict(build_receipt_sha256=sha(receipt.read_bytes()), source_commit=SOURCE,
                signer_certificate_sha256=CERT, signer_subject=SUBJECT)
    args.update(overrides)
    return service.verify(original, signed, receipt, **args)


@pytest.mark.parametrize('magic', [0x10b, 0x20b])
@pytest.mark.parametrize('padding', range(8))
def test_exact_signature_only_change_preserves_every_original_overlay_byte(magic, padding):
    original = image(magic, b'controlled original overlay' + b'x' * padding)
    signed = signed_image(original)
    proof = service.bind_signed_content(io.BytesIO(original), io.BytesIO(signed), len(original), len(signed))
    assert proof['original_bytes'] == len(original)
    assert proof['certificate_offset'] == (len(original) + 7) & ~7


def test_completed_binding_keeps_all_unrelated_acceptance_false_and_inputs_unchanged(artifact):
    original, signed, receipt, calls = artifact
    before = [p.read_bytes() for p in (original, signed, receipt)]
    result = verify(artifact)
    assert result['status'] == 'SIGNED_ARTIFACT_VERIFIED_NOT_ACCEPTED'
    assert result['source_commit'] == SOURCE
    assert result['signed_setup_sha256'] == sha(before[1])
    assert result['build_receipt_sha256'] == sha(before[2])
    assert result['authenticode_verified'] is True  # Explicit native double only.
    for key in ('windows_installation_verified', 'nvda_verified', 'release_accepted', 'production_signing_performed'):
        assert result[key] is False
    assert calls == [signed]
    assert [p.read_bytes() for p in (original, signed, receipt)] == before


@pytest.mark.parametrize('offset', [2, 70, 134, 200, 320, 511, 530])
def test_same_trusted_publisher_cannot_admit_another_executable_or_overlay(artifact, offset):
    signed = artifact[1]
    data = bytearray(signed.read_bytes())
    data[offset] ^= 1
    signed.write_bytes(data)
    with pytest.raises(ValueError, match='content differs'):
        verify(artifact)
    assert not artifact[3]


@pytest.mark.parametrize('kind', ['offset', 'trailer', 'length', 'revision', 'type', 'padding', 'multiple'])
def test_malformed_or_extended_certificate_layout_fails_before_native_trust(artifact, kind):
    signed = artifact[1]
    data = bytearray(signed.read_bytes())
    _, directory, offset, count = service._pe(io.BytesIO(data), len(data))
    if kind == 'offset':
        struct.pack_into('<I', data, directory, offset - 8)
    elif kind == 'trailer':
        data += b'unreviewed trailer'
    elif kind == 'length':
        struct.pack_into('<I', data, offset, count + 1)
    elif kind == 'revision':
        struct.pack_into('<H', data, offset + 4, 0x100)
    elif kind == 'type':
        struct.pack_into('<H', data, offset + 6, 1)
    elif kind == 'padding':
        data[-1] = 1
    else:
        data.extend(data[offset:])
        struct.pack_into('<I', data, directory + 4, count * 2)
    signed.write_bytes(data)
    with pytest.raises(ValueError):
        verify(artifact)
    assert not artifact[3]


def test_nonzero_new_alignment_bytes_are_not_ignored(artifact):
    original, signed, _, calls = artifact
    data = bytearray(signed.read_bytes())
    assert len(original.read_bytes()) % 8
    data[len(original.read_bytes())] = 1
    signed.write_bytes(data)
    with pytest.raises(ValueError, match='alignment padding'):
        verify(artifact)
    assert not calls


@pytest.mark.parametrize('field,value', [
    ('status', 'SOURCE_PREPARED'), ('source_commit', '0' * 40), ('setup_bytes', True),
    ('authenticode_verified', True), ('windows_installation_verified', True),
    ('nvda_verified', True), ('release_status', 'released'),
    ('template_sha256', 'not-a-digest'), ('setup_sha256', '0' * 64),
])
def test_unfinished_or_conflicting_build_receipts_cannot_be_promoted(artifact, field, value):
    receipt = artifact[2]
    data = json.loads(receipt.read_bytes())
    data[field] = value
    receipt.write_text(json.dumps(data), encoding='utf-8')
    with pytest.raises(ValueError):
        verify(artifact)
    assert not artifact[3]


def test_selected_original_receipt_hash_is_mandatory(artifact):
    with pytest.raises(ValueError, match='separately selected original'):
        verify(artifact, build_receipt_sha256='0' * 64)
    assert not artifact[3]


def test_actual_original_setup_is_checked_against_compiler_hash(artifact):
    original = artifact[0]
    data = bytearray(original.read_bytes())
    data[-1] ^= 1
    original.write_bytes(data)
    with pytest.raises(ValueError, match='original compiler result'):
        verify(artifact)
    assert not artifact[3]


def test_unsigned_and_signed_inputs_must_be_separate(artifact):
    original, _, receipt, _ = artifact
    with pytest.raises(ValueError, match='separate original'):
        service.verify(original, original, receipt, build_receipt_sha256=sha(receipt.read_bytes()),
            source_commit=SOURCE, signer_certificate_sha256=CERT, signer_subject=SUBJECT)


@pytest.mark.parametrize('field,value', [
    ('status', 'NotSigned'), ('status', 'UnknownError'), ('status', 'HashMismatch'),
    ('status', 'NotTrusted'), ('signature_type', 'Catalog'),
    ('certificate_sha256', '0' * 64), ('subject', SUBJECT + ' other'),
])
def test_missing_or_different_native_trust_result_never_returns_receipt(artifact, monkeypatch, field, value):
    data = signature()
    data[field] = value
    monkeypatch.setattr(service, '_signature', lambda _: data)
    with pytest.raises(ValueError, match='exact selected embedded signer'):
        verify(artifact)


def test_receipt_mutation_during_native_review_is_rejected(artifact, monkeypatch):
    def change(_):
        data = artifact[2].read_bytes()
        artifact[2].write_bytes(data + b' ')
        return signature()
    monkeypatch.setattr(service, '_signature', change)
    with pytest.raises((ValueError, PermissionError)):
        verify(artifact)


def test_signed_bytes_mutation_during_native_review_is_rejected(artifact, monkeypatch):
    def change(_):
        data = artifact[1].read_bytes()
        artifact[1].write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        return signature()
    monkeypatch.setattr(service, '_signature', change)
    with pytest.raises((ValueError, PermissionError)):
        verify(artifact)


@pytest.mark.parametrize('value', ['', 'CN=publisher\nother', 'CN=publisher\x00', 'CN=publisher\x7f'])
def test_ambiguous_selected_subject_is_rejected_before_native(artifact, value):
    with pytest.raises(ValueError, match='ordinary publisher'):
        verify(artifact, signer_subject=value)
    assert not artifact[3]


def test_cli_preserves_exact_expected_identities(artifact, monkeypatch, capsys):
    original, signed, receipt, _ = artifact
    service.main(['--original-setup', str(original), '--signed-setup', str(signed),
        '--build-receipt', str(receipt), '--build-receipt-sha256', sha(receipt.read_bytes()),
        '--source-commit', SOURCE, '--signer-certificate-sha256', CERT, '--signer-subject', SUBJECT])
    result = json.loads(capsys.readouterr().out)
    assert result['source_commit'] == SOURCE and result['signature']['subject'] == SUBJECT
    assert not result['release_accepted']


def _process_probe(tmp_path, monkeypatch, *, output_raw=None, pending=False, exit_code=0):
    import os
    from types import SimpleNamespace
    native = service.build.load('signed_setup_process_probe', service.HERE.parent / 'setup_local_native.py')
    system = tmp_path / 'system'
    executable = system / 'WindowsPowerShell/v1.0/powershell.exe'
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b'INERT process-boundary fixture')
    target = tmp_path / 'literal Ω [setup].exe'
    target.write_bytes(b'inert')
    calls = []
    class Child:
        def __init__(self, command, **kwargs):
            calls.append((command, kwargs))
            self.closed = False
            kwargs['stdout'].write(output_raw if output_raw is not None else json.dumps(signature()).encode())
            kwargs['stdout'].flush()
        def poll(self):
            return None if pending else exit_code
        def wait(self, *, timeout):
            return exit_code
        def close(self):
            calls.append('closed')
            self.closed = True
            return True
    monkeypatch.setattr(service, 'os', SimpleNamespace(name='nt', fstat=os.fstat,
        environ={'PSModulePath': 'foreign-module-search', 'RESONANCE_SIGNED_SETUP': 'foreign'}))
    monkeypatch.setattr(native, '_system_directory', lambda: system)
    monkeypatch.setattr(service.build, 'load', lambda *args: native)
    monkeypatch.setattr(service.files, '_process_api', lambda: SimpleNamespace(JobProcess=Child, AudioCleanupPending=RuntimeError))
    return target, executable, calls


def test_signature_process_uses_fixed_system_host_literal_path_and_owned_cleanup(tmp_path, monkeypatch):
    target, executable, calls = _process_probe(tmp_path, monkeypatch)
    result = service._signature(target)
    assert result == signature() and calls[-1] == 'closed'
    command, kwargs = calls[0]
    assert command == [str(executable), '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', service._SIGNATURE_SCRIPT]
    assert kwargs['env']['RESONANCE_SIGNED_SETUP'] == str(target)
    assert kwargs['env']['PSModulePath'] == str(executable.parent / 'Modules')
    assert kwargs['stdin_pipe'] is False
    assert kwargs['stdout'] is kwargs['stderr']


def test_fixed_windows_host_can_be_servicing_hardlink(tmp_path, monkeypatch):
    import os
    target, executable, calls = _process_probe(tmp_path, monkeypatch)
    os.link(executable, tmp_path / 'servicing-host-alias')
    assert executable.stat().st_nlink == 2
    assert service._signature(target) == signature()
    assert calls[-1] == 'closed'


def test_fixed_windows_host_still_rejects_reparse_file(tmp_path, monkeypatch):
    from types import SimpleNamespace
    target, executable, calls = _process_probe(tmp_path, monkeypatch)
    actual = Path.lstat
    def redirected(path, *args, **kwargs):
        info = actual(path, *args, **kwargs)
        if path == executable:
            return SimpleNamespace(st_mode=info.st_mode, st_nlink=info.st_nlink, st_file_attributes=0x400)
        return info
    monkeypatch.setattr(Path, 'lstat', redirected)
    with pytest.raises(ValueError, match='ordinary private'):
        service._signature(target)
    assert not calls


@pytest.mark.parametrize('which', [0, 1, 2])
def test_setup_inputs_still_reject_hardlinks(artifact, which, tmp_path):
    import os
    os.link(artifact[which], tmp_path / 'input-alias')
    with pytest.raises(ValueError, match='unlinked'):
        verify(artifact)
    assert not artifact[3]


def test_signature_timeout_retains_owned_cleanup_and_returns_no_receipt(tmp_path, monkeypatch):
    target, _, calls = _process_probe(tmp_path, monkeypatch, pending=True)
    clock = iter((0, 100))
    monkeypatch.setattr(service.time, 'monotonic', lambda: next(clock))
    with pytest.raises(RuntimeError, match='fixed budget'):
        service._signature(target)
    assert calls[-1] == 'closed'


@pytest.mark.parametrize('code,raw', [(1, b'fixed host failed'), (0, b'x' * (32 * 1024 + 1))],
                         ids=['host-failure', 'excess-output'])
def test_signature_failure_and_excess_output_close_the_child(tmp_path, monkeypatch, code, raw):
    target, _, calls = _process_probe(tmp_path, monkeypatch, exit_code=code, output_raw=raw)
    with pytest.raises(RuntimeError, match='could not verify'):
        service._signature(target)
    assert calls[-1] == 'closed'

