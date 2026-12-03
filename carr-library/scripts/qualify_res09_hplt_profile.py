"""Qualify the explicit HPLT profile through complete existing source modules.

No real translation model, server, application installation or runtime admission
is performed. Numeric-loopback fixtures remain a separately admitted phase.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib
import importlib.metadata as metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

CONTROL = Path(__file__).resolve().parents[2]
MANIFEST = CONTROL / "carr-library/tests/res09_hplt_profile_cases.json"
PRODUCT = "59200bc114bb4eb277cb5f3cdf5e733731a9f483"
PRODUCT_TREE = "6abed74fdf766827bd58a378016dc49c014be5da"
SOURCE_TREE = "2b81fd77c8a3dcf9bcecc0a7596302270e4fa1ec"
BOOTSTRAP_TREE = "f0122ae5349f55ccf39137ca85961e230bfc2212"
CI_BLOB = "2bfafc31c0179b54e65cd6682b1ddc93aec9cf3b"
EXECUTABLE = ("src", "bootstrap", "scripts", "tests", "packaging", "pyproject.toml")
VERDICT = re.compile(
    r"^(PASS|FAIL): (tests/[^\s:]+\.py): junit_passed=(\d+), failed=(\d+), "
    r"skipped=(\d+), pytest_exit=(-?\d+), elapsed_seconds=([0-9.]+)\r?$",
    re.MULTILINE)
MAX_LOG = 64 * 1024**2


def require(value, message):
    if not value:
        raise AssertionError(message)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def retain(primary, later, label):
    if primary is None:
        return later
    if primary is not later:
        primary.add_note(label + ": " + type(later).__name__ + ": " + str(later))
    return primary


def save(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=True, indent=2, allow_nan=False)
        stream.write("\n")


def file_digest(path, maximum):
    require(path.stat().st_size <= maximum, "Source evidence exceeds its byte bound.")
    raw = path.read_bytes()
    require(len(raw) <= maximum, "Source evidence grew beyond its byte bound.")
    return raw, dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())


def git(root, *arguments):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    raw = subprocess.check_output(
        ["git", "--no-replace-objects", "-c", "core.fsmonitor=false", "-C", str(root), *arguments],
        env=env, timeout=30)
    require(len(raw) <= 8 * 1024**2, "Source identity exceeds its finite bound.")
    return raw.decode("utf-8").strip()


def inventory():
    raw, observed = file_digest(MANIFEST, 128 * 1024)
    value = json.loads(raw.decode("utf-8"))
    require(value["schema"] == "res09-hplt-explicit-profile-source/1",
            "Wrong explicit-profile source manifest.")
    expected = dict(commit=PRODUCT, tree=PRODUCT_TREE, source_tree=SOURCE_TREE,
                    bootstrap_tree=BOOTSTRAP_TREE, ci_check_blob=CI_BLOB)
    require(value["product"] == expected, "Explicit-profile product identity changed.")
    groups = value["groups"]
    require(set(groups) == {"common", "linux", "loopback"}, "Wrong source group.")
    for key, count in (("common", 29), ("linux", 1), ("loopback", 3)):
        require(type(groups[key]) is list and len(groups[key]) == count
                and all(type(path) is str and re.fullmatch(r"tests/[a-zA-Z0-9_/]+\.py", path)
                        for path in groups[key]), "Wrong complete source-module inventory.")
    flat = sum(groups.values(), [])
    require(len(flat) == len(set(flat)) == 33, "Source module inventory is duplicated.")
    require(value["counts"] == dict(common=29, linux_only=1, loopback=3,
                                    unique_modules=33, linux=33, windows=32),
            "Source platform counts changed.")
    require(value["exact_new_cases"] == {
        "tests/assistant/test_translation_hplt.py": 6,
        "tests/loopback/test_translation_hplt_adapter.py": 5},
        "The two complete new HPLT contracts changed.")
    return value, observed


def clean(root):
    require(not git(root, "status", "--porcelain=v1", "--untracked-files=all",
                    "--ignored=matching", "--", *("carr-library/" + p for p in EXECUTABLE)),
            "Executable source has changed, extra or ignored files.")


def identity(product, control_commit, manifest):
    require(re.fullmatch("[0-9a-f]{40}", control_commit)
            and git(CONTROL, "rev-parse", "HEAD") == control_commit,
            "Control checkout differs from the exact selected commit.")
    observed = dict(commit=git(product, "rev-parse", "HEAD"),
                    tree=git(product, "rev-parse", "HEAD^{tree}"),
                    source_tree=git(product, "rev-parse", "HEAD:carr-library/src"),
                    bootstrap_tree=git(product, "rev-parse", "HEAD:carr-library/bootstrap"),
                    ci_check_blob=git(product, "hash-object", "carr-library/scripts/ci_check.py"))
    require(observed == manifest["product"], "Actual product source identity changed.")
    clean(product)
    clean(CONTROL)
    for path in sum(manifest["groups"].values(), []):
        selected = product / "carr-library" / path
        require(selected.is_file() and not selected.is_symlink()
                and selected.resolve(strict=True).is_relative_to(product),
                "A required full module is not a plain product source file.")
    return dict(product=observed, control_commit=control_commit,
                control_tree=git(CONTROL, "rev-parse", "HEAD^{tree}"))


def runtime(product):
    require(sys.implementation.name == "cpython" and sys.version_info[:3] == (3, 11, 18)
            and struct.calcsize("P") == 8 and sys.prefix != sys.base_prefix
            and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            "Use exact isolated CPython3.11.18 x64 venv with -I -B -X utf8.")
    for name in ("universal-research-library", "carr-library"):
        require(not list(metadata.distributions(name=name)), "The application must remain uninstalled.")
    for family in ("carr_library", "bootstrap"):
        require(not any(n == family or n.startswith(family + ".") for n in sys.modules)
                and importlib.util.find_spec(family) is None,
                "No ambient application package may precede source admission.")
    sys.path[:0] = [str(product / "carr-library/src"), str(product / "carr-library")]
    modules = {}
    for family, relative in (("carr_library", "src/carr_library/__init__.py"),
                             ("bootstrap", "bootstrap/__init__.py")):
        module = importlib.import_module(family)
        expected = product / "carr-library" / relative
        require(Path(module.__file__).resolve(strict=True) == expected.resolve(strict=True),
                "An application import resolved outside the selected source.")
        _, observed = file_digest(expected, 1024**2)
        modules[family] = dict(path=relative, **observed)
    return dict(python=sys.version, executable=str(Path(sys.executable).absolute()),
                prefix=sys.prefix, base_prefix=sys.base_prefix,
                isolated=True, dont_write_bytecode=True, utf8_mode=True,
                source_origins=modules, application_distribution="ABSENT",
                dependencies=sorted((dict(name=row.metadata["Name"], version=row.version)
                                     for row in metadata.distributions()),
                                    key=lambda row: row["name"].casefold()))


def required(manifest, phase):
    if phase == "platform":
        return manifest["groups"]["linux"] if os.name != "nt" else []
    return manifest["groups"][phase]


def verdicts(raw, modules, manifest):
    text = raw.decode("utf-8")
    rows = [dict(status=r[0], suite=r[1], passed=int(r[2]), failed=int(r[3]),
                 skipped=int(r[4]), pytest_exit=int(r[5]), seconds=float(r[6]))
            for r in VERDICT.findall(text)]
    require(len(rows) == len(modules) and sorted(r["suite"] for r in rows) == sorted(modules),
            "A required complete source verdict is missing, duplicated or replaced.")
    require(all(r["status"] == "PASS" and r["passed"] > 0
                and r["failed"] == r["skipped"] == r["pytest_exit"] == 0
                and math.isfinite(r["seconds"]) and r["seconds"] >= 0 for r in rows),
            "Every full module must pass with no failures or skips.")
    for row in rows:
        expected = manifest["exact_new_cases"].get(row["suite"])
        require(expected is None or row["passed"] == expected,
                "A new complete HPLT module did not run every required case.")
    return rows


def run_group(product, evidence, phase, manifest, report):
    modules = required(manifest, phase)
    report["required_suites"] = modules
    report["network_scope"] = "NUMERIC_LOOPBACK_SYNTHETIC_HTTP_ONLY" if phase == "loopback" else "OFFLINE"
    if not modules:
        require(phase == "platform" and os.name == "nt", "Unexpected empty source phase.")
        report.update(status="NOT_SCHEDULED", omission=manifest["windows_omission"],
                      module_results=[], modules=0, passed=0, failed=0, skipped=0)
        return
    project = product / "carr-library"
    command = [str(Path(sys.executable).absolute()), "-I", "-B", "-X", "utf8",
               str(project / "scripts/ci_check.py"), "--jobs", "2"]
    if phase == "loopback":
        command.append("--allow-loopback")
    command.extend(modules)
    env = dict(os.environ)
    for name in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "CARR_CI_ALLOW_LOOPBACK"):
        env.pop(name, None)
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1",
               PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", HF_HUB_OFFLINE="1",
               TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
               ORT_DISABLE_TELEMETRY="1", DO_NOT_TRACK="1")
    report["command"] = command
    report["per_suite_seconds"] = 600
    save(evidence / (phase + "-invocation.json"), dict(
        command=command, cwd=str(project), identity=report["identity_before"],
        environment={key: env[key] for key in ("PYTHONDONTWRITEBYTECODE", "PYTHONUTF8",
                                               "PYTEST_DISABLE_PLUGIN_AUTOLOAD")},
        required_suites=modules))
    # ci_check owns and settles each actual child family before it emits a
    # verdict. Do not impose a shorter subprocess timeout on that owner.
    log = evidence / (phase + ".log")
    with log.open("xb") as stream:
        result = subprocess.run(command, cwd=project, env=env, stdout=stream,
                                stderr=subprocess.STDOUT, check=False)
    report["exit_code"] = result.returncode
    raw, observed = file_digest(log, MAX_LOG)
    report["log"] = dict(path=log.name, **observed)
    sys.stdout.buffer.write(raw)
    sys.stdout.buffer.flush()
    rows = verdicts(raw, modules, manifest)
    require(type(result.returncode) is int and result.returncode == 0,
            "The unchanged strict runner returned nonzero.")
    report.update(status="PASS", module_results=rows, modules=len(rows),
                  passed=sum(r["passed"] for r in rows), failed=0, skipped=0)


def finalize(evidence, manifest, report):
    records, all_rows = {}, []
    for phase in ("identity", "common", "platform", "loopback"):
        raw, _ = file_digest(evidence / (phase + ".json"), 1024**2)
        row = json.loads(raw.decode("utf-8"))
        expected = "NOT_SCHEDULED" if phase == "platform" and os.name == "nt" else "PASS"
        require(row.get("phase") == phase and row.get("status") == expected
                and row.get("identity_before") == report["identity_before"]
                and row.get("identity_after") == report["identity_before"],
                "A required unchanged-source phase did not complete.")
        records[phase] = expected
        if phase == "identity":
            continue
        modules = required(manifest, phase)
        if not modules:
            require(row.get("module_results") == [], "An unscheduled module returned a verdict.")
            continue
        original, observed = file_digest(evidence / (phase + ".log"), MAX_LOG)
        require(row.get("log") == dict(path=phase + ".log", **observed),
                "An original complete-module log changed after execution.")
        checked = verdicts(original, modules, manifest)
        require(row.get("exit_code") == 0 and row.get("module_results") == checked,
                "The retained phase verdict differs from its original actual log.")
        all_rows.extend(checked)
    count = 32 if os.name == "nt" else 33
    require(len(all_rows) == count, "The whole source inventory did not finish.")
    report.update(status="PASS", phases=records,
                  totals=dict(modules=count, passed=sum(r["passed"] for r in all_rows),
                              failed=0, skipped=0),
                  module_results=all_rows,
                  not_scheduled=manifest["windows_omission"] if os.name == "nt" else None)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", required=True,
                        choices=("identity", "common", "platform", "loopback", "final"))
    parser.add_argument("--product", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--control-commit", required=True)
    args = parser.parse_args(argv)
    product, evidence = args.product.resolve(strict=True), args.evidence.resolve(strict=True)
    require(not any(evidence.is_relative_to(root) or root.is_relative_to(evidence)
                    for root in (product, CONTROL)), "Keep source evidence outside both checkouts.")
    require(not product.is_relative_to(CONTROL) and not CONTROL.is_relative_to(product),
            "Use separate immutable product and control checkouts.")
    manifest, manifest_observed = inventory()
    report = dict(schema="res09-hplt-explicit-profile-qualification/1", phase=args.phase,
                  status="FAIL", started_at=stamp(), manifest=manifest_observed,
                  source_only=True, application_build_install="NOT_RUN",
                  model_download="NOT_RUN", conversion="NOT_RUN", model_inference="NOT_RUN",
                  linguistic_quality="NOT_REVIEWED", runtime_admission="NOT_PERFORMED")
    primary = None
    try:
        report["identity_before"] = identity(product, args.control_commit, manifest)
        if args.phase == "identity":
            report["runtime"] = runtime(product)
            report["status"] = "PASS"
        elif args.phase == "final":
            finalize(evidence, manifest, report)
        else:
            run_group(product, evidence, args.phase, manifest, report)
    except BaseException as error:
        primary = error
    finally:
        try:
            report["identity_after"] = identity(product, args.control_commit, manifest)
            require(report["identity_after"] == report.get("identity_before"),
                    "Actual source changed during source qualification.")
            for name in ("universal-research-library", "carr-library"):
                require(not list(metadata.distributions(name=name)), "Application installation appeared.")
        except BaseException as error:
            primary = retain(primary, error, "Final source identity")
        if primary is not None:
            report["status"] = "FAIL"
            report["error"] = dict(type=type(primary).__name__, message=str(primary),
                                  notes=list(getattr(primary, "__notes__", ())))
        report["finished_at"] = stamp()
        try:
            save(evidence / (args.phase + ".json"), report)
            print("HPLT_PROFILE_SOURCE_PHASE " + json.dumps(report, ensure_ascii=True,
                  allow_nan=False), flush=True)
        except BaseException as error:
            primary = retain(primary, error, "Final source evidence")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
