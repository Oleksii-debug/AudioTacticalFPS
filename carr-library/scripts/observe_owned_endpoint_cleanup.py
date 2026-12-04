"""Bounded read-only observations for one already-owned endpoint cleanup.

Only a literal exact-device PnP relations query and an exact-service SCM query
are constructed. Their output never grants removal authority. The existing
preparer and its ordinary removal/absence deadline remain unchanged.
"""
from __future__ import annotations

import ctypes as C
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
import traceback

MAX_STREAM, COMMAND_SECONDS = 65536, 5.0
MODES = ("device-relations", "service-after-refusal")


def require(value, message):
    if not value:
        raise ValueError(message)


def keep(first, error, label):
    if first is None:
        return error
    if error is not first and len(getattr(first, "__notes__", ())) < 16:
        first.add_note(label + ": " + repr(error))
    return first


def query_spec(mode, audio, prepared, reader, helpers, run_id, run_attempt):
    require(mode in MODES, "Only the two fixed read-only owned-endpoint observations are admitted.")
    reader.validate_runtime_receipt(prepared)
    reader.validate_audio_receipt(audio, prepared)
    original = prepared["audio_endpoint"]
    require(audio.get("preparation") == "ordinary_signed_vbcable_pack46_x64_driver"
            and audio.get("source_commit") == original.get("source_commit") == helpers["commit"]
            and audio.get("run_id") == prepared.get("run_id") == run_id
            and audio.get("run_attempt") == prepared.get("run_attempt") == run_attempt
            and audio.get("work_directory") == original.get("work_directory")
            and audio.get("initial_state") == "ABSENT" and audio.get("install_started") is True
            and audio.get("ownership") == original.get("ownership"),
            "A diagnostic cannot adopt stale, partial, foreign or changed endpoint ownership.")
    owned = original["ownership"]
    device, service = owned.get("device_id"), owned.get("service")
    require(type(device) is str and re.fullmatch(r"ROOT\\MEDIA\\[0-9A-Fa-f]{4}", device) is not None
            and service == "VBAudioVACMME"
            and audio.get("device_ids") == [device]
            and type(audio.get("initial_device_ids")) is list and device not in audio["initial_device_ids"],
            "The read-only query needs the one exact newly-owned device and service.")
    if mode == "device-relations":
        require(audio.get("status") == "PASS" and audio.get("device_removal") is None
                and audio.get("package_removal") is None
                and audio.get("cleanup") not in ("PASS", "FAIL", "PASS_NO_INSTALL"),
                "Relations may be observed only before this ordinary removal attempt.")
        return dict(mode=mode, executable="pnputil.exe",
                    arguments=["/enum-devices", "/instanceid", device, "/relations"],
                    ownership=dict(device_id=device, service=service),
                    timeout_seconds=COMMAND_SECONDS, max_stdout_bytes=MAX_STREAM,
                    max_stderr_bytes=MAX_STREAM, maximum_attempts=1,
                    authority="READ_ONLY_NO_REMOVAL_AUTHORITY")
    require(audio.get("cleanup") == "FAIL" and type(audio.get("cleanup_error")) is str
            and 0 < len(audio["cleanup_error"]) <= 1024 * 1024,
            "The SCM query requires the preserved original ordinary-cleanup refusal.")
    return dict(mode=mode, executable="sc.exe", arguments=["queryex", service],
                ownership=dict(device_id=device, service=service),
                original_cleanup_status="FAIL", original_cleanup_error=audio["cleanup_error"],
                timeout_seconds=COMMAND_SECONDS, max_stdout_bytes=MAX_STREAM,
                max_stderr_bytes=MAX_STREAM, maximum_attempts=1,
                authority="READ_ONLY_NO_REMOVAL_AUTHORITY")


def system_executable(name):
    require(os.name == "nt" and sys.platform == "win32" and name in ("pnputil.exe", "sc.exe"),
            "Use a fixed native Windows system query.")
    kernel = C.WinDLL("kernel32", use_last_error=True)
    get_directory = kernel.GetSystemDirectoryW
    get_directory.argtypes, get_directory.restype = [C.c_wchar_p, C.c_uint32], C.c_uint32
    buffer = C.create_unicode_buffer(32768)
    count = get_directory(buffer, len(buffer))
    require(0 < count < len(buffer), "The native system directory observation failed.")
    directory = Path(buffer.value).resolve(strict=True)
    require(directory.name.casefold() == "system32" and directory.is_absolute(),
            "The native system query directory differs.")
    path = directory / name
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and not path.is_symlink()
            and not getattr(before, "st_file_attributes", 0) & 0x400
            and path.resolve(strict=True) == path and 0 < before.st_size <= 8 * 1024 * 1024,
            "The fixed system query executable is absent, indirect or oversized.")
    return path.resolve(strict=True)


def settled(process, family):
    if os.name == "nt":
        require(type(process) is family.jobs.JobProcess,
                "The diagnostic command must retain its exact creation-time private job.")
        with process._cleanup_lock:
            return (getattr(process, "_carr_family_quiescent", False) is True
                    and process._job is None
                    and process._process.hProcess is None and process._process.hThread is None
                    and not process._members and not process._verified_members)
    require(type(process) is subprocess.Popen, "Portable contracts require their actual owned fixture process.")
    return process.poll() is not None and getattr(process, "_carr_family_quiescent", False) is True


def stop_retained(process, family, record, first):
    if process is None:
        record["family_settlement"] = "NO_RETURNED_PROCESS_OWNER"
        return first
    while True:
        try:
            if settled(process, family):
                break
            require(family.process.stop_owned_process(process) is True,
                    "The exact diagnostic family did not positively settle.")
        except BaseException as error:
            first = keep(first, error, "Retained read-only diagnostic family")
    record.update(family_settlement="SETTLED", owned_pid=process.pid,
                  settled_exit_code=process.returncode)
    return first


def execute(command, work, family, record, *, seconds=COMMAND_SECONDS):
    """Use the same reviewed owner, with regular private streams and no shell."""
    require(type(command) is list and 1 <= len(command) <= 8
            and all(type(item) is str and 0 < len(item) <= 4096 and "\0" not in item for item in command)
            and Path(command[0]).is_absolute()
            and type(seconds) in (int, float) and 0 < seconds <= COMMAND_SECONDS,
            "The fixed read-only command vector or budget differs.")
    work = Path(work)
    work.mkdir()
    first, process = None, None
    streams, observed = {}, {}
    record.update(status="FAIL", attempts=1, family_settlement="NOT_CONFIRMED",
                  stdout_complete=False, stderr_complete=False)
    try:
        for name in ("stdout", "stderr"):
            streams[name] = (work / (name + ".spool")).open("x+b")
        started = time.monotonic()
        try:
            process = family.process.start_owned_process(command, cwd=work, env=dict(os.environ),
                stdout=streams["stdout"], stderr=streams["stderr"])
            record["owned_pid"] = process.pid
            while True:
                counts = {name: os.fstat(stream.fileno()).st_size for name, stream in streams.items()}
                require(all(0 <= count <= MAX_STREAM for count in counts.values()),
                        "The read-only command exceeded its fixed complete-output budget.")
                require(time.monotonic() - started <= seconds,
                        "The read-only command exceeded its fixed execution budget.")
                if process.poll() is not None:
                    record["exit_code"] = process.returncode
                    break
                try:
                    process.wait(timeout=.02)
                except subprocess.TimeoutExpired:
                    pass
        except BaseException as error:
            first = error
        finally:
            first = stop_retained(process, family, record, first)
            record["elapsed_seconds"] = time.monotonic() - started
        # Read only after the actual command family is quiet. An overflow
        # preserves a bounded original prefix and explicitly refuses completeness.
        for name, stream in streams.items():
            count = os.fstat(stream.fileno()).st_size
            stream.seek(0)
            raw = stream.read(min(count, MAX_STREAM))
            require(len(raw) == min(count, MAX_STREAM), "A settled original diagnostic stream changed.")
            observed[name] = raw
            complete = count <= MAX_STREAM
            record[name + "_complete"] = complete
            record[name] = dict(observed_total_bytes=count, retained_bytes=len(raw),
                                sha256=sha256(raw).hexdigest(), complete=complete)
            if not complete:
                first = keep(first, ValueError("The " + name + " original exceeds its fixed bound."),
                             "Incomplete read-only diagnostic original")
        if first is None:
            record["status"] = "COMPLETE_READ_ONLY_OBSERVATION"
    except BaseException as error:
        first = keep(first, error, "Read-only command original retention")
    finally:
        # start_owned_process retains pending constructor cleanup internally;
        # an acquired process remains here until all original handles close.
        if process is not None and record["family_settlement"] != "SETTLED":
            first = stop_retained(process, family, record, first)
        for stream in streams.values():
            try:
                stream.close()
            except BaseException as error:
                first = keep(first, error, "Read-only diagnostic stream close")
        if first is not None:
            record["status"] = "INCOMPLETE_READ_ONLY_OBSERVATION"
            record["error"] = "".join(traceback.format_exception(first))
    return observed


def observe(mode, evidence, product, helpers, control_commit, driver, native_control):
    """Called after the original cleanup-admission phase by the new controller."""
    evidence = Path(evidence)
    caller = driver.load_exact(Path(helpers) / "carr-library/scripts/windows_nvda_process_loopback_smoke.py",
                              "_current_product_readonly_caller", driver.CALLER_BLOB)
    reader = caller.load_source("windows_nvda_reader_smoke")
    capture = caller.load_source("windows_process_loopback")
    family = capture.owned_job_support()
    attempt = native_control.decode(native_control.original(evidence / "native-attempt.json", 65536))
    family_receipt = native_control.decode(native_control.original(evidence / "family-settlement.json", 65536))
    report_raw = native_control.original(evidence / "native/report.json", driver.MAX_REPORT)
    native_control.require_cleanup_boundary(attempt, family_receipt, report_raw,
        control_commit, os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"])
    report = native_control.decode(report_raw)
    require(report.get("product") == driver.PRODUCT and report.get("helpers") == driver.HELPERS,
            "A diagnostic requires this exact current-product attempt.")
    prepared_raw = native_control.original(evidence / "nvda-runtime.json", driver.MAX_REPORT)
    audio_raw = native_control.original(evidence / "nvda-audio.json", driver.MAX_REPORT)
    prepared, audio = native_control.decode(prepared_raw), native_control.decode(audio_raw)
    spec = query_spec(mode, audio, prepared, reader, driver.HELPERS,
                      os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"])
    record = dict(schema="resonance-readonly-owned-endpoint-observation/1", status="FAIL",
        product=driver.PRODUCT, helpers=driver.HELPERS, control=control_commit,
        run_id=os.environ["GITHUB_RUN_ID"], run_attempt=os.environ["GITHUB_RUN_ATTEMPT"],
        request=spec, native_report=dict(bytes=len(report_raw), sha256=sha256(report_raw).hexdigest()),
        original_audio=dict(bytes=len(audio_raw), sha256=sha256(audio_raw).hexdigest()),
        original_preparation=dict(bytes=len(prepared_raw), sha256=sha256(prepared_raw).hexdigest()),
        endpoint_cleanup_authority="UNCHANGED", original_cleanup_status=audio.get("cleanup", "NOT_ENTERED"))
    directory = evidence / "readonly-endpoint"
    directory.mkdir(exist_ok=True)
    first, streams = None, {}
    try:
        record["original_audio_file"] = dict(path=mode + ".audio.json",
            **caller.write_new(directory / (mode + ".audio.json"), audio_raw))
        executable = system_executable(spec["executable"])
        request = dict(spec, executable=str(executable))
        request_raw = (json.dumps(request, ensure_ascii=True, allow_nan=False, indent=2) + "\n").encode("ascii")
        record["request_file"] = caller.write_new(directory / (mode + ".request.json"), request_raw)
        record["request_file"]["path"] = mode + ".request.json"
        with caller.held_file(executable, 8 * 1024 * 1024) as executable_record:
            record["system_executable"] = dict(path=str(executable), **executable_record)
            # Every private owner source stays admitted through positive command settlement.
            from contextlib import ExitStack
            with ExitStack() as retained:
                for item in family.records:
                    retained.enter_context(caller.held_file(Path(helpers) / "carr-library" / item["path"],
                        256 * 1024, {key: item[key] for key in ("bytes", "sha256")}))
                record["process_family_sources"] = list(family.records)
                streams = execute([str(executable), *spec["arguments"]],
                                  directory / (mode + "-work"), family, record)
    except BaseException as error:
        first = error
        record["status"] = "INCOMPLETE_READ_ONLY_OBSERVATION"
        record["error"] = "".join(traceback.format_exception(error))
    for name in ("stdout", "stderr"):
        try:
            raw = streams.get(name, b"")
            require(type(raw) is bytes and len(raw) <= MAX_STREAM, "A diagnostic original exceeds its fixed cap.")
            saved = caller.write_new(directory / (mode + "." + name + ".bin"), raw)
            record[name + "_original"] = dict(path=mode + "." + name + ".bin", **saved)
            if name not in streams:
                record[name + "_complete"] = False
        except BaseException as error:
            first = keep(first, error, "Read-only diagnostic original write")
    if first is not None:
        record["status"] = "INCOMPLETE_READ_ONLY_OBSERVATION"
        record.setdefault("error", "".join(traceback.format_exception(first)))
    native_control.write_new(directory / (mode + ".json"), record)
    # Nonzero system query exits and incomplete observations are data. They
    # never replace the preserved original native/ordinary-cleanup failure.
    return record
