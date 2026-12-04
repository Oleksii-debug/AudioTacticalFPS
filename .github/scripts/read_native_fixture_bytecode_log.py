"""GET-only recovery of one public, already completed four-arm observation.

Every original framed record is checked before fixed partitions are printed.
The partitions avoid a connector's whole-job response ceiling. No native test,
runtime archive, model, source mutation, or repository write is performed.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
RUN = 47264965966
JOB = 144813235976
HEAD = "fcbb00ebb3933d1dd93be21297b5fbf3d17ba24e"
SOURCE = "4633cfb4791dc081e58efd66fd77a0ae21f1c521"
ARCHIVE_SHA = "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f"
ARCHIVE_RECORD_SHA = "ebf6360e68dba486145c6a7d98bf4203dc098d382b02f18133631685e467d6c3"
CACHE = "Lib/__pycache__/base64.cpython-311.pyc"
ARMS = ("pristine_original", "pristine_fixture_flag", "stale_original", "stale_fixture_flag")
NAMES = ("before-inventory.json", "base64-before.json", "case.json",
         "after-inventory.json", "base64-after.json", "result.json", "stdout.txt", "stderr.txt")
MAX_LOG = 16 * 1024**2
STAMP = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+Z ")
START = "PYC_DIAGNOSTIC_BEGIN "
END = "PYC_DIAGNOSTIC_END"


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
    started = time.monotonic()
    chunks, count = [], 0
    with response:
        require(response.status == 200, "The fixed GET did not return HTTP 200.")
        while chunk := response.read(65536):
            count += len(chunk)
            require(count <= limit and time.monotonic() - started <= 90, "Fixed GET exceeded its bound.")
            chunks.append(chunk)
    return b"".join(chunks)


def api_request(path):
    token = os.environ["GH_LOG_READ_TOKEN"]
    require(token and len(token) <= 4096, "An Actions read token is required.")
    return urllib.request.Request("https://api.github.com/repos/" + REPOSITORY + path,
        headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "public-fixed-log-reader/1"})


def api_json(path):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    return decode(read_response(opener.open(api_request(path), timeout=30), 1024**2))


def metadata():
    run = api_json("/actions/runs/" + str(RUN))
    jobs = api_json("/actions/runs/" + str(RUN) + "/jobs?filter=all&per_page=100")
    require(run["id"] == RUN and run["head_sha"] == HEAD and run["run_attempt"] == 1
            and run["status"] == "completed" and run["conclusion"] == "success",
            "The fixed original run identity/outcome changed.")
    rows = [row for row in jobs["jobs"] if row["id"] == JOB]
    require(len(rows) == 1, "The exact original job is missing or duplicated.")
    job = rows[0]
    require(job["run_id"] == RUN and job["head_sha"] == HEAD and job["run_attempt"] == 1
            and job["name"] == "original-runtime" and job["status"] == "completed"
            and job["conclusion"] == "success", "The original job does not match the completed run.")
    for name in ("Run the original positive native fixture in four disposable runtime arms",
                 "Retain only bounded source/cache/inventory text, including actual failures",
                 "Require both original source trees to remain unchanged"):
        selected = [row for row in job["steps"] if row["name"] == name]
        require(len(selected) == 1 and selected[0]["conclusion"] == "success",
                "A required original observation phase did not succeed.")
    return {"run": RUN, "job": JOB, "head": HEAD, "attempt": 1,
            "started_at": job["started_at"], "completed_at": job["completed_at"]}


def original_log():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    request = api_request("/actions/jobs/" + str(JOB) + "/logs")
    for attempt in range(4):
        try:
            return read_response(opener.open(request, timeout=30), MAX_LOG)
        except urllib.error.HTTPError as error:
            require(error.code in (301, 302, 303, 307, 308) and attempt < 3,
                    "The fixed log download did not provide its bounded redirect.")
            target = error.headers.get("Location", "")
            error.close()
            parsed = urllib.parse.urlsplit(target)
            host = parsed.hostname or ""
            require(parsed.scheme == "https" and not parsed.username and not parsed.password
                    and parsed.port in (None, 443)
                    and (host.endswith(".blob.core.windows.net")
                         or host.endswith(".actions.githubusercontent.com")),
                    "The fixed log redirect has an unexpected host.")
            # The API token is never forwarded to a signed download URL.
            request = urllib.request.Request(target, headers={"User-Agent": "public-fixed-log-reader/1"})
    raise ValueError("The fixed log redirect allowance was exhausted.")


def physical_lines(log, transport=None):
    # Remove only physical log envelopes; complete record bytes still require
    # their original announced size and SHA before any content is admitted.
    events, result = [] if transport is None else transport, []
    for number, physical in enumerate(log.decode("utf-8-sig").split("\n"), 1):
        line = physical.removesuffix("\r")
        match = STAMP.match(line[1:]) if line.startswith("\ufeff") else None
        if match is not None:
            span = physical.encode("utf-8")
            require(len(events) < 128 and len(span) <= 4096,
                    "Internal log-envelope observations exceed their fixed bound.")
            events.append({"line": number,
                           "removed_prefix_hex": ("\ufeff" + match.group()).encode("utf-8").hex(),
                           "raw_physical_span_hex": span.hex()})
            line = line[1:]
        result.append(STAMP.sub("", line))
    return result


def record_bytes(row, lines):
    raw = "\n".join(lines).encode("utf-8")
    candidates = [raw]
    # The original JSON writer always emits LF. Only the two captured raw
    # process streams may have CRLF; no interpretation bypasses original SHA.
    if row["name"] in {arm + "/" + name for arm in ARMS
                       for name in ("stdout.txt", "stderr.txt")}:
        candidates.append("\r\n".join(lines).encode("utf-8"))
    accepted = {candidate for candidate in candidates
                if len(candidate) == row["size"]
                and sha256(candidate).hexdigest() == row["sha256"]}
    if len(accepted) == 1:
        return accepted.pop()
    detail = {"name": row["name"], "expected_bytes": row["size"],
              "expected_sha256": row["sha256"],
              "candidates": [{"bytes": len(value), "sha256": sha256(value).hexdigest(),
                              "first_hex": value[:96].hex(), "last_hex": value[-96:].hex()}
                             for value in candidates]}
    raise ValueError("Original record byte mismatch: " + json.dumps(detail, sort_keys=True))


def framing_contracts():
    # Contract 1: actual frame reconstruction preserves LF JSON, CRLF streams,
    # empty streams and Unicode content line separators using the original SHA.
    examples = (("summary.json", '{"text":"Ω\\u2028value"}\n'.replace("\\u2028", "\u2028")),
                ("pristine_original/stdout.txt", "first\r\nsecond\r\n"),
                ("pristine_original/stderr.txt", ""))
    for name, value in examples:
        original = value.encode("utf-8")
        row = {"name": name, "size": len(original), "sha256": sha256(original).hexdigest()}
        # Model the runner's physical line normalization, then its timestamp.
        normalized = value.replace("\r\n", "\n")
        log = "".join("2026-12-04T00:00:00.0000000Z " + line + "\r\n"
                      for line in normalized.split("\n")).encode("utf-8")
        recovered = physical_lines(log)[:-1]
        require(record_bytes(row, recovered) == original, "Exact framed byte contract failed.")
    # A later log segment's BOM is an envelope only directly before STAMP.
    # Preserve that actual physical span, and preserve a content BOM verbatim.
    value = '{"text":"\\ufeffliteral"}\n'.replace("\\ufeff", "\ufeff")
    original = value.encode("utf-8")
    row = {"name": "summary.json", "size": len(original), "sha256": sha256(original).hexdigest()}
    envelope = "\ufeff2026-12-04T00:00:00.0000000Z "
    events = []
    lines = physical_lines(("outside\r\n" + envelope + value.replace("\n", "\r\n")
                            + "2026-12-04T00:00:00.0000000Z \r\n").encode("utf-8"), events)
    require(record_bytes(row, lines[1:-1]) == original and len(events) == 1
            and events[0]["line"] == 2
            and bytes.fromhex(events[0]["removed_prefix_hex"]) == envelope.encode("utf-8")
            and bytes.fromhex(events[0]["raw_physical_span_hex"]).startswith(envelope.encode("utf-8")),
            "Internal BOM envelope/content preservation contract failed.")
    # Contract 2: neither a changed byte nor a JSON CRLF reinterpretation is
    # accepted; diagnostics identify the mismatch without dropping its SHA.
    for name, original, altered in (
            ("pristine_original/stdout.txt", b"original\r\n", ["modified", ""]),
            ("summary.json", b"first\r\n", ["first", ""])):
        row = {"name": name, "size": len(original), "sha256": sha256(original).hexdigest()}
        try:
            record_bytes(row, altered)
        except ValueError as error:
            require(name in str(error) and row["sha256"] in str(error),
                    "A framing refusal lost its exact original identity.")
        else:
            raise ValueError("A changed original record was admitted.")
    return {"contracts": 2, "status": "PASS", "native_or_network_execution": False}


def framed_records(log, transport=None):
    lines = physical_lines(log, transport)
    records, absent, index = {}, set(), 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("PYC_DIAGNOSTIC_ABSENT "):
            absent.add(line[len("PYC_DIAGNOSTIC_ABSENT "):])
        if not line.startswith(START):
            index += 1
            continue
        row = decode(line[len(START):])
        require(set(row) == {"name", "size", "sha256"} and type(row["size"]) is int
                and 0 <= row["size"] <= 8 * 1024**2
                and re.fullmatch("[0-9a-f]{64}", row["sha256"]), "Invalid original record header.")
        end = index + 1
        while end < len(lines) and lines[end] != END:
            require(not lines[end].startswith(START), "Overlapping original record frames.")
            end += 1
        require(end < len(lines), "An original retained record is incomplete.")
        require(row["name"] not in records, "An original record name is duplicated.")
        raw = record_bytes(row, lines[index + 1:end])
        records[row["name"]] = {"metadata": row, "raw": raw}
        index = end + 1
    expected = {"authority.json", "archive-inventory.json", "summary.json"}
    expected.update(arm + "/" + name for arm in ARMS for name in NAMES)
    expected.update(arm + "/stale-control.json" for arm in ARMS if arm.startswith("stale_"))
    require(set(records) == expected and absent == {
        "pristine_original/stale-control.json", "pristine_fixture_flag/stale-control.json"},
        "The complete original four-arm record inventory differs.")
    return records


def verify(records):
    def document(name):
        return decode(records[name]["raw"])
    authority, summary = document("authority.json"), document("summary.json")
    original = document("archive-inventory.json")
    require(records["archive-inventory.json"]["metadata"]["sha256"] == ARCHIVE_RECORD_SHA,
            "The pristine full inventory differs from the independently retained first attempt.")
    require(authority["source"] == SOURCE and authority["archive_sha256"] == ARCHIVE_SHA
            and authority["archive_size"] == 25470122 and summary["source"] == SOURCE
            and summary["archive_sha256"] == ARCHIVE_SHA
            and summary["historical_cause"] == "NOT_ESTABLISHED"
            and summary["status"] == "PASS" and set(summary["arms"]) == set(ARMS)
            and summary["mechanism"] == "CONFIRMED_BY_AUTHORED_STALE_CONTROL",
            "The original authority or scope differs.")
    observations = {}
    for arm in ARMS:
        before, after = (document(arm + "/" + name) for name in ("before-inventory.json", "after-inventory.json"))
        case, result = document(arm + "/case.json"), document(arm + "/result.json")
        base_before, base_after = document(arm + "/base64-before.json"), document(arm + "/base64-after.json")
        stale, fixed = arm.startswith("stale_"), arm.endswith("fixture_flag")
        require(set(before) == set(original) and set(before) <= set(after), "Original runtime files were lost.")
        initial_changes = {name for name in original if before[name] != original[name]}
        require(initial_changes == ({CACHE} if stale else set()), "A control altered unrelated original bytes.")
        changed = {name: {"before": before.get(name), "after": row}
                   for name, row in after.items() if before.get(name) != row}
        require(all(name.startswith("Lib/") and "/__pycache__/" in name and name.endswith(".pyc")
                    for name in changed), "A non-cache runtime file changed.")
        require(result == summary["arms"][arm] and result["changed"] == changed
                and result["test"] == case and result["before"] == base_before
                and result["after"] == base_after and result["status"] == case["status"] == "PASS",
                "Independent inventory comparison differs from the original complete receipts.")
        require(case["all_owned_families_settled"] is True and case["original_test_returned"] is True
                and case["native_not_running"] is True and len(case["launches"]) == 2
                and all(row["backend"] == "JobProcess" for row in case["launches"])
                and case["native"]["dont_write_bytecode"] is fixed
                and case["native"]["dont_write_env"] == ("1" if fixed else None),
                "Actual original fixture/process/treatment observations differ.")
        for document_row, inv in ((base_before, before), (base_after, after)):
            require({key: document_row["source"][key] for key in ("size", "sha256")} ==
                    inv["Lib/base64.py"]
                    and {key: document_row["cache"][key] for key in ("size", "sha256")} == inv[CACHE],
                    "Base64 headers are bound to different complete-inventory bytes.")
        require(not fixed or not changed, "Fixture suppression did not preserve the complete runtime.")
        if stale:
            control = document(arm + "/stale-control.json")
            require(control["after"] == base_before and control["before"]["source"] == base_before["source"]
                    and base_before["cache"]["timestamp_and_size_match"] is False,
                    "The authored stale-control source/header binding differs.")
            require((CACHE in changed and base_after["cache"]["timestamp_and_size_match"] is True)
                    if not fixed else base_after == base_before,
                    "The authored stale-cache control did not show the required opposing outcomes.")
        observations[arm] = {"original_files": len(original), "before_files": len(before),
            "after_files": len(after), "changed_files": sorted(changed),
            "base64_rewritten": CACHE in changed, "native_pid": case["native"]["pid"],
            "parent_pids": [row["pid"] for row in case["launches"]],
            "seconds": result["seconds"]}
    require(summary["pristine_base64_rewrite_observed"] ==
            observations["pristine_original"]["base64_rewritten"], "Pristine interpretation differs.")
    return observations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm", choices=ARMS, required=True)
    args = parser.parse_args()
    before = metadata()
    log = original_log()
    transport = []
    records = framed_records(log, transport)
    observations = verify(records)
    require(metadata() == before, "Original run/job changed during read-only recovery.")
    index = {"schema": "carr.pyc-fixed-log-reader/1", "status": "VERIFIED_ORIGINAL_RECORDS",
        "original": before, "original_log_bytes": len(log), "original_log_sha256": sha256(log).hexdigest(),
        "partition": args.arm, "total_original_records": len(records),
        "record_index": {name: row["metadata"] for name, row in records.items()},
        "observations": observations, "historical_cause": "NOT_ESTABLISHED",
        "native_or_archive_reexecution": False,
        "removed_log_prefixes": len(transport), "original_physical_log_spans": transport}
    print("PYC_READER_ATTESTATION " + json.dumps(index, sort_keys=True, ensure_ascii=True), flush=True)
    selected = [name for name in records if name.startswith(args.arm + "/")]
    if args.arm == ARMS[0]:
        selected = ["authority.json", "archive-inventory.json", "summary.json"] + selected
    require(sum(len(records[name]["raw"]) for name in selected) <= 3 * 1024**2,
            "A fixed output partition exceeds its byte allowance.")
    for name in selected:
        row = records[name]
        print("PYC_RECOVERED_BEGIN " + json.dumps(row["metadata"], sort_keys=True), flush=True)
        sys.stdout.buffer.write(row["raw"])
        sys.stdout.buffer.flush()
        print("\nPYC_RECOVERED_END", flush=True)


if __name__ == "__main__":
    try:
        main()
    except BaseException as error:
        # A failed HTTP request can contain a signed URL. Do not echo that URL or
        # token; locally authored ValueError messages contain neither.
        message = str(error) if type(error) is ValueError else type(error).__name__
        print("FAIL: fixed public log recovery: " + message, flush=True)
        raise SystemExit(1)
