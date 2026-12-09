"""Transport the fixed, already-qualified ZIP as unchanged ordered raw parts.

No product code is imported or executed, and the inner ZIP is never extracted,
rewritten or rebuilt. GitHub authentication is used only for the same repository's
official API; the workflow's pinned official action downloads both artifacts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import time
import urllib.request


REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
SOURCE_COMMIT = "05d43d697af1e13768b530cb8cff512e296d494d"
SOURCE_TREE = "3fbc48356d09a5fbe68e89cf1770f25e2e117fef"
SOURCE_RUN = 48434832333
ARCHIVE_NAME = "Resonance-Online-Windows-05d43d697af1.zip"
PRODUCT_ARTIFACT = "Resonance-Online-Windows-" + SOURCE_COMMIT
QUALIFICATION_ARTIFACT = "Resonance-Online-Qualification-" + SOURCE_COMMIT
PART_BYTES = 16 * 1024 * 1024
PART_COUNT = 40
BLOCK_BYTES = 1024 * 1024
METADATA_LIMIT = 4 * 1024 * 1024
WAIT_SECONDS = 15 * 60
POLL_SECONDS = 20


def require(condition, message):
    if not condition:
        raise ValueError(message)


def file_stamp(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode), "Expected a regular file: " + str(path))
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def read_bytes(path, limit=METADATA_LIMIT):
    before = file_stamp(path)
    require(before[2] <= limit, "Metadata exceeds the bounded size: " + str(path))
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    require(len(raw) == before[2] and file_stamp(path) == before,
            "Input changed while being read: " + str(path))
    return raw


def write_bytes(path, raw):
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def write_json(path, data):
    write_bytes(path, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def description(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        raise ValueError("An unexpected GitHub API redirect was refused.")


def api(resource, token, timeout=30):
    # Callers pass only fixed same-repository resource suffixes. No download URL
    # or untrusted redirect ever receives the workflow token.
    require(resource.startswith("/") and ".." not in resource and "#" not in resource,
            "Unexpected GitHub API resource.")
    request = urllib.request.Request(
        "https://api.github.com/repos/" + REPOSITORY + resource,
        headers={"Authorization": "Bearer " + token,
                 "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28",
                 "User-Agent": "resonance-qualified-byte-retention"})
    with urllib.request.build_opener(NoRedirect()).open(request, timeout=timeout) as response:
        raw = response.read(METADATA_LIMIT + 1)
    require(len(raw) <= METADATA_LIMIT, "GitHub metadata exceeds the byte limit.")
    return json.loads(raw)


def preflight(state_path):
    require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY,
            "This transport belongs only to its fixed repository.")
    token = os.environ.get("GITHUB_TOKEN")
    require(bool(token), "The normal read-only workflow token is required.")
    state_path.parent.mkdir(mode=0o700, parents=True, exist_ok=False)
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        remaining = deadline - time.monotonic()
        require(remaining > 0, "The fixed source run did not succeed within fifteen minutes.")
        run = api("/actions/runs/" + str(SOURCE_RUN), token, min(30, remaining))
        require(run.get("id") == SOURCE_RUN and run.get("head_sha") == SOURCE_COMMIT
                and run.get("repository", {}).get("full_name") == REPOSITORY,
                "The source run identity differs from the fixed qualified source.")
        status, conclusion = run.get("status"), run.get("conclusion")
        if status == "completed":
            require(conclusion == "success", "The source run completed without success.")
            break
        require(conclusion is None and status in (
            "queued", "in_progress", "waiting", "pending", "requested"),
            "The source run has an unsuccessful or unknown terminal state.")
        print("Waiting only for source run " + str(SOURCE_RUN) + ": " + status, flush=True)
        remaining = deadline - time.monotonic()
        require(remaining > 0, "The fixed source run did not succeed within fifteen minutes.")
        time.sleep(min(POLL_SECONDS, remaining))
    commit = api("/git/commits/" + SOURCE_COMMIT, token)
    require(commit.get("sha") == SOURCE_COMMIT and commit.get("tree", {}).get("sha") == SOURCE_TREE,
            "The fixed source commit tree differs.")
    listing = api("/actions/runs/" + str(SOURCE_RUN) + "/artifacts?per_page=100", token)
    artifacts = listing.get("artifacts", [])
    require(listing.get("total_count") == len(artifacts), "Incomplete source artifact listing.")
    selected = {}
    for name in (PRODUCT_ARTIFACT, QUALIFICATION_ARTIFACT):
        matches = [item for item in artifacts if item.get("name") == name]
        require(len(matches) == 1, "A unique named source artifact is required: " + name)
        item = matches[0]
        require(item.get("expired") is False and type(item.get("id")) is int
                and type(item.get("size_in_bytes")) is int and item["size_in_bytes"] > 0
                and re.fullmatch(r"sha256:[0-9a-f]{64}", item.get("digest", "")) is not None
                and item.get("workflow_run", {}).get("id") == SOURCE_RUN
                and item.get("workflow_run", {}).get("head_sha") == SOURCE_COMMIT,
                "The source artifact identity, digest or availability differs: " + name)
        selected[name] = {key: item[key] for key in (
            "id", "name", "size_in_bytes", "digest", "expired", "created_at", "expires_at")}
    state = {"schema": 1, "status": "SOURCE_RUN_SUCCESS", "repository": REPOSITORY,
             "source_commit": SOURCE_COMMIT, "source_tree": SOURCE_TREE,
             "source_run_id": SOURCE_RUN, "source_run_attempt": run.get("run_attempt"),
             "source_run_url": "https://github.com/" + REPOSITORY + "/actions/runs/" + str(SOURCE_RUN),
             "artifacts": selected}
    write_json(state_path, state)
    print(json.dumps({"status": state["status"], "source_run_id": SOURCE_RUN,
                      "artifact_ids": [item["id"] for item in selected.values()]}), flush=True)


def split(state_path, product, qualification, output):
    state_raw = read_bytes(state_path)
    state = json.loads(state_raw)
    require(state.get("status") == "SOURCE_RUN_SUCCESS" and state.get("repository") == REPOSITORY
            and state.get("source_commit") == SOURCE_COMMIT and state.get("source_tree") == SOURCE_TREE
            and state.get("source_run_id") == SOURCE_RUN,
            "A successful preflight for the exact source is required.")
    for directory in (product, qualification):
        require(stat.S_ISDIR(directory.lstat().st_mode), "Artifact directory must not be a symlink.")
    require({path.name for path in product.iterdir()} == {
        ARCHIVE_NAME, "bootstrap-delivery.json", "START_HERE_UK.txt"},
        "The downloaded product artifact has an unexpected inventory.")
    original = {
        "bootstrap-delivery.json": read_bytes(product / "bootstrap-delivery.json"),
        "START_HERE_UK.txt": read_bytes(product / "START_HERE_UK.txt"),
        "qualification.json": read_bytes(qualification / "native/qualification.json"),
        "bootstrap-receipt.json": read_bytes(qualification / "native/bootstrap-receipt.json"),
        "installed-receipt.json": read_bytes(qualification / "native/installed-receipt.json"),
        "source.txt": read_bytes(qualification / "source.txt"),
        "tree.txt": read_bytes(qualification / "tree.txt"),
    }
    require(original["bootstrap-delivery.json"] == read_bytes(qualification / "bootstrap-delivery.json"),
            "The product and qualification artifacts have different delivery receipts.")
    require(original["source.txt"].decode("utf-8-sig").strip() == SOURCE_COMMIT
            and original["tree.txt"].decode("utf-8-sig").strip() == SOURCE_TREE,
            "Original qualification source records differ.")
    delivery = json.loads(original["bootstrap-delivery.json"])
    native = json.loads(original["qualification.json"])
    bootstrap = json.loads(original["bootstrap-receipt.json"])
    installed = json.loads(original["installed-receipt.json"])
    for receipt in (delivery, native, bootstrap, installed):
        require(receipt.get("source_commit") == SOURCE_COMMIT and receipt.get("source_tree") == SOURCE_TREE,
                "A primary receipt belongs to a different source.")
    require(native.get("status") == bootstrap.get("status") == installed.get("status") == "PASS"
            and native.get("source_transfer_unchanged") is True
            and native.get("local_audio_runtime") == installed.get("audio") == "PASS"
            and native.get("bootstrap_consent") == "DECLINE_AND_YES_PASSED"
            and installed.get("installation") == "PASS",
            "The original ordinary owner qualification did not pass.")
    details = delivery["archive"]
    expected_size, expected_hash = details.get("bytes"), details.get("sha256")
    require(details.get("path") == ARCHIVE_NAME and type(expected_size) is int
            and (PART_COUNT - 1) * PART_BYTES < expected_size <= PART_COUNT * PART_BYTES
            and isinstance(expected_hash, str) and re.fullmatch("[0-9a-f]{64}", expected_hash)
            and native.get("archive_sha256") == expected_hash,
            "The exact native-qualified archive identity or forty-part size differs.")
    archive = product / ARCHIVE_NAME
    source_stamp = file_stamp(archive)
    require(source_stamp[2] == expected_size, "The qualified archive byte count differs.")
    output.mkdir(mode=0o700, exist_ok=False)
    parts_directory, receipts_directory = output / "parts", output / "receipts"
    parts_directory.mkdir()
    receipts_directory.mkdir()
    source_digest, parts, total = hashlib.sha256(), [], 0
    with archive.open("rb") as source:
        for index in range(1, PART_COUNT + 1):
            name = ARCHIVE_NAME + ".part-" + str(index).zfill(3) + "-of-040"
            part_size = min(PART_BYTES, expected_size - total)
            part_digest, written = hashlib.sha256(), 0
            with (parts_directory / name).open("xb") as target:
                while written < part_size:
                    chunk = source.read(min(BLOCK_BYTES, part_size - written))
                    require(bool(chunk), "The qualified archive shortened during splitting.")
                    target.write(chunk)
                    source_digest.update(chunk)
                    part_digest.update(chunk)
                    written += len(chunk)
                target.flush()
                os.fsync(target.fileno())
            parts.append({"index": index, "name": name, "offset": total,
                          "bytes": written, "sha256": part_digest.hexdigest()})
            total += written
        require(source.read(1) == b"", "The qualified archive grew during splitting.")
    require(file_stamp(archive) == source_stamp and total == expected_size
            and source_digest.hexdigest() == expected_hash,
            "The downloaded ZIP does not match the original native-qualified digest.")
    # Reopen the actual disk parts in order; this is the digest of the bytes the
    # recipient will concatenate, not a second assertion about the source stream.
    reconstructed, reconstructed_size = hashlib.sha256(), 0
    for part in parts:
        path = parts_directory / part["name"]
        before, digest, size = file_stamp(path), hashlib.sha256(), 0
        with path.open("rb") as stream:
            while chunk := stream.read(BLOCK_BYTES):
                reconstructed.update(chunk)
                digest.update(chunk)
                size += len(chunk)
        require(file_stamp(path) == before and size == part["bytes"] and digest.hexdigest() == part["sha256"],
                "A retained raw part differs from its original bytes.")
        reconstructed_size += size
    require(reconstructed_size == expected_size and reconstructed.hexdigest() == expected_hash,
            "Reassembled raw parts do not reproduce the original qualified ZIP.")
    for name, raw in original.items():
        write_bytes(receipts_directory / name, raw)
    write_bytes(receipts_directory / "source-run-preflight.json", state_raw)
    manifest = {
        "schema": 1, "kind": "unchanged-qualified-zip-raw-parts",
        "status": "PASS_EXACT_BYTE_SPLIT", "product_acceptance": "ORIGINAL_RECEIPT_ONLY",
        "repository": REPOSITORY, "source_commit": SOURCE_COMMIT, "source_tree": SOURCE_TREE,
        "source_run_id": SOURCE_RUN, "source_artifacts": state["artifacts"],
        "transport_run_id": os.environ.get("GITHUB_RUN_ID"),
        "transport_source_commit": os.environ.get("GITHUB_SHA"),
        "archive": {"name": ARCHIVE_NAME, "bytes": expected_size, "sha256": expected_hash},
        "part_bytes": PART_BYTES, "part_count": PART_COUNT, "parts": parts,
        "reassembled": {"bytes": reconstructed_size, "sha256": reconstructed.hexdigest()},
        "primary_receipts": {name: description(raw) for name, raw in original.items()},
        "operation": "Concatenate raw parts in numeric order; do not extract or rewrite the inner ZIP.",
        "original_scope": {key: native.get(key) for key in (
            "physical_keyboard", "manual_nvda", "model_quality", "whole_product_acceptance")},
    }
    write_json(output / "parts-manifest.json", manifest)
    print(json.dumps({"status": manifest["status"], "parts": PART_COUNT,
                      "archive_bytes": expected_size, "archive_sha256": expected_hash}), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    before = commands.add_parser("preflight")
    before.add_argument("--state", required=True, type=Path)
    retain = commands.add_parser("split")
    for name in ("state", "product", "qualification", "output"):
        retain.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args(argv)
    if args.command == "preflight":
        preflight(args.state)
    else:
        split(args.state, args.product, args.qualification, args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
