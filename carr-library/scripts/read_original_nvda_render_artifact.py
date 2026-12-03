"""Read only the fixed failed render-observation archive; never repeat native work."""
from __future__ import annotations
import base64
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
RUN = 47189461469
JOB = 144550578382
RUN_ATTEMPT = 1
WORKFLOW = ".github/workflows/res02-nvda-paired-audio.yml"
ARTIFACT = 15766782387
SOURCE = "4a58ab651fa4231cac755df37c0d716364789f51"
BRANCH = "verification/res02-nvda-render-observation-20261203"
ARCHIVE_SHA256 = "5cba838e0f7e11013590eafe6c476c02b7ba8990b3946a6a23446b18cf49f39b"
ARCHIVE_BYTES = 1491603
ARTIFACT_NAME = "res02-nvda-render-observation-" + SOURCE + "-1"
REPORT_BYTES = 1825024
REPORT_SHA256 = "a3f47b608b88844c1feafd82a0ba1038812dfe458abc432dcd2050caae950bd4"
PROFILE_PINS = {
    "paired/profile-before.ini": (510, "6ef1dffb0833d17a66221ea10c3067a58c960196ec85716000aa62026d7d19bb"),
    "paired/profile-after.ini": (597, "ff8af1d21e25ebe24998b81e9b5d348b9ac29f32ebfe0c39308e21bc0d1b2d4b"),
}
MEMBERS = {
    "paired/report.json": 4 * 1024**2,
    "paired/profile-before.ini": 510,
    "paired/profile-after.ini": 597,
    "paired/nvda-events.ndjson": 512 * 1024,
    "paired/nvda.log": 512 * 1024,
    "nvda-audio.json": 4 * 1024**2,
    "nvda-runtime.json": 4 * 1024**2,
    "outcomes.json": 65536,
    "cleanup.txt": 256 * 1024,
    "vbcable-prerequisites/vbcable-remove-device.log": 256 * 1024,
    "vbcable-prerequisites/vbcable-remove-device.log.stderr": 256 * 1024,
    "vbcable-prerequisites/vbcable-remove-device.log.request.json": 256 * 1024,
    "vbcable-prerequisites/vbcable-remove-device.log.process.json": 256 * 1024,
}
DEADLINE = time.monotonic() + 180
MAX_DIFFS = 256
ROOT = Path(__file__).resolve().parents[2]
SELECTED_TEXT = (
    "paired/profile-before.ini", "paired/profile-after.ini", "paired/nvda.log",
    "paired/nvda-events.ndjson", "cleanup.txt", "outcomes.json",
    "vbcable-prerequisites/vbcable-remove-device.log",
    "vbcable-prerequisites/vbcable-remove-device.log.stderr",
    "vbcable-prerequisites/vbcable-remove-device.log.request.json",
    "vbcable-prerequisites/vbcable-remove-device.log.process.json",
)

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
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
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

def validate_metadata(metadata):
    run = metadata["workflow_run"]
    require(metadata["id"] == ARTIFACT and metadata["name"] == ARTIFACT_NAME
            and metadata["size_in_bytes"] == ARCHIVE_BYTES
            and metadata["digest"] == "sha256:" + ARCHIVE_SHA256
            and metadata["expired"] is False
            and run["id"] == RUN and run["head_sha"] == SOURCE
            and run["head_branch"] == BRANCH,
            "The retained artifact metadata differs from the exact original.")



def validate_run(run):
    require(run["id"] == RUN and run["head_sha"] == SOURCE
            and run["head_branch"] == BRANCH and type(run["run_attempt"]) is int
            and run["run_attempt"] == RUN_ATTEMPT
            and run["status"] == "completed" and run["conclusion"] == "failure"
            and run["event"] == "push" and run["path"] == WORKFLOW
            and run["pull_requests"] == [],
            "The completed original run/attempt/workflow differs from the exact failure.")
    return {key: run[key] for key in ("id", "head_sha", "head_branch", "run_attempt",
                                      "status", "conclusion", "event", "path", "pull_requests")}


def validate_job(job):
    required = {
        "Require complete receipt source origin and owned command refusal tests": "success",
        "Retain paired refusal and observe original owned render during real NVDA speech": "failure",
        "Remove only the temporary audio endpoint owned by this runner attempt": "failure",
        "Preserve exact outcomes and require completed observation with owned cleanup": "failure",
        "Retain original paired native observations and ordinary prerequisite evidence": "success",
    }
    require(job["id"] == JOB and job["run_id"] == RUN
            and job["head_sha"] == SOURCE and job["status"] == "completed"
            and job["conclusion"] == "failure" and job["name"] == "observe-owned-pair",
            "The completed original job differs from the exact failure.")
    rows = job["steps"]
    require(type(rows) is list and len(rows) <= 64
            and len({row["name"] for row in rows}) == len(rows),
            "The original job step identities are incomplete or duplicated.")
    steps = {row["name"]: row for row in rows}
    require(all(name in steps and steps[name]["status"] == "completed"
                and steps[name]["conclusion"] == outcome for name, outcome in required.items()),
            "The original source/native/cleanup job outcomes changed.")
    return dict(id=JOB, run_id=RUN, requested_attempt=RUN_ATTEMPT, head_sha=SOURCE,
                status="completed", conclusion="failure", name=job["name"],
                steps={name: steps[name] for name in required})



def validate_attempt_jobs(value):
    # The exact attempt is selected by the official attempt-specific endpoint;
    # the individual job response does not promise a run_attempt field.
    require(type(value) is dict and value.get("total_count") == 1
            and type(value.get("jobs")) is list and len(value["jobs"]) == 1,
            "The original attempt-specific job inventory changed.")
    return validate_job(value["jobs"][0])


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
    metadata = json.loads(open_api("/actions/artifacts/" + str(ARTIFACT)))
    run = json.loads(open_api("/actions/runs/" + str(RUN)))
    jobs = json.loads(open_api("/actions/runs/" + str(RUN) + "/attempts/"
                               + str(RUN_ATTEMPT) + "/jobs?per_page=100"))
    validate_metadata(metadata)
    return dict(artifact=metadata, run=validate_run(run), job=validate_attempt_jobs(jobs))


def read_archive(raw):
    require(len(raw) == ARCHIVE_BYTES and hashlib.sha256(raw).hexdigest() == ARCHIVE_SHA256,
            "The original ZIP differs from its independent authenticated digest.")
    selected, inventory = {}, []
    # The authenticated complete archive stays in this scope throughout every read.
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        require(1 <= len(entries) <= 512, "Unexpected original ZIP entry count.")
        require(sum(item.file_size for item in entries) <= 32 * 1024**2,
                "The original archive exceeds its expanded byte bound.")
        names = set()
        for item in entries:
            name = PurePosixPath(item.filename)
            canonical = str(name) + ("/" if item.is_dir() else "")
            mode = stat.S_IFMT(item.external_attr >> 16)
            require(item.orig_filename == item.filename and item.filename == canonical
                    and item.filename.casefold() not in names and not name.is_absolute()
                    and 1 <= len(name.parts) <= 8
                    and all(part not in ("", ".", "..") and ":" not in part for part in name.parts)
                    and "\\" not in item.filename and "\x00" not in item.filename
                    and not item.flag_bits & 1
                    and item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    and mode in (0, stat.S_IFREG, stat.S_IFDIR)
                    and (not item.is_dir() or item.file_size == 0),
                    "Unexpected original ZIP member identity.")
            names.add(item.filename.casefold())
            if item.filename in MEMBERS:
                require(not item.is_dir() and 0 <= item.file_size <= MEMBERS[item.filename],
                        "An original diagnostic exceeds its exact selected-member bound.")
            # Every member, including unselected WAV/binary material, is read to EOF
            # under the archive-wide bound and checked by zipfile's actual CRC.
            # Unselected bytes are never extracted, printed or executed.
            with archive.open(item) as stream:
                payload = read_bounded(stream, item.file_size)
            require(len(payload) == item.file_size, "Original member size changed.")
            inventory.append(dict(path=item.filename, bytes=len(payload), crc32=item.CRC,
                                  sha256=hashlib.sha256(payload).hexdigest(), crc_verified=True))
            if item.filename in MEMBERS:
                selected[item.filename] = payload
        require(set(selected) == set(MEMBERS), "The original diagnostic members are incomplete.")
    return selected, inventory


def json_member(selected, name):
    return json.loads(selected[name].decode("utf-8-sig"))


def member_record(name, raw):
    return dict(path=name, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(), crc_verified=True)


def bounded_value(value):
    encoded = json.dumps(value, ensure_ascii=True, sort_keys=True).encode("ascii")
    if len(encoded) <= 12000:
        return value
    return dict(value_not_printed_over_bound=True, canonical_json_bytes=len(encoded),
                canonical_json_sha256=hashlib.sha256(encoded).hexdigest(),
                original_full_value="RETAINED_IN_ORIGINAL_REPORT")


def pair_differences(before, after):
    """Observe actual changed JSON operands, never normalize or select a route."""
    found, total, visits = [], 0, 0
    def record(path, left, right, left_present=True, right_present=True):
        nonlocal total
        total += 1
        if len(found) < MAX_DIFFS:
            found.append(dict(path=path, before_present=left_present, after_present=right_present,
                              before=bounded_value(left), after=bounded_value(right)))
    def visit(left, right, path, depth):
        nonlocal visits
        visits += 1
        require(visits <= 200000 and depth <= 32, "Original pair comparison exceeds its structural bound.")
        if type(left) is not type(right):
            record(path, left, right)
        elif type(left) is dict:
            for key in sorted(set(left) | set(right)):
                child = path + [key]
                if key not in left or key not in right:
                    record(child, left.get(key), right.get(key), key in left, key in right)
                else:
                    visit(left[key], right[key], child, depth + 1)
        elif type(left) is list:
            if len(left) != len(right):
                record(path + ["LENGTH"], len(left), len(right))
            for index in range(min(len(left), len(right))):
                visit(left[index], right[index], path + [index], depth + 1)
        elif left != right:
            record(path, left, right)
    visit(before, after, [], 0)
    return dict(equal=total == 0, changed_operands=total,
                printed_operands=len(found), omitted_operands=total-len(found), changes=found)


def keyed_pair_observation(pair):
    """Index authenticated native properties by their literal keys for diagnosis."""
    require(type(pair) is dict, "The original paired observation must be an object.")
    passes = pair.get("property_observations")
    require(type(passes) is list and len(passes) == 2
            and type(passes[0]) is list and passes[0] == passes[1],
            "The original pair must retain two equal complete property passes.")
    require(1 <= len(passes[0]) <= 64, "The original owned endpoint count exceeds its bound.")
    endpoints = {}
    for item in passes[0]:
        require(type(item) is dict and set(item) ==
                {"endpoint", "connected_connector_id", "properties"},
                "The original endpoint observation has an unexpected shape.")
        endpoint = item["endpoint"]
        identifier = endpoint.get("endpoint_id") if type(endpoint) is dict else None
        require(type(identifier) is str and 0 < len(identifier) <= 4096
                and identifier not in endpoints,
                "The original endpoint identity is missing or duplicated.")
        properties = item["properties"]
        require(type(properties) is list and len(properties) <= 256,
                "The original property count exceeds its bound.")
        keyed = {}
        for value in properties:
            require(type(value) is dict and type(value.get("key")) is dict
                    and set(value["key"]) == {"fmtid", "pid"},
                    "The original property key is incomplete.")
            key = value["key"]
            require(type(key["fmtid"]) is str and len(key["fmtid"]) == 36
                    and type(key["pid"]) is int and 0 <= key["pid"] <= 0xFFFFFFFF,
                    "The original property key has an unexpected type.")
            literal = key["fmtid"] + "/" + str(key["pid"])
            require(literal not in keyed, "The original property key is duplicated.")
            keyed[literal] = value
        endpoints[identifier] = dict(endpoint=endpoint,
            connected_connector_id=item["connected_connector_id"], properties=keyed)
    return dict(pair={key: value for key, value in pair.items()
                      if key != "property_observations"},
                property_observations_by_endpoint=endpoints)


def validate_originals(selected):
    raw = selected["paired/report.json"]
    require(len(raw) == REPORT_BYTES and hashlib.sha256(raw).hexdigest() == REPORT_SHA256,
            "The complete render report differs from the original printed hash.")
    report = json_member(selected, "paired/report.json")
    audio = json_member(selected, "nvda-audio.json")
    runtime = json_member(selected, "nvda-runtime.json")
    outcomes = json_member(selected, "outcomes.json")
    require(report["status"] == "FAIL" and report["source_commit"] == SOURCE
            and report["product_nvda_acceptance"] == "NOT_RUN"
            and report["audio_acceptance"] == "NOT_QUALIFIED_BY_DIAGNOSTIC"
            and report["runtime_receipt"] == runtime,
            "This is not the fixed original failed render observation.")
    require("IAudioClient.Initialize(shared eCapture) failed: HRESULT 0x80070005" in report["error"]
            and report["render_followup_requested"] is True,
            "The original paired refusal or explicit follow-up changed.")
    followup = report["render_followup"]
    require(followup["status"] == "RENDER_READY_FOR_OBSERVATION"
            and followup["paired_capture"] == "FAIL_ACCESS_DENIED"
            and type(followup["capture_retries"]) is int and followup["capture_retries"] == 0
            and followup["native_capture_closed"] is True
            and followup["privacy_changes"] == "NONE"
            and followup["audio_acceptance"] == "NOT_QUALIFIED_BY_DIAGNOSTIC"
            and followup["interval"] == dict(status="OBSERVED_RENDER_INTERVAL",
                signal_observation="ZERO_SAMPLES", strict_capture_status="FAIL",
                paired_audio_acceptance="FAIL", audio_acceptance="NOT_QUALIFIED_BY_DIAGNOSTIC"),
            "The original refusal/zero-signal follow-up was changed or promoted.")
    render = report["streams"]["render_loopback"]
    core = render["capture"]
    require(render["observation"] == "COMPLETE" and render["signal_observation"] == "ZERO_SAMPLES"
            and render["strict_capture_status"] == "FAIL"
            and render["endpoint_id"] == followup["render_endpoint_id"] == core["endpoint_id"]
            and render["native_worker_settled"] is True and render["target_finally_observed"] is True
            and core["status"] == "FAIL" and core["data_flow"] == "eRender"
            and type(core["nonzero_samples"]) is int and core["nonzero_samples"] == 0
            and core["signal_requirement_met"] is False
            and core["native_cleanup_complete"] is True and core["wav_finalized_and_closed"] is True,
            "The original complete zero-sample render observation changed.")
    for phase in ("before", "after"):
        name = "paired/profile-" + phase + ".ini"
        payload = selected[name]
        size, digest = PROFILE_PINS[name]
        require(len(payload) == size and hashlib.sha256(payload).hexdigest() == digest
                and report["profile_" + phase] ==
                    dict(file="profile-" + phase + ".ini", bytes=size, sha256=digest),
                "An exact original private profile snapshot changed.")
    require(report["profile_sha256"] == PROFILE_PINS["paired/profile-before.ini"][1]
            and selected["paired/profile-before.ini"] != selected["paired/profile-after.ini"],
            "The original changed-profile refusal was hidden.")
    events = [json.loads(line) for line in selected["paired/nvda-events.ndjson"].decode("utf-8-sig").splitlines()
              if line.strip()]
    require(1 <= len(events) <= 8192
            and len({row["sequence"] for row in events}) == len(events),
            "The original transcript inventory is missing or duplicated.")
    transcript = selected["paired/nvda-events.ndjson"]
    require(report["transcript"] == dict(bytes=len(transcript), sha256=hashlib.sha256(transcript).hexdigest())
            and report["transcript_records"] == len(events),
            "The retained complete original transcript differs from its report.")
    queued = report["queued_speech"]
    require(type(queued) is dict and queued["kind"] == "speech"
            and queued["nvda_pid"] == report["owned_nvda_pid"]
            and sum(row == queued for row in events) == 1
            and "FocusLossCancellableSpeechCommand" in queued["command_types"],
            "The original queued focus-style speech row changed.")
    # A queued source-bound focus announcement is not proof that a requested
    # keyboard gesture caused that utterance, and is never acoustic evidence.
    require(audio["source_commit"] == outcomes["source_commit"] == SOURCE
            and audio["run_id"] == str(RUN) and audio["run_attempt"] == str(RUN_ATTEMPT)
            and audio["cleanup"] == "FAIL",
            "The original owned removal belongs to another run or outcome.")
    removed = audio["device_removal"]
    request_name = "vbcable-prerequisites/vbcable-remove-device.log.request.json"
    response_name = "vbcable-prerequisites/vbcable-remove-device.log.process.json"
    request, response = json_member(selected, request_name), json_member(selected, response_name)
    require(request["source_commit"] == response["source_commit"] == SOURCE
            and request["arguments"] == ["/remove-device", audio["ownership"]["device_id"]]
            and PureWindowsPath(request["executable"]).name.lower() == "pnputil.exe"
            and PureWindowsPath(request["executable"]).parent.name.lower() == "system32"
            and response["status"] == "COMPLETE"
            and response["owned_family_cleanup"] == removed["owner"]["owned_family_cleanup"] == "SETTLED"
            and response["request_sha256"] == hashlib.sha256(selected[request_name]).hexdigest()
            and response["exit_code"] == removed["exit_code"],
            "The original removal command or owned-family settlement differs.")
    for row in (removed["stdout"], removed["stderr"],
                removed["owner"]["request"], removed["owner"]["receipt"]):
        name = "vbcable-prerequisites/" + PureWindowsPath(row["path"]).name
        require(name in selected and len(selected[name]) == row["bytes"]
                and hashlib.sha256(selected[name]).hexdigest() == row["sha256"],
                "An original removal operand differs from its retained receipt.")
    return report, audio, outcomes, request, response, events


def emit_original_packets(report):
    """Print every bounded original packet; never align distinct clock domains."""
    streams = report["streams"]
    require(type(streams) is dict and set(streams) == {"render_loopback", "paired_capture"},
            "The original packet stream inventory changed.")
    fields = {"frames", "flags", "device_position", "qpc_100ns",
              "nonzero_samples", "peak_normalized", "payload_sha256"}
    pending, counts = [], {}
    for name in ("render_loopback", "paired_capture"):
        core = streams[name]["capture"]
        packets = core["packets"]
        require(type(packets) is list and len(packets) <= 512,
                "The original packet inventory exceeds its print bound.")
        totals = dict(frames=0, nonzero_samples=0, silent_packets=0,
                      discontinuities=0, timestamp_errors=0)
        peak = 0
        for index, original in enumerate(packets):
            require(type(original) is dict and set(original) == fields,
                    "One original packet has missing or unexpected fields.")
            for key, low, high in (
                    ("frames", 1, 2**32 - 1), ("flags", 0, 7),
                    ("device_position", 0, 2**64 - 1), ("qpc_100ns", 0, 2**64 - 1),
                    ("nonzero_samples", 0, 32 * (2**32 - 1))):
                require(type(original[key]) is int and low <= original[key] <= high,
                        "One original packet has an invalid integer operand: " + key)
            value = original["peak_normalized"]
            require(type(value) in (int, float) and value >= 0,
                    "An original packet peak is not a nonnegative number.")
            digest = original["payload_sha256"]
            require(type(digest) is str and len(digest) == 64
                    and all(char in "0123456789abcdef" for char in digest),
                    "An original packet payload hash is invalid.")
            # This finite encoding rejects non-finite floats, with no rewriting.
            raw = json.dumps(original, ensure_ascii=True, allow_nan=False)
            require(len(raw.encode("ascii")) <= 2048,
                    "One original packet exceeds its print bound.")
            totals["frames"] += original["frames"]
            totals["nonzero_samples"] += original["nonzero_samples"]
            totals["silent_packets"] += bool(original["flags"] & 2)
            totals["discontinuities"] += bool(original["flags"] & 1)
            totals["timestamp_errors"] += bool(original["flags"] & 4)
            peak = max(peak, value)
            pending.append(dict(stream=name, index=index, original=original))
        require(all(type(core[key]) is int and core[key] == value for key, value in totals.items())
                and core["peak_normalized"] == peak,
                "The original packet inventory differs from its retained aggregate counters.")
        counts[name] = len(packets)
    # Validate both complete inventories before emitting any packet.
    for row in pending:
        emit("ORIGINAL_RENDER_PACKET", row)
    names = ("gesture_started_at", "queued_speech_observed_at", "keyboard_event",
             "nvda_startup", "queued_speech", "nvda_shutdown")
    clock_fields = {key: report[key] for key in names if key in report}
    emit("ORIGINAL_RENDER_PACKET_CLOCKS", dict(
        original_fields=clock_fields,
        absent_fields=[key for key in names if key not in report],
        stream_lifecycle={name: {key: row[key] for key in
            ("endpoint_id", "data_flow", "ready_at", "finished_at") if key in row}
            for name, row in streams.items()},
        clock_alignment="NOT_ESTABLISHED",
        interpretation="Original numeric values retain their distinct clock origins; no epoch alignment or gesture-to-utterance inference is performed."))
    result = dict(counts=counts, maximum_per_stream=512,
                  original_report=dict(bytes=REPORT_BYTES, sha256=REPORT_SHA256),
                  original_native_status="FAIL", clock_alignment="NOT_ESTABLISHED")
    emit("ORIGINAL_RENDER_PACKET_SUMMARY", result)
    return result


def write_raw(path, raw):
    stream, primary = None, None
    try:
        stream = path.open("xb")
        require(stream.write(raw) == len(raw), "The complete original byte write was short.")
        stream.flush()
    except BaseException as error:
        primary = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as later:
                if primary is None:
                    primary = later
                else:
                    primary.add_note("Original byte close also failed: " + type(later).__name__)
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def emit_original_member(name, raw):
    observed = member_record(name, raw)
    # Every byte is printed, including original CRLF, BOM and an empty file.
    # Base64 is representation only; no text normalization is performed.
    for offset in range(0, max(1, len(raw)), 16384):
        part = raw[offset:offset + 16384]
        emit("ORIGINAL_RENDER_MEMBER_BYTES", dict(**observed, offset=offset,
            chunk_bytes=len(part), base64=base64.b64encode(part).decode("ascii"),
            final=offset + len(part) == len(raw)))


def emit(kind, value):
    raw = json.dumps(value, ensure_ascii=True)
    require(len(raw.encode("ascii")) <= 192 * 1024, "One original observation exceeds its stdout bound.")
    print(kind + " " + raw, flush=True)


def main():
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            "Use the isolated no-bytecode UTF-8 controller.")
    require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY, "Wrong repository.")
    for name in ("universal-research-library", "carr-library"):
        require(not list(importlib.metadata.distributions(name=name)), "The application must remain uninstalled.")
    evidence = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True) / "original-render-audio-diagnostics"
    require(not evidence.is_relative_to(ROOT) and not ROOT.is_relative_to(evidence),
            "Original diagnostics must remain outside executable source.")
    evidence.mkdir(exist_ok=False)
    result = dict(schema=1, status="FAIL", source_run=RUN, source_job=JOB,
        source_artifact=ARTIFACT, source_commit=SOURCE, source_run_attempt=RUN_ATTEMPT,
        original_native_status="FAIL", original_signal="ZERO_SAMPLES",
        gesture_to_utterance="NOT_ESTABLISHED", application_build="NOT_RUN",
        application_install="NOT_RUN", driver_installation="NOT_RUN",
        native_audio_execution="NOT_REPEATED", privacy_policy_changes="NOT_RUN",
        trust_policy_changes="NOT_RUN", python=sys.version)
    primary = None
    try:
        result["collector_source_before"] = source_identity()
        result["original_binding_before"] = read_binding()
        raw = open_api("/actions/artifacts/" + str(ARTIFACT) + "/zip", archive=True)
        selected, inventory = read_archive(raw)
        write_raw(evidence / "original-artifact.zip", raw)
        result["archive"] = dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                                 downloaded_and_hashed=True, all_member_crcs_verified=True)
        result["inventory"] = inventory
        result["members"] = []
        for name, payload in selected.items():
            path = evidence / "members" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            write_raw(path, payload)
            result["members"].append(member_record(name, payload))
        report, audio, outcomes, request, response, events = validate_originals(selected)
        for name in SELECTED_TEXT:
            emit_original_member(name, selected[name])
        difference = pair_differences(report["pair_before"], report["pair_after"])
        result["pair_difference"] = {key: value for key, value in difference.items() if key != "changes"}
        for row in difference["changes"]:
            emit("ORIGINAL_RENDER_PROPERTY_DIFFERENCE", row)
        keyed_difference = pair_differences(
            keyed_pair_observation(report["pair_before"]),
            keyed_pair_observation(report["pair_after"]))
        require(keyed_difference["omitted_operands"] == 0,
                "The complete keyed property difference exceeds its print bound.")
        result["keyed_pair_difference"] = {
            key: value for key, value in keyed_difference.items() if key != "changes"}
        for row in keyed_difference["changes"]:
            emit("ORIGINAL_RENDER_KEYED_DIFFERENCE", row)
        emit("ORIGINAL_RENDER_KEYED_SUMMARY", result["keyed_pair_difference"])
        emit("ORIGINAL_RENDER_CAPTURE", {
            key: report.get(key) for key in ("status", "source_commit", "error", "owned_nvda_pid",
                "nvda_startup", "nvda_shutdown", "capture_cleanup_wait", "profile_sha256",
                "profile_before", "profile_after", "transcript", "queued_speech",
                "render_followup_requested", "render_followup", "pair_after_error")})
        for name, row in report["streams"].items():
            core = row.get("capture") or {}
            emit("ORIGINAL_RENDER_STREAM", dict(name=name,
                lifecycle={key: value for key, value in row.items() if key != "capture"},
                capture={key: value for key, value in core.items()
                         if key not in ("packets", "audio_observations")},
                packet_count=len(core.get("packets", [])),
                original_packets="COMPLETE_IN_AUTHENTICATED_REPORT"))
            observations = core.get("audio_observations", [])
            require(type(observations) is list and len(observations) <= 64,
                    "Original audio observations exceed their finite count bound.")
            for index, original in enumerate(observations):
                # Entire native row: endpoint volume/mute/peak and every session
                # PID/state/volume/meter remain original, without filtering.
                emit("ORIGINAL_RENDER_AUDIO_OBSERVATION",
                     dict(stream=name, index=index, original=original))
        result["packet_observations"] = emit_original_packets(report)
        emit("ORIGINAL_RENDER_QUEUED_SPEECH_LIMIT", dict(
            queued_speech=report["queued_speech"], gesture_to_utterance="NOT_ESTABLISHED",
            acoustic_acceptance="FAIL_ZERO_SAMPLES",
            interpretation="A matching queued focus-style announcement is not proof of the requested gesture or audible output."))
        emit("ORIGINAL_RENDER_OWNED_REMOVAL", dict(
            source_commit=audio["source_commit"], cleanup=audio["cleanup"],
            cleanup_error=audio.get("cleanup_error"), ownership=audio["ownership"],
            removal=audio["device_removal"], request=request, response=response))
        emit("ORIGINAL_RENDER_NVDA_EVENTS", events)
        emit("ORIGINAL_RENDER_OUTCOMES", outcomes)
        result["status"] = "COLLECTED_ORIGINAL_FAILURE"
    except BaseException as error:
        primary = error
        result["status"] = "FAIL"
        result["error_type"] = type(error).__name__
        # Request objects, signed URLs and authorization headers are never retained.
    finally:
        for label, observer in (("original_binding_after", read_binding),
                                ("collector_source_after", source_identity)):
            try:
                result[label] = observer()
                before = label.removesuffix("_after") + "_before"
                require(result[label] == result.get(before),
                        "An original/collector identity changed during collection.")
            except BaseException as later:
                result["status"] = "FAIL"
                result[label + "_error_type"] = type(later).__name__
                if primary is None:
                    primary = later
                else:
                    primary.add_note(label + " also failed: " + type(later).__name__)
        try:
            write_raw(evidence / "collection.json",
                      (json.dumps(result, ensure_ascii=True, indent=2) + "\n").encode("utf-8"))
            summary = {key: value for key, value in result.items() if key != "inventory"}
            emit("ORIGINAL_RENDER_COLLECTION", summary)
        except BaseException as later:
            if primary is None:
                primary = later
            else:
                primary.add_note("Collection receipt also failed: " + type(later).__name__)
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
