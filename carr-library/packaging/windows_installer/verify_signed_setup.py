"""Admit an externally signed copy of one exact compiled Resonance setup.

No keys, signing, execution of the setup, trust-store changes or release
approval occur here. The selected original build receipt is pinned separately.
All original executable and appended installer payload bytes must survive
signing, apart from the two PE signature fields and zero alignment padding.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import struct
import tempfile
import time

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('resonance_signed_setup_build', HERE / 'build_setup.py')
build = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build)
files = build.maintenance
MAX_CERTIFICATE = 16 * 1024 * 1024
CHUNK = 1024 * 1024


def _read_at(stream, offset, count, size):
    if offset < 0 or count < 0 or offset + count > size:
        raise ValueError('The executable has an incomplete PE header or certificate table.')
    stream.seek(offset)
    raw = stream.read(count)
    if len(raw) != count:
        raise ValueError('The executable changed while binding its signed content.')
    return raw


def _pe(stream, size):
    if _read_at(stream, 0, 2, size) != b'MZ':
        raise ValueError('The selected setup is not a PE executable.')
    start = struct.unpack('<I', _read_at(stream, 60, 4, size))[0]
    if not 64 <= start <= 1024 * 1024 or _read_at(stream, start, 4, size) != b'PE\0\0':
        raise ValueError('The selected setup has an invalid PE header.')
    optional_size = struct.unpack('<H', _read_at(stream, start + 20, 2, size))[0]
    optional = start + 24
    magic = struct.unpack('<H', _read_at(stream, optional, 2, size))[0]
    if magic not in (0x10b, 0x20b):
        raise ValueError('Only PE32 and PE32+ setup images are supported.')
    directory = optional + (96 if magic == 0x10b else 112)
    if optional_size < directory - optional + 40 or optional + optional_size > size:
        raise ValueError('The PE optional header has no complete security directory.')
    if struct.unpack('<I', _read_at(stream, directory - 4, 4, size))[0] < 5:
        raise ValueError('The PE image has no security directory slot.')
    checksum, certificate = optional + 64, directory + 32
    offset, count = struct.unpack('<II', _read_at(stream, certificate, 8, size))
    return checksum, certificate, offset, count


def _same_range(original, signed, start, end, size):
    while start < end:
        count = min(CHUNK, end - start)
        if _read_at(original, start, count, size) != _read_at(signed, start, count, size):
            raise ValueError('Signed setup content differs from the exact compiled setup.')
        start += count


def bind_signed_content(original, signed, original_size, signed_size):
    """Strict byte binding, not a replacement for Windows signature validation."""
    checksum, directory, old_offset, old_count = _pe(original, original_size)
    new_checksum, new_directory, offset, count = _pe(signed, signed_size)
    if old_offset or old_count:
        raise ValueError('Keep the original unsigned setup; it must have no certificate table.')
    if (checksum, directory) != (new_checksum, new_directory):
        raise ValueError('The signed copy has another PE header layout.')
    aligned = (original_size + 7) & ~7
    if (offset != aligned or not 8 <= count <= MAX_CERTIFICATE
            or offset + count != signed_size or count % 8):
        raise ValueError('Signing must append one bounded certificate table at the original file end.')
    if _read_at(signed, original_size, aligned - original_size, signed_size) != bytes(aligned - original_size):
        raise ValueError('Signing alignment padding must contain only zero bytes.')
    length, revision, kind = struct.unpack('<IHH', _read_at(signed, offset, 8, signed_size))
    if (not 8 < length <= count or ((length + 7) & ~7) != count
            or revision != 0x200 or kind != 2):
        raise ValueError('One complete embedded Authenticode certificate is required.')
    if _read_at(signed, offset + length, count - length, signed_size) != bytes(count - length):
        raise ValueError('Certificate alignment padding must contain only zero bytes.')
    for first, last in ((0, checksum), (checksum + 4, directory), (directory + 8, original_size)):
        _same_range(original, signed, first, last, original_size)
    return dict(content_binding='EXACT_ORIGINAL_EXCEPT_PE_SIGNATURE_FIELDS',
                original_bytes=original_size, certificate_offset=offset, certificate_bytes=count)


def _built_record(raw, expected_hash, expected_source):
    if hashlib.sha256(raw).hexdigest() != files.digest(expected_hash):
        raise ValueError('The build receipt differs from the separately selected original receipt.')
    if type(expected_source) is not str or not re.fullmatch('[0-9a-f]{40}', expected_source):
        raise ValueError('Select the exact approved application source commit.')
    record = files.verifier._decode_metadata(raw)
    keys = {'schema', 'status', 'source_commit', 'bundle_manifest_sha256', 'application_version',
            'managed_upgrade_protocol', 'template_sha256', 'maintenance_sha256', 'release_status',
            'authenticode_verified', 'windows_installation_verified', 'nvda_verified',
            'setup_sha256', 'setup_bytes', 'toolchain'}
    if (type(record) is not dict or set(record) != keys or type(record['schema']) is not int
            or record['schema'] != 1 or record['status'] != 'BUILT_NOT_INSTALLED'
            or record['source_commit'] != expected_source
            or record['managed_upgrade_protocol'] != files.upgrade_protocol.PROOF_SCHEMA
            or record['release_status'] != 'unsigned-private-candidate'
            or any(record[key] is not False for key in
                   ('authenticode_verified', 'windows_installation_verified', 'nvda_verified'))
            or type(record['setup_bytes']) is not int or record['setup_bytes'] <= 0
            or type(record['application_version']) is not str
            or not re.fullmatch(r'[0-9]+(?:\.[0-9]+){1,3}(?:[a-z0-9.]*)?', record['application_version'])
            or type(record['maintenance_sha256']) is not dict
            or set(record['maintenance_sha256']) != set(files.HELPERS)):
        raise ValueError('The original receipt is not a completed unsigned compiler result.')
    for digest in [record['bundle_manifest_sha256'], record['template_sha256'], record['setup_sha256'],
                   *record['maintenance_sha256'].values()]:
        files.digest(digest)
    lock = json.loads((HERE / 'toolchain.lock.json').read_bytes())
    tool = record['toolchain']
    if (type(tool) is not dict or set(tool) != {'schema', 'version', 'archive_sha256',
            'iscc_sha256', 'upstream_signature', 'publisher'}
            or type(tool['schema']) is not int or tool['schema'] != 1
            or tool['version'] != lock['version'] or tool['archive_sha256'] != lock['sha256']
            or tool['upstream_signature'] != 'Valid' or tool['publisher'] != 'Pyrsys B.V.'):
        raise ValueError('The original compiler receipt differs from the pinned toolchain.')
    files.digest(tool['iscc_sha256'])
    return record


_SIGNATURE_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Import-Module (Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Security\Microsoft.PowerShell.Security.psd1') -ErrorAction Stop
$s = Microsoft.PowerShell.Security\Get-AuthenticodeSignature -LiteralPath $env:RESONANCE_SIGNED_SETUP
$hash = $null
$subject = $null
if ($null -ne $s.SignerCertificate) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try { $hash = ([BitConverter]::ToString($sha.ComputeHash($s.SignerCertificate.RawData))).Replace('-','').ToLowerInvariant() }
    finally { $sha.Dispose() }
    $subject = $s.SignerCertificate.Subject
}
[ordered]@{status=[string]$s.Status; signature_type=[string]$s.SignatureType;
    certificate_sha256=$hash; subject=$subject} | Microsoft.PowerShell.Utility\ConvertTo-Json -Compress
"""


def _signature(path):
    if os.name != 'nt':
        raise RuntimeError('Actual Authenticode verification requires Windows.')
    native = build.load('resonance_signed_setup_native', HERE.parent / 'setup_local_native.py')
    executable = native._system_directory() / 'WindowsPowerShell/v1.0/powershell.exe'
    # Windows servicing can hard-link this protected OS host into WinSxS.
    # Its fixed system path must still be regular and have no reparse parents.
    native._plain(executable, private=False)
    environment = dict(os.environ, RESONANCE_SIGNED_SETUP=str(path),
                       PSModulePath=str(executable.parent / 'Modules'))
    process_api = files._process_api()
    command = [str(executable), '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', _SIGNATURE_SCRIPT]
    with tempfile.TemporaryFile(mode='w+b') as output:
        try:
            child = process_api.JobProcess(command, cwd=path.parent, env=environment,
                                           stdin_pipe=False, stdout=output, stderr=output)
        except process_api.AudioCleanupPending as error:
            files._wait_for_cleanup(error.cleanup_owner)
            raise
        try:
            deadline = time.monotonic() + 90
            while child.poll() is None:
                if time.monotonic() >= deadline or os.fstat(output.fileno()).st_size > 32 * 1024:
                    raise RuntimeError('Windows signature verification exceeded its fixed budget.')
                time.sleep(.05)
            if child.wait(timeout=1) != 0 or os.fstat(output.fileno()).st_size > 32 * 1024:
                raise RuntimeError('Windows could not verify the selected setup signature.')
        finally:
            files._close_owned_process(child, process_api)
        output.seek(0)
        return files.verifier._decode_metadata(output.read(32 * 1024))


def _signer(report, certificate, subject):
    if (type(report) is not dict or set(report) != {'status', 'signature_type', 'certificate_sha256', 'subject'}
            or report['status'] != 'Valid' or report['signature_type'] != 'Authenticode'
            or report['certificate_sha256'] != certificate or report['subject'] != subject):
        raise ValueError('Windows must confirm the exact selected embedded signer and valid trust chain.')
    return report


def verify(original, signed, receipt, *, build_receipt_sha256, source_commit,
           signer_certificate_sha256, signer_subject):
    files.digest(signer_certificate_sha256)
    if (type(signer_subject) is not str or not signer_subject or len(signer_subject) > 4096
            or any(ord(char) < 32 or ord(char) == 127 for char in signer_subject)):
        raise ValueError('Select one exact ordinary publisher certificate subject.')
    original, signed, receipt = [build.outside_repository(Path(path).absolute())
                                  for path in (original, signed, receipt)]
    with ExitStack() as stack:
        original_info, signed_info, receipt_info = map(files.plain, (original, signed, receipt))
        if ((original_info.st_dev, original_info.st_ino) == (signed_info.st_dev, signed_info.st_ino)
                or receipt in (original, signed)):
            raise ValueError('Keep separate original, signed copy and original build receipt files.')
        if receipt_info.st_size > 128 * 1024:
            raise ValueError('The build receipt exceeds its metadata budget.')
        receipt_stream = stack.enter_context(files._snapshot_reader(receipt, receipt_info))
        raw = receipt_stream.read(128 * 1024 + 1)
        record = _built_record(raw, build_receipt_sha256, source_commit)
        original_stream = stack.enter_context(files._snapshot_reader(original, original_info))
        signed_stream = stack.enter_context(files._snapshot_reader(signed, signed_info))
        if (original_info.st_size != record['setup_bytes']
                or hashlib.file_digest(original_stream, 'sha256').hexdigest() != record['setup_sha256']):
            raise ValueError('The unsigned setup differs from the exact original compiler result.')
        binding = bind_signed_content(original_stream, signed_stream, original_info.st_size, signed_info.st_size)
        signed_stream.seek(0)
        signed_hash = hashlib.file_digest(signed_stream, 'sha256').hexdigest()
        signature = _signer(_signature(signed), signer_certificate_sha256, signer_subject)
    return dict(schema=1, status='SIGNED_ARTIFACT_VERIFIED_NOT_ACCEPTED',
                source_commit=record['source_commit'], bundle_manifest_sha256=record['bundle_manifest_sha256'],
                application_version=record['application_version'], build_receipt_sha256=build_receipt_sha256,
                original_setup_sha256=record['setup_sha256'], signed_setup_sha256=signed_hash,
                signed_setup_bytes=signed_info.st_size, authenticode_verified=True, signature=signature,
                binding=binding, windows_installation_verified=False, nvda_verified=False,
                release_accepted=False, production_signing_performed=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('original-setup', 'signed-setup', 'build-receipt'):
        parser.add_argument('--' + name, type=Path, required=True)
    for name in ('build-receipt-sha256', 'source-commit', 'signer-certificate-sha256', 'signer-subject'):
        parser.add_argument('--' + name, required=True)
    args = parser.parse_args(argv)
    result = verify(args.original_setup, args.signed_setup, args.build_receipt,
                    build_receipt_sha256=args.build_receipt_sha256, source_commit=args.source_commit,
                    signer_certificate_sha256=args.signer_certificate_sha256, signer_subject=args.signer_subject)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()

