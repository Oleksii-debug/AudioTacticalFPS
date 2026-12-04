"""Recover the fixed failed Hy-MT program plan from one completed artifact.

GET only; inspect the original ZIP in memory, verify every retained member, and
print exact original text plus the complete inventory. No extraction, package,
native process, model invocation, repository mutation, or GUI retry is performed.
"""
from __future__ import annotations

import base64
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
RUN = 47378703130
JOB = 145200631979
HEAD = "c183d1bf44b4218a4c2f7291c5f42cf91c1c8206"
PRODUCT = "14003785610c18b625a24cdd12f6ce65115f8159"
PRODUCT_TREE = "bb836a361fb1afee0854ca05186c9cfb8a31fb56"
ARTIFACT = 15863092894
ARCHIVE_BYTES = 1306149
ARCHIVE_SHA = "367dcf6a65bb0c1a9394fe20df49294467ce6020450afe48ecf72f12558d0b8c"
ORIGINAL_COUNT = 17
ORIGINAL_TOTAL = 4323524
SELECTED = ("plan.json", "preparation.json", "received-core-plan.json", "received-core-policy.json")
FIRST_SHA = "96e1fb6d2c00d2111ef5b82226f8bfe23e40029df30b043a2ffda89289af3f82"
PREPARATION_SHA = "9532cdba21b1000428bce95a0ef75479cf5e05ac6fb90728177b49c6c5fdb0f9"
MAX_TOTAL = 64 * 1024**2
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
            and run["status"] == "completed" and run["conclusion"] == "failure",
            "The fixed original failed run identity changed.")
    rows = [row for row in jobs["jobs"] if row["id"] == JOB]
    require(len(rows) == 1, "The exact original job is missing or duplicated.")
    job = rows[0]
    require(job["run_id"] == RUN and job["head_sha"] == HEAD and job["run_attempt"] == 1
            and job["name"] == "Windows / same received core / actual Hy-MT EN and UK workstation"
            and job["status"] == "completed" and job["conclusion"] == "failure",
            "The original job does not match the completed failed run.")
    phases = {
        "Receive the exact tested public core and prepare official NVDA": "success",
        "Install and exercise the received core under the original Windows policy": "success",
        "Bind the actual installed core and acquire only the original five Hy-MT inputs": "success",
        "Exercise the same installed EN and UK keyboard workstation under the original offline policy": "failure",
        "Confirm only this run's original Hy-MT firewall cleanup after every outcome": "success",
        "Retain exact bounded Hy-MT failure text and original text exports": "success",
        "Preserve only admitted original Hy-MT workstation text": "success",
    }
    for name, expected in phases.items():
        selected = [row for row in job["steps"] if row["name"] == name]
        require(len(selected) == 1 and selected[0]["conclusion"] == expected,
                "An original phase no longer matches its observed outcome.")
    rows = [row for row in artifacts["artifacts"] if row["id"] == ARTIFACT]
    require(len(rows) == 1, "The fixed artifact is missing or duplicated.")
    artifact = rows[0]
    require(artifact["name"] == "canonical-hymt-received-workstation-" + str(RUN)
            and artifact["size_in_bytes"] == ARCHIVE_BYTES and artifact["expired"] is False
            and artifact["digest"] == "sha256:" + ARCHIVE_SHA
            and artifact["workflow_run"]["id"] == RUN and artifact["workflow_run"]["head_sha"] == HEAD,
            "The original public artifact metadata changed.")
    return {"run": RUN, "job": JOB, "head": HEAD, "attempt": 1, "artifact": ARTIFACT,
            "archive_bytes": ARCHIVE_BYTES, "archive_sha256": ARCHIVE_SHA,
            "original_policy_admission": "FAIL", "original_hymt_native_status": "NOT_RUN",
            "started_at": job["started_at"],
            "completed_at": job["completed_at"]}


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


def inspect(raw):
    with zipfile.ZipFile(io.BytesIO(raw), "r") as archive:
        entries = archive.infolist()
        require(0 < len(entries) <= 480, "The fixed ZIP inventory exceeds the original member bound.")
        files, directories, folded, total = {}, [], set(), 0
        for entry in entries:
            name = relative_name(entry.filename[:-1] if entry.is_dir() else entry.filename)
            require(name.casefold() not in folded, "Duplicate or aliased archive member.")
            folded.add(name.casefold())
            kind = stat.S_IFMT(entry.external_attr >> 16)
            require(not entry.flag_bits & 1 and entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                    "Unexpected encrypted or compressed artifact member.")
            if entry.is_dir():
                require(kind in (0, stat.S_IFDIR) and entry.file_size == 0, "Unexpected archive directory.")
                directories.append(name)
                continue
            require(kind in (0, stat.S_IFREG), "Nonregular artifact member.")
            total += checked_integer(entry.file_size, 32 * 1024**2)
            require(total <= MAX_TOTAL, "Original artifact text exceeds its complete bound.")
            files[name] = entry
        require(len(files) == ORIGINAL_COUNT + 1 and "text-retention.json" in files,
                "The fixed artifact does not contain the original seventeen files and receipt.")
        for name in directories:
            require(any(path.startswith(name + "/") for path in files), "Unlisted empty artifact directory.")
        require(files["text-retention.json"].file_size <= 256 * 1024, "Original retention receipt is oversized.")
        receipt_raw = archive.read(files["text-retention.json"])
        receipt = decode(receipt_raw)
        require(set(receipt) == {"schema", "status", "source_commit", "source_tree", "workflow_commit",
            "files", "original_bytes", "retained_bytes", "model_native_payloads", "library_databases",
            "qualification_inferred_from_retention"}, "The original retention schema changed.")
        require(receipt["schema"] == "resonance.public-canonical-hymt-workstation-text/1"
                and receipt["status"] == "RETAINED_TEXT_ONLY" and receipt["source_commit"] == PRODUCT
                and receipt["source_tree"] == PRODUCT_TREE and receipt["workflow_commit"] == HEAD
                and receipt["model_native_payloads"] == "NOT_SELECTED"
                and receipt["library_databases"] == "NOT_SELECTED"
                and receipt["qualification_inferred_from_retention"] is False,
                "Original text retention does not bind this fixed product and failed attempt.")
        rows = receipt["files"]
        require(type(rows) is dict and len(rows) == ORIGINAL_COUNT, "Original retained file count changed.")
        inverse, originals, retained, inventory, selected = {"text-retention.json"}, 0, 0, [], {}
        for name, row in rows.items():
            relative_name(name)
            require(type(row) is dict and set(row) == {"original_bytes", "original_sha256", "file",
                "bytes", "sha256", "representation"}, "Original retained row schema changed.")
            stored = relative_name(row["file"])
            require(stored not in inverse and stored in files, "Missing or duplicated retained member.")
            inverse.add(stored)
            size = checked_integer(row["bytes"], 32 * 1024**2)
            original_size = checked_integer(row["original_bytes"], 16 * 1024**2)
            require(size == files[stored].file_size, "Retained member size disagrees with the original receipt.")
            content = archive.read(files[stored])
            require(len(content) == size and sha256(content).hexdigest() == checked_sha(row["sha256"]),
                    "A retained member differs from its original exact bytes.")
            if row["representation"] == "EXACT_UTF8_ORIGINAL":
                require(stored == name, "Original UTF8 text was renamed.")
                content.decode("utf-8", errors="strict")
                original = content
            else:
                require(row["representation"] == "EXACT_RAW_BASE64" and stored == name + ".raw.json",
                        "Unknown original retained representation.")
                encoded = decode(content)
                require(set(encoded) == {"original_file", "bytes", "sha256", "encoding", "base64"}
                        and encoded["original_file"] == name and encoded["bytes"] == original_size
                        and encoded["sha256"] == row["original_sha256"]
                        and encoded["encoding"] == "EXACT_RAW_BASE64", "Raw evidence envelope changed.")
                original = base64.b64decode(encoded["base64"], validate=True)
            require(len(original) == original_size
                    and sha256(original).hexdigest() == checked_sha(row["original_sha256"]),
                    "Original evidence is not byte-exact after representation decoding.")
            originals += original_size
            retained += size
            inventory.append({"original": name, **row, "zip_crc32": files[stored].CRC,
                              "compressed_bytes": files[stored].compress_size})
            if name in SELECTED:
                require(original_size <= 256 * 1024, "Selected original plan or proof is oversized.")
                selected[name] = original
            if name == "preparation.json":
                require(original_size == 12537 and row["original_sha256"] == PREPARATION_SHA,
                        "The original complete preparation report changed.")
        require(inverse == set(files), "The artifact contains unlisted retained text.")
        require(originals == checked_integer(receipt["original_bytes"], MAX_TOTAL)
                and retained == checked_integer(receipt["retained_bytes"], MAX_TOTAL)
                and retained == ORIGINAL_TOTAL, "Complete original text totals disagree.")
        require(set(selected) == set(SELECTED), "A fixed original plan or proof is missing.")
        require(sha256(selected[SELECTED[0]]).hexdigest() == FIRST_SHA,
                "The original failed firewall program plan changed.")
        selected["text-retention.json"] = receipt_raw
        return selected, {"files": sorted(inventory, key=lambda row: row["original"]),
            "receipt": {"file": "text-retention.json", "bytes": len(receipt_raw),
                        "sha256": sha256(receipt_raw).hexdigest()},
            "zip_files": len(files), "directories": sorted(directories),
            "original_bytes": originals, "retained_bytes": retained}


def emit(name, raw):
    encoded = base64.b64encode(raw).decode("ascii")
    chunks = [encoded[index:index + 8192] for index in range(0, len(encoded), 8192)] or [""]
    print(json.dumps({"fixed_artifact_record": name, "bytes": len(raw),
        "sha256": sha256(raw).hexdigest(), "representation": "EXACT_RAW_BASE64",
        "parts": len(chunks)}, ensure_ascii=True), flush=True)
    for number, chunk in enumerate(chunks):
        print(json.dumps({"fixed_artifact_record": name, "part": number, "data": chunk},
                         ensure_ascii=True), flush=True)


def main():
    global DEADLINE
    require(len(sys.argv) == 1, "This reader accepts no alternate input or selection.")
    DEADLINE = time.monotonic() + 180
    authority = metadata()
    selected, inventory = inspect(original_archive())
    inventory_raw = (json.dumps(inventory, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("utf-8")
    require(len(inventory_raw) + sum(map(len, selected.values())) <= 1024**2,
            "Fixed complete diagnostic output exceeds its bound.")
    for name in SELECTED + ("text-retention.json",):
        emit(name, selected[name])
    emit("complete-inventory.json", inventory_raw)
    print(json.dumps({**authority, "status": "RECOVERED_ORIGINAL_TEXT",
        "original_files_verified": ORIGINAL_COUNT, "selected_originals": list(SELECTED),
        "native_or_model_reexecution": False, "new_gui_qualification": False},
        ensure_ascii=True, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
