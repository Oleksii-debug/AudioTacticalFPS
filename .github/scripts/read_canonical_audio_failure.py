"""Read one exact retained public audio-source failure without another test run.

The original run hit its unchanged 90-minute bound. GET only, fixed public
metadata and whole ZIP hash, complete retention inverse, no extraction or
execution of acquired bytes. Four bounded parts retain every original byte.
"""
from __future__ import annotations

import base64
from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
import os
from pathlib import PurePosixPath
import re
import stat
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
RUN = 47274699150
JOB = 144845511500
HEAD = "6e562e0dea1e5ac7527257462005d9370094b1c4"
ARTIFACT = 15818342246
ARCHIVE_BYTES = 9411730
ARCHIVE_SHA = "b3b93a505a100fe2c5c5bc9c8cc26c69089afc3f045351aaab69732c74c26061"
NAMES = (
    "source-before.json", "dependencies.json", "ffmpeg-pin.json",
    "ffmpeg-preparation.json", "ffmpeg-version.txt", "full-collection.json",
    "audio-source.xml", "audio-source.txt", "audio-source-last-start.txt",
    "audio-source-last-end.txt", "pytest-exit.txt", "installed-self-test.txt",
    "qualification.json",
)
PART_BYTES = 3 * 1024**2
PARTS = 4
MAX_TOTAL = 128 * 1024**2
DEADLINE = 0.0

def require(value, message):
    if not value:
        raise ValueError(message)


def object_pairs(rows):
    result = {}
    for key, value in rows:
        require(key not in result, "A retained JSON object repeats a key.")
        result[key] = value
    return result


def decode(raw):
    return json.loads(raw, object_pairs_hook=object_pairs,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON.")))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_response(response, limit):
    chunks, count = [], 0
    with response:
        require(response.status == 200, "The fixed GET did not return HTTP 200.")
        while chunk := response.read(65536):
            count += len(chunk)
            require(count <= limit and time.monotonic() <= DEADLINE, "Fixed GET exceeded its bound.")
            chunks.append(chunk)
    return b"".join(chunks)


def api_request(path):
    token = os.environ["GH_ARTIFACT_READ_TOKEN"]
    require(token and len(token) <= 4096, "An Actions read token is required.")
    return urllib.request.Request("https://api.github.com/repos/" + REPOSITORY + path,
        headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "public-fixed-artifact-reader/1"})


def api_json(path):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        raw = read_response(opener.open(api_request(path), timeout=30), 1024**2)
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ValueError("The fixed metadata GET failed; no download URL is disclosed.") from None
    return decode(raw)


def metadata():
    run = api_json("/actions/runs/" + str(RUN))
    jobs = api_json("/actions/runs/" + str(RUN) + "/jobs?filter=all&per_page=100")
    artifacts = api_json("/actions/runs/" + str(RUN) + "/artifacts?per_page=100")
    require(run["id"] == RUN and run["head_sha"] == HEAD and run["run_attempt"] == 1
            and run["status"] == "completed" and run["conclusion"] == "cancelled",
            "The fixed original cancelled run identity changed.")
    rows = [row for row in jobs["jobs"] if row["id"] == JOB]
    require(len(rows) == 1, "The exact original job is missing or duplicated.")
    job = rows[0]
    require(job["run_id"] == RUN and job["head_sha"] == HEAD and job["run_attempt"] == 1
            and job["name"] == "Windows / unchanged 5b product / complete original audio source selection"
            and job["status"] == "completed" and job["conclusion"] == "cancelled",
            "The original job does not match the completed cancelled run.")
    phases = {
        "Bind both complete trees and unchanged production bytes": "success",
        "Execute the complete unchanged original audio source selection": "cancelled",
        "Verify the unchanged installed 5b library still works": "skipped",
        "Close exact original collection and both production inventories": "failure",
        "Hold, hash and retain only the fixed source observations": "success",
        "Preserve the completely verified source evidence": "success",
    }
    for name, expected in phases.items():
        selected = [row for row in job["steps"] if row["name"] == name]
        require(len(selected) == 1 and selected[0]["conclusion"] == expected,
                "An original phase no longer matches its observed outcome.")
    rows = [row for row in artifacts["artifacts"] if row["id"] == ARTIFACT]
    require(len(rows) == 1, "The fixed artifact is missing or duplicated.")
    artifact = rows[0]
    require(artifact["name"] == "canonical-audio-source-5b-" + HEAD + "-1"
            and artifact["size_in_bytes"] == ARCHIVE_BYTES and artifact["expired"] is False
            and artifact["digest"] == "sha256:" + ARCHIVE_SHA
            and artifact["workflow_run"]["id"] == RUN and artifact["workflow_run"]["head_sha"] == HEAD,
            "The original public artifact metadata changed.")
    return {"run": RUN, "job": JOB, "head": HEAD, "attempt": 1, "artifact": ARTIFACT,
            "archive_bytes": ARCHIVE_BYTES, "archive_sha256": ARCHIVE_SHA,
            "original_source_outcome": "CANCELLED_NOT_PASSED",
            "started_at": job["started_at"], "completed_at": job["completed_at"]}


def original_archive():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    request = api_request("/actions/artifacts/" + str(ARTIFACT) + "/zip")
    for attempt in range(4):
        try:
            raw = read_response(opener.open(request, timeout=30), ARCHIVE_BYTES)
            require(len(raw) == ARCHIVE_BYTES and sha256(raw).hexdigest() == ARCHIVE_SHA,
                    "The original artifact does not match its fixed complete bytes.")
            return raw
        except urllib.error.HTTPError as error:
            code, target = error.code, error.headers.get("Location", "")
            error.close()
            require(code in (301, 302, 303, 307, 308) and attempt < 3,
                    "The fixed artifact GET did not provide its bounded redirect.")
            parsed = urllib.parse.urlsplit(target)
            host = parsed.hostname or ""
            require(parsed.scheme == "https" and not parsed.username and not parsed.password
                    and parsed.port in (None, 443)
                    and (host.endswith(".blob.core.windows.net")
                         or host.endswith(".actions.githubusercontent.com")),
                    "The fixed artifact redirect has an unexpected host.")
            # The API token is never forwarded to a signed storage URL.
            request = urllib.request.Request(target, headers={"User-Agent": "public-fixed-artifact-reader/1"})
        except (urllib.error.URLError, TimeoutError, OSError):
            raise ValueError("The fixed artifact GET failed; no download URL is disclosed.") from None
    raise ValueError("The fixed artifact redirect allowance was exhausted.")


def relative_name(value):
    require(type(value) is str and 0 < len(value) <= 512 and "\\" not in value
            and ":" not in value and "\0" not in value, "Invalid retained relative path.")
    path = PurePosixPath(value)
    require(not path.is_absolute() and path.as_posix() == value
            and all(part not in ("", ".", "..") for part in path.parts), "Noncanonical retained relative path.")
    return value


def checked_integer(value, limit):
    require(type(value) is int and 0 <= value <= limit, "Invalid retained byte count.")
    return value


def checked_sha(value):
    require(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value), "Invalid retained SHA256.")
    return value


def member_limit(name):
    if name == "audio-source.txt":
        return 64 * 1024**2
    if name == "audio-source.xml":
        return 32 * 1024**2
    return 2 * 1024**2


def inspect(raw):
    files, total, folded = {}, 0, set()
    with zipfile.ZipFile(io.BytesIO(raw), "r") as archive:
        entries = archive.infolist()
        require(1 <= len(entries) <= len(NAMES) + 1, "The retained ZIP has another member count.")
        for entry in entries:
            name = relative_name(entry.orig_filename)
            mode = (entry.external_attr >> 16) & 0xffff
            require(name == entry.filename and name in (*NAMES, "retention.json")
                    and name.casefold() not in folded and not entry.is_dir()
                    and stat.S_IFMT(mode) in (0, stat.S_IFREG)
                    and entry.flag_bits & ~(8 | 0x800) == 0
                    and entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                    "A retained ZIP member has a foreign name, alias, type or encryption.")
            folded.add(name.casefold())
            size = checked_integer(entry.file_size, member_limit(name))
            total += size
            require(total <= MAX_TOTAL and total <= PART_BYTES * PARTS,
                    "The complete retained bytes exceed the original or display budget.")
            with archive.open(entry) as stream:
                content = stream.read(size + 1)
                require(len(content) == size and not stream.read(1), "A retained member has another length.")
            files[name] = content
    require("retention.json" in files and "qualification.json" in files
            and "audio-source.txt" in files, "The original failure observations are incomplete.")
    retained = decode(files["retention.json"])
    require(set(retained) == {"schema", "files", "total_bytes", "model_or_audio_payloads", "scope"}
            and retained["schema"] == "resonance.audio-source-retention/1"
            and retained["model_or_audio_payloads"] is False
            and retained["scope"] == "Exact fixed source/test receipts only; any original test failure remains failure."
            and type(retained["files"]) is list, "The original retention schema changed.")
    inventory = {}
    for row in retained["files"]:
        require(type(row) is dict and set(row) == {"name", "bytes", "sha256"},
                "A retained row has another schema.")
        name = relative_name(row["name"])
        require(name in NAMES and name not in inventory, "A retained row repeats or changes a name.")
        inventory[name] = {"bytes": checked_integer(row["bytes"], member_limit(name)),
                           "sha256": checked_sha(row["sha256"])}
    require(set(files) == set(inventory) | {"retention.json"},
            "The complete retained ZIP and original inventory differ.")
    require(type(retained["total_bytes"]) is int
            and retained["total_bytes"] == sum(row["bytes"] for row in inventory.values()),
            "The original retained total differs.")
    for name, row in inventory.items():
        require(len(files[name]) == row["bytes"] and sha256(files[name]).hexdigest() == row["sha256"],
                "A complete original member differs: " + name)
    return files, retained


def summarize(files):
    raw = files["audio-source.txt"]
    starts, ends, failure_lines = [], [], []
    for number, physical in enumerate(raw.split(b"\n"), 1):
        line = physical.rstrip(b"\r")
        match = re.fullmatch(rb"CASE_START ([0-9]+) (.*)", line)
        if match:
            starts.append({"case": int(match[1]), "label": match[2].decode("utf-8", "backslashreplace"),
                           "line": number})
        match = re.fullmatch(rb"CASE_END ([0-9]+) ([0-9]+\.[0-9]+)s", line)
        if match:
            ends.append({"case": int(match[1]), "seconds": float(match[2]), "line": number})
        if (b"FAILED" in line or b"ERROR" in line or b"Timeout (" in line
                or line.startswith(b"E   ") or b"Traceback" in line):
            if len(failure_lines) < 80:
                failure_lines.append({"line": number, "text": line[:2048].decode("utf-8", "backslashreplace")})
    ended = {row["case"] for row in ends}
    outstanding = [row for row in starts if row["case"] not in ended]
    return {"original_outcome": "CANCELLED_NOT_PASSED", "new_test_execution": False,
            "raw_stdout_bytes": len(raw), "raw_stdout_sha256": sha256(raw).hexdigest(),
            "observed_start_records": len(starts), "observed_end_records": len(ends),
            "last_starts": starts[-10:], "last_ends": ends[-10:],
            "unmatched_start_count": len(outstanding), "unmatched_start_tail": outstanding[-10:],
            "largest_observed_case_seconds": sorted(ends, key=lambda row: row["seconds"], reverse=True)[:10],
            "first_bounded_failure_lines": failure_lines,
            "stdout_tail_utf8": raw[-32768:].decode("utf-8", "backslashreplace"),
            "scope": "Descriptive original progress only; CASE_END does not establish a passed test."}


def emit(files, retained, source, part):
    require(type(part) is int and 0 <= part < PARTS, "Unknown fixed display part.")
    selected_start, selected_end = part * PART_BYTES, (part + 1) * PART_BYTES
    print(json.dumps({"schema": "resonance.audio-source-readback/1", "part": part, "parts": PARTS,
                      "source": source, "retention": retained, "summary": summarize(files)},
                     ensure_ascii=True, sort_keys=True), flush=True)
    cursor, displayed = 0, 0
    for name in sorted(files):
        raw = files[name]
        begin, end = max(0, selected_start - cursor), min(len(raw), selected_end - cursor)
        if begin < end or (not raw and selected_start <= cursor < selected_end):
            # Short physical records avoid the observed GitHub long-line
            # timestamp/BOM envelope seam; every original byte remains hashed.
            offsets = range(begin, end, 16384) if begin < end else (begin,)
            for offset in offsets:
                chunk = raw[offset:min(end, offset + 16384)]
                displayed += len(chunk)
                require(displayed <= PART_BYTES, "The fixed display part exceeded its byte budget.")
                print(json.dumps({"schema": "resonance.original-byte-part/1", "part": part,
                    "name": name, "original_bytes": len(raw), "original_sha256": sha256(raw).hexdigest(),
                    "offset": offset, "bytes": len(chunk), "sha256": sha256(chunk).hexdigest(),
                    "base64": base64.b64encode(chunk).decode("ascii")}, sort_keys=True), flush=True)
        cursor += len(raw)
    require(cursor <= PART_BYTES * PARTS, "A retained original has no bounded output part.")
    print(json.dumps({"schema": "resonance.audio-source-readback-closed/1", "part": part,
                      "emitted_bytes": displayed, "complete_original_bytes": cursor,
                      "original_outcome": "CANCELLED_NOT_PASSED"}, sort_keys=True), flush=True)


def self_tests():
    class Stream(io.BytesIO):
        def seekable(self):
            return False
        def seek(self, *args):
            raise io.UnsupportedOperation("A real streamed ZIP fixture.")
    originals = {"audio-source.txt": b"CASE_START 001 retained\r\nCASE_END 001 0.125s\r\n" + b"retained original bytes\n" * 2000,
                 "qualification.json": b'{"status":"FAIL"}\n'}
    retained = {"schema": "resonance.audio-source-retention/1",
        "files": [{"name": name, "bytes": len(raw), "sha256": sha256(raw).hexdigest()}
                  for name, raw in sorted(originals.items())],
        "total_bytes": sum(map(len, originals.values())), "model_or_audio_payloads": False,
        "scope": "Exact fixed source/test receipts only; any original test failure remains failure."}
    def fixture(changed=False):
        stream = Stream()
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_STORED) as archive:
            for name, raw in originals.items():
                archive.writestr(name, raw if not changed or name != "audio-source.txt" else raw + b"X")
            archive.writestr("retention.json", json.dumps(retained).encode())
        raw = stream.getvalue()
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            require(all(row.flag_bits & 8 for row in archive.infolist()), "The descriptor fixture is not streamed.")
        return raw
    files, actual = inspect(fixture())
    require(actual == retained and all(files[name] == raw for name, raw in originals.items()),
            "The complete inverse fixture changed original bytes.")
    summary = summarize(files)
    require(summary["observed_start_records"] == summary["observed_end_records"] == 1
            and summary["unmatched_start_count"] == 0, "The original progress fixture differs.")
    sink = io.StringIO()
    with redirect_stdout(sink):
        emit(files, actual, {"self_test": True}, 0)
    reconstructed = {name: bytearray() for name in files}
    parts = [decode(line) for line in sink.getvalue().splitlines()
             if '"schema": "resonance.original-byte-part/1"' in line]
    require(len(parts) > len(files), "The source fixture did not cross a physical-record boundary.")
    for row in parts:
        content = base64.b64decode(row["base64"], validate=True)
        require(row["offset"] == len(reconstructed[row["name"]])
                and len(content) == row["bytes"] <= 16384
                and sha256(content).hexdigest() == row["sha256"],
                "An emitted original part lost byte identity.")
        reconstructed[row["name"]].extend(content)
    require(all(bytes(reconstructed[name]) == raw for name, raw in files.items()),
            "The emitted parts cannot reconstruct every original byte.")
    try:
        inspect(fixture(changed=True))
    except ValueError:
        pass
    else:
        raise AssertionError("A modified retained member was accepted.")
    print(json.dumps({"source_contracts": 2, "passed": 2, "new_original_execution": False}), flush=True)


def main():
    global DEADLINE
    require(len(sys.argv) == 2 and sys.argv[1] in ("0", "1", "2", "3"), "Choose one fixed part.")
    self_tests()
    DEADLINE = time.monotonic() + 180
    source = metadata()
    files, retained = inspect(original_archive())
    require(time.monotonic() <= DEADLINE, "The fixed read-only observation exceeded its total bound.")
    emit(files, retained, source, int(sys.argv[1]))


if __name__ == "__main__":
    main()
