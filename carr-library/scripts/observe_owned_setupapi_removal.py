"""Observe only this attempt's completed owned SetupAPI removal sections.

This helper never grants cleanup authority. It reads the fixed Windows INF log
only after the existing native, product and command-family receipt validators
have admitted the original ordinary-cleanup failure. No command is launched.

SetupAPI's documented section framing and local timestamps:
https://learn.microsoft.com/en-us/windows-hardware/drivers/install/setupapi-text-logs
https://learn.microsoft.com/en-us/windows-hardware/drivers/install/format-of-a-text-log-section-header
https://learn.microsoft.com/en-us/windows-hardware/drivers/install/format-of-a-text-log-section-footer
Unknown framing is incomplete evidence, not a reason to widen selection.
"""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import sys

DIAGNOSTIC_PATH = "carr-library/scripts/observe_owned_endpoint_cleanup.py"
DIAGNOSTIC_BLOB = "ee5d30ecf35b5debf359e0d780f77c15f731f694"
RESULT_PATH = "readonly-endpoint/setupapi-after-refusal.json"
MAX_TAIL_BYTES = 2 * 1024 * 1024
MAX_READ_BYTES = 2 * (MAX_TAIL_BYTES + 5)
MAX_SECTION_BYTES, MAX_SELECTED_BYTES, MAX_SECTIONS = 32768, 131072, 8
MAX_LINES, MAX_LINE_BYTES, MAX_NOTABLE_LINES = 32768, 4096, 64
MAX_RESULT_BYTES = 512 * 1024
MAX_WINDOW_SECONDS = 3 * 60  # Existing ordinary-cleanup step ceiling; never a wait/retry.
STAMP = r"[0-9]{4}/[0-9]{2}/[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}"
HEADER = re.compile(r">>>[ \t]+\[([^\[\]\r\n]{1,256})\]")
START = re.compile(r">>>[ \t]+(?:Section start (" + STAMP + r")|(" + STAMP + r"):? Section start)")
END = re.compile(r"<<<[ \t]+(?:Section end (" + STAMP + r")|\[(" + STAMP + r"):? Section end\])")
EXIT = re.compile(r"<<<[ \t]+\[(?:Exit status: ([A-Z_]{1,48}(?:\(0x[0-9A-Fa-f]{8}\))?)"
                  r"|Exit Status\((0x[0-9A-Fa-f]{8})\)|(Exit))\]")
DEVICE_TITLE = re.compile(r"Device (?:Remove|Uninstall)(?: \([A-Za-z0-9 _.-]{1,64}\))?")


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(raw):
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest())


def same(left, right):
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(
        right, sort_keys=True, allow_nan=False)


def _utc(value):
    require(type(value) is str and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?\+00:00", value),
        "The original phase has no precise UTC start timestamp.")
    result = datetime.fromisoformat(value)
    require(result.utcoffset() == timedelta(0), "The original phase timestamp is not UTC.")
    return result


def _window(before, after):
    first, last = _utc(before), _utc(after)
    now = datetime.now(timezone.utc)
    require(first < last <= now and (now - first).total_seconds() <= MAX_WINDOW_SECONDS,
            "The original cleanup interval is reversed, future or outside this job.")
    local_first, local_last = first.astimezone(), last.astimezone()
    require(local_first.utcoffset() == local_last.utcoffset() == now.astimezone().utcoffset(),
            "A local clock-offset change makes SetupAPI transaction attribution ambiguous.")
    # SetupAPI writes milliseconds. Round inward instead of accepting an earlier
    # transaction merely because its timestamp was rounded down by the logger.
    # Exclude the final millisecond bucket too: it could extend past the
    # original upper bound even when its printed millisecond equals the floor.
    lower = local_first.replace(tzinfo=None)
    if lower.microsecond % 1000:
        lower += timedelta(microseconds=1000 - lower.microsecond % 1000)
    upper = (local_last.replace(tzinfo=None, microsecond=(local_last.microsecond // 1000) * 1000)
             - timedelta(milliseconds=1))
    require(lower <= upper, "No complete millisecond lies inside the admitted cleanup interval.")
    return dict(started_at_utc=before, ended_before_utc=after,
        local_start=lower.strftime("%Y/%m/%d %H:%M:%S.%f")[:-3],
        local_end=upper.strftime("%Y/%m/%d %H:%M:%S.%f")[:-3],
        local_utc_offset_seconds=int(local_first.utcoffset().total_seconds()),
        clock="SAME_HOST_LOCAL_TIME_FROM_ORIGINAL_UTC_PHASE_RECEIPTS",
        precision_policy="INWARD_MILLISECOND_BOUNDARIES")


def _phase(value, phase, statuses, driver, control_commit, run_id, run_attempt,
           family_settlement, product_settlement):
    require(type(value) is dict and value.get("schema") == "resonance-current-product-nvda-qualification/1"
            and value.get("phase") == phase and value.get("status") in statuses
            and value.get("product") == driver.PRODUCT and value.get("helpers") == driver.HELPERS
            and value.get("control") == control_commit and value.get("run_id") == run_id
            and value.get("run_attempt") == run_attempt
            and same(value.get("family_settlement"), family_settlement)
            and same(value.get("product_owner_settlement"), product_settlement),
            "A cleanup interval boundary is not this settled current-product attempt.")
    identity = value.get("identity_before")
    require(type(identity) is dict and set(identity) == {"product", "helpers", "control"}
            and identity["product"] == driver.PRODUCT and identity["helpers"] == driver.HELPERS
            and type(identity["control"]) is dict and identity["control"].get("commit") == control_commit
            and same(identity, value.get("identity_after")),
            "A cleanup interval boundary changed its independent checkout identities.")


def _admit(evidence, helpers, control_commit, driver, native_control, current_control):
    """All selectors come from validated original receipts, never arguments."""
    run_id, run_attempt = os.environ.get("GITHUB_RUN_ID"), os.environ.get("GITHUB_RUN_ATTEMPT")
    require(type(run_id) is str and re.fullmatch(r"[1-9][0-9]{0,19}", run_id)
            and type(run_attempt) is str and re.fullmatch(r"[1-9][0-9]{0,9}", run_attempt)
            and type(control_commit) is str and re.fullmatch(r"[0-9a-f]{40}", control_commit),
            "The exact current run, attempt and control identity are required.")
    require(current_control.DIAGNOSTIC_PATH == DIAGNOSTIC_PATH
            and current_control.DIAGNOSTIC_BLOB == DIAGNOSTIC_BLOB,
            "The original read-only ownership validator pin changed.")
    diagnostic = current_control.load_file(current_control.CONTROL / DIAGNOSTIC_PATH,
        "_setupapi_original_endpoint_validator", DIAGNOSTIC_BLOB)
    caller = driver.load_exact(Path(helpers) / "carr-library/scripts/windows_nvda_process_loopback_smoke.py",
        "_setupapi_original_receipt_caller", driver.CALLER_BLOB)
    reader = caller.load_source("windows_nvda_reader_smoke")
    family = caller.load_source("windows_process_loopback").owned_job_support()
    originals = {}

    def read(name, maximum=8 * 1024 * 1024, empty=False):
        raw = native_control.original(evidence / name, maximum, allow_empty=empty)
        originals[name] = (raw, maximum, empty)
        return raw

    attempt = native_control.decode(read("native-attempt.json", 65536))
    settled = native_control.decode(read("family-settlement.json", 65536))
    report_raw = read("native/report.json", driver.MAX_REPORT)
    native_control.require_cleanup_boundary(attempt, settled, report_raw, control_commit, run_id, run_attempt)
    report = native_control.decode(report_raw)
    require(report.get("product") == driver.PRODUCT and report.get("helpers") == driver.HELPERS
            and report.get("control") == control_commit, "The native report belongs to another product attempt.")
    owners = current_control.product_settlement(report)
    prepared_raw, audio_raw = read("nvda-runtime.json"), read("nvda-audio.json")
    prepared, audio = native_control.decode(prepared_raw), native_control.decode(audio_raw)
    spec = diagnostic.query_spec("service-after-refusal", audio, prepared, reader, driver.HELPERS,
                                 run_id, run_attempt)
    owned = prepared["audio_endpoint"]["ownership"]
    published_inf = owned.get("package", {}).get("published_inf")
    require(type(published_inf) is str and re.fullmatch(r"oem[0-9]{1,6}\.inf", published_inf),
            "The original owned OEM INF name is absent or malformed.")
    windows = prepared["audio_endpoint"].get("windows_directory")
    require(type(windows) is str and audio.get("windows_directory") == windows,
            "The admitted Windows directory changed.")
    for name in ("device_removal", "package_removal"):
        removal = audio.get(name)
        require(type(removal) is dict and type(removal.get("exit_code")) is int
                and type(removal.get("owner")) is dict
                and removal["owner"].get("owned_family_cleanup") == "SETTLED"
                and removal["owner"].get("source_commit") == driver.HELPERS["commit"],
                "An original ordinary removal command has no positive family settlement.")
    queries, query_records = {}, {}
    for mode in ("device-relations", "service-after-refusal"):
        prefix = "readonly-endpoint/" + mode
        original_audio = read(prefix + ".audio.json")
        original_spec = diagnostic.query_spec(mode, native_control.decode(original_audio), prepared,
                                              reader, driver.HELPERS, run_id, run_attempt)
        if mode == "service-after-refusal":
            require(original_audio == audio_raw and same(original_spec, spec),
                    "The service observation did not retain this original cleanup failure.")
        request_raw = read(prefix + ".request.json")
        request = native_control.decode(request_raw)
        value = native_control.decode(read(prefix + ".json"))
        streams = {name: read(prefix + "." + name + ".bin", 65536, True)
                   for name in ("stdout", "stderr")}
        executable = str(PureWindowsPath(windows) / "System32" / original_spec["executable"])
        queries[mode] = current_control.require_readonly_settlement(value, request, request_raw, streams,
            original_spec, report_raw, prepared_raw, original_audio, executable, driver.PRODUCT,
            driver.HELPERS, control_commit, run_id, run_attempt, list(family.records))
        query_records[mode] = value
    before = native_control.decode(read("cleanup-readonly-admission.json"))
    after = native_control.decode(read("service-after-refusal.json"))
    _phase(before, "cleanup-readonly-admission", ("PASS",), driver, control_commit, run_id, run_attempt,
           settled, owners)
    _phase(after, "service-after-refusal",
           ("COMPLETE_READ_ONLY_OBSERVATION", "INCOMPLETE_READ_ONLY_OBSERVATION"),
           driver, control_commit, run_id, run_attempt, settled, owners)
    require(same(before["identity_before"], after["identity_before"])
            and same(before.get("readonly_family_settlement"), queries["device-relations"])
            and same(after.get("readonly_observation"), query_records["service-after-refusal"]),
            "The time boundaries did not retain the exact settled read-only command observations.")
    authority = dict(device_id=spec["ownership"]["device_id"], published_inf=published_inf,
        service=spec["ownership"]["service"], origin="SAME_RUN_VALIDATED_INITIAL_ABSENT_OWNERSHIP")
    result = dict(product=driver.PRODUCT, helpers=driver.HELPERS, control=control_commit,
        run_id=run_id, run_attempt=run_attempt, ownership=authority, window=_window(
            before["started_at_utc"], after["started_at_utc"]),
        native_family_settlement=settled["status"], product_owner_settlement=owners,
        command_family_settlement=queries, original_cleanup_status="FAIL",
        original_cleanup_error=digest(audio["cleanup_error"].encode("utf-8")),
        originals={name: digest(raw) for name, (raw, _, _) in originals.items()})
    return result, originals, prepared


def _system_root_text(prepared):
    value = os.environ.get("SystemRoot")
    expected = prepared["audio_endpoint"]["windows_directory"]
    require(type(value) is str and 0 < len(value) <= 260 and "\0" not in value
            and re.fullmatch(r"[A-Za-z]:", PureWindowsPath(value).drive)
            and PureWindowsPath(value).is_absolute()
            and not any(part in (".", "..") for part in value.replace("/", "\\").split("\\"))
            and PureWindowsPath(value) == PureWindowsPath(expected),
            "SystemRoot must be the same local Windows directory in the validated original preparation.")
    return value


def _signature(info):
    return dict(device=info.st_dev, inode=info.st_ino, mode=info.st_mode, links=info.st_nlink,
        bytes=info.st_size, mtime_ns=info.st_mtime_ns, ctime_ns=info.st_ctime_ns,
        attributes=getattr(info, "st_file_attributes", 0))


def _direct(path, directory=False):
    info = path.lstat()
    require((stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))
            and not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400
            and (directory or info.st_nlink == 1) and path.resolve(strict=True) == path,
            "The fixed log or its directory is indirect, aliased or not ordinary.")
    return _signature(info)


def _encoding(header):
    if header.startswith((b"\xff\xfe\0\0", b"\0\0\xfe\xff")):
        raise ValueError("UTF-32 SetupAPI framing is not admitted.")
    if header.startswith(b"\xff\xfe"):
        return "utf-16-le", 2, 2
    if header.startswith(b"\xfe\xff"):
        return "utf-16-be", 2, 2
    if header.startswith(b"\xef\xbb\xbf"):
        return "utf-8", 3, 1
    # Microsoft documents ANSI logs. Latin-1 is used only as a lossless byte
    # mapping: no particular Windows ANSI code page or Unicode body is claimed.
    return "latin-1", 0, 1


def _read_fixed_log(root, provenance):
    """Private finite filesystem primitive; observe supplies the admitted root."""
    root = Path(root)
    parent, path = root / "INF", root / "INF" / "setupapi.dev.log"
    directories = [(item, _direct(item, True)) for item in (root, parent)]
    before = _direct(path)
    provenance.update(path=str(path), before=before, maximum_tail_bytes=MAX_TAIL_BYTES,
                      maximum_read_bytes=MAX_READ_BYTES, observation_attempts=1, finite_comparison_reads=2)
    require(before["bytes"] > 0, "The fixed SetupAPI log is empty.")
    with path.open("rb", buffering=0) as stream:
        require(_signature(os.fstat(stream.fileno())) == before,
                "The fixed log changed before its bounded read.")
        header = stream.read(4)
        codec, bom, unit = _encoding(header)
        size = before["bytes"]
        require(unit == 1 or size % unit == 0, "The UTF-16 log ends in a partial code unit.")
        offset = max(0, size - MAX_TAIL_BYTES)
        if offset % unit:
            offset += unit - offset % unit
        count = size - offset
        stream.seek(offset)
        raw = stream.read(count + 1)
        provenance.update(file_bytes=size, tail_offset=offset, tail=digest(raw),
            prefix_probe=digest(header), prefix_omitted=offset > 0, encoding=codec,
            encoding_basis="BOM" if bom else "ANSI_BYTE_PRESERVING_CODE_PAGE_UNDETERMINED",
            bom_bytes=bom, code_unit_bytes=unit)
        require(len(raw) == count and _signature(os.fstat(stream.fileno())) == before
                and _direct(path) == before
                and all(_direct(item, True) == identity for item, identity in directories),
                "The fixed log or its directory changed during its bounded read.")
        # A second bounded comparison also catches an in-place rewrite that
        # restores size and timestamps. No whole-file hash/read is implied.
        stream.seek(0)
        header_again = stream.read(4)
        stream.seek(offset)
        again = stream.read(count + 1)
        provenance["actual_read_bytes"] = len(header) + len(raw) + len(header_again) + len(again)
        require(provenance["actual_read_bytes"] <= MAX_READ_BYTES and header_again == header and again == raw
                and _signature(os.fstat(stream.fileno())) == before and _direct(path) == before
                and all(_direct(item, True) == identity for item, identity in directories),
                "The fixed log changed between its two finite observations.")
    provenance["after"] = _direct(path)
    require(provenance["after"] == before and all(
        _direct(item, True) == identity for item, identity in directories),
        "The fixed log or its directory changed on reader close.")
    provenance["stable_two_reads"] = True
    return raw


def _read_system_log(prepared, provenance):
    require(sys.platform == "win32" and os.name == "nt",
            "The fixed system SetupAPI log is observed only on native Windows.")
    return _read_fixed_log(Path(_system_root_text(prepared)), provenance)


def _stamp(text):
    return datetime.strptime(text, "%Y/%m/%d %H:%M:%S.%f")


def _lines(raw, provenance):
    codec, unit = provenance["encoding"], provenance["code_unit_bytes"]
    offset = provenance["tail_offset"]
    newline = "\n".encode(codec)
    start, end = 0, len(raw)
    if offset == 0:
        start = provenance["bom_bytes"]
    else:
        # The tail can start inside a line or multibyte character. Never turn
        # its suffix into a synthetic complete header.
        position = raw.find(newline)
        while position >= 0 and position % unit:
            position = raw.find(newline, position + 1)
        require(position >= 0, "The bounded tail has no complete line boundary.")
        start = position + len(newline)
    if end and not raw.endswith(newline):
        position = raw.rfind(newline)
        while position >= 0 and position % unit:
            position = raw.rfind(newline, 0, position)
        end = position + len(newline) if position >= start else start
    provenance.update(discarded_leading_bytes=start, discarded_trailing_bytes=len(raw) - end)
    text = raw[start:end].decode(codec, "strict")
    require("\0" not in text, "The SetupAPI text contains an unsupported NUL or unmarked wide encoding.")
    parts = text.split("\n")
    require(parts[-1] == "" and len(parts) - 1 <= MAX_LINES,
            "The bounded log has too many lines or no complete newline.")
    result, cursor = [], offset + start
    for part in parts[:-1]:
        encoded = (part + "\n").encode(codec)
        require(len(encoded) <= MAX_LINE_BYTES, "A SetupAPI line exceeds the finite parser limit.")
        result.append((cursor, cursor + len(encoded), part.removesuffix("\r"), encoded))
        cursor += len(encoded)
    require(cursor == offset + end, "The byte-preserving line offsets do not cover the parsed tail.")
    return result


def _kind(title, authority):
    operation, separator, instance = title.rpartition(" - ")
    if not separator:
        return None
    if DEVICE_TITLE.fullmatch(operation) and instance.casefold() == authority["device_id"].casefold():
        return "owned-device-removal"
    if operation == "SetupUninstallOEMInf" and instance.casefold() == authority["published_inf"].casefold():
        return "owned-oem-removal"
    return None


def parse_sections(raw, provenance, authority, window):
    """Pure parser. This function alone establishes no filesystem authority."""
    require(type(raw) is bytes and len(raw) <= MAX_TAIL_BYTES,
            "The parser accepts only the finite already-read tail.")
    lower, upper = _stamp(window["local_start"]), _stamp(window["local_end"])
    reasons, selected, candidate, total = [], [], None, 0
    def incomplete(reason):
        if reason not in reasons:
            reasons.append(reason)
    if provenance["prefix_omitted"]:
        incomplete("PREFIX_OUTSIDE_FINITE_TAIL")
    lines = _lines(raw, provenance)
    if provenance["discarded_trailing_bytes"]:
        incomplete("TRAILING_PARTIAL_LINE")
    for line in lines:
        first, last, text, encoded = line
        header = HEADER.fullmatch(text)
        if header:
            if candidate is not None:
                incomplete("MATCHING_SECTION_WITHOUT_COMPLETE_FOOTER")
            kind = _kind(header[1], authority)
            candidate = dict(kind=kind, header=header[1], lines=[line]) if kind else None
            continue
        if candidate is None:
            continue
        rows = candidate["lines"]
        if len(rows) == 1:
            start = START.fullmatch(text)
            if not start:
                incomplete("MATCHING_SECTION_WITHOUT_VALID_START")
                candidate = None
                continue
            stamp = start[1] or start[2]
            try:
                value = _stamp(stamp)
            except ValueError:
                incomplete("MATCHING_SECTION_WITH_INVALID_TIMESTAMP")
                candidate = None
                continue
            if not lower <= value <= upper:
                candidate = None
                continue
            candidate.update(start_local=stamp, start=value)
        elif "end" in candidate:
            status = EXIT.fullmatch(text)
            if not status:
                incomplete("MATCHING_SECTION_WITHOUT_VALID_EXIT")
                candidate = None
                continue
            rows.append(line)
            size = last - rows[0][0]
            if size > MAX_SECTION_BYTES:
                incomplete("MATCHING_SECTION_SIZE_CAP")
                candidate = None
                continue
            if len(selected) >= MAX_SECTIONS or total + size > MAX_SELECTED_BYTES:
                incomplete("SELECTED_SECTION_OR_OUTPUT_CAP")
                candidate = None
                continue
            section_raw = b"".join(item[3] for item in rows)
            require(len(section_raw) == size, "A complete selected section has noncontiguous bytes.")
            notable = []
            for begin, finish, value, original in rows:
                categories = []
                if value.startswith((">>>", "<<<")):
                    categories.append("framing")
                if re.search(r"\b(?:status|exit)\b", value, re.IGNORECASE):
                    categories.append("status")
                if re.search(r"\b(?:restart|reboot)\b", value, re.IGNORECASE):
                    categories.append("restart")
                if categories:
                    notable.append(dict(offset=begin, bytes=finish - begin,
                        sha256=sha256(original).hexdigest(), categories=categories))
            if len(notable) > MAX_NOTABLE_LINES:
                incomplete("NOTABLE_LINE_INDEX_CAP_RAW_SECTION_RETAINED")
            selected.append(dict(kind=candidate["kind"], header=candidate["header"],
                offset=rows[0][0], end_offset=last, **digest(section_raw),
                complete_section=True, raw_base64=base64.b64encode(section_raw).decode("ascii"),
                start_local=candidate["start_local"], end_local=candidate["end_local"],
                exit_status=status[1] or status[2] or "NOT_LOGGED",
                notable_lines=notable[:MAX_NOTABLE_LINES], notable_line_count=len(notable)))
            total += size
            candidate = None
            continue
        else:
            end = END.fullmatch(text)
            if end:
                stamp = end[1] or end[2]
                try:
                    value = _stamp(stamp)
                except ValueError:
                    value = None
                if value is None or not candidate["start"] <= value <= upper:
                    incomplete("MATCHING_SECTION_END_OUTSIDE_ADMITTED_INTERVAL")
                    candidate = None
                    continue
                candidate.update(end=value, end_local=stamp)
            elif text.lstrip().startswith((">>>", "<<<")):
                incomplete("MATCHING_SECTION_WITH_UNKNOWN_FRAMING")
                candidate = None
                continue
        if last - rows[0][0] > MAX_SECTION_BYTES:
            incomplete("MATCHING_SECTION_SIZE_CAP")
            candidate = None
            continue
        rows.append(line)
    if candidate is not None:
        incomplete("MATCHING_SECTION_WITHOUT_COMPLETE_FOOTER")
    status = ("INCOMPLETE_READ_ONLY_OBSERVATION" if reasons else
              "COMPLETE_READ_ONLY_OBSERVATION" if selected else "UNOBSERVED_READ_ONLY_LOG")
    return dict(status=status, reasons=reasons or ([] if selected else ["NO_COMPLETE_MATCHING_SECTION"]),
        sections=selected, selected_bytes=total, selected_sections=len(selected),
        all_log_coverage="NOT_CLAIMED",
        selection_scope="EXACT_OWNED_REMOVAL_SECTIONS_INSIDE_ORIGINAL_CLEANUP_INTERVAL")


def observe(evidence, product, helpers, control_commit, driver, native_control, current_control):
    """Single admitted entry; no log path, device, OEM selector or retry option."""
    evidence = Path(evidence)
    record = dict(schema="resonance-owned-setupapi-removal-observation/1",
        status="UNOBSERVED_READ_ONLY_LOG", endpoint_cleanup_authority="UNCHANGED",
        original_cleanup_result_replaced=False, system_mutation="NOT_RUN",
        additional_native_commands="NOT_RUN", all_log_coverage="NOT_CLAIMED",
        sections=[], selected_sections=0, selected_bytes=0)
    try:
        admitted, originals, prepared = _admit(
            evidence, helpers, control_commit, driver, native_control, current_control)
        record.update(admitted)
        provenance = dict(symbolic_path=r"%SystemRoot%\INF\setupapi.dev.log")
        record["log"] = provenance
        raw = _read_system_log(prepared, provenance)
        parsed = parse_sections(raw, provenance, admitted["ownership"], admitted["window"])
        for name, (original, maximum, empty) in originals.items():
            require(native_control.original(evidence / name, maximum, allow_empty=empty) == original,
                    "An admitted original receipt changed during the fixed log observation.")
        record.update(parsed, original_receipts_rechecked=True)
    except (OSError, ValueError, KeyError, TypeError) as error:
        # The original ordinary-cleanup failure stays in its original receipt.
        # Do not emit arbitrary log bytes or unrelated exception path text.
        record.update(status="UNOBSERVED_READ_ONLY_LOG" if isinstance(error, FileNotFoundError)
                      or "log" not in record else "INCOMPLETE_READ_ONLY_OBSERVATION",
            reason=dict(type=type(error).__name__, code=getattr(error, "errno", None)),
            sections=[], selected_sections=0, selected_bytes=0)
        if type(error) is ValueError:
            record["reason"]["detail"] = str(error)[:256]
    raw_result = (json.dumps(record, ensure_ascii=True, allow_nan=False, indent=2) + "\n").encode("ascii")
    require(len(raw_result) <= MAX_RESULT_BYTES, "The bounded SetupAPI observation record exceeded its cap.")
    native_control.write_new(evidence / RESULT_PATH, record)
    return record
