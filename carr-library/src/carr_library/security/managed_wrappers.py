"""Fixed native wrapper state for an explicitly reviewed managed update.

The configured external host supplies its trusted maintenance implementation.
Package admission and protected context own authority. This adapter only captures
or changes the fixed wrappers; it never activates payload, advances an anchor,
launches the installed application, or clears the bootstrap owner veto.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
import ctypes as C
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import time
import uuid

from ._files import TrustError, directory, file_info, json_bytes, json_value
from .managed_setup import ManagedAdmission, revalidate_managed_admission
from .updates import UpdateCancelled
from ..installation_lease import installation_lease, BOOTSTRAP_OWNER, LEASE

_SCHEMA = 'carr-managed-wrappers/1'
_PLAN_SCHEMA = 'carr-managed-wrapper-preparation/1'
_REGISTRY = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\{7421E0E1-9394-4A8D-8AF8-DAD3CF947D18}_is1'
_MAX_DESCRIPTOR = 1024 * 1024
_MAX_REGISTRY = 1024 * 1024
_METADATA = 32 * 1024 * 1024
_TOOLS = ('ResonanceSetup.exe', 'maintenance.py', 'installation_lease.py',
          'bundle_verifier.py', 'windows_process.py')
_LINKS = ('Resonance', 'Repair Resonance', 'Uninstall Resonance')
_PROOF = object()


def _cancel(cancelled):
    if cancelled():
        raise UpdateCancelled('Managed wrapper work was cancelled. Retain protected state until checked recovery completes.')


def _require(value, message):
    if not value:
        raise TrustError(message)


def _digest(value):
    _require(type(value) is str and len(value) == 64
             and all(c in '0123456789abcdef' for c in value),
             'Invalid wrapper checksum.')
    return value


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_nlink)


def _root(path):
    path = directory(path)
    _require(path != Path(path.anchor), 'Choose an owned program directory.')
    return path


def _root_id(path):
    info = _root(path).stat()
    return info.st_dev, info.st_ino


def _lease_identity(root):
    info = file_info(Path(root) / LEASE)
    return info.st_dev, info.st_ino


def _identity(setup, package_sha256):
    return dict(package_sha256=_digest(package_sha256), build=setup.build,
                bundle_sha256=_digest(setup.bundle_manifest_sha256),
                setup_sha256=_digest(setup.setup_sha256), setup_bytes=setup.setup_bytes,
                helpers=dict(setup.helpers))


def _view_identity(value):
    return dict(package_sha256=value.package_sha256, build=value.build,
                bundle_sha256=value.bundle_sha256, setup_sha256=value.setup_sha256,
                setup_bytes=value.setup_bytes, helpers=dict(value.helpers))


def _raw_hash(path, maximum, cancelled):
    before = file_info(path)
    _require(0 <= before.st_size <= maximum, 'Wrapper file exceeds its size budget.')
    count, checksum = 0, hashlib.sha256()
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0))
    with os.fdopen(fd, 'rb') as stream:
        _require(_stamp(os.fstat(stream.fileno())) == _stamp(before),
                 'Wrapper file changed before reading.')
        while block := stream.read(min(65536, before.st_size + 1 - count)):
            _cancel(cancelled)
            count += len(block)
            _require(count <= before.st_size, 'Wrapper file grew during reading.')
            checksum.update(block)
        after = os.fstat(stream.fileno())
    _require(count == before.st_size and _stamp(after) == _stamp(before)
             and _stamp(file_info(path)) == _stamp(before),
             'Wrapper file changed during reading.')
    _cancel(cancelled)
    return dict(size=count, sha256=checksum.hexdigest())


def _copy_exact(source, destination, expected, cancelled):
    """Copy one already identified file to a new private retention/staging file."""
    before = file_info(source)
    _require(before.st_size == expected['size'], 'Retained wrapper length changed.')
    directory(destination.parent)
    fd = os.open(source, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0))
    created, created_identity = False, None
    try:
        with os.fdopen(fd, 'rb') as incoming, destination.open('xb') as outgoing:
            created = True
            info = os.fstat(outgoing.fileno())
            created_identity = (info.st_dev, info.st_ino)
            _require(_stamp(os.fstat(incoming.fileno())) == _stamp(before),
                     'Retained wrapper changed before copying.')
            count, checksum = 0, hashlib.sha256()
            while block := incoming.read(min(65536, before.st_size + 1 - count)):
                _cancel(cancelled)
                count += len(block)
                _require(count <= before.st_size, 'Retained wrapper grew while copying.')
                checksum.update(block)
                outgoing.write(block)
            _require(count == expected['size'] and checksum.hexdigest() == expected['sha256']
                     and _stamp(os.fstat(incoming.fileno())) == _stamp(before)
                     and _stamp(file_info(source)) == _stamp(before),
                     'Retained wrapper bytes changed.')
            outgoing.flush()
            os.fsync(outgoing.fileno())
    except BaseException:
        if created and os.path.lexists(destination):
            current = file_info(destination)
            _require((current.st_dev, current.st_ino) == created_identity,
                     'Private wrapper staging acquired another owner.')
            destination.unlink()
        raise


def _encode(raw):
    return base64.b64encode(raw).decode('ascii')


def _decode(value, maximum):
    _require(type(value) is str and len(value) <= (maximum + 2) // 3 * 4,
             'Registry bytes exceed their budget.')
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, TypeError) as error:
        raise TrustError('Invalid retained registry bytes.') from error
    _require(len(raw) <= maximum and _encode(raw) == value,
             'Noncanonical retained registry bytes.')
    return raw


class _Guid(C.Structure):
    _fields_ = [('data', C.c_ubyte * 16)]

    def __init__(self, value):
        super().__init__((C.c_ubyte * 16).from_buffer_copy(uuid.UUID(value).bytes_le))


class _WindowsIO:
    """Actual Unicode COM and raw, typed HKCU64 registry reads and writes."""
    native = True

    def __init__(self):
        if os.name != 'nt':
            raise RuntimeError('Managed native wrappers require actual Windows.')
        from ctypes import wintypes as W
        self.W = W
        self.ole = C.WinDLL('ole32', use_last_error=True)
        self.shell = C.WinDLL('shell32', use_last_error=True)
        self.reg = C.WinDLL('advapi32', use_last_error=True)
        self.ole.CoInitializeEx.argtypes = (C.c_void_p, W.DWORD)
        self.ole.CoInitializeEx.restype = C.c_long
        self.ole.CoUninitialize.argtypes = ()
        self.ole.CoUninitialize.restype = None
        self.ole.CoCreateInstance.argtypes = (C.POINTER(_Guid), C.c_void_p, W.DWORD,
                                              C.POINTER(_Guid), C.POINTER(C.c_void_p))
        self.ole.CoCreateInstance.restype = C.c_long
        self.ole.CoTaskMemFree.argtypes = (C.c_void_p,)
        self.ole.CoTaskMemFree.restype = None
        self.shell.SHGetKnownFolderPath.argtypes = (C.POINTER(_Guid), W.DWORD,
                                                    W.HANDLE, C.POINTER(C.c_void_p))
        self.shell.SHGetKnownFolderPath.restype = C.c_long
        signatures = {
            'RegOpenKeyExW': ((W.HKEY, W.LPCWSTR, W.DWORD, W.DWORD, C.POINTER(W.HKEY)),),
            'RegCreateKeyExW': ((W.HKEY, W.LPCWSTR, W.DWORD, W.LPWSTR, W.DWORD,
                                 W.DWORD, C.c_void_p, C.POINTER(W.HKEY), C.POINTER(W.DWORD)),),
            'RegCloseKey': ((W.HKEY,),),
            'RegQueryInfoKeyW': ((W.HKEY, W.LPWSTR, C.POINTER(W.DWORD), C.POINTER(W.DWORD),
                                  C.POINTER(W.DWORD), C.POINTER(W.DWORD), C.POINTER(W.DWORD),
                                  C.POINTER(W.DWORD), C.POINTER(W.DWORD), C.POINTER(W.DWORD),
                                  C.POINTER(W.DWORD), C.POINTER(W.FILETIME)),),
            'RegEnumKeyExW': ((W.HKEY, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD), C.c_void_p,
                               W.LPWSTR, C.POINTER(W.DWORD), C.POINTER(W.FILETIME)),),
            'RegEnumValueW': ((W.HKEY, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD), C.c_void_p,
                               C.POINTER(W.DWORD), C.c_void_p, C.POINTER(W.DWORD)),),
            'RegQueryValueExW': ((W.HKEY, W.LPCWSTR, C.c_void_p, C.POINTER(W.DWORD),
                                  C.c_void_p, C.POINTER(W.DWORD)),),
            'RegSetValueExW': ((W.HKEY, W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p, W.DWORD),),
            'RegDeleteValueW': ((W.HKEY, W.LPCWSTR),),
            'RegDeleteKeyExW': ((W.HKEY, W.LPCWSTR, W.DWORD, W.DWORD),),
            'RegFlushKey': ((W.HKEY,),),
        }
        for name, (arguments,) in signatures.items():
            method = getattr(self.reg, name)
            method.argtypes, method.restype = arguments, C.c_long

    @staticmethod
    def _ok(code):
        if code:
            raise OSError(code, 'The fixed Windows wrapper operation failed.')

    @staticmethod
    def _method(pointer, index, result, *arguments):
        table = C.cast(pointer, C.POINTER(C.POINTER(C.c_void_p))).contents
        return C.WINFUNCTYPE(result, C.c_void_p, *arguments)(table[index])

    def programs_directory(self):
        result = C.c_void_p()
        code = self.shell.SHGetKnownFolderPath(C.byref(_Guid('A77F5D77-2E2B-44C3-A6A2-ABA601054A51')),
                                               0, None, C.byref(result))
        self._ok(code)
        try:
            value = C.wstring_at(result)
            _require(0 < len(value) < 32768, 'Invalid per-user Programs directory.')
            return directory(Path(value) / 'Resonance')
        finally:
            self.ole.CoTaskMemFree(result)

    def read_link(self, path):
        # GetPath/working directory/arguments are Unicode, with no Resolve/Save.
        before = file_info(path)
        initialized = self.ole.CoInitializeEx(None, 2)  # COINIT_APARTMENTTHREADED
        _require(initialized in (0, 1, -2147417850), 'COM initialization failed.')
        link, persist = C.c_void_p(), C.c_void_p()
        try:
            self._ok(self.ole.CoCreateInstance(
                C.byref(_Guid('00021401-0000-0000-C000-000000000046')), None, 1,
                C.byref(_Guid('000214F9-0000-0000-C000-000000000046')), C.byref(link)))
            self._ok(self._method(link, 0, C.c_long, C.POINTER(_Guid), C.POINTER(C.c_void_p))(
                link, C.byref(_Guid('0000010b-0000-0000-C000-000000000046')), C.byref(persist)))
            self._ok(self._method(persist, 5, C.c_long, C.c_wchar_p, C.c_uint32)(
                persist, str(path), 0))
            values = {}
            for name, slot in (('target', 3), ('working_directory', 8), ('arguments', 10)):
                buffer = C.create_unicode_buffer(32768)
                if slot == 3:
                    result = self._method(link, slot, C.c_long, C.c_wchar_p, C.c_int,
                                          C.c_void_p, C.c_uint32)(link, buffer, len(buffer), None, 4)
                else:
                    result = self._method(link, slot, C.c_long, C.c_wchar_p, C.c_int)(
                        link, buffer, len(buffer))
                self._ok(result)
                _require(len(buffer.value) < len(buffer) - 1, 'Truncated native shortcut field.')
                values[name] = buffer.value
            _require(_stamp(file_info(path)) == _stamp(before), 'Native shortcut changed while reading.')
            return values
        finally:
            if persist.value:
                self._method(persist, 2, C.c_ulong)(persist)
            if link.value:
                self._method(link, 2, C.c_ulong)(link)
            if initialized in (0, 1):
                self.ole.CoUninitialize()

    @contextmanager
    def _key(self, relative='', *, write=False, create=False, missing=False):
        _registry_part(relative)
        path = _REGISTRY + ('\\' + relative if relative else '')
        handle = self.W.HKEY()
        # Open a link itself, never its target. REG_LINK values are refused below.
        access = 0x20019 | 0x100 | (0x20006 if write else 0)
        root = self.W.HKEY(C.c_ssize_t(-2147483647).value)  # HKCU, pointer-width sign extension
        if create:
            disposition = self.W.DWORD()
            code = self.reg.RegCreateKeyExW(root, path, 0, None, 0, access,
                                             None, C.byref(handle), C.byref(disposition))
        else:
            code = self.reg.RegOpenKeyExW(root, path, 8, access, C.byref(handle))
        if code == 2 and missing:
            yield None
            return
        self._ok(code)
        try:
            yield handle
        finally:
            self._ok(self.reg.RegCloseKey(handle))

    def _counts(self, key):
        children, values, stamp = self.W.DWORD(), self.W.DWORD(), self.W.FILETIME()
        self._ok(self.reg.RegQueryInfoKeyW(key, None, None, None, C.byref(children),
            None, None, C.byref(values), None, None, None, C.byref(stamp)))
        return children.value, values.value, (stamp.dwHighDateTime, stamp.dwLowDateTime)

    def _value(self, key, name, *, missing=False):
        kind, size = self.W.DWORD(), self.W.DWORD()
        code = self.reg.RegQueryValueExW(key, name, None, C.byref(kind), None, C.byref(size))
        if code == 2 and missing:
            return None
        self._ok(code)
        _require(size.value <= _MAX_REGISTRY and kind.value != 6,
                 'Registry value is linked or exceeds its size budget.')
        buffer = (C.c_ubyte * max(1, size.value))()
        original_size, original_kind = size.value, kind.value
        self._ok(self.reg.RegQueryValueExW(key, name, None, C.byref(kind),
                                           buffer, C.byref(size)))
        _require((size.value, kind.value) == (original_size, original_kind),
                 'Registry value changed while reading.')
        return dict(name=name, type=kind.value, data=_encode(bytes(buffer[:size.value])))

    def _read_registry_once(self):
        keys, pending, total_values, total_bytes = [], [''], 0, 0
        while pending:
            relative = pending.pop(0)
            _require(len(keys) < 64 and relative.count('\\') <= 8,
                     'Registry key inventory exceeds its bound.')
            with self._key(relative, missing=not relative) as key:
                if key is None:
                    return dict(present=False, keys=[])
                before = self._counts(key)
                _require(before[0] <= 64 and before[1] <= 512,
                         'Registry key inventory exceeds its bound.')
                values, children = [], []
                for index in range(before[1]):
                    name, count = C.create_unicode_buffer(32768), self.W.DWORD(32768)
                    self._ok(self.reg.RegEnumValueW(key, index, name, C.byref(count),
                                                    None, None, None, None))
                    _require(count.value < 32767, 'Registry value name is too long.')
                    value = self._value(key, name.value)
                    total_values += 1
                    total_bytes += len(_decode(value['data'], _MAX_REGISTRY))
                    _require(total_values <= 512 and total_bytes <= _MAX_REGISTRY,
                             'Registry value inventory exceeds its bound.')
                    values.append(value)
                for index in range(before[0]):
                    name, count = C.create_unicode_buffer(256), self.W.DWORD(256)
                    self._ok(self.reg.RegEnumKeyExW(key, index, name, C.byref(count),
                                                    None, None, None, None))
                    _require(count.value < 255, 'Registry subkey name is too long.')
                    child = relative + '\\' + name.value if relative else name.value
                    _registry_part(child)
                    children.append(child)
                _require(before == self._counts(key), 'Registry key changed while reading.')
                _require(len({value['name'].casefold() for value in values}) == len(values),
                         'Case-aliased registry values.')
                keys.append(dict(path=relative, values=sorted(values, key=lambda v: v['name'])))
                pending.extend(sorted(children))
        result = dict(present=True, keys=sorted(keys, key=lambda row: row['path']))
        _validate_registry(result)
        return result

    def read_registry(self):
        first = self._read_registry_once()
        _require(first == self._read_registry_once(), 'Registry tree changed during capture.')
        return first

    def restore_registry(self, before, after, guard):
        """Restore only values/empty keys admitted as A or exact protected B."""
        desired, expected = _registry_maps(before), _registry_maps(after)
        _registry_mixed(self.read_registry(), before, after)
        for path in sorted(desired, key=lambda p: (p.count('\\'), p)):
            guard()
            with self._key(path, write=True, create=True) as key:
                for name, target in sorted(desired[path].items()):
                    guard()
                    actual = self._value(key, name, missing=True)
                    _require(actual in (target, expected.get(path, {}).get(name)),
                             'A registry value acquired a foreign owner.')
                    if actual != target:
                        raw = _decode(target['data'], _MAX_REGISTRY)
                        buffer = (C.c_ubyte * max(1, len(raw)))()
                        if raw:
                            C.memmove(buffer, raw, len(raw))
                        self._ok(self.reg.RegSetValueExW(key, name, 0, target['type'], buffer, len(raw)))
                for name, prior in sorted(expected.get(path, {}).items()):
                    if name in desired[path]:
                        continue
                    guard()
                    actual = self._value(key, name, missing=True)
                    _require(actual is None or actual == prior, 'A registry value changed before removal.')
                    if actual is not None:
                        self._ok(self.reg.RegDeleteValueW(key, name))
                self._ok(self.reg.RegFlushKey(key))
        for path in sorted(set(expected) - set(desired), key=lambda p: (p.count('\\'), p), reverse=True):
            guard()
            current = _registry_maps(self.read_registry())
            if path not in current:
                continue
            _require(current[path] == expected[path], 'An extra registry key changed before removal.')
            _require(not any(p.startswith(path + '\\') for p in current),
                     'A registry key still contains a child.')
            with self._key(path, write=True) as key:
                for name, prior in sorted(expected[path].items()):
                    guard()
                    _require(self._value(key, name, missing=True) == prior,
                             'A registry value changed before removal.')
                    self._ok(self.reg.RegDeleteValueW(key, name))
            self._ok(self.reg.RegDeleteKeyExW(
                self.W.HKEY(C.c_ssize_t(-2147483647).value),
                _REGISTRY + ('\\' + path if path else ''), 0x100, 0))
        if before['present']:
            with self._key('', write=True) as key:
                self._ok(self.reg.RegFlushKey(key))
        _require(self.read_registry() == before, 'Registry restoration is incomplete.')


def _registry_part(value):
    _require(type(value) is str and len(value) <= 2048
             and (not value or all(p and p not in ('.', '..') and len(p) <= 255
                                  and not any(ord(c) < 32 for c in p)
                                  for p in value.split('\\'))),
             'Invalid fixed registry subtree name.')


def _validate_registry(value):
    _require(type(value) is dict and set(value) == {'present', 'keys'}
             and type(value['present']) is bool and type(value['keys']) is list
             and len(value['keys']) <= 64, 'Invalid retained registry tree.')
    paths, total, count = set(), 0, 0
    for row in value['keys']:
        _require(type(row) is dict and set(row) == {'path', 'values'}
                 and type(row['values']) is list, 'Invalid retained registry key.')
        _registry_part(row['path'])
        _require(row['path'].casefold() not in paths, 'Aliased retained registry keys.')
        paths.add(row['path'].casefold())
        names = set()
        for item in row['values']:
            _require(type(item) is dict and set(item) == {'name', 'type', 'data'}
                     and type(item['name']) is str and len(item['name']) < 32767
                     and '\0' not in item['name'] and type(item['type']) is int
                     and item['type'] in (0, 1, 2, 3, 4, 5, 7, 8, 9, 10, 11),
                     'Invalid retained registry value.')
            _require(item['name'].casefold() not in names, 'Aliased retained registry values.')
            names.add(item['name'].casefold())
            total += len(_decode(item['data'], _MAX_REGISTRY))
            count += 1
    _require(count <= 512 and total <= _MAX_REGISTRY
             and value['present'] == ('' in paths)
             and (value['present'] or not value['keys']),
             'Incomplete or oversized retained registry tree.')
    for path in paths - {''}:
        _require((path.rsplit('\\', 1)[0] if '\\' in path else '') in paths,
                 'A retained registry child lacks its parent.')


def _registry_maps(value):
    _validate_registry(value)
    return {row['path']: {item['name']: item for item in row['values']} for row in value['keys']}


def _registry_mixed(current, before, after):
    actual, a, b = map(_registry_maps, (current, before, after))
    _require(set(actual) <= set(a) | set(b), 'A foreign registry key was retained.')
    for path, values in actual.items():
        _require(set(values) <= set(a.get(path, {})) | set(b.get(path, {})),
                 'A foreign registry value was retained.')
        for name in set(a.get(path, {})) | set(b.get(path, {})):
            _require(values.get(name) in (a.get(path, {}).get(name), b.get(path, {}).get(name)),
                     'A registry value no longer matches either owned image.')
    for path in set(a) & set(b):
        _require(path in actual, 'A required owned registry key disappeared.')

@dataclass(frozen=True)
class WrapperIdentity:
    side: str
    root: Path
    root_identity: tuple[int, int]
    retained_dir: Path
    package_sha256: str
    build: int
    bundle_sha256: str
    setup_sha256: str
    transaction: str | None = None
    generation: int | None = None
    context_sha256: str | None = None
    preimage_digest: str | None = None
    preparation_digest: str | None = None


@dataclass(frozen=True)
class WrapperSnapshot:
    adapter: object = field(repr=False, compare=False)
    identity: WrapperIdentity
    _raw: bytes = field(repr=False)
    _proof: object = field(repr=False, compare=False)
    _origin: object = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class WrapperPreparation:
    adapter: object = field(repr=False, compare=False)
    identity: WrapperIdentity
    _raw: bytes = field(repr=False)
    _proof: object = field(repr=False, compare=False)


@dataclass(frozen=True)
class WrapperFinalization:
    adapter: object = field(repr=False, compare=False)
    context_sha256: str
    transaction: str
    generation: int
    preimage_digest: str
    preparation_digest: str
    setup_sha256: str
    _proof: object = field(repr=False, compare=False)


def _capability(capability, kind):
    _require(type(capability) is kind and type(capability.adapter) is WindowsManagedWrappers
             and type(capability.identity) is WrapperIdentity
             and type(capability._raw) is bytes and type(capability._proof) is tuple
             and len(capability._proof) == 4 and capability._proof[0] is _PROOF
             and capability._proof[1] is capability.adapter
             and capability._proof[2:] == (capability.identity, capability._raw),
             'Use the exact captured wrapper capability and configured owner.')
    if kind is WrapperSnapshot and capability.identity.side == 'B':
        capability.adapter._require_finalized_snapshot(capability)
    return capability.adapter._require_retained(capability)


def require_wrapper_snapshot(snapshot):
    return _capability(snapshot, WrapperSnapshot)


def require_wrapper_preparation(preparation):
    return _capability(preparation, WrapperPreparation)


def _context(adapter, context, raw, operation=None):
    from .managed_context import revalidate_wrapper_context
    view = revalidate_wrapper_context(context, hashlib.sha256(raw).hexdigest())
    _require(view.adapter is adapter, 'Protected context belongs to another wrapper adapter.')
    if operation is not None:
        _require(view.operation == operation, 'Wrong protected wrapper operation.')
    _lease_identity(view.root)  # Never create a missing managed lease at this boundary.
    _require(_root_id(view.root) == tuple(view.root_identity),
             'The owned program directory changed.')
    return view


def _fingerprint_equal(a, b):
    return a['present'] == b['present'] and (not a['present']
        or (a['size'], a['sha256']) == (b['size'], b['sha256']))


def _same_path(actual, expected):
    try:
        return (Path(actual).is_absolute()
                and os.path.normcase(str(Path(actual).resolve(strict=True)))
                == os.path.normcase(str(Path(expected).resolve(strict=True))))
    except (OSError, ValueError):
        return False


class WindowsManagedWrappers:
    """Mechanical wrapper I/O under independently authenticated context.

    The maintenance module belongs to the trusted external host, never incoming
    B during preview. The private native-I/O argument is a test boundary;
    production uses Unicode Windows COM/registry and owned child Jobs.
    """
    def __init__(self, maintenance, *, _native_io=None):
        required = ('plain', 'read', 'sha', 'write', 'marker', 'owned', 'bundle',
                    'inventory', '_owned_installation_record', '_marker_bytes')
        _require(all(callable(getattr(maintenance, name, None)) for name in required),
                 'A complete trusted host maintenance implementation is required.')
        self.maintenance = maintenance
        self.native = _WindowsIO() if _native_io is None else _native_io
        _require(all(callable(getattr(self.native, name, None)) for name in
                     ('programs_directory', 'read_link', 'read_registry', 'restore_registry')),
                 'Incomplete native wrapper boundary.')

    @staticmethod
    def _targets(root, programs):
        pairs = [('owner', root / 'owned-files.json', _METADATA, False),
                 ('marker', root / 'managed-install.ini', 8192, False)]
        pairs.extend(('maintenance-' + name, root / 'maintenance' / name,
                      None if name == 'ResonanceSetup.exe' else _METADATA, False) for name in _TOOLS)
        pairs.extend(('uninstaller-' + extension, root / ('unins000.' + extension),
                      64 * 1024**2, extension == 'msg') for extension in ('exe', 'dat', 'msg'))
        pairs.extend(('link-' + name, programs / (name + '.lnk'), 1024**2, False) for name in _LINKS)
        return pairs

    def _file(self, path, label, limit, optional, identity, cancelled):
        if not os.path.lexists(path):
            _require(optional, 'An owned wrapper is missing: ' + label)
            return dict(label=label, present=False)
        limit = identity['setup_bytes'] if limit is None else limit
        value = _raw_hash(path, limit, cancelled)
        if label == 'maintenance-ResonanceSetup.exe':
            _require(value == dict(size=identity['setup_bytes'], sha256=identity['setup_sha256']),
                     'The cached setup differs from the authenticated package.')
        return dict(label=label, present=True, **value)

    def _link_identity(self, root, programs):
        expected = ((root / 'app/ResearchLibrary.exe', root / 'app'),
                    (root / 'maintenance/ResonanceSetup.exe', root),
                    (root / 'unins000.exe', root))
        values = []
        for name, (target, working) in zip(_LINKS, expected):
            value = self.native.read_link(programs / (name + '.lnk'))
            _require(type(value) is dict and set(value) == {'target', 'working_directory', 'arguments'}
                     and all(type(v) is str and len(v) < 32768 for v in value.values())
                     and not value['arguments'] and _same_path(value['target'], target)
                     and _same_path(value['working_directory'], working),
                     'A Unicode shortcut belongs to another program or command.')
            values.append(dict(label='link-' + name, **value))
        return values

    @staticmethod
    def _registry_identity(root, registry):
        _validate_registry(registry)
        _require(registry['present'], 'The owned uninstall registration is missing.')
        values = _registry_maps(registry)['']
        def string(name):
            value = values.get(name)
            _require(value is not None and value['type'] == 1,
                     'The uninstall registration lacks its typed identity: ' + name)
            raw = _decode(value['data'], _MAX_REGISTRY)
            try:
                text = raw.decode('utf-16-le')
            except UnicodeError as error:
                raise TrustError('Invalid Unicode uninstall registration.') from error
            _require(text.endswith('\0') and '\0' not in text[:-1],
                     'The uninstall registration has an ambiguous string.')
            return text[:-1]
        _require(_same_path(string('InstallLocation').rstrip('\\/'), root),
                 'The uninstall registration names another program directory.')
        for name, expected in (('UninstallString', root / 'unins000.exe'),
                               ('ModifyPath', root / 'maintenance/ResonanceSetup.exe')):
            value = string(name)
            _require(value.startswith('"') and value.endswith('"') and '"' not in value[1:-1]
                     and _same_path(value[1:-1], expected),
                     'The uninstall registration contains another command.')
        value = values.get('NoModify')
        _require(value is not None and value['type'] == 4
                 and _decode(value['data'], 4) == b'\0\0\0\0',
                 'The owned Repair registration changed.')

    def _program(self, root, identity):
        m = self.maintenance
        m.bundle(root / 'app', identity['bundle_sha256'], allow_installed=True)
        record = m.owned(root, identity['bundle_sha256'], identity['setup_sha256'])
        _require(record['maintenance'] == {
            'ResonanceSetup.exe': identity['setup_sha256'], **identity['helpers']},
            'Managed helpers differ from the authenticated original package.')
        _require(m.inventory(root / 'app') == (record['files'], record['directories']),
                 'The installed application differs from its owned receipt.')
        return record

    def _capture(self, root, retained, identity, side, *, binding=None, origin=None, cancelled):
        root, retained = _root(root), Path(retained).absolute()
        directory(retained.parent)
        _require(not retained.is_relative_to(root) and not root.is_relative_to(retained),
                 'Wrapper retention must be outside the program directory.')
        programs = _root(self.native.programs_directory())
        _require(not retained.is_relative_to(programs) and not programs.is_relative_to(retained),
                 'Wrapper retention must be outside the Start-menu directory.')
        _require(not os.path.lexists(retained), 'Wrapper retention must be a fresh private directory.')
        root_identity, programs_identity = _root_id(root), _root_id(programs)
        self._program(root, identity)
        registry = self.native.read_registry()
        self._registry_identity(root, registry)
        links = self._link_identity(root, programs)
        retained.mkdir(mode=0o700)
        directory(retained)
        records = []
        for index, (label, path, limit, optional) in enumerate(self._targets(root, programs)):
            _cancel(cancelled)
            record = self._file(path, label, limit, optional, identity, cancelled)
            if record['present']:
                record['retained'] = f'{index:02d}.bin'
                _copy_exact(path, retained / record['retained'], record, cancelled)
            records.append(record)
        _require(root_identity == _root_id(root) and programs_identity == _root_id(programs)
                 and registry == self.native.read_registry()
                 and links == self._link_identity(root, programs),
                 'Owned wrappers changed during capture.')
        for record, (_, path, limit, optional) in zip(records, self._targets(root, programs)):
            _require(_fingerprint_equal(record, self._file(
                path, record['label'], limit, optional, identity, cancelled)),
                'A wrapper changed while retaining its exact bytes.')
        raw = json_bytes(dict(schema=_SCHEMA, side=side, root=str(root),
            root_identity=list(root_identity), programs=str(programs),
            programs_identity=list(programs_identity), retained_dir=str(retained),
            retained_identity=list(_root_id(retained)), identity=identity,
            files=records, links=links, registry=registry, binding=binding))
        _require(len(raw) <= _MAX_DESCRIPTOR, 'Wrapper descriptor exceeds its budget.')
        return self._mint(WrapperSnapshot, raw, origin=origin)

    def _mint(self, kind, raw, *, origin=None):
        value = self._descriptor(raw, kind)
        binding = value['binding'] or {}
        identity = value['identity']
        public = WrapperIdentity(value['side'], Path(value['root']),
            tuple(value['root_identity']), Path(value['retained_dir']),
            identity['package_sha256'], identity['build'], identity['bundle_sha256'],
            identity['setup_sha256'], binding.get('transaction'), binding.get('generation'),
            binding.get('context_sha256'), binding.get('preimage_digest'),
            binding.get('preparation_digest'))
        if kind is WrapperSnapshot:
            return kind(self, public, raw, (_PROOF, self, public, raw), origin)
        _require(origin is None, 'Preparation cannot carry a finalization owner.')
        return kind(self, public, raw, (_PROOF, self, public, raw))

    def _descriptor(self, raw, kind):
        value = json_value(raw, maximum=_MAX_DESCRIPTOR)
        keys = {'schema', 'side', 'root', 'root_identity', 'programs', 'programs_identity',
                'retained_dir', 'retained_identity', 'identity', 'files', 'binding'}
        if kind is WrapperSnapshot:
            keys |= {'links', 'registry'}
        _require(type(value) is dict and set(value) == keys and json_bytes(value) == raw
                 and value['schema'] == (_SCHEMA if kind is WrapperSnapshot else _PLAN_SCHEMA)
                 and value['side'] in (('A', 'B') if kind is WrapperSnapshot else ('B',)),
                 'Invalid canonical wrapper descriptor.')
        for name in ('root', 'programs', 'retained_dir'):
            _require(type(value[name]) is str and Path(value[name]).is_absolute(),
                     'Wrapper descriptor paths must be absolute.')
            _root(value[name])
            identity = value[name + '_identity'] if name != 'retained_dir' else value['retained_identity']
            _require(type(identity) is list and len(identity) == 2
                     and all(type(n) is int and n >= 0 for n in identity),
                     'Invalid wrapper directory identity.')
        identity = value['identity']
        _require(type(identity) is dict and set(identity) == {
            'package_sha256', 'build', 'bundle_sha256', 'setup_sha256', 'setup_bytes', 'helpers'}
            and type(identity['build']) is int and identity['build'] > 0
            and type(identity['setup_bytes']) is int and identity['setup_bytes'] > 0
            and type(identity['helpers']) is dict
            and set(identity['helpers']) == set(_TOOLS[1:]), 'Invalid wrapper package identity.')
        for digest in (identity['package_sha256'], identity['bundle_sha256'],
                       identity['setup_sha256'], *identity['helpers'].values()):
            _digest(digest)
        targets = self._targets(Path(value['root']), Path(value['programs']))
        if kind is WrapperPreparation:
            targets = targets[:7]
        _require(type(value['files']) is list and len(value['files']) == len(targets),
                 'The fixed wrapper inventory is incomplete.')
        for index, (record, (label, _, maximum, optional)) in enumerate(zip(value['files'], targets)):
            _require(type(record) is dict and record.get('label') == label
                     and type(record.get('present')) is bool, 'Invalid fixed wrapper record.')
            if record['present']:
                _require(set(record) == {'label', 'present', 'size', 'sha256', 'retained'}
                         and record['retained'] == f'{index:02d}.bin'
                         and type(record['size']) is int and 0 <= record['size']
                         <= (identity['setup_bytes'] if maximum is None else maximum),
                         'Invalid retained wrapper record.')
                _digest(record['sha256'])
                if label.startswith('maintenance-'):
                    name = label.removeprefix('maintenance-')
                    expected_hash = (identity['setup_sha256'] if name == 'ResonanceSetup.exe'
                                     else identity['helpers'][name])
                    _require(record['sha256'] == expected_hash
                             and (name != 'ResonanceSetup.exe' or record['size'] == identity['setup_bytes']),
                             'Retained maintenance identity differs from its package.')
            else:
                _require(optional and set(record) == {'label', 'present'},
                         'A mandatory wrapper is absent.')
        binding = value['binding']
        if binding is not None:
            _require(type(binding) is dict and set(binding) == {
                'transaction', 'generation', 'context_sha256', 'preimage_digest', 'preparation_digest'}
                and type(binding['transaction']) is str and len(binding['transaction']) == 32
                and all(c in '0123456789abcdef' for c in binding['transaction'])
                and type(binding['generation']) is int and binding['generation'] > 0,
                'Invalid protected wrapper transaction binding.')
            for name in ('context_sha256', 'preimage_digest'):
                _digest(binding[name])
            if binding['preparation_digest'] is not None:
                _digest(binding['preparation_digest'])
        _require((value['side'] == 'A') == (binding is None),
                 'A wrapper image lacks its correct transaction binding.')
        if kind is WrapperSnapshot:
            _validate_registry(value['registry'])
            _require(type(value['links']) is list and len(value['links']) == 3,
                     'The three Unicode shortcut observations are required.')
        return value

    def _require_retained(self, capability):
        kind = type(capability)
        value = self._descriptor(capability._raw, kind)
        _require(capability.adapter is self
                 and tuple(value['root_identity']) == _root_id(value['root'])
                 and tuple(value['programs_identity']) == _root_id(value['programs'])
                 and Path(self.native.programs_directory()) == Path(value['programs'])
                 and tuple(value['retained_identity']) == _root_id(value['retained_dir']),
                 'A wrapper owner or retained directory changed.')
        expected = {row['retained'] for row in value['files'] if row['present']}
        retained = Path(value['retained_dir'])
        _require({path.name for path in retained.iterdir()} == expected,
                 'Private wrapper retention contains missing or foreign files.')
        for row in value['files']:
            if row['present']:
                actual = _raw_hash(retained / row['retained'], row['size'], lambda: False)
                _require(actual == dict(size=row['size'], sha256=row['sha256']),
                         'Retained wrapper bytes changed.')
        return capability._raw

    def capture_wrapper_snapshot(self, admission, root, retained_dir, *, lease_owner=None,
                                 cancelled=lambda: False):
        _require(type(admission) is ManagedAdmission, 'Fresh managed admission is required.')
        fresh = revalidate_managed_admission(admission, cancelled=cancelled)
        identity = _identity(fresh.installed.setup, fresh.installed.anchor.digest)
        lease_identity = _lease_identity(root)
        with installation_lease(root, exclusive=True, owner=lease_owner):
            self.maintenance.lease_module.require_clean_bootstrap(root)
            result = self._capture(root, retained_dir, identity, 'A', cancelled=cancelled)
            revalidate_managed_admission(admission, cancelled=cancelled)
            _require(_lease_identity(root) == lease_identity, 'The managed lease file changed during capture.')
            return result

    def reopen_wrapper_snapshot(self, context, raw, retained_dir):
        view = _context(self, context, raw)
        value = self._descriptor(raw, WrapperSnapshot)
        expected = _view_identity(view.a if value['side'] == 'A' else view.b)
        _require(value['root'] == str(view.root) and value['identity'] == expected
                 and Path(value['retained_dir']) == Path(retained_dir)
                 == view.work / ('wrappers-a' if value['side'] == 'A' else 'wrappers-b'),
                 'Wrapper snapshot is outside the protected transaction.')
        result = self._mint(WrapperSnapshot, raw, origin=context if value['side'] == 'B' else None)
        require_wrapper_snapshot(result)
        return result

    def snapshot_file(self, snapshot, fixed_label):
        raw = require_wrapper_snapshot(snapshot)
        _require(snapshot.adapter is self and fixed_label in ('owner', 'marker'),
                 'Only fixed owned metadata can be read through this boundary.')
        value = self._descriptor(raw, WrapperSnapshot)
        row = next(row for row in value['files'] if row['label'] == fixed_label)
        return self.maintenance.read(snapshot.identity.retained_dir / row['retained'],
                                     _METADATA if fixed_label == 'owner' else 8192)

    def compare_wrapper_snapshot(self, snapshot, *, context=None, lease_owner=None):
        raw = require_wrapper_snapshot(snapshot)
        _require(snapshot.adapter is self, 'Wrapper snapshot belongs to another adapter.')
        if context is not None:
            view = _context(self, context, raw, 'verify')
            _require(view.root == snapshot.identity.root, 'Wrapper context belongs to another root.')
        with installation_lease(snapshot.identity.root, exclusive=True, owner=lease_owner):
            self._compare_snapshot(self._descriptor(raw, WrapperSnapshot))
        return True

    def _compare_snapshot(self, value):
        root, programs, identity = Path(value['root']), Path(value['programs']), value['identity']
        for row, (label, path, limit, optional) in zip(value['files'], self._targets(root, programs)):
            _require(_fingerprint_equal(row, self._file(path, label, limit, optional, identity, lambda: False)),
                     'A fixed wrapper no longer matches its protected snapshot.')
        _require(value['registry'] == self.native.read_registry()
                 and value['links'] == self._link_identity(root, programs),
                 'Native wrapper observations changed.')

    def plan_managed_wrappers(self, context, before, package_directory, retained_dir, *,
                              lease_owner=None, cancelled=lambda: False):
        raw = require_wrapper_snapshot(before)
        view = _context(self, context, raw, 'verify')
        _require(before.adapter is self and before.identity.side == 'A' and view.active_side == 'A'
                 and view.phase == 'payload-bootstrapped'
                 and view.preparation_digest is None and view.postimage_digest is None,
                 'A fresh protected A snapshot is required for preparation.')
        retained, incoming = Path(retained_dir).absolute(), directory(package_directory)
        _require(retained == view.work / 'preparation' and not os.path.lexists(retained)
                 and incoming.is_relative_to(view.work) and incoming != view.work,
                 'Preparation must use this private transaction workspace.')
        value = self._descriptor(raw, WrapperSnapshot)
        identity, root = _view_identity(view.b), view.root
        sources = {'maintenance-' + name: incoming / ('ResonanceSetup.exe' if name == 'ResonanceSetup.exe'
                    else 'helpers/' + name) for name in _TOOLS}
        with installation_lease(root, exclusive=True, owner=lease_owner):
            _require(self.maintenance.read(root / BOOTSTRAP_OWNER, 16384) == view.veto_bytes,
                     'The exact managed bootstrap veto is required.')
            self._compare_snapshot(value)
            m = self.maintenance
            m.bundle(root / 'app', identity['bundle_sha256'], allow_installed=True)
            planned = {'ResonanceSetup.exe': identity['setup_sha256'], **identity['helpers']}
            for name, checksum in planned.items():
                source = sources['maintenance-' + name]
                limit = identity['setup_bytes'] if name == 'ResonanceSetup.exe' else _METADATA
                actual = _raw_hash(source, limit, cancelled)
                _require(actual['sha256'] == checksum and (name != 'ResonanceSetup.exe'
                         or actual['size'] == identity['setup_bytes']),
                         'Incoming fixed maintenance bytes differ from authenticated B.')
            owner = m._owned_installation_record(root, identity['bundle_sha256'],
                                                 identity['setup_sha256'], maintenance_hashes=planned)
            marker = m._marker_bytes('complete', identity['bundle_sha256'], identity['setup_sha256'],
                                      hashlib.sha256(owner).hexdigest())
            retained.mkdir(mode=0o700)
            records = []
            for index, (label, _, limit, _) in enumerate(self._targets(root, Path(value['programs']))[:7]):
                destination = retained / f'{index:02d}.bin'
                if label in ('owner', 'marker'):
                    data = owner if label == 'owner' else marker
                    with destination.open('xb') as stream:
                        stream.write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
                    record = dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())
                else:
                    source = sources[label]
                    record = _raw_hash(source, identity['setup_bytes'] if limit is None else limit, cancelled)
                    _copy_exact(source, destination, record, cancelled)
                records.append(dict(label=label, present=True, retained=f'{index:02d}.bin', **record))
            binding = dict(transaction=view.transaction, generation=view.generation,
                           context_sha256=view.context_sha256, preimage_digest=view.preimage_digest,
                           preparation_digest=None)
            result_raw = json_bytes(dict(schema=_PLAN_SCHEMA, side='B', root=str(root),
                root_identity=list(view.root_identity), programs=value['programs'],
                programs_identity=value['programs_identity'], retained_dir=str(retained),
                retained_identity=list(_root_id(retained)), identity=identity, files=records, binding=binding))
            _context(self, context, raw, 'verify')
            self._compare_snapshot(value)
            return self._mint(WrapperPreparation, result_raw)

    def reopen_wrapper_preparation(self, context, raw, retained_dir):
        view = _context(self, context, raw)
        value = self._descriptor(raw, WrapperPreparation)
        _require(value['root'] == str(view.root) and value['identity'] == _view_identity(view.b)
                 and Path(value['retained_dir']) == Path(retained_dir) == view.work / 'preparation',
                 'Wrapper preparation is outside the protected transaction.')
        result = self._mint(WrapperPreparation, raw)
        require_wrapper_preparation(result)
        return result

    def _guard(self, context, raw, operation):
        view = _context(self, context, raw, operation)
        value = json_value(raw, maximum=_MAX_DESCRIPTOR)
        _require(tuple(value['programs_identity']) == _root_id(value['programs']),
                 'The owned Start-menu directory changed.')
        _require(self.maintenance.read(view.root / BOOTSTRAP_OWNER, 16384) == view.veto_bytes,
                 'The exact managed bootstrap veto changed.')
        return view

    def _mixed_files(self, a, b, cancelled):
        root, programs = Path(a['root']), Path(a['programs'])
        proposed = {row['label']: row for row in b['files']}
        for old, (label, path, limit, optional) in zip(a['files'], self._targets(root, programs)):
            new = proposed.get(label, old)
            maximum = max(old.get('size', 0), new.get('size', 0))
            if not os.path.lexists(path):
                actual = dict(label=label, present=False)
            else:
                actual = dict(label=label, present=True, **_raw_hash(path, maximum, cancelled))
            _require(_fingerprint_equal(actual, old) or _fingerprint_equal(actual, new),
                     'A fixed wrapper contains foreign bytes: ' + label)

    def _replace(self, path, before, after, retained, guard, cancelled):
        guard()
        if os.path.lexists(path):
            actual = dict(present=True, **_raw_hash(path, max(before.get('size', 0),
                                after.get('size', 0)), cancelled))
        else:
            actual = dict(present=False)
        _require(_fingerprint_equal(actual, before) or _fingerprint_equal(actual, after),
                 'A fixed wrapper acquired a foreign owner before writing.')
        if _fingerprint_equal(actual, after):
            return
        if not after['present']:
            guard()
            _require(_fingerprint_equal(actual, dict(present=True,
                **_raw_hash(path, before['size'], cancelled))), 'Wrapper changed before removal.')
            path.unlink()
            return
        temporary = path.parent / ('.managed-wrapper-' + uuid.uuid4().hex)
        _copy_exact(retained / after['retained'], temporary, after, cancelled)
        staged = file_info(temporary)
        try:
            guard()
            current = (dict(present=True, **_raw_hash(path, max(before.get('size', 0),
                         after['size']), cancelled)) if os.path.lexists(path) else dict(present=False))
            _require(_fingerprint_equal(current, actual), 'Wrapper changed before atomic replacement.')
            os.replace(temporary, path)
            _require(_raw_hash(path, after['size'], cancelled)
                     == dict(size=after['size'], sha256=after['sha256']), 'Wrapper replacement is incomplete.')
        finally:
            if os.path.lexists(temporary):
                current = file_info(temporary)
                _require((current.st_dev, current.st_ino) == (staged.st_dev, staged.st_ino),
                         'Private wrapper staging acquired another owner.')
                temporary.unlink()

    def prepare_managed_wrappers(self, context, preparation, before, *,
                                 lease_owner=None, cancelled=lambda: False):
        plan_raw, before_raw = require_wrapper_preparation(preparation), require_wrapper_snapshot(before)
        _require(preparation.adapter is self and before.adapter is self, 'Another wrapper adapter owns this plan.')
        view = self._guard(context, plan_raw, 'prepare')
        a, b = self._descriptor(before_raw, WrapperSnapshot), self._descriptor(plan_raw, WrapperPreparation)
        _require(view.preimage_digest == hashlib.sha256(before_raw).hexdigest()
                 and view.preparation_digest == hashlib.sha256(plan_raw).hexdigest()
                 and b['identity'] == _view_identity(view.b), 'Protected preparation identities differ.')
        with installation_lease(view.root, exclusive=True, owner=lease_owner):
            self._mixed_files(a, b, cancelled)
            _require(self.native.read_registry() == a['registry']
                     and self._link_identity(view.root, Path(a['programs'])) == a['links'],
                     'Unchanged native A wrappers are required before fixed preparation.')
            targets = {label: path for label, path, _, _ in self._targets(view.root, Path(a['programs']))}
            old = {row['label']: row for row in a['files']}
            order = b['files'][2:] + b['files'][:2]
            for row in order:
                self._replace(targets[row['label']], old[row['label']], row,
                              preparation.identity.retained_dir,
                              lambda: self._guard(context, plan_raw, 'prepare'), cancelled)
            self._program(view.root, _view_identity(view.b))
            self._guard(context, plan_raw, 'prepare')
        return True

    def restore_wrappers(self, context, before, after, *, lease_owner=None,
                         cancelled=lambda: False):
        before_raw = require_wrapper_snapshot(before)
        after_raw = (require_wrapper_preparation(after) if type(after) is WrapperPreparation
                     else require_wrapper_snapshot(after))
        _require(before.adapter is self and after.adapter is self and before.identity.side == 'A',
                 'Wrapper restoration requires this adapter and its original A snapshot.')
        view = self._guard(context, before_raw, 'restore')
        _context(self, context, after_raw, 'restore')
        a = self._descriptor(before_raw, WrapperSnapshot)
        b = self._descriptor(after_raw, type(after))
        _require(view.active_side == 'A' and view.preimage_digest == hashlib.sha256(before_raw).hexdigest()
                 and a['identity'] == _view_identity(view.a) and b['identity'] == _view_identity(view.b),
                 'The protected active side cannot authorize this restoration.')
        with installation_lease(view.root, exclusive=True, owner=lease_owner):
            self._mixed_files(a, b, cancelled)
            after_registry = b['registry'] if type(after) is WrapperSnapshot else a['registry']
            _registry_mixed(self.native.read_registry(), a['registry'], after_registry)
            proposed = {row['label']: row for row in b['files']}
            targets = {label: path for label, path, _, _ in self._targets(view.root, Path(a['programs']))}
            for row in a['files'][2:] + a['files'][:2]:
                self._replace(targets[row['label']], proposed.get(row['label'], row), row,
                              before.identity.retained_dir,
                              lambda: self._guard(context, before_raw, 'restore'), cancelled)
            self.native.restore_registry(a['registry'], after_registry,
                                         lambda: self._guard(context, before_raw, 'restore'))
            self._compare_snapshot(a)
            self._guard(context, before_raw, 'restore')
        return True

    def _require_finalized_snapshot(self, snapshot):
        origin = snapshot._origin
        if type(origin) is WrapperFinalization:
            expected = (_PROOF, self, origin.context_sha256, origin.transaction, origin.generation,
                        origin.preimage_digest, origin.preparation_digest, origin.setup_sha256)
            _require(origin.adapter is self and origin._proof == expected
                     and snapshot.identity.transaction == origin.transaction
                     and snapshot.identity.generation == origin.generation
                     and snapshot.identity.context_sha256 == origin.context_sha256
                     and snapshot.identity.preimage_digest == origin.preimage_digest
                     and snapshot.identity.preparation_digest == origin.preparation_digest
                     and snapshot.identity.setup_sha256 == origin.setup_sha256,
                     'B wrapper capture lacks its actual owned finalization.')
        else:
            view = _context(self, origin, snapshot._raw)
            _require(view.postimage_digest == hashlib.sha256(snapshot._raw).hexdigest(),
                     'Reopened B wrappers lack an independently protected postimage.')

    def finalize_wrappers(self, context, preparation, before, setup_path, *,
                          cancelled=lambda: False):
        from .installation import ActivationCleanupError
        plan_raw, before_raw = require_wrapper_preparation(preparation), require_wrapper_snapshot(before)
        _require(preparation.adapter is self and before.adapter is self,
                 'Finalization belongs to another wrapper adapter.')
        view = self._guard(context, plan_raw, 'finalize')
        _require(view.phase == 'finalization-started' and view.active_side == 'A'
                 and view.preimage_digest == hashlib.sha256(before_raw).hexdigest()
                 and view.preparation_digest == hashlib.sha256(plan_raw).hexdigest()
                 and view.postimage_digest is None,
                 'An exact protected native-finalization epoch is required.')
        a, b = self._descriptor(before_raw, WrapperSnapshot), self._descriptor(plan_raw, WrapperPreparation)
        setup = Path(setup_path).absolute()
        _require(setup.is_relative_to(view.work) and setup.name == 'ResonanceSetup.exe'
                 and not setup.is_relative_to(view.root),
                 'Run only the privately retained, authenticated B setup.')
        expected_setup = dict(size=view.b.setup_bytes, sha256=view.b.setup_sha256)
        _require(_raw_hash(setup, expected_setup['size'], cancelled) == expected_setup,
                 'Private B setup differs from the protected package.')
        # The host releases its lease only after publishing the durable veto.
        # Inno owns the same lease during its fixed wrapper operation.
        with installation_lease(view.root, exclusive=True):
            self._guard(context, plan_raw, 'finalize')
            self._mixed_files(a, b, cancelled)
            planned = {row['label']: row for row in b['files']}
            for label, path, _, _ in self._targets(view.root, Path(a['programs']))[:7]:
                row = planned[label]
                _require(_raw_hash(path, row['size'], cancelled)
                         == dict(size=row['size'], sha256=row['sha256']),
                         'B maintenance preparation is incomplete.')
            _require(self.native.read_registry() == a['registry']
                     and self._link_identity(view.root, Path(a['programs'])) == a['links'],
                     'Native A wrappers changed before finalization.')
            self._program(view.root, _view_identity(view.b))
        _require(os.name == 'nt' and type(self.native) is _WindowsIO,
                 'Actual managed finalization requires the native Windows adapter.')
        command = [str(setup), '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-',
                   '/MANAGEDFINALIZE=1', '/DIR=' + str(view.root),
                   '/LOG=' + str(view.work / 'wrapper-inno-finalization.log')]
        # Hold the exact PE against write/delete while Windows opens and runs it.
        with _held_setup(setup, expected_setup):
            try:
                _run_finalizer(command, view.work, cancelled)
            except BaseException:
                # The protected finalization-started epoch remains even if the
                # local process knew that cleanup completed. Fresh recovery must
                # never infer unknown native output ownership from a free lease.
                raise
        self._guard(context, plan_raw, 'finalize')
        result = WrapperFinalization(self, view.context_sha256, view.transaction,
            view.generation, view.preimage_digest, view.preparation_digest, view.b.setup_sha256,
            (_PROOF, self, view.context_sha256, view.transaction, view.generation,
             view.preimage_digest, view.preparation_digest, view.b.setup_sha256))
        binding = dict(transaction=view.transaction, generation=view.generation,
                       context_sha256=view.context_sha256, preimage_digest=view.preimage_digest,
                       preparation_digest=view.preparation_digest)
        with installation_lease(view.root, exclusive=True):
            self._guard(context, plan_raw, 'finalize')
            _require(Path(self.native.programs_directory()) == Path(a['programs'])
                     and _root_id(a['programs']) == tuple(a['programs_identity']),
                     'The native Start-menu directory acquired another owner.')
            after = self._capture(view.root, view.work / 'wrappers-b', _view_identity(view.b),
                                  'B', binding=binding, origin=result, cancelled=cancelled)
            self._guard(context, plan_raw, 'finalize')
            require_wrapper_snapshot(after)
        return result, after


@contextmanager
def _held_setup(path, expected):
    if os.name != 'nt':
        raise RuntimeError('A native setup image can only be held on Windows.')
    import msvcrt
    from ctypes import wintypes as W
    kernel = C.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = (W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p,
                                   W.DWORD, W.DWORD, W.HANDLE)
    kernel.CreateFileW.restype = W.HANDLE
    kernel.CloseHandle.argtypes, kernel.CloseHandle.restype = (W.HANDLE,), W.BOOL
    before = file_info(path)
    handle = kernel.CreateFileW(str(path), 0x80000000, 1, None, 3, 0x00200080, None)
    if handle == C.c_void_p(-1).value:
        raise C.WinError(C.get_last_error())
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        kernel.CloseHandle(handle)
        raise
    with os.fdopen(descriptor, 'rb') as stream:
        _require(_stamp(os.fstat(stream.fileno())) == _stamp(before)
                 and _raw_hash(path, expected['size'], lambda: False) == expected,
                 'The held native setup differs from the authenticated image.')
        yield
        _require(_stamp(os.fstat(stream.fileno())) == _stamp(before)
                 and _stamp(file_info(path)) == _stamp(before),
                 'The native setup identity changed while held.')


class _JobAccounting(C.Structure):
    _fields_ = [(name, C.c_int64) for name in ('user_time', 'kernel_time', 'period_user', 'period_kernel')] + [
        (name, C.c_uint32) for name in ('faults', 'total', 'active', 'terminated')]


def _active_job_members(child):
    kernel = C.WinDLL('kernel32', use_last_error=True)
    kernel.QueryInformationJobObject.argtypes = (C.c_void_p, C.c_int, C.c_void_p,
                                                 C.c_uint32, C.c_void_p)
    kernel.QueryInformationJobObject.restype = C.c_int
    value = _JobAccounting()
    _require(child._carr_job.handle is not None, 'Native finalization lost its owned Job.')
    if not kernel.QueryInformationJobObject(child._carr_job.handle, 1, C.byref(value),
                                             C.sizeof(value), None):
        raise C.WinError(C.get_last_error())
    _require(value.active <= 256, 'Native finalization exceeded its owned process bound.')
    return value.active


def _run_finalizer(command, work, cancelled):
    """Wait for every actual owned descendant; a PID is never cleanup authority."""
    from ..audio.windows_process import WindowsJobProcess
    from .installation import ActivationCleanupError
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith(('PYTHON', 'PIP_'))}
    environment.update(PIP_NO_INDEX='1', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                       DO_NOT_TRACK='1')
    _cancel(cancelled)
    try:
        child = WindowsJobProcess(command, cwd=work, env=environment,
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
    except BaseException as error:
        raise ActivationCleanupError(
            'Native wrapper launch cleanup is unconfirmed; retain the protected veto and backups.') from error
    try:
        deadline = time.monotonic() + 900
        while True:
            _cancel(cancelled)
            _require(time.monotonic() < deadline, 'Native wrapper finalization exceeded its bound.')
            try:
                result = child.wait(timeout=min(.1, max(.001, deadline - time.monotonic())))
                break
            except subprocess.TimeoutExpired:
                pass
        while _active_job_members(child):
            _cancel(cancelled)
            _require(time.monotonic() < deadline, 'Native wrapper descendants exceeded their bound.')
            time.sleep(.05)
        _require(result == 0, 'The exact B wrapper setup did not complete.')
    finally:
        cleanup_error = None
        try:
            child._carr_job.stop_and_wait(int(child._handle))
        except BaseException as error:
            cleanup_error = error
        finally:
            try:
                child._carr_job.close()
            except BaseException as error:
                if cleanup_error is None:
                    cleanup_error = error
            finally:
                try:
                    if child.poll() is None:
                        child.kill()
                    child.wait(timeout=5)
                except BaseException as error:
                    if cleanup_error is None:
                        cleanup_error = error
                finally:
                    try:
                        child._handle.Close()
                    except BaseException as error:
                        if cleanup_error is None:
                            cleanup_error = error
        if cleanup_error is not None:
            raise ActivationCleanupError(
                'Native wrapper cleanup is unconfirmed; retain the protected veto and backups.') from cleanup_error
