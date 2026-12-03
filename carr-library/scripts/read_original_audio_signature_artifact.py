"""Read only four original SignTool diagnostics from an exact retained CI archive."""
from __future__ import annotations
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path, PurePosixPath
import stat
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
RUN = 47059074299
ARTIFACT = 15705446775
SOURCE = "0978e998d002980ad8a0d956439d98dca7dbb8a2"
ARCHIVE_SHA256 = "b924c8da2f9ad90a8cf080fbc631a7a0864e1945836abdaac8a4541b40e76f0e"
ARCHIVE_BYTES = 49549
ARTIFACT_NAME = "res02-audio-signatures-" + SOURCE + "-1"
BASENAMES = ("package-signatures.json", "kernel-signature-14.txt",
             "kernel-signature-129.txt", "kernel-signature-131.txt",
             "kernel-signature-138.txt")
DEADLINE = time.monotonic() + 180

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, newurl):
        return None

def require(condition, message):
    if not condition:
        raise ValueError(message)

def read_bounded(response, maximum):
    data = bytearray()
    while True:
        require(time.monotonic() < DEADLINE, "Original archive read exceeded its deadline.")
        part = response.read(min(65536, maximum + 1 - len(data)))
        if not part:
            return bytes(data)
        data.extend(part)
        require(len(data) <= maximum, "Original archive response exceeded its byte bound.")

def open_api(path, *, archive=False):
    token = os.environ["GH_READ_TOKEN"]
    request = urllib.request.Request("https://api.github.com/repos/" + REPOSITORY + path,
        headers={"Authorization": "Bearer " + token,
                 "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28"})
    opener = urllib.request.build_opener(NoRedirect)
    try:
        response = opener.open(request, timeout=25)
    except urllib.error.HTTPError as error:
        if not archive or error.code not in (301, 302, 303, 307, 308):
            raise
        location = error.headers.get("Location", "")
        error.close()
        parsed = urllib.parse.urlsplit(location)
        host = (parsed.hostname or "").lower()
        require(parsed.scheme == "https" and not parsed.username and not parsed.password
                and parsed.port in (None, 443)
                and (host.endswith(".blob.core.windows.net")
                     or host.endswith(".actions.githubusercontent.com")),
                "The original archive redirect is outside the admitted artifact hosts.")
        # The repository token is never copied to the signed artifact URL.
        with opener.open(urllib.request.Request(location), timeout=25) as body:
            return read_bounded(body, ARCHIVE_BYTES)
    with response:
        return read_bounded(response, ARCHIVE_BYTES if archive else 131072)

def main():
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            "Use the isolated no-bytecode UTF-8 controller.")
    require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY, "Wrong repository.")
    for name in ("universal-research-library", "carr-library"):
        require(not list(importlib.metadata.distributions(name=name)),
                "The application must remain uninstalled.")
    evidence = Path(os.environ["RUNNER_TEMP"]) / "original-audio-signature-diagnostics"
    evidence.mkdir(exist_ok=False)
    report = dict(schema=1, status="FAIL", source_run=RUN, source_artifact=ARTIFACT,
        source_commit=SOURCE, application_build="NOT_RUN", application_install="NOT_RUN",
        driver_installation="NOT_RUN", signature_verification="NOT_REPEATED",
        trust_policy_changes="NOT_RUN", python=sys.version)
    try:
        metadata = json.loads(open_api("/actions/artifacts/" + str(ARTIFACT)))
        run = metadata["workflow_run"]
        require(metadata["id"] == ARTIFACT and metadata["name"] == ARTIFACT_NAME
                and metadata["size_in_bytes"] == ARCHIVE_BYTES
                and metadata["digest"] == "sha256:" + ARCHIVE_SHA256
                and metadata["expired"] is False
                and run["id"] == RUN and run["head_sha"] == SOURCE
                and run["head_branch"] == "verification/res02-audio-trust-20261203",
                "The retained artifact metadata changed or differs from the original.")
        raw = open_api("/actions/artifacts/" + str(ARTIFACT) + "/zip", archive=True)
        require(len(raw) == ARCHIVE_BYTES and hashlib.sha256(raw).hexdigest() == ARCHIVE_SHA256,
                "The downloaded original ZIP differs from its exact recorded identity.")
        report["archive"] = dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
            downloaded_and_hashed=True, metadata=metadata)
        selected = {}
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            require(1 <= len(entries) <= 512, "Unexpected original ZIP entry count.")
            require(sum(item.file_size for item in entries) <= 16 * 1024**2,
                    "The original archive exceeds its expanded byte bound.")
            names = set()
            for item in entries:
                name = PurePosixPath(item.filename)
                require(item.filename not in names and not name.is_absolute()
                        and 1 <= len(name.parts) <= 8
                        and all(part not in ("", ".", "..") and ":" not in part for part in name.parts)
                        and "\\" not in item.filename and "\x00" not in item.filename
                        and not item.flag_bits & 1
                        and not stat.S_ISLNK(item.external_attr >> 16),
                        "Unexpected original ZIP member identity.")
                names.add(item.filename)
                if name.name in BASENAMES:
                    require(not item.is_dir() and name.name not in selected
                            and 0 <= item.file_size <= 256 * 1024,
                            "Required original diagnostic is duplicated or oversized.")
                    payload = archive.read(item)  # Also validates this member's actual CRC.
                    require(len(payload) == item.file_size, "Original member size changed.")
                    selected[name.name] = (item.filename, payload)
            require(set(selected) == set(BASENAMES), "Missing original SignTool diagnostics.")
        original = json.loads(selected["package-signatures.json"][1].decode("utf-8-sig"))
        require(original["source_commit"] == SOURCE and original["status"] == "INSPECTED",
                "The original inspection receipt does not match its recorded source.")
        rows = original["kernel_verifications"]
        wanted = set(BASENAMES[1:])
        observed = [row for row in rows if row["log"] in wanted]
        require(len(rows) == 157 and len(observed) == 4
                and {row["log"] for row in observed} == wanted
                and all(row["exit_code"] == 1 for row in observed),
                "Original kernel verdict rows differ from the completed inspection.")
        report["original_kernel_rows"] = observed
        report["members"] = []
        for basename in BASENAMES:
            archive_path, payload = selected[basename]
            record = dict(name=basename, archive_path=archive_path, bytes=len(payload),
                sha256=hashlib.sha256(payload).hexdigest(), crc_verified=True)
            report["members"].append(record)
            (evidence / basename).write_bytes(payload)
            if basename != "package-signatures.json":
                print("ORIGINAL_SIGNTOOL_DIAGNOSTIC " + json.dumps(dict(
                    **record, decoding="utf-8-sig", text=payload.decode("utf-8-sig")),
                    ensure_ascii=True), flush=True)
        report["status"] = "COLLECTED"
    except BaseException as error:
        # Do not include authenticated request objects, headers or signed URLs.
        report["error_type"] = type(error).__name__
        raise
    finally:
        (evidence / "collection.json").write_text(
            json.dumps(report, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
        print("ORIGINAL_SIGNTOOL_COLLECTION " + json.dumps(report, ensure_ascii=True), flush=True)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
