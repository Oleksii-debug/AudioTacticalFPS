"""Qualify the inactive 0327 control candidate on real Windows, never a release."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import platform
import runpy
import subprocess
import sys
import time

PRODUCER = "03272e9c4bbe9b48b16253b9ba0f06e7b0768ca6"
SOURCE = "db58e007d869b538fd4dddf417e0827fcbebc0c7"
TREE = "f99df81e1ac7dddf3411f9a8fd2565977e5e5b0d"
DIAGNOSTIC_PATHS = (
    ".github/scripts/qualify_owner_source_binding.py",
    ".github/workflows/res15-final-regressions-source.yml",
)
CONTROLS = {
    ".github/scripts/canonical_product_source_binding.ps1": (
        "bdeab28cba8b23b13a087fa1f13aa122ee6e42a8",
        "df4b16a3f0e49e9debca0f917b52ec604f2ee052fa835581c0892fb705ba39b3"),
    ".github/scripts/run_canonical_focused_cohort.py": (
        "ea33ce9e583ab1e0b1c451cf6679e33b4b546556",
        "41b7254868001c56ed30a439407361279e8aabe0d6d52c487cd0d69d3bce202f"),
    ".github/workflows/resonance-owner-install.yml": (
        "573f53c5866d529a0670c26c5129d48a2dc5149f",
        "64d8ca30ae31566cb494a2b0dccdfa25a0fb24483514e97a8931e2a0de0afc0a"),
}
BINDING, RUNNER, WORKFLOW = tuple(CONTROLS)
EVIDENCE_NAMES = {
    "focused-source-binding.json",
    "historical-7acd-focused-source-binding.json",
    "historical-7acd-binding-original.log",
}
COMMAND_NAMES = ("GITHUB_ENV", "GITHUB_OUTPUT", "GITHUB_PATH", "GITHUB_STEP_SUMMARY", "GITHUB_STATE")


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args],
                                   stderr=subprocess.STDOUT).decode("utf-8").strip()


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def validate_checkout(repo, depth):
    assert git(repo, "rev-parse", "HEAD") == PRODUCER
    assert git(repo, "show", "-s", "--format=%P", "HEAD") == SOURCE
    assert git(repo, "rev-parse", "HEAD^{tree}") == TREE
    assert git(repo, "rev-parse", "--is-shallow-repository") == "true"
    for path, (expected_blob, expected_sha256) in CONTROLS.items():
        raw = (repo / path).read_bytes()
        assert blob(raw) == expected_blob
        assert hashlib.sha256(raw).hexdigest() == expected_sha256
        assert git(repo, "rev-parse", "HEAD:" + path) == expected_blob
    assert not git(repo, "status", "--porcelain", "--untracked-files=no")
    count = int(git(repo, "rev-list", "--count", "--first-parent", "HEAD"))
    assert count == depth, (depth, count)
    return (repo / ".git/shallow").read_bytes()


def main():
    assert os.name == "nt" and platform.system() == "Windows"
    assert sys.version_info[:2] == (3, 11)
    assert os.environ["GITHUB_REPOSITORY"] == "Oleksii-debug/AudioTacticalFPS"
    workspace = Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
    diagnostic = workspace / "diagnostic"
    source24 = workspace / "source24"
    source23 = workspace / "source23"
    assert Path(__file__).resolve(strict=True) == diagnostic / DIAGNOSTIC_PATHS[0]
    diagnostic_sha = os.environ["GITHUB_SHA"]
    assert git(diagnostic, "rev-parse", "HEAD") == diagnostic_sha
    assert git(diagnostic, "show", "-s", "--format=%P", "HEAD") == PRODUCER
    changed = git(diagnostic, "diff", "--name-only", PRODUCER, diagnostic_sha).splitlines()
    assert set(changed) == set(DIAGNOSTIC_PATHS) and len(changed) == 2
    for path in DIAGNOSTIC_PATHS:
        assert blob((diagnostic / path).read_bytes()) == git(diagnostic, "rev-parse", "HEAD:" + path)
    assert not git(diagnostic, "status", "--porcelain", "--untracked-files=no")
    output = workspace / "owner-binding-results"
    assert not output.exists()
    output.mkdir()
    shallow24 = validate_checkout(source24, 24)
    shallow23 = validate_checkout(source23, 23)
    assert shallow24 != shallow23
    (output / "actual-depth24-shallow.txt").write_bytes(shallow24)
    (output / "actual-depth23-shallow.txt").write_bytes(shallow23)
    parents = {}
    for name in COMMAND_NAMES:
        path = output / ("parent-" + name)
        path.write_bytes(b"UNCHANGED_PARENT_COMMAND_FILE\n")
        parents[name] = path
    environment = dict(os.environ)
    environment["GITHUB_SHA"] = PRODUCER
    for name, path in parents.items():
        environment[name] = str(path)
    results = []

    def reset(repo):
        destination = repo / "carr-library/owner-install-results"
        if destination.exists():
            assert destination.is_dir() and not destination.is_symlink()
            assert {p.name for p in destination.iterdir()} <= EVIDENCE_NAMES
            for path in destination.iterdir():
                assert path.is_file() and not path.is_symlink()
                path.unlink()
            destination.rmdir()
        return destination

    def execute(label, repo, expected):
        evidence = reset(repo)
        log = output / (label + ".log")
        native_env = dict(environment)
        native_env["GITHUB_WORKSPACE"] = str(repo)
        started = time.monotonic()
        with log.open("wb") as stream:
            result = subprocess.run(
                ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-File", str(repo / BINDING)],
                cwd=repo / "carr-library", env=native_env, stdout=stream, stderr=subprocess.STDOUT,
                timeout=180)
        seconds = round(time.monotonic() - started, 3)
        row = {"label": label, "expected": expected, "exit_code": result.returncode,
               "seconds": seconds, "log": log.name,
               "log_sha256": hashlib.sha256(log.read_bytes()).hexdigest()}
        for path in parents.values():
            assert path.read_bytes() == b"UNCHANGED_PARENT_COMMAND_FILE\n"
        registered = git(repo, "worktree", "list", "--porcelain")
        assert registered.count("worktree ") == 1, registered
        if expected == "PASS":
            assert result.returncode == 0, (label, log.read_text(encoding="utf-8", errors="replace")[-2000:])
            receipt = json.loads((evidence / "focused-source-binding.json").read_bytes())
            assert receipt["status"] == "SOURCE_BOUND"
            assert receipt["producer_commit"] == PRODUCER and receipt["producer_tree"] == TREE
            assert receipt["composed_parent"] == SOURCE
            assert receipt["source_collection"]["status"] == "HISTORICAL_ONLY_NOT_CURRENT_EXECUTION"
            assert receipt["historical_execution"] == "NOT_TRANSFERRED"
            assert receipt["current_native_execution"] == "NOT_RUN"
            repair = receipt["fixture_successor"]
            assert repair["historical_command_files"] == "PRIVATE_EMPTY_UNCHANGED"
            assert repair["historical_worktree"] == "OWNED_DETACHED_REMOVED"
            assert len(receipt["production_files"]) == 566
            assert len(receipt["source_pins"]) == 2618
            assert receipt["focused_modules"] == 69 and receipt["focused_expected_cases"] == 3441
            assert seconds < 180
            row["binding_sha256"] = hashlib.sha256((evidence / "focused-source-binding.json").read_bytes()).hexdigest()
        else:
            assert result.returncode != 0, label
            assert not (evidence / "focused-source-binding.json").exists(), label
        if evidence.exists():
            for path in evidence.iterdir():
                assert path.name in EVIDENCE_NAMES and path.is_file() and not path.is_symlink()
                (output / (label + "-" + path.name)).write_bytes(path.read_bytes())
        results.append(row)
        print(json.dumps(row, sort_keys=True), flush=True)

    execute("positive-real-Windows-depth24", source24, "PASS")
    saved_sha = os.environ["GITHUB_SHA"]
    os.environ["GITHUB_SHA"] = PRODUCER
    try:
        namespace = runpy.run_path(str(source24 / RUNNER), run_name="_independent_focused_runner")
        accepted = namespace["source_binding"](source24 / "carr-library")
        assert accepted["producer_commit"] == PRODUCER and accepted["composed_parent"] == SOURCE
    finally:
        os.environ["GITHUB_SHA"] = saved_sha

    fixture = source24 / "carr-library/tests/packaging/test_ci_check.py"
    before = fixture.read_bytes()
    try:
        fixture.write_bytes(before + b"\n# deliberate qualification mutation\n")
        execute("negative-fixture-byte", source24, "REFUSE")
    finally:
        fixture.write_bytes(before)

    workflow = source24 / WORKFLOW
    before = workflow.read_bytes()
    assert before.count(b"    timeout-minutes: 240\n") == 1
    try:
        workflow.write_bytes(before.replace(b"    timeout-minutes: 240\n", b"    timeout-minutes: 241\n"))
        execute("negative-workflow-budget", source24, "REFUSE")
    finally:
        workflow.write_bytes(before)

    runner = source24 / RUNNER
    before = runner.read_bytes()
    try:
        runner.write_bytes(before + b"\n# deliberate qualification mutation\n")
        execute("negative-runner-postimage", source24, "REFUSE")
    finally:
        runner.write_bytes(before)

    execute("negative-real-Windows-depth23", source23, "REFUSE")
    execute("restored-positive-real-Windows-depth24", source24, "PASS")
    for repo in (diagnostic, source24, source23):
        assert not git(repo, "status", "--porcelain", "--untracked-files=no")
    report = {
        "schema": "resonance.actual-Windows-owner-control-diagnostic/1",
        "status": "PASS", "diagnostic": diagnostic_sha, "producer": PRODUCER, "producer_tree": TREE,
        "source": SOURCE, "controls": CONTROLS, "results": results,
        "actual_windows": platform.platform(), "python": sys.version,
        "github_run_id": os.environ["GITHUB_RUN_ID"], "github_run_attempt": os.environ["GITHUB_RUN_ATTEMPT"],
        "historical_original_binder": "EXECUTED_UNCHANGED_IN_REAL_DETACHED_WORKTREE",
        "historical_command_files": "PRIVATE_EMPTY_UNCHANGED",
        "parent_command_files": "UNCHANGED", "owned_worktrees": "UNREGISTERED",
        "focused_runner_current_binding": "PASS",
        "historical_runtime_execution": "NOT_TRANSFERRED",
        "product_native_execution": "NOT_RUN",
        "final_owner_ref_advanced": False,
        "scope": "INACTIVE_0327_CONTROL_BINDING_ONLY_NOT_CURRENT_PRODUCT_RELEASE",
    }
    raw = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (output / "control-diagnostic-receipt.json").write_bytes(raw)
    print(json.dumps({"status": "PASS", "receipt_sha256": hashlib.sha256(raw).hexdigest(),
                      "producer": PRODUCER, "source": SOURCE, "final_owner_ref_advanced": False}), flush=True)


if __name__ == "__main__":
    main()
