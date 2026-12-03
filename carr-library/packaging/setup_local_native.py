"""Complete a transferable Windows bundle on its owner's computer.

The entrypoint uses only the standard library until the complete source bundle
and two exact, owner-downloaded setup inputs have been verified. The existing
native preparer, bundle attachment and offline installer remain authoritative.
Neither the source archive nor an existing application/library is rewritten.
"""
from __future__ import annotations

import argparse
import base64
import codecs
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import stat
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from zipfile import ZipFile


HERE = Path(__file__).absolute().parent
NATIVE_LOCK_SHA256 = '3785f3f70973df00b4bde67191e67d094fbb0d58b9f2065dcc919a6e1df1a3ad'
# PyPI's published 0.25.0 release record; this decoder is setup-only. It is not
# included in the application wheelhouse or the installed dependency profile.
DECODER = {
    'name': 'zstandard-0.25.0-cp311-cp311-win_amd64.whl',
    'url': 'https://files.pythonhosted.org/packages/43/a3/c6155f5c1cce691cb80dfd38627046e50af3ee9ddc5d0b45b9b063bfb8c9/zstandard-0.25.0-cp311-cp311-win_amd64.whl',
    'size': 506183,
    'sha256': 'daab68faadb847063d0c56f361a289c4f268706b598afbf9ad113cbe5c38b6b2',
}
# The C backend uses CPython 3.11's versioned ABI. CFFI's generated wrapper
# uses CPython's stable-ABI shim, shipped beside python311.dll in the pinned
# embedded runtime. The archive member selects this contract; no wildcard
# Python DLL or another interpreter version is admitted.
DECODER_PYTHON_DLLS = {
    'zstandard/backend_c.cp311-win_amd64.pyd': 'python311.dll',
    'zstandard/_cffi.cp311-win_amd64.pyd': 'python3.dll',
}
DOWNLOAD_HOSTS = frozenset(('conda.anaconda.org', 'files.pythonhosted.org'))
DOWNLOAD_SECONDS = 120
SOCKET_SECONDS = 15
MAX_LOG = 64 * 1024 * 1024
SETUP_FILES = ('setup_local_native.py', 'prepare_native_runtime.py',
               'add_native_runtime.py', 'install_windows.py',
               'native-runtime/source-lock.json', 'native-runtime/pe-compatibility.json',
               'native-runtime/README.txt')


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def _directory(path):
    path = Path(path)
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('Use an absolute local path without parent traversal.')
    for item in (path, *path.parents):
        info = item.lstat()
        if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
                or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError('Setup directories must not be links or redirected folders.')
    return path


def _mkdir(path):
    path = Path(path)
    missing, parent = [], path
    while not os.path.lexists(parent):
        missing.append(parent)
        parent = parent.parent
    _directory(parent)
    for item in reversed(missing):
        try:
            item.mkdir()
        except FileExistsError:
            pass
        _directory(item)
    return _directory(path)


def _verify_input(path, record, verifier):
    path = Path(path).absolute()
    _directory(path.parent)
    raw = verifier._read_metadata(path.parent, path, record['size'], expected=record['sha256'])
    if len(raw) != record['size']:
        raise ValueError('The selected setup input has another size: ' + path.name)
    return raw


def _bundle(root):
    root = _directory(Path(root).absolute())
    verifier = _module('resonance_local_setup_verifier', root / 'install_windows.py')
    raw = verifier._read_metadata(root, root / 'bundle-manifest.json', verifier.MAX_MANIFEST)
    value = verifier._manifest(root, raw)
    verifier.verify(root, manifest_bytes=raw)
    if (value.get('bundled_python') is not True
            or not re.fullmatch('[0-9a-f]{40}', value.get('source_commit', ''))):
        raise ValueError('Local setup needs the exact source-bound bundled Python profile.')
    if not value.get('bundled_native_runtime', False):
        for name in SETUP_FILES:
            relative = 'tools/native-setup/' + name
            if relative not in value['files']:
                raise ValueError('The source bundle does not seal its local setup helpers: ' + name)
        if any(name.startswith('native-runtime/') for name in value['files']):
            raise ValueError('The transferable source contains an unannounced native supplement.')
    return verifier, raw, value


def _native_input(root, verifier):
    path = root / 'tools/native-setup/native-runtime/source-lock.json'
    raw = verifier._read_metadata(root, path, 65536, expected=NATIVE_LOCK_SHA256)
    value = verifier._decode_metadata(raw)
    package = value['package']
    if value.get('use_scope') != 'private-local-installation':
        raise ValueError('Unexpected native runtime preparation scope.')
    return dict(name='native-runtime.conda', url=package['url'],
                size=package['size'], sha256=package['sha256'])


def _remote_url(value):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != 'https' or parsed.hostname not in DOWNLOAD_HOSTS
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError('The setup input redirected outside its reviewed HTTPS hosts.')
    return value


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 3
    max_repeats = 2

    def redirect_request(self, request, fp, code, message, headers, newurl):
        _remote_url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def _opener():
    # Avoid ambient proxy credentials and SSLKEYLOGFILE. Certificate validation
    # and host checking stay enabled for both fixed public downloads.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirects(),
                                      urllib.request.HTTPSHandler(context=context))


def _download(record, cache, verifier, *, cancelled=lambda: False):
    _directory(cache)
    destination = cache / record['name']
    if os.path.lexists(destination):
        _verify_input(destination, record, verifier)
        return destination
    _remote_url(record['url'])
    deadline = time.monotonic() + DOWNLOAD_SECONDS
    for attempt in range(2):
        descriptor, name = tempfile.mkstemp(prefix='.download-', suffix='.partial', dir=cache)
        temporary = Path(name)
        try:
            request = urllib.request.Request(record['url'], headers={
                'User-Agent': 'Resonance-owner-local-setup/1', 'Accept-Encoding': 'identity'})
            with os.fdopen(descriptor, 'wb') as output:
                if cancelled():
                    raise KeyboardInterrupt
                with _opener().open(request, timeout=SOCKET_SECONDS) as response:
                    _remote_url(response.geturl())
                    if getattr(response, 'status', 200) != 200:
                        raise ValueError('The fixed setup input did not return HTTP 200.')
                    total, digest = 0, hashlib.sha256()
                    read = getattr(response, 'read1', None)
                    if not callable(read):
                        raise ValueError('The HTTPS response has no bounded single-buffer reader.')
                    while True:
                        if cancelled():
                            raise KeyboardInterrupt
                        if time.monotonic() >= deadline:
                            raise TimeoutError('The setup download exceeded its time limit.')
                        block = read(min(65536, record['size'] + 1 - total))
                        if not block:
                            break
                        total += len(block)
                        if total > record['size']:
                            raise ValueError('The downloaded setup input exceeds its exact size.')
                        digest.update(block)
                        output.write(block)
                    if total != record['size'] or digest.hexdigest() != record['sha256']:
                        raise ValueError('The downloaded setup input does not match its published checksum.')
                output.flush()
                os.fsync(output.fileno())
            _verify_input(temporary, record, verifier)
            # rename is exclusive on Windows. The source-test alternative also
            # preserves a competing destination instead of replacing its bytes.
            if os.name == 'nt':
                os.rename(temporary, destination)
            else:
                os.link(temporary, destination)
                temporary.unlink()
            return destination
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt or time.monotonic() >= deadline or cancelled():
                raise
            print('Завантаження перервано. Одна повторна спроба / Retrying once.', flush=True)
        finally:
            temporary.unlink(missing_ok=True)
    raise RuntimeError('The bounded download did not complete.')


def _decoder_imports(data, *, python_dll='python311.dll'):
    """Bounded PE32+ import inspection, adapted from the native launcher probe.

    This intentionally omits that probe's GUI/embedded-manifest requirements.
    Both eager and delay imports must resolve to bundled CPython/VCRUNTIME or
    Windows OS APIs; the setup decoder cannot depend on the missing MSVCP DLLs.
    """
    if python_dll not in ('python311.dll', 'python3.dll'):
        raise ValueError('The setup decoder has an unknown Python ABI contract.')
    if len(data) < 64 or len(data) > 8 * 1024 * 1024 or data[:2] != b'MZ':
        raise ValueError('The setup decoder is not a bounded Windows PE file.')

    def unpack(fmt, offset):
        size = struct.calcsize(fmt)
        if offset < 0 or offset + size > len(data):
            raise ValueError('The setup decoder has a truncated PE structure.')
        return struct.unpack_from(fmt, data, offset)

    pe = unpack('<I', 0x3c)[0]
    if pe < 64 or data[pe:pe + 4] != b'PE\0\0':
        raise ValueError('The setup decoder has an invalid PE signature.')
    machine, count, _, _, _, optional_size, _ = unpack('<HHIIIHH', pe + 4)
    optional = pe + 24
    if machine != 0x8664 or not 1 <= count <= 96 or optional_size < 112:
        raise ValueError('The setup decoder must be a bounded x64 PE32+ DLL.')
    if unpack('<H', optional)[0] != 0x20b:
        raise ValueError('The setup decoder must use PE32+.')
    directories = unpack('<I', optional + 108)[0]
    if not 14 <= directories <= min(32, (optional_size - 112) // 8):
        raise ValueError('The setup decoder has invalid PE data directories.')
    table_end = optional + optional_size + count * 40
    if table_end > len(data):
        raise ValueError('The setup decoder has a truncated section table.')
    rows = []
    for index in range(count):
        virtual_size, address, raw_size, raw_offset = unpack(
            '<IIII', optional + optional_size + index * 40 + 8)
        size = max(virtual_size, raw_size)
        if (not size or address + size > 1 << 32 or
                (raw_size and (raw_offset < table_end or raw_offset + raw_size > len(data)))):
            raise ValueError('The setup decoder section is outside its file.')
        for old_address, old_size, old_offset, old_raw_size in rows:
            if ((address < old_address + old_size and old_address < address + size) or
                    (raw_size and old_raw_size and raw_offset < old_offset + old_raw_size
                     and old_offset < raw_offset + raw_size)):
                raise ValueError('The setup decoder has overlapping PE sections.')
        rows.append((address, size, raw_offset, raw_size))

    def physical(rva, size):
        if not rva or size <= 0:
            raise ValueError('The setup decoder has an invalid PE address.')
        for address, _, raw_offset, raw_size in rows:
            if address <= rva and rva - address + size <= raw_size:
                return raw_offset + rva - address
        raise ValueError('A decoder PE directory is outside its file-backed sections.')

    def name(rva):
        found = bytearray()
        for index in range(256):
            character = data[physical(rva + index, 1)]
            if character == 0:
                value = found.decode('ascii').lower()
                if not re.fullmatch(r'[a-z0-9_.-]+\.dll', value):
                    raise ValueError('The setup decoder has an invalid import name.')
                return value
            if character > 127:
                raise ValueError('The setup decoder import name is not ASCII.')
            found.append(character)
        raise ValueError('The setup decoder import name exceeds its bound.')

    def imports(index, width, delay=False):
        rva, size = unpack('<II', optional + 112 + index * 8)
        if bool(rva) != bool(size):
            raise ValueError('The setup decoder has an incomplete import directory.')
        if not rva:
            return []
        if not width <= size <= 65536:
            raise ValueError('The setup decoder import directory exceeds its bound.')
        start = physical(rva, size)
        result = []
        for offset in range(min(128, size // width)):
            record = unpack('<' + 'I' * (width // 4), start + offset * width)
            if not any(record):
                return result
            if delay and record[0] != 1:
                raise ValueError('Only RVA-based decoder delay imports are supported.')
            result.append(name(record[1 if delay else 3]))
        raise ValueError('The setup decoder import directory has no bounded terminator.')

    eager = imports(1, 20)
    delayed = imports(13, 32, True)
    all_names = set(eager + delayed)
    if python_dll not in all_names:
        raise ValueError('The setup decoder must import ' + python_dll
                         + '; found: ' + (', '.join(sorted(all_names)) or '(none)'))
    approved = {python_dll, 'vcruntime140.dll', 'vcruntime140_1.dll',
                'kernel32.dll', 'kernelbase.dll', 'ntdll.dll', 'ucrtbase.dll',
                'advapi32.dll', 'bcrypt.dll', 'bcryptprimitives.dll',
                'ws2_32.dll', 'user32.dll', 'shell32.dll', 'ole32.dll', 'oleaut32.dll'}
    for item in all_names:
        if item.startswith('msvcp'):
            raise ValueError('The setup decoder requires the missing MSVCP runtime.')
        if (item not in approved and
                not re.fullmatch(r'(?:api-ms-win-(?:core|crt)-|ext-ms-win-)[a-z0-9-]+\.dll', item)):
            raise ValueError('The setup decoder has an unapproved external dependency: ' + item)
    return dict(sha256=hashlib.sha256(data).hexdigest(), machine='x86_64',
                python_runtime=python_dll,
                imports=sorted(set(eager)), delay_imports=sorted(set(delayed)),
                msvcp_dependency=False)


def _extract_decoder(path, destination, verifier):
    raw = _verify_input(path, DECODER, verifier)
    from io import BytesIO
    with ZipFile(BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) > 256 or sum(item.file_size for item in entries) > 16 * 1024 * 1024:
            raise ValueError('The setup decoder exceeds its extraction budget.')
        seen = set()
        native_reports = {}
        for item in entries:
            if item.is_dir():
                continue
            name = verifier._relative_path(item.filename)
            key = verifier._path_key(item.filename)
            mode = stat.S_IFMT(item.external_attr >> 16)
            if (key in seen or mode not in (0, stat.S_IFREG)
                    or name.parts[0] not in ('zstandard', 'zstandard-0.25.0.dist-info')):
                raise ValueError('The setup decoder has an unexpected archive member.')
            seen.add(key)
            target = destination.joinpath(*name.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            payload = archive.read(item)
            if item.filename.lower().endswith(('.pyd', '.dll')):
                if item.filename not in DECODER_PYTHON_DLLS:
                    raise ValueError('The setup decoder has an unexpected native member: ' + item.filename)
                try:
                    native_reports[item.filename] = _decoder_imports(
                        payload, python_dll=DECODER_PYTHON_DLLS[item.filename])
                except ValueError as error:
                    raise ValueError('Setup decoder ' + item.filename + ': ' + str(error)) from error
            with target.open('xb') as output:
                output.write(payload)
    expected = set(DECODER_PYTHON_DLLS)
    if not (destination / 'zstandard/__init__.py').is_file() or set(native_reports) != expected:
        raise ValueError('The setup decoder package is incomplete or has another native inventory.')
    return native_reports


def _application(root, value, destination, verifier):
    names = [name for name in value['files'] if name.startswith('wheelhouse/universal_research_library-')
             and name.endswith('.whl')]
    if len(names) != 1:
        raise ValueError('The source bundle must contain exactly one application wheel.')
    name = names[0]
    raw = verifier._read_metadata(root, root / name, 32 * 1024 * 1024, expected=value['files'][name])
    target = destination / Path(name).name
    with target.open('xb') as output:
        output.write(raw)
    return target


@contextmanager
def _application_path(wheel):
    previous = list(sys.path)
    sys.path.insert(0, str(wheel))
    try:
        yield
    finally:
        sys.path[:] = previous


def _wait_cleanup(owner):
    interrupted = None
    while not owner.quiescent_event.is_set():
        try:
            owner.close()
            owner.quiescent_event.wait(.25)
        except (KeyboardInterrupt, SystemExit) as error:
            interrupted = interrupted or error
    if interrupted is not None:
        raise interrupted


def _run_owned(command, *, cwd, log, timeout=1800):
    """Retain the existing Windows Job owner until every descendant is gone."""
    from carr_library.audio.windows_job import JobProcess
    from carr_library.audio.capture_types import AudioCleanupPending
    from carr_library.audio.cleanup import pending_cleanup
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith(('PYTHON', 'PIP_', 'CARR_'))}
    environment.update(PIP_NO_INDEX='1', PIP_CONFIG_FILE=os.devnull,
                       ORT_DISABLE_TELEMETRY='1', HF_HUB_OFFLINE='1',
                       HF_HUB_DISABLE_TELEMETRY='1', TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')
    with log.open('xb') as output:
        try:
            child = JobProcess([str(item) for item in command], cwd=cwd, env=environment,
                               stdin_pipe=False, stdout=output, stderr=output)
        except AudioCleanupPending as error:
            _wait_cleanup(error.cleanup_owner)
            raise
        try:
            deadline = time.monotonic() + timeout
            decoder = codecs.getincrementaldecoder('utf-8')(errors='replace')
            with log.open('rb') as reader:
                while True:
                    block = reader.read(16384)
                    if block:
                        print(decoder.decode(block), end='', flush=True)
                    if reader.tell() > MAX_LOG:
                        raise ValueError('The owned setup process exceeded its log budget.')
                    result = child.poll()
                    if result is not None and not block:
                        break
                    if time.monotonic() >= deadline:
                        raise TimeoutError('The owned setup process exceeded its time limit.')
                    time.sleep(.05)
                print(decoder.decode(b'', final=True), end='', flush=True)
            if result:
                raise subprocess.CalledProcessError(result, command)
        finally:
            try:
                if child.close() is False:
                    raise RuntimeError('Owned setup process cleanup is not confirmed.')
            except BaseException as error:
                pending = pending_cleanup(child.close, message='Waiting for the owned setup processes to stop.')
                _wait_cleanup(pending.cleanup_owner)
                if isinstance(error, (KeyboardInterrupt, SystemExit)):
                    raise

def _state_path(raw):
    base = os.environ.get('LOCALAPPDATA')
    if not base or not Path(base).is_absolute():
        raise ValueError('Windows did not provide an absolute LOCALAPPDATA directory.')
    return Path(base) / 'Resonance' / 'Setup' / (hashlib.sha256(raw).hexdigest() + '.json')


def _installed(root, raw, value, verifier):
    state = _state_path(raw)
    if not os.path.lexists(state):
        return None
    _directory(state.parent)
    record = verifier._decode_metadata(verifier._read_metadata(state.parent, state, 65536))
    if (type(record) is not dict or record.get('schema') != 1
            or record.get('source_commit') != value['source_commit']
            or record.get('base_manifest_sha256') != hashlib.sha256(raw).hexdigest()
            or type(record.get('installed_root')) is not str
            or not re.fullmatch('[0-9a-f]{64}', record.get('derived_manifest_sha256', ''))):
        raise ValueError('The local installation receipt does not match this source bundle.')
    target = Path(record['installed_root'])
    if not target.is_absolute() or '..' in target.parts:
        raise ValueError('The recorded installation path is not absolute and local.')
    if not os.path.lexists(target):
        return None
    target = _directory(target)
    derived_raw = verifier._read_metadata(target, target / 'bundle-manifest.json', verifier.MAX_MANIFEST,
                                         expected=record['derived_manifest_sha256'])
    derived = verifier._manifest(target, derived_raw)
    omitted = {'files', 'bundled_native_runtime'}
    if ({k: v for k, v in derived.items() if k not in omitted}
            != {k: v for k, v in value.items() if k not in omitted}
            or derived.get('bundled_native_runtime') is not True
            or {k: v for k, v in derived['files'].items() if not k.startswith('native-runtime/')}
                != value['files']):
        raise ValueError('The local installation is not an exact native extension of this source.')
    verifier.verify(target, manifest_bytes=derived_raw)
    # The derived outer manifest is not permission to change native DLLs or
    # their notices. Rebind the downloaded native identity before forwarding.
    lock_raw = verifier._read_metadata(target, target / 'native-runtime/provenance/source-lock.json',
                                      65536, expected=NATIVE_LOCK_SHA256)
    lock = verifier._decode_metadata(lock_raw)
    for selected in lock['selected_original_files'].values():
        _verify_input(target / 'native-runtime' / selected['destination'], selected, verifier)
    return target


def _write_json(path, value):
    path = Path(path).absolute()
    _directory(path.parent)
    descriptor, name = tempfile.mkstemp(prefix='.setup-receipt-', dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write((json.dumps(value, indent=2) + '\n').encode('utf-8'))
            stream.flush()
            os.fsync(stream.fileno())
        if os.name == 'nt':
            os.rename(temporary, path)
        else:
            os.link(temporary, path)
            temporary.unlink()
    finally:
        temporary.unlink(missing_ok=True)


def _write_state(raw, value, target, verifier):
    state = _state_path(raw)
    _mkdir(state.parent)
    derived = verifier._read_metadata(target, target / 'bundle-manifest.json', verifier.MAX_MANIFEST)
    record = dict(schema=1, source_commit=value['source_commit'],
                  base_manifest_sha256=hashlib.sha256(raw).hexdigest(),
                  derived_manifest_sha256=hashlib.sha256(derived).hexdigest(), installed_root=str(target))
    if os.path.lexists(state):
        # A user may remove an old private program folder. Preserve that receipt
        # under a fresh historical name; never delete/replace the old program.
        old_raw = verifier._read_metadata(state.parent, state, 65536)
        old = verifier._decode_metadata(old_raw)
        if (type(old) is not dict or old.get('schema') != 1
                or old.get('source_commit') != value['source_commit']
                or old.get('base_manifest_sha256') != hashlib.sha256(raw).hexdigest()
                or type(old.get('installed_root')) is not str):
            raise ValueError('The existing local setup receipt cannot be replaced.')
        old_target = Path(old['installed_root'])
        if not old_target.is_absolute() or '..' in old_target.parts or os.path.lexists(old_target):
            raise ValueError('The existing local installation is retained; its receipt cannot be replaced.')
        if verifier._read_metadata(state.parent, state, 65536) != old_raw:
            raise ValueError('The retained installation receipt changed during recovery.')
        historical = state.with_name(state.stem + '.retained-' + uuid.uuid4().hex + '.json')
        os.rename(state, historical)
    _write_json(state, record)


def _shortcut_bytes(path, verifier):
    raw = verifier._read_metadata(path.parent, path, 1024 * 1024)
    header = b'\x4c\0\0\0' + bytes.fromhex('0114020000000000c000000000000046')
    if len(raw) < 76 or raw[:20] != header:
        raise ValueError('The created shortcut is not a complete Windows Shell Link.')
    return raw


def _shortcut(target, value, work, verifier):
    """Build a new Shell Link privately, then publish it without replacement."""
    try:
        appdata, windows = os.environ.get('APPDATA'), os.environ.get('SystemRoot')
        if not appdata or not windows:
            raise RuntimeError('Windows did not provide the Start menu or system directory.')
        folder = _mkdir(Path(appdata) / 'Microsoft/Windows/Start Menu/Programs')
        label = 'Резонанс — Resonance (' + value['source_commit'][:12] + ')'
        path = folder / (label + '.lnk')
        if os.path.lexists(path):
            path = folder / (label + '-' + uuid.uuid4().hex[:8] + '.lnk')
        executable = target / ('ResearchLibrary.exe' if (target / 'ResearchLibrary.exe').is_file()
                               else 'ResearchLibrary.cmd')
        quote = lambda item: "'" + str(item).replace("'", "''") + "'"
        # CreateShortcut may load an existing .lnk. Do not feed it a zero-byte
        # placeholder and do not let COM save over a user's existing shortcut.
        with tempfile.TemporaryDirectory(prefix='.resonance-shortcut-', dir=folder) as temporary:
            stage = Path(temporary) / 'Resonance.lnk'
            script = ("$ErrorActionPreference='Stop'; "
                      "$env:PSModulePath=[IO.Path]::Combine($PSHOME,'Modules'); "
                      "$w=New-Object -ComObject WScript.Shell; "
                      "$s=$w.CreateShortcut(" + quote(stage) + "); $s.TargetPath=" + quote(executable)
                      + '; $s.WorkingDirectory=' + quote(target)
                      + "; $s.Arguments=''; $s.WindowStyle=1; $s.Description='Resonance'; $s.Save(); "
                      "$c=$w.CreateShortcut(" + quote(stage) + "); "
                      "if($c.TargetPath -ine " + quote(executable)
                      + " -or $c.WorkingDirectory -ine " + quote(target)
                      + " -or $c.Arguments -ne ''){throw 'Shortcut read-back does not match this installation.'}")
            encoded = base64.b64encode(script.encode('utf-16-le')).decode('ascii')
            _run_owned([Path(windows) / 'System32/WindowsPowerShell/v1.0/powershell.exe',
                        '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                       cwd=Path(temporary), log=work / 'shortcut.log', timeout=30)
            raw = _shortcut_bytes(stage, verifier)
            if os.name == 'nt':
                os.rename(stage, path)
            else:
                os.link(stage, path)
                stage.unlink()
            if _shortcut_bytes(path, verifier) != raw:
                raise ValueError('The published shortcut changed after its private verification.')
        return path
    except Exception as error:
        print('Увага: ярлик меню Пуск не створено / Start menu shortcut was not created: ' +
              str(error), file=sys.stderr, flush=True)
        return None


def _require_windows(root, verifier):
    if os.name != 'nt' or sys.version_info[:2] != (3, 11) or sys.maxsize <= 2**32:
        raise RuntimeError('Use the supplied Windows x64 Python 3.11 entrypoint.')
    if Path(sys.base_prefix).absolute() != root / 'runtime':
        raise RuntimeError('Start Install.cmd; this setup requires its bundled interpreter.')


def _install(root, raw, value, verifier, args):
    native = _native_input(root, verifier)
    state = _state_path(raw)
    base = state.parent.parent
    output = Path(args.output).absolute() if args.output else (
        Path(os.environ['LOCALAPPDATA']) / 'Programs/Resonance' /
        (value['source_commit'][:12] + '-' + uuid.uuid4().hex[:8]))
    research = Path(os.environ['LOCALAPPDATA']) / 'Universal Research Library'
    if (os.path.lexists(output) or output.is_relative_to(root) or root.is_relative_to(output)
            or output.is_relative_to(research) or research.is_relative_to(output)):
        raise ValueError('Choose a new program folder outside the source bundle and research data.')
    if args.report:
        report_path = Path(args.report).absolute()
        _directory(report_path.parent)
        if (os.path.lexists(report_path) or report_path.is_relative_to(root)
                or report_path.is_relative_to(output)):
            raise ValueError('Use a new report file outside both sealed program directories.')
    print('Резонанс: встановлення для цього користувача / Resonance local installation.')
    print('Папка програми / Program folder: ' + str(output))
    print('Потрібні два перевірені компоненти / Two verified setup inputs: ' +
          str(native['size'] + DECODER['size']) + ' bytes.')
    print('Бібліотеки й налаштування залишаються у своїх папках. / Your libraries are retained.')
    if not args.download:
        if not args.interactive:
            print('План без змін / Plan only. Run Install.cmd to install.')
            return None
        if input('Введіть YES для встановлення; Enter скасовує / Type YES to install: ').strip() != 'YES':
            print('Скасовано до змін / Cancelled before changes.')
            return None
    _require_windows(root, verifier)
    _mkdir(output.parent)
    cache = _mkdir(base / 'SetupInputs')
    native_archive = Path(args.native_archive).absolute() if args.native_archive else _download(native, cache, verifier)
    decoder_wheel = Path(args.decoder_wheel).absolute() if args.decoder_wheel else _download(DECODER, cache, verifier)
    _verify_input(native_archive, native, verifier)
    _verify_input(decoder_wheel, DECODER, verifier)
    # Retain this unique work directory and its logs after a failure. Only
    # incomplete downloads are removed automatically; private data is not swept.
    work = Path(tempfile.mkdtemp(prefix='native-setup-', dir=_mkdir(base / 'SetupWork')))
    print('Журнал встановлення / Setup log: ' + str(work), flush=True)
    decoder = work / 'decoder'
    decoder.mkdir()
    decoder_pe = _extract_decoder(decoder_wheel, decoder, verifier)
    wheel = _application(root, value, work, verifier)
    helpers = root / 'tools/native-setup'
    prepared = work / 'native-runtime'
    with _application_path(wheel):
        command = [root / 'runtime/python.exe', '-I', '-B', '-X', 'utf8', '-c',
                   "import runpy,sys; sys.path[:0]=sys.argv[1:3]; sys.argv=sys.argv[3:]; runpy.run_path(sys.argv[0],run_name='__main__')",
                   decoder, wheel, helpers / 'prepare_native_runtime.py', '--package', native_archive,
                   '--output', prepared]
        _run_owned(command, cwd=work, log=work / 'native-prepare.log', timeout=120)
        verifier.verify(root, manifest_bytes=raw)
        attach = _module('resonance_owner_native_attachment', helpers / 'add_native_runtime.py')
        attachment = attach.attach_runtime(root, prepared, output)
        print('Перевірений локальний комплект готовий. Встановлюємо / Installing verified local bundle.', flush=True)
        _run_owned([output / 'runtime/python.exe', '-I', '-B', '-X', 'utf8', output / 'install_windows.py'],
                   cwd=output, log=work / 'offline-install.log')
        verifier.verify(output)
        verifier._file_info(output, output / '.venv/.installation-complete')
        verifier.verify(root, manifest_bytes=raw)
        shortcut = _shortcut(output, value, work, verifier)
        if shortcut is None:
            raise RuntimeError('Не створено ярлик меню Пуск. Повторіть Install.cmd; за замовчуванням буде створено нову папку. '
                               'Збережена папка / Start menu shortcut failed; retry Install.cmd to use a new program folder. '
                               'Retained files: ' + str(output))
        shortcut_raw = _shortcut_bytes(shortcut, verifier)
        # A completion marker covers the program files, while this receipt also
        # promises the user's usable Start-menu entry. A failed shortcut must
        # not turn the next ordinary installation attempt into a no-op reuse.
        _write_state(raw, value, output, verifier)
        if args.report:
            _write_json(args.report, dict(
                schema=1, status='PASS', source_commit=value['source_commit'],
                base_manifest_sha256=hashlib.sha256(raw).hexdigest(),
                derived_manifest_sha256=attachment['manifest_sha256'], installed_root=str(output),
                native_archive=native, setup_decoder=DECODER, setup_decoder_pe=decoder_pe,
                original_bundle_unchanged=True, native_preparation='PASS', offline_install='PASS',
                installed_payload_integrity='PASS', shortcut=str(shortcut),
                shortcut_status='PASS', shortcut_created=True,
                shortcut_sha256=hashlib.sha256(shortcut_raw).hexdigest(),
                shortcut_bytes=len(shortcut_raw),
                setup_logs=str(work), nvda='NOT_RUN', authenticode='NOT_CLAIMED',
                scope='Owner-local native runtime completion and existing offline installer'))
    print('Встановлення завершено / Installation complete.')
    print('Запуск / Open: ' + str(output / 'ResearchLibrary.cmd'))
    print('Меню Пуск / Start menu: ' + str(shortcut))
    return output


def _child_environment(target):
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith(('PYTHON', 'PIP_'))
                   and key.upper() not in ('CARR_PROGRAM_DIR', 'CARR_OCR_DIR')}
    environment.update(ORT_DISABLE_TELEMETRY='1', HF_HUB_OFFLINE='1',
                       HF_HUB_DISABLE_TELEMETRY='1', TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')
    environment['CARR_PROGRAM_DIR'] = str(target)
    if (target / 'ocr/ocr-manifest.json').is_file():
        environment['CARR_OCR_DIR'] = str(target / 'ocr')
    return environment


def _forward(target, action, arguments):
    environment = _child_environment(target)
    if arguments[:1] == ['--']:
        arguments = arguments[1:]
    if action == 'launch':
        model = ['--model-dir', str(target / 'models/minilm'), '--model-manifest',
                 str(target / 'models/minilm-manifest.json')] if (target / 'models/minilm-manifest.json').is_file() else []
        command = [str(target / '.venv/Scripts/python.exe'), '-I', '-B', '-X', 'utf8',
                   '-m', 'carr_library', *model, *arguments]
    elif action == 'check':
        for module, extra in [('carr_library.native_checks', ['--bundle-root', str(target)]),
                              ('carr_library', ['--self-test'])]:
            result = subprocess.call([str(target / '.venv/Scripts/python.exe'), '-I', '-B', '-X', 'utf8',
                                      '-m', module, *extra], cwd=target, env=environment)
            if result:
                return result
        return 0
    else:
        command = [str(target / '.venv/Scripts/python.exe'), '-I', '-B', '-X', 'utf8',
                   str(target / 'tools/audio-setup/setup_local_audio.py'), '--interactive', *arguments]
    return subprocess.call(command, cwd=target, env=environment)


def _completion(target, verifier):
    marker = target / '.venv/.installation-complete'
    if not os.path.lexists(marker):
        return False
    info = verifier._file_info(target, marker)
    if info.st_size:
        raise ValueError('The installation completion marker is invalid.')
    verifier._file_info(target, target / '.venv/Scripts/python.exe')
    return True


def _native_launcher(target, root, raw, value, verifier, args):
    mode = args.native_launcher
    if target is None and mode == 'launch':
        args.interactive = True
        target = _install(root, raw, value, verifier, args)
        if target is None:
            return 130
    if target is None:
        return 10
    if not _completion(target, verifier):
        return 3
    executable = target / 'ResearchLibrary.exe'
    if not executable.is_file():
        return 4
    verifier._file_info(target, executable)
    if mode == 'launcher-check':
        return 0
    switches = {'launch': [], 'self-test': ['--self-test'],
                'check-installation': ['--check-installation']}
    return subprocess.call([str(executable), *switches[mode]], cwd=target,
                           env=_child_environment(target))


def _existing_report(root, raw, value, target, verifier, args):
    """Report a verified reuse explicitly, without claiming another install."""
    if args.output is not None and Path(args.output).absolute() != target:
        raise ValueError('This source already has a verified installation at ' + str(target) +
                         '. A different requested output was not created or substituted.')
    if args.report is None:
        return
    report = Path(args.report).absolute()
    _directory(report.parent)
    if (os.path.lexists(report) or report.is_relative_to(root)
            or report.is_relative_to(target)):
        raise ValueError('Use a new report file outside both sealed program directories.')
    verifier.verify(root, manifest_bytes=raw)
    derived_raw = verifier._read_metadata(target, target / 'bundle-manifest.json',
                                         verifier.MAX_MANIFEST)
    verifier.verify(target, manifest_bytes=derived_raw)
    if target != root and _installed(root, raw, value, verifier) != target:
        raise ValueError('The verified local installation changed before reporting reuse.')
    if not _completion(target, verifier):
        raise ValueError('The existing local installation is incomplete.')
    _write_json(report, dict(
        schema=1, status='PASS', source_commit=value['source_commit'],
        base_manifest_sha256=hashlib.sha256(raw).hexdigest(),
        derived_manifest_sha256=hashlib.sha256(derived_raw).hexdigest(),
        installed_root=str(target), already_installed=True,
        original_bundle_unchanged=True, sealed_payload_integrity='PASS',
        completion_marker='PASS', native_preparation='NOT_RUN_EXISTING_INSTALL',
        offline_install='NOT_RUN_EXISTING_INSTALL', launch_probe='NOT_RUN',
        nvda='NOT_RUN', authenticode='NOT_CLAIMED',
        scope='Verified existing complete installation; no installation or native execution was repeated'))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--native-archive', type=Path)
    parser.add_argument('--decoder-wheel', type=Path)
    parser.add_argument('--report', type=Path, help='New JSON evidence file outside both sealed program folders.')
    consent = parser.add_mutually_exclusive_group()
    consent.add_argument('--interactive', action='store_true')
    consent.add_argument('--download', action='store_true', help='Explicit unattended setup of the two pinned inputs.')
    parser.add_argument('--forward', choices=('launch', 'check', 'audio'))
    parser.add_argument('--native-launcher', choices=('launch', 'self-test', 'check-installation', 'launcher-check'))
    parser.add_argument('arguments', nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    root = Path(args.bundle).absolute()
    try:
        verifier, raw, value = _bundle(root)
        target = root if value.get('bundled_native_runtime') else _installed(root, raw, value, verifier)
        if args.native_launcher:
            return _native_launcher(target, root, raw, value, verifier, args)
        if args.forward:
            if target is None:
                raise ValueError('Спочатку виконайте Install.cmd / Run Install.cmd first.')
            if not _completion(target, verifier):
                raise ValueError('Installation is incomplete. Run Install.cmd in a fresh program folder.')
            return _forward(target, args.forward, args.arguments)
        if target is not None:
            if _completion(target, verifier):
                _existing_report(root, raw, value, target, verifier, args)
                print('Вже встановлено / Already installed: ' + str(target))
                return 0
            if target != root:
                raise ValueError('The recorded local installation is incomplete; its files were retained.')
            _require_windows(root, verifier)
            return subprocess.call([str(root / 'runtime/python.exe'), '-I', '-B', '-X', 'utf8',
                                    str(root / 'install_windows.py')], cwd=root,
                                   env=_child_environment(root))
        _install(root, raw, value, verifier, args)
        return 0
    except (KeyboardInterrupt, EOFError):
        print('\nСкасовано. Наявні дані збережено. / Cancelled; existing data is retained.', flush=True)
        return 130
    except Exception as error:
        print('Не вдалося завершити встановлення / Setup did not finish: ' + str(error), file=sys.stderr)
        print('Повторіть Install.cmd. Наявні програми й бібліотеки не замінено. / Retry Install.cmd; existing data was not replaced.', file=sys.stderr)
        return 5 if args.native_launcher else 1


if __name__ == '__main__':
    raise SystemExit(main())
