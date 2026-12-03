"""Conditional same-repository draft storage for a qualified MusicGen runtime.

Only the three exact runtime delivery files are allowed. This helper never
publishes a release, overwrites an asset, deletes a container or transfers data
to another repository. Model/audio/library/private-worker payloads are excluded
by the preceding qualified pack and its exact hash-bound receipt.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import stat
import sys
import time
from urllib.parse import quote, urlsplit

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
API = "/repos/" + REPOSITORY
WORKFLOW = ".github/workflows/res05-windows-musicgen-qualification.yml"
BRANCH = "qualification/res05-musicgen-windows-20261203-0f16"
NAMES = ("MusicGenRuntime-Windows-x64.zip", "MusicGenRuntime-Windows-x64.json", "START_HERE_UK.txt")
MAX_RESPONSE = 2 * 1024 ** 2
MAX_ASSET = 2 * 1024 ** 3 - 1
STORAGE_HOSTS = frozenset(("release-assets.githubusercontent.com", "objects.githubusercontent.com",
                           "github-cloud.s3.amazonaws.com", "github-production-release-asset-2e65be.s3.amazonaws.com"))

def require(condition, message):
    if not condition:
        raise ValueError(message)


def decode(raw):
    def pairs(items):
        value = {}
        for key, item in items:
            require(key not in value, "Duplicate JSON key.")
            value[key] = item
        return value
    return json.loads(raw, object_pairs_hook=pairs)


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_nlink, getattr(info, "st_file_attributes", 0))


def ordinary(path):
    for parent in reversed(path.parents):
        info = parent.lstat()
        require(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Asset ancestors must be ordinary directories.")
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not getattr(info, "st_file_attributes", 0) & 0x400,
            "Assets must be ordinary unlinked files.")
    return info


class Asset:
    def __init__(self, path, held):
        self.path = Path(path).absolute()
        self.name = self.path.name
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,179}", self.name) is not None,
                "Use a plain bounded asset filename.")
        before = ordinary(self.path)
        require(0 <= before.st_size <= MAX_ASSET, "Asset exceeds the release byte budget.")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        self.stream = held.enter_context(os.fdopen(os.open(self.path, flags), "rb"))
        self.identity = stamp(before)
        self.size = before.st_size
        self.check()
        self.sha256 = hashlib.file_digest(self.stream, "sha256").hexdigest()
        self.check()
        self.stream.seek(0)

    def check(self):
        require(stamp(os.fstat(self.stream.fileno())) == self.identity
                and stamp(ordinary(self.path)) == self.identity,
                "An explicit asset changed while held for upload.")

    def read_json(self):
        require(self.size <= MAX_RESPONSE, "Qualification receipt exceeds its byte budget.")
        self.check()
        self.stream.seek(0)
        raw = self.stream.read(MAX_RESPONSE + 1)
        self.check()
        require(hashlib.sha256(raw).hexdigest() == self.sha256, "Qualification receipt changed.")
        self.stream.seek(0)
        return decode(raw)


class GitHub:
    def __init__(self, token):
        require(isinstance(token, str) and token and "\r" not in token and "\n" not in token,
                "The job must supply its own GitHub token.")
        self.token = token

    def headers(self):
        return {"Authorization": "Bearer " + self.token,
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2026-03-10",
                "User-Agent": "Resonance-MusicGen-draft-storage"}

    def response(self, connection, expected, allow_missing=False, *, operation):
        response = connection.getresponse()
        raw = response.read(MAX_RESPONSE + 1)
        require(len(raw) <= MAX_RESPONSE, "GitHub response exceeds its byte budget.")
        if allow_missing and response.status == 404:
            return None
        # Never include response body or authorization headers in an error.
        if response.status != expected:
            raise RuntimeError("GitHub " + operation + " failed with HTTP " + str(response.status) + ".")
        return decode(raw)

    def api(self, method, path, payload=None, *, allow_missing=False):
        require(method in ("GET", "POST") and (path == API or path.startswith(API + "/")),
                "Unexpected GitHub operation.")
        body = encoded(payload) if payload is not None else None
        headers = self.headers()
        if body is not None:
            headers["Content-Type"] = "application/json"
        connection = http.client.HTTPSConnection("api.github.com", timeout=90)
        try:
            connection.request(method, path, body=body, headers=headers)
            return self.response(connection, 201 if method == "POST" else 200, allow_missing,
                                 operation=method + " " + path)
        finally:
            connection.close()

    def upload(self, release, asset):
        base = API + "/releases/" + str(release["id"]) + "/assets"
        require(release.get("upload_url") == "https://uploads.github.com" + base + "{?name,label}",
                "The draft returned an unexpected upload destination.")
        asset.check()
        asset.stream.seek(0)
        connection = http.client.HTTPSConnection("uploads.github.com", timeout=180)
        sent, digest = 0, hashlib.sha256()
        try:
            connection.putrequest("POST", base + "?name=" + quote(asset.name, safe=""))
            for key, value in self.headers().items():
                connection.putheader(key, value)
            connection.putheader("Content-Type", "application/octet-stream")
            connection.putheader("Content-Length", str(asset.size))
            connection.endheaders()
            while block := asset.stream.read(1024**2):
                sent += len(block)
                require(sent <= asset.size, "An asset grew during upload.")
                digest.update(block)
                connection.send(block)
            asset.check()
            require(sent == asset.size and digest.hexdigest() == asset.sha256,
                    "Uploaded bytes differ from the held artifact.")
            return self.response(connection, 201, operation="POST exact release asset")
        finally:
            connection.close()


    def readback(self, remote, asset):
        """Read the actual stored bytes; never forward the API bearer to storage."""
        require(type(remote.get("id")) is int and remote["id"] > 0, "Invalid stored asset ID.")
        path = API + "/releases/assets/" + str(remote["id"])
        connection = http.client.HTTPSConnection("api.github.com", timeout=90)
        headers = self.headers()
        headers.update(Accept="application/octet-stream", **{"Accept-Encoding": "identity"})
        try:
            connection.request("GET", path, headers=headers)
            response = connection.getresponse()
            for _ in range(3):
                if response.status == 200:
                    break
                require(response.status in (301, 302, 303, 307, 308), "Stored asset readback returned an unexpected HTTP status.")
                location = response.getheader("Location")
                parsed = urlsplit(location or "")
                require(parsed.scheme == "https" and parsed.hostname in STORAGE_HOSTS
                        and parsed.port in (None, 443) and parsed.username is None and parsed.password is None
                        and not parsed.fragment, "Stored asset readback redirected outside reviewed HTTPS storage.")
                connection.close()
                connection = http.client.HTTPSConnection(parsed.hostname, timeout=90)
                target = parsed.path + ("?" + parsed.query if parsed.query else "")
                # A new request with no Authorization, cookies, token or ambient credentials.
                connection.request("GET", target, headers={
                    "User-Agent": "Resonance-MusicGen-draft-readback", "Accept-Encoding": "identity"})
                response = connection.getresponse()
            require(response.status == 200 and response.getheader("Content-Encoding") in (None, "identity"),
                    "Stored asset readback did not return exact unencoded bytes.")
            observed = readback_bytes(response, asset)
            asset.check()
            return observed
        finally:
            connection.close()


def readback_bytes(response, asset):
    count, checksum, deadline = 0, hashlib.sha256(), time.monotonic() + 600
    while True:
        require(time.monotonic() < deadline, "Stored asset readback exceeded its time budget.")
        block = response.read(min(1024 ** 2, asset.size - count + 1))
        if not block:
            break
        count += len(block)
        require(count <= asset.size, "Stored asset readback exceeded its exact byte count.")
        checksum.update(block)
    require(count == asset.size and checksum.hexdigest() == asset.sha256,
            "Stored asset readback differs from the qualified local SHA-256.")
    return {"status": "PASS", "bytes": count, "sha256": checksum.hexdigest()}


def repository(client):
    value = client.api("GET", API)
    require(value.get("full_name") == REPOSITORY and value.get("private") is False
            and value.get("visibility") == "public" and type(value.get("id")) is int,
            "Draft retention requires the exact source repository; no cross-repository upload is allowed.")
    require(type(value.get("default_branch")) is str and value["default_branch"],
            "The source repository has no explicit storage anchor.")
    return value


def verify_draft(release, tag, anchor):
    require(type(release.get("id")) is int and release["id"] > 0
            and release.get("draft") is True and release.get("prerelease") is True
            and release.get("published_at") is None and release.get("tag_name") == tag
            and release.get("target_commitish") == anchor
            and type(release.get("html_url")) is str
            and release["html_url"].startswith("https://github.com/" + REPOSITORY + "/releases/"),
            "The retention container is not the exact unpublished draft.")


def verify_asset(remote, local):
    require(type(remote.get("id")) is int and remote["id"] > 0
            and remote.get("state") == "uploaded" and remote.get("name") == local.name
            and type(remote.get("size")) is int and remote["size"] == local.size
            and remote.get("digest") == "sha256:" + local.sha256,
            "GitHub did not confirm the exact uploaded asset identity.")
    return {"id": remote["id"], "name": local.name, "bytes": local.size, "sha256": local.sha256,
            "api_url": "https://api.github.com" + API + "/releases/assets/" + str(remote["id"])}


def checked_inputs(assets, qualification, transfer, environment):
    require(environment.get("GITHUB_REPOSITORY") == REPOSITORY,
            "The fallback can run only in the source repository.")
    require(environment.get("MUSICGEN_UPLOAD_OUTCOME") == "failure"
            and environment.get("MUSICGEN_QUALIFICATION_OUTCOME") == "success"
            and environment.get("MUSICGEN_PACK_OUTCOME") == "success",
            "Draft retention requires an actual failed artifact upload after successful qualification and packing.")
    source = environment.get("GITHUB_SHA", "")
    run_id, attempt = environment.get("GITHUB_RUN_ID", ""), environment.get("GITHUB_RUN_ATTEMPT", "")
    require(re.fullmatch("[0-9a-f]{40}", source) is not None
            and re.fullmatch("[1-9][0-9]{0,19}", run_id) is not None
            and re.fullmatch("[1-9][0-9]{0,5}", attempt) is not None,
            "The exact workflow source, run and attempt are required.")
    require(len(assets) == 3 and {asset.name for asset in assets} == set(NAMES),
            "Only the three exact MusicGen delivery assets may be retained.")
    values = {asset.name: asset for asset in assets}
    require(qualification.get("status") == "PASS"
            and qualification.get("source", {}).get("source_commit") == source,
            "The native qualification does not bind PASS to this exact candidate.")
    native = qualification.get("native_inference", {})
    inventory = native.get("inventory")
    require(type(inventory) is dict and set(inventory) == {"files", "bytes", "manifest_sha256"}
            and type(inventory["files"]) is int and inventory["files"] > 0
            and type(inventory["bytes"]) is int and inventory["bytes"] > 0
            and re.fullmatch("[0-9a-f]{64}", str(inventory["manifest_sha256"])) is not None,
            "A complete qualified inference inventory is required.")
    require(native.get("status") == native.get("actual_musicgen_inference") == native.get("windows_inference") == "PASS"
            and native.get("application_origin") == "installed-wheel"
            and native.get("execution_platform") == "win32"
            and (native.get("frames"), native.get("sample_rate"), native.get("duration_seconds")) == (96000, 48000, 2)
            and native.get("inventory") == qualification.get("model_runtime_manifest")
            and native.get("standard_installed_product") == "NOT_RUN",
            "Successful native MusicGen component inference is required before draft retention.")
    require(values[NAMES[1]].read_json() == transfer
            and transfer.get("schema") == "res05-musicgen-runtime-transfer/1"
            and transfer.get("status") == "PASS" and transfer.get("source_commit") == source
            and transfer.get("workflow_run_id") == int(run_id)
            and transfer.get("native_component_inference") == "PASS"
            and transfer.get("standard_installed_product") == "NOT_RUN"
            and transfer.get("model_files_included") is False and transfer.get("generated_audio_included") is False
            and transfer.get("archive") == {"name": NAMES[0], "bytes": values[NAMES[0]].size,
                                           "sha256": values[NAMES[0]].sha256},
            "The retained ZIP does not match the exact qualified runtime transfer receipt.")
    for asset in assets:
        asset.check()
    return source, run_id, attempt


def store(client, *, assets, qualification, transfer, environment):
    source, run_id, attempt = checked_inputs(assets, qualification, transfer, environment)
    repo = repository(client)
    run = client.api("GET", API + "/actions/runs/" + run_id)
    require(run.get("id") == int(run_id) and run.get("head_sha") == source
            and run.get("run_attempt") == int(attempt) and run.get("head_branch") == BRANCH
            and run.get("path") == WORKFLOW and run.get("event") == "push"
            and run.get("repository", {}).get("id") == repo["id"],
            "The GitHub run differs from this exact candidate workflow.")
    reference = client.api("GET", API + "/git/ref/heads/" + quote(repo["default_branch"], safe="/"))
    anchor = reference.get("object", {}).get("sha", "")
    require(reference.get("object", {}).get("type") == "commit"
            and re.fullmatch("[0-9a-f]{40}", anchor) is not None,
            "The default-branch storage anchor is not an exact commit.")
    tag = "musicgen-local-runtime-" + run_id + "-" + attempt
    require(client.api("GET", API + "/git/ref/tags/" + tag, allow_missing=True) is None,
            "This storage tag already exists; no replacement is permitted.")
    body = ("Unpublished MusicGen component storage only. This draft is never published by the workflow.\n\n"
            "The tag targets a default-branch storage anchor, not the candidate application source.\n"
            "Storage anchor: " + anchor + "\n"
            "Qualified candidate/workflow source: " + source + "\n"
            "Run: https://github.com/" + REPOSITORY + "/actions/runs/" + run_id + "/attempts/" + attempt + "\n"
            "The original Actions artifact upload failed. Successful exact-byte draft retention is a separate storage outcome.\n"
            "Scope: Windows runtime and source/notices for personal-local setup. No model weights, generated audio or private worker.\n"
            "Native component inference PASS; standard installed product, listening and long-form generation NOT_RUN.\n\n"
            + "\n".join(asset.name + " | " + str(asset.size) + " bytes | sha256:" + asset.sha256 for asset in assets))
    release = client.api("POST", API + "/releases", {
        "tag_name": tag, "target_commitish": anchor,
        "name": "MusicGen local runtime - source " + source[:12] + " - run " + run_id + "/" + attempt,
        "body": body, "draft": True, "prerelease": True,
        "generate_release_notes": False, "make_latest": "false"})
    verify_draft(release, tag, anchor)
    require(release.get("assets") == [], "A new draft must have no existing assets.")
    retained = []
    for asset in assets:
        repository(client)
        verify_draft(client.api("GET", API + "/releases/" + str(release["id"])), tag, anchor)
        remote = client.upload(release, asset)
        record = verify_asset(remote, asset)
        record["downloaded_readback"] = client.readback(remote, asset)
        require(record["downloaded_readback"] == {"status": "PASS", "bytes": asset.size, "sha256": asset.sha256},
                "Draft retention requires a complete downloaded readback of every delivery asset.")
        retained.append(record)
    remote_assets = client.api("GET", API + "/releases/" + str(release["id"]) + "/assets?per_page=100")
    require(type(remote_assets) is list and len(remote_assets) == 3,
            "The final draft has missing or extra assets.")
    by_name = {item.get("name"): item for item in remote_assets}
    require(set(by_name) == set(NAMES), "The final draft contains unexpected or duplicate asset names.")
    for asset in assets:
        verify_asset(by_name[asset.name], asset)
        asset.check()
    repository(client)
    verify_draft(client.api("GET", API + "/releases/" + str(release["id"])), tag, anchor)
    final_tag = client.api("GET", API + "/git/ref/tags/" + tag, allow_missing=True)
    require(final_tag is None or final_tag.get("object") == {
        "type": "commit", "sha": anchor, "url": "https://api.github.com" + API + "/git/commits/" + anchor},
        "The storage tag points outside its recorded anchor.")
    return {"schema": "res05-musicgen-draft-storage/1", "status": "PASS",
            "scope": "UNPUBLISHED_SAME_REPOSITORY_RUNTIME_STORAGE", "repository": REPOSITORY,
            "repository_visibility": repo["visibility"], "draft": True, "public_release_published": False,
            "source_commit": source, "workflow_commit": source, "run_id": int(run_id), "run_attempt": int(attempt),
            "storage_anchor_commit": anchor, "release_id": release["id"], "release_url": release["html_url"], "tag": tag,
            "primary_artifact_upload": "failure", "assets": retained,
            "native_component_inference": "PASS", "standard_installed_product": "NOT_RUN"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    work, evidence = args.work.absolute(), args.evidence.absolute()
    receipt_path = evidence / "draft-storage.json"
    require(not receipt_path.exists() and not receipt_path.is_symlink(), "Use a new fallback receipt path.")
    with ExitStack() as held:
        qualification_asset = Asset(evidence / "qualification.json", held)
        transfer_asset = Asset(evidence / "runtime-transfer.json", held)
        qualification, transfer = qualification_asset.read_json(), transfer_asset.read_json()
        assets = [Asset(work / "delivery" / name, held) for name in NAMES]
        receipt = store(GitHub(os.environ.get("GITHUB_TOKEN")), assets=assets, qualification=qualification,
                        transfer=transfer, environment=os.environ)
        qualification_asset.check()
        transfer_asset.check()
    with receipt_path.open("xb") as stream:
        stream.write(encoded(receipt))
    print(encoded(receipt).decode("utf-8"), end="")


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as error:
        print("MusicGen draft retention failed: " + type(error).__name__ + ": " + str(error), file=sys.stderr)
        raise SystemExit(1)
