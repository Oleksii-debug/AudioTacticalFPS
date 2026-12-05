"""Diagnostic only: exact Windows CP1252 reproduction and unchanged 70 cases."""
from __future__ import annotations
import ast
import hashlib
import json
import locale
import os
from pathlib import Path
import platform
import runpy
import subprocess
import sys
import threading
import xml.etree.ElementTree as ET

BASE = "3045a5d3964583ed96994a163cced76e5dca2d38"
SOURCE = "417864f6ea4e5a2dc679f05ca9179f45a6013211"
RELATIVE = "carr-library/tests/packaging/test_ci_check.py"
BEFORE = "954f72af71e5c17ad0c37f31fb3d6ef7e0d9667fda82a8ffc51c6e451f8b368a"
AFTER = "cc30024e348869415eb486a488de0f2340e21624ad5d8f9ecaca59d4e43d6951"
project = Path(__file__).resolve().parents[2] / "carr-library"
root = project.parent
out = project / "owner-utf8-results"
out.mkdir(exist_ok=True)
sys.stdout.reconfigure(encoding="utf-8", errors="strict")
sys.stderr.reconfigure(encoding="utf-8", errors="strict")
assert os.name == "nt" and sys.version_info[:2] == (3, 11)
assert sys.flags.utf8_mode == 0
assert locale.getpreferredencoding(False).lower() == "cp1252"
assert subprocess._text_encoding().lower() == "cp1252"
current_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root).decode("ascii").strip()
assert current_sha == os.environ["GITHUB_SHA"]
parent = subprocess.check_output(["git", "rev-parse", "HEAD^"], cwd=root).decode("ascii").strip()
assert parent == SOURCE
changed = subprocess.check_output(["git", "diff", "--name-only", SOURCE, "HEAD"], cwd=root).decode("utf-8").splitlines()
assert sorted(changed) == sorted([
    ".github/scripts/qualify_owner_utf8_fixture.py",
    ".github/workflows/res15-final-regressions-source.yml",
])
fixed = root / RELATIVE
before = subprocess.check_output(["git", "show", BASE + ":" + RELATIVE], cwd=root)
assert hashlib.sha256(before).hexdigest() == BEFORE
assert hashlib.sha256(fixed.read_bytes()).hexdigest() == AFTER
assert subprocess.check_output(["git", "show", SOURCE + ":" + RELATIVE], cwd=root) == fixed.read_bytes()
environment = {
    "platform": platform.platform(), "python": sys.version,
    "utf8_mode": sys.flags.utf8_mode,
    "parent_implicit_subprocess_encoding": subprocess._text_encoding(),
    "source_commit": SOURCE, "diagnostic_commit": current_sha,
    "fixture_sha256": AFTER, "mode": "native Windows source fixture",
    "installed_product": "NOT_RUN",
}
(out / "environment.json").write_text(json.dumps(environment, indent=2) + "\n", encoding="utf-8")
def tests_and_assertions(value):
    tree = ast.parse(value)
    names = [node.name for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")]
    assertions = [ast.dump(node, include_attributes=False) for node in ast.walk(tree)
                  if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                  and node.func.attr.startswith("assert")]
    return names, assertions
prior_names, prior_assertions = tests_and_assertions(before.decode("utf-8"))
fixed_names, fixed_assertions = tests_and_assertions(fixed.read_text(encoding="utf-8"))
assert prior_names == fixed_names and len(prior_names) == 70
assert prior_assertions == fixed_assertions
fixture_tree = ast.parse(fixed.read_text(encoding="utf-8"))
expected_ids = {(cls.name, method.name) for cls in fixture_tree.body if isinstance(cls, ast.ClassDef)
                for method in cls.body if isinstance(method, ast.FunctionDef) and method.name.startswith("test_")}
assert len(expected_ids) == 70
baseline_path = out / "baseline_fixture.py"
baseline_path.write_bytes(before)
namespace = runpy.run_path(str(baseline_path))
old_case = namespace["CIEntrypointTests"]()
old_case.run_fixture.__globals__["SCRIPT"] = project / "scripts" / "ci_check.py"
thread_errors = []
original_hook = threading.excepthook
def observe_thread_error(args):
    thread_errors.append({"type": args.exc_type.__name__, "message": str(args.exc_value)})
    original_hook(args)
threading.excepthook = observe_thread_error
direct_error = None
baseline_return = None
try:
    baseline_return = old_case.run_fixture("def test_ok(): assert True\n", "test_sample.py",
                                          extra_env={"PYTHONIOENCODING": "utf-8"})
except UnicodeDecodeError as error:
    direct_error = {"type": type(error).__name__, "message": str(error)}
finally:
    threading.excepthook = original_hook
observed = thread_errors + ([direct_error] if direct_error else [])
baseline_record = {"status": "EXPECTED_FAILURE_REPRODUCED" if any(error["type"] == "UnicodeDecodeError" and "0x81" in error["message"] for error in observed) else "UNEXPECTED_RESULT", "original_fixture_sha256": BEFORE,
                   "native_parent_encoding": "cp1252", "errors": observed,
                   "returncode": baseline_return.returncode if baseline_return is not None else None,
                   "stdout_was_none": baseline_return.stdout is None if baseline_return is not None else None}
(out / "baseline.json").write_text(json.dumps(baseline_record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
if baseline_return is not None:
    (out / "baseline-stdout.txt").write_text(baseline_return.stdout or "", encoding="utf-8")
    (out / "baseline-stderr.txt").write_text(baseline_return.stderr or "", encoding="utf-8")
assert any(error["type"] == "UnicodeDecodeError" and "0x81" in error["message"] for error in observed), observed
fixed_namespace = runpy.run_path(str(fixed))
fixed_case = fixed_namespace["CIEntrypointTests"]()
fixed_return = fixed_case.run_fixture("def test_ok(): assert True\n", "test_sample.py",
                                     extra_env={"PYTHONIOENCODING": "utf-8"})
(out / "fixed-probe-stdout.txt").write_text(fixed_return.stdout or "", encoding="utf-8")
(out / "fixed-probe-stderr.txt").write_text(fixed_return.stderr or "", encoding="utf-8")
(out / "fixed-probe-observation.json").write_text(json.dumps({
    "returncode": fixed_return.returncode, "stdout_is_text": isinstance(fixed_return.stdout, str),
    "stderr_is_text": isinstance(fixed_return.stderr, str), "fixture_sha256": AFTER,
}, indent=2) + "\n", encoding="utf-8")
assert fixed_return.returncode == 0, (fixed_return.stdout, fixed_return.stderr)
assert "Дослідження" in fixed_return.stdout and "passed=1, failed=0, skipped=0" in fixed_return.stdout
assert "\ufffd" not in fixed_return.stdout
(out / "fixed-probe-stdout.txt").write_text(fixed_return.stdout, encoding="utf-8")
(out / "fixed-probe.json").write_text(json.dumps({
    "status": "PASS", "native_parent_encoding": "cp1252",
    "child_encoding": "utf-8", "fixture_sha256": AFTER,
    "unicode_path_preserved": True, "test_names_unchanged": len(fixed_names),
    "outer_assertion_asts_unchanged": len(fixed_assertions),
}, indent=2) + "\n", encoding="utf-8")
os.chdir(project)
os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
for ambient in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS"):
    os.environ.pop(ambient, None)
import pytest
code = pytest.main(["--noconftest", "-p", "no:cacheprovider", "-q", "-o", "addopts=", "-o", "xfail_strict=true",
                   "tests/packaging/test_ci_check.py",
                   "--junitxml=" + str(out / "native70.xml")])
report = ET.parse(out / "native70.xml").getroot()
cases = list(report.iter("testcase"))
bad = sum(len(list(report.iter(tag))) for tag in ("failure", "error", "skipped"))
actual_ids = {(case.attrib.get("classname", "").rsplit(".", 1)[-1], case.attrib.get("name")) for case in cases}
(out / "case-identities.json").write_text(json.dumps({
    "expected": sorted(expected_ids), "actual": sorted(actual_ids),
    "exact": actual_ids == expected_ids and len(cases) == len(actual_ids),
}, indent=2) + "\n", encoding="utf-8")
summary = dict(environment, status="PASS" if code == 0 and len(cases) == 70 and bad == 0 and actual_ids == expected_ids else "FAIL",
               tests=len(cases), failures_errors_skips=bad, pytest_exit=int(code),
               original_baseline_preserved=True)
(out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False))
if summary["status"] != "PASS":
    raise SystemExit(1)
