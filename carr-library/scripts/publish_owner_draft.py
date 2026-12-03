"""Deliver validated owner files only to an authenticated, verified GitHub draft.

The draft is never published. A fresh harmless asset must be invisible to an
anonymous client before any supplied payload is uploaded. The release container
targets the repository's current default-branch commit; application identity is
recorded separately and is never inferred from that container tag.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import stat
import sys
import tempfile
from urllib.parse import quote

MAX_ASSET = 1_900_000_000
MAX_REPLY = 2_000_000
PROBE_NAME = "resonance-access-probe.txt"
PROBE = b"Resonance owner-delivery visibility probe. No user data.\n"
SHA = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,159}")


class DeliveryError(RuntimeError):
    """A bounded error code, safe to put in a public workflow log."""


def require(condition, code):
    if not condition:
        raise DeliveryError(code)


def common_identity(value):
    return value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns


def local_identity(value):
    return (*common_identity(value), value.st_ctime_ns)


def ordinary_path(root, relative):
    require(isinstance(relative, str) and "\\" not in relative and ":" not in relative,
            "invalid_relative_path")
    parts = PurePosixPath(relative).parts
    require(parts and not PurePosixPath(relative).is_absolute()
            and all(part not in ("", ".", "..") for part in parts)
            and "/".join(parts) == relative, "invalid_relative_path")
    current = root
    for index, part in enumerate(("", *parts)):
        if part:
            current = current / part
        info = current.lstat()
        require(not stat.S_ISLNK(info.st_mode)
                and not (getattr(info, "st_file_attributes", 0) & 0x400),
                "linked_input")
        require(stat.S_ISREG(info.st_mode) if index == len(parts)
                else stat.S_ISDIR(info.st_mode), "unexpected_input_type")
    return current


def hash_file(path):
    before = path.stat()
    digest = hashlib.sha256()
    count = 0
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        require(common_identity(before) == common_identity(opened), "input_changed_open")
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
            count += len(block)
        require(local_identity(opened) == local_identity(os.fstat(stream.fileno())),
                "input_changed_read")
    require(local_identity(before) == local_identity(path.stat()), "input_changed_path")
    require(count == before.st_size, "input_changed_size")
    return digest.hexdigest(), count, local_identity(before)


def read_manifest(root, manifest_path, application):
    root = Path(os.path.abspath(root))
    require(root.is_dir() and not root.is_symlink(), "invalid_artifact_directory")
    require(manifest_path.stat().st_size <= MAX_REPLY, "oversized_manifest")
    value = json.loads(manifest_path.read_text(encoding="utf-8"))
    require(isinstance(value, dict) and value.get("schema") == 1
            and value.get("application_commit") == application, "manifest_identity")
    rows = value.get("files")
    require(isinstance(rows, list) and 1 <= len(rows) <= 64, "manifest_file_count")
    names, paths, files = set(), set(), []
    for row in rows:
        require(isinstance(row, dict), "manifest_row")
        name = row.get("name")
        require(isinstance(name, str) and NAME.fullmatch(name) and name != PROBE_NAME
                and name.casefold() not in names, "asset_name")
        relative = row.get("file")
        path = ordinary_path(root, relative)
        require(str(path).casefold() not in paths, "duplicate_input")
        expected_size, expected_sha = row.get("bytes"), row.get("sha256")
        require(type(expected_size) is int and 0 < expected_size <= MAX_ASSET
                and isinstance(expected_sha, str) and SHA.fullmatch(expected_sha),
                "asset_pin")
        require(path.stat().st_size == expected_size, "asset_size")
        digest, count, identity = hash_file(path)
        require((digest, count) == (expected_sha, expected_size), "asset_bytes")
        names.add(name.casefold())
        paths.add(str(path).casefold())
        files.append(dict(path=path, name=name, bytes=count, sha256=digest, identity=identity))
    return files


class GitHub:
    def __init__(self, repository, token):
        self.repository = repository
        self.token = token
        self.base = "/repos/" + repository

    def _connection(self, host):
        require(host in ("api.github.com", "uploads.github.com", "github.com"),
                "unapproved_host")
        return http.client.HTTPSConnection(host, timeout=180)

    def request(self, method, path, *, body=None, expected=200, authenticated=True,
                accept="application/vnd.github+json", host="api.github.com"):
        require(path.startswith("/") and "\r" not in path and "\n" not in path,
                "invalid_api_path")
        require(not authenticated or host == "api.github.com", "credential_host")
        connection = self._connection(host)
        headers = {"Accept": accept, "User-Agent": "Resonance-owner-delivery",
                   "X-GitHub-Api-Version": "2022-11-28"}
        if authenticated:
            headers["Authorization"] = "Bearer " + self.token
        data = None if body is None else json.dumps(body).encode("utf-8")
        if data is not None:
            headers["Content-Type"] = "application/json"
        try:
            connection.request(method, path, body=data, headers=headers)
            response = connection.getresponse()
            require(response.status == expected, "http_" + str(response.status))
            if expected in (204, 404):
                response.read(8192)
                return None
            payload = response.read(MAX_REPLY + 1)
            require(len(payload) <= MAX_REPLY, "oversized_api_reply")
            return json.loads(payload)
        finally:
            connection.close()

    def get(self, suffix):
        return self.request("GET", self.base + suffix)

    def hidden(self, suffix, *, binary=False):
        self.request("GET", self.base + suffix, authenticated=False, expected=404,
                     accept="application/octet-stream" if binary else "application/vnd.github+json")

    def hidden_download(self, tag, name):
        self.request("GET", "/" + self.repository + "/releases/download/"
                     + quote(tag, safe="") + "/" + quote(name, safe=""),
                     authenticated=False, host="github.com", expected=404,
                     accept="application/octet-stream")

    def application_commit(self, repository, commit):
        return self.request("GET", "/repos/" + repository + "/git/commits/" + commit,
                            authenticated=False)

    def create(self, body):
        return self.request("POST", self.base + "/releases", body=body, expected=201)

    def delete(self, suffix):
        return self.request("DELETE", self.base + suffix, expected=204)

    def upload(self, release_id, row):
        path = row["path"]
        require(local_identity(path.stat()) == row["identity"], "input_changed_before_upload")
        connection = self._connection("uploads.github.com")
        digest, count = hashlib.sha256(), 0
        try:
            with path.open("rb") as stream:
                opened = os.fstat(stream.fileno())
                require(common_identity(opened) == row["identity"][:4], "upload_open_changed")
                connection.putrequest("POST", self.base + "/releases/" + str(release_id)
                                      + "/assets?name=" + quote(row["name"], safe=""))
                for key, value in {
                    "Authorization": "Bearer " + self.token,
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                    "User-Agent": "Resonance-owner-delivery",
                    "Content-Type": "application/octet-stream",
                    "Content-Length": str(row["bytes"]),
                }.items():
                    connection.putheader(key, value)
                connection.endheaders()
                while True:
                    block = stream.read(1024 * 1024)
                    if not block:
                        break
                    count += len(block)
                    require(count <= row["bytes"], "upload_grew")
                    digest.update(block)
                    connection.send(block)
                require(local_identity(opened) == local_identity(os.fstat(stream.fileno())),
                        "upload_input_changed")
                require(local_identity(path.stat()) == row["identity"], "upload_path_changed")
                require((count, digest.hexdigest()) == (row["bytes"], row["sha256"]),
                        "upload_bytes_changed")
            response = connection.getresponse()
            require(response.status == 201, "upload_http_" + str(response.status))
            raw = response.read(MAX_REPLY + 1)
            require(len(raw) <= MAX_REPLY, "oversized_upload_reply")
            return json.loads(raw)
        finally:
            connection.close()


def draft_identity(value, expected):
    require(isinstance(value, dict) and value.get("id") == expected["id"]
            and value.get("draft") is True and value.get("published_at") is None
            and value.get("tag_name") == expected["tag"]
            and value.get("target_commitish") == expected["container_commit"],
            "draft_identity_changed")
    return value


def verify_asset(value, row):
    require(isinstance(value, dict) and type(value.get("id")) is int and value["id"] > 0
            and value.get("state") == "uploaded" and value.get("name") == row["name"]
            and value.get("size") == row["bytes"]
            and value.get("digest") == "sha256:" + row["sha256"], "remote_asset_identity")
    return value["id"]


def publish(api, application, files, run_id, attempt, progress, *, probe_only=False,
            application_repository=None):
    require(not probe_only or not files, "probe_has_payload")
    application_repository = application_repository or api.repository
    require(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", application_repository),
            "application_repository")
    repository = api.get("")
    require(repository.get("full_name", "").casefold() == api.repository.casefold(),
            "repository_identity")
    branch = repository.get("default_branch")
    require(isinstance(branch, str) and branch, "default_branch")
    target = api.get("/commits/" + quote(branch, safe="")).get("sha")
    require(isinstance(target, str) and COMMIT.fullmatch(target), "container_commit")
    require(api.application_commit(application_repository, application).get("sha") == application,
            "application_commit_missing")
    tag = "resonance-owner-" + run_id + "-" + attempt + "-" + secrets.token_hex(4)
    created = api.create({
        "tag_name": tag, "target_commitish": target, "name": "Resonance owner handoff",
        "body": "Private owner handoff. Keep this release as a draft.\n\n"
                "Application source: " + application_repository + "@" + application + ".\n"
                "Container target: " + target + " (not application source).\n"
                "The delivery manifest identifies the actual supplied files.",
        "draft": True, "prerelease": True, "make_latest": "false",
        "generate_release_notes": False,
    })
    release_id = created.get("id")
    require(type(release_id) is int and release_id > 0, "release_id")
    state = dict(schema=1, status="INCOMPLETE", repository=api.repository,
                 application_repository=application_repository,
                 application_commit=application, container_commit=target,
                 id=release_id, tag=tag, assets=[], probe_only=probe_only)
    url = created.get("html_url")
    require(isinstance(url, str)
            and url.startswith("https://github.com/" + api.repository + "/releases/")
            and "?" not in url and "#" not in url, "owner_link")
    state["owner_url"] = url
    progress(state)

    def guard():
        draft_identity(api.get("/releases/" + str(release_id)), state)
        api.hidden("/releases/" + str(release_id))
        draft_identity(api.get("/releases/" + str(release_id)), state)

    def upload_hidden(row):
        guard()
        asset = api.upload(release_id, row)
        asset_id = verify_asset(asset, row)
        suffix = "/releases/assets/" + str(asset_id)
        verify_asset(api.get(suffix), row)
        api.hidden(suffix)
        api.hidden(suffix, binary=True)
        api.hidden_download(tag, row["name"])
        guard()
        return asset_id

    draft_identity(created, state)
    guard()
    with tempfile.TemporaryDirectory(prefix="resonance-owner-probe-") as directory:
        path = Path(directory) / PROBE_NAME
        path.write_bytes(PROBE)
        digest, size, identity = hash_file(path)
        probe = dict(path=path, name=PROBE_NAME, bytes=size, sha256=digest, identity=identity)
        probe_id = upload_hidden(probe)
    state["visibility_probe"] = "PASS_ANONYMOUS_404"
    progress(state)
    for row in files:
        asset_id = upload_hidden(row)
        state["assets"].append({key: row[key] for key in ("name", "bytes", "sha256")})
        state["assets"][-1]["id"] = asset_id
        progress(state)
    api.delete("/releases/assets/" + str(probe_id))
    guard()
    current_assets = api.get("/releases/" + str(release_id) + "/assets?per_page=100")
    require(isinstance(current_assets, list) and {item.get("id") for item in current_assets}
            == {item["id"] for item in state["assets"]}, "release_asset_set_changed")
    if probe_only:
        require(not files, "probe_has_payload")
        api.delete("/releases/" + str(release_id))
        state["probe_release_deleted"] = True
    state["status"] = "PASS"
    progress(state)
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--application-commit", required=True)
    parser.add_argument("--application-repository")
    parser.add_argument("--artifact-dir", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--probe-only", action="store_true")
    args = parser.parse_args()
    require(os.environ.get("GITHUB_ACTIONS") == "true", "actions_required")
    require(args.repository == os.environ.get("GITHUB_REPOSITORY")
            and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.repository),
            "repository_scope")
    require(COMMIT.fullmatch(args.application_commit), "application_commit")
    run_id, attempt = os.environ.get("GITHUB_RUN_ID", ""), os.environ.get("GITHUB_RUN_ATTEMPT", "")
    require(run_id.isdigit() and attempt.isdigit(), "run_identity")
    require((args.probe_only and args.artifact_dir is None and args.manifest is None)
            or (not args.probe_only and args.artifact_dir is not None and args.manifest is not None),
            "delivery_arguments")
    files = [] if args.probe_only else read_manifest(
        args.artifact_dir, args.manifest, args.application_commit)
    token = os.environ.pop("GH_TOKEN", None) or os.environ.pop("GITHUB_TOKEN", None)
    require(isinstance(token, str) and len(token) >= 20, "token_missing")
    with args.receipt.open("x", encoding="utf-8") as receipt:
        def progress(value):
            receipt.seek(0)
            json.dump(value, receipt, indent=2, sort_keys=True)
            receipt.write("\n")
            receipt.truncate()
            receipt.flush()
            os.fsync(receipt.fileno())
        result = publish(GitHub(args.repository, token), args.application_commit,
                         files, run_id, attempt, progress, probe_only=args.probe_only,
                         application_repository=args.application_repository)
    print(json.dumps(dict(status=result["status"], owner_url=result["owner_url"],
                          release_id=result["id"], asset_count=len(result["assets"]),
                          probe_only=args.probe_only,
                          visibility_probe=result["visibility_probe"]), sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except DeliveryError as error:
        print("OWNER_DRAFT_FAILED: " + str(error), file=sys.stderr)
        raise SystemExit(1)
    except (OSError, ValueError, TypeError, KeyError, http.client.HTTPException):
        print("OWNER_DRAFT_FAILED: bounded_transport_or_input_error", file=sys.stderr)
        raise SystemExit(1)
