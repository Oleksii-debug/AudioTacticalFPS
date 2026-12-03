"""Run preserved dev4 with one explicit Windows DLL-directory compatibility fix.

All supplied files remain unchanged. The generated manifest selects this added
companion; it executes the hash-bound original worker after replacing only the
original bootstrap's reset function in this private child process.
"""
from __future__ import annotations
import hashlib
import os
from pathlib import Path
import runpy
import stat
import sys
import types

EXECUTION_MODE = "ORIGINAL_DEV4_WITH_DLL_DIRECTORY_COMPANION"
ORIGINAL_SOURCES = {
    "nvda_worker.py": {"bytes": 20606,
        "sha256": "69462fb7ac8b35fb2f20f77de6b2efa7a11390d710dafb4e9bc99fb7148ab935"},
    "windows_runtime.py": {"bytes": 1474,
        "sha256": "d9bb4282c8a19a9e81ebe9c877fac3365572a39c1629d78c83f1b7a0483d8752"},
}


def reset_inherited_dll_directory():
    """Restore the child's default search and inspect the actual returned text."""
    if os.name != "nt":
        return {"status": "not-windows", "reset_to_default": False}
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    get_directory = kernel.GetDllDirectoryW
    get_directory.argtypes = [wintypes.DWORD, wintypes.LPWSTR]
    get_directory.restype = wintypes.DWORD
    set_directory = kernel.SetDllDirectoryW
    set_directory.argtypes = [wintypes.LPCWSTR]
    set_directory.restype = wintypes.BOOL

    def directory_present():
        ctypes.set_last_error(0)
        required = get_directory(0, None)
        error = ctypes.get_last_error()
        if not required and error:
            raise ctypes.WinError(error)
        if required > 32768:
            raise OSError("Private worker DLL directory exceeds the Windows path bound")
        buffer = ctypes.create_unicode_buffer(max(1, required))
        ctypes.set_last_error(0)
        written = get_directory(len(buffer), buffer)
        error = ctypes.get_last_error()
        if not written and error:
            raise ctypes.WinError(error)
        if written >= len(buffer):
            raise OSError("Private worker DLL directory changed during verification")
        # A capacity of one can represent only the terminating NUL, not a path.
        return bool(buffer.value)

    before = directory_present()
    ctypes.set_last_error(0)
    if not set_directory(None):
        raise ctypes.WinError(ctypes.get_last_error())
    if directory_present():
        raise OSError("Private worker DLL directory was not reset")
    return {"status": "reset", "reset_to_default": True,
            "inherited_directory_present": before, "directory_present_after_reset": False,
            "verification": "GetDllDirectoryW_buffer_value"}


def checked_original(path, pin):
    """Read only an ordinary exact original source file before executing it."""
    path = Path(path)
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & 0x400
            or info.st_size != pin["bytes"]):
        raise ValueError("The original dev4 bootstrap source identity differs")
    raw = path.read_bytes()
    if len(raw) != pin["bytes"] or hashlib.sha256(raw).hexdigest() != pin["sha256"]:
        raise ValueError("The original dev4 bootstrap source identity differs")
    return raw


def run_original(folder):
    """Preserve the original worker argv, imports and private JSONL protocol."""
    folder = Path(folder).resolve(strict=True)
    raw = {name: checked_original(folder / name, pin)
           for name, pin in ORIGINAL_SOURCES.items()}
    if "windows_runtime" in sys.modules:
        raise ValueError("The original dev4 bootstrap module was already loaded")
    bootstrap = folder / "windows_runtime.py"
    worker = folder / "nvda_worker.py"
    module = types.ModuleType("windows_runtime")
    module.__file__ = str(bootstrap)
    module.__package__ = ""
    exec(compile(raw["windows_runtime.py"], str(bootstrap), "exec", dont_inherit=True),
         module.__dict__)
    original_reset = module.reset_inherited_dll_directory
    module.reset_inherited_dll_directory = reset_inherited_dll_directory
    original_argv = sys.argv
    sys.modules["windows_runtime"] = module
    sys.argv = [str(worker), *original_argv[1:]]
    try:
        # Verify the worker again immediately before the original runpy route.
        checked_original(worker, ORIGINAL_SOURCES["nvda_worker.py"])
        return runpy.run_path(str(worker), run_name="__main__")
    finally:
        sys.argv = original_argv
        module.reset_inherited_dll_directory = original_reset
        if sys.modules.get("windows_runtime") is module:
            del sys.modules["windows_runtime"]


if __name__ == "__main__":
    run_original(Path(__file__).resolve(strict=True).parent)
