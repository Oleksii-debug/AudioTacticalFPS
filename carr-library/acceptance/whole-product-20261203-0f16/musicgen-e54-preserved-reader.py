#!/usr/bin/env python3
"""Read only the preserved MusicGen setup failure; never execute archived content."""
from __future__ import annotations
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import signal
import ssl
import stat
import tempfile
import time
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
API = "/repos/" + REPOSITORY
SOURCE = "e54b3d935475fa60afa397413dd9a841ba459731"
SOURCE_BRANCH = "resonance/res02-complete-integrated-20261203-0f16"
RUN = 47123850757
ATTEMPT = 1
JOB = 144314746890
WORKFLOW = ".github/workflows/carr-windows.yml"
ARTIFACT = 15739847591
ARTIFACT_BYTES = 231371
ARTIFACT_SHA256 = "9e259abeb655d1b0c12621d88f60357b1db5613ceb29563e4c7c21f4b2f9c658"
ARTIFACT_NAME = "native-preinstall-qualification-" + SOURCE
FILE_COUNT = 67
TRANSPORT_SOURCE_BLOB = "ee7fbc4f5f44f8268d512828df5ce11ef2d53f2d"
MAX_JSON = 2 * 1024 ** 2
MAX_SELECTED = 16 * 1024 ** 2
MAX_SELECTED_TOTAL = 32 * 1024 ** 2
MAX_PRINT_BYTES = 128 * 1024
PREFIX = "delivery-standard-installer/musicgen-installed/"
REQUIRED = (PREFIX + "setup.log", PREFIX + "qualification.json")
OPTIONAL = (PREFIX + "setup.json",)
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

def emit(marker, value):
    print(marker + " " + json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False), flush=True)


def verify_origin(client):
    run = client.get(API + "/actions/runs/" + str(RUN))
    require(run.get("id") == RUN and run.get("run_attempt") == ATTEMPT
            and run.get("head_sha") == SOURCE and run.get("head_branch") == SOURCE_BRANCH
            and run.get("path") == WORKFLOW and run.get("status") == "completed"
            and run.get("conclusion") == "failure",
            "The original failed run identity differs.")
    jobs = client.get(API + "/actions/runs/" + str(RUN)
                      + "/attempts/" + str(ATTEMPT) + "/jobs?per_page=100")
    require(type(jobs.get("jobs")) is list and jobs.get("total_count") == len(jobs["jobs"]),
            "The original job page is incomplete.")
    selected = [row for row in jobs["jobs"] if row.get("id") == JOB]
    require(len(selected) == 1, "The original native installer job is absent.")
    job = selected[0]
    require(job.get("run_id") == RUN and job.get("run_attempt") == ATTEMPT
            and job.get("head_sha") == SOURCE and job.get("status") == "completed"
            and job.get("conclusion") == "failure"
            and job.get("name") == "Windows x64 / complete semantic, OCR and native installer delivery",
            "The original native failure belongs to another execution.")
    artifacts = client.get(API + "/actions/runs/" + str(RUN) + "/artifacts?per_page=100")
    require(type(artifacts.get("artifacts")) is list
            and artifacts.get("total_count") == len(artifacts["artifacts"]),
            "The original artifact page is incomplete.")
    selected = [row for row in artifacts["artifacts"] if row.get("id") == ARTIFACT]
    require(len(selected) == 1, "The exact original failure artifact is absent.")
    item = selected[0]
    require(item.get("name") == ARTIFACT_NAME and item.get("size_in_bytes") == ARTIFACT_BYTES
            and item.get("digest") == "sha256:" + ARTIFACT_SHA256
            and item.get("expired") is False and item.get("workflow_run", {}).get("id") == RUN
            and item["workflow_run"].get("head_sha") == SOURCE
            and item["workflow_run"].get("head_branch") == SOURCE_BRANCH
            and item.get("archive_download_url") ==
                "https://api.github.com" + API + "/actions/artifacts/" + str(ARTIFACT) + "/zip",
            "The original archive metadata differs from the observed failure.")
    return {"run": RUN, "run_attempt": ATTEMPT, "job": JOB, "source_commit": SOURCE,
            "original_conclusion": "failure", "artifact": ARTIFACT,
            "archive_bytes": ARTIFACT_BYTES, "archive_sha256": ARTIFACT_SHA256}


def file_stamp(value):
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns)


def read_selected(path):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and before.st_size == ARTIFACT_BYTES, "Downloaded diagnostic is not its bounded ordinary file.")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    selected_bytes, declared = {}, []
    with os.fdopen(fd, "rb") as stream:
        require(file_stamp(os.fstat(stream.fileno())) == file_stamp(before),
                "Diagnostic archive changed while opening.")
        raw = stream.read(ARTIFACT_BYTES + 1)
        require(len(raw) == ARTIFACT_BYTES and hashlib.sha256(raw).hexdigest() == ARTIFACT_SHA256,
                "Diagnostic archive changed after the verified download.")
        stream.seek(0)
        end = zipfile._EndRecData(stream)
        require(end is not None and end[zipfile._ECD_DISK_NUMBER] == 0
                and end[zipfile._ECD_DISK_START] == 0
                and end[zipfile._ECD_ENTRIES_THIS_DISK] == end[zipfile._ECD_ENTRIES_TOTAL]
                and FILE_COUNT <= end[zipfile._ECD_ENTRIES_TOTAL] <= 128
                and end[zipfile._ECD_SIZE] <= 128 * 1024,
                "Diagnostic archive has a split or oversized directory.")
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            infos = archive.infolist()
            require(len(infos) <= 128, "Too many diagnostic ZIP entries.")
            seen, files = set(), {}
            for info in infos:
                name = info.orig_filename
                require(name == info.filename and 0 < len(name.encode("utf-8")) <= 512
                        and "\0" not in name and "\\" not in name and ":" not in name,
                        "Ambiguous or unsafe diagnostic ZIP name.")
                parts = name.rstrip("/").split("/")
                require(all(part and part not in (".", "..") for part in parts)
                        and not name.startswith("/") and name.casefold() not in seen,
                        "Duplicate or noncanonical diagnostic ZIP name.")
                seen.add(name.casefold())
                kind = stat.S_IFMT(info.external_attr >> 16)
                require(kind in (0, stat.S_IFREG, stat.S_IFDIR) and not info.flag_bits & 1
                        and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                        "Linked, encrypted or unsupported diagnostic ZIP member.")
                if info.is_dir():
                    require(info.file_size == 0, "Nonempty diagnostic directory entry.")
                else:
                    require(kind != stat.S_IFDIR, "ZIP file is typed as a directory.")
                    files[name] = info
            require(len(files) == FILE_COUNT, "Original uploaded 67-file inventory differs.")
            emit("MUSICGEN_DIAGNOSTIC_INVENTORY", {
                "basis": "BOUNDED_CENTRAL_DIRECTORY_ONLY",
                "files": [{"name": name, "bytes": item.file_size, "compressed_bytes": item.compress_size,
                           "declared_crc32": format(item.CRC, "08x")} for name, item in sorted(files.items())],
                "non_selected_content": "NOT_DECOMPRESSED"})
            require(set(REQUIRED) <= set(files), "Original setup log or qualification receipt is missing.")
            wanted = [name for name in (*REQUIRED, *OPTIONAL) if name in files]
            declared = [{"name": name, "bytes": files[name].file_size} for name in wanted]
            emit("MUSICGEN_DIAGNOSTIC_SELECTED", {"files": declared,
                "not_produced": [name for name in OPTIONAL if name not in files],
                "other_files_not_decompressed": len(files) - len(wanted)})
            require(all(0 <= files[name].file_size <= MAX_SELECTED for name in wanted)
                    and sum(files[name].file_size for name in wanted) <= MAX_SELECTED_TOTAL,
                    "Selected original text exceeds the bounded diagnostic read allowance.")
            for name in wanted:
                info = files[name]
                with archive.open(info, "r") as member:
                    value = member.read(MAX_SELECTED + 1)
                require(len(value) == info.file_size and len(value) <= MAX_SELECTED,
                        "Original selected file did not complete within its byte allowance.")
                selected_bytes[name] = value  # Full selected read checks its original ZIP CRC.
        require(file_stamp(os.fstat(stream.fileno())) == file_stamp(before)
                and file_stamp(path.lstat()) == file_stamp(before),
                "Original diagnostic archive changed during its held-stream read.")
    qualification = decode(selected_bytes[PREFIX + "qualification.json"])
    require(type(qualification) is dict
            and qualification.get("schema") == "res05-standard-installed-musicgen/1"
            and qualification.get("application_source_commit") == SOURCE
            and qualification.get("status") == "FAIL",
            "Original MusicGen qualification is not the selected failed execution.")
    if PREFIX + "setup.json" in selected_bytes:
        setup = decode(selected_bytes[PREFIX + "setup.json"])
        require(type(setup) is dict and setup.get("application_source_commit") == SOURCE
                and setup.get("phase") == "setup",
                "Optional setup receipt belongs to another source or phase.")
    records = []
    for name, value in selected_bytes.items():
        shown = value if len(value) <= MAX_PRINT_BYTES else value[-MAX_PRINT_BYTES:]
        record = {"name": name, "bytes": len(value), "sha256": hashlib.sha256(value).hexdigest(),
                  "original_crc_checked": True,
                  "text_scope": "FULL" if len(shown) == len(value) else "TAIL_ONLY",
                  "displayed_original_bytes": len(shown),
                  "text_encoding": "UTF-8; invalid bytes displayed with backslash escapes",
                  "text": shown.decode("utf-8", errors="backslashreplace")}
        emit("MUSICGEN_DIAGNOSTIC_MEMBER", record)
        records.append({key: value for key, value in record.items() if key != "text"})
    return {"selected": records, "optional_not_produced": [name for name in OPTIONAL if name not in selected_bytes],
            "file_count": FILE_COUNT, "non_selected_content": "NOT_DECOMPRESSED",
            "whole_archive_crc": "NOT_CLAIMED", "outer_archive_sha256": ARTIFACT_SHA256}


def expired(_signal, _frame):
    raise TimeoutError("The read-only diagnostic exceeded five minutes.")


def main():
    require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY
            and os.environ.get("GITHUB_ACTIONS") == "true", "Use the owned read-only repository workflow.")
    token = os.environ.pop("CARR_DIAGNOSTIC_READ_TOKEN", None)
    signal.signal(signal.SIGALRM, expired)
    signal.alarm(300)
    try:
        client = GitHub(token)
        origin = verify_origin(client)
        with tempfile.TemporaryDirectory(prefix="res05-original-setup-", dir=os.environ["RUNNER_TEMP"]) as work:
            path = Path(work) / "preserved.zip"
            client.download(API + "/actions/artifacts/" + str(ARTIFACT) + "/zip", path,
                            {"bytes": ARTIFACT_BYTES, "sha256": ARTIFACT_SHA256})
            result = read_selected(path)
        emit("MUSICGEN_DIAGNOSTIC_COMPLETE", {"status": "ORIGINAL_TEXT_RECOVERED_ONLY",
            "origin": origin, "archive": result, "original_failure_preserved": True,
            "product_execution": "NONE", "model_execution": "NONE", "native_rerun": "NONE"})
        return 0
    except Exception as error:
        emit("MUSICGEN_DIAGNOSTIC_READER_FAILURE", {"status": "FAIL",
             "error": type(error).__name__ + ": " + str(error),
             "original_failure_preserved": True, "product_execution": "NONE"})
        return 1
    finally:
        signal.alarm(0)


if __name__ == "__main__":
    raise SystemExit(main())
