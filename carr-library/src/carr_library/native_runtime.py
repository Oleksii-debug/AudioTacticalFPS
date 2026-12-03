"""Verify and activate the optional private Windows C++ runtime supplement.

Only the reviewed MSVCP DLLs are added. CPython's existing VCRUNTIME and the
separate OCR runtime are never replaced. Discovery follows interpreter prefixes,
never the current directory, PATH, an environment override, or the network.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import struct
import sys

from .native_file_metadata import identity_timestamp_ns, stream_change_time


DIRECTORY = 'native-runtime'
MANIFEST = 'native-manifest.json'
SOURCE_LOCK_SHA256 = '3785f3f70973df00b4bde67191e67d094fbb0d58b9f2065dcc919a6e1df1a3ad'
DLLS = {
    'msvcp140.dll': (652136, '59d325227321d52b9a523ea401ce6787a5d59f78229a0ff3a6f124e5d3445685'),
    'msvcp140_1.dll': (35696, '1c6522f4d005539109aa040f063659704bfda94a224142f50942573cfbcf7ec9'),
}
HOST_DLLS = {
    'vcruntime140.dll': 'd5e4d9a3e835fa679450145d6a7d94e36573a509317111904d9b3712c30d9066',
    'vcruntime140_1.dll': '1f2d41c4aa5db0bc33ebf7b66d72943a817d7ce6cbe880502a9403823633093f',
}
FILES = {
    'README.txt', 'bin/msvcp140.dll', 'bin/msvcp140_1.dll',
    'licenses/LICENSE.TXT', 'licenses/LICENSE.RTF', 'licenses/LICENSE.DOCX',
    'provenance/source-lock.json', 'provenance/pe-compatibility.json',
}
MAX_MANIFEST = 8 * 1024 * 1024
MAX_BYTES = 4 * 1024 * 1024


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate native runtime manifest key.')
        result[key] = value
    return result


def _absolute(value):
    path = Path(value)
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('Native runtime paths must be absolute and contain no parent traversal.')
    return path


def _plain(path, *, directory=False):
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode)
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))):
        raise ValueError('Native runtime paths must be ordinary local files and directories.')
    if not directory and info.st_nlink != 1:
        raise ValueError('Native runtime files must not have a hard link.')
    return info


def _directory(path):
    # Do not resolve links before inspection: that would hide their existence.
    for component in (path, *path.parents):
        _plain(component, directory=True)


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            identity_timestamp_ns(info), info.st_nlink)


def _read_bytes(path, limit):
    _directory(path.parent)
    info = _plain(path)
    if not 0 <= info.st_size <= limit:
        raise ValueError('Native runtime input exceeds its size limit.')
    before = _stamp(info)
    flags = (os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
             | getattr(os, 'O_NONBLOCK', 0))
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or _stamp(opened) != before:
            raise ValueError('Native runtime input changed before reading.')
        change_time = stream_change_time(stream)
        raw = stream.read(info.st_size + 1)
        if (len(raw) != info.st_size or _stamp(os.fstat(stream.fileno())) != before
                or stream_change_time(stream) != change_time or _stamp(_plain(path)) != before):
            raise ValueError('Native runtime input changed while being read.')
    return raw


def _read_snapshot(path, limit=MAX_MANIFEST):
    raw = _read_bytes(path, limit)
    if not raw:
        raise ValueError('Native runtime metadata is empty.')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=_unique), hashlib.sha256(raw).hexdigest()


def _read(path, limit=MAX_MANIFEST):
    return _read_snapshot(path, limit)[0]


def _sha(path):
    return hashlib.sha256(_read_bytes(path, MAX_BYTES)).hexdigest()


def _entry(name, digest):
    if not isinstance(name, str) or not isinstance(digest, str):
        raise ValueError('Invalid native runtime inventory entry.')
    path = PurePosixPath(name)
    if (not name or path.is_absolute() or path.as_posix() != name or '..' in path.parts
            or '\\' in name or ':' in name or any(ord(c) < 32 for c in name)
            or any(part.endswith((' ', '.')) for part in path.parts)
            or not re.fullmatch('[0-9a-f]{64}', digest)):
        raise ValueError('Invalid native runtime inventory entry.')


def _pe_x64_bytes(raw):
    if len(raw) < 64 or raw[:2] != b'MZ':
        raise ValueError('Native runtime DLL is not a Windows executable.')
    offset = struct.unpack_from('<I', raw, 60)[0]
    if not 64 <= offset <= 1024 * 1024:
        raise ValueError('Invalid native runtime PE header.')
    if raw[offset:offset + 6] != b'PE\0\0\x64\x86':
        raise ValueError('Native runtime DLLs must target Windows x64.')


def _pe_x64(path):
    _pe_x64_bytes(_read_bytes(path, MAX_BYTES))


def _runtime_files(root):
    _directory(root)
    expected = FILES | {MANIFEST}
    directories = {parent.as_posix() for name in expected
                   for parent in PurePosixPath(name).parents if parent != PurePosixPath('.')}
    files = {}
    for path in root.rglob('*'):
        info = path.lstat()
        name = path.relative_to(root).as_posix()
        if stat.S_ISDIR(info.st_mode):
            _plain(path, directory=True)
            if name not in directories:
                raise ValueError('Unexpected native runtime directory.')
            continue
        _plain(path)
        if name not in expected:
            raise ValueError('Unexpected native runtime file or size.')
        files[name] = (path, info)
    if set(files) != expected:
        raise ValueError('Native runtime files are missing.')
    return files


def _verify_native_runtime(runtime_dir):
    root = _absolute(runtime_dir)
    _directory(root)
    value, manifest_digest = _read_snapshot(root / MANIFEST)
    required = {'schema', 'target', 'use_scope', 'source_lock_sha256', 'files'}
    if (type(value) is not dict or set(value) != required
            or type(value['schema']) is not int or value['schema'] != 1
            or value['target'] != 'Windows x64'
            or value['use_scope'] != 'private-local-installation'
            or value['source_lock_sha256'] != SOURCE_LOCK_SHA256
            or type(value['files']) is not dict or set(value['files']) != FILES):
        raise ValueError('Unsupported native runtime supplement or source identity.')
    for name, digest in value['files'].items():
        _entry(name, digest)
    total = 0
    source_bytes, dll_bytes, observed = None, {}, {}
    for name, (path, info) in _runtime_files(root).items():
        if name == MANIFEST:
            continue
        if info.st_size > MAX_BYTES - total or name not in value['files']:
            raise ValueError('Unexpected native runtime file or size.')
        raw = _read_bytes(path, MAX_BYTES - total)
        total += len(raw)
        checksum = hashlib.sha256(raw).hexdigest()
        if checksum != value['files'][name]:
            raise ValueError('Native runtime checksum failed: ' + name)
        observed[name] = (len(raw), checksum)
        if name == 'provenance/source-lock.json':
            source_bytes = raw
        elif name.startswith('bin/'):
            dll_bytes[name.removeprefix('bin/')] = raw
    # Interpret precisely the bytes hashed by the inventory, never a later
    # version of the provenance record or a separately reopened PE header.
    if source_bytes is None or hashlib.sha256(source_bytes).hexdigest() != SOURCE_LOCK_SHA256:
        raise ValueError('Native runtime source lock changed.')
    source = json.loads(source_bytes.decode('utf-8'), object_pairs_hook=_unique)
    selected = source.get('selected_original_files') if type(source) is dict else None
    # The pinned upstream lock covers the original license files as well as
    # DLLs. A regenerated inner/outer manifest is not authority to replace
    # the Microsoft notices or to change which archive members were selected.
    originals = {'Library/bin/' + name: 'bin/' + name for name in DLLS}
    originals.update({'info/' + name: name for name in FILES if name.startswith('licenses/')})
    if type(selected) is not dict or set(selected) != set(originals):
        raise ValueError('Native runtime package/file identity differs.')
    for name, (size, digest) in DLLS.items():
        raw = dll_bytes[name]
        if len(raw) != size or hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError('Native runtime DLL differs from the reviewed source package: ' + name)
        _pe_x64_bytes(raw)
    for original, destination in originals.items():
        record = selected[original]
        if (type(record) is not dict or set(record) != {'destination', 'size', 'sha256'}
                or record['destination'] != destination or type(record['size']) is not int
                or (record['size'], record['sha256']) != observed[destination]):
            raise ValueError('Native runtime package/file identity differs: ' + destination)
    # Seal the current inventory against the first admitted bytes. Do not
    # regenerate authority from a modified file or allow extra directories.
    for name, (path, _) in _runtime_files(root).items():
        if name == MANIFEST:
            continue
        size, checksum = observed[name]
        raw = _read_bytes(path, size)
        if len(raw) != size or hashlib.sha256(raw).hexdigest() != checksum:
            raise ValueError('Native runtime file changed during verification: ' + name)
    if hashlib.sha256(_read_bytes(root / MANIFEST, MAX_MANIFEST)).hexdigest() != manifest_digest:
        raise ValueError('Native runtime manifest changed during verification.')
    report = {'target': value['target'], 'use_scope': value['use_scope'],
              'dlls': sorted(DLLS), 'files': len(FILES), 'bytes': total,
              'manifest_sha256': manifest_digest,
              'source_lock_sha256': SOURCE_LOCK_SHA256, 'native_execution': 'NOT_RUN'}
    return report, dict(value['files'])


def verify_native_runtime(runtime_dir):
    """Verify the standalone supplement; does not register or execute any DLL."""
    report, _ = _verify_native_runtime(runtime_dir)
    return report


def bind_core_extension(core, local, native_files):
    """Require an unchanged core plus the exact verified local supplement.

    Callers supply the inventory returned by the native verifier, including
    its manifest digest. This establishes a byte relationship, not permission
    to distribute native files or authority to install an unsigned update.
    """
    if (type(core) is not dict or type(local) is not dict
            or type(core.get('files')) is not dict or type(local.get('files')) is not dict
            or type(native_files) is not dict or set(native_files) != FILES | {MANIFEST}):
        raise ValueError('The local extension lacks an exact core and native inventory.')
    if (core.get('bundled_native_runtime', False) is not False
            or local.get('bundled_native_runtime') is not True
            or any(core.get(flag, False) is not False
                   for flag in ('bundled_audio', 'bundled_audio_runtime'))):
        raise ValueError('The update core must not contain an owner-local runtime.')
    for name, digest in core['files'].items():
        _entry(name, digest)
        if name.split('/', 1)[0].casefold() in ('native-runtime', 'audio-runtime', 'audio'):
            raise ValueError('The update core contains a private runtime namespace.')
    for name, digest in native_files.items():
        _entry(name, digest)
    ignored = {'files', 'bundled_native_runtime'}
    if ({key: value for key, value in core.items() if key not in ignored}
            != {key: value for key, value in local.items() if key not in ignored}):
        raise ValueError('Local native preparation changed the source or core profile.')
    additions = {DIRECTORY + '/' + name: digest for name, digest in native_files.items()}
    if local['files'] != {**core['files'], **additions}:
        raise ValueError('Local preparation must preserve every core byte and add only the exact native inventory.')


def _bundle_admission(root):
    root = _absolute(root)
    _directory(root)
    manifest_path = root / 'bundle-manifest.json'
    runtime = root / DIRECTORY
    has_runtime = os.path.lexists(runtime)
    if not os.path.lexists(manifest_path):
        if has_runtime:
            raise ValueError('Native runtime has no enclosing installation manifest.')
        return None, None
    outer, outer_digest = _read_snapshot(manifest_path)
    if (type(outer) is not dict or type(outer.get('schema')) is not int
            or outer.get('schema') != 1
            or outer.get('target') != 'Windows x64 / CPython 3.11'
            or type(outer.get('files')) is not dict
            or not 1 <= len(outer['files']) <= 50000):
        raise ValueError('Invalid enclosing installation manifest.')
    included = outer.get('bundled_native_runtime', False)
    if type(included) is not bool:
        raise ValueError('Invalid native runtime installation flag.')
    inventory, folded = {}, set()
    for name, digest in outer['files'].items():
        _entry(name, digest)
        key = name.casefold()
        if key in folded or key == DIRECTORY:
            raise ValueError('Ambiguous native runtime installation path.')
        folded.add(key)
        if key.startswith(DIRECTORY + '/'):
            if not name.startswith(DIRECTORY + '/'):
                raise ValueError('Ambiguous native runtime installation path.')
            inventory[name.removeprefix(DIRECTORY + '/')] = digest
    if not included:
        if has_runtime or inventory:
            raise ValueError('Unannounced native runtime files are present in the installation.')
        return None, outer_digest
    if not has_runtime:
        raise ValueError('The declared native runtime supplement is missing.')
    report, inner_files = _verify_native_runtime(runtime)
    expected = dict(inner_files, **{MANIFEST: report['manifest_sha256']})
    if inventory != expected:
        raise ValueError('Native runtime inventory differs from the enclosing installation.')
    if hashlib.sha256(_read_bytes(manifest_path, MAX_MANIFEST)).hexdigest() != outer_digest:
        raise ValueError('Enclosing installation manifest changed during verification.')
    return runtime, outer_digest


def _bundle(root):
    return _bundle_admission(root)[0]


def _discover():
    candidates = []
    for prefix in (sys.prefix, sys.base_prefix):
        path = _absolute(prefix)
        # The supported layouts are bundle/runtime and bundle/.venv. A second
        # parent permits a Scripts-level prefix without inspecting distant roots.
        for root in (path, path.parent, path.parent.parent):
            if (os.path.lexists(root / 'bundle-manifest.json')
                    or os.path.lexists(root / DIRECTORY)):
                if root not in candidates:
                    candidates.append(root)
                break
    if len(candidates) > 1:
        raise ValueError('Interpreter prefixes identify different native runtime bundles.')
    return candidates[0] if candidates else None


def _check_host(root):
    host = root / 'runtime'
    _directory(host)
    if os.path.normcase(str(_absolute(sys.base_prefix))) != os.path.normcase(str(host)):
        raise ValueError('The native runtime supplement requires the pinned bundled Python.')
    for name, expected in HOST_DLLS.items():
        if _sha(host / name) != expected:
            raise ValueError('The bundled Python runtime identity changed: ' + name)


def _check_loaded_host():
    """Reject an already-loaded VCRUNTIME with unreviewed bytes on Windows."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel.GetModuleHandleW.restype = wintypes.HMODULE
    kernel.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    kernel.GetModuleFileNameW.restype = wintypes.DWORD
    for name, expected in HOST_DLLS.items():
        handle = kernel.GetModuleHandleW(name)
        if not handle:
            continue
        path = ctypes.create_unicode_buffer(32768)
        length = kernel.GetModuleFileNameW(handle, path, len(path))
        if not 0 < length < len(path):
            raise RuntimeError('Cannot identify the loaded Microsoft runtime.')
        actual = Path(path.value)
        if _sha(actual) != expected:
            raise ValueError('An incompatible Microsoft runtime is already loaded: ' + name)


def activate_bundled_runtime(bundle_root=None):
    """Activate a verified optional bundle and return its own directory handle.

    Returns None in source mode, when the bundle declares no supplement, or on
    a non-Windows host after inventory validation. A declared but missing or
    altered supplement always raises. Call before importing wx or ONNX Runtime.
    The caller retains and closes its own handle. Each activation gets an
    independent handle, so a nested diagnostic cannot close the desktop's one.
    """
    root = _absolute(bundle_root) if bundle_root is not None else _discover()
    if root is None:
        return None
    runtime, outer_digest = _bundle_admission(root)
    if runtime is None or sys.platform != 'win32':
        return None
    if struct.calcsize('P') != 8 or not hasattr(os, 'add_dll_directory'):
        raise RuntimeError('The native runtime supplement requires Windows x64 Python 3.8 or later.')
    _check_host(root)
    _check_loaded_host()
    # Host inspection can take time. Revalidate the original admission,
    # not a newly generated enclosing manifest, before registering the path.
    if _bundle_admission(root) != (runtime, outer_digest):
        raise ValueError('Native runtime admission changed before activation.')
    return os.add_dll_directory(str(runtime / 'bin'))
