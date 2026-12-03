"""Explicit Windows Authenticode for the reviewed Inno builder.

This module never creates/imports a key or selects a publisher. The public input
profile names an existing certificate in Windows' My store and an independently
reviewed SDK SignTool. Inno calls that exact tool for signing and verification.
TUF remains a separate package-publisher authority.
"""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import urllib.parse

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    'resonance_authenticode_maintenance', HERE / 'maintenance.py')
maintenance = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(maintenance)

SIGN_NAME = 'resonance_release_sign_v1'
VERIFY_NAME = 'resonance_release_verify_v1'
PROFILE_FIELDS = {'schema', 'signtool', 'signtool_sha256', 'certificate_sha1',
                  'certificate_store', 'timestamp_url'}
PUBLIC_FIELDS = PROFILE_FIELDS - {'signtool'}
SIGNATURE_FIELDS = {'status', 'signature_type', 'certificate_sha1',
                    'certificate_sha256', 'publisher_subject',
                    'timestamp_certificate_sha1', 'timestamp_certificate_sha256',
                    'timestamp_subject', 'sha256', 'bytes'}


def _windows():
    if os.name != 'nt':
        raise RuntimeError('Authenticode signing and verification require native Windows.')


def _hex(value, length):
    return type(value) is str and re.fullmatch('[0-9a-f]{' + str(length) + '}', value) is not None


def validate_profile(value):
    if (type(value) is not dict or set(value) != PROFILE_FIELDS
            or type(value['schema']) is not int or value['schema'] != 1
            or not _hex(value['signtool_sha256'], 64)
            or not _hex(value['certificate_sha1'], 40)
            or value['certificate_store'] not in ('CurrentUser', 'LocalMachine')):
        raise ValueError('Use the exact public Authenticode profile; no key, password or command is accepted.')
    filename, endpoint = value['signtool'], value['timestamp_url']
    if (type(filename) is not str or not 1 <= len(filename) <= 32767
            or any(c in filename for c in '\x00\r\n"')
            or filename.startswith(('\\\\', '//'))
            or not Path(filename).is_absolute() or '..' in Path(filename).parts
            or Path(filename).suffix.lower() != '.exe'):
        raise ValueError('Select an absolute local SDK SignTool executable.')
    if (type(endpoint) is not str or not 1 <= len(endpoint) <= 2048
            or not endpoint.isascii() or any(c.isspace() or c in '\x00"\\$' for c in endpoint)):
        raise ValueError('Select an explicit public RFC3161 timestamp URL.')
    try:
        parsed = urllib.parse.urlsplit(endpoint)
        valid = (parsed.scheme in ('http', 'https') and bool(parsed.hostname)
                 and parsed.username is None and parsed.password is None
                 and parsed.port in (None, 80, 443) and not parsed.query and not parsed.fragment)
    except ValueError:
        valid = False
    if not valid:
        raise ValueError('The timestamp URL may not carry credentials, query data or a fragment.')
    return dict(value)


def load_profile(path):
    raw = maintenance.read(Path(path), 16 * 1024)
    return validate_profile(json.loads(raw, object_pairs_hook=maintenance.unique))


def public_profile(profile):
    profile = validate_profile(profile)
    return {name: profile[name] for name in sorted(PUBLIC_FIELDS)}


@contextmanager
def verified_tool(profile):
    """Retain the explicitly pinned SDK executable through its child calls."""
    profile = validate_profile(profile)
    tool = Path(profile['signtool'])
    with maintenance._snapshot_reader(tool, maintenance.plain(tool)) as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != profile['signtool_sha256']:
            raise ValueError('SignTool differs from the explicitly reviewed SHA-256.')
        yield tool


def compiler_arguments(profile):
    """Use Inno 6.7.4's /S contract, never a shell or free-form command input."""
    profile = validate_profile(profile)
    sign = [profile['signtool'], 'sign', '/s', 'My']
    if profile['certificate_store'] == 'LocalMachine':
        sign.append('/sm')
    sign += ['/sha1', profile['certificate_sha1'], '/fd', 'SHA256',
             '/tr', profile['timestamp_url'], '/td', 'SHA256']
    verify = [profile['signtool'], 'verify', '/pa', '/all', '/tw']
    # ISCC's NewParamStr does not treat backslash as a quote escape.
    # Preserve literal dollars first, then use Inno's documented $q token
    # for inner quotes; the outer Python/Windows argv layer stays unambiguous.
    def command(arguments):
        return (subprocess.list2cmdline(arguments).replace('$', '$$')
                .replace('"', '$q') + ' $f')
    return ['/S' + SIGN_NAME + '=' + command(sign),
            '/S' + VERIFY_NAME + '=' + command(verify)]


def directives(output):
    folder = str(Path(output) / 'signed-uninstallers')
    if any(c in folder for c in '\x00\r\n{};"'):
        raise ValueError('Choose a signing output path without Inno metacharacters.')
    return ('SignTool=' + SIGN_NAME + '\nSignTool=' + VERIFY_NAME
            + '\nSignedUninstaller=yes\nSignedUninstallerDir=' + folder
            + '\nSignToolRetryCount=0')


def run_owned(command, *, cwd=None, env=None, timeout=120, capture=False,
              max_output=64 * 1024):
    """Use the existing native owner; bounded regular-file capture never uses PIPE."""
    _windows()
    api = maintenance._process_api()
    command = [str(item) for item in command]
    if type(max_output) is not int or not 0 < max_output <= 8 * 1024**2 or timeout <= 0:
        raise ValueError('Invalid signing-process output or time budget.')
    maximum = min(max_output, 16 * 1024) if capture else max_output
    with tempfile.TemporaryFile(mode='w+b') as output, tempfile.TemporaryFile(mode='w+b') as errors:
        try:
            child = api.JobProcess(command, cwd=Path(command[0]).parent if cwd is None else cwd,
                                   env=env, stdin_pipe=False, stdout=output, stderr=errors)
        except api.AudioCleanupPending as error:
            maintenance._wait_for_cleanup(error.cleanup_owner)
            raise
        try:
            deadline = time.monotonic() + timeout
            while True:
                if any(os.fstat(stream.fileno()).st_size > maximum for stream in (output, errors)):
                    raise ValueError('The signing process exceeded its output byte budget.')
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(command, timeout)
                try:
                    result = child.wait(timeout=min(remaining, .1))
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            # Keep output files, SDK handle and the caller's signed-file reader
            # until the whole native family has confirmed shutdown.
            maintenance._close_owned_process(child, api)
        if any(os.fstat(stream.fileno()).st_size > maximum for stream in (output, errors)):
            raise ValueError('The signing process exceeded its output byte budget.')
        if result:
            detail = maintenance._bootstrap_error_tail(errors) or maintenance._bootstrap_error_tail(output)
            raise subprocess.CalledProcessError(result, command, stderr=detail)
        text = None
        if capture:
            output.seek(0)
            raw = output.read(maximum + 1)
            if len(raw) > maximum:
                raise ValueError('The signing process exceeded its output byte budget.')
            text = raw.decode('utf-8', errors='strict')
        return subprocess.CompletedProcess(command, result, stdout=text)


def _system_powershell():
    from ctypes import wintypes
    api = ctypes.WinDLL('kernel32', use_last_error=True)
    api.GetSystemDirectoryW.argtypes = [wintypes.LPWSTR, wintypes.UINT]
    api.GetSystemDirectoryW.restype = wintypes.UINT
    buffer = ctypes.create_unicode_buffer(32768)
    size = api.GetSystemDirectoryW(buffer, len(buffer))
    if not 0 < size < len(buffer):
        raise ctypes.WinError(ctypes.get_last_error())
    # This is the Windows-owned executable, not PATH, SystemRoot or a profile.
    path = Path(buffer.value) / 'WindowsPowerShell/v1.0/powershell.exe'
    for entry in (path, *path.parents):
        info = entry.lstat()
        if entry.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('The Windows signature verifier path is redirected.')
    if not path.is_file():
        raise ValueError('The Windows signature verifier is unavailable.')
    return path


SIGNATURE_QUERY = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Import-Module (Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Security\Microsoft.PowerShell.Security.psd1')
Import-Module (Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1')
$s = Microsoft.PowerShell.Security\Get-AuthenticodeSignature -LiteralPath $env:CARR_RELEASE_SIGNED_FILE
function CertHash($certificate) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($certificate.RawData))).Replace('-','').ToLowerInvariant() }
    finally { $sha.Dispose() }
}
@{status=[string]$s.Status; signature_type=[string]$s.SignatureType;
  certificate_sha1=$s.SignerCertificate.Thumbprint.ToLowerInvariant();
  certificate_sha256=(CertHash $s.SignerCertificate);
  publisher_subject=$s.SignerCertificate.Subject;
  timestamp_certificate_sha1=$s.TimeStamperCertificate.Thumbprint.ToLowerInvariant();
  timestamp_certificate_sha256=(CertHash $s.TimeStamperCertificate);
  timestamp_subject=$s.TimeStamperCertificate.Subject} | Microsoft.PowerShell.Utility\ConvertTo-Json -Compress
"""


def _native_signature(path):
    result = run_owned(
        [str(_system_powershell()), '-NoLogo', '-NoProfile', '-NonInteractive',
         '-Command', SIGNATURE_QUERY],
        env=dict({key: value for key, value in os.environ.items()
                  if key.upper() != 'PSMODULEPATH'}, CARR_RELEASE_SIGNED_FILE=str(path)),
        capture=True, timeout=120, max_output=16 * 1024)
    if len(result.stdout.encode('utf-8')) > 16 * 1024:
        raise ValueError('Windows returned oversized signature evidence.')
    return json.loads(result.stdout, object_pairs_hook=maintenance.unique)


def validate_signature(result, profile, *, checksum, size):
    fields = SIGNATURE_FIELDS - {'sha256', 'bytes'}
    if (not _hex(checksum, 64) or type(size) is not int or not 0 < size <= 16 * 1024**3
            or type(result) is not dict or set(result) != fields
            or result['status'] != 'Valid' or result['signature_type'] != 'Authenticode'
            or result['certificate_sha1'] != profile['certificate_sha1']
            or not _hex(result['certificate_sha256'], 64)
            or not _hex(result['timestamp_certificate_sha1'], 40)
            or not _hex(result['timestamp_certificate_sha256'], 64)
            or any(type(result[name]) is not str or not 0 < len(result[name]) <= 4096
                   or any(ord(c) < 32 for c in result[name])
                   for name in ('publisher_subject', 'timestamp_subject'))):
        raise ValueError('The embedded signature, selected publisher or trusted timestamp is not valid.')
    return dict(result, sha256=checksum, bytes=size)


@contextmanager
def verified_signature(path, profile):
    """Hold final bytes against write/delete through verification and receipt use."""
    _windows()
    profile = validate_profile(profile)
    path = Path(path).absolute()
    with verified_tool(profile) as tool:
        before = maintenance.plain(path)
        if not 0 < before.st_size <= 16 * 1024**3:
            raise ValueError('The signed executable exceeds the setup byte budget.')
        with maintenance._snapshot_reader(path, before) as stream:
            checksum = hashlib.file_digest(stream, 'sha256').hexdigest()
            # /tw returns a warning without a timestamp. All nonzero exits,
            # including warning code 2, fail; no localized-output parsing.
            run_owned([str(tool), 'verify', '/pa', '/all', '/tw', str(path)], timeout=120)
            result = validate_signature(_native_signature(path), profile,
                                        checksum=checksum, size=before.st_size)
            yield result


def verify(path, profile):
    with verified_signature(path, profile) as result:
        return result


def sign_file(path, profile, *, expected_sha256):
    """Sign only the caller's admitted fresh compiler output, before sealing.

    The caller keeps its original unsigned PE/source/toolchain receipt. No
    existing sealed bundle or build receipt is rewritten by this helper.
    """
    _windows()
    profile = validate_profile(profile)
    path = Path(path).absolute()
    before = maintenance.plain(path)
    if not _hex(expected_sha256, 64) or not 0 < before.st_size <= 16 * 1024**3:
        raise ValueError('The fresh unsigned compiler output differs from its admitted SHA-256.')
    with verified_tool(profile) as tool:
        if maintenance.sha(path) != expected_sha256:
            raise ValueError('The fresh unsigned compiler output differs from its admitted SHA-256.')
        command = [str(tool), 'sign', '/s', 'My']
        if profile['certificate_store'] == 'LocalMachine':
            command.append('/sm')
        command += ['/sha1', profile['certificate_sha1'], '/fd', 'SHA256',
                    '/tr', profile['timestamp_url'], '/td', 'SHA256', str(path)]
        run_owned(command, timeout=120)
        return verify(path, profile)


def require_receipt_signature(path, record, profile):
    """A receipt never substitutes for fresh native verification of its bytes."""
    if (type(record) is not dict or record.get('schema') != 2
            or record.get('release_status') != 'authenticode-verified-candidate'
            or record.get('authenticode_verified') is not True
            or type(record.get('authenticode')) is not dict
            or record['authenticode'].get('profile') != public_profile(profile)):
        raise ValueError('The selected publisher profile differs from this signed setup receipt.')
    result = verify(path, profile)
    if (record['authenticode'].get('setup') != result
            or record.get('setup_sha256') != result['sha256']
            or record.get('setup_bytes') != result['bytes']):
        raise ValueError('The signed setup differs from its exact native signature evidence.')
    return result
