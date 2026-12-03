"""Task-private runtime telemetry; never changes limits, environment or processes."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil

_MEMORY_FIELDS = (
    "memory.max", "memory.current", "memory.peak", "memory.events",
    "memory.events.local", "memory.swap.max", "memory.swap.current",
)
_STATUS_FIELDS = {
    "Name", "State", "Pid", "PPid", "VmPeak", "VmSize", "VmHWM",
    "VmRSS", "RssAnon", "RssFile", "RssShmem", "Threads",
}


def _read(path, limit=16384):
    try:
        with Path(path).open("r", encoding="utf-8") as stream:
            return stream.read(limit)
    except OSError as error:
        return {"unavailable": type(error).__name__, "errno": error.errno}


def _stat(pid):
    raw = _read(Path("/proc") / str(pid) / "stat", 8192)
    if not isinstance(raw, str):
        return None
    fields = raw.rsplit(")", 1)[1].split()
    return {"pid": pid, "ppid": int(fields[1]), "start_ticks": int(fields[19])}


class OwnedMemoryProbe:
    def __init__(self, work_root):
        self.work_root = Path(work_root)
        initial = _stat(os.getpid())
        self.known = {} if initial is None else {initial["pid"]: initial["start_ticks"]}

    def _owned(self):
        # Follow only this wrapper's actual child links. Never enumerate or
        # record command lines, environments or unrelated processes.
        pending, rows, seen = [os.getpid()], [], set()
        while pending:
            pid = pending.pop()
            if pid in seen:
                continue
            seen.add(pid)
            identity = _stat(pid)
            if identity is None:
                continue
            previous = self.known.setdefault(pid, identity["start_ticks"])
            if previous != identity["start_ticks"]:
                continue  # Do not attribute a reused PID to this operation.
            raw = _read(Path("/proc") / str(pid) / "status")
            status = {}
            if isinstance(raw, str):
                for line in raw.splitlines():
                    key, _, value = line.partition(":")
                    if key in _STATUS_FIELDS:
                        status[key] = value.strip()
            row = {**identity, "status": status,
                   "cgroup": _read(Path("/proc") / str(pid) / "cgroup")}
            rows.append(row)
            children = _read(Path("/proc") / str(pid) / "task" / str(pid) / "children")
            if isinstance(children, str):
                for value in children.split():
                    child = _stat(int(value))
                    if child is not None and child["ppid"] == pid:
                        pending.append(child["pid"])
        return rows

    def snapshot(self, phase):
        owned = self._owned()
        root = Path("/sys/fs/cgroup")
        locations = {root}
        for row in owned:
            value = row["cgroup"]
            if not isinstance(value, str):
                continue
            for line in value.splitlines():
                if not line.startswith("0::"):
                    continue
                relative = line[3:].lstrip("/")
                if ".." in Path(relative).parts:
                    continue
                leaf = root / relative
                for parent in (leaf, *leaf.parents):
                    if parent == root or root in parent.parents:
                        locations.add(parent)
        cgroups = []
        for path in sorted(locations, key=str):
            values = {field: _read(path / field) for field in _MEMORY_FIELDS}
            cgroups.append({"path": str(path), "values": values})
        disks = {}
        for label, path in (("root", Path("/")), ("work", self.work_root),
                            ("workspace", Path("/workspace"))):
            try:
                usage = shutil.disk_usage(path)
                disks[label] = {"path": str(path), "device": path.stat().st_dev,
                                "total": usage.total, "used": usage.used, "free": usage.free}
            except OSError as error:
                disks[label] = {"path": str(path), "unavailable": type(error).__name__,
                                "errno": error.errno}
        return {
            "utc": datetime.now(timezone.utc).isoformat(), "phase": phase,
            "wrapper_pid": os.getpid(), "owned_processes": owned,
            "cgroup_v2_and_ancestors": cgroups, "filesystems": disks,
            "limits_changed": False,
        }


def record(probe, phase, path):
    value = probe.snapshot(phase)
    target = Path(path)
    with target.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(value, sort_keys=True) + "\n")
        stream.flush()
    return value
