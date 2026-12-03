"""Require the exact Windows managed-runtime qualification before final builds.

This gate consumes GitHub's terminal result for one immutable source/workflow.
It never substitutes source tests for actual model inference or linguistic review.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import time
import urllib.request

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
REPOSITORY_ID = 1341777614
RUN_ID = 47044628955
RUN_ATTEMPT = 1
WORKFLOW_ID = 439088813
QUALIFIED_COMMIT = "9a83204d008a5c5dc6089048b2345e848cb3daf8"
QUALIFIED_BRANCH = "res09/managed-windows-finalization-20261203"
WORKFLOW_PATH = ".github/workflows/res09-managed-windows.yml"
WORKFLOW_BLOB = "4b33c96fcc4359f4994b71612fe46b3b907db662"
TREE_PINS = {
    "carr-library/src": "f3b33108f500ee0342c8ccfaffd505448d40eb3e",
    "carr-library/bootstrap": "f0122ae5349f55ccf39137ca85961e230bfc2212",
    "carr-library/packaging": "6327c0bcd79b79995be9acca68c59f1f9249a213",
}
FILE_PINS = {
    "carr-library/scripts/res09_managed_runtime_probe.py": "4333a74aa225e7a716d16b3c9e3aa7a9c7419faa",
    "carr-library/scripts/res09_local_runtime_probe.py": "48dfc841f65baae52cedc31f51641d00eeddbe2f",
    "carr-library/scripts/res09_quality_cases.py": "d77768b0b158f978cb94d514e5902cb31966c126",
    "carr-library/scripts/res09_historical_audit/audit_managed.py": "0cfc905ae0a62c52fb1bcc8c0e195bfef49fd5d2",
    "carr-library/scripts/res09_windows_runtime_modules.py": "d44c0b1fc966141dd27e69fd63c99316008e3b33",
    "carr-library/scripts/res09_windows_artifact_audit.py": "423fdcd18b8002a5b944723b9b319c57d423c9ef",
    "carr-library/scripts/res09_windows_boundary.ps1": "c2458f5b3bace99d45c0fb409746bc9be4d17916",
    "carr-library/scripts/ci_check.py": "67040641bca70f7dcaa75b9c1e83bd305e929f6c",
    "carr-library/pyproject.toml": "af9a5c2571cb9577740fdaacc2d67e560893ecf0",
    "carr-library/.gitattributes": "9f82225a0a9443c12c23170c7c4fb71784bbbb39"
}
REQUIRED_STEPS = [
    "Prepare the pinned interpreter and native supplement fixture",
    "Prepare the exact accepted source-test dependencies and validate the helpers",
    "Require complete source and owned loopback contracts under the actual boundary before model setup",
    "Run the explicit product setup against the exact public model and wheels",
    "Qualify actual owned inference and restart with verified private DLL origins",
    "Bind actual Windows evidence without a product or quality release verdict",
    "Preserve the actual logs and receipts on every outcome",
    "Download and independently bind this original Actions artifact and print all 64 quality rows",
    "Preserve the separately bound original archive and audit output"
]
ARTIFACT_NAMES = {
    "res09-managed-windows-" + QUALIFIED_COMMIT,
    "res09-managed-windows-audit-" + QUALIFIED_COMMIT,
}
MAX_WAIT_SECONDS = 900
API_LIMIT = 2 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def positive_integer(value):
    return type(value) is int and value > 0


def validate_run(run):
    require(isinstance(run, dict), "Missing workflow run.")
    expected = dict(id=RUN_ID, run_attempt=RUN_ATTEMPT, workflow_id=WORKFLOW_ID,
                    head_sha=QUALIFIED_COMMIT, head_branch=QUALIFIED_BRANCH,
                    path=WORKFLOW_PATH, event="push")
    for key, value in expected.items():
        require(type(run.get(key)) is type(value) and run[key] == value,
                "Qualification run identity differs: " + key)
    for key in ("repository", "head_repository"):
        require(isinstance(run.get(key), dict) and
                run[key].get("full_name") == REPOSITORY and
                run[key].get("id") == REPOSITORY_ID,
                "Qualification repository identity differs.")
    status = run.get("status")
    if status == "completed":
        require(run.get("conclusion") == "success",
                "The exact Windows qualification did not succeed.")
        return True
    require(status in {"queued", "in_progress", "waiting", "pending", "requested"} and
            run.get("conclusion") is None, "Invalid nonterminal qualification state.")
    return False


def validate_jobs(payload):
    require(isinstance(payload, dict) and payload.get("total_count") == 1 and
            isinstance(payload.get("jobs"), list) and len(payload["jobs"]) == 1,
            "Expected the one complete managed Windows job.")
    job = payload["jobs"][0]
    require(isinstance(job, dict) and positive_integer(job.get("id")) and
            job.get("run_id") == RUN_ID and job.get("run_attempt") == RUN_ATTEMPT and
            job.get("head_sha") == QUALIFIED_COMMIT and
            job.get("head_branch") == QUALIFIED_BRANCH and
            job.get("name") == "managed-windows" and
            job.get("status") == "completed" and job.get("conclusion") == "success",
            "The successful managed Windows job does not bind the qualified run.")
    steps = job.get("steps")
    require(isinstance(steps, list), "Missing actual qualification steps.")
    for name in REQUIRED_STEPS:
        matches = [step for step in steps if isinstance(step, dict) and step.get("name") == name]
        require(len(matches) == 1 and matches[0].get("status") == "completed" and
                matches[0].get("conclusion") == "success",
                "A mandatory model, boundary, original upload or 64-row audit step did not succeed: " + name)
    return dict(id=job["id"], run_attempt=job["run_attempt"], name=job["name"],
                required_steps=list(REQUIRED_STEPS))


def validate_artifacts(payload):
    require(isinstance(payload, dict) and payload.get("total_count") == 2 and
            isinstance(payload.get("artifacts"), list) and len(payload["artifacts"]) == 2,
            "Expected both original and independently audited artifacts.")
    artifacts = payload["artifacts"]
    require(all(isinstance(item, dict) for item in artifacts), "Malformed artifact metadata.")
    require({item.get("name") for item in artifacts} == ARTIFACT_NAMES,
            "Qualification artifact names differ.")
    require(all(positive_integer(item.get("id")) for item in artifacts) and
            len({item["id"] for item in artifacts}) == 2, "Invalid artifact identifiers.")
    receipts = []
    for item in artifacts:
        require(item.get("expired") is False and positive_integer(item.get("size_in_bytes")) and
                isinstance(item.get("digest"), str) and
                re.fullmatch(r"sha256:[0-9a-f]{64}", item["digest"]) is not None,
                "Original or audited evidence is expired, empty or lacks its SHA-256.")
        identity = item.get("workflow_run")
        require(isinstance(identity, dict) and identity.get("id") == RUN_ID and
                identity.get("head_sha") == QUALIFIED_COMMIT and
                identity.get("head_branch") == QUALIFIED_BRANCH and
                identity.get("repository_id") == REPOSITORY_ID and
                identity.get("head_repository_id") == REPOSITORY_ID,
                "An artifact belongs to a different run or source.")
        receipts.append({key: item[key] for key in
                         ("id", "name", "size_in_bytes", "digest", "created_at", "expires_at")})
    return sorted(receipts, key=lambda item: item["name"])


def git(root, *args):
    completed = subprocess.run(["git", "-C", str(root), *args], check=True,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    return completed.stdout


def verify_file(root, relative, expected):
    logical = PurePosixPath(relative)
    require(not logical.is_absolute() and bool(logical.parts) and
            all(part not in {"", ".", ".."} for part in logical.parts) and
            "\\" not in relative and ":" not in relative, "Invalid tracked source path.")
    path = root.joinpath(*logical.parts)
    cursor = path
    while cursor != root:
        require(not cursor.is_symlink(), "Source symlinks cannot qualify exact checked-out bytes.")
        cursor = cursor.parent
    require(path.is_file() and path.resolve().is_relative_to(root),
            "A required source file is absent or outside the checkout.")
    before = path.stat()
    digest = hashlib.sha1(b"blob " + str(before.st_size).encode("ascii") + b"\0",
                          usedforsecurity=False)
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    after = path.stat()
    require((before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns) and
            digest.hexdigest() == expected, "Checked-out bytes differ from qualified Git blob: " + relative)
    return dict(path=relative, bytes=after.st_size, git_blob=expected)


def verify_checkout(root, source):
    root = root.resolve()
    require(re.fullmatch(r"[0-9a-f]{40}", source) is not None,
            "Missing exact final event commit.")
    require(git(root, "rev-parse", "HEAD").decode("ascii").strip() == source,
            "Final checkout does not match the event commit.")
    for path, expected in {**TREE_PINS, **FILE_PINS, WORKFLOW_PATH: WORKFLOW_BLOB}.items():
        require(git(root, "rev-parse", "HEAD:" + path).decode("ascii").strip() == expected,
                "Qualified committed source or fixture differs: " + path)
    # Source has -text attributes. Compare its actual bytes, including all pins,
    # bootstrap and packaging helpers. The workflow executes from GitHub's commit;
    # its Git blob above, not Windows' optional checkout line endings, binds it.
    paths = [*TREE_PINS, *FILE_PINS]
    entries = git(root, "ls-tree", "-r", "-z", "HEAD", "--", *paths).split(b"\0")
    records = []
    for entry in entries:
        if not entry:
            continue
        metadata, path_bytes = entry.split(b"\t", 1)
        mode, kind, oid = metadata.decode("ascii").split(" ")
        require(mode == "100644" and kind == "blob", "Unexpected source tree object.")
        records.append(verify_file(root, path_bytes.decode("utf-8"), oid))
    require(records and len({row["path"] for row in records}) == len(records),
            "Missing or repeated source entries.")
    # Reject added importable source beside the committed code. Normal caches and
    # wheel metadata produced by source qualification are not executable inputs.
    tracked = {row["path"] for row in records}
    suffixes = {".py", ".pyw", ".pyc", ".pyo", ".pyd", ".dll", ".so"}
    for folder in ("carr-library/src", "carr-library/bootstrap"):
        for path in (root / folder).rglob("*"):
            if "__pycache__" in path.parts:
                continue
            if path.is_file() and path.suffix.casefold() in suffixes:
                require(path.relative_to(root).as_posix() in tracked,
                        "Untracked importable source cannot inherit qualification.")
    encoded = json.dumps(sorted(records, key=lambda row: row["path"]),
                         sort_keys=True, separators=(",", ":")).encode("utf-8")
    return dict(commit=source, qualified_commit=QUALIFIED_COMMIT,
                trees=TREE_PINS, files=FILE_PINS, workflow_blob=WORKFLOW_BLOB,
                checked_out_files=len(records),
                checked_out_inventory_sha256=hashlib.sha256(encoded).hexdigest())


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def api_json(suffix, token, deadline):
    require(suffix in {"", "/jobs?filter=latest&per_page=100", "/artifacts?per_page=100"},
            "Unexpected qualification API route.")
    remaining = deadline - time.monotonic()
    require(remaining > 0, "Bounded qualification wait expired.")
    request = urllib.request.Request(
        f"https://api.github.com/repos/{REPOSITORY}/actions/runs/{RUN_ID}{suffix}",
        headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "resonance-prebuild-qualification"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(request, timeout=min(30, remaining)) as response:
        data = response.read(API_LIMIT + 1)
    require(len(data) <= API_LIMIT, "Qualification API response exceeds its bound.")
    return json.loads(data)


def run_gate(root, source, output, token):
    require(bool(token), "The read-only Actions token is unavailable.")
    before = verify_checkout(root, source)
    deadline = time.monotonic() + MAX_WAIT_SECONDS
    while True:
        run = api_json("", token, deadline)
        if validate_run(run):
            break
        print(json.dumps(dict(status="WAITING", qualified_run=RUN_ID,
                              qualified_commit=QUALIFIED_COMMIT,
                              workflow_status=run["status"])), flush=True)
        remaining = deadline - time.monotonic()
        require(remaining > 0, "The exact qualification did not finish within the prebuild wait.")
        time.sleep(min(30, remaining))
    job = validate_jobs(api_json("/jobs?filter=latest&per_page=100", token, deadline))
    artifacts = validate_artifacts(api_json("/artifacts?per_page=100", token, deadline))
    require(validate_run(api_json("", token, deadline)), "Qualification changed during final binding.")
    after = verify_checkout(root, source)
    require(before == after, "Qualified source bytes changed while waiting.")
    receipt = dict(
        schema="resonance-prebuild-managed-qualification/1", status="PASS",
        observed_at=datetime.now(timezone.utc).isoformat(),
        final_commit=source, qualification_run=RUN_ID, qualification_attempt=RUN_ATTEMPT,
        qualification_workflow=WORKFLOW_ID, qualified_commit=QUALIFIED_COMMIT,
        source=after, job=job, artifacts=artifacts,
        scope="Exact Windows owned inference, restart, private DLL origins, runtime boundary and independent 64-row receipt audit",
        known_professional_quality="FAIL", human_review="NOT_RUN",
        human_nvda_acceptance="NOT_RUN", model_redistribution="NOT_CLEARED",
        application_build="NOT_RUN_BY_THIS_GATE")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True), flush=True)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    run_gate(root, os.environ.get("CARR_FINAL_EVENT_SHA", ""), args.output.resolve(),
             os.environ.get("GH_TOKEN", ""))


if __name__ == "__main__":
    main()
