"""Read only the exact original failed paired-audio archive; execute no native code."""
from __future__ import annotations
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import stat
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
RUN = 47174607094
ARTIFACT = 15760098063
SOURCE = "12ad79ef57a065c240b5d62b43af11bceaa8d151"
BRANCH = "verification/res02-nvda-paired-audio-20261203"
ARCHIVE_SHA256 = "03a3488e59775234e9011a8a178e695a1680b76fc338c1514559fc13b3cd95b9"
ARCHIVE_BYTES = 1476849
ARTIFACT_NAME = "res02-nvda-paired-audio-" + SOURCE + "-1"
REPORT_BYTES = 1675970
REPORT_SHA256 = "5f8d3df105f226c8dd2e9ab4b5b982b9a5bce563de8e4ce97429592bc198f1bb"
MEMBERS = {
    "paired/report.json": 4 * 1024**2,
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
MAX_DIFFS = 64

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

def validate_metadata(metadata):
    run = metadata["workflow_run"]
    require(metadata["id"] == ARTIFACT and metadata["name"] == ARTIFACT_NAME
            and metadata["size_in_bytes"] == ARCHIVE_BYTES
            and metadata["digest"] == "sha256:" + ARCHIVE_SHA256
            and metadata["expired"] is False
            and run["id"] == RUN and run["head_sha"] == SOURCE
            and run["head_branch"] == BRANCH,
            "The retained artifact metadata differs from the exact original.")


def read_archive(raw):
    require(len(raw) == ARCHIVE_BYTES and hashlib.sha256(raw).hexdigest() == ARCHIVE_SHA256,
            "The original ZIP differs from its independent authenticated digest.")
    selected, inventory = {}, []
    # The immutable, authenticated bytes remain alive through every member read.
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        require(1 <= len(entries) <= 512, "Unexpected original ZIP entry count.")
        require(sum(item.file_size for item in entries) <= 32 * 1024**2,
                "The original archive exceeds its expanded byte bound.")
        names = set()
        for item in entries:
            name = PurePosixPath(item.filename)
            canonical = str(name) + ("/" if item.is_dir() else "")
            require(item.orig_filename == item.filename and item.filename == canonical
                    and item.filename not in names and not name.is_absolute()
                    and 1 <= len(name.parts) <= 8
                    and all(part not in ("", ".", "..") and ":" not in part for part in name.parts)
                    and "\\" not in item.filename and "\x00" not in item.filename
                    and not item.flag_bits & 1
                    and not stat.S_ISLNK(item.external_attr >> 16),
                    "Unexpected original ZIP member identity.")
            names.add(item.filename)
            inventory.append(dict(path=item.filename, bytes=item.file_size, crc32=item.CRC))
            if item.filename in MEMBERS:
                require(not item.is_dir() and 0 <= item.file_size <= MEMBERS[item.filename],
                        "An original diagnostic exceeds its exact selected-member bound.")
                with archive.open(item) as stream:
                    payload = read_bounded(stream, MEMBERS[item.filename])
                require(len(payload) == item.file_size, "Original member size changed.")
                selected[item.filename] = payload  # Actual complete read also verifies ZIP CRC.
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
        if left == right and type(left) is type(right):
            return
        if type(left) is dict and type(right) is dict:
            for key in sorted(set(left) | set(right)):
                child = path + [key]
                if key not in left or key not in right:
                    record(child, left.get(key), right.get(key), key in left, key in right)
                else:
                    visit(left[key], right[key], child, depth + 1)
        elif type(left) is list and type(right) is list:
            if len(left) != len(right):
                record(path + ["LENGTH"], len(left), len(right))
            for index in range(min(len(left), len(right))):
                visit(left[index], right[index], path + [index], depth + 1)
        else:
            record(path, left, right)
    visit(before, after, [], 0)
    return dict(equal=before == after, changed_operands=total,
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
            "The complete paired report differs from the original printed hash.")
    report = json_member(selected, "paired/report.json")
    audio = json_member(selected, "nvda-audio.json")
    runtime = json_member(selected, "nvda-runtime.json")
    outcomes = json_member(selected, "outcomes.json")
    require(report["status"] == "FAIL" and report["source_commit"] == SOURCE
            and report.get("queued_speech") is None,
            "This is not the fixed original pre-gesture failure.")
    require("IAudioClient.Initialize(shared eCapture) failed: HRESULT 0x80070005" in report["error"]
            and report["runtime_receipt"] == runtime,
            "The original capture refusal or runtime receipt changed.")
    require(audio["source_commit"] == outcomes["source_commit"] == SOURCE
            and audio["run_id"] == str(RUN) and audio["run_attempt"] == "1"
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
    return report, audio, outcomes, request, response


def stream_text(raw):
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        encoding = "utf-16"
    else:
        encoding = "utf-8-sig"
    try:
        text = raw.decode(encoding)
    except UnicodeError:
        return dict(decoding="NOT_DECODED", hex_prefix=raw[:4096].hex(), original_bytes=len(raw))
    return dict(decoding=encoding, text=text[:32768], text_complete=len(text) <= 32768)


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
    evidence = Path(os.environ["RUNNER_TEMP"]) / "original-paired-audio-diagnostics"
    evidence.mkdir(exist_ok=False)
    result = dict(schema=1, status="FAIL", source_run=RUN, source_artifact=ARTIFACT,
                  source_commit=SOURCE, application_build="NOT_RUN", application_install="NOT_RUN",
                  driver_installation="NOT_RUN", native_audio_execution="NOT_REPEATED",
                  privacy_policy_changes="NOT_RUN", trust_policy_changes="NOT_RUN", python=sys.version)
    primary = None
    try:
        metadata = json.loads(open_api("/actions/artifacts/" + str(ARTIFACT)))
        validate_metadata(metadata)
        raw = open_api("/actions/artifacts/" + str(ARTIFACT) + "/zip", archive=True)
        selected, inventory = read_archive(raw)
        (evidence / "original-artifact.zip").write_bytes(raw)
        result["archive"] = dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                                 downloaded_and_hashed=True, metadata=metadata)
        result["inventory"] = inventory
        result["members"] = []
        for name, payload in selected.items():
            path = evidence / "members" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
            result["members"].append(member_record(name, payload))
        report, audio, outcomes, request, response = validate_originals(selected)
        difference = pair_differences(report["pair_before"], report["pair_after"])
        result["pair_difference"] = {key: value for key, value in difference.items() if key != "changes"}
        for row in difference["changes"]:
            emit("ORIGINAL_PAIRED_PROPERTY_DIFFERENCE", row)
        keyed_difference = pair_differences(
            keyed_pair_observation(report["pair_before"]),
            keyed_pair_observation(report["pair_after"]))
        result["keyed_pair_difference"] = {
            key: value for key, value in keyed_difference.items() if key != "changes"}
        for row in keyed_difference["changes"]:
            emit("ORIGINAL_KEYED_PAIRED_DIFFERENCE", row)
        emit("ORIGINAL_KEYED_PAIRED_SUMMARY", result["keyed_pair_difference"])
        emit("ORIGINAL_PAIRED_CAPTURE", {
            key: report.get(key) for key in ("status", "source_commit", "error", "owned_nvda_pid",
                "nvda_startup", "nvda_shutdown", "capture_cleanup_wait", "profile_sha256",
                "transcript", "queued_speech", "pair_after_error")})
        for name, row in report["streams"].items():
            core = row.get("capture") or {}
            emit("ORIGINAL_PAIRED_STREAM", dict(name=name,
                lifecycle={key: value for key, value in row.items() if key != "capture"},
                capture={key: core.get(key) for key in (
                    "status", "error", "error_notes", "data_flow", "endpoint_id", "format",
                    "stream_flags", "frames", "nonzero_samples", "native_cleanup_complete",
                    "wav_finalized_and_closed", "cleanup", "audio_observations")}))
        emit("ORIGINAL_OWNED_REMOVAL", dict(
            source_commit=audio["source_commit"], cleanup=audio["cleanup"],
            cleanup_error=audio.get("cleanup_error"), ownership=audio["ownership"],
            removal=audio["device_removal"], request=request, response=response))
        for name in ("vbcable-prerequisites/vbcable-remove-device.log",
                     "vbcable-prerequisites/vbcable-remove-device.log.stderr", "cleanup.txt"):
            emit("ORIGINAL_REMOVAL_STREAM", dict(**member_record(name, selected[name]),
                                                  **stream_text(selected[name])))
        events = [json.loads(line) for line in selected["paired/nvda-events.ndjson"].decode("utf-8-sig").splitlines()
                  if line.strip()]
        require(len(events) <= 8192, "Original transcript exceeds its record bound.")
        emit("ORIGINAL_NVDA_READY_STOPPED", [row for row in events if row.get("kind") in ("ready", "stopped")])
        log = stream_text(selected["paired/nvda.log"])
        if "text" in log:
            matching = [line for line in log["text"].splitlines()
                        if any(term in line.lower() for term in ("config", "profil", "sav", "upgrad", "audio", "device"))]
            emit("ORIGINAL_NVDA_CONFIG_LOG", dict(decoding=log["decoding"],
                lines=matching[:80], omitted_matching_lines=max(0, len(matching)-80),
                original_log_text_complete=log["text_complete"]))
        emit("ORIGINAL_PAIRED_OUTCOMES", outcomes)
        result["status"] = "COLLECTED"
    except BaseException as error:
        primary = error
        result["error_type"] = type(error).__name__
        # Request objects, signed URLs and authorization headers are never retained.
        raise
    finally:
        try:
            (evidence / "collection.json").write_text(json.dumps(result, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
            summary = {key: value for key, value in result.items() if key not in ("inventory",)}
            emit("ORIGINAL_PAIRED_COLLECTION", summary)
        except BaseException as secondary:
            if primary is None:
                raise
            try:
                primary.add_note("Collection receipt also failed: " + type(secondary).__name__)
            except BaseException:
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
