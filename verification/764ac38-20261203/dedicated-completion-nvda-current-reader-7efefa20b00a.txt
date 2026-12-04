"""Materialize the exact successor Setup and its separate target qualification."""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
APPLICATION = "016373a0dbb7270d5f2da8ba45112a91b4d784fa"
TREE = "a3f2de3c828f153484be9fb28efb37d6c1051203"
CONTRACT = "carr-library/packaging/successor-setup-nvda-owner-inputs.json"
READER_PATH = "carr-library/scripts/read_setup_asset_bytes.py"
READER_BLOB = "267df4222b79fc6e9e975a62bb308dc1348e3445"
PUBLISHER_PATH = "carr-library/scripts/publish_owner_draft.py"
PUBLISHER_BLOB = "7abbd74f15771e593894add35c5b6873ea5d23b0"
SECONDS = 900
STAGE = "START"


def failure_record(error):
    allowed = {"START", "SOURCE", "CONTRACT", "PRIVATE_RELEASE", "SETUP",
               "QUALIFICATION", "FINAL_IDENTITIES", "RECEIPT"}
    error_type = type(error).__name__
    if error_type not in {"ValueError", "OSError", "TimeoutError", "HTTPException", "SSLError"}:
        error_type = "Exception"
    return {"status": "EXACT_PRIVATE_SETUP_MATERIALIZATION_FAILED",
            "stage": STAGE if STAGE in allowed else "UNKNOWN", "error_type": error_type}


def require(value, code):
    if not value:
        raise ValueError(code)


def unique(pairs):
    value = {}
    for key, item in pairs:
        require(key not in value, "duplicate_contract_field")
        value[key] = item
    return value


def contract(raw):
    require(type(raw) is bytes and 0 < len(raw) <= 16384, "contract_bytes")
    value = json.loads(raw, object_pairs_hook=unique)
    require(type(value) is dict and set(value) == {
        "schema", "repository", "application_commit", "application_tree", "release", "files"},
        "contract_fields")
    require(type(value["schema"]) is int and value["schema"] == 1
            and value["repository"] == REPOSITORY
            and value["application_commit"] == APPLICATION and value["application_tree"] == TREE,
            "contract_application")
    release = value["release"]
    require(type(release) is dict and set(release) == {"id", "tag", "container_commit", "asset_count"}
            and type(release["id"]) is int and release["id"] > 0
            and type(release["tag"]) is str
            and re.fullmatch(r"resonance-owner-[1-9][0-9]*-[1-9][0-9]*-[0-9a-f]{8}", release["tag"])
            and type(release["container_commit"]) is str
            and re.fullmatch(r"[0-9a-f]{40}", release["container_commit"])
            and type(release["asset_count"]) is int and release["asset_count"] == 5,
            "contract_private_release")
    require(type(value["files"]) is dict and set(value["files"]) == {"setup", "qualification"},
            "contract_exact_assets")
    expected = {
        "setup": ("ResonanceSetup-" + APPLICATION[:12] + ".exe", 1900 * 1024**2),
        "qualification": ("ResonanceSetup-Qualification-" + APPLICATION[:12] + ".zip", 130 * 1024**2),
    }
    ids = set()
    for key, (name, maximum) in expected.items():
        row = value["files"][key]
        require(type(row) is dict and set(row) == {"id", "name", "bytes", "sha256"}
                and type(row["id"]) is int and row["id"] > 0 and row["id"] not in ids
                and row["name"] == name and type(row["bytes"]) is int
                and 0 < row["bytes"] <= maximum and type(row["sha256"]) is str
                and re.fullmatch(r"[0-9a-f]{64}", row["sha256"]), "contract_asset_identity")
        ids.add(row["id"])
    return value, hashlib.sha256(raw).hexdigest()


def committed_tools(root, commit):
    require(re.fullmatch(r"[0-9a-f]{40}", commit), "qualification_commit")
    executable = shutil.which("git")
    require(executable and Path(executable).is_absolute(), "absolute_git")
    def git(*args):
        return subprocess.check_output([str(Path(executable).resolve(strict=True)),
            "--no-replace-objects", "-C", str(root), *args], timeout=20)
    require(git("rev-parse", "HEAD").decode().strip() == commit, "qualification_head")
    git("diff", "--exit-code", "HEAD", "--")
    own = Path(__file__).resolve(strict=True)
    require(own.is_relative_to(root), "reader_origin")
    names = (own.relative_to(root).as_posix(), READER_PATH, PUBLISHER_PATH, CONTRACT)
    for relative in names:
        require((root / relative).read_bytes() == git("show", commit + ":" + relative),
                "committed_reader_bytes")
    def loaded(relative, expected, name):
        path = root / relative
        raw = path.read_bytes()
        observed = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        require(observed == expected, "reviewed_dependency_identity")
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    reader = loaded(READER_PATH, READER_BLOB, "setup_exact_private_asset_reader")
    publisher = loaded(PUBLISHER_PATH, PUBLISHER_BLOB, "setup_exact_private_publisher")
    return reader, publisher


def main():
    global STAGE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qualification-root", type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode,
            "native_isolated_reader")
    require(os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("GITHUB_REPOSITORY") == REPOSITORY, "repository_scope")
    STAGE = "SOURCE"
    root = args.qualification_root.resolve(strict=True)
    reader, publisher = committed_tools(root, args.qualification_commit)
    root = reader.ordinary(root).resolve(strict=True)
    STAGE = "CONTRACT"
    admitted, contract_sha = contract((root / CONTRACT).read_bytes())
    token = os.environ.pop("GH_TOKEN", None) or os.environ.pop("GITHUB_TOKEN", None)
    os.environ.pop("GH_TOKEN", None)
    os.environ.pop("GITHUB_TOKEN", None)
    require(type(token) is str and len(token) >= 20, "token_missing")
    output, receipt = reader.ordinary(args.output, False), reader.ordinary(args.receipt, False)
    require(not os.path.lexists(output) and not os.path.lexists(receipt)
            and output.parent.is_dir() and receipt.parent.is_dir()
            and not output.is_relative_to(root) and not root.is_relative_to(output),
            "exclusive_materialization")
    require(shutil.disk_usage(output.parent).free >=
            sum(row["bytes"] for row in admitted["files"].values()) + 128 * 1024**2,
            "asset_capacity")
    output.mkdir()
    STAGE = "PRIVATE_RELEASE"
    api = publisher.GitHub(REPOSITORY, token)
    reader.guard(api, publisher, admitted)
    deadline, rows = time.monotonic() + SECONDS, {}
    for key in ("setup", "qualification"):
        STAGE = key.upper()
        reader.guard(api, publisher, admitted)
        rows[key] = reader.download(api, publisher, admitted["files"][key], output, deadline)
        reader.guard(api, publisher, admitted)
    STAGE = "FINAL_IDENTITIES"
    committed_tools(root, args.qualification_commit)
    require(contract((root / CONTRACT).read_bytes())[1] == contract_sha, "contract_changed")
    result = {"schema": 1, "status": "PASS", "repository": REPOSITORY,
        "application_commit": APPLICATION, "application_tree": TREE,
        "qualification_commit": args.qualification_commit, "contract_sha256": contract_sha,
        "release": admitted["release"], "inputs": rows,
        "anonymous_draft_asset_denial": "PASS", "setup_execution": "NOT_RUN"}
    STAGE = "RECEIPT"
    with receipt.open("xb") as stream:
        stream.write((json.dumps(result, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("ascii"))
        stream.flush()
        os.fsync(stream.fileno())
    print('{"status":"EXACT_PRIVATE_SETUP_MATERIALIZED","assets":2,"setup_execution":"NOT_RUN"}')


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(json.dumps(failure_record(error), sort_keys=True), file=sys.stderr)
        raise SystemExit(1)
