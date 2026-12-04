"""Read one retained successful public CI artifact without extracting or running its payload."""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import sys
import time
import zipfile
import zlib

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
SOURCE = "43f0305b5c38ac38a56a29ef33a8d68e886538eb"
TREE = "670ad581867e27b8476e3a69df6734c7dd5b8bad"
RUN = 47386082267
JOB = 145226659858
ARTIFACT = 15881525658
ARTIFACT_NAME = "carr-windows-" + SOURCE + "-1"
ZIP_BYTES = 4751487
ZIP_SHA256 = "aece6432e2acec46ee77d2fb65effcebd343cb5e799c2464b5accdd68fd9c57d"
TRANSPORT_GIT = "6a3bc5d92584aa570b5b7145bfb89cff64755885"
TRANSPORT_SHA256 = "fa8618d2f51a00cf7b4fb1fd5da7248806ec5c9e6cf543660700f76d4c5aff98"
TARGETS = (
    "installed-bulk-workers/result.json",
    "installed-bulk-workers/processes.json",
    "installed-bulk-workers/deadline.json",
    "installed-bulk-workers/A/result.json",
    "installed-bulk-workers/A/installed-before.json",
    "installed-bulk-workers/A/installed-after.json",
    "installed-bulk-workers/B/result.json",
    "installed-bulk-workers/B/installed-before.json",
    "installed-bulk-workers/B/installed-after.json",
    "full-bundle-workflows.json",
    "full-bundle-verified.json",
    "full-bundle-after-test-dependencies-seal.txt",
    "full-bundle-after-embedded-fixtures-seal.txt",
    "full-bundle-after-local-translation-seal.txt",
    "tested-application-wheel.json",
    "standard-installer/result.json",
)
MAX_MEMBERS = 2048
MAX_EXPANDED = 128 * 1024 * 1024
MAX_SELECTED = 2 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def main():
    started = time.monotonic()
    deadline = started + 110.0  # The enclosing Actions step still has a hard 120-second cap.
    root = Path(__file__).resolve().parents[2]
    output = root / "carr-library/ci-results/controller-contracts/original-full-U"
    output.mkdir(exist_ok=False)
    report = {
        "schema": "resonance.original-installed-bulk-artifact/1",
        "status": "FAIL", "scope": "READ_ONLY_ORIGINAL_DIAGNOSTIC",
        "reader_source_commit": os.environ.get("GITHUB_SHA"),
        "original_source": SOURCE, "original_tree": TREE,
        "original_run": RUN, "original_attempt": 1, "original_job": JOB,
        "original_result": "SUCCESS", "artifact_id": ARTIFACT,
        "artifact_bytes": ZIP_BYTES, "artifact_sha256": ZIP_SHA256,
        "deadline_seconds": 110, "actions_step_limit_seconds": 120,
        "archive_payload_executed": False, "archive_members_extracted": False,
        "application": "NOT_INSTALLED", "models": "NOT_RUN",
        "release_mutation_admitted": False,
    }

    def check_time():
        require(time.monotonic() < deadline, "Original artifact inspection deadline exceeded")

    def emit(label, value):
        check_time()
        print(label + " " + json.dumps(value, ensure_ascii=True, sort_keys=True), flush=True)

    def retain(name, value):
        (output / name).write_text(
            json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2) + "\n",
            encoding="ascii",
        )

    try:
        require(re.fullmatch(r"[0-9a-f]{40}", report["reader_source_commit"] or ""),
                "Reader event source identity is absent")
        require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY, "Reader repository mismatch")
        transport_path = root / "carr-library/scripts/retain_owner_release.py"
        transport_bytes = transport_path.read_bytes()
        require(len(transport_bytes) == 28797 and git_blob(transport_bytes) == TRANSPORT_GIT
                and hashlib.sha256(transport_bytes).hexdigest() == TRANSPORT_SHA256,
                "Reviewed read-only transport bytes changed")
        spec = importlib.util.spec_from_file_location("retained_original_transport", transport_path)
        transport = importlib.util.module_from_spec(spec)
        exec(compile(transport_bytes, str(transport_path), "exec"), transport.__dict__)
        # The non-main module supplies only Client; perform/main are never called.
        token = os.environ.get("GITHUB_TOKEN", "")
        require(token and "\r" not in token and "\n" not in token, "Read-only token is absent")
        client = transport.Client(token, "preflight", report)
        client.deadline = deadline
        require(client.mutations_admitted is False, "Mutations must remain disabled")
        prefix = "/repos/" + REPOSITORY

        commit = client.api(prefix + "/git/commits/" + SOURCE)
        run = client.api(prefix + "/actions/runs/" + str(RUN))
        job = client.api(prefix + "/actions/jobs/" + str(JOB))
        artifact = client.api(prefix + "/actions/artifacts/" + str(ARTIFACT))
        check_time()
        require(commit.get("sha") == SOURCE and commit.get("tree", {}).get("sha") == TREE,
                "Original source/tree identity changed")
        require(run.get("id") == RUN and run.get("run_attempt") == 1
                and run.get("head_sha") == SOURCE and run.get("status") == "completed"
                and run.get("conclusion") == "success"
                and run.get("path") == ".github/workflows/carr-windows.yml",
                "Original successful run identity changed")
        require(job.get("id") == JOB and job.get("run_id") == RUN
                and job.get("head_sha") == SOURCE and job.get("run_attempt") == 1
                and job.get("name") == "Windows x64 / CPython 3.11 / integrated desktop"
                and job.get("status") == "completed" and job.get("conclusion") == "success",
                "Original successful integrated job identity changed")
        original_run = artifact.get("workflow_run", {})
        require(artifact.get("id") == ARTIFACT and artifact.get("name") == ARTIFACT_NAME
                and artifact.get("size_in_bytes") == ZIP_BYTES
                and artifact.get("digest") == "sha256:" + ZIP_SHA256
                and artifact.get("expired") is False
                and original_run.get("id") == RUN and original_run.get("head_sha") == SOURCE
                and original_run.get("repository_id") == 1341777614
                and original_run.get("head_repository_id") == 1341777614,
                "Original artifact metadata changed")
        report["provenance"] = {
            "run": {key: run.get(key) for key in ("id", "run_attempt", "head_sha", "path", "status", "conclusion")},
            "job": {key: job.get(key) for key in ("id", "run_id", "run_attempt", "head_sha", "name", "status", "conclusion")},
            "artifact": {key: artifact.get(key) for key in ("id", "name", "size_in_bytes", "digest", "expired", "workflow_run")},
            "transport_git": TRANSPORT_GIT, "transport_sha256": TRANSPORT_SHA256,
        }
        retain("provenance.json", report["provenance"])
        item = {"id": ARTIFACT, "name": "original-full-U.zip",
                "bytes": ZIP_BYTES, "sha256": ZIP_SHA256}
        report["download"] = client.download(item, output)
        raw = (output / item["name"]).read_bytes()
        require(len(raw) == ZIP_BYTES and hashlib.sha256(raw).hexdigest() == ZIP_SHA256,
                "Retained original ZIP changed")
        encoded = base64.b64encode(raw).decode("ascii")
        chunks = (len(encoded) + 4095) // 4096
        emit("ORIGINAL_FULL_T_ZIP_BEGIN", {
            "artifact": ARTIFACT, "bytes": len(raw), "sha256": ZIP_SHA256,
            "encoding": "base64", "chunk_characters": 4096, "chunks": chunks,
        })
        for index, offset in enumerate(range(0, len(encoded), 4096), 1):
            check_time()
            print("ORIGINAL_FULL_T_ZIP_BASE64 %04d/%04d %s" %
                  (index, chunks, encoded[offset:offset + 4096]), flush=True)
        emit("ORIGINAL_FULL_T_ZIP_END", {"chunks": chunks, "sha256": ZIP_SHA256})

        inventory = []
        selected = {target: {"status": "ABSENT"} for target in TARGETS}
        seen = set()
        with zipfile.ZipFile(output / item["name"], "r") as archive:
            members = archive.infolist()
            require(0 < len(members) <= MAX_MEMBERS, "Original ZIP member count exceeded bound")
            require(sum(info.file_size for info in members) <= MAX_EXPANDED,
                    "Original ZIP expanded bytes exceeded bound")
            for info in members:
                check_time()
                name = info.filename
                clean = name[:-1] if info.is_dir() else name
                require(clean and len(name) <= 1024 and "\0" not in name
                        and "\\" not in name and ":" not in name
                        and all(part not in ("", ".", "..") for part in clean.split("/")),
                        "Original ZIP contains an ambiguous member name")
                require(name.casefold() not in seen, "Original ZIP contains duplicate members")
                seen.add(name.casefold())
                kind = stat.S_IFMT(info.external_attr >> 16)
                require(not (info.flag_bits & 1)
                        and kind in ((0, stat.S_IFDIR) if info.is_dir() else (0, stat.S_IFREG)),
                        "Original ZIP contains encrypted or non-regular payload")
                matches = [target for target in TARGETS
                           if name == target or name.endswith("/" + target)]
                require(len(matches) <= 1, "Original ZIP selected member is ambiguous")
                if matches:
                    require(selected[matches[0]]["status"] == "ABSENT"
                            and info.file_size <= MAX_SELECTED, "Selected original is duplicated or oversized")
                size, crc, digest = 0, 0, hashlib.sha256()
                capture = bytearray() if matches else None
                with archive.open(info, "r") as source:
                    while True:
                        check_time()
                        chunk = source.read(65536)
                        if not chunk:
                            break
                        size += len(chunk)
                        require(size <= info.file_size, "Original member exceeds its declared size")
                        crc = zlib.crc32(chunk, crc)
                        digest.update(chunk)
                        if capture is not None:
                            capture.extend(chunk)
                require(size == info.file_size and (crc & 0xFFFFFFFF) == info.CRC,
                        "Original member size or CRC mismatch")
                row = {"path": name, "directory": info.is_dir(), "bytes": size,
                       "compressed_bytes": info.compress_size, "crc32": "%08x" % info.CRC,
                       "sha256": digest.hexdigest(), "crc_verified": True}
                inventory.append(row)
                if matches:
                    content = bytes(capture)
                    selected[matches[0]] = dict(row, status="PRESENT",
                        base64=base64.b64encode(content).decode("ascii"))
                    try:
                        selected[matches[0]]["utf8_text"] = content.decode("utf-8")
                    except UnicodeDecodeError:
                        selected[matches[0]]["utf8_text"] = None
                emit("ORIGINAL_ZIP_MEMBER", row)
        retain("member-manifest.json", inventory)
        retain("selected-originals.json", selected)
        for target, value in selected.items():
            if value["status"] == "ABSENT":
                emit("ORIGINAL_SELECTED_ABSENT", {"target": target, "status": "ABSENT"})
                continue
            payload = value["base64"]
            parts = (len(payload) + 4095) // 4096
            metadata = {key: item for key, item in value.items()
                        if key not in ("base64", "utf8_text")}
            emit("ORIGINAL_SELECTED_BEGIN", dict(
                metadata, target=target, encoding="base64", chunk_characters=4096, chunks=parts))
            for index, offset in enumerate(range(0, len(payload), 4096), 1):
                check_time()
                print("ORIGINAL_SELECTED_BASE64 %s %04d/%04d %s" %
                      (target, index, parts, payload[offset:offset + 4096]), flush=True)
            emit("ORIGINAL_SELECTED_END", {
                "target": target, "chunks": parts, "bytes": value["bytes"],
                "sha256": value["sha256"],
            })
        require(transport_path.read_bytes() == transport_bytes,
                "Read-only transport changed during inspection")
        check_time()
        report["members"] = len(inventory)
        report["expanded_bytes"] = sum(row["bytes"] for row in inventory)
        report["selected_presence"] = {target: value["status"] for target, value in selected.items()}
        report["all_member_sizes_crc_sha256_verified"] = True
        report["status"] = "ORIGINAL_READ_COMPLETE"
    except Exception as error:
        report["error"] = {"type": type(error).__name__, "message": str(error)[:2048]}
    finally:
        report["elapsed_seconds"] = time.monotonic() - started
        retain("readback.json", report)
        print("ORIGINAL_FULL_T_READBACK " + json.dumps(
            report, ensure_ascii=True, sort_keys=True), flush=True)
    return 0 if report["status"] == "ORIGINAL_READ_COMPLETE" else 1


if __name__ == "__main__":
    sys.exit(main())
