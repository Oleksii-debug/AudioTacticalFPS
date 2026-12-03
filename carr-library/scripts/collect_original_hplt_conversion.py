"""Read exact original HPLT conversion diagnostics; never run a model or converter."""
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
RUN = 47107993903
JOB = 144258805246
ARTIFACT = 15721477189
SOURCE = "dd4ec4e9dde3db27dff61e92b9b18077c776206f"
BRANCH = "verification/res09-hplt-runtime-20261203"
PRODUCT = "272a99082b3487ef4a8724b039acf0cc98dbda85"
ARCHIVE_SHA256 = "0b908a2e1d43662d12f0a17d7f7417406b4bae9e5787cec6a14b53508d85d134"
ARCHIVE_BYTES = 22361
ARTIFACT_NAME = "res09-hplt-runtime-" + SOURCE
PREFIX = "actual-runtime/original/"
SELECTED = {
    "actual-runtime/original/invocation.json": {
        "bytes": 1266,
        "sha256": "40b929e46022254869844e4d9fc67da7dff8372e724c1a99df30a0762bbe697d"
    },
    "actual-runtime/original/qualification.json": {
        "bytes": 5537,
        "sha256": "315dd4ea0bcd466340091f1daa51c17f399613d07c5eb27e93ceee4a20a234f3"
    },
    "actual-runtime/original/conversion.process.json": {
        "bytes": 1231,
        "sha256": "59d13549c951b9ff0334e9b98c8413b65debae8196fe3637d68376d174d18d41"
    },
    "actual-runtime/original/conversion.stdout.log": {
        "bytes": 0,
        "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    },
    "actual-runtime/original/conversion.stderr.log": {
        "bytes": 2041,
        "sha256": "ae4d64f9d6cef6210f4b55dd100caac8519480c96434b40a8570f2daa703d6d4"
    },
    "contracts/source-qualification.json": {
        "bytes": 14790,
        "sha256": "055ec2d101a14ff22589661c8acaa6feee1afa6d4ea530205b35a8fcf43a1c8c"
    }
}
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
            and run["path"] == ".github/workflows/res09-hplt-runtime.yml"
            and run["repository"]["full_name"] == REPOSITORY,
            "The original completed HPLT run identity changed.")
    return {key: run[key] for key in
            ("id", "head_sha", "head_branch", "run_attempt", "event", "status", "conclusion", "path")}

def main():
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            "Use the isolated no-bytecode UTF-8 controller.")
    require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY, "Wrong repository.")
    for name in ("universal-research-library", "carr-library"):
        require(not list(importlib.metadata.distributions(name=name)),
                "The application must remain uninstalled.")
    evidence = Path(os.environ["RUNNER_TEMP"]) / "original-hplt-conversion-diagnostics"
    evidence.mkdir(exist_ok=False)
    report = dict(schema=1, status="FAIL", source_run=RUN, source_job=JOB,
        source_artifact=ARTIFACT, source_commit=SOURCE, python=sys.version,
        collector_commit=os.environ["GITHUB_SHA"], application_build="NOT_RUN",
        application_install="NOT_RUN", model_download="NOT_REPEATED", conversion="NOT_REPEATED",
        native_execution="NOT_RUN", model_inference="NOT_RUN")
    try:
        before = original_run()
        job = json.loads(open_api("/actions/jobs/" + str(JOB)))
        require(job["id"] == JOB and job["run_id"] == RUN
                and job["head_sha"] == SOURCE and job["status"] == "completed"
                and job["conclusion"] == "failure"
                and job["name"] == "runtime",
                "The exact original HPLT runtime job changed.")
        metadata = json.loads(open_api("/actions/artifacts/" + str(ARTIFACT)))
        run = metadata["workflow_run"]
        require(metadata["id"] == ARTIFACT and metadata["name"] == ARTIFACT_NAME
                and metadata["size_in_bytes"] == ARCHIVE_BYTES
                and metadata["digest"] == "sha256:" + ARCHIVE_SHA256
                and metadata["expired"] is False
                and run["id"] == RUN and run["head_sha"] == SOURCE
                and run["head_branch"] == BRANCH,
                "The exact retained failed-conversion artifact changed.")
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
                require(item.orig_filename == item.filename
                        and item.filename.casefold() not in names and not name.is_absolute()
                        and 1 <= len(name.parts) <= 8 and name.as_posix() == item.filename
                        and all(part not in ("", ".", "..") and ":" not in part
                                and not part.endswith((" ", ".")) for part in name.parts)
                        and "\\" not in item.filename and "\x00" not in item.filename
                        and not item.flag_bits & 1 and stat.S_IFMT(mode) in (0, stat.S_IFREG),
                        "Unexpected original ZIP member identity.")
                names.add(item.filename.casefold())
                require(not item.is_dir() and 0 <= item.file_size <= 16 * 1024**2,
                        "Original ZIP must contain bounded plain file observations.")
                payload = archive.read(item)
                require(len(payload) == item.file_size, "Original member size changed.")
                inventory.append(dict(path=item.filename, bytes=len(payload),
                    sha256=hashlib.sha256(payload).hexdigest(), crc_verified=True))
                if item.filename in SELECTED:
                    expected = SELECTED[item.filename]
                    require(len(payload) == expected["bytes"]
                            and hashlib.sha256(payload).hexdigest() == expected["sha256"],
                            "The original selected diagnostic differs from its primary-log hash: " + item.filename)
                    payloads[item.filename] = payload
        require(set(payloads) == set(SELECTED), "The six exact original members are incomplete.")
        qualification = json.loads(payloads[PREFIX + "qualification.json"].decode("utf-8"))
        invocation = json.loads(payloads[PREFIX + "invocation.json"].decode("utf-8"))
        process = json.loads(payloads[PREFIX + "conversion.process.json"].decode("utf-8"))
        source_gate = json.loads(payloads["contracts/source-qualification.json"].decode("utf-8"))
        source = qualification["source"]
        require(qualification["schema"] == "res09-hplt-source-qualification/1"
                and qualification["status"] == "FAIL"
                and qualification["family"] == "hplt-v2-opus-en-uk-ct2-float32-1"
                and qualification["conversion"] == "NOT_RUN"
                and qualification["application_path"] == "NOT_RUN"
                and qualification["linguistic_quality"] == qualification["holdout_quality"] == "NOT_REVIEWED"
                and qualification["installed_runtime"] == "NOT_RUN"
                and source["commit"] == PRODUCT
                and source["tree"] == "38c4234264cd866e89f638db5a6137bdbd88509c"
                and source["application_source_tree"] == "0b27803b2fce1f5b19f05d207a040ceb7c72d724"
                and source["clean"] is True and source["application_installed"] is False
                and invocation["source"] == source
                and invocation["source_lock_sha256"] == "71b213cb7a479a4e125df8f096e49b4b5c1a39f23c87524eb9346ae7698e2ccf",
                "Original failure does not identify the exact pre-inference conversion boundary.")
        require(source_gate["status"] == "PASS"
                and source_gate["totals"] == dict(modules=4, passed=28, failed=0, skipped=0)
                and source_gate["identity_before"] == source_gate["identity_after"]
                and source_gate["identity_before"]["product"]["commit"] == PRODUCT
                and source_gate["identity_before"]["control"]["commit"] == SOURCE
                and source_gate["runtime"]["converter_git_blob"] == "08f4d4e93c715d84e0239b87ae51d7b0548d7b86"
                and source_gate["runtime"]["converter_raw_git_blob"] == "54a55a33e418dd37cf267e7c23e40fe780d0ba62"
                and source_gate["runtime"]["converter_sha256"] == "d7fecfdc46c80cf39dc896ed6ff2e9f8b0813c16fd03c13d3a1ce8c85c136fae"
                and source_gate["runtime"]["converter_line_endings"] == "CRLF",
                "The original source/runtime prerequisite identity changed.")
        command = process["command"]
        # Parse the exact bounded argument positions without accepting a caller
        # executable or executing the original command.
        require(type(command) is list and len(command) == 16
                and command[0] == invocation["runtime_python"]
                and command[1:6] == ["-I", "-B", "-X", "utf8", "-c"]
                and command[8].replace("\\", "/").endswith("/carr-library/scripts/res09_hplt_worker.py")
                and command[9] == "convert" and command[10] == "--assets"
                and command[12] == "--conversion" and command[14] == "--lock",
                "The original command is not the observed isolated conversion.")
        require(type(process["returncode"]) is int and process["returncode"] == 1
                and process["owned_family_settled"] is True
                and type(process["pid"]) is int and process["pid"] > 0,
                "The original conversion did not record the observed exit and settlement.")
        for label in ("stdout", "stderr"):
            expected = SELECTED[PREFIX + "conversion." + label + ".log"]
            require(process[label]["bytes"] == expected["bytes"]
                    and process[label]["sha256"] == expected["sha256"],
                    "The original conversion stream differs from its process receipt.")
        report["members"] = inventory
        report["original_process"] = process
        report["original_status"] = qualification["status"]
        report["original_source_runtime"] = source_gate["runtime"]
        # Preserve all literal bytes; JSON framing escapes the original string
        # without interpreting, summarizing or executing any diagnostic content.
        for path in sorted(payloads):
            payload = payloads[path]
            basename = PurePosixPath(path).name
            with (evidence / basename).open("xb") as output:
                output.write(payload)
            literal = payload.decode("utf-8")
            print("ORIGINAL_HPLT_DIAGNOSTIC " + json.dumps(dict(
                path=path, name=basename, bytes=len(payload),
                sha256=hashlib.sha256(payload).hexdigest(), crc_verified=True,
                decoding="utf-8", text=literal), ensure_ascii=True), flush=True)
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
        print("ORIGINAL_HPLT_COLLECTION " + json.dumps(report, ensure_ascii=True), flush=True)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
