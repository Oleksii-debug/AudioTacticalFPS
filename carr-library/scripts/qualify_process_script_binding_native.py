"""Finite native qualification of the separately pinned NVDA process observation.

Only the exact source gate, ordinary prerequisite preparation and owned process
caller may supply admission. This module does not install an application or
change device/privacy/trust policy. Its full original evidence is printed even
when optional Actions artifact storage is unavailable.
"""
from __future__ import annotations
import argparse
import base64
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha1, sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import sys
import traceback
import unittest
from uuid import uuid4

SOURCE = {
    "commit": "4bfac063d0cc2fc9040c71f0a7f68b8fd3aea37b",
    "tree": "af622ae60df72814afc2cc98bac634c9a7812992",
    "source_tree": "9207fb96499aad93f979c244e86d41a4e3c56dd0",
    "bootstrap_tree": "f0122ae5349f55ccf39137ca85961e230bfc2212",
}
GATE_BLOB = "f09f2a65ab465bd5241591265232c7ca3119995f"
MANIFEST_BLOB = "a2270059c9725297f5a0af8aeb2caae980544228"
CALLER_BLOB = "e051c893cb296a67b3c3e1f762043f6522969db1"
CONTROL = Path(__file__).resolve().parents[2]
GATE = CONTROL / "carr-library/scripts/qualify_process_script_binding_source.py"
MANIFEST = CONTROL / "carr-library/tests/res02_process_script_binding_source_cases.json"
PREREQUISITES = (
    "test_nvda_acceptance_evidence.py", "test_nvda_source_origin.py",
    "test_nvda_owned_research.py", "test_nvda_wasapi_binding.py",
    "test_windows_wasapi_capture.py", "test_windows_render_endpoints.py",
    "test_nvda_vbcable_receipt.py", "test_windows_prerequisite_command.py",
    "test_nvda_paired_audio.py",
)
CLAIMS = dict(application_build="NOT_RUN", application_install="NOT_RUN",
    semantic_listening="NOT_RUN", acoustic_text_identity="NOT_ESTABLISHED",
    physical_hearing="NOT_RUN", product_reader_acceptance="NOT_RUN",
    prior_endpoint_and_capture_failures="UNCHANGED")
MAX_JSON, MAX_WAV, CHUNK = 8 * 1024 * 1024, 16 * 1024 * 1024 + 1024, 6 * 1024
MAX_FRAME = 16 * 1024
COMMANDS = ("vbcable-kernel-0", "vbcable-kernel-1", "vbcable-kernel-2", "vbcable-kernel-3",
            "vbcable-install", "vbcable-remove-device", "vbcable-delete-package")
ORIGINALS = {
    "native/report.json": MAX_JSON, "native/nvda-events.ndjson": MAX_JSON,
    "native/observer-complete.json": 65536, "native/profile-before.ini": 65536,
    "native/profile-after.ini": 65536, "native/nvda.log": MAX_JSON,
    "native/owned-process.wav": MAX_WAV,
    "native-attempt.json": 65536, "family-settlement.json": 65536,
    "native.json": MAX_JSON, "prerequisites.json": MAX_JSON,
    "prerequisites-original.log": MAX_JSON, "control-contracts.json": MAX_JSON,
    "control-contracts-original.log": MAX_JSON, "cleanup-admission.json": MAX_JSON,
    "nvda-runtime.json": MAX_JSON, "nvda-audio.json": MAX_JSON,
    "nvda-render-endpoints.json": MAX_JSON, "nvda-portable-setup.log": MAX_JSON,
    "preparation.txt": MAX_JSON, "cleanup.txt": MAX_JSON,
    "vbcable-source-contracts.txt": MAX_JSON, "speaker-selection-source-contracts.txt": MAX_JSON,
    "devcon-contracts.txt": MAX_JSON, "devcon-contract.json": MAX_JSON,
    "dependencies.json": MAX_JSON, "pip-check.txt": MAX_JSON,
    "source-runtime.json": MAX_JSON, "source-inventory-before-prepare.txt": MAX_JSON,
    "source-inventory-final.txt": MAX_JSON,
    "source154/qualification.json": MAX_JSON, "source154/unittest-original.log": MAX_JSON,
    "vbcable-prerequisites/VBCABLE_Driver_Pack46.zip": 1324680,
    "vbcable-prerequisites/vbcable-cleanup-pending.json": MAX_JSON,
    **{"vbcable-prerequisites/" + command + suffix: MAX_JSON
       for command in COMMANDS for suffix in (".log", ".log.stderr", ".log.request.json", ".log.process.json")},
}
PHASES = ("identity", "source154", "control_contracts", "dependencies", "prerequisites",
          "driver_contracts", "wdk_contracts", "prepare", "native", "cleanup")

def require(value, message):
    if not value:
        raise ValueError(message)

def keep(first, error, label):
    if first is None:
        return error
    if error is not first:
        first.add_note(label + ": " + type(error).__name__ + ": " + str(error))
    return first

def blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()

def signature(value):
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns)

def original(path, maximum, *, allow_empty=False):
    path = Path(path)
    require(path.resolve(strict=True) == path and not path.is_symlink(),
            "The original evidence path is indirect or not canonical.")
    before = path.stat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and (0 if allow_empty else 1) <= before.st_size <= maximum,
            "An original file is absent, aliased, empty or oversized.")
    stream, first, raw = None, None, None
    try:
        stream = path.open("rb")
        require(signature(os.fstat(stream.fileno())) == signature(before),
                "The original reader identity changed.")
        raw = stream.read(maximum + 1)
        require(len(raw) == before.st_size
                and signature(path.stat()) == signature(before)
                == signature(os.fstat(stream.fileno())),
                "The original file changed while retained.")
    except BaseException as error:
        first = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                first = keep(first, error, "Original reader close")
    if first is not None:
        raise first
    return raw

def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate original JSON key.")
        result[key] = value
    return result

def decode(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))

def same(left, right):
    return json.dumps(left, sort_keys=True, ensure_ascii=True, allow_nan=False) == json.dumps(
        right, sort_keys=True, ensure_ascii=True, allow_nan=False)

def write_new(path, value):
    raw = (json.dumps(value, ensure_ascii=True, allow_nan=False, indent=2) + "\n").encode("ascii")
    stream, first = None, None
    try:
        stream = Path(path).open("xb")
        require(stream.write(raw) == len(raw), "The current receipt write was short.")
    except BaseException as error:
        first = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                first = keep(first, error, "Current receipt close")
    if first is not None:
        raise first
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest())

def load_file(path, name, expected=None):
    raw = original(path, 256 * 1024)
    require(expected is None or blob(raw) == expected, "An immutable source helper changed.")
    compile(raw, str(path), "exec", dont_inherit=True)
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, "The exact helper cannot load.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    # Execute the admitted bytes, without a second pathname read.
    exec(compile(raw, str(path), "exec", dont_inherit=True), module.__dict__)
    return module

def context(args):
    source = args.source.resolve(strict=True)
    evidence = args.evidence.resolve(strict=True)
    temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    require(sys.platform == "win32" and os.name == "nt"
            and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.environ.get("RUNNER_OS") == "Windows"
            and sys.version_info[:3] == (3, 11, 9) and sys.maxsize == 2**63 - 1
            and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode == 1,
            "Use the fixed isolated Windows host interpreter.")
    require(evidence.is_relative_to(temp) and evidence != temp
            and source != CONTROL and not evidence.is_relative_to(source)
            and not evidence.is_relative_to(CONTROL)
            and re.fullmatch(r"[0-9a-f]{40}", args.control_commit) is not None,
            "Use independent exact sources and current-run evidence.")
    require(not list(importlib.metadata.distributions(name="universal-research-library")),
            "An application distribution must not be installed.")
    gate = load_file(GATE, "_native_process_binding_source_gate", GATE_BLOB)
    identities = dict(control=gate.identity(CONTROL, {"commit": args.control_commit}),
                      source=gate.identity(source, SOURCE))
    return source, evidence, gate, identities

def require_source_gate(record, raw_log, manifest, gate_raw, control_commit):
    require(type(record) is dict and record.get("schema") == "carr-process-script-binding-portable-contracts/1"
            and record.get("status") == "PASS" and record.get("required_methods") == 154
            and same(record.get("tests"), dict(run=154, failures=0, errors=0, skipped=0,
                                              expected_failures=0, unexpected_successes=0)),
            "The complete actual source154 result did not pass.")
    require(record.get("identity_before") == record.get("identity_after")
            and record["identity_before"]["source"] == SOURCE
            and record["identity_before"]["control"]["commit"] == control_commit
            and record.get("driver_sha256") == sha256(gate_raw).hexdigest(),
            "The source154 receipt belongs to another source or controller.")
    require(record.get("original_log") == dict(bytes=len(raw_log), sha256=sha256(raw_log).hexdigest())
            and blob(gate_raw) == GATE_BLOB and manifest["source"] == SOURCE
            and manifest["required_methods"] == 154,
            "The source gate's original log or immutable controller differs.")
    expected = [dict(module=row["path"], required_methods=row["required_methods"],
                     test_methods=["_process_script_binding_portable_contracts_" + str(i) + "." + name
                                   for name in row["test_methods"]])
                for i, row in enumerate(manifest["modules"])]
    require(same(record.get("module_inventories"), expected)
            and sum(row["required_methods"] for row in expected) == 154
            and len(expected) == 6, "The source gate omitted or replaced a complete method inventory.")
    require(set(record.get("compiled_source_files", {})) == set(manifest["compile_files"])
            and len(manifest["compile_files"]) == 19,
            "The source gate omitted a complete compiled source file.")
    for row in manifest["modules"]:
        require(record["compiled_source_files"][row["path"]]["git_blob_sha1"] == row["git_blob_sha1"],
                "The source gate tested another module.")
    return dict(status="PASS", methods=154, original_log=record["original_log"])

def source_gate(evidence, gate, control_commit):
    manifest_raw = original(MANIFEST, 65536)
    require(blob(manifest_raw) == MANIFEST_BLOB, "The complete source manifest changed.")
    result = decode(original(evidence / "source154/qualification.json", MAX_JSON))
    log = original(evidence / "source154/unittest-original.log", MAX_JSON)
    return require_source_gate(result, log, decode(manifest_raw), original(GATE, 256 * 1024), control_commit)

def require_prerequisites(record, raw_log, control_commit):
    require(type(record) is dict and record.get("status") == "PASS"
            and record.get("source") == SOURCE and record.get("control") == control_commit
            and record.get("identity_before") == record.get("identity_after")
            and record["identity_before"]["source"] == SOURCE
            and record["identity_before"]["control"]["commit"] == control_commit
            and record.get("original_log") == dict(bytes=len(raw_log), sha256=sha256(raw_log).hexdigest())
            and record.get("modules") == list(PREREQUISITES)
            and same(record.get("tests"), dict(run=190, failures=0, errors=0, skipped=0,
                                              expected_failures=0, unexpected_successes=0)),
            "The complete current prerequisite source modules did not pass.")


def require_receiver_contracts(record, raw_log, control_commit):
    require(type(record) is dict and record.get("status") == "PASS"
            and record.get("source") == SOURCE and record.get("control") == control_commit
            and record.get("identity_before") == record.get("identity_after")
            and record["identity_before"]["source"] == SOURCE
            and record["identity_before"]["control"]["commit"] == control_commit
            and record.get("modules") == ["test_process_script_binding_native_control.py"]
            and same(record.get("tests"), dict(run=12, failures=0, errors=0, skipped=0,
                                              expected_failures=0, unexpected_successes=0))
            and record.get("original_log") == dict(bytes=len(raw_log), sha256=sha256(raw_log).hexdigest()),
            "The complete current native-controller source contracts did not pass.")

def family_receipt(report, attempt, report_raw):
    shutdown = report.get("nvda_shutdown", {})
    require(report.get("source_commit") == SOURCE["commit"]
            and report.get("process_family_owner") == "FIRST_PARTY_JOB_LIST_AT_CREATE_PROCESS"
            and type(report.get("owned_nvda_pid")) is int and report["owned_nvda_pid"] > 0
            and shutdown.get("owned_pid") == report["owned_nvda_pid"]
            and shutdown.get("owner") == "WINDOWS_JOB_PROCESS"
            and all(shutdown.get(name) is True for name in
                    ("retained_owner_settled", "whole_family_settled", "private_job_closed",
                     "original_leader_handle_closed"))
            and type(shutdown.get("pending_native_member_handles")) is int
            and shutdown["pending_native_member_handles"] == 0,
            "No positive current-source whole-family settlement witness exists.")
    return dict(schema=1, status="CURRENT_OWNED_FAMILY_SETTLED", attempt=dict(attempt),
                owned_nvda_pid=report["owned_nvda_pid"],
                original_report=dict(bytes=len(report_raw), sha256=sha256(report_raw).hexdigest()),
                shutdown=shutdown)

def require_cleanup_boundary(attempt, settled, report_raw, control_commit, run_id, run_attempt):
    require(type(attempt) is dict and set(attempt) == {"schema", "source", "control", "run_id",
            "run_attempt", "nonce", "caller_pid"} and type(attempt["schema"]) is int
            and attempt["schema"] == 1 and attempt["source"] == SOURCE
            and attempt["control"] == control_commit and attempt["run_id"] == run_id
            and attempt["run_attempt"] == run_attempt
            and type(attempt["nonce"]) is str and re.fullmatch(r"[0-9a-f]{32}", attempt["nonce"])
            and type(attempt["caller_pid"]) is int and attempt["caller_pid"] > 0,
            "The native attempt does not belong to this exact source/control/run.")
    require(type(settled) is dict and settled.get("status") == "CURRENT_OWNED_FAMILY_SETTLED"
            and same(settled.get("attempt"), attempt)
            and same(settled, family_receipt(decode(report_raw), attempt, report_raw)),
            "The retained family witness is absent, stale, partial or changed.")

def emit_frame(kind, value, stream=None):
    require(kind in ("PROCESS_SCRIPT_NATIVE_ORIGINAL", "PROCESS_SCRIPT_NATIVE_CHUNK",
                     "PROCESS_SCRIPT_NATIVE_ORIGINAL_INVENTORY", "PROCESS_SCRIPT_NATIVE_QUALIFICATION"),
            "An unknown primary frame kind is not admitted.")
    line = kind + " " + json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":")) + "\n"
    require(len(line.encode("ascii")) <= MAX_FRAME, "The complete original primary frame exceeds 16 KiB.")
    stream = sys.stdout if stream is None else stream
    first = None
    try:
        written = stream.write(line)
        require(type(written) is int and written == len(line), "The original primary frame write was short.")
    except BaseException as error:
        first = error
    finally:
        try:
            stream.flush()
        except BaseException as error:
            first = keep(first, error, "Original primary frame flush")
    if first is not None:
        raise first

def emit_original(name, raw):
    # final.json is emitted after the preceding original inventory, avoiding a
    # circular receipt hash. Every complete phase receipt also has byte frames.
    bound = MAX_JSON if name == "final.json" else ORIGINALS.get(name)
    require(bound is not None and type(raw) is bytes and len(raw) <= bound,
            "An original evidence leaf or byte count is unadmitted.")
    count = (len(raw) + CHUNK - 1) // CHUNK
    metadata = dict(path=name, bytes=len(raw), sha256=sha256(raw).hexdigest(), chunks=count)
    emit_frame("PROCESS_SCRIPT_NATIVE_ORIGINAL", metadata)
    for number in range(count):
        block = raw[number * CHUNK:(number + 1) * CHUNK]
        emit_frame("PROCESS_SCRIPT_NATIVE_CHUNK", dict(path=name, number=number,
                   data_base64=base64.b64encode(block).decode("ascii")))
    return metadata

def retain_originals(evidence):
    inventory, total = [], 0
    # Check the complete admitted inventory and bounds before emitting any payload.
    for name, bound in ORIGINALS.items():
        path = evidence / name
        if not path.exists():
            inventory.append(dict(path=name, status="ABSENT"))
            continue
        raw = original(path, bound, allow_empty=True)
        total += len(raw)
        require(total <= 64 * 1024 * 1024, "The complete original evidence exceeds its total bound.")
        inventory.append(dict(path=name, status="PRESENT", bytes=len(raw),
                              sha256=sha256(raw).hexdigest()))
    emit_frame("PROCESS_SCRIPT_NATIVE_ORIGINAL_INVENTORY", inventory)
    for row in inventory:
        if row["status"] == "PRESENT":
            raw = original(evidence / row["path"], ORIGINALS[row["path"]], allow_empty=True)
            require(row["bytes"] == len(raw) and row["sha256"] == sha256(raw).hexdigest(),
                    "An original leaf changed between inventory and emission.")
            emit_original(row["path"], raw)
    return inventory

def suite_names(suite):
    names = []
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            names.extend(suite_names(item))
        else:
            names.append(item.id())
    return names

def run_suite(source, evidence, modules, expected, name, record):
    first, stream, result = None, None, None
    record["modules"] = list(modules)
    try:
        stream = (evidence / (name + "-original.log")).open("x", encoding="utf-8", newline="\n")
        with redirect_stdout(stream), redirect_stderr(stream):
            paths = [source / "carr-library/tests/ui" / filename for filename in modules]
            # Compile all complete selected files before importing any of them.
            for path in paths:
                compile(original(path, 256 * 1024), str(path), "exec", dont_inherit=True)
            suite, inventories = unittest.TestSuite(), []
            for index, path in enumerate(paths):
                module = load_file(path, "_native_" + name.replace("-", "_") + "_" + str(index))
                selected = unittest.defaultTestLoader.loadTestsFromModule(module)
                names = suite_names(selected)
                require(len(names) == len(set(names)) and names,
                        "A complete source module is empty or duplicates test identities.")
                inventories.append(dict(path=path.name, methods=names))
                suite.addTests(selected)
            record["module_inventories"] = inventories
            require(suite.countTestCases() == expected
                    and len(suite_names(suite)) == len(set(suite_names(suite))),
                    "A complete source module inventory changed.")
            result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
            record["tests"] = dict(run=result.testsRun, failures=len(result.failures),
                errors=len(result.errors), skipped=len(result.skipped),
                expected_failures=len(result.expectedFailures),
                unexpected_successes=len(result.unexpectedSuccesses))
            require(record["tests"] == dict(run=expected, failures=0, errors=0, skipped=0,
                                            expected_failures=0, unexpected_successes=0),
                    "A required complete source suite failed or skipped a case.")
    except BaseException as error:
        first = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                first = keep(first, error, "Complete source log close")
        try:
            path = evidence / (name + "-original.log")
            if path.exists():
                raw = original(path, MAX_JSON, allow_empty=True)
                record["original_log"] = dict(bytes=len(raw), sha256=sha256(raw).hexdigest())
                sys.stdout.write(raw.decode("utf-8"))
                sys.stdout.flush()
        except BaseException as error:
            first = keep(first, error, "Complete source log output")
    if first is not None:
        raise first

def native(args, source, evidence, gate, record):
    record["source154"] = source_gate(evidence, gate, args.control_commit)
    require_receiver_contracts(decode(original(evidence / "control-contracts.json", MAX_JSON)),
                               original(evidence / "control-contracts-original.log", MAX_JSON), args.control_commit)
    require_prerequisites(decode(original(evidence / "prerequisites.json", MAX_JSON)),
                          original(evidence / "prerequisites-original.log", MAX_JSON), args.control_commit)
    caller = load_file(source / "carr-library/scripts/windows_nvda_process_loopback_smoke.py",
                       "_process_binding_native_caller", CALLER_BLOB)
    attempt = dict(schema=1, source=SOURCE, control=args.control_commit,
                   run_id=os.environ["GITHUB_RUN_ID"], run_attempt=os.environ["GITHUB_RUN_ATTEMPT"],
                   nonce=uuid4().hex, caller_pid=os.getpid())
    write_new(evidence / "native-attempt.json", attempt)
    first = None
    try:
        require(caller.main(["--nvda-receipt", str(evidence / "nvda-runtime.json"),
            "--source-commit", SOURCE["commit"], "--report", str(evidence / "native/report.json")]) == 0,
            "The exact native caller returned a failure.")
    except BaseException as error:
        first = error
    finally:
        # A killed caller cannot reach this path. A reported exit is insufficient:
        # only the same current-source positive private-job/family closure permits cleanup.
        try:
            report_raw = original(evidence / "native/report.json", MAX_JSON)
            report = decode(report_raw)
            closed = family_receipt(report, attempt, report_raw)
            write_new(evidence / "family-settlement.json", closed)
            record["family_settlement"] = closed
        except BaseException as error:
            first = keep(first, error, "Positive whole-family closure readmission")
    if first is not None:
        raise first
    record["native_observation"] = verify_native(source, evidence, caller, args.control_commit)

def require_activation_observation(record):
    """Re-admit the actual native operands without inferring them from success."""
    expected = dict(schema="resonance-process-loopback-activation/1",
        requested_apartment="COINIT_MULTITHREADED", requested_apartment_flag=0,
        device_interface=r"VAD\Process_Loopback",
        requested_interface="1cb9ad4c-dbfa-4c32-b178-c2f568a703b2",
        activation_attempted=True, activation_returned=True, direct_hresult=0,
        operation_returned=True, get_result_hresult=0, activation_result_hresult=0,
        activation_result_valid=True, native_cleanup_complete=True)
    require(type(record) is dict and set(record) == set(expected) | {"coinitialize_hresult", "callback"}
            and same({key: record.get(key) for key in expected}, expected)
            and type(record.get("coinitialize_hresult")) is int
            and record["coinitialize_hresult"] in (0, 1),
            "The actual native activation operands are absent, incomplete or unsuccessful.")
    callback = record["callback"]
    completed = dict(free_threaded_marshaler_hresult=0, completed_calls=1,
        completion_signalled=True, closed=True, remaining_references=0,
        query_overflow=0, error=None)
    require(type(callback) is dict and set(callback) == set(completed) | {"query_interfaces"}
            and same({key: callback.get(key) for key in completed}, completed),
            "The native completion/FTM owner did not settle with a complete observation.")
    queries = callback["query_interfaces"]
    require(type(queries) is list and len(queries) <= 32,
            "The complete actual query observation exceeds its finite bound.")
    for row in queries:
        require(type(row) is dict and set(row) == {"iid", "hresult", "route", "returned_interface"}
                and (row["iid"] is None or
                     (type(row["iid"]) is str and re.fullmatch(
                         r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", row["iid"])))
                and type(row["hresult"]) is int and 0 <= row["hresult"] < 2**32
                and row["route"] in ("CALLBACK_IDENTITY", "FREE_THREADED_MARSHALER",
                                     "NO_INTERFACE", "INVALID_ARGUMENT", "ERROR")
                and type(row["returned_interface"]) is bool,
                "An original native QI operand is absent, unbounded or mistyped.")
    # Windows need not issue QI for every supported interface. The source proves
    # the marker contract; this receipt preserves only queries actually observed.
    return record


def require_stream_setup_observation(record, capture):
    """Separate engine capacity metadata from the immutable copy/output budget."""
    raw_format = bytes.fromhex("0100020044ac000010b10200040010000000")
    expected_format = dict(kind="pcm", channels=2, sample_rate=44100,
        container_bits=16, valid_bits=16, block_align=4, channel_mask=0,
        waveformat_hex=raw_format.hex(), waveformat_sha256=sha256(raw_format).hexdigest())
    expected = dict(schema="resonance-process-loopback-stream-setup/1",
        share_mode=0, stream_flags=0x80060000,
        requested_buffer_duration_100ns=0, requested_periodicity_100ns=0,
        requested_format=expected_format,
        initialize_attempted=True, initialize_hresult=0,
        get_buffer_size_attempted=True, get_buffer_size_hresult=0,
        get_buffer_size_result_valid=True, engine_capacity_used_as_copy_size=False,
        maximum_packet_frames=88200, maximum_packet_bytes=352800,
        native_cleanup_complete=True)
    require(type(record) is dict
            and set(record) == set(expected) | {"reported_engine_capacity_frames"}
            and same({key: record.get(key) for key in expected}, expected)
            and type(record.get("reported_engine_capacity_frames")) is int
            and 0 <= record["reported_engine_capacity_frames"] < 2**32,
            "The actual process stream operands or independent fixed copy budget differ.")
    require(type(capture) is dict and same(capture.get("format"), expected_format)
            and type(capture.get("maximum_audio_bytes")) is int
            and 1 <= capture["maximum_audio_bytes"] <= 16 * 1024 * 1024
            and type(capture.get("maximum_seconds")) in (int, float)
            and .25 <= capture["maximum_seconds"] <= 30
            and type(capture.get("audio_bytes")) is int
            and 0 < capture["audio_bytes"] <= capture["maximum_audio_bytes"]
            and type(capture.get("packets")) is list and capture["packets"],
            "The current capture format, output budget or bounded packets are absent.")
    for packet in capture["packets"]:
        require(type(packet) is dict and type(packet.get("frames")) is int
                and 0 < packet["frames"] <= record["maximum_packet_frames"]
                and packet["frames"] * 4 <= min(record["maximum_packet_bytes"],
                                               capture["maximum_audio_bytes"]),
                "An original process packet exceeds the unchanged PCM copy budget.")
    return record


def verify_native(source, evidence, caller, control_commit):
    raw = original(evidence / "native/report.json", MAX_JSON)
    report = decode(raw)
    require(report.get("status") == "SCRIPT_SYNTH_PROCESS_PCM_OBSERVED"
            and report.get("source_commit") == SOURCE["commit"]
            and report.get("semantic_listening") == "NOT_RUN"
            and report.get("acoustic_text_identity") == "NOT_ESTABLISHED"
            and report.get("physical_hearing") == "NOT_RUN"
            and report.get("product_reader_acceptance") == "NOT_RUN",
            "The native caller did not establish the scoped machine observation.")
    attempt = decode(original(evidence / "native-attempt.json", 65536))
    closed = decode(original(evidence / "family-settlement.json", 65536))
    require_cleanup_boundary(attempt, closed, raw, control_commit,
                             os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"])
    require(report.get("target_pid") == attempt["caller_pid"]
            and report["nvda_shutdown"].get("status") == "PASS"
            and report["nvda_shutdown"].get("forced_leader_termination") is False
            and type(report["nvda_shutdown"].get("settled_exit_code")) is int
            and report["nvda_shutdown"]["settled_exit_code"] == 0
            and report.get("process_capture", {}).get("caller_family_owner") == "CREATION_TIME_PRIVATE_WINDOWS_JOB",
            "The actual owner/caller/capture/normal shutdown differs.")
    activation = require_activation_observation(report.get("process_capture", {}).get("activation"))
    stream_setup = require_stream_setup_observation(
        report["process_capture"].get("native_stream_setup"), report["process_capture"])
    reader = caller.load_source("windows_nvda_reader_smoke")
    prepared = decode(original(evidence / "nvda-runtime.json", MAX_JSON))
    reader.validate_runtime_receipt(prepared)
    require(same(report.get("nvda_runtime"), prepared)
            and same(report.get("selected_existing_render_endpoint"), reader.selected_render_endpoint(prepared)),
            "The native runtime or selected original route differs from its current preparation.")
    contracts = caller.load_source("nvda_process_loopback_evidence")
    events_raw = original(evidence / "native/nvda-events.ndjson", MAX_JSON)
    events = caller.read_events(evidence / "native/nvda-events.ndjson", complete=True)
    completion_raw = original(evidence / "native/observer-complete.json", 65536)
    completion_row = decode(completion_raw)
    completion = dict(record=completion_row, transcript=events_raw,
        session_nonce=report["closed_observer"]["session_nonce"],
        observer_path=str(evidence / "native/private/nvda-profile/scratchpad/globalPlugins/processLoopbackEvidence/observer.py"))
    focus_admission = caller.require_focus_admission(report, events)
    wav = original(evidence / "native/owned-process.wav", MAX_WAV)
    value = contracts.bind_interval(report["process_capture"], events, wav,
        nvda_pid=report["owned_nvda_pid"], target_pid=report["target_pid"], hwnd=report["edit_hwnd"],
        source=report["source_text"], marker=report["spoken_marker"],
        after_sequence=report["after_sequence"], expected_origins=report["selected_code_origins"],
        gesture_window={key: report["keyboard"][key] for key in ("before_qpc", "after_qpc")},
        completion=completion)
    require(same(value, report.get("binding")), "The stored binding differs from the full original readmission.")
    closed_observer = contracts.observer_completion(completion, events, report["owned_nvda_pid"], report["target_pid"])
    require(same(closed_observer, report["closed_observer"]),
            "The closed observer receipt differs from the complete original witness.")
    for name, key in (("profile-before.ini", "profile_before"), ("profile-after.ini", "profile_after"),
                      ("nvda-events.ndjson", "original_transcript"),
                      ("observer-complete.json", "original_observer_completion")):
        item = original(evidence / "native" / name, MAX_JSON)
        require(report.get(key) == dict(bytes=len(item), sha256=sha256(item).hexdigest()),
                "A complete original profile/transcript/witness changed.")
    profile = evidence / "native/private/nvda-profile"
    observer_path = profile / "scratchpad/globalPlugins/processLoopbackEvidence/observer.py"
    endpoint = report["selected_existing_render_endpoint"]["endpoint_id"]
    ready = next(row for row in events if row.get("kind") == "ready")
    before = caller.check_configuration(ready, profile=profile, observer=observer_path, output_device=endpoint)
    after = caller.check_configuration(events[-1], profile=profile, observer=observer_path, output_device=endpoint)
    require(same(before, after) and same(before, report.get("configuration_before"))
            and same(after, report.get("configuration_after")),
            "Critical actual NVDA configuration changed.")
    return dict(status=value["status"], report=dict(bytes=len(raw), sha256=sha256(raw).hexdigest()),
                binding=value, profile_bytes_unchanged=report["profile_bytes_unchanged"],
                family_settlement=closed, activation=activation, stream_setup=stream_setup,
                focus_admission=focus_admission, **CLAIMS)

def cleanup_admission(args, evidence, record):
    attempt_path = evidence / "native-attempt.json"
    if not attempt_path.exists():
        require(not (evidence / "family-settlement.json").exists(),
                "A stale family receipt exists without this attempt.")
        record["native_attempt"] = "NOT_ENTERED"
        return
    attempt = decode(original(attempt_path, 65536))
    settled = decode(original(evidence / "family-settlement.json", 65536))
    raw = original(evidence / "native/report.json", MAX_JSON)
    require_cleanup_boundary(attempt, settled, raw, args.control_commit,
                             os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"])
    record["family_settlement"] = settled

def final(args, source, evidence, gate, record):
    record["outcomes"] = {name: os.environ.get("OUTCOME_" + name.upper(), "absent") for name in PHASES}
    require(all(value == "success" for value in record["outcomes"].values()),
            "A required source, preparation, native observation or owned cleanup phase failed.")
    record["source154"] = source_gate(evidence, gate, args.control_commit)
    require_receiver_contracts(decode(original(evidence / "control-contracts.json", MAX_JSON)),
                               original(evidence / "control-contracts-original.log", MAX_JSON), args.control_commit)
    require_prerequisites(decode(original(evidence / "prerequisites.json", MAX_JSON)),
                          original(evidence / "prerequisites-original.log", MAX_JSON), args.control_commit)
    caller = load_file(source / "carr-library/scripts/windows_nvda_process_loopback_smoke.py",
                       "_process_binding_final_caller", CALLER_BLOB)
    record["native_observation"] = verify_native(source, evidence, caller, args.control_commit)
    reader = caller.load_source("windows_nvda_reader_smoke")
    prepared = decode(original(evidence / "nvda-runtime.json", MAX_JSON))
    reader.validate_runtime_receipt(prepared)
    audio = decode(original(evidence / "nvda-audio.json", MAX_JSON))
    reader.validate_audio_receipt(audio, prepared)
    require(audio.get("source_commit") == SOURCE["commit"]
            and audio.get("run_id") == os.environ["GITHUB_RUN_ID"]
            and audio.get("run_attempt") == os.environ["GITHUB_RUN_ATTEMPT"]
            and audio.get("status") == audio.get("cleanup") == audio.get("kernel_policy_status") == "PASS"
            and audio.get("preparation") == "ordinary_signed_vbcable_pack46_x64_driver"
            and audio.get("trust_store_changes") == audio.get("default_audio_route_changes") == "NOT_RUN",
            "The current owned ordinary endpoint preparation/cleanup is incomplete.")
    require(len(audio.get("kernel_verifications", ())) == 4,
            "All four unchanged kernel/member checks are required.")
    commands = [row["result"] for row in audio["kernel_verifications"]] + [
        audio["installation"], audio["device_removal"], audio["package_removal"]]
    for command in commands:
        require(command["exit_code"] == 0
                and command["owner"]["owned_family_cleanup"] == "SETTLED"
                and command["owner"]["source_commit"] == SOURCE["commit"],
                "A prerequisite command or its exact native owner failed.")
        for item in (command["stdout"], command["stderr"], command["owner"]["request"], command["owner"]["receipt"]):
            name = "vbcable-prerequisites/" + Path(item["path"]).name
            require(name in ORIGINALS, "A prerequisite original is outside the fixed inventory.")
            raw = original(evidence / name, ORIGINALS[name], allow_empty=True)
            require(item["bytes"] == len(raw) and item["sha256"] == sha256(raw).hexdigest(),
                    "A prerequisite command original changed.")
    cable = reader.vbcable_support()
    archive = original(evidence / "vbcable-prerequisites/VBCABLE_Driver_Pack46.zip", cable.ARCHIVE_BYTES)
    require(len(archive) == cable.ARCHIVE_BYTES and sha256(archive).hexdigest() == cable.ARCHIVE_SHA256,
            "The fixed original ordinary driver archive changed.")
    record["owned_endpoint_cleanup"] = "PASS"
    record["status"] = "SCRIPT_SYNTH_PROCESS_PCM_OBSERVED_WITH_OWNED_CLEANUP"

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", required=True, choices=("control-contracts", "prerequisites", "native", "cleanup-admission", "final"))
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--control-commit", required=True)
    args = parser.parse_args(argv)
    record = dict(schema=1, status="FAIL", phase=args.phase, source=SOURCE,
                  control=args.control_commit, **CLAIMS)
    first, source, evidence, gate = None, None, args.evidence.resolve(), None
    try:
        source, evidence, gate, before = context(args)
        record["identity_before"] = before
        if args.phase == "control-contracts":
            run_suite(CONTROL, evidence, ("test_process_script_binding_native_control.py",), 12, "control-contracts", record)
        elif args.phase == "prerequisites":
            run_suite(source, evidence, PREREQUISITES, 190, "prerequisites", record)
        elif args.phase == "native":
            native(args, source, evidence, gate, record)
        elif args.phase == "cleanup-admission":
            cleanup_admission(args, evidence, record)
        elif args.phase == "final":
            final(args, source, evidence, gate, record)
        if record["status"] == "FAIL":
            record["status"] = "PASS"
    except BaseException as error:
        first = error
        record["traceback"] = traceback.format_exc()
    finally:
        if gate is not None:
            try:
                record["identity_after"] = dict(control=gate.identity(CONTROL, {"commit": args.control_commit}),
                                                source=gate.identity(source, SOURCE))
                require(record["identity_before"] == record["identity_after"],
                        "The exact source changed during the controlled phase.")
            except BaseException as error:
                first = keep(first, error, "Final source identity")
        if args.phase == "final":
            try:
                record["original_evidence"] = retain_originals(evidence)
            except BaseException as error:
                first = keep(first, error, "Complete original primary retention")
    if first is not None:
        record.update(status="FAIL", error=type(first).__name__ + ": " + str(first),
                      secondary_notes=list(getattr(first, "__notes__", ())))
    receipt, complete = None, False
    try:
        path = evidence / (args.phase + ".json")
        receipt = write_new(path, record)
        raw = original(path, MAX_JSON)
        require(receipt == dict(bytes=len(raw), sha256=sha256(raw).hexdigest()),
                "The complete phase receipt changed before primary retention.")
        emit_original(path.name, raw)
        complete = True
    except BaseException as error:
        first = keep(first, error, "Complete phase receipt retention")
    # A receipt's full JSON may be larger than one safe log line. Only this
    # bounded completion summary is single-line; exact full bytes precede it.
    summary = dict(schema=1, phase=args.phase,
        status="FAIL" if first is not None else record["status"],
        source=SOURCE, control=args.control_commit,
        receipt=receipt, complete_original_receipt_emitted=complete, **CLAIMS)
    if first is not None:
        summary["error"] = (type(first).__name__ + ": " + str(first))[:256]
        summary["secondary_notes"] = [str(note)[:128] for note in getattr(first, "__notes__", ())[:4]]
    try:
        emit_frame("PROCESS_SCRIPT_NATIVE_QUALIFICATION", summary)
    except BaseException as error:
        first = keep(first, error, "Phase primary completion output")

    if first is not None:
        raise first
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
