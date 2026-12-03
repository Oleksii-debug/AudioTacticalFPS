"""Run the exact ASR folder-readiness source contracts without native setup."""
from __future__ import annotations

import argparse
import hashlib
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
SOURCE = {
    "commit": "3611115cda76b9add2868c964eb334d88a772676",
    "tree": "e8fead8d484fd9d17fdc8207e13600061536d992",
    "source_tree": "ae42df03c0d3a5a3fbfeaa32d61c9b32c7951c9f",
    "bootstrap_tree": "f0122ae5349f55ccf39137ca85961e230bfc2212",
    "runner": "23cb8be8e56e5500c5041ca88226249f08737878",
    "probe": "1805f1d2897eaa390379d15b8515b12fdc04b1e7",
    "tests": "dc97cc89fc2a67fcf63cfb15918d34fbd4cec779",
    "utility": "85d81be9a0252d1b973c823b15dc4f828940d822",
    "unwind": "7f92f69b3b7ededd56c29168ea469f14eeb1f450",
}
FILES = {
    "runner": "scripts/ci_check.py",
    "probe": "scripts/windows_transcription_package_gui_smoke.py",
    "tests": "tests/packaging/test_transcription_package_gui_probe.py",
    "utility": "scripts/windows_local_companion_gui_smoke.py",
    "unwind": "tests/ui/native_nvda_research_smoke.py",
}
EXPECTED_CASES = 75
MAX_LOG = 16 * 1024**2
EXECUTABLE = ("src", "bootstrap", "scripts", "tests", "packaging", "pyproject.toml")
VERDICT = re.compile(
    r"^(PASS|FAIL): (tests/[^\s:]+\.py): junit_passed=(\d+), failed=(\d+), "
    r"skipped=(\d+), pytest_exit=(-?\d+), elapsed_seconds=([0-9.]+)\r?$",
    re.MULTILINE)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def retain(primary, later):
    if primary is None:
        return later
    if primary is not later:
        primary.add_note(type(later).__name__ + ": " + str(later))
    return primary


def git(root, *arguments):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    raw = subprocess.check_output(
        ["git", "--no-replace-objects", "-c", "core.fsmonitor=false", "-C", str(root), *arguments],
        env=env, timeout=30)
    require(len(raw) <= 8 * 1024**2, "Git source observation exceeds its bound.")
    return raw.decode("utf-8").strip()


def identity(product, control_commit):
    require(sys.implementation.name == "cpython" and sys.version_info[:3] == (3, 11, 18)
            and struct.calcsize("P") == 8 and sys.prefix != sys.base_prefix
            and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            "Use isolated CPython3.11.18 x64 venv with -I -B -X utf8.")
    require(sys.platform in ("linux", "win32"), "Only Linux and Windows source gates are admitted.")
    for name in ("universal-research-library", "carr-library"):
        require(not list(metadata.distributions(name=name)), "The application must remain uninstalled.")
    for name in ("carr_library", "bootstrap"):
        require(importlib.util.find_spec(name) is None, "Ambient application source is not admitted.")
    require(re.fullmatch("[0-9a-f]{40}", control_commit)
            and git(CONTROL, "rev-parse", "HEAD") == control_commit,
            "The source receiver commit changed.")
    observed = {
        "commit": git(product, "rev-parse", "HEAD"),
        "tree": git(product, "rev-parse", "HEAD^{tree}"),
        "source_tree": git(product, "rev-parse", "HEAD:carr-library/src"),
        "bootstrap_tree": git(product, "rev-parse", "HEAD:carr-library/bootstrap"),
    }
    for name, path in FILES.items():
        observed[name] = git(product, "hash-object", "carr-library/" + path)
    require(observed == SOURCE, "The exact ASR source/utility/test identity changed.")
    for root in (product, CONTROL):
        require(not git(root, "status", "--porcelain=v1", "--untracked-files=all",
                        "--ignored=matching", "--", *("carr-library/" + p for p in EXECUTABLE)),
                "Executable source has changed, extra or ignored files.")
    return {"source": observed, "control_commit": control_commit,
            "control_tree": git(CONTROL, "rev-parse", "HEAD^{tree}")}


def verdict(raw):
    matches = VERDICT.findall(raw.decode("utf-8"))
    require(len(matches) == 1, "Exactly one complete-module verdict is required.")
    status, suite, passed, failed, skipped, code, elapsed = matches[0]
    row = dict(status=status, suite=suite, passed=int(passed), failed=int(failed),
               skipped=int(skipped), pytest_exit=int(code), elapsed_seconds=float(elapsed))
    require(row["status"] == "PASS" and row["suite"] == FILES["tests"]
            and row["passed"] == EXPECTED_CASES
            and row["failed"] == row["skipped"] == row["pytest_exit"] == 0
            and math.isfinite(row["elapsed_seconds"]) and row["elapsed_seconds"] >= 0,
            "All 75 complete source cases must pass without failure, skip or deselection.")
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", required=True, type=Path)
    parser.add_argument("--control-commit", required=True)
    parser.add_argument("--evidence", required=True, type=Path)
    args = parser.parse_args(argv)
    product, evidence = args.product.resolve(strict=True), args.evidence.resolve(strict=True)
    require(not product.is_relative_to(CONTROL) and not CONTROL.is_relative_to(product),
            "Use independent source and control checkouts.")
    require(not any(evidence.is_relative_to(root) or root.is_relative_to(evidence)
                    for root in (product, CONTROL)), "Keep evidence outside both checkouts.")
    report = dict(schema=1, kind="asr-folder-readiness-source-qualification", status="FAIL",
                  source_expected=SOURCE, expected_cases=EXPECTED_CASES,
                  application_build_install="NOT_RUN", native_gui="NOT_RUN",
                  model_download="NOT_RUN", private_package_access="NOT_RUN")
    primary = None
    try:
        report["identity_before"] = identity(product, args.control_commit)
        report["runtime"] = dict(python=sys.version, platform=sys.platform, executable=sys.executable)
        env = dict(os.environ)
        for name in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "CARR_CI_ALLOW_LOOPBACK"):
            env.pop(name, None)
        env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
                   HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", DO_NOT_TRACK="1")
        command = [str(Path(sys.executable).absolute()), "-I", "-B", "-X", "utf8",
                   str(product / "carr-library/scripts/ci_check.py"), "--jobs", "1", FILES["tests"]]
        report["command"] = command
        log = evidence / "complete-module.log"
        with log.open("xb") as output:
            # The unchanged strict runner owns its complete pytest child family
            # through settlement under the existing 600-second module budget.
            result = subprocess.run(command, cwd=product / "carr-library",
                                    env=env, stdout=output, stderr=subprocess.STDOUT, check=False)
        report["exit_code"] = result.returncode
        require(log.is_file() and not log.is_symlink() and log.stat().st_size <= MAX_LOG,
                "The original source log is absent, aliased or oversized.")
        raw = log.read_bytes()
        require(len(raw) <= MAX_LOG, "The original source log grew beyond its bound.")
        report["log"] = dict(path=log.name, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
        sys.stdout.buffer.write(raw)
        sys.stdout.buffer.flush()
        report["result"] = verdict(raw)
        require(type(result.returncode) is int and result.returncode == 0,
                "The unchanged strict source runner returned nonzero.")
        report["status"] = "PASS"
    except BaseException as error:
        primary = error
    finally:
        try:
            report["identity_after"] = identity(product, args.control_commit)
            require(report["identity_after"] == report.get("identity_before"),
                    "The source identity changed during qualification.")
        except BaseException as error:
            primary = retain(primary, error)
        if primary is not None:
            report.update(status="FAIL", error=dict(type=type(primary).__name__, message=str(primary),
                          notes=list(getattr(primary, "__notes__", ()))))
        try:
            with (evidence / "qualification.json").open("x", encoding="utf-8", newline="\n") as output:
                json.dump(report, output, ensure_ascii=True, indent=2, allow_nan=False)
                output.write("\n")
            print("ASR_FOLDER_SOURCE_VERDICT " + json.dumps(report, ensure_ascii=True, allow_nan=False),
                  flush=True)
        except BaseException as error:
            primary = retain(primary, error)
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
