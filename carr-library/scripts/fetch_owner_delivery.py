"""Fetch one qualified owner artifact, verify its payload, and bind its upload.

This delivery-only tool does not execute the Windows installer or create product
qualification. Original GitHub metadata and validator results stay outside the
twelve payload files. Signed download URLs and credentials are never recorded.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

HELPER_SHA256 = "3ef447c924d8ed60f26245c412a2a300a0a505e3043eaf32727f393fbafed95d"
PARENT = "95152916283d8e31bffe38d33904031b058c2bd9"
API = "https://api.github.com/repos/Oleksii-debug/AudioTacticalFPS"
NAME = "Resonance_Setup_Windows"
MAX_ARCHIVE = 128 * 1024 * 1024
MAX_JSON = 4 * 1024 * 1024
REDIRECTS = (301, 302, 303, 307, 308)
FILES = {
    ".github/workflows/res14-owner-delivery.yml",
    "carr-library/scripts/validate_owner_delivery.py",
    "carr-library/scripts/fetch_owner_delivery.py",
}


class DeliveryError(Exception):
    pass


def check(condition, message):
    if not condition:
        raise DeliveryError(message)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


# No proxy credentials, cookies, authorization cache, or automatic redirects.
API_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
FILE_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def remaining(deadline):
    value = deadline - time.monotonic()
    check(value > 0, "Network deadline expired")
    return value


def https(url):
    parts = urllib.parse.urlsplit(url)
    check(parts.scheme == "https" and parts.hostname and parts.port in (None, 443)
          and parts.username is None and parts.password is None and not parts.fragment,
          "Only credential-free HTTPS URLs are accepted")
    return url


def request(url, token, deadline):
    https(url)
    headers = {"User-Agent": "Resonance-qualified-owner-delivery",
               "Accept-Encoding": "identity"}
    if token is not None:
        check(url.startswith(API + "/")
              and urllib.parse.urlsplit(url).hostname == "api.github.com",
              "Authenticated requests must stay on the exact GitHub API repository")
        headers.update(Authorization="Bearer " + token,
                       Accept="application/vnd.github+json",
                       **{"X-GitHub-Api-Version": "2022-11-28"})
    opener = API_OPENER if token is not None else FILE_OPENER
    try:
        return opener.open(urllib.request.Request(url, headers=headers),
                           timeout=min(15.0, remaining(deadline)))
    except urllib.error.HTTPError as error:
        if error.code in REDIRECTS:
            return error
        status = error.code
        error.close()
        raise DeliveryError("HTTP request failed with status " + str(status)) from None


def consume(response, limit, deadline, stream=None):
    check(response.headers.get("Content-Encoding", "identity") == "identity",
          "Unexpected HTTP content encoding")
    length = response.headers.get("Content-Length")
    check(length is None or 0 <= int(length) <= limit, "Response exceeds its byte bound")
    total, chunks, digest = 0, [], hashlib.sha256()
    while True:
        remaining(deadline)
        block = response.read1(min(65536, limit - total + 1))
        remaining(deadline)
        if not block:
            break
        total += len(block)
        check(total <= limit, "Response exceeds its byte bound")
        digest.update(block)
        if stream is None:
            chunks.append(block)
        else:
            stream.write(block)
    check(length is None or total == int(length), "Truncated HTTP response")
    return (b"".join(chunks) if stream is None else total), digest.hexdigest()


def api(path, token, destination, document):
    deadline = time.monotonic() + 45
    with request(API + path, token, deadline) as response:
        check(response.code == 200, "GitHub metadata unexpectedly redirected")
        raw, _ = consume(response, MAX_JSON, deadline)
    with destination.open("xb") as stream:
        stream.write(raw)
    return document(raw)


def download(artifact, token, destination):
    deadline = time.monotonic() + 300
    url = API + "/actions/artifacts/" + str(artifact["id"]) + "/zip"
    with request(url, token, deadline) as response:
        check(response.code == 302, "GitHub did not return its artifact redirect")
        location = response.headers.get("Location")
        check(bool(location), "Artifact redirect is missing")
        url = https(urllib.parse.urljoin(url, location))
    for _ in range(5):
        # A new request on a separate opener; no Authorization header is copied.
        with request(url, None, deadline) as response:
            if response.code in REDIRECTS:
                location = response.headers.get("Location")
                check(bool(location), "Artifact redirect is missing")
                url = https(urllib.parse.urljoin(url, location))
                continue
            check(response.code == 200, "Artifact download did not succeed")
            with destination.open("xb") as stream:
                count, digest = consume(response, artifact["size_in_bytes"], deadline, stream)
            check(count == artifact["size_in_bytes"], "Original artifact size differs")
            check("sha256:" + digest == artifact["digest"], "Original artifact digest differs")
            return digest
    raise DeliveryError("Too many artifact redirects")


def write_json(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def admit_run(value, run_id, head, path, repository):
    check(value["id"] == run_id and value["head_sha"] == head
          and value["path"] == path and value["repository"]["full_name"] == repository,
          "Wrong source run identity")
    check(value["status"] == "completed" and value["conclusion"] == "success",
          "The exact source run has not completed successfully")


def inventory(folder):
    result = {}
    for path in folder.iterdir():
        check(path.is_file() and not path.is_symlink(), "Payload must contain only ordinary files")
        raw = path.read_bytes()
        result[path.name] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    return result


def context():
    repository, head = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_SHA"]
    check(repository == "Oleksii-debug/AudioTacticalFPS"
          and re.fullmatch(r"[0-9a-f]{40}", head), "Wrong delivery repository or commit")
    run = os.environ["GITHUB_RUN_ID"]
    attempt = os.environ["GITHUB_RUN_ATTEMPT"]
    check(run.isdecimal() and attempt.isdecimal() and int(attempt) > 0, "Invalid delivery run")
    return {"repository": repository, "source_commit": head,
            "run_id": int(run), "run_attempt": int(attempt)}


def prepare(root, helper, pinned, token):
    execution = context()
    parents = subprocess.check_output(
        ["git", "rev-list", "--parents", "-n", "1", "HEAD"], text=True).strip().split()
    check(parents == [execution["source_commit"], PARENT], "Delivery must be one child of the approved wrapper")
    changed = set(subprocess.check_output(
        ["git", "diff", "--name-only", PARENT, "HEAD"], text=True).splitlines())
    check(changed == FILES, "Delivery commit must change only its three new tooling files")
    root.mkdir(mode=0o700)
    diagnostics, inputs = root / "diagnostics", root / "inputs"
    diagnostics.mkdir()
    inputs.mkdir()
    document = pinned["document"]
    app = api("/actions/runs/" + str(pinned["APPLICATION_RUN"]), token,
              diagnostics / "original-application-run.json", document)
    owner = api("/actions/runs/" + str(pinned["BOOTSTRAP_RUN"]), token,
                diagnostics / "original-owner-run.json", document)
    admit_run(app, pinned["APPLICATION_RUN"], pinned["APP"],
              ".github/workflows/res14-owner-local-package.yml", pinned["REPOSITORY"])
    admit_run(owner, pinned["BOOTSTRAP_RUN"], pinned["BOOTSTRAP"],
              ".github/workflows/res14-owner-bootstrap.yml", pinned["REPOSITORY"])
    listing = api("/actions/runs/" + str(pinned["BOOTSTRAP_RUN"]) + "/artifacts?per_page=100",
                  token, diagnostics / "original-owner-artifacts.json", document)
    check(type(listing["total_count"]) is int and 0 < listing["total_count"] <= 100,
          "Artifact listing exceeds its bound")
    candidates = [item for item in listing["artifacts"] if item["name"] == pinned["ARTIFACT"]]
    check(len(candidates) == 1, "A unique exact-name owner artifact is required")
    selected = candidates[0]
    check(type(selected["id"]) is int and selected["id"] > 0, "Invalid artifact identifier")
    artifact = api("/actions/artifacts/" + str(selected["id"]), token,
                   diagnostics / "original-owner-artifact.json", document)
    check(artifact == selected, "Artifact metadata changed between the original API reads")
    check(artifact["expired"] is False and artifact["workflow_run"]["id"] == pinned["BOOTSTRAP_RUN"]
          and artifact["workflow_run"]["head_sha"] == pinned["BOOTSTRAP"],
          "Artifact does not belong to the exact successful owner run")
    check(type(artifact["size_in_bytes"]) is int and 0 < artifact["size_in_bytes"] <= MAX_ARCHIVE
          and re.fullmatch(r"sha256:[0-9a-f]{64}", artifact.get("digest", "")),
          "A bounded original artifact with an API SHA256 digest is required")
    original = inputs / "original-owner-artifact.zip"
    original_sha = download(artifact, token, original)
    provenance = diagnostics / "derived-provenance.json"
    write_json(provenance, {"application_run": app, "bootstrap_run": owner, "artifact": artifact})
    flat, receipt = inputs / "verified-flat.zip", diagnostics / "helper-receipt.json"
    with (diagnostics / "helper-output.txt").open("xb") as log:
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(helper), "--artifact", str(original),
             "--provenance", str(provenance), "--output", str(flat), "--receipt", str(receipt)],
            stdout=log, stderr=subprocess.STDOUT, timeout=120, check=False)
    check(result.returncode == 0, "Strict final helper rejected the original owner artifact")
    proof = document(receipt.read_bytes())
    check(proof["status"] == "PASS" and len(proof["handoff_files"]) == 12,
          "Expected twelve strictly qualified payload files")
    check(hashlib.sha256(flat.read_bytes()).hexdigest() == proof["delivery_sha256"],
          "Verified helper ZIP differs from its receipt")
    payload = root / "payload"
    payload.mkdir()
    with zipfile.ZipFile(flat) as archive:
        check(len(archive.infolist()) == 12
              and set(archive.namelist()) == set(proof["handoff_files"]), "Wrong flat ZIP inventory")
        for entry in archive.infolist():
            name = entry.filename
            check(name == Path(name).name and "\\" not in name and "\0" not in name
                  and not entry.is_dir(), "Flat payload contains an unsafe member")
            raw = archive.read(entry)
            check({"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
                  == proof["handoff_files"][name], "Flat payload differs from the helper receipt")
            with (payload / name).open("xb") as stream:
                stream.write(raw)
    check(inventory(payload) == proof["handoff_files"], "Extracted payload differs from the helper receipt")
    write_json(diagnostics / "prepared-payload.json",
               {"schema": 1, "status": "VERIFIED_FOR_UPLOAD", "delivery": execution,
                "helper_sha256": HELPER_SHA256, "original_artifact_id": artifact["id"],
                "original_artifact_sha256": original_sha, "handoff_files": proof["handoff_files"],
                "helper_zip_sha256": proof["delivery_sha256"]})
    print(json.dumps({"status": "VERIFIED_FOR_UPLOAD", "payload_files": 12}))


def bind(root, pinned, token):
    execution, document = context(), pinned["document"]
    diagnostics = root / "diagnostics"
    prepared = document((diagnostics / "prepared-payload.json").read_bytes())
    proof = document((diagnostics / "helper-receipt.json").read_bytes())
    check(prepared["delivery"] == execution
          and prepared["handoff_files"] == proof["handoff_files"] == inventory(root / "payload"),
          "The uploaded file set differs from the verified payload")
    identifier = os.environ["PUBLISHED_ARTIFACT_ID"]
    digest = os.environ["PUBLISHED_ARTIFACT_DIGEST"]
    url = os.environ["PUBLISHED_ARTIFACT_URL"]
    check(identifier.isdecimal() and int(identifier) > 0
          and re.fullmatch(r"[0-9a-f]{64}", digest), "Missing actual upload action outputs")
    check(url == "https://github.com/" + execution["repository"] + "/actions/runs/"
          + str(execution["run_id"]) + "/artifacts/" + identifier, "Wrong uploaded artifact URL")
    artifact = api("/actions/artifacts/" + identifier, token,
                   diagnostics / "original-delivery-artifact.json", document)
    check(artifact["id"] == int(identifier) and artifact["name"] == NAME
          and artifact["expired"] is False and artifact["workflow_run"]["id"] == execution["run_id"]
          and artifact["workflow_run"]["head_sha"] == execution["source_commit"]
          and artifact["digest"] == "sha256:" + digest
          and type(artifact["size_in_bytes"]) is int and 0 < artifact["size_in_bytes"] <= MAX_ARCHIVE,
          "Upload action outputs and original GitHub artifact metadata disagree")
    binding = {"schema": 1, "status": "PASS", "delivery": execution,
               "application_source_commit": pinned["APP"], "application_run": pinned["APPLICATION_RUN"],
               "bootstrap_source_commit": pinned["BOOTSTRAP"], "bootstrap_run": pinned["BOOTSTRAP_RUN"],
               "source_owner_artifact_id": proof["artifact_id"],
               "source_owner_artifact_sha256": proof["original_artifact_sha256"],
               "strict_helper_sha256": HELPER_SHA256,
               "helper_generated_zip": {"sha256": proof["delivery_sha256"], "bytes": proof["delivery_bytes"]},
               "published_github_artifact": {"id": artifact["id"], "name": artifact["name"],
                   "sha256": digest, "bytes": artifact["size_in_bytes"], "url": url,
                   "expires_at": artifact["expires_at"]},
               "handoff_files": proof["handoff_files"],
               "binding_basis": "The pinned upload action uploaded these exact twelve verified files. "
                   "Its original artifact outputs match the GitHub API. The published ZIP was not "
                   "downloaded again; its container hash is distinct from the helper-generated ZIP hash."}
    write_json(diagnostics / "final-delivery-binding.json", binding)
    print(json.dumps({"status": "PASS", "artifact_id": artifact["id"], "artifact_url": url,
                      "artifact_sha256": digest, "helper_zip_sha256": proof["delivery_sha256"]}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "bind"))
    parser.add_argument("--root", required=True, type=Path)
    args = parser.parse_args()
    helper = Path(__file__).with_name("validate_owner_delivery.py").resolve(strict=True)
    check(hashlib.sha256(helper.read_bytes()).hexdigest() == HELPER_SHA256, "Strict helper source differs")
    pinned = runpy.run_path(str(helper))
    token = os.environ.pop("GH_TOKEN")
    check(bool(token), "An Actions read token is required")
    root = args.root.absolute()
    if args.mode == "prepare":
        prepare(root, helper, pinned, token)
    else:
        bind(root, pinned, token)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        # Foreign exception strings can contain signed URLs; never print them.
        reason = str(error) if isinstance(error, DeliveryError) else type(error).__name__
        print("Owner delivery failed: " + reason, file=sys.stderr)
        raise SystemExit(1) from None
