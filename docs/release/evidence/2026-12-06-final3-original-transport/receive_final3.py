"""Transport three existing public delivery originals; never build or execute payload.

New receiver for a concrete unavailable local host. It does not reconstruct the
unavailable historical verifier. Archive admission delegates to the unchanged,
byte-pinned create_delivery.verify_complete_archive and sibling installer.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import time
import traceback
import unicodedata
import zipfile

MIB = 1024 * 1024
GIB = 1024 * MIB
PROFILE = {
    "branch": "resonance/owner-canonical-convergence-20261204",
    "job_id": 146030145205,
    "job_key": "owner-install",
    "job_name": "Windows x64 / real owner setup and transferred base",
    "repository": "Oleksii-debug/AudioTacticalFPS",
    "run_attempt": 1,
    "run_id": 47633167320,
    "source_commit": "8d01ab3db8bfbec253ab4d293ee15433567a4798",
    "source_tree": "16ae9121c681a7391b156aaf168656ae964f57fa",
    "workflow_id": 438995974,
    "workflow_path": ".github/workflows/resonance-owner-install.yml"
}
SOURCE = "c12c71fd09681c7bbd650a7ba74a44b254a734e5"
REPOSITORY_ID = 1341777614
BRANCH = "ops/resonance-final3-original-transport-8d01-20261206"
PUBLIC_NAMES = ("Resonance-Windows-8d01ab3db8bf.zip",
                "START_HERE_UK.txt", "delivery-verification.json")
API_NAMES = ("owner-producer-run.json", "owner-producer-attempt-jobs.json",
             "owner-producer-artifacts.json")
SELECTED = {
    "direct-delivery.json": MIB,
    "user-delivery-files.json": MIB,
    "transfer-base-manifest.json": 8 * MIB,
    "START_HERE_UK.txt": MIB,
    "delivery-verification.json": MIB,
}
TRUSTED = {
    "create_delivery.py": {
        "bytes": 40612,
        "sha256": "09435582c2f1da47e2b4ba6e2b7967e8a41aeba9df8ee4a9a1de3e6ade621ead",
        "git_blob": "cfd02c96534771900a1b4c4f66ce060cd4fab738"},
    "install_windows.py": {
        "bytes": 25222,
        "sha256": "aa5448febb6df3a2ec23a6e634acc2f3ff7761b8f5b1fd0c31ade31ecb56b1f8",
        "git_blob": "cf4c47db526c68b820ea7630cb9ecaa3b55db9f8"},
}
RELAY_PROGRAMS = {
    "transport/receive_and_render.py": {
        "bytes": 49835,
        "sha256": "cd75449e043cd6dbb5236386f5cb3b5db188e42827f7933ea8b13829ffe9a12a",
        "git_blob": "402a8606aa1f1b65193f121a211aaa26f878a0cf"},
    "transport/bindings.json": {
        "bytes": 5553,
        "sha256": "cb90d31d0c83b9dc89e3120cbc918fd795f9d5b977e92a2bebf4b1820324d521",
        "git_blob": "e63a6b949d6a1012b80857eae1fac2c485d7d45d"},
}
FIRST_FREEZE = "c126d8b16660036c9c3eef560102932394fe46b49c1cb1bbd165647ff31bf7b2"


def require(value, message):
    if not value:
        raise ValueError(message)


def integer(value, low=1, high=2 ** 63 - 1):
    return type(value) is int and low <= value <= high


def digest(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value) is not None


def raw_identity(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "git_blob": hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()}


def short_identity(raw):
    identity = raw_identity(raw)
    return {key: identity[key] for key in ("bytes", "sha256")}


def decode(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "duplicate JSON key")
            result[key] = value
        return result
    def number(text):
        value = float(text)
        require(math.isfinite(value), "nonfinite JSON number")
        return value
    value = json.loads(raw.decode("utf-8-sig", errors="strict"),
                       object_pairs_hook=pairs, parse_float=number, parse_constant=number)
    pending = [(value, 1)]
    while pending:
        item, depth = pending.pop()
        require(depth <= 64, "JSON nesting exceeds bound")
        if isinstance(item, dict):
            pending.extend((v, depth + 1) for v in item.values() if isinstance(v, (dict, list)))
        elif isinstance(item, list):
            pending.extend((v, depth + 1) for v in item if isinstance(v, (dict, list)))
    return value


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def regular(path, limit, empty=False):
    value = path.lstat()
    require(stat.S_ISREG(value.st_mode) and value.st_nlink == 1
            and (empty or value.st_size > 0) and 0 <= value.st_size <= limit,
            "bounded regular file required")
    return value


def read(path, limit, empty=False):
    before = regular(path, limit, empty)
    with path.open("rb", buffering=0) as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "file changed before read")
        raw = stream.read(limit + 1)
        require(len(raw) == before.st_size and stamp(os.fstat(stream.fileno())) == stamp(before)
                and stamp(path.lstat()) == stamp(before), "file changed during read")
    return raw


def file_identity(path, limit, empty=False):
    before = regular(path, limit, empty)
    sha = hashlib.sha256()
    git_sha = hashlib.sha1(b"blob " + str(before.st_size).encode("ascii") + b"\0")
    count = 0
    with path.open("rb", buffering=0) as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "file changed before digest")
        while block := stream.read(MIB):
            count += len(block)
            require(count <= limit, "file exceeds streaming bound")
            sha.update(block)
            git_sha.update(block)
        require(count == before.st_size and stamp(os.fstat(stream.fileno())) == stamp(before)
                and stamp(path.lstat()) == stamp(before), "file changed during digest")
    return {"bytes": count, "sha256": sha.hexdigest(), "git_blob": git_sha.hexdigest()}


def write(path, raw):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb", buffering=0) as stream:
        require(stream.write(raw) == len(raw), "incomplete original write")
        stream.flush()
        os.fsync(stream.fileno())
    require(read(path, max(1, len(raw)), empty=True) == raw, "original copy differs")


def save(path, value):
    write(path, encoded(value))


def json_file(path, limit=8 * MIB):
    return decode(read(path, limit))


def safe_name(name):
    require(type(name) is str and 0 < len(name.encode("utf-8")) <= 2048
            and "\\" not in name and ":" not in name and not name.startswith("/")
            and PurePosixPath(name).as_posix() == name
            and len(name.split("/")) <= 64
            and all(p not in ("", ".", "..", ".git") for p in name.split("/"))
            and not any(unicodedata.category(c) in ("Cc", "Cs") for c in name),
            "unsafe original member path")
    return name


def folded(name):
    return unicodedata.normalize("NFC", name).casefold()


@contextmanager
def bounded_zip(path, max_raw, max_entries, max_total, max_member):
    before = regular(path, max_raw)
    with path.open("rb", buffering=0) as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "ZIP changed before opening")
        end = zipfile._EndRecData(stream)
        require(end is not None and 0 <= end[zipfile._ECD_SIZE] <= 32 * MIB
                and 0 <= end[zipfile._ECD_ENTRIES_TOTAL] <= max_entries
                and end[zipfile._ECD_ENTRIES_THIS_DISK] == end[zipfile._ECD_ENTRIES_TOTAL]
                and end[zipfile._ECD_DISK_NUMBER] == end[zipfile._ECD_DISK_START] == 0
                and 0 <= end[zipfile._ECD_OFFSET] <= end[zipfile._ECD_OFFSET] + end[zipfile._ECD_SIZE] <= before.st_size,
                "ZIP directory exceeds original transport bounds")
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            infos, files, names, prefixes, total = archive.infolist(), {}, set(), {}, 0
            require(len(infos) == end[zipfile._ECD_ENTRIES_TOTAL], "ZIP count differs")
            for info in infos:
                is_dir = info.is_dir()
                name = safe_name(info.filename[:-1] if is_dir else info.filename)
                key = folded(name)
                require(info.orig_filename == info.filename and key not in names
                        and stat.S_IFMT(info.external_attr >> 16) in ((0, stat.S_IFDIR) if is_dir else (0, stat.S_IFREG))
                        and not info.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT
                        and (is_dir or not info.external_attr & stat.FILE_ATTRIBUTE_DIRECTORY)
                        and not info.flag_bits & (1 | 0x40 | 0x2000)
                        and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        and 0 <= info.file_size <= max_member
                        and (not is_dir or info.file_size == 0),
                        "duplicate, linked, encrypted or oversized ZIP member")
                names.add(key)
                parts = name.split("/")
                for index in range(1, len(parts) + 1):
                    prefix = "/".join(parts[:index])
                    entry = (prefix, not is_dir and index == len(parts))
                    require(prefixes.setdefault(folded(prefix), entry) == entry, "ZIP path alias or file/directory collision")
                if not is_dir:
                    files[name] = info
                    total += info.file_size
            require(total <= max_total, "ZIP unpacked size exceeds bound")
            yield archive, files
        require(stamp(os.fstat(stream.fileno())) == stamp(before)
                and stamp(path.lstat()) == stamp(before), "ZIP changed while reading")


def member(archive, info, limit, destination=None):
    require(info.file_size <= limit, "selected original member exceeds bound")
    sha = hashlib.sha256()
    git_sha = hashlib.sha1(b"blob " + str(info.file_size).encode("ascii") + b"\0")
    count = 0
    output = None
    try:
        if destination is not None:
            destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            output = os.fdopen(os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb", buffering=0)
        with archive.open(info) as stream:
            while block := stream.read(MIB):
                count += len(block)
                require(count <= limit and count <= info.file_size, "ZIP member grew")
                sha.update(block)
                git_sha.update(block)
                if output is not None:
                    require(output.write(block) == len(block), "incomplete ZIP member copy")
        require(count == info.file_size, "ZIP member byte count differs")
        if output is not None:
            output.flush()
            os.fsync(output.fileno())
    finally:
        if output is not None:
            output.close()
    result = {"bytes": count, "sha256": sha.hexdigest(), "git_blob": git_sha.hexdigest()}
    if destination is not None:
        require(file_identity(destination, limit, empty=True) == result, "retained original member differs")
    return result


def one_file(directory):
    entries = list(directory.iterdir())
    require(len(entries) == 1 and entries[0].is_file() and not entries[0].is_symlink(),
            "one raw original download is required")
    return entries[0]


def output(values):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        for key, value in values.items():
            require(re.fullmatch("[a-z_]+", key) and re.fullmatch("[1-9][0-9]*", str(value)),
                    "only positive artifact/run IDs may enter action outputs")
            stream.write(key + "=" + str(value) + "\n")


def prepare(args, cfg):
    require(sys.version_info[:3] == (3, 11, 18) and not sys.flags.optimize, "pinned read-only interpreter required")
    require(cfg["schema"] == "resonance.final3-original-transport-binding/1"
            and cfg["profile"] == PROFILE and cfg["source_commit"] == SOURCE
            and cfg["branch"] == BRANCH, "fixed final owner binding differs")
    require(os.environ.get("GITHUB_REPOSITORY") == PROFILE["repository"]
            and os.environ.get("GITHUB_REF") == "refs/heads/" + BRANCH
            and os.environ.get("GITHUB_RUN_ATTEMPT") == "1", "one exact receiving route required")
    relay = cfg["relay"]
    require(all(integer(relay.get(key)) for key in ("run_id", "run_attempt", "workflow_id", "job_id"))
            and relay["run_attempt"] == 1
            and re.fullmatch("[0-9a-f]{40}", relay.get("control_commit") or "") is not None
            and relay.get("observed_conclusion") == "success", "actual successful relay binding is still unbound")
    artifact = relay["artifact"]
    require(integer(artifact.get("id")) and integer(artifact.get("bytes"), high=2 * GIB + 64 * MIB)
            and digest(artifact.get("sha256"))
            and artifact.get("name") == "resonance-owner-original-transport-" + str(relay["run_id"]) + "-1",
            "actual original relay artifact is still unbound")
    expected_manifest = relay["retention_manifest"]
    require(integer(expected_manifest.get("bytes"), high=8 * MIB) and digest(expected_manifest.get("sha256"))
            and re.fullmatch("[0-9a-f]{40}", expected_manifest.get("git_blob") or "") is not None,
            "actual retained manifest identity is still unbound")
    require(not args.work.exists(), "fresh final3 work directory required")
    args.work.mkdir(mode=0o700, parents=True)
    (args.work / "private").mkdir(mode=0o700)
    (args.work / "raw").mkdir(mode=0o700)
    write(args.work / "private/control/bindings.json", read(args.bindings, MIB))
    write(args.work / "private/control/receive_final3.py", read(Path(__file__), MIB))
    assets = args.assets / "carr-library/packaging"
    for name, expected in TRUSTED.items():
        require(raw_identity(read(assets / name, MIB)) == expected, "unchanged archive verifier asset differs")
    head = subprocess.check_output(["git", "-C", str(args.assets), "rev-parse", "HEAD"], text=True).strip()
    tree = subprocess.check_output(["git", "-C", str(args.assets), "rev-parse", "HEAD^{tree}"], text=True).strip()
    require(head == PROFILE["source_commit"] and tree == PROFILE["source_tree"], "trusted owner checkout differs")
    save(args.work / "private/prepared.json", {"status": "PINNED_ORIGINAL_RECEIVING_PREPARED", "profile": PROFILE,
         "relay_binding": relay, "trusted_archive_assets": TRUSTED, "product_execution": "NOT_RUN"})
    output({"relay_run_id": relay["run_id"], "relay_artifact_id": artifact["id"]})


def receive_relay(args, cfg):
    private = args.work / "private"
    incoming = one_file(args.work / "raw/relay")
    expected = cfg["relay"]["artifact"]
    actual = file_identity(incoming, 2 * GIB + 64 * MIB)
    require(actual["bytes"] == expected["bytes"] and actual["sha256"] == expected["sha256"],
            "original relay raw bytes differ")
    wanted = {"api/" + name: 2 * MIB for name in API_NAMES}
    wanted.update({
        "api/api-admission.json": 2 * MIB,
        "api/original-wheel-and-inputs-admission.json": 32 * MIB,
        "control-handoff.json": 8 * MIB,
    })
    with bounded_zip(incoming, 2 * GIB + 64 * MIB, 10000, 2 * GIB + 8 * MIB, 512 * MIB) as (archive, files):
        require("retention-manifest.json" in files, "original relay manifest is absent")
        manifest_path = private / "relay-retention-manifest.json"
        manifest_identity = member(archive, files["retention-manifest.json"], 8 * MIB, manifest_path)
        require(manifest_identity == cfg["relay"]["retention_manifest"], "original relay manifest identity differs")
        manifest = json_file(manifest_path)
        rows = manifest.get("members")
        require(manifest.get("schema") == "resonance.original-transport-retention/1"
                and manifest.get("source") == SOURCE and manifest.get("owner") == PROFILE["source_commit"]
                and manifest.get("run_id") == str(cfg["relay"]["run_id"])
                and manifest.get("attempt") == str(cfg["relay"]["run_attempt"])
                and type(rows) is dict and 1 <= len(rows) <= 5000
                and set(files) == set(rows) | {"retention-manifest.json"}
                and manifest.get("private_originals_not_printed") is True
                and all(manifest.get(k) is False for k in ("new_product_tests", "new_proof", "new_freeze"))
                and manifest.get("consumer_activation") == "NOT_RUN",
                "relay retention inventory or identity differs")
        for name, identity in RELAY_PROGRAMS.items():
            require(rows.get(name) == identity, "relay did not retain the reviewed unchanged receiver")
        owner_archives = [name for name in rows if name.startswith("owner-download/")]
        require(len(owner_archives) == 1 and set(wanted).issubset(rows), "retained owner/API originals are missing")
        owner_name = safe_name(owner_archives[0])
        total = 0
        for name, expected_row in rows.items():
            safe_name(name)
            require(type(expected_row) is dict and integer(expected_row.get("bytes"), low=0, high=512 * MIB)
                    and digest(expected_row.get("sha256"))
                    and re.fullmatch("[0-9a-f]{40}", expected_row.get("git_blob") or "") is not None,
                    "invalid original relay inventory row")
            destination = (args.work / "raw/owner-evidence.zip") if name == owner_name else (
                private / "relay" / name if name in wanted else None)
            limit = 512 * MIB if name == owner_name else wanted.get(name, 512 * MIB)
            actual_row = member(archive, files[name], limit, destination)
            require(actual_row == expected_row, "original relay retained member checksum differs")
            total += actual_row["bytes"]
        require(total == manifest.get("total_bytes") and total <= 2 * GIB, "relay retained total differs")
    save(private / "relay-receiving.json", {
        "status": "SAME_RELAY_ORIGINALS_READ", "raw_relay": actual,
        "retention_manifest": manifest_identity, "owner_zip_member": owner_name,
        "owner_zip_identity": rows[owner_name], "relay_member_count": len(rows),
        "relay_binary_transports": 1, "owner_EVIDENCE_recaptures": 0, "original_API_recaptures": 0})
    receive_owner_metadata(args, cfg)


def time_value(value):
    require(type(value) is str, "original API timestamp is absent")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(result.tzinfo is not None, "original API timestamp has no timezone")
    return result


def check_artifact(row, artifact_id, size, checksum, run, job):
    require(integer(artifact_id) and integer(size, high=2 * GIB - 1) and digest(checksum)
            and row.get("id") == artifact_id and row.get("expired") is False
            and row.get("size_in_bytes") == size and row.get("digest") == "sha256:" + checksum,
            "public original artifact identity differs")
    safe_name(row["name"])
    wr = row.get("workflow_run", {})
    require(wr.get("id") == PROFILE["run_id"] and wr.get("head_sha") == PROFILE["source_commit"]
            and wr.get("head_branch") == PROFILE["branch"]
            and wr.get("repository_id") == wr.get("head_repository_id") == REPOSITORY_ID,
            "public original artifact repository or head differs")
    if "run_attempt" in wr:
        require(wr["run_attempt"] == PROFILE["run_attempt"], "artifact attempt differs")
    api = "https://api.github.com/repos/" + PROFILE["repository"] + "/actions/artifacts/" + str(artifact_id)
    url = "https://github.com/" + PROFILE["repository"] + "/actions/runs/" + str(PROFILE["run_id"]) + "/artifacts/" + str(artifact_id)
    require(row.get("url") == api and row.get("archive_download_url") == api + "/zip",
            "original artifact API URL differs")
    require(time_value(run["created_at"]) <= time_value(row["created_at"]) <= time_value(job["completed_at"])
            and time_value(row["created_at"]) <= time_value(row["updated_at"]) <= time_value(run["updated_at"]),
            "original artifact timestamps are not from this completed attempt")
    return url


def receive_owner_metadata(args, cfg):
    private = args.work / "private"
    area = private / "relay/api"
    raw_api = {name: read(area / name, 2 * MIB) for name in API_NAMES}
    run, jobs, listing = (decode(raw_api[name]) for name in API_NAMES)
    metadata = json_file(area / "api-admission.json", 2 * MIB)
    full = json_file(area / "original-wheel-and-inputs-admission.json", 32 * MIB)
    handoff = json_file(private / "relay/control-handoff.json")
    require(metadata.get("schema") == 1 and metadata.get("status") == "EXACT_SUCCESSFUL_OWNER_PRODUCER"
            and metadata.get("binding") == PROFILE
            and metadata.get("original_api_metadata") == {name: short_identity(raw) for name, raw in raw_api.items()},
            "same admitted original API bytes are required")
    require(full.get("schema") == 1 and full.get("status") == "EXACT_OWNER_TESTED_WHEEL_ADMITTED"
            and full.get("binding") == PROFILE and type(full.get("retained_inputs")) is dict
            and len(full["retained_inputs"]) == 11
            and full.get("owner_job_evidence") == "ORIGINAL_B_TO_ACTUAL_I_RECEIPTS",
            "same existing full original11 admission is required")
    require(handoff.get("schema") == "resonance.public-consumer-control-handoff/1"
            and handoff.get("status") == "ORIGINALS_ADMITTED_CONTROLS_RENDERED_NOT_ACTIVATED"
            and handoff.get("profile") == PROFILE and handoff.get("first_freeze_sha256") == FIRST_FREEZE
            and handoff.get("owner_admission") == file_identity(area / "original-wheel-and-inputs-admission.json", 32 * MIB),
            "relay final handoff does not bind this full original admission")
    require(run.get("id") == PROFILE["run_id"] and run.get("run_attempt") == PROFILE["run_attempt"]
            and run.get("workflow_id") == PROFILE["workflow_id"] and run.get("head_sha") == PROFILE["source_commit"]
            and run.get("head_branch") == PROFILE["branch"] and run.get("path") == PROFILE["workflow_path"]
            and run.get("event") == "push" and run.get("status") == "completed" and run.get("conclusion") == "success"
            and run.get("repository", {}).get("id") == REPOSITORY_ID
            and run["repository"].get("full_name") == PROFILE["repository"],
            "original API does not show the exact successful core")
    require(jobs.get("total_count") == 1 and type(jobs.get("jobs")) is list and len(jobs["jobs"]) == 1,
            "original exact single owner job is required")
    job = jobs["jobs"][0]
    require(job.get("id") == PROFILE["job_id"] and job.get("run_id") == PROFILE["run_id"]
            and job.get("run_attempt") == PROFILE["run_attempt"] and job.get("head_sha") == PROFILE["source_commit"]
            and job.get("name") == PROFILE["job_name"] and job.get("status") == "completed"
            and job.get("conclusion") == "success" and integer(job.get("runner_id")),
            "original successful owner job differs")
    steps = job.get("steps")
    require(type(steps) is list, "owner step originals are absent")
    for name in (
        "Archive only the unchanged transferable base after native acceptance",
        "Retain the exact complete ZIP for one extraction",
        "Require the consumer download to preserve the verified ZIP bytes",
        "Retain the exact installation instructions beside the complete ZIP",
        "Retain the exact delivery verification beside the complete ZIP",
        "Require both user-facing sidecar uploads to preserve their original bytes",
    ):
        selected = [step for step in steps if step.get("name") == name]
        require(len(selected) == 1 and selected[0].get("status") == "completed"
                and selected[0].get("conclusion") == "success", "original delivery step did not succeed")
    require(integer(listing.get("total_count"), high=100) and type(listing.get("artifacts")) is list
            and len(listing["artifacts"]) == listing["total_count"], "complete original artifact listing required")
    rows = listing["artifacts"]
    require(all(type(row) is dict and integer(row.get("id")) for row in rows)
            and len({row["id"] for row in rows}) == len(rows), "duplicate or invalid original artifact ID")
    original_evidence = metadata["artifact"]
    matches = [row for row in rows if row["id"] == original_evidence["id"]]
    require(len(matches) == 1 and original_evidence["name"] == "Resonance-owner-install-evidence-" + PROFILE["source_commit"]
            and {key: matches[0][key] for key in ("id", "name", "size_in_bytes", "digest")} == original_evidence,
            "same original owner EVIDENCE identity differs")
    check_artifact(matches[0], original_evidence["id"], original_evidence["size_in_bytes"],
                   original_evidence["digest"][7:], run, job)
    owner_zip = args.work / "raw/owner-evidence.zip"
    owner_identity = file_identity(owner_zip, 512 * MIB)
    require(owner_identity["bytes"] == original_evidence["size_in_bytes"]
            and "sha256:" + owner_identity["sha256"] == original_evidence["digest"],
            "retained same owner ZIP identity differs")
    with bounded_zip(owner_zip, 512 * MIB, 50000, 2 * GIB, 2 * GIB) as (archive, files):
        require(set(SELECTED).issubset(files), "original delivery receipts or sidecars are absent")
        for name, limit in SELECTED.items():
            member(archive, files[name], limit, private / "owner-originals" / name)
    original = {name: read(private / "owner-originals" / name, limit) for name, limit in SELECTED.items()}
    direct = decode(original["direct-delivery.json"])
    users = decode(original["user-delivery-files.json"])
    delivery = decode(original["delivery-verification.json"])
    manifest_raw = original["transfer-base-manifest.json"]
    manifest = decode(manifest_raw)
    for receipt in (direct, users):
        require(type(receipt.get("schema")) is int and receipt["schema"] == 1 and receipt.get("status") == "PASS"
                and receipt.get("source_commit") == PROFILE["source_commit"]
                and receipt.get("source_tree") == PROFILE["source_tree"]
                and receipt.get("user_extractions_required") == 1
                and receipt.get("payload_rebuilt") is False and receipt.get("payload_rearchived") is False,
                "original direct/user delivery receipt differs")
    require(direct.get("source_run_id") == PROFILE["run_id"]
            and direct.get("source_run_attempt") == PROFILE["run_attempt"]
            and direct.get("transferred_supplemental_runtime") is False
            and direct.get("transferred_ffmpeg") is False, "direct delivery producer identity or transfer scope differs")
    require(type(delivery.get("schema")) is int and delivery["schema"] == 1
            and delivery.get("kind") == "private-local-complete-delivery"
            and delivery.get("source_commit") == PROFILE["source_commit"]
            and delivery.get("source_tree") == PROFILE["source_tree"]
            and delivery.get("archive_prefix") == "Universal-Research-Library/"
            and delivery.get("installation_route") == "owner-local"
            and delivery.get("setup_entrypoint") == "SetupOnThisPC.cmd"
            and delivery.get("boundaries", {}).get("manifest_unchanged") is True
            and delivery["boundaries"].get("both_archives_required") is False,
            "original complete delivery report differs")
    require(type(manifest.get("schema")) is int and manifest["schema"] == 1
            and manifest.get("source_commit") == PROFILE["source_commit"] and type(manifest.get("files")) is dict
            and 1 <= len(manifest["files"]) <= 50000, "original transfer manifest identity differs")
    manifest_identity = short_identity(manifest_raw)
    require(delivery.get("manifest_sha256") == direct.get("manifest_sha256") == full.get("base_manifest_sha256") == manifest_identity["sha256"]
            and delivery.get("manifest_bytes") == manifest_identity["bytes"]
            and delivery.get("manifest_payload_files") == len(manifest["files"])
            and full["retained_inputs"].get("transfer-base-manifest.json") == manifest_identity,
            "complete report, original11 admission and original manifest bytes differ")
    require(type(delivery.get("archives")) is dict and set(delivery["archives"]) == {"complete"},
            "one original complete archive is required")
    complete = delivery["archives"]["complete"]
    require(complete.get("path") == direct.get("archive_name") == users.get("archive_name") == PUBLIC_NAMES[0]
            and complete.get("sha256") == direct.get("archive_sha256") == users.get("archive_sha256")
            and digest(complete["sha256"]) and integer(complete.get("bytes"), high=2 * GIB - 1)
            and complete["bytes"] == direct.get("archive_bytes")
            and complete.get("reused") is False
            and complete.get("entries") == len(manifest["files"]) + 1
            and integer(complete.get("payload_bytes"), high=2 * GIB - 1),
            "original complete ZIP properties differ")
    require(users.get("archive_artifact_id") == direct.get("artifact_id")
            and users.get("archive_artifact_url") == direct.get("artifact_url")
            and direct.get("artifact_digest") == complete["sha256"], "original ZIP artifact receipts disagree")
    sidecars = users.get("files")
    require(type(sidecars) is list and len(sidecars) == 2
            and [row.get("name") for row in sidecars] == list(PUBLIC_NAMES[1:]),
            "exact two original public sidecars required")
    descriptors = [{"name": PUBLIC_NAMES[0], "bytes": complete["bytes"], "sha256": complete["sha256"],
                    "artifact_id": direct["artifact_id"], "artifact_url": direct["artifact_url"],
                    "artifact_digest": direct["artifact_digest"]}] + sidecars
    require(all(integer(row.get("artifact_id")) for row in descriptors)
            and len({row["artifact_id"] for row in descriptors}) == 3
            and original_evidence["id"] not in {row["artifact_id"] for row in descriptors},
            "three distinct public original artifact IDs required")
    public = []
    for row in descriptors:
        name = row["name"]
        require(row.get("artifact_digest") == row.get("sha256") and digest(row.get("sha256")),
                "original public upload digest differs")
        if name in PUBLIC_NAMES[1:]:
            raw = original[name]
            require(integer(row.get("bytes"), high=MIB)
                    and short_identity(raw) == {"bytes": row["bytes"], "sha256": row["sha256"]},
                    "original public sidecar copy differs")
            require(raw.decode("utf-8", errors="strict").encode("utf-8") == raw, "public sidecar UTF-8 differs")
        matches = [candidate for candidate in rows if candidate["id"] == row["artifact_id"]]
        require(len(matches) == 1, "public original is missing from original API listing")
        api = matches[0]
        url = check_artifact(api, row["artifact_id"], row["bytes"], row["sha256"], run, job)
        require(row.get("artifact_url") == url, "public original provider URL differs")
        public.append({"name": name, "bytes": row["bytes"], "sha256": row["sha256"],
                       "artifact_id": row["artifact_id"], "artifact_name": api["name"],
                       "artifact_url": url, "artifact_API_url": api["url"],
                       "archive_download_url": api["archive_download_url"],
                       "artifact_digest": api["digest"]})
    save(private / "derived-original-user-files.json", {
        "schema": "resonance.original-user-file-bindings/1", "profile": PROFILE,
        "files": public, "base_manifest": manifest_identity, "original_evidence": original_evidence,
        "existing_full_admission": file_identity(area / "original-wheel-and-inputs-admission.json", 32 * MIB),
        "original_API": {name: short_identity(raw) for name, raw in raw_api.items()},
        "API_originals_recaptured": False, "owner_EVIDENCE_recaptured": False})
    output(dict(zip(("complete_artifact_id", "guide_artifact_id", "verification_artifact_id"),
                    (row["artifact_id"] for row in public))))


def verify(args, cfg):
    private = args.work / "private"
    bound = json_file(private / "derived-original-user-files.json")
    require(bound.get("profile") == PROFILE and [row["name"] for row in bound["files"]] == list(PUBLIC_NAMES),
            "previously derived original public bindings differ")
    copies = {}
    for directory, row in zip(("complete", "guide", "verification"), bound["files"]):
        path = one_file(args.work / "raw" / directory)
        identity = file_identity(path, (2 * GIB - 1) if directory == "complete" else MIB)
        require({key: identity[key] for key in ("bytes", "sha256")} ==
                {key: row[key] for key in ("bytes", "sha256")}, "transported public original differs")
        if directory != "complete":
            require(read(path, MIB) == read(private / "owner-originals" / row["name"], MIB),
                    "transported public sidecar differs from same owner ZIP original")
        copies[row["name"]] = (path, identity)
    assets = args.assets / "carr-library/packaging"
    for name, expected in TRUSTED.items():
        require(raw_identity(read(assets / name, MIB)) == expected, "trusted archive checker changed")
    spec = importlib.util.spec_from_file_location("final3_unchanged_create_delivery", assets / "create_delivery.py")
    trusted = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(trusted)
    manifest_raw = read(private / "owner-originals/transfer-base-manifest.json", 8 * MIB)
    deadline = time.monotonic() + 1800
    # The only archive validator call. No builder, extraction, installation or payload execution.
    result = trusted.verify_complete_archive(copies[PUBLIC_NAMES[0]][0], manifest_raw, PROFILE["source_commit"],
                                              cancelled=lambda: time.monotonic() >= deadline)
    delivery = json_file(private / "owner-originals/delivery-verification.json", MIB)
    complete = delivery["archives"]["complete"]
    require({key: result[key] for key in ("sha256", "bytes", "entries", "payload_bytes")} ==
            {key: complete[key] for key in ("sha256", "bytes", "entries", "payload_bytes")},
            "unchanged complete archive verification differs from original report")
    for directory, row in zip(("complete", "guide", "verification"), bound["files"]):
        require(file_identity(copies[row["name"]][0], (2 * GIB - 1) if directory == "complete" else MIB) ==
                copies[row["name"]][1], "public original changed after archive admission")
    require(short_identity(manifest_raw) == bound["base_manifest"], "original manifest binding changed")
    save(private / "final3-original-admission.json", {
        "schema": "resonance.final3-original-admission/1", "status": "THREE_EXISTING_USER_ORIGINALS_VERIFIED",
        "profile": PROFILE, "elected_source_commit": SOURCE, "owner_commit": PROFILE["source_commit"], "relay": cfg["relay"],
        "original_API": bound["original_API"], "existing_full_admission": bound["existing_full_admission"],
        "original_evidence": bound["original_evidence"], "base_manifest": bound["base_manifest"],
        "trusted_validator": TRUSTED, "validator_call": "verify_complete_archive(raw_original_zip, original_manifest_bytes, actual_owner)",
        "archive_result": {key: result[key] for key in ("sha256", "bytes", "entries", "payload_bytes")},
        "files": bound["files"],
        "receiving": {"relay_transports": 1, "public_file_transports": 3, "owner_EVIDENCE_recaptures": 0,
                      "original_API_recaptures": 0, "archive_verifier_calls": 1,
                      "new_proofs": 0, "new_freezes": 0, "product_tests": 0},
        "payload_rebuilt": False, "payload_rearchived": False, "payload_extracted": False,
        "payload_executed": False, "Library_save_claimed": False,
        "product_ZIP_location": "UNCHANGED_ORIGINAL_PROVIDER_ARTIFACT",
        "sidecar_copy_comparison": "EXACT_ORIGINAL_OWNER_ZIP_BYTES",
        "historical_unavailable_verifier_reconstructed": False})


def seal(args, cfg):
    private = args.work / "private"
    require(private.is_dir(), "prepared metadata retention directory required")
    rows, total = {}, 0
    for path in sorted(private.rglob("*")):
        require(not path.is_symlink(), "metadata retention contains a symlink")
        if path.is_dir():
            continue
        name = safe_name(path.relative_to(private).as_posix())
        require(name != "retention-manifest.json", "retention manifest already exists")
        identity = file_identity(path, 64 * MIB, empty=True)
        rows[name] = identity
        total += identity["bytes"]
        require(len(rows) <= 100 and total <= 128 * MIB, "metadata-only retention exceeds bound")
    save(private / "retention-manifest.json", {
        "schema": "resonance.final3-metadata-retention/1", "owner": PROFILE["source_commit"],
        "source": SOURCE, "run_id": os.environ["GITHUB_RUN_ID"], "attempt": os.environ["GITHUB_RUN_ATTEMPT"],
        "members": rows, "total_bytes": total, "product_ZIP_included": False,
        "owner_EVIDENCE_ZIP_included": False, "raw_originals_printed": False})


def emit(args, cfg):
    private = args.work / "private"
    artifact_id = os.environ.get("RETAINED_ARTIFACT_ID", "")
    artifact_digest = os.environ.get("RETAINED_ARTIFACT_DIGEST", "")
    require(re.fullmatch("[1-9][0-9]*", artifact_id or "")
            and re.fullmatch("(sha256:)?[0-9a-f]{64}", artifact_digest or ""),
            "successful metadata retention must precede public handoff")
    retention = json_file(private / "retention-manifest.json")
    for name, expected in retention["members"].items():
        require(file_identity(private / safe_name(name), 64 * MIB, empty=True) == expected,
                "retained metadata changed before public handoff")
    admitted = json_file(private / "final3-original-admission.json")
    require(admitted.get("status") == "THREE_EXISTING_USER_ORIGINALS_VERIFIED"
            and admitted.get("profile") == PROFILE and [row["name"] for row in admitted["files"]] == list(PUBLIC_NAMES),
            "complete original admission must precede public handoff")
    sidecars = []
    for row in admitted["files"][1:]:
        raw = read(private / "owner-originals" / row["name"], MIB)
        require(short_identity(raw) == {key: row[key] for key in ("bytes", "sha256")}, "public sidecar changed")
        text = raw.decode("utf-8", errors="strict")
        require(text.encode("utf-8") == raw, "public UTF-8 roundtrip differs")
        chunks = [text[index:index + 1024] for index in range(0, len(text), 1024)]
        sidecars.append((row, chunks))
    public = {
        "event": "RESONANCE_FINAL3_BEGIN_V1", "owner": PROFILE["source_commit"],
        "owner_tree": PROFILE["source_tree"], "source": SOURCE,
        "owner_run_id": PROFILE["run_id"], "owner_run_attempt": PROFILE["run_attempt"],
        "metadata_retention_artifact_id": int(artifact_id), "metadata_retention_artifact_digest": artifact_digest,
        "metadata_retention_manifest": file_identity(private / "retention-manifest.json", 8 * MIB),
        "files": admitted["files"],
        "sidecars": [{"name": row["name"], "bytes": row["bytes"], "sha256": row["sha256"], "chunks": len(chunks)}
                     for row, chunks in sidecars],
        "product_ZIP": "UNCHANGED_ORIGINAL_PROVIDER_ARTIFACT", "Library_save_claimed": False}
    print(json.dumps(public, ensure_ascii=True, sort_keys=True), flush=True)
    for row, chunks in sidecars:
        for index, chunk in enumerate(chunks):
            print(json.dumps({"event": "RESONANCE_FINAL3_SIDECAR_CHUNK_V1", "name": row["name"],
                              "index": index, "text": chunk}, ensure_ascii=True, sort_keys=True), flush=True)
    print(json.dumps({"event": "RESONANCE_FINAL3_END_V1", "owner": PROFILE["source_commit"],
                      "files": admitted["files"], "sidecars": public["sidecars"],
                      "product_ZIP_rebuilt_or_rearchived": False}, ensure_ascii=True, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "receive-relay", "verify", "seal", "emit"))
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--bindings", type=Path, required=True)
    parser.add_argument("--bindings-sha256", required=True)
    parser.add_argument("--adapter-sha256", required=True)
    args = parser.parse_args()
    require(all(path.is_absolute() for path in (args.work, args.assets, args.bindings)), "absolute owned paths required")
    require(digest(args.bindings_sha256) and digest(args.adapter_sha256), "complete reviewed control hashes required")
    raw = read(args.bindings, MIB)
    require(hashlib.sha256(raw).hexdigest() == args.bindings_sha256
            and hashlib.sha256(read(Path(__file__), MIB)).hexdigest() == args.adapter_sha256,
            "reviewed control bytes differ")
    cfg = decode(raw)
    try:
        {"prepare": prepare, "receive-relay": receive_relay, "verify": verify, "seal": seal, "emit": emit}[args.stage](args, cfg)
    except Exception:
        private = args.work / "private"
        if private.is_dir():
            failure = private / ("failure-" + args.stage + ".txt")
            if not failure.exists():
                write(failure, traceback.format_exc().encode("utf-8"))
        print("FINAL3_RECEIVING_FAILED: " + args.stage + "; details retained privately", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
