"""Collect exact original OmniVoice PE rejection diagnostics; never execute build inputs."""
from __future__ import annotations
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
RUN = 47125857571
JOB = 144322229227
ARTIFACT = 15733195671
SOURCE = "e7ef705b8a4a5a4247c96a8458c93bfa9723d0fa"
BRANCH = "verification/res02-omnivoice-cpu-source-20261203"
PRODUCT = "4fb660975d74a13e4d20b484bfb60d2715fb83b4"
ARCHIVE_SHA256 = "61216b750561091ae281caeda89ed0d8d507a5fd7130cfec2a03b6cf35b07978"
ARCHIVE_BYTES = 2653732
ARTIFACT_NAME = "res02-omnivoice-cpu-observations-" + SOURCE
PREFIX = "omnivoice-cpu-observations/"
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

def original_run():
    run = json.loads(open_api("/actions/runs/" + str(RUN)))
    require(run["id"] == RUN and run["head_sha"] == SOURCE
            and run["head_branch"] == BRANCH and run["run_attempt"] == 1
            and run["event"] == "push" and run["status"] == "completed"
            and run["conclusion"] == "failure"
            and run["path"] == ".github/workflows/res02-omnivoice-cpu-source.yml"
            and run["repository"]["full_name"] == REPOSITORY,
            "The original completed producer run identity changed.")
    return {key: run[key] for key in
            ("id", "head_sha", "head_branch", "run_attempt", "event", "status", "conclusion", "path")}

def main():
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            "Use the isolated no-bytecode UTF-8 controller.")
    require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY, "Wrong repository.")
    for name in ("universal-research-library", "carr-library"):
        require(not list(importlib.metadata.distributions(name=name)),
                "The application must remain uninstalled.")
    evidence = Path(os.environ["RUNNER_TEMP"]) / "original-omnivoice-configure-diagnostics"
    evidence.mkdir(exist_ok=False)
    report = dict(schema=1, status="FAIL", source_run=RUN, source_job=JOB,
        source_artifact=ARTIFACT, source_commit=SOURCE, python=sys.version,
        collector_commit=os.environ["GITHUB_SHA"], application_build="NOT_RUN",
        application_install="NOT_RUN", third_party_build="NOT_REPEATED",
        native_execution="NOT_RUN", model_inference="NOT_RUN")
    try:
        before = original_run()
        job = json.loads(open_api("/actions/jobs/" + str(JOB)))
        require(job["id"] == JOB and job["run_id"] == RUN
                and job["head_sha"] == SOURCE and job["status"] == "completed"
                and job["conclusion"] == "failure"
                and job["name"] == "Third-party CPU build and native ABI only",
                "The exact original native producer job changed.")
        metadata = json.loads(open_api("/actions/artifacts/" + str(ARTIFACT)))
        run = metadata["workflow_run"]
        require(metadata["id"] == ARTIFACT and metadata["name"] == ARTIFACT_NAME
                and metadata["size_in_bytes"] == ARCHIVE_BYTES
                and metadata["digest"] == "sha256:" + ARCHIVE_SHA256
                and metadata["expired"] is False
                and run["id"] == RUN and run["head_sha"] == SOURCE
                and run["head_branch"] == BRANCH,
                "The exact retained failed-producer artifact changed.")
        raw = open_api("/actions/artifacts/" + str(ARTIFACT) + "/zip", archive=True)
        require(len(raw) == ARCHIVE_BYTES and hashlib.sha256(raw).hexdigest() == ARCHIVE_SHA256,
                "The downloaded original ZIP differs from its recorded identity.")
        report["archive"] = dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                                downloaded_and_hashed=True, metadata=metadata)
        inventory, payloads = [], {}
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            require(1 <= len(entries) <= 512
                    and sum(item.file_size for item in entries) <= 32 * 1024**2,
                    "The original ZIP inventory exceeds its bound.")
            names = set()
            for item in entries:
                require(time.monotonic() < DEADLINE, "Original ZIP validation exceeded its deadline.")
                name = PurePosixPath(item.filename)
                mode = item.external_attr >> 16
                require(item.filename.casefold() not in names and not name.is_absolute()
                        and 1 <= len(name.parts) <= 8
                        and all(part not in ("", ".", "..") and ":" not in part
                                and not part.endswith((" ", ".")) for part in name.parts)
                        and "\\" not in item.filename and "\x00" not in item.filename
                        and not item.flag_bits & 1 and not stat.S_ISLNK(mode),
                        "Unexpected original ZIP member identity.")
                names.add(item.filename.casefold())
                require(not item.is_dir() and 0 <= item.file_size <= 16 * 1024**2,
                        "Original ZIP must contain bounded plain file observations.")
                payload = archive.read(item)
                require(len(payload) == item.file_size, "Original member size changed.")
                inventory.append(dict(path=item.filename, bytes=len(payload),
                    sha256=hashlib.sha256(payload).hexdigest(), crc_verified=True))
                if item.filename in {PREFIX + "qualification.json",
                                      PREFIX + "build-a/pe-observation.json",
                                      PREFIX + "build-a/artifact-created.json"} or (
                        item.filename.startswith(PREFIX + "commands/")
                        and re.fullmatch(r"\d{2}-build-a-(?:configure|compile)\.(?:json|stdout\.log|stderr\.log)",
                                         name.name)):
                    maximum = 16 * 1024**2 if item.filename == PREFIX + "qualification.json" else 512 * 1024
                    require(len(payload) <= maximum, "Original selected diagnostic is oversized: " + item.filename)
                    payloads[item.filename] = payload
        qualification = json.loads(payloads[PREFIX + "qualification.json"].decode("utf-8"))
        require(qualification["kind"] == "res02-omnivoice-third-party-cpu-producer"
                and qualification["status"] == "FAIL"
                and qualification["source"]["control"]["commit"] == SOURCE
                and qualification["source"]["product"]["commit"] == PRODUCT
                and qualification["model_inference"] == "NOT_RUN"
                and qualification["application_build_install"] == "NOT_RUN"
                and qualification["builds"] == [],
                "Original failed qualification does not identify this producer boundary.")
        rows = qualification["commands"]
        require(rows and all(row["status"] == "PASS" and type(row["exit_code"]) is int
                             and row["exit_code"] == 0 for row in rows)
                and rows[-1]["label"] == "build-a-compile"
                and qualification["error"] ==
                    "ValueError: The built runtime does not have the reviewed x64 DLL/ABI export contract.",
                "The original command sequence is not the observed post-build PE refusal.")
        required = {PREFIX + "qualification.json", PREFIX + "build-a/pe-observation.json",
                    PREFIX + "build-a/artifact-created.json"}
        commands = []
        for label in ("build-a-configure", "build-a-compile"):
            matching = [row for row in rows if row["label"] == label]
            require(len(matching) == 1, "The exact original configure/compile command is ambiguous.")
            command = matching[0]
            stdout, stderr = command["stdout"], command["stderr"]
            require(re.fullmatch(r"\d{2}-" + label + r"\.stdout\.log", stdout)
                    and stderr == stdout.replace(".stdout.log", ".stderr.log"),
                    "The original successful command diagnostic paths changed.")
            receipt = stdout.replace(".stdout.log", ".json")
            selected = {PREFIX + "commands/" + name for name in (stdout, stderr, receipt)}
            required.update(selected)
            require(selected <= set(payloads)
                    and json.loads(payloads[PREFIX + "commands/" + receipt].decode("utf-8")) == command,
                    "Original command receipt differs from the original qualification.")
            commands.append(command)
        require(set(payloads) == required, "The nine exact original diagnostic members are incomplete.")
        created = json.loads(payloads[PREFIX + "build-a/artifact-created.json"].decode("utf-8"))
        image = json.loads(payloads[PREFIX + "build-a/pe-observation.json"].decode("utf-8"))
        binary = [item for item in inventory if item["path"] == PREFIX + "build-a/libomnivoice.dll"]
        require(len(binary) == 1 and created["status"] == "CREATED_NOT_VALIDATED"
                and created["bytes"] == binary[0]["bytes"] == image["bytes"]
                and created["sha256"] == binary[0]["sha256"] == image["sha256"]
                and image["name"] == "libomnivoice.dll" and image["schema"] == 1,
                "Original observed PE metadata does not identify the retained original DLL bytes.")
        report["members"] = inventory
        report["original_successful_build_commands"] = commands
        report["original_rejection"] = qualification["error"]
        report["original_pe_observation"] = image
        report["original_artifact_created"] = created
        report["original_status"] = qualification["status"]
        for path in sorted(payloads):
            payload = payloads[path]
            basename = PurePosixPath(path).name
            (evidence / basename).write_bytes(payload)
            if basename != "qualification.json":
                text = payload.decode("utf-8-sig")
                print("ORIGINAL_OMNIVOICE_DIAGNOSTIC " + json.dumps(dict(
                    path=path, name=basename, bytes=len(payload),
                    sha256=hashlib.sha256(payload).hexdigest(), crc_verified=True,
                    decoding="utf-8-sig", text=text), ensure_ascii=True), flush=True)
        after = original_run()
        require(after == before, "The original run attempt changed during collection.")
        report["run_before"] = before
        report["run_after"] = after
        report["status"] = "COLLECTED"
    except BaseException as error:
        report["error_type"] = type(error).__name__
        raise
    finally:
        (evidence / "collection.json").write_text(
            json.dumps(report, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
        print("ORIGINAL_OMNIVOICE_COLLECTION " + json.dumps(report, ensure_ascii=True), flush=True)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
