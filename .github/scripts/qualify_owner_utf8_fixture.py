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
SOURCE = "24e39b4a66acafefa4a7b21c29b488652bda5b33"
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

# One additional complete module; the original 70-case proof above is unchanged.
SNAPSHOT = "tests/audio/test_res12_snapshot_native_stamp.py"
SNAPSHOT_SHA256 = "1d7b0a361e19aa84aeaa8c157408ed80a408787b97764b485685ba38aae3782b"
SOURCE_TREE = "cf8f9a8c4786cb42ae678c28884d1bb6a1b4e625"
RUNNER_BLOB = "daae210d5b34f516da18a874d323db65fcafeb25"
assert hashlib.sha256((project / SNAPSHOT).read_bytes()).hexdigest() == SNAPSHOT_SHA256
assert subprocess.check_output(["git", "rev-parse", SOURCE + ":carr-library/src"], cwd=root).decode("ascii").strip() == SOURCE_TREE
assert subprocess.check_output(["git", "rev-parse", SOURCE + ":carr-library/scripts/ci_check.py"], cwd=root).decode("ascii").strip() == RUNNER_BLOB
assert subprocess.check_output(["git", "show", SOURCE + ":carr-library/" + SNAPSHOT], cwd=root) == (project / SNAPSHOT).read_bytes()
origin_code = (
    "import json,sys; from pathlib import Path; import importlib.metadata as m; "
    "sys.path[:0]=[str(Path('src').resolve()),str(Path.cwd())]; "
    "from carr_library.audio import backup,jobs; from carr_library import native_file_metadata; "
    "origins={x.__name__:str(Path(x.__file__).resolve()) for x in (backup,jobs,native_file_metadata)}; "
    "assert all(Path(p).is_relative_to(Path('src').resolve()) for p in origins.values()); "
    "assert not list(m.distributions(name='universal-research-library')); "
    "sys.stdout.reconfigure(encoding='utf-8',errors='strict'); "
    "print(json.dumps(dict(origins=origins,installed_product=False)))"
)
origin_raw = subprocess.check_output([sys.executable, "-I", "-B", "-X", "utf8=0", "-c", origin_code], cwd=project)
origins = json.loads(origin_raw.decode("utf-8"))
(out / "snapshot-source-origins.json").write_bytes(origin_raw)
# -I ignores PYTHONIOENCODING. Configure these two owned pipes explicitly;
# preserve native CP1252 and UTF-8 mode zero for all other process behavior.
entry = (
    "import runpy,sys; "
    "sys.stdout.reconfigure(encoding='utf-8',errors='strict'); "
    "sys.stderr.reconfigure(encoding='utf-8',errors='strict'); "
    "sys.argv=['scripts/ci_check.py'," + repr(SNAPSHOT) + "]; "
    "runpy.run_path('scripts/ci_check.py',run_name='__main__')"
)
command = [sys.executable, "-I", "-B", "-X", "utf8=0", "-c", entry]
snapshot_log = out / "snapshot24.log"
snapshot_exit = None
snapshot_timeout = False
with snapshot_log.open("wb") as stream:
    try:
        completed = subprocess.run(command, cwd=project, stdout=stream, stderr=subprocess.STDOUT, timeout=660)
        snapshot_exit = completed.returncode
    except subprocess.TimeoutExpired:
        snapshot_timeout = True
snapshot_raw = snapshot_log.read_bytes()
snapshot_text = snapshot_raw.decode("utf-8", errors="strict")
import re
members = ["audio/assets/voice.wav", "audio/cache/" + "a" * 64 + ".wav",
           "audio/renders/" + "b" * 64 + "/master.wav"]
expected_snapshot = [
    SNAPSHOT + "::test_snapshot_native_stamp_after_copy[" + str(damage) + "-" + str(after) + "-" + member + "]"
    for damage in (False, True) for after in (1, 2) for member in members
]
expected_snapshot += [SNAPSHOT + "::test_snapshot_native_windows_timestamp_preserved_edit[" + member + "]" for member in members]
expected_snapshot += [
    SNAPSHOT + "::test_snapshot_native_recheck_does_not_read_audio_twice[" + str(enabled) + "-" + member + "]"
    for enabled in (False, True) for member in members
]
expected_snapshot += [SNAPSHOT + "::test_snapshot_stop_at_native_recheck_preserves_source[" + member + "]" for member in members]
actual_snapshot = re.findall(r"^(" + re.escape(SNAPSHOT) + r"::.+?)\s+PASSED\s+\[", snapshot_text, re.MULTILINE)
suite_receipts = re.findall(r"^PASS: " + re.escape(SNAPSHOT) + r": junit_passed=24, failed=0, skipped=0, pytest_exit=0, .+$", snapshot_text, re.MULTILINE)
complete_receipts = re.findall(r"^Required suites complete: 1; passed=1; failed=0\s*$", snapshot_text, re.MULTILINE)
unchanged = subprocess.run(["git", "diff", "--quiet", "HEAD", "--"], cwd=root).returncode == 0
snapshot_record = dict(
    status="PASS" if (snapshot_exit == 0 and not snapshot_timeout and len(suite_receipts) == 1
                     and len(complete_receipts) == 1 and actual_snapshot == expected_snapshot and unchanged) else "FAIL",
    source_commit=SOURCE, diagnostic_commit=current_sha, source_tree=SOURCE_TREE,
    fixture_sha256=SNAPSHOT_SHA256, runner_blob=RUNNER_BLOB,
    command=command, exit_code=snapshot_exit, outer_timeout=snapshot_timeout,
    outer_timeout_seconds=660, canonical_suite_timeout_seconds=600,
    expected_case_ids=expected_snapshot, actual_passed_case_ids=actual_snapshot,
    strict_suite_receipts=suite_receipts, completion_receipts=complete_receipts,
    native_case_ids=[node for node in expected_snapshot if "::test_snapshot_native_windows_" in node],
    unchanged_tracked_inputs=unchanged, source_origins=origins,
    log_sha256=hashlib.sha256(snapshot_raw).hexdigest(),
)
(out / "snapshot24-summary.json").write_text(json.dumps(snapshot_record, indent=2) + "\n", encoding="utf-8")
combined = dict(status="PASS" if snapshot_record["status"] == "PASS" else "FAIL",
                source_commit=SOURCE, diagnostic_commit=current_sha,
                original70=summary, snapshot24=snapshot_record,
                installed_product="NOT_RUN", qualification_scope="native Windows source fixtures only")
(out / "combined-summary.json").write_text(json.dumps(combined, indent=2) + "\n", encoding="utf-8")
print(snapshot_text)
print(json.dumps(dict(status=combined["status"], source_commit=SOURCE,
                      original70_status=summary["status"], snapshot24_status=snapshot_record["status"],
                      required_unique_cases=94, installed_product="NOT_RUN")))
if combined["status"] != "PASS":
    raise SystemExit(1)
