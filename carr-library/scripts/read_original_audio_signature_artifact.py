"""Read only the original guarded NVDA catalog/INF diagnostics; execute no native code."""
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
RUN = 47095624146
ARTIFACT = 15715524282
SOURCE = "0c0e5ebf2a70faf0254b756aa561231cb4d89f09"
ARCHIVE_SHA256 = "e973cf7f2b635d1c1ee7874b64fbf529fba652b4517d79087e2fe75e3e962dcc"
ARCHIVE_BYTES = 1362201
ARTIFACT_NAME = "res02-nvda-source-" + SOURCE + "-1"
PINNED_MEMBERS = {
    "vbcable-prerequisites/vbcable-kernel-0.log": {
        "bytes": 2697,
        "sha256": "bbbc2499e179ff106f35897c44d07f8c280566652bc22b4002658a533c9210fc"
    },
    "vbcable-prerequisites/vbcable-kernel-0.log.stderr": {
        "bytes": 0,
        "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    },
    "vbcable-prerequisites/vbcable-kernel-0.log.request.json": {
        "bytes": 515,
        "sha256": "6f687302d23db394bf16cce7ea1b3fae5767594d68293e90d0cfc7327cc9ffbc"
    },
    "vbcable-prerequisites/vbcable-kernel-0.log.process.json": {
        "bytes": 2035,
        "sha256": "b96cde6ce4eda1e84943d3d16acb0d76b7e384002acac2fb7150662f6426a51f"
    },
    "vbcable-prerequisites/vbcable-kernel-1.log": {
        "bytes": 0,
        "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    },
    "vbcable-prerequisites/vbcable-kernel-1.log.stderr": {
        "bytes": 69,
        "sha256": "28969f1298272f62afac01f1f1d371f626eb533b82d2238b6cd01d3786fa552e"
    },
    "vbcable-prerequisites/vbcable-kernel-1.log.request.json": {
        "bytes": 652,
        "sha256": "5b9e478907e5fe38510a064016adb8436cfd028cf546f2dfe7d94863070ae16f"
    },
    "vbcable-prerequisites/vbcable-kernel-1.log.process.json": {
        "bytes": 2034,
        "sha256": "b355528a91ffd478cf9c5b2896572916cca97881dec5caf885fea33b80f4c733"
    }
}
MEMBERS = ('nvda-audio.json', *PINNED_MEMBERS)
EXPECTED_ARGUMENTS = [
    [
        "verify",
        "/kp",
        "/v",
        "D:\\a\\_temp\\res02-nvda-source-47095624146-1\\audio\\package\\vbaudio_cable64_win10.cat"
    ],
    [
        "verify",
        "/kp",
        "/v",
        "/o",
        "2:10.0.20348",
        "/c",
        "D:\\a\\_temp\\res02-nvda-source-47095624146-1\\audio\\package\\vbaudio_cable64_win10.cat",
        "D:\\a\\_temp\\res02-nvda-source-47095624146-1\\audio\\package\\vbMmeCable64_win10.inf"
    ]
]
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
    evidence = Path(os.environ["RUNNER_TEMP"]) / "original-nvda-signature-diagnostics"
    evidence.mkdir(exist_ok=False)
    report = dict(schema=1, status="FAIL", source_run=RUN, source_artifact=ARTIFACT,
        source_commit=SOURCE, source_attempt=1, application_build="NOT_RUN", application_install="NOT_RUN",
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
                and run["head_branch"] == "verification/res02-nvda-source-composed-20261203",
                "The retained artifact metadata changed or differs from the original.")
        raw = open_api("/actions/artifacts/" + str(ARTIFACT) + "/zip", archive=True)
        require(len(raw) == ARCHIVE_BYTES and hashlib.sha256(raw).hexdigest() == ARCHIVE_SHA256,
                "The downloaded original ZIP differs from its exact recorded identity.")
        report["archive"] = dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
            downloaded_and_hashed=True, metadata=metadata)
        (evidence / "original-artifact.zip").write_bytes(raw)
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
                if item.filename in MEMBERS:
                    require(not item.is_dir() and item.filename not in selected
                            and 0 <= item.file_size <= 256 * 1024,
                            "Required original diagnostic is duplicated or oversized.")
                    payload = archive.read(item)  # Also validates this member's actual CRC.
                    require(len(payload) == item.file_size, "Original member size changed.")
                    pinned = PINNED_MEMBERS.get(item.filename)
                    if pinned is not None:
                        require(dict(bytes=len(payload), sha256=hashlib.sha256(payload).hexdigest()) == pinned,
                                "Original diagnostic differs from its printed current-run identity.")
                    selected[item.filename] = payload
            require(set(selected) == set(MEMBERS), "Missing exact original NVDA SignTool diagnostics.")
        original = json.loads(selected["nvda-audio.json"].decode("utf-8-sig"))
        require(original["source_commit"] == SOURCE and original["status"] == "FAIL"
                and original["run_id"] == str(RUN) and original["run_attempt"] == "1"
                and original["preparation"] == "ordinary_signed_vbcable_pack46_x64_driver"
                and original["install_started"] is False,
                "The original failed preparation receipt differs from the recorded source/run.")
        rows = original["kernel_verifications"]
        require(len(rows) == 2
                and [row["file"] for row in rows] ==
                    ["vbaudio_cable64_win10.cat", "vbMmeCable64_win10.inf"]
                and [row["result"]["exit_code"] for row in rows] == [0, 1]
                and [row["arguments"] for row in rows] == EXPECTED_ARGUMENTS,
                "Original current-run kernel command rows differ from the primary job log.")
        for index, row in enumerate(rows):
            prefix = "vbcable-prerequisites/vbcable-kernel-" + str(index)
            request_raw = selected[prefix + ".log.request.json"]
            request = json.loads(request_raw.decode("utf-8-sig"))
            process = json.loads(selected[prefix + ".log.process.json"].decode("utf-8-sig"))
            require(request["source_commit"] == SOURCE and request["arguments"] == row["arguments"]
                    and process["source_commit"] == SOURCE and process["status"] == "COMPLETE"
                    and process["owned_family_cleanup"] == "SETTLED"
                    and process["exit_code"] == row["result"]["exit_code"]
                    and process["request_sha256"] == hashlib.sha256(request_raw).hexdigest()
                    and process["stdout"] == row["result"]["stdout"]
                    and process["stderr"] == row["result"]["stderr"],
                    "The retained owned-command request, receipt or output identity differs.")
        report["original_preparation"] = original
        report["original_kernel_rows"] = rows
        report["members"] = []
        for archive_path in MEMBERS:
            payload = selected[archive_path]
            basename = PurePosixPath(archive_path).name
            record = dict(name=basename, archive_path=archive_path, bytes=len(payload),
                sha256=hashlib.sha256(payload).hexdigest(), crc_verified=True)
            report["members"].append(record)
            (evidence / basename).write_bytes(payload)
            if archive_path.endswith(".log") or archive_path.endswith(".log.stderr"):
                print("ORIGINAL_NVDA_SIGNTOOL_DIAGNOSTIC " + json.dumps(dict(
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
        print("ORIGINAL_NVDA_SIGNTOOL_COLLECTION " + json.dumps(report, ensure_ascii=True), flush=True)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
