"""Observe DLL origins in an already-running, owned Windows translator.

This is qualification evidence, not an alternative loader. The product worker
must activate its reviewed native runtime before CTranslate2 imports. No DLL is
loaded by this observer, and an ambient DLL with identical bytes is insufficient.
"""
from __future__ import annotations

import ctypes
import hashlib
import os
from pathlib import Path
import sys


def _module_paths(pid):
    """Read a bounded module snapshot through the documented Windows PSAPI."""
    from ctypes import wintypes

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    psapi = ctypes.WinDLL('psapi', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    psapi.EnumProcessModulesEx.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE), wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), wintypes.DWORD,
    ]
    psapi.EnumProcessModulesEx.restype = wintypes.BOOL
    psapi.GetModuleFileNameExW.argtypes = [
        wintypes.HANDLE, wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD,
    ]
    psapi.GetModuleFileNameExW.restype = wintypes.DWORD
    # PROCESS_QUERY_INFORMATION | PROCESS_VM_READ. Never request write access.
    handle = kernel.OpenProcess(0x0400 | 0x0010, False, pid)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        modules = (wintypes.HMODULE * 4096)()
        needed = wintypes.DWORD()
        if not psapi.EnumProcessModulesEx(
                handle, modules, ctypes.sizeof(modules), ctypes.byref(needed), 0x03):
            raise ctypes.WinError(ctypes.get_last_error())
        width = ctypes.sizeof(wintypes.HMODULE)
        if not 0 < needed.value <= ctypes.sizeof(modules) or needed.value % width:
            raise RuntimeError('The Windows module snapshot is incomplete or oversized.')
        paths = []
        for module in modules[:needed.value // width]:
            buffer = ctypes.create_unicode_buffer(32768)
            length = psapi.GetModuleFileNameExW(handle, module, buffer, len(buffer))
            if not 0 < length < len(buffer) - 1:
                raise RuntimeError('A Windows module path could not be read completely.')
            paths.append(Path(buffer.value))
        return paths
    finally:
        if not kernel.CloseHandle(handle):
            raise ctypes.WinError(ctypes.get_last_error())


def _verify_origins(paths, bundle_root, dlls, host_dlls):
    """Validate the observed paths, never substitute expected paths for them."""
    expected = {name: (bundle_root / 'native-runtime' / 'bin' / name, size, digest)
                for name, (size, digest) in dlls.items()}
    expected.update({name: (bundle_root / 'runtime' / name, None, digest)
                     for name, digest in host_dlls.items()})
    observed = {name: [] for name in expected}
    for path in paths:
        name = path.name.casefold()
        if name in observed:
            observed[name].append(path)
    records = {}
    for name, (wanted, size, digest) in expected.items():
        found = observed[name]
        # CTranslate2 4.9.1 imports MSVCP140, VCRUNTIME140 and VCRUNTIME140_1.
        # It does not import MSVCP140_1; do not manufacture a load for evidence.
        if not found and name == 'msvcp140_1.dll':
            records[name] = {'status': 'NOT_LOADED', 'expected_path': str(wanted),
                             'expected_sha256': digest}
            continue
        if len(found) != 1:
            raise RuntimeError('A required DLL is missing or ambiguous: ' + name)
        actual = found[0]
        if (not actual.is_absolute()
                or os.path.normcase(str(actual.resolve(strict=True)))
                != os.path.normcase(str(wanted.resolve(strict=True)))):
            raise RuntimeError('The owned worker loaded an ambient DLL: ' + name)
        actual_size = actual.stat().st_size
        if not 0 < actual_size <= 4 * 1024 * 1024 or (size is not None and actual_size != size):
            raise RuntimeError('A loaded DLL has an unexpected size: ' + name)
        raw = actual.read_bytes()
        actual_digest = hashlib.sha256(raw).hexdigest()
        if len(raw) != actual_size or actual_digest != digest:
            raise RuntimeError('A loaded DLL differs from the reviewed bytes: ' + name)
        records[name] = {'status': 'PRIVATE_PATH_AND_SHA256_PASS', 'path': str(actual),
                         'expected_path': str(wanted), 'bytes': actual_size,
                         'sha256': actual_digest}
    return records


def observe_windows_worker_modules(process, bundle_root, *, phase):
    """Inspect only the caller's live owned process after nonce-bound health."""
    from carr_library.native_runtime import DLLS, HOST_DLLS, verify_native_runtime

    if sys.platform != 'win32' or ctypes.sizeof(ctypes.c_void_p) != 8:
        raise RuntimeError('Actual Windows x64 is required for DLL-origin evidence.')
    if (process is None or type(process.pid) is not int or process.pid <= 0
            or process.poll() is not None):
        raise RuntimeError('DLL-origin evidence requires the live owned worker.')
    root = Path(bundle_root)
    if not root.is_absolute() or '..' in root.parts:
        raise ValueError('DLL-origin evidence requires the explicit absolute runtime fixture.')
    before = verify_native_runtime(root / 'native-runtime')
    records = _verify_origins(_module_paths(process.pid), root, DLLS, HOST_DLLS)
    after = verify_native_runtime(root / 'native-runtime')
    if before != after or process.poll() is not None:
        raise RuntimeError('The owned worker or reviewed supplement changed during observation.')
    return {'schema': 'res09-windows-worker-modules/1', 'status': 'PASS',
            'phase': phase, 'pid': process.pid,
            'observer': 'EnumProcessModulesEx/GetModuleFileNameExW',
            'native_manifest_sha256': before['manifest_sha256'],
            'native_source_lock_sha256': before['source_lock_sha256'],
            'modules': records}
