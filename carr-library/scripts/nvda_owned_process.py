"""Pinned first-party process-family support for the separate NVDA probe.

Only the four reviewed stdlib-only source modules are loaded. The native caller
retains these exact source files through whole-family settlement. No application
package, environment sys.path entry, supplied owner class or PID is adopted.
"""
from __future__ import annotations

from hashlib import sha1, sha256
import importlib.util
import os
from pathlib import Path
import stat
import sys
import threading
from types import ModuleType, SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    ("audio.capture_types", "src/carr_library/audio/capture_types.py",
     "a94b63e644f800b80b0cb507d52377c8416052bb"),
    ("audio.cleanup", "src/carr_library/audio/cleanup.py",
     "f73a023a1078cce32138bfe0d8ba88076f40da4c"),
    ("audio.windows_job", "src/carr_library/audio/windows_job.py",
     "64953a31f6949c9f85ff5a2c6426f6126715e473"),
    ("audio.capture_process", "src/carr_library/audio/capture_process.py",
     "ab51ef39e38ef55577d4c631ef22f66b0cff67f8"),
)
_LOCK = threading.RLock()
_SUPPORT = None


def require(value, message):
    if not value:
        raise ValueError(message)


def _sources():
    values = {}
    for name, relative, expected in SOURCES:
        path = ROOT / relative
        before = path.lstat()
        require(not path.is_symlink() and stat.S_ISREG(before.st_mode)
                and 0 < before.st_size <= 256 * 1024,
                "An exact owned-process source is absent, indirect or oversized.")
        stream, first = path.open("rb"), None
        try:
            raw = stream.read(256 * 1024 + 1)
            opened = os.fstat(stream.fileno())
        except BaseException as error:
            first = error
            raise
        finally:
            try:
                stream.close()
            except BaseException as later:
                if first is None:
                    raise
                try:
                    first.add_note("Owned-process source close also failed: " + repr(later))
                except BaseException:
                    pass
        after = path.lstat()
        identity = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
        require(identity(before) == identity(opened) == identity(after)
                and len(raw) == before.st_size,
                "An owned-process source changed during admission.")
        observed = sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
        require(observed == expected, "The owned-process source is not the literal reviewed blob.")
        values[name] = dict(path=path, raw=raw, record=dict(
            path=relative, bytes=len(raw), sha256=sha256(raw).hexdigest(), git_blob_sha1=observed))
    return values


def support():
    """Return one exact private module graph; never import ambient carr_library."""
    global _SUPPORT
    with _LOCK:
        values = _sources()
        prefix = "_res02_nvda_owned_" + sha256(str(ROOT).encode("utf-8")).hexdigest()[:20]
        if _SUPPORT is not None:
            require(_SUPPORT.prefix == prefix
                    and all(sys.modules.get(name) is value for name, value in _SUPPORT.modules.items())
                    and _SUPPORT.records == [values[name]["record"] for name, _, _ in SOURCES],
                    "The previously admitted owned-process graph changed.")
            return _SUPPORT
        names = (prefix, prefix + ".audio", *(prefix + "." + name for name, _, _ in SOURCES))
        require(not any(name in sys.modules for name in names),
                "The private owned-process module namespace is already occupied.")
        modules = {}
        try:
            for name in names[:2]:
                module = ModuleType(name)
                module.__package__, module.__path__ = name, []
                module.__spec__ = importlib.util.spec_from_loader(name, loader=None, is_package=True)
                modules[name] = sys.modules[name] = module
            for name, _, _ in SOURCES:
                full = prefix + "." + name
                row = values[name]
                spec = importlib.util.spec_from_file_location(full, row["path"])
                require(spec is not None and spec.loader is not None,
                        "The exact owned-process module cannot be identified.")
                module = importlib.util.module_from_spec(spec)
                modules[full] = sys.modules[full] = module
                # Execute the already authenticated bytes, without a second path read.
                exec(compile(row["raw"], str(row["path"]), "exec", dont_inherit=True), module.__dict__)
            _SUPPORT = SimpleNamespace(
                prefix=prefix, modules=modules,
                values=modules[prefix + ".audio.capture_types"],
                cleanup=modules[prefix + ".audio.cleanup"],
                jobs=modules[prefix + ".audio.windows_job"],
                process=modules[prefix + ".audio.capture_process"],
                records=[values[name]["record"] for name, _, _ in SOURCES])
            return _SUPPORT
        except BaseException:
            for name, module in reversed(tuple(modules.items())):
                if sys.modules.get(name) is module:
                    del sys.modules[name]
            raise
