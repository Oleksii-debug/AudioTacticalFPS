"""Read exact original HPLT readiness diagnostics; never launch or adopt a server."""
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
RUN = 47118830252
JOB = 144297069417
ARTIFACT = 15730280017
SOURCE = "566a1d319c0ef8a1e658db0b7d5042f852e94132"
BRANCH = "verification/res09-hplt-runtime-20261203"
PRODUCT = "e132e4c99a66b2941668d6d960fcfe0a83be4fb6"
ARCHIVE_SHA256 = "e74178e8730d1d8dfd46fa09c65c04c37a101097f4c506977b16f1e5af4a14c5"
ARCHIVE_BYTES = 26296
ARTIFACT_NAME = "res09-hplt-runtime-" + SOURCE
PREFIX = "actual-runtime/original/"
SELECTED = {
    "actual-runtime/original/invocation.json": {
        "bytes": 1266,
        "sha256": "f086fb84cd841d1651b45111945db26236c07575961d6bd8c82f48a275646c49"
    },
    "actual-runtime/original/qualification.json": {
        "bytes": 6928,
        "sha256": "5e50d92345b513b01639c5b95a9be5d4d5dadf0361629ec111ce1fa5487d9bbd"
    },
    "actual-runtime/original/conversion.process.json": {
        "bytes": 1228,
        "sha256": "9092f164910a473994a7f665a1f8ba736a740b49311d872543bd0c307eda757d"
    },
    "actual-runtime/original/server-ready.json": {
        "bytes": 1092,
        "sha256": "e823471ff47591fb25c82f95c3aaa34a944798d031c8ffbfec6ef2e2e56f3bb2"
    },
    "actual-runtime/original/conversion.stdout.log": {
        "bytes": 81,
        "sha256": "79c2177d44a89a338b9304943736506643a4f2bbbf87545beecba5fbe23d196c"
    },
    "actual-runtime/original/conversion.stderr.log": {
        "bytes": 0,
        "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    },
    "actual-runtime/original/server.stdout.log": {
        "bytes": 48,
        "sha256": "1c062856508dae48c2c8d20ca77cbf19995a3f2e08d64bbdc9b2196f571bcd0a"
    },
    "actual-runtime/original/server.stderr.log": {
        "bytes": 0,
        "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    },
    "actual-runtime/original/inference-trace.jsonl": {
        "bytes": 0,
        "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    },
    "actual-runtime/original/converted/conversion.json": {
        "bytes": 7317,
        "sha256": "56957428969d559179f2b439519cfaf6d5315122e994775917581786a73b2194"
    },
    "contracts/source-qualification.json": {
        "bytes": 14802,
        "sha256": "f67d12a50bd6be212e2b6894f235ebe576ead842b59c8be09ad0e0f61b4db6d8"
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
        require(set(payloads) == set(SELECTED), "The exact eleven original members are incomplete.")
        qualification = json.loads(payloads[PREFIX + "qualification.json"].decode("utf-8"))
        invocation = json.loads(payloads[PREFIX + "invocation.json"].decode("utf-8"))
        process = json.loads(payloads[PREFIX + "conversion.process.json"].decode("utf-8"))
        source_gate = json.loads(payloads["contracts/source-qualification.json"].decode("utf-8"))
        source = qualification["source"]
        require(qualification["schema"] == "res09-hplt-source-qualification/1"
                and qualification["status"] == "FAIL"
                and qualification["family"] == "hplt-v2-opus-en-uk-ct2-float32-1"
                and qualification["conversion"] == "COMPLETE"
                and qualification["application_path"] == "NOT_RUN"
                and qualification["linguistic_quality"] == qualification["holdout_quality"] == "NOT_REVIEWED"
                and qualification["installed_runtime"] == "NOT_RUN"
                and source["commit"] == PRODUCT
                and source["tree"] == "e5ea7c65b0628b9ccc3d5e8a29881cc0d5a89e76"
                and source["application_source_tree"] == "0b27803b2fce1f5b19f05d207a040ceb7c72d724"
                and source["clean"] is True and source["application_installed"] is False
                and invocation["source"] == source
                and invocation["source_lock_sha256"] == "71b213cb7a479a4e125df8f096e49b4b5c1a39f23c87524eb9346ae7698e2ccf",
                "Original failure does not identify the exact pre-inference readiness boundary.")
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
        require(type(process["returncode"]) is int and process["returncode"] == 0
                and process["owned_family_settled"] is True
                and type(process["pid"]) is int and process["pid"] > 0,
                "The original conversion did not record the observed exit and settlement.")
        for label in ("stdout", "stderr"):
            expected = SELECTED[PREFIX + "conversion." + label + ".log"]
            require(process[label]["bytes"] == expected["bytes"]
                    and process[label]["sha256"] == expected["sha256"],
                    "The original conversion stream differs from its process receipt.")
        conversion = json.loads(payloads[PREFIX + "converted/conversion.json"].decode("utf-8"))
        ready = json.loads(payloads[PREFIX + "server-ready.json"].decode("utf-8"))
        require(qualification.get("conversion_process") == process
                and qualification.get("error") ==
                    "ValueError: Readiness is not from this exact bound child."
                and qualification["conversion_sha256"] ==
                    SELECTED[PREFIX + "converted/conversion.json"]["sha256"]
                and conversion["schema"] == "res09-hplt-conversion/1"
                and conversion["status"] == "CONVERSION_COMPLETE"
                and conversion["family"] == qualification["family"]
                and conversion["source_lock_sha256"] == invocation["source_lock_sha256"]
                and conversion["runtime"] == source_gate["runtime"]
                and set(conversion["converted"]) == {"en-uk", "uk-en"}
                and conversion["linguistic_quality"] == "NOT_REVIEWED",
                "The original successful conversion and later readiness refusal disagree.")
        require(ready["schema"] == "res09-hplt-owned-server/1"
                and ready["status"] == "BOUND" and ready["family"] == qualification["family"]
                and ready["conversion_sha256"] == qualification["conversion_sha256"]
                and ready["runtime"] == conversion["runtime"]
                and type(ready["pid"]) is int and ready["pid"] > 0,
                "The original readiness document differs from its pinned conversion.")
        # This is an original rejected document, not new server authority.
        # The original qualifier did not retain the leader PID on this failure.
        report["readiness_admission"] = "ORIGINAL_REFUSAL_PRESERVED"
        report["server_leader_pid"] = "NOT_RECORDED"
        report["server_process_receipt_paths"] = [
            item["path"] for item in inventory
            if PurePosixPath(item["path"]).name == "server.process.json"]
        report["original_server_ready"] = ready
        report["original_conversion"] = conversion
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
