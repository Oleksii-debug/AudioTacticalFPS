"""Admit an external companion's Python against the running installation.

The caller supplies an independently qualified whole-manifest SHA256, never a
hash learned from the selected directory or a remembered locator alone. This
module does not load a controller, start a process, or approve a model. The
existing model-specific owner must still verify its complete payload.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from hashlib import sha256
import re

from . import installed_setup, native_runtime
from .audio.jobs import checked_directory, file_identity, verified_reader
from .audio.model_manifest import _complete_inventory, _read_json_snapshot, _relative
from .installation_lease import application_lease, plain
from .native_checks import _manifest


PYTHON_ARCHIVE_SHA256 = "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f"
PYTHON_TARGET = "cpython-3.11.18-windows-x86_64-none"
SCHEMAS = {"planner": "resonance-qwen-companion/2", "translation": "resonance-madlad-companion/1",
           "voice-cpu": "resonance-omnivoice-cpu-companion/1",
           "translation-hymt": "resonance-hymt3-companion/1"}
CONTROLLERS = {"planner": "qwen_companion.py", "translation": "madlad_companion.py",
               "translation-hymt": "hymt_companion.py"}
DIRECT_BOOTSTRAPS = {"voice-cpu": ("binding/unified_model.py",)}
MAX_FILES = 40960
MAX_MANIFEST = 16 * 1024**2
MAX_RUNTIME_BYTES = 2 * 1024**3
_PACKAGE_PREFIXES = ("Lib/site-packages/", "Scripts/")


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError("Companion interpreter verification cancelled.")


def _files(value):
    if type(value) is not dict or not 1 <= len(value) <= MAX_FILES:
        raise ValueError("A bounded complete companion inventory is required.")
    seen = set()
    for name, checksum in value.items():
        _relative(name)
        if (name.casefold() in seen or type(checksum) is not str
                or re.fullmatch(r"[0-9a-f]{64}", checksum) is None):
            raise ValueError("Companion paths and SHA256 values must be unique and exact.")
        seen.add(name.casefold())
    return value


def _runtime(files):
    return {name[len("runtime/"):]: checksum for name, checksum in files.items()
            if name.startswith("runtime/")}


def _is_package(kind, name):
    return kind in ("translation", "voice-cpu") and name.startswith(_PACKAGE_PREFIXES)


def _hold_bytes(held, path, expected, remaining, cancelled):
    """Hash actual held readers; retain Windows no-write/no-rename sharing."""
    _cancel(cancelled)
    info = plain(path)
    if not 0 <= info.st_size <= remaining:
        raise ValueError("The companion interpreter exceeds its byte allowance.")
    stream = held.enter_context(verified_reader(path, expected_identity=file_identity(info)))
    digest, count = sha256(), 0
    while True:
        _cancel(cancelled)
        block = stream.read(min(1024**2, info.st_size - count + 1))
        if not block:
            break
        count += len(block)
        if count > info.st_size:
            raise ValueError("A companion interpreter file grew during verification.")
        digest.update(block)
    if count != info.st_size or digest.hexdigest() != expected:
        raise ValueError("An interpreter file differs from its admitted inventory: " + path.name)
    _cancel(cancelled)
    return count


def _held_json(held, path, maximum):
    plain(path)
    held.enter_context(verified_reader(path))
    return _read_json_snapshot(path, max_bytes=maximum)


@contextmanager
def admitted_companion_host(kind, root, *, expected_manifest_sha256, cancelled=lambda: False):
    """Hold the installed lease and admitted runtime bytes through child startup.

    Enter and leave on the same background worker. The caller must keep this
    context until its owned controller acknowledges readiness or stops. The
    returned report is descriptive, not reusable execution authority.
    """
    if type(kind) is not str or kind not in SCHEMAS:
        raise ValueError("Choose a reviewed local companion kind.")
    if (type(expected_manifest_sha256) is not str
            or re.fullmatch(r"[0-9a-f]{64}", expected_manifest_sha256) is None):
        raise ValueError("An independently qualified companion manifest SHA256 is required.")
    _cancel(cancelled)
    installation, environment = installed_setup._running_installation()
    root = checked_directory(root)
    if root.is_relative_to(installation) or installation.is_relative_to(root):
        raise ValueError("A companion must be separate from the running installation.")
    with application_lease(prefix=environment), ExitStack() as held:
        host_manifest_path = installation / "bundle-manifest.json"
        _, host_manifest_sha = _held_json(held, host_manifest_path, 8 * 1024**2)
        installed = _manifest(installation)
        if installed["bundled_python"] is not True:
            raise ValueError("The running installation does not contain the reviewed Python host.")
        provenance_path = installation / "python-provenance.json"
        provenance, provenance_sha = _held_json(held, provenance_path, 65536)
        if (installed["files"].get("python-provenance.json") != provenance_sha
                or type(provenance) is not dict or provenance.get("target") != PYTHON_TARGET
                or type(provenance.get("download")) is not dict
                or provenance["download"].get("sha256") != PYTHON_ARCHIVE_SHA256):
            raise ValueError("The installed Python provenance differs from the reviewed original archive.")
        manifest_path = root / "companion-manifest.json"
        manifest, checksum = _held_json(held, manifest_path, MAX_MANIFEST)
        if checksum != expected_manifest_sha256:
            raise ValueError("The companion differs from its independently qualified manifest.")
        if type(manifest) is not dict or manifest.get("schema") != SCHEMAS[kind]:
            raise ValueError("The companion manifest belongs to another owner profile.")
        companion_files = _files(manifest.get("files"))
        original, selected = _runtime(installed["files"]), _runtime(companion_files)
        bootstrap = (DIRECT_BOOTSTRAPS[kind] if kind in DIRECT_BOOTSTRAPS
                     else (CONTROLLERS[kind], "windows_companion_process.py"))
        if not set(bootstrap) <= companion_files.keys():
            raise ValueError("The fixed companion bootstrap source is incomplete.")
        required = {"python.exe", "Lib/os.py", *native_runtime.HOST_DLLS}
        if not required <= original.keys() or not required <= selected.keys():
            raise ValueError("The complete Python interpreter and standard library are required.")
        for name, checksum in native_runtime.HOST_DLLS.items():
            if original[name] != checksum:
                raise ValueError("The original Python host DLL identity changed.")
        additions = {name: record[1] for name, record in native_runtime.DLLS.items()}
        if set(additions) & original.keys():
            raise ValueError("The native supplement overlaps the original Python host.")
        expected = {name: checksum for name, checksum in original.items() if not _is_package(kind, name)}
        expected.update(additions)
        actual = {name: checksum for name, checksum in selected.items() if not _is_package(kind, name)}
        if actual != expected:
            raise ValueError("The companion Python or standard library differs from the installed host.")
        runtime = checked_directory(root / "runtime")
        if _complete_inventory(runtime, manifest_path, cancelled=cancelled) != selected.keys():
            raise ValueError("The companion runtime contains missing or unlisted files.")
        host_total = runtime_total = 0
        for name, checksum in sorted(original.items()):
            if _is_package(kind, name):
                continue
            host_total += _hold_bytes(held, installation / "runtime" / name, checksum,
                                      MAX_RUNTIME_BYTES - host_total, cancelled)
        for name, checksum in sorted(selected.items()):
            runtime_total += _hold_bytes(held, runtime / name, checksum,
                                         MAX_RUNTIME_BYTES - runtime_total, cancelled)
        bootstrap_total = 0
        for name in bootstrap:
            bootstrap_total += _hold_bytes(held, root / name, companion_files[name],
                                           4 * 1024**2 - bootstrap_total, cancelled)
        # Recheck the inverse inventory and both manifest identities before
        # returning any launch information; the retained readers also validate
        # their identities again when this context is closed.
        if (_complete_inventory(runtime, manifest_path, cancelled=cancelled) != selected.keys()
                or _read_json_snapshot(host_manifest_path, max_bytes=8 * 1024**2)[1] != host_manifest_sha
                or _read_json_snapshot(manifest_path, max_bytes=MAX_MANIFEST)[1] != expected_manifest_sha256):
            raise ValueError("A companion or installation inventory changed during admission.")
        _cancel(cancelled)
        yield {"installation_root": installation, "environment": environment,
               "companion_root": root, "manifest_sha256": expected_manifest_sha256,
               "python": runtime / "python.exe",
               **({"controller": root / CONTROLLERS[kind],
                   "process_helper": root / "windows_companion_process.py"} if kind in CONTROLLERS
                  else {"binding": root / DIRECT_BOOTSTRAPS[kind][0],
                        "bootstrap_paths": tuple(root / name for name in bootstrap)}),
               "bootstrap_files": len(bootstrap), "bootstrap_bytes": bootstrap_total,
               "runtime_files": len(selected),
               "runtime_bytes": runtime_total, "host_bytes": host_total,
               "python_archive_sha256": PYTHON_ARCHIVE_SHA256}


def verify_installed_companion_host(kind, root, *, expected_manifest_sha256, cancelled=lambda: False):
    """Read-only preflight; production startup must use the held context above."""
    with admitted_companion_host(kind, root, expected_manifest_sha256=expected_manifest_sha256,
                                cancelled=cancelled) as report:
        return report
