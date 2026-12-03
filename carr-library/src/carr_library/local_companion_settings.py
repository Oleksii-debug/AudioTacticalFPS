"""Remember explicit machine-local companion selections, never execution authority.

Every caller must independently re-admit the exact external installation on its
worker before starting it. These locators are separate from library data and
from the existing desktop preferences, and never reactivate on backup restore.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re

from .audio.jobs import checked_directory, regular_file, verified_reader
from .preferences import MAX_SETTINGS_BYTES, _publish, _unique, preference_file

KINDS = frozenset(("translation", "planner"))


def _path(settings):
    return Path(settings) if settings is not None else preference_file().with_name("local-companions.json")


def _kind(kind):
    if type(kind) is not str or kind not in KINDS:
        raise ValueError("Choose the admitted translation or planner companion.")
    return kind


def _record(value):
    if value is None:
        return None
    if type(value) is not dict or set(value) != {"root", "manifest_sha256"}:
        raise ValueError("The remembered companion selection has an unsupported format.")
    root, checksum = value["root"], value["manifest_sha256"]
    if (type(root) is not str or not root or len(root) > 32767 or "\x00" in root
            or not Path(root).is_absolute() or ".." in Path(root).parts
            or root.startswith(("\\\\", "//"))
            or type(checksum) is not str or re.fullmatch(r"[0-9a-f]{64}", checksum) is None):
        raise ValueError("A companion selection requires an exact local root and manifest SHA256.")
    return {"root": root, "manifest_sha256": checksum}


def _read(path):
    if not os.path.lexists(path):
        return {"version": 1, "translation": None, "planner": None}
    if regular_file(path).st_nlink != 1:
        raise ValueError("Companion settings must not have a file alias.")
    with verified_reader(path) as stream:
        raw = stream.read(MAX_SETTINGS_BYTES + 1)
    if not raw or len(raw) > MAX_SETTINGS_BYTES:
        raise ValueError("The companion settings exceed their byte allowance.")
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    if (type(value) is not dict or set(value) != {"version", *KINDS}
            or type(value["version"]) is not int or value["version"] != 1):
        raise ValueError("The companion settings format is unsupported.")
    return {"version": 1, **{kind: _record(value[kind]) for kind in KINDS}}


def selected_companion(kind, settings=None):
    """Read a locator without running code, loading weights or adopting a server."""
    return _read(_path(settings))[_kind(kind)]


def _update(kind, value, settings):
    from filelock import FileLock, Timeout
    kind, value, path = _kind(kind), _record(value), _path(settings)
    checked_directory(path.parent, create=True)
    lock_path = path.with_name(path.name + ".lock")
    if os.path.lexists(lock_path) and regular_file(lock_path).st_nlink != 1:
        raise ValueError("The companion settings lock must not have a file alias.")
    try:
        with FileLock(str(lock_path), timeout=0):
            checked_directory(path.parent)
            current = _read(path)
            current[kind] = value
            _publish(path, current)
    except Timeout as error:
        raise RuntimeError("Companion settings are being changed by another window. Try again.") from error


def remember_companion(kind, root, manifest_sha256, settings=None):
    """Persist a caller's reviewed selection; startup must verify it again."""
    from .audio.model_manifest import local_path
    directory = local_path(root)
    checked_directory(directory)
    _update(kind, {"root": str(directory), "manifest_sha256": manifest_sha256}, settings)


def forget_companion(kind, settings=None):
    """Forget a locator without touching its files or any running process."""
    _update(kind, None, settings)
