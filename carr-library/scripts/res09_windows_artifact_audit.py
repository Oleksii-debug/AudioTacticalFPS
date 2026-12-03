"""Bind the original Actions artifact, then run the unchanged managed auditor."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def validate_metadata(metadata, *, artifact_id, run_id, source, digest):
    require(metadata["id"] == artifact_id and metadata["expired"] is False, "Wrong or expired artifact.")
    require(metadata["name"] == "res09-managed-windows-" + source, "Wrong artifact name.")
    require(metadata["workflow_run"]["id"] == run_id, "Wrong artifact workflow run.")
    require(metadata["workflow_run"]["head_sha"] == source, "Wrong artifact source.")
    require(metadata["digest"] == "sha256:" + digest, "Action/API artifact digest mismatch.")
    require(type(metadata["size_in_bytes"]) is int and 0 < metadata["size_in_bytes"] <= 64 * 1024 * 1024,
            "Artifact size is outside the transport bound.")


def validate_storage_target(target):
    parsed = urllib.parse.urlsplit(target)
    require(parsed.scheme == "https" and parsed.username is None and parsed.password is None
            and parsed.port in (None, 443) and parsed.hostname is not None
            and (parsed.hostname.endswith(".blob.core.windows.net")
                 or parsed.hostname.endswith(".githubusercontent.com")),
            "Unexpected signed artifact storage destination.")


def self_check():
    source, digest = "1" * 40, "2" * 64
    valid = dict(id=3, expired=False, name="res09-managed-windows-" + source,
                 workflow_run=dict(id=4, head_sha=source), digest="sha256:" + digest, size_in_bytes=123)
    expected = dict(artifact_id=3, run_id=4, source=source, digest=digest)
    validate_metadata(valid, **expected)
    rejected = 0
    mutations = [
        ("id", 5), ("expired", True), ("name", "wrong"),
        ("workflow_run", dict(id=5, head_sha=source)),
        ("workflow_run", dict(id=4, head_sha="3" * 40)),
        ("digest", "sha256:" + "3" * 64), ("size_in_bytes", 0),
        ("size_in_bytes", 64 * 1024 * 1024 + 1), ("size_in_bytes", True),
    ]
    for key, value in mutations:
        try:
            validate_metadata({**valid, key: value}, **expected)
        except RuntimeError:
            rejected += 1
        else:
            raise RuntimeError("Invalid artifact metadata was accepted: " + key)
    validate_storage_target("https://unit.blob.core.windows.net/path?signature=synthetic")
    validate_storage_target("https://unit.githubusercontent.com/path?signature=synthetic")
    for value in ("http://unit.blob.core.windows.net/path", "https://example.com/path",
                  "https://unit.blob.core.windows.net.evil.invalid/path",
                  "https://user@unit.blob.core.windows.net/path",
                  "https://unit.blob.core.windows.net:444/path"):
        try:
            validate_storage_target(value)
        except RuntimeError:
            rejected += 1
        else:
            raise RuntimeError("Invalid artifact redirect was accepted.")
    print(json.dumps(dict(schema="res09-artifact-transport-contract/1", status="PASS",
                          synthetic_valid_cases=3, synthetic_rejected_cases=rejected,
                          actual_download="NOT_RUN")))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, new_url):
        return None


def run(output):
    source = os.environ["GITHUB_SHA"]
    digest = os.environ["RES09_ORIGINAL_ARTIFACT_DIGEST"].removeprefix("sha256:")
    require(re.fullmatch("[0-9a-f]{40}", source) is not None, "Exact source SHA required.")
    require(re.fullmatch("[0-9a-f]{64}", digest) is not None, "Exact upload artifact digest required.")
    artifact_id, run_id = int(os.environ["RES09_ORIGINAL_ARTIFACT_ID"]), int(os.environ["GITHUB_RUN_ID"])
    require(artifact_id > 0 and run_id > 0, "Positive artifact and run IDs required.")
    repository = os.environ["GITHUB_REPOSITORY"]
    require(repository == "Oleksii-debug/AudioTacticalFPS", "Unexpected repository.")
    root = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    require(Path.cwd().resolve() == root, "Run the artifact audit from the repository root.")
    require(subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() == source,
            "Artifact source differs from the exact checkout.")
    output.mkdir(parents=True, exist_ok=False)
    api = f"https://api.github.com/repos/{repository}/actions/artifacts/{artifact_id}"
    headers = {"Authorization": "Bearer " + os.environ["GH_TOKEN"],
               "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    opener = urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(urllib.request.Request(api, headers=headers), timeout=30) as response:
            raw_metadata = response.read(2 * 1024 * 1024 + 1)
        require(len(raw_metadata) <= 2 * 1024 * 1024, "Oversized artifact metadata.")
        metadata = json.loads(raw_metadata)
        (output / "original-artifact-api.json").write_bytes(raw_metadata)
        validate_metadata(metadata, artifact_id=artifact_id, run_id=run_id, source=source, digest=digest)
        try:
            response = opener.open(urllib.request.Request(api + "/zip", headers=headers), timeout=30)
        except urllib.error.HTTPError as error:
            if error.code != 302:
                raise RuntimeError("Artifact redirect request failed with HTTP " + str(error.code)) from None
            target = error.headers["Location"]
        else:
            response.close()
            raise RuntimeError("Artifact API did not return the expected storage redirect.")
        validate_storage_target(target)
        # No GitHub Authorization header is sent to signed storage.
        with opener.open(urllib.request.Request(target), timeout=60) as response:
            archive = response.read(metadata["size_in_bytes"] + 1)
    except urllib.error.HTTPError as error:
        raise RuntimeError("Artifact read failed with HTTP " + str(error.code)) from None
    require(len(archive) == metadata["size_in_bytes"], "Downloaded artifact size differs from API.")
    require(hashlib.sha256(archive).hexdigest() == digest, "Downloaded original artifact SHA256 differs.")
    archive_path = output / "original-evidence.zip"
    archive_path.write_bytes(archive)
    binding = dict(schema="res09-managed-windows-original-artifact/1", status="ORIGINAL_ARTIFACT_BOUND",
                   source_commit=source, workflow_run_id=run_id, artifact_id=artifact_id,
                   artifact_name=metadata["name"], size_in_bytes=len(archive),
                   upload_action_sha256=digest, api_sha256=metadata["digest"],
                   downloaded_sha256=hashlib.sha256(archive).hexdigest(),
                   scope="Original uploaded Actions ZIP downloaded and checked against action output and API",
                   linguistic_quality="NOT_REVIEWED", human_review="NOT_RUN", distribution="NOT_CLEARED")
    (output / "original-artifact-binding.json").write_text(json.dumps(binding, indent=2) + "\n", encoding="utf-8")
    auditor = root / "carr-library/scripts/res09_historical_audit/audit_managed.py"
    entry = ("import pathlib,runpy,sys; p=pathlib.Path(sys.argv[1]); "
             "sys.path[:0]=[str(p/'carr-library/src'),str(p/'carr-library'),str(p/'carr-library/scripts')]; "
             "sys.argv=[str(p/'carr-library/scripts/res09_historical_audit/audit_managed.py'),sys.argv[2]]; "
             "runpy.run_path(sys.argv[0],run_name='__main__')")
    environment = dict(os.environ, SOURCE_SHA=source, ARTIFACT_SHA256=digest, ARTIFACT_PLATFORM="windows")
    environment.pop("GH_TOKEN", None)
    environment.pop("GITHUB_TOKEN", None)
    log = output / "managed-artifact-audit.log"
    with log.open("wb") as stream:
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", entry,
                                 str(root), str(archive_path)], cwd=root, env=environment,
                                stdout=stream, stderr=subprocess.STDOUT)
    raw_log = log.read_bytes()
    text = raw_log.decode("utf-8")
    print("ORIGINAL_ARTIFACT_BOUND " + json.dumps(binding, sort_keys=True), flush=True)
    print(text, end="" if text.endswith("\n") else "\n", flush=True)
    require(result.returncode == 0, "The unchanged managed artifact auditor failed.")
    require(sum(line.startswith("QUALITY_ROW ") for line in text.splitlines()) == 64,
            "The original artifact did not produce exactly 64 quality rows.")
    (output / "audit-output.sha256").write_text(hashlib.sha256(raw_log).hexdigest() + "\n", encoding="ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-check", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.self_check:
        self_check()
    else:
        require(args.output is not None, "An audit output directory is required.")
        run(args.output.resolve())
