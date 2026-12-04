"""Read the fixed completed current Reader artifact without executing any member.

Collector success means exact retrieval only. The original native/cleanup
outcomes and final failure remain unmodified bytes for independent readmission.
"""
from __future__ import annotations
import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
# Actual terminal metadata must be reviewed and bound before any acquisition.
# None means UNBOUND; no prior native run or artifact is reused.
RUN, ATTEMPT, JOB = 47381606208, 1, 145210911727
RUN_CONCLUSION, JOB_CONCLUSION = "success", "success"
CONTROL = "88ae8e1b8af41d3034963c23b742c470a28810b9"
CONTROL_TREE = "c0ffc5f72cfd1fdb6881087c2350ccd7798c3848"
BRANCH = "verification/res02-current-75ff-physical-worker-native-20261204"
WORKFLOW = ".github/workflows/res02-process-script-binding-native.yml"
JOB_NAME = "Windows / helper163 + current266 + controller12 + prerequisite190"
ARTIFACT = {"id": 15864316713, "name": "current-product-nvda-native-47381606208-1", "bytes": 3274632, "sha256": "e7655fc6d81e766444561f5b3ed947e24333b4041c7025d4048d197a6ba9073f"}
PRODUCT = {
    "commit": "75ffb29717a42551e1d248a17be595ac572446fc",
    "tree": "91200dafa2634699c4347e22eeb56348857ebe52",
    "source_tree": "832bfac916a5b0eb40007cdb0031b9f9670eab10",
    "bootstrap_tree": "f0122ae5349f55ccf39137ca85961e230bfc2212",
}
HELPERS = {
    "commit": "023ae371d42e5ea43ffcec931ff1a79437132387",
    "tree": "e2dda9a10a95d67e5042f36e1e1aab3a6214bd26",
    "source_tree": "9207fb96499aad93f979c244e86d41a4e3c56dd0",
    "bootstrap_tree": "f0122ae5349f55ccf39137ca85961e230bfc2212",
}
CONTROL_IDENTITY = dict(commit=CONTROL, tree=CONTROL_TREE,
    source_tree=HELPERS["source_tree"], bootstrap_tree=HELPERS["bootstrap_tree"])
# These are immutable expectations, not a source/native acceptance verdict.
SOURCE_GATES = {
    "scope": "EXPECTED_ORIGINAL_SOURCE429_BINDINGS",
    "required_methods": 429,
    "run_id": None if RUN is None else str(RUN),
    "run_attempt": None if ATTEMPT is None else str(ATTEMPT),
    "control_commit": CONTROL,
    "helper163": {
        "required_methods": 163,
        "receipt": "source163/qualification.json",
        "original_log": "source163/unittest-original.log",
        "controller_path": "carr-library/scripts/qualify_process_script_binding_source.py",
        "controller_git_blob_sha1": "63eb3d33da443617a817d4f22e5e0b5127395b6b",
        "controller_sha256": "d7297f31bcc417e4564dcc48b3b1365781b1d0df52bda6cf8078a0da02a7fd3a",
        "manifest_path": "carr-library/tests/res02_process_script_binding_source_cases.json",
        "manifest_git_blob_sha1": "7befca208f7cadbdb075e758e93913c47f607338"
    },
    "current266": {
        "required_methods": 266,
        "receipt": "product-source/qualification.json",
        "original_log": "product-source/unittest-original.log",
        "controller_path": "carr-library/scripts/qualify_current_product_nvda.py",
        "controller_git_blob_sha1": "ef680bc7f26b4b4ea3d400b2b837abc220afb8b5",
        "controller_sha256": "a261e7f03c3a8e1e5dfda9082bc5fec8f64ac32fe5e349a02b1514738dd0e626",
        "manifest_path": "carr-library/tests/current_product_nvda_source_cases.json",
        "manifest_git_blob_sha1": "94ab45c5268c990a6bc296da80b4094b8884a4ff",
        "manifest_sha256": "6ffe38cbb85a1fcded728f3e837e99223fe7ab4adc40b6253e39930b75a99c22"
    }
}
# The exact producer's complete126 paths, insertion order and original bounds.
# Every old107 row is unchanged; the19 service rows occupy the producer's insertion point.
ORIGINALS = {
    "native/report.json": 8388608,
    "native/nvda-events.ndjson": 8388608,
    "native/observer-complete.json": 65536,
    "native/profile-before.ini": 65536,
    "native/profile-after.ini": 65536,
    "native/nvda.log": 8388608,
    "native/owned-process.wav": 16778240,
    "native-attempt.json": 65536,
    "family-settlement.json": 65536,
    "native.json": 8388608,
    "prerequisites.json": 8388608,
    "prerequisites-original.log": 8388608,
    "control-contracts.json": 8388608,
    "control-contracts-original.log": 8388608,
    "cleanup-admission.json": 8388608,
    "nvda-runtime.json": 8388608,
    "nvda-audio.json": 8388608,
    "nvda-render-endpoints.json": 8388608,
    "nvda-portable-setup.log": 8388608,
    "preparation.txt": 8388608,
    "cleanup.txt": 8388608,
    "vbcable-source-contracts.txt": 8388608,
    "speaker-selection-source-contracts.txt": 8388608,
    "devcon-contracts.txt": 8388608,
    "devcon-contract.json": 8388608,
    "dependencies.json": 8388608,
    "pip-check.txt": 8388608,
    "source-runtime.json": 8388608,
    "source-inventory-before-prepare.txt": 8388608,
    "source-inventory-final.txt": 8388608,
    "source163/qualification.json": 8388608,
    "source163/unittest-original.log": 8388608,
    "vbcable-prerequisites/VBCABLE_Driver_Pack46.zip": 1324680,
    "vbcable-prerequisites/vbcable-cleanup-pending.json": 8388608,
    "vbcable-prerequisites/vbcable-kernel-0.log": 8388608,
    "vbcable-prerequisites/vbcable-kernel-0.log.stderr": 8388608,
    "vbcable-prerequisites/vbcable-kernel-0.log.request.json": 8388608,
    "vbcable-prerequisites/vbcable-kernel-0.log.process.json": 8388608,
    "vbcable-prerequisites/vbcable-kernel-1.log": 8388608,
    "vbcable-prerequisites/vbcable-kernel-1.log.stderr": 8388608,
    "vbcable-prerequisites/vbcable-kernel-1.log.request.json": 8388608,
    "vbcable-prerequisites/vbcable-kernel-1.log.process.json": 8388608,
    "vbcable-prerequisites/vbcable-kernel-2.log": 8388608,
    "vbcable-prerequisites/vbcable-kernel-2.log.stderr": 8388608,
    "vbcable-prerequisites/vbcable-kernel-2.log.request.json": 8388608,
    "vbcable-prerequisites/vbcable-kernel-2.log.process.json": 8388608,
    "vbcable-prerequisites/vbcable-kernel-3.log": 8388608,
    "vbcable-prerequisites/vbcable-kernel-3.log.stderr": 8388608,
    "vbcable-prerequisites/vbcable-kernel-3.log.request.json": 8388608,
    "vbcable-prerequisites/vbcable-kernel-3.log.process.json": 8388608,
    "vbcable-prerequisites/vbcable-install.log": 8388608,
    "vbcable-prerequisites/vbcable-install.log.stderr": 8388608,
    "vbcable-prerequisites/vbcable-install.log.request.json": 8388608,
    "vbcable-prerequisites/vbcable-install.log.process.json": 8388608,
    "vbcable-prerequisites/vbcable-remove-device.log": 8388608,
    "vbcable-prerequisites/vbcable-remove-device.log.stderr": 8388608,
    "vbcable-prerequisites/vbcable-remove-device.log.request.json": 8388608,
    "vbcable-prerequisites/vbcable-remove-device.log.process.json": 8388608,
    "vbcable-prerequisites/vbcable-delete-package.log": 8388608,
    "vbcable-prerequisites/vbcable-delete-package.log.stderr": 8388608,
    "vbcable-prerequisites/vbcable-delete-package.log.request.json": 8388608,
    "vbcable-prerequisites/vbcable-delete-package.log.process.json": 8388608,
    "owned-service-baseline.json": 8388608,
    "owned-service-finalize.json": 8388608,
    "owned-endpoint-cleanup.json": 8388608,
    "owned-service/baseline.audio.json": 8388608,
    "owned-service/baseline.request.json": 65536,
    "owned-service/baseline.json": 8388608,
    "owned-service/baseline.stdout.bin": 262144,
    "owned-service/baseline.stderr.bin": 262144,
    "owned-service/finalize.audio.json": 8388608,
    "owned-service/finalize.request.json": 65536,
    "owned-service/finalize.json": 8388608,
    "owned-service/finalize.stdout.bin": 262144,
    "owned-service/finalize.stderr.bin": 262144,
    "owned-service/cleanup.audio.json": 8388608,
    "owned-service/cleanup.request.json": 65536,
    "owned-service/cleanup.owner.json": 8388608,
    "owned-service/cleanup.final-audio.json": 8388608,
    "owned-service/cleanup.stderr.bin": 262144,
    "owned-service/finalize.handoff.json": 65536,
    "product-source/qualification.json": 8388608,
    "product-source/unittest-original.log": 8388608,
    "current-product-reader.json": 8388608,
    "device-relations.json": 8388608,
    "service-after-refusal.json": 8388608,
    "cleanup-readonly-admission.json": 8388608,
    "setupapi-after-refusal.json": 8388608,
    "readonly-endpoint/setupapi-after-refusal.json": 524288,
    "devnodes-before-removal.json": 8388608,
    "devnodes-after-refusal.json": 8388608,
    "readonly-endpoint/devnodes-before-removal.json": 65536,
    "readonly-endpoint/devnodes-before-removal.request.json": 65536,
    "readonly-endpoint/devnodes-before-removal.audio.json": 8388608,
    "readonly-endpoint/devnodes-before-removal.stdout.bin": 65536,
    "readonly-endpoint/devnodes-before-removal.stderr.bin": 65536,
    "readonly-endpoint/devnodes-after-refusal.json": 65536,
    "readonly-endpoint/devnodes-after-refusal.request.json": 65536,
    "readonly-endpoint/devnodes-after-refusal.audio.json": 8388608,
    "readonly-endpoint/devnodes-after-refusal.stdout.bin": 65536,
    "readonly-endpoint/devnodes-after-refusal.stderr.bin": 65536,
    "loaded-driver-before-removal.json": 8388608,
    "loaded-driver-after-refusal.json": 8388608,
    "readonly-endpoint/loaded-driver-before-removal.json": 65536,
    "readonly-endpoint/loaded-driver-before-removal.request.json": 65536,
    "readonly-endpoint/loaded-driver-before-removal.audio.json": 8388608,
    "readonly-endpoint/loaded-driver-before-removal.stdout.bin": 65536,
    "readonly-endpoint/loaded-driver-before-removal.stderr.bin": 65536,
    "readonly-endpoint/loaded-driver-after-refusal.json": 65536,
    "readonly-endpoint/loaded-driver-after-refusal.request.json": 65536,
    "readonly-endpoint/loaded-driver-after-refusal.audio.json": 8388608,
    "readonly-endpoint/loaded-driver-after-refusal.stdout.bin": 65536,
    "readonly-endpoint/loaded-driver-after-refusal.stderr.bin": 65536,
    "native/reader-source.txt": 16384,
    "native/reader-state-before.json": 65536,
    "native/reader-state-after.json": 65536,
    "readonly-endpoint/device-relations.json": 8388608,
    "readonly-endpoint/device-relations.request.json": 8388608,
    "readonly-endpoint/device-relations.audio.json": 8388608,
    "readonly-endpoint/device-relations.stdout.bin": 65536,
    "readonly-endpoint/device-relations.stderr.bin": 65536,
    "readonly-endpoint/service-after-refusal.json": 8388608,
    "readonly-endpoint/service-after-refusal.request.json": 8388608,
    "readonly-endpoint/service-after-refusal.audio.json": 8388608,
    "readonly-endpoint/service-after-refusal.stdout.bin": 65536,
    "readonly-endpoint/service-after-refusal.stderr.bin": 65536
}
DEADLINE = time.monotonic() + 240
MAX_EXPANDED, MAX_MEMBER = 128 * 1024**2, 32 * 1024**2
MAX_ORIGINALS, MAX_JSON = 64 * 1024**2, 8 * 1024**2
MAX_ENTRIES, MAX_META, CHUNK, SHARD_CHUNKS = 512, 512 * 1024, 6144, 128
MAX_SHARDS, MAX_FRAME = 128, 16384
ROOT = Path(__file__).resolve().parents[2]
RECOVERY_STATUS = "RECOVERED_DIAGNOSTIC_ONLY_MISSING_PRODUCER_INVENTORY"
FINAL_STATES = ("FAIL", "CURRENT_PRODUCT_READER_SCRIPT_SYNTH_PCM_OBSERVED_WITH_OWNED_CLEANUP")

def require(condition, message):
    if not condition:
        raise ValueError(message)


def require_terminal_binding():
    require(all(type(value) is int and value > 0 for value in (RUN, ATTEMPT, JOB))
            and RUN_CONCLUSION in ("success", "failure", "cancelled", "timed_out")
            and JOB_CONCLUSION in ("success", "failure", "cancelled", "timed_out"),
            "The actual terminal run, attempt, job and conclusions are UNBOUND or invalid.")
    require(type(ARTIFACT) is dict and set(ARTIFACT) == {"id", "name", "bytes", "sha256"}
            and type(ARTIFACT["id"]) is int and ARTIFACT["id"] > 0
            and type(ARTIFACT["bytes"]) is int and ARTIFACT["bytes"] > 0
            and ARTIFACT["name"] == "current-product-nvda-native-" + str(RUN) + "-" + str(ATTEMPT)
            and type(ARTIFACT["sha256"]) is str and len(ARTIFACT["sha256"]) == 64
            and all(char in "0123456789abcdef" for char in ARTIFACT["sha256"]),
            "The actual immutable terminal artifact is UNBOUND or invalid.")
    require(SOURCE_GATES["run_id"] == str(RUN) and SOURCE_GATES["run_attempt"] == str(ATTEMPT)
            and SOURCE_GATES["control_commit"] == CONTROL,
            "The prospective source expectation was not rebound with the terminal run.")

def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key.")
        result[key] = value
    return result

def decode(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))

def encoded(value):
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, indent=2) + "\n").encode("ascii")

def fingerprint(raw):
    return dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, newurl):
        return None

def read_bounded(response, maximum):
    data = bytearray()
    reader = getattr(response, "read1", response.read)
    while True:
        require(time.monotonic() < DEADLINE, "The fixed collection deadline expired.")
        block = reader(min(65536, maximum + 1 - len(data)))
        require(time.monotonic() < DEADLINE, "The fixed collection deadline expired.")
        if not block:
            return bytes(data)
        data.extend(block)
        require(len(data) <= maximum, "A response exceeded its byte bound.")

def open_api(path, archive_bytes=0):
    require_terminal_binding()
    allowed = {
        "/actions/runs/" + str(RUN),
        "/actions/runs/" + str(RUN) + "/attempts/" + str(ATTEMPT) + "/jobs?per_page=100",
        "/actions/artifacts/" + str(ARTIFACT["id"]),
        "/actions/artifacts/" + str(ARTIFACT["id"]) + "/zip",
    }
    require(path in allowed and archive_bytes in (0, ARTIFACT["bytes"])
            and bool(archive_bytes) == path.endswith("/zip"), "Invalid fixed API read.")
    request = urllib.request.Request("https://api.github.com/repos/" + REPOSITORY + path,
        headers={"Authorization": "Bearer " + os.environ["GH_READ_TOKEN"],
                 "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    try:
        response = opener.open(request, timeout=25)
    except urllib.error.HTTPError as error:
        if not archive_bytes or error.code not in (301, 302, 303, 307, 308):
            raise
        location = error.headers.get("Location", "")
        error.close()
        parsed = urllib.parse.urlsplit(location)
        host = (parsed.hostname or "").lower()
        require(parsed.scheme == "https" and not parsed.username and not parsed.password
                and parsed.port in (None, 443) and not parsed.fragment
                and (host.endswith(".blob.core.windows.net")
                     or host.endswith(".actions.githubusercontent.com")),
                "The archive redirect is outside the admitted artifact hosts.")
        # The repository token is absent from the signed URL request; the same
        # NoRedirect opener refuses any additional redirect.
        with opener.open(urllib.request.Request(location), timeout=25) as body:
            return read_bounded(body, archive_bytes)
    with response:
        return read_bounded(response, archive_bytes or 1024**2)

def validate_binding(run, jobs, artifact):
    require_terminal_binding()
    require(type(run["id"]) is int and run["id"] == RUN and run["head_sha"] == CONTROL
            and run["head_branch"] == BRANCH and type(run["run_attempt"]) is int
            and run["run_attempt"] == ATTEMPT and run["status"] == "completed"
            and run["conclusion"] == RUN_CONCLUSION and run["event"] == "push"
            and run["path"] == WORKFLOW and run["pull_requests"] == [],
            "The exact completed run, attempt, conclusion or workflow changed.")
    require(type(jobs["total_count"]) is int and jobs["total_count"] == 1
            and len(jobs["jobs"]) == 1, "The original attempt-specific job inventory changed.")
    job = jobs["jobs"][0]
    require(type(job["id"]) is int and job["id"] == JOB and job["run_id"] == RUN
            and job["head_sha"] == CONTROL and job["head_branch"] == BRANCH
            and type(job["run_attempt"]) is int and job["run_attempt"] == ATTEMPT
            and job["name"] == JOB_NAME and job["status"] == "completed"
            and job["conclusion"] == JOB_CONCLUSION, "The original completed native job or conclusion changed.")
    owner = artifact["workflow_run"]
    require(type(artifact["id"]) is int and artifact["id"] == ARTIFACT["id"]
            and artifact["name"] == ARTIFACT["name"] and artifact["size_in_bytes"] == ARTIFACT["bytes"]
            and artifact["digest"] == "sha256:" + ARTIFACT["sha256"]
            and artifact["expired"] is False and owner["id"] == RUN
            and owner["head_sha"] == CONTROL and owner["head_branch"] == BRANCH,
            "The fixed native artifact identity changed.")

def source_identity():
    expected = os.environ.get("GITHUB_SHA", "")
    require(len(expected) == 40 and all(c in "0123456789abcdef" for c in expected),
            "The collector requires its literal selected source commit.")
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    def git(*args):
        raw = subprocess.check_output(["git", "--no-replace-objects", "-c", "core.fsmonitor=false",
            "-C", str(ROOT), *args], env=env, timeout=20)
        require(len(raw) <= 1024**2, "The collector source inventory exceeds its bound.")
        return raw.decode("utf-8").strip()
    require(git("rev-parse", "HEAD") == expected, "The collector source commit changed.")
    paths = (".github/workflows", "carr-library/src", "carr-library/bootstrap",
             "carr-library/scripts", "carr-library/tests", "carr-library/packaging",
             "carr-library/pyproject.toml")
    require(not git("status", "--porcelain=v1", "--untracked-files=all",
                    "--ignored=matching", "--", *paths),
            "The collector executable source contains changed or extra files.")
    return dict(commit=expected, tree=git("rev-parse", "HEAD^{tree}"), clean=True)


def read_binding():
    run = decode(open_api("/actions/runs/" + str(RUN)))
    jobs = decode(open_api("/actions/runs/" + str(RUN) + "/attempts/"
                           + str(ATTEMPT) + "/jobs?per_page=100"))
    artifact = decode(open_api("/actions/artifacts/" + str(ARTIFACT["id"])))
    validate_binding(run, jobs, artifact)
    result = dict(run=run, jobs=jobs, artifact=artifact)
    require(len(encoded(result)) <= MAX_META, "The complete API observation exceeds its bound.")
    return result

def read_archive(raw, pin):
    require(type(raw) is bytes and len(raw) == pin["bytes"]
            and hashlib.sha256(raw).hexdigest() == pin["sha256"],
            "The complete ZIP differs from its fixed authenticated digest.")
    selected, inventory, seen = {}, [], set()
    names = {**ORIGINALS, "final.json": MAX_JSON}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        require(1 <= len(entries) <= MAX_ENTRIES
                and sum(item.file_size for item in entries) <= MAX_EXPANDED,
                "The archive exceeds its entry or expanded byte bound.")
        require(sum(item.file_size for item in entries if item.filename in ORIGINALS) <= MAX_ORIGINALS,
                "The declared complete original inventory exceeds its total bound.")
        for item in entries:
            path = PurePosixPath(item.filename)
            canonical = str(path) + ("/" if item.is_dir() else "")
            mode = stat.S_IFMT(item.external_attr >> 16)
            require(item.orig_filename == item.filename and item.filename == canonical
                    and item.filename.casefold() not in seen and not path.is_absolute()
                    and 1 <= len(path.parts) <= 16 and len(item.filename) <= 512
                    and all(part not in ("", ".", "..") and ":" not in part for part in path.parts)
                    and "\\" not in item.filename and "\x00" not in item.filename
                    and not item.flag_bits & 1
                    and item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    and mode in (0, stat.S_IFREG, stat.S_IFDIR)
                    and 0 <= item.file_size <= MAX_MEMBER
                    and (not item.is_dir() or item.file_size == 0),
                    "An original ZIP member is ambiguous or outside its bounds.")
            seen.add(item.filename.casefold())
            keep = item.filename in names
            if keep:
                require(not item.is_dir() and item.file_size <= names[item.filename]
                        and (item.filename != "final.json" or item.file_size > 0),
                        "A selected original exceeds its fixed member bound.")
            # Every actual member CRC is checked to EOF. Only the fixed evidence
            # inventory is retained in memory. Nothing is extracted or executed.
            digest, size, payload = hashlib.sha256(), 0, bytearray()
            with archive.open(item) as stream:
                while True:
                    require(time.monotonic() < DEADLINE, "The fixed collection deadline expired.")
                    block = stream.read(min(65536, item.file_size + 1 - size))
                    if not block:
                        break
                    size += len(block)
                    require(size <= item.file_size, "An original member length changed.")
                    digest.update(block)
                    if keep:
                        payload.extend(block)
            require(size == item.file_size, "An original member length changed.")
            inventory.append(dict(path=item.filename, bytes=size, sha256=digest.hexdigest(),
                                  crc32=item.CRC, crc_verified=True, selected=keep))
            if keep:
                selected[item.filename] = bytes(payload)
    require("final.json" in selected, "The original final receipt is absent.")
    require(sum(len(raw) for name, raw in selected.items() if name != "final.json") <= MAX_ORIGINALS,
            "The complete original inventory exceeds its original total bound.")
    return selected, inventory

def validate_originals(selected):
    final = decode(selected["final.json"])
    require(final["schema"] == "resonance-current-product-nvda-qualification/1"
            and final["phase"] == "final" and final["status"] in FINAL_STATES
            and final["control"] == CONTROL and final["run_id"] == str(RUN)
            and final["run_attempt"] == str(ATTEMPT),
            "The original final receipt identity or declared status is outside the fixed schema.")
    identities = dict(product=PRODUCT, helpers=HELPERS, control=CONTROL_IDENTITY)
    require(final["identity_before"] == final["identity_after"] == identities
            and final["product"] == PRODUCT and final["helpers"] == HELPERS,
            "The original product, helper or control identity changed.")
    rows = final["original_evidence"]
    require(type(rows) is list and len(rows) == len(ORIGINALS) == 126
            and [row.get("path") for row in rows] == list(ORIGINALS),
            "The complete fixed126 original inventory changed.")
    present = {"final.json"}
    for row in rows:
        name = row["path"]
        if row.get("status") == "ABSENT":
            require(set(row) == {"path", "status"} and name not in selected,
                    "An absent original was silently introduced.")
        else:
            require(row.get("status") == "PRESENT"
                    and set(row) == {"path", "status", "bytes", "sha256"}
                    and type(row["bytes"]) is int and 0 <= row["bytes"] <= ORIGINALS[name]
                    and name in selected and fingerprint(selected[name]) == {
                        "bytes": row["bytes"], "sha256": row["sha256"]},
                    "A present original differs from its final receipt hash.")
            present.add(name)
    require(set(selected) == present, "The selected original inventory is incomplete.")
    return final

def build_manifest(selected, inventory, collector):
    final = validate_originals(selected)
    files, chunk_total = [], 0
    for name, raw in sorted(selected.items()):
        count = (len(raw) + CHUNK - 1) // CHUNK
        files.append(dict(path=name, **fingerprint(raw), chunks=count, first_chunk=chunk_total))
        chunk_total += count
    shards = (chunk_total + SHARD_CHUNKS - 1) // SHARD_CHUNKS
    require(1 <= shards <= MAX_SHARDS, "The complete fixed shard plan exceeds its bound.")
    manifest = dict(schema="resonance-current-reader-artifact-collection/1",
        status="COLLECTED_EXACT_ARTIFACT_ORIGINALS", repository=REPOSITORY,
        source_run=RUN, source_attempt=ATTEMPT, source_job=JOB, source_control=CONTROL,
        source_control_tree=CONTROL_TREE, source_branch=BRANCH, artifact=ARTIFACT,
        collector=collector, product=PRODUCT, helpers=HELPERS,
        source_gate_expectation=SOURCE_GATES, source_gate_readmission="NOT_RUN_BY_COLLECTOR",
        original_final_status=final["status"], native_acceptance="NOT_READMITTED_BY_COLLECTOR",
        complete_product_acceptance="NOT_ESTABLISHED", primary_job_log="NOT_REQUESTED_PRIOR_COMPARABLE_PRIMARY_OVERSIZED",
        original_inventory=final["original_evidence"], archive_inventory=inventory,
        files=files, chunks=chunk_total, shard_chunks=SHARD_CHUNKS, shards=shards,
        archive_extraction="NOT_RUN", archive_member_execution="NOT_RUN",
        driver_or_cleanup_operations="NOT_RUN")
    require(len(encoded(manifest)) <= MAX_META, "The complete collection manifest exceeds its bound.")
    return manifest


def diagnostic_tags():
    return dict(status=RECOVERY_STATUS, diagnostic_only=True,
        producer_original_inventory="MISSING", native_readmission=False, source_readmission=False)

def recover_missing_inventory(selected):
    names = {**ORIGINALS, "final.json": MAX_JSON}
    require(type(selected) is dict and "final.json" in selected and set(selected) <= set(names),
            "Diagnostic recovery accepts only the fixed original allowlist and final receipt.")
    for name, raw in selected.items():
        require(type(raw) is bytes and len(raw) <= names[name]
                and (name != "final.json" or len(raw) > 0),
                "A diagnostic original is outside its unchanged byte bound.")
    require(sum(len(raw) for name, raw in selected.items() if name != "final.json") <= MAX_ORIGINALS,
            "The diagnostic originals exceed the unchanged total byte bound.")
    try:
        validate_originals(selected)
    except KeyError as error:
        require(error.args == ("original_evidence",),
                "Diagnostic recovery requires only the observed missing producer inventory.")
    else:
        raise ValueError("A canonical producer inventory cannot enter missing-inventory recovery.")
    final = decode(selected["final.json"])
    require("original_evidence" not in final and final["status"] == "FAIL",
            "Diagnostic recovery requires the failed final with its original inventory missing.")
    # These rows describe the authenticated archive, not an invented producer
    # receipt. The complete original final bytes remain a separate retained file.
    observed = [dict(path=name, archive_presence="PRESENT", **fingerprint(selected[name]))
                if name in selected else dict(path=name, archive_presence="ABSENT")
                for name in ORIGINALS]
    return final, observed

def build_diagnostic_manifest(selected, inventory, collector):
    final, observed = recover_missing_inventory(selected)
    files, chunk_total = [], 0
    for name, raw in sorted(selected.items()):
        count = (len(raw) + CHUNK - 1) // CHUNK
        files.append(dict(path=name, **fingerprint(raw), chunks=count, first_chunk=chunk_total))
        chunk_total += count
    shards = (chunk_total + SHARD_CHUNKS - 1) // SHARD_CHUNKS
    require(1 <= shards <= MAX_SHARDS, "The complete fixed shard plan exceeds its bound.")
    manifest = dict(schema="resonance-current-reader-artifact-diagnostic-recovery/1",
        **diagnostic_tags(), repository=REPOSITORY, source_run=RUN, source_attempt=ATTEMPT,
        source_job=JOB, source_control=CONTROL, source_control_tree=CONTROL_TREE,
        source_branch=BRANCH, artifact=ARTIFACT, collector=collector, product=PRODUCT, helpers=HELPERS,
        source_gate_expectation=SOURCE_GATES, source_gate_readmission="NOT_RUN_BY_COLLECTOR",
        original_final_status=final["status"], native_acceptance="NOT_READMITTED_BY_COLLECTOR",
        complete_product_acceptance="NOT_ESTABLISHED",
        primary_job_log="NOT_REQUESTED_PRIOR_COMPARABLE_PRIMARY_OVERSIZED",
        archive_presence_inventory=observed, archive_inventory=inventory,
        files=files, chunks=chunk_total, shard_chunks=SHARD_CHUNKS, shards=shards,
        archive_extraction="NOT_RUN", archive_member_execution="NOT_RUN",
        driver_or_cleanup_operations="NOT_RUN")
    require(len(encoded(manifest)) <= MAX_META, "The complete diagnostic manifest exceeds its bound.")
    return manifest

def emit(kind, value):
    require(kind in ("RES02_ARCHIVE_META_CHUNK", "RES02_ARCHIVE_ORIGINAL_CHUNK",
                     "RES02_ARCHIVE_SHARD", "RES02_ARCHIVE_COLLECTION"),
            "An unadmitted collector frame was requested.")
    line = kind + " " + json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":")) + "\n"
    require(len(line.encode("ascii")) <= MAX_FRAME, "A complete collector frame exceeds its bound.")
    require(sys.stdout.write(line) == len(line), "An original collector frame write was short.")
    sys.stdout.flush()

def emit_metadata(name, raw):
    require(name in ("manifest.json", "binding-before.json", "binding-after.json")
            and type(raw) is bytes and len(raw) <= MAX_META, "An unadmitted metadata original was requested.")
    chunks = max(1, (len(raw) + CHUNK - 1) // CHUNK)
    for index in range(chunks):
        emit("RES02_ARCHIVE_META_CHUNK", dict(path=name, index=index, chunks=chunks,
            **fingerprint(raw), data_base64=base64.b64encode(raw[index*CHUNK:(index+1)*CHUNK]).decode("ascii")))

def emit_shard(manifest, selected, shard, *, diagnostic=False):
    require(type(diagnostic) is bool and (
        not diagnostic and manifest.get("status") == "COLLECTED_EXACT_ARTIFACT_ORIGINALS"
        or diagnostic and "original_inventory" not in manifest and all(
            type(manifest.get(key)) is type(value) and manifest.get(key) == value
            for key, value in diagnostic_tags().items())),
        "Canonical and diagnostic shard modes cannot be mixed.")
    require(type(shard) is int and 0 <= shard < manifest["shards"],
            "An unadmitted original shard was requested.")
    manifest_hash = hashlib.sha256(encoded(manifest)).hexdigest()
    start, end = shard * SHARD_CHUNKS, min((shard + 1) * SHARD_CHUNKS, manifest["chunks"])
    header = dict(shard=shard, shards=manifest["shards"],
        first_chunk=start, end_chunk=end, manifest_sha256=manifest_hash,
        source_run=RUN, source_attempt=ATTEMPT, source_control=CONTROL, artifact=ARTIFACT)
    if diagnostic:
        header.update(diagnostic_tags())
    emit("RES02_ARCHIVE_SHARD", header)
    emitted, raw_bytes = 0, 0
    for file in manifest["files"]:
        raw = selected[file["path"]]
        require(fingerprint(raw) == {"bytes": file["bytes"], "sha256": file["sha256"]},
                "An admitted original changed before emission.")
        for index in range(file["chunks"]):
            number = file["first_chunk"] + index
            if start <= number < end:
                block = raw[index*CHUNK:(index+1)*CHUNK]
                emit("RES02_ARCHIVE_ORIGINAL_CHUNK", dict(path=file["path"], index=index,
                    chunks=file["chunks"], bytes=file["bytes"], sha256=file["sha256"],
                    global_chunk=number, shard=shard, shards=manifest["shards"],
                    manifest_sha256=manifest_hash, data_base64=base64.b64encode(block).decode("ascii")))
                emitted += 1
                raw_bytes += len(block)
    require(emitted == end - start and raw_bytes <= SHARD_CHUNKS * CHUNK,
            "The complete original shard was not emitted.")
    completion = dict(status="COLLECTED_EXACT_ORIGINAL_SHARD",
        shard=shard, shards=manifest["shards"], chunks=emitted, raw_bytes=raw_bytes,
        manifest_sha256=manifest_hash, original_final_status=manifest["original_final_status"],
        native_acceptance="NOT_READMITTED_BY_COLLECTOR", source_run=RUN, source_attempt=ATTEMPT)
    if diagnostic:
        completion.update(diagnostic_tags())
    emit("RES02_ARCHIVE_COLLECTION", completion)

def write_plan(shards, manifest_sha256):
    require(type(shards) is int and 1 <= shards <= MAX_SHARDS, "The shard plan exceeds its bound.")
    require(type(manifest_sha256) is str and len(manifest_sha256) == 64
            and all(char in "0123456789abcdef" for char in manifest_sha256),
            "The inspect manifest SHA-256 is required for the shard plan.")
    path, temp = Path(os.environ["GITHUB_OUTPUT"]), Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    require(path == path.resolve(strict=True) and path.is_relative_to(temp)
            and not path.is_symlink() and stat.S_ISREG(path.stat().st_mode)
            and path.stat().st_nlink == 1, "The fixed GitHub output file is indirect or outside runner temp.")
    line = ("shards=" + json.dumps(list(range(shards)), separators=(",", ":")) + "\n"
            + "manifest_sha256=" + manifest_sha256 + "\n")
    with path.open("a", encoding="ascii", newline="") as stream:
        require(stream.write(line) == len(line), "The fixed shard-plan write was short.")

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("inspect", "shard", "recover-inspect", "recover-shard"), required=True)
    parser.add_argument("--shard", type=int)
    parser.add_argument("--manifest-sha256")
    args = parser.parse_args(argv)
    diagnostic = args.phase.startswith("recover-")
    mode = args.phase.removeprefix("recover-")
    require((mode == "inspect" and args.shard is None and args.manifest_sha256 is None)
            or (mode == "shard" and type(args.shard) is int and 0 <= args.shard < MAX_SHARDS
                and type(args.manifest_sha256) is str and len(args.manifest_sha256) == 64
                and all(char in "0123456789abcdef" for char in args.manifest_sha256)),
            "Only a complete inspect or a bounded shard bound to its inspect manifest is admitted.")
    require_terminal_binding()
    collector = source_identity()
    before = read_binding()
    raw = open_api("/actions/artifacts/" + str(ARTIFACT["id"]) + "/zip", ARTIFACT["bytes"])
    selected, inventory = read_archive(raw, ARTIFACT)
    manifest = (build_diagnostic_manifest if diagnostic else build_manifest)(selected, inventory, collector)
    after = read_binding()
    require(source_identity() == collector, "The collector source identity changed.")
    manifest_raw = encoded(manifest)
    manifest_sha256 = hashlib.sha256(manifest_raw).hexdigest()
    if mode == "shard":
        require(args.manifest_sha256 == manifest_sha256,
                "The fresh authenticated archive/manifest differs from the inspect plan.")
    # These are separately labelled API observations, never reserialized copies
    # of original archive members.
    if mode == "inspect":
        emit_metadata("binding-before.json", encoded(before))
        emit_metadata("binding-after.json", encoded(after))
        emit_metadata("manifest.json", manifest_raw)
        write_plan(manifest["shards"], manifest_sha256)
        completion = dict(status="COLLECTED_EXACT_ORIGINAL_INVENTORY",
            source_run=RUN, source_attempt=ATTEMPT, files=len(selected), shards=manifest["shards"],
            manifest_sha256=hashlib.sha256(encoded(manifest)).hexdigest(),
            original_final_status=manifest["original_final_status"], native_acceptance="NOT_READMITTED_BY_COLLECTOR")
        if diagnostic:
            completion.update(diagnostic_tags())
        emit("RES02_ARCHIVE_COLLECTION", completion)
    else:
        emit_shard(manifest, selected, args.shard, diagnostic=diagnostic)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
