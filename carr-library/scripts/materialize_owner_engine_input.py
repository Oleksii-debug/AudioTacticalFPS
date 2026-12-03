"""Read an exact already delivered private engine kit; credentials never follow redirects."""
from __future__ import annotations

import argparse
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import stat
import subprocess
import sys
import time
from urllib.parse import urlsplit

INPUT_APPLICATION = "47616c6d0940060fe7286db22a475fbfc279778b"
CONSUMING_APPLICATION = "52d8e377992ac68c86cf598cdc3f69d15e66c726"
PUBLISHER = "7abbd74f15771e593894add35c5b6873ea5d23b0"
CONTRACT_PATHS = {
    "piper": "carr-library/packaging/owner-engine-inputs/piper.json",
    "musicgen": "carr-library/packaging/owner-engine-inputs/musicgen.json",
}
CONTRACT_SHA256 = {
    "piper": "10a1d964738fb1ff3d9b14c4034236178c3cfb8fbd06f38782a512010d14383c",
    "musicgen": "d94ac7c98907f86d672882edb1f49c47eac256d80958a9c0ec59d265220b0ac2",
}
REPOSITORIES = {
    "piper": "Oleksii-debug/AudioTacticalFPS",
    "musicgen": "Oleksii-debug/ChatGPT-Autopilot-ExtensionChatGPT-Autopilot-Extension",
}
EXPECTED = {
    "piper": {
        "archive": ("Resonance_Piper_UK_Windows_47616c6.zip", 116100702),
        "qualification": ("Resonance_Piper_Owner_Qualification_47616c6.json", 85801),
    },
    "musicgen": {
        "archive": ("Resonance_MusicGen_Windows_Owner_Kit_47616c6.zip", 760269278),
        "qualification": ("Resonance_MusicGen_Owner_Qualification_47616c6.json", 17839),
    },
}
ASSET_COUNTS = {"piper": 4, "musicgen": 3}
CDN_HOSTS = {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}
SECONDS = 900


def require(value, code):
    if not value:
        raise ValueError(code)


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("ascii")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def ordinary(path, exists=True):
    path = Path(path).absolute()
    require(not str(path).startswith(("\\\\", "//")) and ".." not in path.parts, "local_path")
    for item in (path, *path.parents):
        try:
            value = item.lstat()
        except FileNotFoundError:
            continue
        require(not stat.S_ISLNK(value.st_mode)
                and not getattr(value, "st_file_attributes", 0) & 0x400, "linked_path")
    require(not exists or path.exists(), "missing_path")
    return path


def git(root, *args):
    executable = shutil.which("git")
    require(executable and Path(executable).is_absolute(), "git_required")
    return subprocess.check_output([str(Path(executable).resolve(strict=True)), "--no-replace-objects",
        "-C", str(root), *args], timeout=20)


def tools(root, commit, engine):
    require(re.fullmatch(r"[0-9a-f]{40}", commit), "qualification_commit")
    require(git(root, "rev-parse", "HEAD").decode().strip() == commit, "checkout_identity")
    git(root, "diff", "--exit-code", "HEAD", "--")
    own = Path(__file__).resolve(strict=True)
    require(own.is_relative_to(root), "reader_origin")
    for relative in (own.relative_to(root).as_posix(), CONTRACT_PATHS[engine],
                     "carr-library/scripts/publish_owner_draft.py"):
        require((root / relative).read_bytes() == git(root, "show", commit + ":" + relative),
                "qualification_bytes")
    path = root / "carr-library/scripts/publish_owner_draft.py"
    raw = path.read_bytes()
    require(hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == PUBLISHER,
            "publisher_identity")
    spec = importlib.util.spec_from_file_location("owner_engine_private_draft_reader", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def contract(root, engine):
    require(engine in CONTRACT_PATHS, "engine_scope")
    raw = (root / CONTRACT_PATHS[engine]).read_bytes()
    require(0 < len(raw) <= 16384, "contract_size")
    require(hashlib.sha256(raw).hexdigest() == CONTRACT_SHA256[engine], "contract_identity")
    value = json.loads(raw)
    require(type(value) is dict and set(value) == {"schema", "repository", "application_commit", "release", "files"}
            and value["schema"] == 1 and value["repository"] == REPOSITORIES[engine]
            and value["application_commit"] == INPUT_APPLICATION, "input_contract")
    release = value["release"]
    require(type(release) is dict and set(release) == {"id", "tag", "container_commit", "asset_count"}
            and type(release["id"]) is int and release["id"] > 0
            and type(release["tag"]) is str
            and re.fullmatch(r"resonance-owner-[1-9][0-9]*-[1-9][0-9]*-[0-9a-f]{8}", release["tag"])
            and type(release["container_commit"]) is str
            and re.fullmatch(r"[0-9a-f]{40}", release["container_commit"])
            and release["asset_count"] == ASSET_COUNTS[engine], "input_release")
    require(type(value["files"]) is dict and set(value["files"]) == set(EXPECTED[engine]), "input_set")
    ids = set()
    for key, (name, size) in EXPECTED[engine].items():
        row = value["files"][key]
        require(type(row) is dict and set(row) == {"id", "name", "bytes", "sha256"}
                and type(row["id"]) is int and row["id"] > 0 and row["id"] not in ids
                and row["name"] == name and type(row["bytes"]) is int and row["bytes"] == size
                and type(row["sha256"]) is str and re.fullmatch(r"[0-9a-f]{64}", row["sha256"]),
                "input_asset")
        ids.add(row["id"])
    return value, hashlib.sha256(raw).hexdigest()


def guard(api, publisher, admitted):
    expected = admitted["release"]
    suffix = "/releases/" + str(expected["id"])
    value = api.get(suffix)
    publisher.draft_identity(value, expected)
    require(type(value.get("assets")) is list and len(value["assets"]) == expected["asset_count"],
            "release_asset_count")
    for row in admitted["files"].values():
        candidates = [item for item in value["assets"] if item.get("id") == row["id"]]
        require(len(candidates) == 1, "release_asset_membership")
        publisher.verify_asset(candidates[0], row)
    api.hidden(suffix)
    publisher.draft_identity(api.get(suffix), expected)


def download(api, publisher, row, root, deadline):
    suffix = "/releases/assets/" + str(row["id"])
    publisher.verify_asset(api.get(suffix), row)
    api.hidden(suffix)
    api.hidden(suffix, binary=True)
    target = root / row["name"]
    require(not os.path.lexists(target), "input_exists")
    partial = root / (row["name"] + ".partial")
    require(not os.path.lexists(partial), "partial_exists")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    host, path, authenticated = "api.github.com", api.base + suffix, True
    checksum, count = hashlib.sha256(), 0
    try:
        for attempt in range(3):
            require(time.monotonic() < deadline, "input_deadline")
            connection = http.client.HTTPSConnection(host, timeout=min(45, max(1, deadline - time.monotonic())),
                                                      context=context)
            headers = {"Accept": "application/octet-stream", "User-Agent": "Resonance-private-engine-inputs",
                       "X-GitHub-Api-Version": "2022-11-28"}
            if authenticated:
                require(host == "api.github.com", "credential_host")
                headers["Authorization"] = "Bearer " + api.token
            try:
                connection.request("GET", path, headers=headers)
                response = connection.getresponse()
                if response.status in (301, 302, 303, 307, 308):
                    location = response.getheader("Location")
                    require(type(location) is str and len(location) <= 16384
                            and "\r" not in location and "\n" not in location, "redirect_location")
                    selected = urlsplit(location)
                    require(selected.scheme == "https" and selected.hostname in CDN_HOSTS
                            and selected.port in (None, 443) and selected.username is None
                            and selected.password is None and not selected.fragment, "redirect_host")
                    host = selected.hostname
                    path = selected.path + ("?" + selected.query if selected.query else "")
                    authenticated = False
                    continue
                require(response.status == 200, "asset_http_status")
                length = response.getheader("Content-Length")
                require(length is None or (length.isdigit() and int(length) == row["bytes"]),
                        "asset_content_length")
                with partial.open("xb") as outgoing:
                    while True:
                        require(time.monotonic() < deadline, "input_deadline")
                        block = response.read(min(1024 * 1024, row["bytes"] - count + 1))
                        if not block:
                            break
                        count += len(block)
                        require(count <= row["bytes"], "input_grew")
                        checksum.update(block)
                        outgoing.write(block)
                    outgoing.flush()
                    os.fsync(outgoing.fileno())
                require((count, checksum.hexdigest()) == (row["bytes"], row["sha256"]), "input_identity")
                require(not os.path.lexists(target), "input_replaced")
                partial.rename(target)
                require(target.stat().st_size == row["bytes"] and digest(target) == row["sha256"],
                        "materialized_identity")
                publisher.verify_asset(api.get(suffix), row)
                return {"path": str(target), **row}
            finally:
                connection.close()
        raise ValueError("redirect_limit")
    finally:
        if partial.exists():
            partial.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=tuple(CONTRACT_PATHS), required=True)
    parser.add_argument("--qualification-root", type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode, "native_isolated_reader")
    require(os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("GITHUB_REPOSITORY") == REPOSITORIES[args.engine], "repository_scope")
    root = ordinary(args.qualification_root).resolve(strict=True)
    publisher = tools(root, args.qualification_commit, args.engine)
    admitted, contract_sha = contract(root, args.engine)
    token = os.environ.pop("GH_TOKEN", None) or os.environ.pop("GITHUB_TOKEN", None)
    os.environ.pop("GH_TOKEN", None)
    os.environ.pop("GITHUB_TOKEN", None)
    require(type(token) is str and len(token) >= 20, "token_missing")
    output, receipt = ordinary(args.output, False), ordinary(args.receipt, False)
    require(not os.path.lexists(output) and not os.path.lexists(receipt)
            and output.parent.is_dir() and receipt.parent.is_dir()
            and not output.is_relative_to(root) and not root.is_relative_to(output), "new_private_outputs")
    require(shutil.disk_usage(output.parent).free >= sum(row["bytes"] for row in admitted["files"].values()) + 64 * 1024**2,
            "input_capacity")
    output.mkdir()
    api = publisher.GitHub(REPOSITORIES[args.engine], token)
    guard(api, publisher, admitted)
    deadline, rows = time.monotonic() + SECONDS, {}
    for key, row in admitted["files"].items():
        guard(api, publisher, admitted)
        rows[key] = download(api, publisher, row, output, deadline)
        guard(api, publisher, admitted)
    require(tools(root, args.qualification_commit, args.engine)
            and contract(root, args.engine)[1] == contract_sha, "source_changed")
    with receipt.open("xb") as stream:
        stream.write(encoded({"schema": 1, "status": "PASS", "repository": REPOSITORIES[args.engine], "engine": args.engine,
            "input_provenance_application": INPUT_APPLICATION,
            "consuming_application": CONSUMING_APPLICATION, "qualification_commit": args.qualification_commit,
            "input_contract_sha256": contract_sha, "release": admitted["release"],
            "inputs": rows, "anonymous_draft_asset_denial": "PASS", "private_payload_execution": "NOT_RUN"}))
    print('{"status":"PRIVATE_INPUTS_MATERIALIZED","inputs":2,"payload_execution":"NOT_RUN"}')


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print('{"status":"PRIVATE_INPUTS_FAILED"}', file=sys.stderr)
        raise SystemExit(1)
