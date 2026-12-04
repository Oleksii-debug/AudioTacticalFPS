"""Qualify only three complete provider transport source modules; never build the app."""
from __future__ import annotations

import argparse
import base64
from collections import Counter
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys

CONTROL = Path(__file__).resolve().parents[1]
MANIFEST_SHA256 = "f39f1607c50756e50800a08ded9fa6b43d255f4e9d765a92f115fdb23630e1de"
CHECKED = ("src", "bootstrap", "scripts", "tests", "packaging", "pyproject.toml",
           "docs/reference/kx47/studio-fixture")
ORIGINALS = ("controller.json", "dependencies.json", "identity-before.json",
             "offline.log", "loopback.log", "identity-after.json", "conclusion.json")


def git(root, *args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=root,
                                   timeout=30, text=True, encoding="utf-8").strip()


def read(path, limit):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise RuntimeError("A qualification input must be a direct regular file.")
    with path.open("rb") as stream:
        value = stream.read(limit + 1)
    if len(value) > limit:
        raise RuntimeError("A qualification input exceeded its fixed byte bound.")
    return value


def save(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=True, indent=2)
        stream.write("\n")


def identity(project, control_commit):
    raw = read(CONTROL / "tests/provider_deadline_source.json", 16384)
    if hashlib.sha256(raw).hexdigest() != MANIFEST_SHA256:
        raise RuntimeError("The fixed focused-source manifest changed.")
    manifest = json.loads(raw)
    expected = manifest["product"]
    if (not re.fullmatch(r"[0-9a-f]{40}", control_commit)
            or git(CONTROL, "rev-parse", "HEAD") != control_commit
            or platform.python_version() != "3.11.18" or sys.maxsize <= 2**32
            or not sys.flags.isolated):
        raise RuntimeError("Wrong exact control commit or isolated CPython 3.11.18 x64.")
    observed = dict(commit=git(project, "rev-parse", "HEAD"),
                    tree=git(project, "rev-parse", "HEAD^{tree}"),
                    source_tree=git(project, "rev-parse", "HEAD:carr-library/src"),
                    bootstrap_tree=git(project, "rev-parse", "HEAD:carr-library/bootstrap"),
                    ci_check_blob=git(project, "rev-parse", "HEAD:carr-library/scripts/ci_check.py"))
    if observed != expected:
        raise RuntimeError("Wrong exact uninstalled product source.")
    for root in (CONTROL, project):
        if git(root.parent, "status", "--porcelain=v1", "--untracked-files=all",
               "--ignored=matching", "--", *("carr-library/" + name for name in CHECKED)):
            raise RuntimeError("Executable source inventory contains changed or extra files.")
    try:
        metadata.distribution("universal-research-library")
    except metadata.PackageNotFoundError:
        pass
    else:
        raise RuntimeError("The focused source job must not install the application.")
    versions = {name: metadata.version(name) for name in manifest["dependencies"]}
    if versions != manifest["dependencies"]:
        raise RuntimeError("The exact source-test dependency versions changed.")
    checked = []
    for item in manifest["inputs"]:
        path = project / item["path"]
        data = read(path, item["bytes"])
        blob = hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()
        if (len(data) != item["bytes"] or blob != item["git_blob"]
                or hashlib.sha256(data).hexdigest() != item["sha256"]):
            raise RuntimeError("A selected source input changed: " + item["path"])
        compile(data, str(path), "exec")
        checked.append(dict(item, compiled=True))
    return manifest, dict(product=observed, control_commit=control_commit,
                          python=sys.version, executable=str(Path(sys.executable).resolve()),
                          platform=sys.platform, dependencies=versions, inputs=checked,
                          application_build="NOT_RUN", application_install="NOT_RUN")


def validate_logs(evidence, manifest):
    actual, verdicts = [], []
    pattern = re.compile(r"^(tests/(?:e2e|loopback)/.+?)\s+(PASSED|FAILED|SKIPPED|XFAIL|XPASS|ERROR)(?:\s|$)",
                         re.MULTILINE)
    verdict = re.compile(r"^(PASS|FAIL): (tests/[^\s:]+\.py): junit_passed=(\d+), "
                         r"failed=(\d+), skipped=(\d+), pytest_exit=(-?\d+), elapsed_seconds=([0-9.]+)\r?$",
                         re.MULTILINE)
    for name, suites in (("offline.log", 2), ("loopback.log", 1)):
        text = read(evidence / name, 2 * 1024**2).decode("utf-8", "strict")
        actual.extend(pattern.findall(text))
        verdicts.extend(verdict.findall(text))
        if len(re.findall(r"^Required suites complete: " + str(suites)
                          + r"; passed=" + str(suites) + r"; failed=0\r?$", text, re.MULTILINE)) != 1:
            raise RuntimeError("A complete required-suite invocation did not pass: " + name)
    expected = [(node, "PASSED") for module in manifest["modules"] for node in module["node_ids"]]
    if Counter(actual) != Counter(expected) or len(actual) != 17:
        raise RuntimeError("The exact 17 parent test nodes did not all pass once.")
    required = {module["path"]: len(module["node_ids"]) for module in manifest["modules"]}
    if len(verdicts) != len(required) or len({row[1] for row in verdicts}) != len(required):
        raise RuntimeError("The three complete-module verdicts are absent or duplicated.")
    for status, path, passed, failed, skipped, code, elapsed in verdicts:
        if (status != "PASS" or path not in required or int(passed) != required[path]
                or failed != "0" or skipped != "0" or code != "0"):
            raise RuntimeError("A complete source module failed or omitted required execution.")
    return dict(parent_nodes=actual, module_verdicts=verdicts, expected_nodes=17, modules=3)


def originals(evidence):
    total = 0
    for name in ORIGINALS:
        path = evidence / name
        if not path.exists():
            print("PROVIDER_DEADLINE_ORIGINAL " + json.dumps(dict(event="missing", path=name)), flush=True)
            continue
        data = read(path, 2 * 1024**2)
        total += len(data)
        if total > 4 * 1024**2:
            raise RuntimeError("The retained focused originals exceeded their combined byte bound.")
        digest = hashlib.sha256(data).hexdigest()
        chunks = (len(data) + 6143) // 6144
        print("PROVIDER_DEADLINE_ORIGINAL " + json.dumps(dict(
            event="start", path=name, bytes=len(data), sha256=digest, chunks=chunks)), flush=True)
        for index, offset in enumerate(range(0, len(data), 6144)):
            print("PROVIDER_DEADLINE_ORIGINAL " + json.dumps(dict(
                event="data", path=name, index=index,
                base64=base64.b64encode(data[offset:offset + 6144]).decode("ascii"))), flush=True)
        print("PROVIDER_DEADLINE_ORIGINAL " + json.dumps(dict(
            event="end", path=name, bytes=len(data), sha256=digest, chunks=chunks)), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("before", "after"), required=True)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--control-commit", required=True)
    args = parser.parse_args()
    project, evidence = args.project.resolve(strict=True), args.evidence.resolve(strict=True)
    first = None
    conclusion = dict(status="FAIL", product_build="NOT_RUN", product_install="NOT_RUN",
                      full_composed_source="NOT_RUN")
    try:
        manifest, observed = identity(project, args.control_commit)
        save(evidence / ("identity-" + args.phase + ".json"), observed)
        if args.phase == "after":
            before = json.loads(read(evidence / "identity-before.json", 65536))
            if before != observed:
                raise RuntimeError("Exact source identities changed across the owned test processes.")
            outcomes = {name: os.environ.get(name, "") for name in
                        ("ADMISSION_OUTCOME", "OFFLINE_OUTCOME", "LOOPBACK_OUTCOME")}
            if set(outcomes.values()) != {"success"}:
                raise RuntimeError("A required source workflow step did not succeed.")
            conclusion.update(status="PASS", outcomes=outcomes, **validate_logs(evidence, manifest))
    except BaseException as error:
        first = error
        conclusion["error"] = type(error).__name__ + ": " + str(error)
    finally:
        if args.phase == "after":
            try:
                save(evidence / "conclusion.json", conclusion)
                originals(evidence)
            except BaseException as error:
                if first is None:
                    first = error
                else:
                    first.add_note("Retaining source originals also failed: " + type(error).__name__)
    if first is not None:
        raise first
    print("Focused provider source " + args.phase + " completed.", flush=True)


if __name__ == "__main__":
    main()
