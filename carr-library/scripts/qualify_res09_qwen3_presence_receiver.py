"""Exact source-first control and read-only verdict for a known-case diagnostic."""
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
MANIFEST = CONTROL / "carr-library/tests/res09_qwen3_presence_source_suites.json"
PRODUCT = "bd1b25ce740dffa534f184988662f40d46d0b204"
PRODUCT_TREE = "244c78f917792d8c7af3aa75e7a1fd92fe18ba09"
SOURCE_TREE = "f15bdfec2bb12835eef78dd8109bd0c69eb5fb3d"
BOOTSTRAP_TREE = "f0122ae5349f55ccf39137ca85961e230bfc2212"
CI_BLOB = "a5d05b22f5d72c51665cc27ce878d554fb0cd63b"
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
    expected = dict(commit=PRODUCT, tree=PRODUCT_TREE, source_tree=SOURCE_TREE,
                    bootstrap_tree=BOOTSTRAP_TREE, ci_check_blob=CI_BLOB)
    modules = {
        "tests/packaging/test_res09_qwen3_presence.py": 12,
        "tests/packaging/test_res09_qwen3_source_qualification.py": 8,
        "tests/packaging/test_res09_qwen3_runtime_probe.py": 3}
    require(value["schema"] == "res09-qwen3-presence-source/1"
            and value["product"] == expected
            and value["groups"] == {"diagnostic": list(modules)}
            and value["exact_new_cases"] == modules
            and value["counts"] == {"modules": 3, "cases": 23},
            "The exact full source module, case or product inventory changed.")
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
                "A new complete Qwen3 module did not run every required case.")
    return rows

def run_group(product, evidence, phase, manifest, report):
    modules = required(manifest, phase)
    report["required_suites"] = modules
    report["network_scope"] = "NUMERIC_LOOPBACK_SYNTHETIC_HTTP_ONLY" if phase == "loopback" else "OFFLINE"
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
    records, rows = {}, []
    for phase in ("identity", "diagnostic"):
        raw, _ = file_digest(evidence / (phase + ".json"), 1024**2)
        row = json.loads(raw)
        require(row.get("phase") == phase and row.get("status") == "PASS"
                and row.get("identity_before") == report["identity_before"]
                and row.get("identity_after") == report["identity_before"],
                "A required unchanged-source phase did not complete.")
        records[phase] = "PASS"
        if phase == "identity":
            continue
        original, observed = file_digest(evidence / "diagnostic.log", MAX_LOG)
        require(row.get("log") == dict(path="diagnostic.log", **observed),
                "The original complete-module source log changed.")
        checked = verdicts(original, required(manifest, phase), manifest)
        require(row.get("exit_code") == 0 and row.get("module_results") == checked,
                "The retained phase verdict differs from its complete original log.")
        rows.extend(checked)
    require(len(rows) == 3 and sum(row["passed"] for row in rows) == 23,
            "All three complete source modules and twenty-three cases must pass.")
    report.update(status="PASS", phases=records, module_results=rows,
                  totals=dict(modules=3, passed=23, failed=0, skipped=0))


def runtime_verdict(output, evidence, manifest, report):
    finalize(evidence, manifest, report)
    raw, _ = file_digest(evidence / "final.json", 1024**2)
    gate = json.loads(raw)
    require(gate.get("status") == "PASS" and gate.get("totals") == report["totals"]
            and gate.get("identity_before") == report["identity_before"]
            and gate.get("identity_after") == report["identity_before"],
            "The completed source-first gate is absent or changed.")
    raw, _ = file_digest(output / "provenance.json", 4 * 1024**2)
    provenance = json.loads(raw)
    raw, _ = file_digest(output / "qualification.json", 4 * 1024**2)
    result = json.loads(raw)
    require(provenance.get("qualification") == result, "The original runtime/provenance receipts disagree.")
    require(result.get("schema") == "res09-qwen3-presence-qualification/1"
            and result.get("status") == "DIAGNOSTIC_RUNTIME_PASS"
            and result.get("source", {}).get("commit") == PRODUCT
            and result["source"].get("tree") == PRODUCT_TREE
            and result["source"].get("clean") is True
            and result["source"].get("application_installed") is False
            and result.get("source_lock_sha256") ==
                "cbb717f46fa09ce297753e9c60edfd8dd3fa2be025d077a84b7ab59760256f3a"
            and result.get("cases_sha256") ==
                "4ac368718ed2f7b5e685124eb23dd3e1b1f56deda56e111751e23ad53ae54bd2"
            and result.get("family") == "qwen3-8b-q6_k-nonthinking"
            and result.get("arms") == [1.5, 0]
            and result.get("cases") == 8 and result.get("requests") == 16
            and result.get("original_pair_frames") == 8
            and result.get("scope") == "KNOWN_CASE_DIAGNOSTIC_NOT_ACCEPTANCE"
            and result.get("quality_acceptance") == "NOT_ACCEPTED"
            and result.get("profile_default_change") == "NONE"
            and result.get("application_build_install") == "NOT_RUN"
            and result.get("retained_inputs_reverified_after_family_settlement") is True
            and result.get("server_process", {}).get("owned_family_settled") is True
            and result.get("probe_process", {}).get("owned_family_settled") is True,
            "The actual fixed paired runtime or ownership receipt is incomplete.")
    expected = {"invocation.json", "qualification.json", "probe.process.json",
                "probe.stdout.log", "probe.stderr.log", "server.stdout.log", "server.stderr.log",
                "probe/runtime-evidence.json", "probe/models.response.json"}
    expected.update("probe/http-" + str(n).zfill(2) + "." + kind + ".json"
                    for n in range(1, 17) for kind in ("request", "response"))
    files = provenance.get("files")
    require(type(files) is dict and set(files) == expected,
            "The bounded original forty-one-file diagnostic inventory changed.")
    for name in sorted(files):
        _, observed = file_digest(output / name, 4 * 1024**2)
        require(observed == files[name], "An original diagnostic evidence file changed: " + name)
    raw, _ = file_digest(output / "probe/runtime-evidence.json", 4 * 1024**2)
    require(json.loads(raw) == result.get("probe"), "The original child report changed after parent validation.")
    raw, _ = file_digest(output / "probe.process.json", 4 * 1024**2)
    require(json.loads(raw) == result.get("probe_process"), "The original settled child receipt changed.")
    report.update(status="DIAGNOSTIC_COMPLETED", original_files=len(files), cases=8, requests=16,
                  quality_acceptance="NOT_ACCEPTED", linguistic_review="NOT_RUN",
                  source_first_totals=report["totals"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", required=True, choices=("identity", "diagnostic", "final", "runtime-final"))
    parser.add_argument("--product", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--control-commit", required=True)
    parser.add_argument("--runtime-output", type=Path)
    args = parser.parse_args(argv)
    product, evidence = args.product.resolve(strict=True), args.evidence.resolve(strict=True)
    require(not any(evidence.is_relative_to(root) or root.is_relative_to(evidence)
                    for root in (product, CONTROL)), "Keep source evidence outside both checkouts.")
    require(not product.is_relative_to(CONTROL) and not CONTROL.is_relative_to(product),
            "Use separate immutable product and control checkouts.")
    require(sys.implementation.name == "cpython" and sys.version_info[:3] == (3, 11, 18)
            and struct.calcsize("P") == 8 and sys.prefix != sys.base_prefix
            and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            "Use unchanged isolated CPython3.11.18 x64 with -I -B -X utf8.")
    manifest, manifest_observed = inventory()
    report = dict(schema="res09-qwen3-presence-source-phase/1", phase=args.phase,
                  status="FAIL", started_at=stamp(), manifest=manifest_observed,
                  application_build_install="NOT_RUN", model_execution_by_this_driver="NONE",
                  quality_acceptance="NOT_ACCEPTED", scope="KNOWN_CASE_DIAGNOSTIC_NOT_ACCEPTANCE")
    primary = None
    try:
        report["identity_before"] = identity(product, args.control_commit, manifest)
        if args.phase == "identity":
            report["runtime"] = runtime(product)
            report["status"] = "PASS"
        elif args.phase == "final":
            finalize(evidence, manifest, report)
        elif args.phase == "runtime-final":
            require(args.runtime_output is not None, "The exact actual output directory is required.")
            output = args.runtime_output.resolve(strict=True)
            require(not any(output.is_relative_to(root) or root.is_relative_to(output)
                            for root in (product, CONTROL, evidence)),
                    "Keep runtime evidence outside both checkouts and source evidence.")
            runtime_verdict(output, evidence, manifest, report)
        else:
            run_group(product, evidence, args.phase, manifest, report)
    except BaseException as error:
        primary = error
    finally:
        try:
            report["identity_after"] = identity(product, args.control_commit, manifest)
            require(report["identity_after"] == report.get("identity_before"),
                    "Actual source changed during the bounded diagnostic.")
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
            print("QWEN3_PRESENCE_SOURCE_PHASE " + json.dumps(report, ensure_ascii=True,
                  allow_nan=False), flush=True)
        except BaseException as error:
            primary = retain(primary, error, "Final evidence")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
