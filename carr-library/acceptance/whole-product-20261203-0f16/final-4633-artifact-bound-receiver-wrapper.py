#!/usr/bin/env python3
"""Read-only verification of one retained, source-qualified standard installer.

Only same-repository GitHub GETs are permitted. The original API response bytes
are retained, and the exact reviewed offline verifier runs without its caller's
job token. No downloaded installer, model or archive member is executed or
extracted. Artifact pins must be filled from actual successful production.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import signal
import ssl
import subprocess
import sys
import time

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
API = "/repos/" + REPOSITORY
SOURCE_COMMIT = "4633cfb4791dc081e58efd66fd77a0ae21f1c521"
SOURCE_TREE = "e1bea9c1614ef31c2ca944059edf3dd816b3c79c"
PRODUCT_TREE = "0ba174f0a808e64ce0c01e3f812a0d1180893e4c"
RECEIVER_BLOB = "6da4ebb4eee858158e4043b9310278b4255936da"
TRANSPORT_SOURCE_BLOB = "ee7fbc4f5f44f8268d512828df5ce11ef2d53f2d"
# Filled from the actual four successful workflow registrations for this source.
RUNS = {"carr": 47244949850, "nvda": 47244949891,
        "voices": 47244949855, "editions": 47244949824}
SOURCE_BRANCH = "resonance/res02-complete-integrated-20261203-0f16"
# Populate only after independent observation of the actual retained artifact.
# Required keys: id, bytes, sha256, carr_run_attempt. None cannot authorize GET.
ARTIFACT_BINDING = {
    "id": 15797520786,
    "bytes": 664927224,
    "sha256": "3a969d622260bcbafbf513f696979760f6ed579fb1652d6a0368fd8af23f3026",
    "carr_run_attempt": 1
}

MAX_JSON = 2 * 1024 ** 2
MAX_ARCHIVE = 2 * 1024 ** 3 + 8 * 1024 ** 2
MAX_RECEIVER_OUTPUT = 4 * 1024 ** 2
TOTAL_SECONDS = 25 * 60
STORAGE_HOSTS = frozenset(("release-assets.githubusercontent.com", "objects.githubusercontent.com",
    "github-cloud.s3.amazonaws.com", "github-production-release-asset-2e65be.s3.amazonaws.com"))


def require(value, message):
    if not value:
        raise ValueError(message)


def decode(raw):
    def pairs(items):
        value = {}
        for key, item in items:
            require(key not in value, "Duplicate JSON field.")
            value[key] = item
        return value
    return json.loads(raw, object_pairs_hook=pairs)


def integer(value):
    return type(value) is int and value > 0


def checksum(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value) is not None


class GitHub:
    """One repository, GET only, explicit fresh unauthenticated redirect requests."""
    def __init__(self, token):
        require(type(token) is str and token and "\r" not in token and "\n" not in token,
                "Supply this repository's read-only job token for the selected storage provider.")
        self.token = token
        # This context does not enable environment-driven TLS key logging.
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.context.load_default_certs()

    def connect(self, host):
        return http.client.HTTPSConnection(host, context=self.context, timeout=60)

    def headers(self, binary=False):
        return {"Authorization": "Bearer " + self.token,
                "Accept": "application/octet-stream" if binary else "application/vnd.github+json",
                "Accept-Encoding": "identity", "X-GitHub-Api-Version": "2026-03-10",
                "User-Agent": "Resonance-MusicGen-read-only-acquisition"}

    def get(self, path):
        require(path.startswith(API + "/"), "Refusing another repository's metadata.")
        connection = self.connect("api.github.com")
        try:
            connection.request("GET", path, headers=self.headers())
            response = connection.getresponse()
            require(response.status == 200, "GitHub metadata GET failed with HTTP " + str(response.status) + ".")
            require(response.getheader("Content-Encoding") in (None, "identity"), "Encoded metadata is not accepted.")
            raw = response.read(MAX_JSON + 1)
            require(len(raw) <= MAX_JSON, "GitHub metadata exceeds its allowance.")
            return decode(raw)
        finally:
            connection.close()

    def download(self, path, destination, expected):
        from urllib.parse import urlsplit
        require(path.startswith(API + "/") and integer(expected["bytes"])
                and checksum(expected["sha256"]), "Refusing an unbound binary request.")
        connection = self.connect("api.github.com")
        try:
            # Actions archives negotiate a redirect; release assets request binary bytes.
            binary = path.startswith(API + "/releases/assets/")
            connection.request("GET", path, headers=self.headers(binary=binary))
            response = connection.getresponse()
            for _ in range(3):
                if response.status == 200:
                    break
                require(response.status in (301, 302, 303, 307, 308),
                        "GitHub binary GET failed with HTTP " + str(response.status) + ".")
                selected = urlsplit(response.getheader("Location") or "")
                host = selected.hostname or ""
                require(selected.scheme == "https"
                        and (host in STORAGE_HOSTS or host.endswith(".blob.core.windows.net"))
                        and selected.port in (None, 443) and selected.username is None
                        and selected.password is None and not selected.fragment,
                        "Binary redirect is outside reviewed HTTPS artifact storage.")
                connection.close()
                connection = self.connect(host)
                target = selected.path + ("?" + selected.query if selected.query else "")
                # Deliberately no bearer, cookies, referer or inherited API headers.
                connection.request("GET", target, headers={
                    "User-Agent": "Resonance-MusicGen-storage-read", "Accept-Encoding": "identity"})
                response = connection.getresponse()
            require(response.status == 200 and response.getheader("Content-Encoding") in (None, "identity"),
                    "Storage did not return complete unencoded binary bytes.")
            deadline, count, digest = time.monotonic() + 1200, 0, hashlib.sha256()
            with Path(destination).open("xb") as output:
                while True:
                    require(time.monotonic() < deadline, "Runtime acquisition exceeded its time budget.")
                    block = response.read(min(1024 ** 2, expected["bytes"] - count + 1))
                    if not block:
                        break
                    count += len(block)
                    require(count <= expected["bytes"], "Downloaded object exceeds its fixed byte count.")
                    require(shutil.disk_usage(output.name).free >= len(block) + 256 * 1024 ** 2,
                            "Runtime acquisition stopped to preserve free disk space.")
                    digest.update(block)
                    output.write(block)
                require(count == expected["bytes"] and digest.hexdigest() == expected["sha256"],
                        "Downloaded bytes differ from the source-pinned provider identity.")
                output.flush()
                os.fsync(output.fileno())
            return {"bytes": count, "sha256": digest.hexdigest()}
        finally:
            connection.close()


def blob_sha(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save_json(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


class RecordedGitHub(GitHub):
    """Retain every metadata response verbatim; binary redirect headers stay private."""
    def __init__(self, token, directory):
        super().__init__(token)
        self.directory = directory
        self.records = []

    def get(self, path, label):
        require(path.startswith(API + "/"), "Refusing another repository's metadata.")
        require(re.fullmatch("[a-z0-9-]+", label) is not None, "Unsafe API snapshot label.")
        connection = self.connect("api.github.com")
        try:
            connection.request("GET", path, headers=self.headers())
            response = connection.getresponse()
            require(response.getheader("Content-Encoding") in (None, "identity"),
                    "Encoded metadata is not accepted.")
            raw = response.read(MAX_JSON + 1)
            require(len(raw) <= MAX_JSON, "GitHub metadata exceeds its allowance.")
            name = label + ".json"
            with (self.directory / name).open("xb") as stream:
                stream.write(raw)
            self.records.append({"file": "api/" + name, "endpoint": path,
                                 "http_status": response.status, "bytes": len(raw),
                                 "sha256": hashlib.sha256(raw).hexdigest()})
            require(response.status == 200,
                    "GitHub metadata GET failed with HTTP " + str(response.status) + ".")
            return decode(raw)
        finally:
            connection.close()


def get_blob(client, expected, label):
    document = client.get(API + "/git/blobs/" + expected, label)
    require(document.get("sha") == expected and document.get("encoding") == "base64"
            and type(document.get("content")) is str, "Unexpected Git blob response.")
    raw = base64.b64decode("".join(document["content"].split()), validate=True)
    require(len(raw) <= MAX_JSON and document.get("size") == len(raw)
            and blob_sha(raw) == expected, "Downloaded first-party source blob differs.")
    return document, raw


def load_receiver(client, work):
    _response, raw = get_blob(client, RECEIVER_BLOB, "receiver-source")
    path = work / "trusted-offline-receiver.py"
    with path.open("xb") as stream:
        stream.write(raw)
    compile(raw, str(path), "exec")
    spec = importlib.util.spec_from_file_location("_reviewed_standard_receiver", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    require(module.REPOSITORY == REPOSITORY and module.PRIVATE_JOIN_APPROVAL is None,
            "The selected receiver is not the reviewed public-core-only verifier.")
    return module, path


def artifact_binding():
    value = ARTIFACT_BINDING
    require(type(value) is dict and set(value) == {"id", "bytes", "sha256", "carr_run_attempt"}
            and integer(value["id"]) and integer(value["bytes"])
            and value["bytes"] <= MAX_ARCHIVE and checksum(value["sha256"])
            and integer(value["carr_run_attempt"]),
            "Actual retained artifact identity is not yet bound; no download is authorized.")
    require(set(RUNS) == {"carr", "nvda", "voices", "editions"}
            and all(integer(run_id) for run_id in RUNS.values()),
            "The actual four source-qualified workflow identities are not yet bound.")
    return value


def run_snapshot(client, receiver, role, run_id):
    path, blob, names = receiver.PUBLIC_GATES[role]
    run = client.get(API + "/actions/runs/" + str(run_id), role + "-run")
    require(run.get("id") == run_id and run.get("event") == "push"
            and run.get("head_branch") == SOURCE_BRANCH
            and run.get("head_sha") == SOURCE_COMMIT
            and integer(run.get("run_attempt")), "Unexpected workflow run identity.")
    jobs = client.get(API + "/actions/runs/" + str(run_id) + "/attempts/"
                      + str(run["run_attempt"]) + "/jobs?per_page=100", role + "-jobs")
    entry = {"run": run, "jobs": jobs}
    gate = receiver.workflow_gate(entry, repository=REPOSITORY, source=SOURCE_COMMIT,
                                  path=path, blob=blob, names=names)
    return entry, gate


def verify_artifact_record(document, expected):
    require(document.get("id") == expected["id"]
            and document.get("name") == "Resonance-Windows-complete-" + SOURCE_COMMIT
            and document.get("expired") is False
            and type(document.get("size_in_bytes")) is int
            and document["size_in_bytes"] == expected["bytes"]
            and document.get("digest") == "sha256:" + expected["sha256"]
            and document.get("workflow_run", {}).get("id") == RUNS["carr"]
            and document["workflow_run"].get("head_sha") == SOURCE_COMMIT,
            "Artifact API identity differs from the independently selected retained bytes.")


def execute(work):
    require(sys.platform == "linux" and sys.version_info[:2] == (3, 11)
            and sys.flags.isolated and sys.dont_write_bytecode,
            "Use the isolated Linux CPython 3.11 read-only verification job.")
    require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY,
            "This job must belong to the selected public repository.")
    expected_name = "res02-final-receiver-" + os.environ["GITHUB_RUN_ID"] + "-" + os.environ["GITHUB_RUN_ATTEMPT"]
    parent = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    require(work.is_absolute() and work.parent.resolve(strict=True) == parent
            and work.name == expected_name and not work.exists(),
            "Use one fresh owned runner-temporary output directory.")
    work.mkdir(mode=0o700)
    evidence = work / "evidence"
    evidence.mkdir(mode=0o700)
    api_directory = evidence / "api"
    api_directory.mkdir(mode=0o700)
    report = {"schema": "res02-final-artifact-receiver-execution/1", "status": "FAIL",
              "source_commit": SOURCE_COMMIT, "source_tree": SOURCE_TREE, "product_tree": PRODUCT_TREE,
              "harness_commit": os.environ.get("GITHUB_SHA"),
              "receiver_git_blob": RECEIVER_BLOB, "transport_source_blob": TRANSPORT_SOURCE_BLOB,
              "public_run_ids": RUNS, "private_join_binding": "UNBOUND",
              "installer_payload_execution": "NOT_RUN", "archive_extraction": "NOT_RUN",
              "started_at_utc": datetime.now(timezone.utc).isoformat()}
    client = None
    result_code = 2
    started = time.monotonic()

    def timeout(_signal, _frame):
        raise TimeoutError("The complete read-only verification deadline expired.")

    previous = signal.signal(signal.SIGALRM, timeout)
    signal.alarm(TOTAL_SECONDS)
    try:
        report["phase"] = "actual-artifact-binding"
        expected = artifact_binding()
        token = os.environ.pop("RES02_RECEIVER_TOKEN", "")
        client = RecordedGitHub(token, api_directory)
        report["phase"] = "trusted-offline-verifier"
        receiver, receiver_path = load_receiver(client, work)

        report["phase"] = "source-and-public-gates"
        commit = client.get(API + "/git/commits/" + SOURCE_COMMIT, "source-commit")
        tree = client.get(API + "/git/trees/" + SOURCE_TREE + "?recursive=1", "source-tree")
        paths = receiver.source_tree_paths(commit, tree, REPOSITORY, SOURCE_COMMIT, SOURCE_TREE)
        require(paths.get("carr-library", {}).get("type") == "tree"
                and paths["carr-library"]["sha"] == PRODUCT_TREE,
                "The immutable product subtree differs from the reviewed release.")
        public, gates = {}, {}
        for role, run_id in RUNS.items():
            path, blob, _names = receiver.PUBLIC_GATES[role]
            receiver.require_blob(paths, path, blob)
            public[role], gates[role] = run_snapshot(client, receiver, role, run_id)
        report["public_execution_gates"] = gates
        require(public["carr"]["run"]["run_attempt"] == expected["carr_run_attempt"],
                "The selected producer attempt changed.")
        if any(gate["status"] != "PASS" for gate in gates.values()):
            report.update(status="PUBLIC_GATES_NOT_COMPLETE", phase="public-prerequisites")
            result_code = 3
            return result_code

        base, _base_raw = get_blob(client, receiver.BASE_SBOM_BLOB, "base-sbom-source")
        spelling, _spelling_raw = get_blob(client, receiver.SPELLING_SBOM_BLOB, "spelling-sbom-source")
        artifact = client.get(API + "/actions/artifacts/" + str(expected["id"]), "artifact")
        verify_artifact_record(artifact, expected)
        metadata = {"schema": "resonance-standard-installer-verification-input/1",
                    "source_commit_response": commit, "source_tree_response": tree,
                    "public": public, "artifact": artifact,
                    "sbom_sources": {"base_sbom_base64": base["content"],
                                     "spelling_sbom_base64": spelling["content"]}}
        metadata_path = evidence / "metadata.json"
        save_json(metadata_path, metadata)

        report["phase"] = "qualified-archive-download"
        artifact_path = work / "standard-installer-artifact.zip"
        downloaded = client.download(API + "/actions/artifacts/" + str(expected["id"]) + "/zip",
                                     artifact_path, expected)
        report["download"] = {"artifact_id": expected["id"], **downloaded}
        require(downloaded == {"bytes": expected["bytes"], "sha256": expected["sha256"]},
                "The downloaded artifact differs from its exact byte authority.")

        report["phase"] = "offline-receiver"
        stdout_path, stderr_path = evidence / "receiver.stdout.json", evidence / "receiver.stderr.txt"
        environment = dict(os.environ)
        for name in ("RES02_RECEIVER_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"):
            environment.pop(name, None)
        remaining = TOTAL_SECONDS - (time.monotonic() - started)
        require(remaining > 0, "The verification deadline expired before the offline receiver.")
        with stdout_path.open("xb") as output, stderr_path.open("xb") as errors:
            process = subprocess.run(
                [sys.executable, "-I", "-B", "-X", "utf8", str(receiver_path),
                 "--artifact", str(artifact_path), "--metadata", str(metadata_path),
                 "--source-commit", SOURCE_COMMIT, "--source-tree", SOURCE_TREE],
                stdin=subprocess.DEVNULL, stdout=output, stderr=errors, env=environment,
                cwd=work, timeout=min(600, remaining), check=False)
        require(stdout_path.stat().st_size <= MAX_RECEIVER_OUTPUT
                and stderr_path.stat().st_size <= MAX_RECEIVER_OUTPUT,
                "The offline receiver output exceeded its allowance.")
        report["receiver_exit_code"] = process.returncode
        report["receiver_stdout_sha256"] = file_sha(stdout_path)
        report["receiver_stderr_sha256"] = file_sha(stderr_path)
        verified = decode(stdout_path.read_bytes())
        report["offline_receiver"] = verified
        if process.returncode != 0:
            require(process.returncode in (2, 3), "The offline receiver returned an unexpected failure code.")
            report["status"] = "RECEIVER_REJECTED" if process.returncode == 2 else "PUBLIC_GATES_NOT_COMPLETE"
            result_code = process.returncode
            return result_code
        require(verified.get("schema") == "resonance-standard-installer-offline-verification/1"
                and verified.get("artifact_verification") == "PASS"
                and verified.get("source_commit") == SOURCE_COMMIT
                and verified.get("source_tree") == SOURCE_TREE
                and verified.get("archive", {}).get("bytes") == expected["bytes"]
                and verified["archive"].get("sha256") == expected["sha256"]
                and verified.get("execution", {}).get("core_execution_gates") == "PASS"
                and verified["execution"].get("artifact_origin_binding") == "PASS"
                and verified["execution"].get("artifact_id") == expected["id"],
                "Exit zero did not carry the exact reviewed public-core verdict.")
        manifest = verified.get("receipt_binding", {}).get("bundle_manifest_sha256")
        require(checksum(manifest), "The verified receipts did not identify actual CORE M.")
        report.update(status="PUBLIC_CORE_ARTIFACT_VERIFIED", phase="complete",
                      observed_core_manifest_sha256=manifest,
                      whole_product_readiness="NOT_ESTABLISHED_BY_CORE_ARTIFACT_VERIFICATION")
        result_code = 0
        return 0
    except BaseException as error:
        report["error_type"] = type(error).__name__
        # Never print transport errors, signed storage locations, headers or token values.
        if type(error) in (ValueError, TimeoutError):
            report["error"] = str(error)[:1000]
        result_code = 124 if isinstance(error, (TimeoutError, subprocess.TimeoutExpired)) else 2
        return result_code
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
        report["process_exit"] = result_code
        report["elapsed_seconds"] = round(time.monotonic() - started, 3)
        report["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
        report["api_snapshots"] = [] if client is None else client.records
        save_json(evidence / "api-snapshots.json", report["api_snapshots"])
        save_json(evidence / "execution.json", report)
        print("RES02_FINAL_ARTIFACT_RECEIVER " + json.dumps(report, ensure_ascii=False,
                                                          sort_keys=True, allow_nan=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    return execute(args.work)


if __name__ == "__main__":
    raise SystemExit(main())
