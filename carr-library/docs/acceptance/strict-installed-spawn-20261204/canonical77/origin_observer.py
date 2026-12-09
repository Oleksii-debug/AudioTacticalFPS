"""Read loaded production origins at real SQLite audit events; bind no packages."""
import hashlib
import json
import os
from pathlib import Path
import sys

_destination = os.environ.get("CARR_SPAWN_ORIGIN_REPORT")
_hashes = {}
_events = 0


def _snapshot(event, arguments):
    global _events
    if event != "sqlite3.connect" or not _destination:
        return
    try:
        modules = {}
        for name, module in tuple(sys.modules.items()):
            if not any(name == root or name.startswith(root + ".")
                       for root in ("carr_library", "bootstrap")):
                continue
            filename = getattr(module, "__file__", None)
            filename = str(Path(filename).resolve()) if filename else None
            if filename and filename not in _hashes:
                _hashes[filename] = hashlib.sha256(Path(filename).read_bytes()).hexdigest()
            modules[name] = {
                "file": filename,
                "sha256": _hashes.get(filename),
                "package_paths": [str(Path(path).resolve())
                                  for path in getattr(module, "__path__", ())],
            }
        if not modules:
            return
        _events += 1
        argv = list(getattr(sys, "orig_argv", sys.argv))
        target = sys.modules.get("tests.ingest.test_res12_sqlite_commit_death")
        filename = getattr(target, "__file__", None)
        record = {
            "pid": os.getpid(),
            "parent_pid": os.getppid(),
            "original_argv": argv,
            "spawn_child": "--multiprocessing-fork" in argv,
            "sqlite_connect_observations": _events,
            "test_module": str(Path(filename).resolve()) if filename else None,
            "modules": dict(sorted(modules.items())),
        }
        directory = Path(_destination)
        temporary = directory / ("origins-" + str(os.getpid()) + ".tmp")
        temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, directory / ("origins-" + str(os.getpid()) + ".json"))
    except Exception as error:
        # An observation failure must not change the application's result.
        # Acceptance separately requires ten complete origin records and no
        # observer-error files, so missing observations cannot become PASS.
        try:
            (Path(_destination) / ("observer-error-" + str(os.getpid()) + ".txt")).write_text(
                type(error).__name__ + ": " + str(error), encoding="utf-8")
        except Exception:
            pass


if _destination:
    sys.addaudithook(_snapshot)
