"""Exercise the prepared controls in genuine isolated shallow Git checkouts."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import time

SOURCE = "a78d77b32ff54dd135ecddcf4c07fbbd10ec2f81"
CONTROL_PATHS = (".github/scripts/canonical_product_source_binding.ps1",
                 ".github/scripts/run_canonical_focused_cohort.py",
                 ".github/workflows/resonance-owner-install.yml")
PREFIX = "$binding = @'\n"
SUFFIX = "\n'@\n$binding | python -I -B -X utf8 -\nif ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n"


def cmd(args, cwd=None, *, env=None, data=None):
    return subprocess.check_output(args, cwd=cwd, env=env, input=data, stderr=subprocess.STDOUT)


def git(repo, *args, **kwargs):
    return cmd(["git", "-C", str(repo), *args], **kwargs).decode("utf-8").strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--producer", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    args = parser.parse_args()
    # Restrict Git's memory/cache resource use for this isolated proof only.
    # Preserve any existing environment config entries and all binding checks.
    resource_options = (
        ("core.deltaBaseCacheLimit", "0"),
        ("core.packedGitLimit", "32m"),
        ("core.packedGitWindowSize", "16m"),
        ("pack.threads", "1"),
        ("checkout.workers", "1"),
        ("core.preloadindex", "false"),
    )
    existing = int(os.environ.get("GIT_CONFIG_COUNT", "0"))
    for offset, (key, value) in enumerate(resource_options, existing):
        os.environ["GIT_CONFIG_KEY_" + str(offset)] = key
        os.environ["GIT_CONFIG_VALUE_" + str(offset)] = value
    os.environ["GIT_CONFIG_COUNT"] = str(existing + len(resource_options))
    output = args.output.resolve()
    assert not output.exists()
    output.mkdir(parents=True)
    setup_log = output / "git-setup-original.log"
    producer = args.producer
    assert producer == "03f115a8bd8fd4909947579bd12a1bf4aec1a66a"
    remote = git(args.repo, "config", "--get", "remote.origin.url")
    assert remote and "\n" not in remote
    controls = {}
    for path in CONTROL_PATHS:
        raw = (args.prepared / path).read_bytes()
        digest = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        controls[path] = {"blob": digest, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
    snapshot = output / "depth35"

    def setup(command):
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
        # Keep the actual Git output without exposing a configured remote's credentials.
        with setup_log.open("ab") as stream:
            stream.write(result.stdout.replace(remote.encode(), b"<configured repository remote>"))
        if result.returncode:
            raise RuntimeError("Git setup failed; see retained setup log")

    setup(["git", "clone", "--no-checkout", "--no-tags", "--depth=35", "--filter=blob:none",
           "--revision=" + producer, "--config", "core.autocrlf=false", remote, str(snapshot)])
    setup(["git", "-C", str(snapshot), "checkout", "--detach", producer])
    root_tree = git(snapshot, "rev-parse", "HEAD^{tree}")
    assert root_tree == "31e96bce9e6f88237d7bd745a972dbb9137f5b53"
    for path, row in controls.items():
        assert git(snapshot, "rev-parse", producer + ":" + path) == row["blob"]
        assert (snapshot / path).read_bytes() == (args.prepared / path).read_bytes()
    assert git(snapshot, "rev-parse", "--is-shallow-repository") == "true"
    assert git(snapshot, "rev-parse", "HEAD") == producer
    assert git(snapshot, "show", "-s", "--format=%P", "HEAD") == SOURCE
    real_env = dict(os.environ)
    real_env["GITHUB_SHA"] = producer
    real_env["GITHUB_WORKSPACE"] = str(snapshot)
    real_env["RUNNER_TEMP"] = str(output / "runtime-tmp")
    Path(real_env["RUNNER_TEMP"]).mkdir()
    sentinel_paths = {}
    for name in ("GITHUB_ENV", "GITHUB_OUTPUT", "GITHUB_PATH", "GITHUB_STEP_SUMMARY", "GITHUB_STATE"):
        path = output / ("parent-" + name)
        path.write_bytes(b"UNCHANGED_PARENT_COMMAND_FILE\n")
        sentinel_paths[name] = path
        real_env[name] = str(path)
    binding_raw = (snapshot / CONTROL_PATHS[0]).read_bytes()
    text = binding_raw.decode("utf-8")
    assert text.startswith(PREFIX) and text.endswith(SUFFIX)
    body = text[len(PREFIX):-len(SUFFIX)].encode("utf-8")
    evidence = snapshot / "carr-library/owner-install-results"
    known = {"focused-source-binding.json", "historical-7acd-focused-source-binding.json",
             "historical-7acd-binding-original.log"}
    results = []

    def reset():
        if evidence.exists():
            assert {p.name for p in evidence.iterdir()} <= known
            for path in evidence.iterdir():
                assert path.is_file() and not path.is_symlink()
                path.unlink()
            evidence.rmdir()

    def run(label, expected):
        reset()
        log = output / (label + ".log")
        started = time.monotonic()
        with log.open("wb") as stream:
            result = subprocess.run([str(args.python), "-I", "-B", "-X", "utf8", "-"], input=body,
                                    cwd=snapshot / "carr-library", env=real_env,
                                    stdout=stream, stderr=subprocess.STDOUT, timeout=180)
        row = {"label": label, "exit_code": result.returncode, "expected": expected,
               "log": log.name, "log_sha256": hashlib.sha256(log.read_bytes()).hexdigest(),
               "seconds": round(time.monotonic() - started, 3)}
        for path in sentinel_paths.values():
            assert path.read_bytes() == b"UNCHANGED_PARENT_COMMAND_FILE\n"
        # Every historical detached worktree must have been unregistered.
        registered = git(snapshot, "worktree", "list", "--porcelain")
        assert registered.count("worktree ") == 1, registered
        if expected == "PASS":
            assert result.returncode == 0, log
            receipt = json.loads((evidence / "focused-source-binding.json").read_bytes())
            assert receipt["producer_commit"] == producer and receipt["composed_parent"] == SOURCE
            assert receipt["source_collection"]["status"] == "HISTORICAL_ONLY_NOT_CURRENT_EXECUTION"
            assert len(receipt["production_files"]) == 566 and len(receipt["source_pins"]) == 2638
            for name in known:
                if (evidence / name).exists():
                    destination = output / (label + "-" + name)
                    destination.write_bytes((evidence / name).read_bytes())
            row["receipt_sha256"] = hashlib.sha256((evidence / "focused-source-binding.json").read_bytes()).hexdigest()
        else:
            assert result.returncode != 0, log
            assert not (evidence / "focused-source-binding.json").exists(), log
            if (evidence / "historical-7acd-binding-original.log").exists():
                (output / (label + "-historical-original.log")).write_bytes(
                    (evidence / "historical-7acd-binding-original.log").read_bytes())
        results.append(row)
        print(json.dumps(row), flush=True)

    run("positive-depth35", "PASS")
    old_parent_sha = os.environ.get("GITHUB_SHA")
    os.environ["GITHUB_SHA"] = producer
    try:
        namespace = runpy.run_path(str(snapshot / CONTROL_PATHS[1]), run_name="_independent_focused_runner")
        accepted = namespace["source_binding"](snapshot / "carr-library")
        assert accepted["producer_commit"] == producer and accepted["composed_parent"] == SOURCE
    finally:
        if old_parent_sha is None:
            os.environ.pop("GITHUB_SHA", None)
        else:
            os.environ["GITHUB_SHA"] = old_parent_sha

    fixture = snapshot / "carr-library/tests/packaging/test_ci_check.py"
    original_fixture = fixture.read_bytes()
    try:
        fixture.write_bytes(original_fixture + b"\n# deliberate qualification mutation\n")
        run("negative-fixture-byte", "REFUSE")
    finally:
        fixture.write_bytes(original_fixture)

    workflow = snapshot / CONTROL_PATHS[2]
    original_workflow = workflow.read_bytes()
    assert original_workflow.count(b"    timeout-minutes: 240\n") == 1
    try:
        workflow.write_bytes(original_workflow.replace(b"    timeout-minutes: 240\n", b"    timeout-minutes: 241\n"))
        run("negative-workflow-budget", "REFUSE")
    finally:
        workflow.write_bytes(original_workflow)

    runner = snapshot / CONTROL_PATHS[1]
    original_runner = runner.read_bytes()
    try:
        runner.write_bytes(original_runner + b"\n# deliberate qualification mutation\n")
        run("negative-runner-postimage", "REFUSE")
    finally:
        runner.write_bytes(original_runner)

    shallow_before = (snapshot / ".git/shallow").read_bytes()
    setup(["git", "-C", str(snapshot), "fetch", "--no-tags", "--depth=2", "--filter=blob:none", remote, producer])
    assert git(snapshot, "rev-parse", "HEAD") == producer
    assert (snapshot / ".git/shallow").read_bytes() != shallow_before
    run("negative-real-depth2", "REFUSE")
    setup(["git", "-C", str(snapshot), "fetch", "--no-tags", "--depth=35", "--filter=blob:none", remote, producer])
    assert (snapshot / ".git/shallow").read_bytes() == shallow_before
    run("restored-positive-depth35", "PASS")
    assert not git(snapshot, "status", "--porcelain", "--untracked-files=no")
    report = {"schema": "resonance.actual-fixture-successor-control-proof/1",
              "status": "PASS", "source": SOURCE, "producer": producer, "producer_tree": root_tree,
              "controls": controls, "real_depth": 35, "real_shallow": True, "results": results,
              "focused_runner_current_binding": "PASS",
              "parent_command_files": "UNCHANGED", "owned_worktrees": "UNREGISTERED",
              "historical_execution": "NOT_TRANSFERRED",
              "actual_windows_product_execution": "NOT_RUN",
              "producer_kind": "PUBLIC_IMMUTABLE_CONTROL_CANDIDATE_NOT_RELEASE_QUALIFIED"}
    (output / "proof-receipt.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"receipt": str(output / "proof-receipt.json"),
                      "sha256": hashlib.sha256((output / "proof-receipt.json").read_bytes()).hexdigest()}), flush=True)


if __name__ == "__main__":
    main()
