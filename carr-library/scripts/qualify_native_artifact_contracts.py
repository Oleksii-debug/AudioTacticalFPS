"""Run both complete portable native-bridge artifact/runtime contract modules.

No application distribution, installer, updater, model or native application
process is invoked. The only external commands are bounded read-only Git queries.
"""
from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
from hashlib import sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import traceback
import unittest


SOURCE = {
    "commit": "e3f6d3b6db15f91f56c0da655410cfdde67f2624",
    "tree": "097773064778778132b06b34eca90d56c44c7385",
    "source_tree": "1d49e8f81d45da9d141fbaf6d762c5451a766009",
}
MODULES = (
    ("carr-library/tests/schema_transition/test_native_bridge_contract.py", 24),
    ("carr-library/tests/schema_transition/test_native_bridge_artifacts.py", 15),
)
PYTHON_FILES = (
    "carr-library/scripts/schema_bridge_native_contract.py",
    "carr-library/scripts/schema_bridge_native_worker.py",
    "carr-library/scripts/windows_schema_bridge_native_smoke.py",
    "carr-library/scripts/prepare_schema_bridge_native_artifacts.py",
    *(path for path, _ in MODULES),
)
COUNT = 39


def require(value, message):
    if not value:
        raise ValueError(message)


def git(root, *arguments):
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment.update(GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    result = subprocess.run(
        ["git", "--no-replace-objects", "-c", "core.fsmonitor=false", "-C", str(root), *arguments],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, env=environment)
    require(len(result.stdout) <= 1024 * 1024 and len(result.stderr) <= 1024 * 1024,
            "The read-only Git observation exceeded its bound.")
    return result.stdout.decode("utf-8")


def identity(root, expected):
    value = {
        key: git(root, "rev-parse", "--verify", suffix).strip()
        for key, suffix in (("commit", "HEAD"), ("tree", "HEAD^{tree}"),
                            ("source_tree", "HEAD:carr-library/src"))
    }
    require(all(value[key] == item for key, item in expected.items()),
            "The portable source identity differs from the literal reviewed source.")
    require(not git(root, "status", "--porcelain=v1", "--untracked-files=all",
                    "--ignored=matching", "--", "."),
            "The checked source contains changed, untracked or ignored files.")
    return value


def no_application():
    for name in ("universal-research-library", "carr-library"):
        try:
            importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            pass
        else:
            raise ValueError("An application distribution is installed in the portable runtime.")
    require(not any(name == family or name.startswith(family + ".")
                    for name in sys.modules for family in ("carr_library", "bootstrap")),
            "Portable parser/ownership contracts imported an application package.")


def test_names(suite):
    result = []
    for item in suite:
        result.extend(test_names(item) if isinstance(item, unittest.TestSuite) else [item.id()])
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--control-commit", required=True)
    args = parser.parse_args(argv)
    source = args.source.resolve(strict=True)
    control = Path(__file__).resolve().parents[2]
    evidence = args.evidence.absolute()
    require(len(args.control_commit) == 40 and
            all(char in "0123456789abcdef" for char in args.control_commit),
            "Provide the exact verification commit.")
    require(source != control and not source.is_relative_to(control)
            and not control.is_relative_to(source), "Use independent source and control checkouts.")
    require(not evidence.exists() and evidence.parent.is_dir()
            and not evidence.is_relative_to(source) and not evidence.is_relative_to(control)
            and not source.is_relative_to(evidence) and not control.is_relative_to(evidence),
            "Use a fresh evidence directory outside both checked sources.")
    require(sys.flags.isolated == 1 and sys.dont_write_bytecode and sys.flags.utf8_mode == 1,
            "Run the portable interpreter with -I -B -X utf8.")
    expected_python = (3, 11, 9) if sys.platform == "win32" else (3, 11, 18)
    require(sys.platform in ("linux", "win32") and
            platform.python_implementation() == "CPython"
            and sys.version_info[:3] == expected_python,
            "Use the explicit platform-specific portable source interpreter.")
    evidence.mkdir()
    record = {
        "schema": "carr-native-artifact-portable-contracts/1", "status": "FAIL",
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "runtime": {"python": sys.version, "executable": sys.executable,
                    "prefix": sys.prefix, "isolated": sys.flags.isolated,
                    "dont_write_bytecode": sys.dont_write_bytecode,
                    "utf8_mode": sys.flags.utf8_mode},
        "source_only": True, "application_build": "NOT_RUN", "application_install": "NOT_RUN",
        "windows_native_update": "NOT_RUN", "production_publisher": "NOT_QUALIFIED",
        "embedded_a_b_inputs": "No installation authority; final delivery source/gates require explicit binding.",
        "modules": [dict(path=path, required_methods=count) for path, count in MODULES],
        "required_methods": COUNT,
        "driver_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    failure, result, log = None, None, None
    try:
        no_application()
        record["identity_before"] = {
            "control": identity(control, {"commit": args.control_commit}),
            "source": identity(source, SOURCE),
        }
        files = {}
        for name in PYTHON_FILES:
            raw = (source / name).read_bytes()
            require(len(raw) <= 256 * 1024, "A reviewed portable source file exceeded its bound.")
            ast.parse(raw, filename=str(source / name))
            files[name] = {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}
        record["parsed_source_files"] = files
        suite = unittest.TestSuite()
        inventories = []
        for index, (path, count) in enumerate(MODULES):
            name = "_native_artifact_portable_source_contracts_" + str(index)
            spec = importlib.util.spec_from_file_location(name, source / path)
            require(spec is not None and spec.loader is not None,
                    "An exact complete contract module cannot load.")
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            no_application()
            selected = unittest.defaultTestLoader.loadTestsFromModule(module)
            names = test_names(selected)
            require(len(names) == count and len(set(names)) == count,
                    "A complete portable module differs from its reviewed inventory.")
            inventories.append(dict(module=path, required_methods=count, test_methods=names))
            suite.addTests(selected)
        names = test_names(suite)
        require(len(names) == COUNT and len(set(names)) == COUNT,
                "Both complete modules must contribute exactly 39 unique methods.")
        record["module_inventories"] = inventories
        record["test_methods"] = names
        log = (evidence / "unittest-original.log").open("x", encoding="utf-8", newline="\n")
        result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
        record["tests"] = {
            "run": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
            "skipped": len(result.skipped), "expected_failures": len(result.expectedFailures),
            "unexpected_successes": len(result.unexpectedSuccesses),
        }
        require(result.testsRun == COUNT and result.wasSuccessful()
                and not result.skipped and not result.expectedFailures and not result.unexpectedSuccesses,
                "The complete 24+15-method portable gate did not pass without skips.")
    except BaseException as error:
        failure = error
        record["traceback"] = traceback.format_exc()
    finally:
        try:
            if log is not None:
                log.close()
        except BaseException as error:
            if failure is None:
                failure = error
            else:
                failure.add_note("The original portable log close also failed: " + repr(error))
        try:
            no_application()
            record["identity_after"] = {
                "control": identity(control, {"commit": args.control_commit}),
                "source": identity(source, SOURCE),
            }
            require(record["identity_after"] == record.get("identity_before"),
                    "The checked source identity changed during the portable gate.")
        except BaseException as error:
            if failure is None:
                failure = error
            else:
                failure.add_note("Final source/application admission also failed: " + repr(error))
    log_path = evidence / "unittest-original.log"
    if log_path.is_file():
        raw = log_path.read_bytes()
        record["original_log"] = {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}
    if failure is None:
        record["status"] = "PASS"
    else:
        record["error"] = type(failure).__name__ + ": " + str(failure)
        record["secondary_notes"] = list(getattr(failure, "__notes__", ()))
    record["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    serialized = json.dumps(record, ensure_ascii=True, indent=2) + "\n"
    with (evidence / "qualification.json").open("x", encoding="utf-8", newline="\n") as output:
        output.write(serialized)
    print(json.dumps(record, ensure_ascii=True), flush=True)
    if failure is not None:
        raise failure
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
