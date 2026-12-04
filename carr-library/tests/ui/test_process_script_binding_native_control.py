"""Inert source contracts for the separate native receiver, never native/audio proof."""
from __future__ import annotations

from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
PATH = ROOT / "carr-library/scripts/qualify_process_script_binding_native.py"
spec = importlib.util.spec_from_file_location("_process_native_control_contract", PATH)
control = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = control
spec.loader.exec_module(control)
CONTROL = "a" * 40
RUN, ATTEMPT = "123456", "2"


def gate_fixture():
    manifest = json.loads(control.MANIFEST.read_text(encoding="utf-8"))
    gate_raw = control.GATE.read_bytes()
    raw_log = b"explicit inert complete source receipt fixture\n"
    identities = dict(source=dict(control.SOURCE), control=dict(commit=CONTROL))
    inventories = [dict(module=row["path"], required_methods=row["required_methods"],
        test_methods=["_process_script_binding_portable_contracts_" + str(index) + "." + name
                      for name in row["test_methods"]])
        for index, row in enumerate(manifest["modules"])]
    files = {name: dict(git_blob_sha1="b" * 40) for name in manifest["compile_files"]}
    for row in manifest["modules"]:
        files[row["path"]]["git_blob_sha1"] = row["git_blob_sha1"]
    record = dict(schema="carr-process-script-binding-portable-contracts/1", status="PASS",
        required_methods=149, tests=dict(run=149, failures=0, errors=0, skipped=0,
            expected_failures=0, unexpected_successes=0),
        identity_before=deepcopy(identities), identity_after=deepcopy(identities),
        driver_sha256=sha256(gate_raw).hexdigest(), compiled_source_files=files,
        module_inventories=inventories,
        original_log=dict(bytes=len(raw_log), sha256=sha256(raw_log).hexdigest()))
    return record, raw_log, manifest, gate_raw


def prerequisite_fixture():
    raw = b"explicit inert prerequisite receipt fixture\n"
    identity = dict(source=dict(control.SOURCE), control=dict(commit=CONTROL))
    value = dict(status="PASS", source=dict(control.SOURCE), control=CONTROL,
        identity_before=deepcopy(identity), identity_after=deepcopy(identity),
        modules=list(control.PREREQUISITES),
        tests=dict(run=190, failures=0, errors=0, skipped=0,
                   expected_failures=0, unexpected_successes=0),
        original_log=dict(bytes=len(raw), sha256=sha256(raw).hexdigest()))
    return value, raw


def family_fixture():
    attempt = dict(schema=1, source=dict(control.SOURCE), control=CONTROL,
                   run_id=RUN, run_attempt=ATTEMPT, nonce="c" * 32, caller_pid=222)
    report = dict(source_commit=control.SOURCE["commit"], owned_nvda_pid=111, target_pid=222,
        process_family_owner="FIRST_PARTY_JOB_LIST_AT_CREATE_PROCESS",
        nvda_shutdown=dict(owner="WINDOWS_JOB_PROCESS", owned_pid=111,
            retained_owner_settled=True, whole_family_settled=True, private_job_closed=True,
            original_leader_handle_closed=True, pending_native_member_handles=0,
            settled_exit_code=0, forced_leader_termination=False, status="PASS"))
    raw = json.dumps(report, ensure_ascii=True).encode("ascii")
    return attempt, report, raw


class ProcessNativeControlContracts(unittest.TestCase):
    def test_complete_source149_requires_original_logs_all_methods_and_zero_skips(self):
        record, raw, manifest, driver = gate_fixture()
        self.assertEqual(control.require_source_gate(record, raw, manifest, driver, CONTROL)["methods"], 149)
        changes = [
            lambda x: x.update(status="FAIL"),
            lambda x: x.update(required_methods=148),
            lambda x: x["tests"].update(run=148),
            lambda x: x["tests"].update(failures=1),
            lambda x: x["tests"].update(errors=1),
            lambda x: x["tests"].update(skipped=1),
            lambda x: x["tests"].update(expected_failures=1),
            lambda x: x["tests"].update(unexpected_successes=1),
            lambda x: x["tests"].update(failures=False),
            lambda x: x["module_inventories"].pop(),
            lambda x: x["module_inventories"][0]["test_methods"].pop(),
            lambda x: x["module_inventories"][1]["test_methods"].__setitem__(
                0, x["module_inventories"][1]["test_methods"][1]),
        ]
        for change in changes:
            value = deepcopy(record)
            change(value)
            with self.subTest(change=repr(change)), self.assertRaises(ValueError):
                control.require_source_gate(value, raw, manifest, driver, CONTROL)
        with self.assertRaises(ValueError):
            control.require_source_gate(record, raw + b"changed", manifest, driver, CONTROL)

    def test_source149_compilation_and_immutable_identity_cannot_be_rebound_by_a_receipt(self):
        record, raw, manifest, driver = gate_fixture()
        for change in (
            lambda x: x["identity_after"]["source"].update(commit="d" * 40),
            lambda x: x["identity_before"]["control"].update(commit="d" * 40),
            lambda x: x["compiled_source_files"].pop(manifest["compile_files"][0]),
            lambda x: x["compiled_source_files"][manifest["modules"][0]["path"]].update(git_blob_sha1="d" * 40),
            lambda x: x.update(driver_sha256="d" * 64),
        ):
            value = deepcopy(record)
            change(value)
            with self.subTest(change=repr(change)), self.assertRaises(ValueError):
                control.require_source_gate(value, raw, manifest, driver, CONTROL)
        changed = deepcopy(manifest)
        changed["source"]["commit"] = "d" * 40
        with self.assertRaises(ValueError):
            control.require_source_gate(record, raw, changed, driver, CONTROL)
        with self.assertRaises(ValueError):
            control.require_source_gate(record, raw, manifest, driver + b"\n", CONTROL)

    def test_prerequisites_require_all_nine_complete_modules_and_their_actual_original_log(self):
        record, raw = prerequisite_fixture()
        control.require_prerequisites(record, raw, CONTROL)
        receiver = deepcopy(record)
        receiver["modules"] = ["test_process_script_binding_native_control.py"]
        receiver["tests"]["run"] = 12
        control.require_receiver_contracts(receiver, raw, CONTROL)
        for change in (
            lambda x: x["tests"].update(run=11),
            lambda x: x["tests"].update(skipped=1),
            lambda x: x.update(modules=[]),
            lambda x: x.update(status="FAIL"),
        ):
            changed = deepcopy(receiver)
            change(changed)
            with self.subTest(receiver=repr(change)), self.assertRaises(ValueError):
                control.require_receiver_contracts(changed, raw, CONTROL)
        with self.assertRaises(ValueError):
            control.require_receiver_contracts(receiver, raw + b"changed", CONTROL)
        for change in (
            lambda x: x["modules"].pop(),
            lambda x: x["modules"].reverse(),
            lambda x: x["tests"].update(run=189),
            lambda x: x["tests"].update(skipped=1),
            lambda x: x["tests"].update(errors=1),
            lambda x: x["identity_after"]["source"].update(tree="d" * 40),
            lambda x: x.update(control="d" * 40),
        ):
            value = deepcopy(record)
            change(value)
            with self.subTest(change=repr(change)), self.assertRaises(ValueError):
                control.require_prerequisites(value, raw, CONTROL)
        with self.assertRaises(ValueError):
            control.require_prerequisites(record, raw + b"changed", CONTROL)

    def test_whole_family_settlement_is_required_even_when_original_leader_exited(self):
        attempt, report, raw = family_fixture()
        value = control.family_receipt(report, attempt, raw)
        self.assertEqual(value["status"], "CURRENT_OWNED_FAMILY_SETTLED")
        for change in (
            lambda x: x["nvda_shutdown"].update(whole_family_settled=False),
            lambda x: x["nvda_shutdown"].update(private_job_closed=False),
            lambda x: x["nvda_shutdown"].update(original_leader_handle_closed=False),
            lambda x: x["nvda_shutdown"].update(retained_owner_settled=1),
            lambda x: x["nvda_shutdown"].update(pending_native_member_handles=1),
            lambda x: x["nvda_shutdown"].update(pending_native_member_handles=False),
            lambda x: x["nvda_shutdown"].update(owned_pid=112),
            lambda x: x.update(process_family_owner="PID_ONLY"),
            lambda x: x.update(source_commit="d" * 40),
        ):
            changed = deepcopy(report)
            change(changed)
            with self.subTest(change=repr(change)), self.assertRaises(ValueError):
                control.family_receipt(changed, attempt, json.dumps(changed).encode("ascii"))

    def test_cleanup_requires_same_run_attempt_caller_nonce_and_unchanged_original_report(self):
        attempt, report, raw = family_fixture()
        closed = control.family_receipt(report, attempt, raw)
        control.require_cleanup_boundary(attempt, closed, raw, CONTROL, RUN, ATTEMPT)
        for field, value in (("run_id", "other"), ("run_attempt", "3"), ("control", "d" * 40),
                             ("caller_pid", True), ("nonce", "not-a-fresh-nonce")):
            changed = deepcopy(attempt)
            changed[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                control.require_cleanup_boundary(changed, closed, raw, CONTROL, RUN, ATTEMPT)
        for value in ({}, dict(closed, status="LEADER_EXITED"),
                      dict(closed, original_report=dict(bytes=len(raw), sha256="d" * 64))):
            with self.assertRaises(ValueError):
                control.require_cleanup_boundary(attempt, value, raw, CONTROL, RUN, ATTEMPT)
        with self.assertRaises(ValueError):
            control.require_cleanup_boundary(attempt, closed, raw + b" ", CONTROL, RUN, ATTEMPT)

    def test_failed_native_action_retains_primary_and_requires_positive_family_before_cleanup(self):
        for settled in (True, False):
            with self.subTest(settled=settled), TemporaryDirectory() as temporary:
                root = Path(temporary).resolve(strict=True)
                source, output = root / "source", root / "evidence"
                source.mkdir()
                output.mkdir()
                value, raw = prerequisite_fixture()
                control.write_new(output / "prerequisites.json", value)
                (output / "prerequisites-original.log").write_bytes(raw)
                receiver = deepcopy(value)
                receiver["modules"] = ["test_process_script_binding_native_control.py"]
                receiver["tests"]["run"] = 12
                control.write_new(output / "control-contracts.json", receiver)
                (output / "control-contracts-original.log").write_bytes(raw)
                original_error = RuntimeError("original native action failure")
                _, report, _ = family_fixture()
                report["target_pid"] = os.getpid()
                if not settled:
                    report["nvda_shutdown"]["whole_family_settled"] = False
                def main(arguments):
                    (output / "native").mkdir()
                    control.write_new(output / "native/report.json", report)
                    raise original_error
                args = SimpleNamespace(control_commit=CONTROL)
                record = {}
                with patch.object(control, "source_gate", return_value={"status": "PASS"}), \
                     patch.object(control, "load_file", return_value=SimpleNamespace(main=main)), \
                     patch.dict(os.environ, GITHUB_RUN_ID=RUN, GITHUB_RUN_ATTEMPT=ATTEMPT), \
                     self.assertRaises(RuntimeError) as caught:
                    control.native(args, source, output, None, record)
                self.assertIs(caught.exception, original_error)
                attempt = control.decode((output / "native-attempt.json").read_bytes())
                self.assertEqual(attempt["caller_pid"], os.getpid())
                self.assertEqual((output / "family-settlement.json").exists(), settled)
                if settled:
                    admission = {}
                    with patch.dict(os.environ, GITHUB_RUN_ID=RUN, GITHUB_RUN_ATTEMPT=ATTEMPT):
                        control.cleanup_admission(args, output, admission)
                    self.assertIn("family_settlement", admission)
                else:
                    self.assertTrue(any("Positive whole-family" in note
                                        for note in original_error.__notes__))
                    with patch.dict(os.environ, GITHUB_RUN_ID=RUN, GITHUB_RUN_ATTEMPT=ATTEMPT), \
                         self.assertRaises(FileNotFoundError):
                        control.cleanup_admission(args, output, {})

    def test_exclusive_receipt_write_and_close_keep_first_error_and_reject_short_write(self):
        class Stream:
            def __init__(self, write_error=None, close_error=None, short=False):
                self.write_error, self.close_error, self.short = write_error, close_error, short
                self.closes = 0
            def write(self, raw):
                if self.write_error is not None:
                    raise self.write_error
                return len(raw) - int(self.short)
            def close(self):
                self.closes += 1
                if self.close_error is not None:
                    raise self.close_error
        primary, secondary = OSError("first write"), OSError("later close")
        for stream, expected in ((Stream(primary, secondary), primary),
                                 (Stream(close_error=secondary), secondary)):
            with patch.object(Path, "open", return_value=stream), self.assertRaises(OSError) as caught:
                control.write_new(Path("inert.json"), {"a": 1})
            self.assertIs(caught.exception, expected)
            self.assertEqual(stream.closes, 1)
        self.assertTrue(any("later close" in note for note in primary.__notes__))
        short = Stream(short=True)
        with patch.object(Path, "open", return_value=short), self.assertRaises(ValueError):
            control.write_new(Path("inert.json"), {"a": 1})
        self.assertEqual(short.closes, 1)
        with TemporaryDirectory() as temporary:
            path = Path(temporary).resolve(strict=True) / "receipt.json"
            metadata = control.write_new(path, {"a": 1})
            raw = path.read_bytes()
            self.assertEqual(metadata, dict(bytes=len(raw), sha256=sha256(raw).hexdigest()))
            with self.assertRaises(FileExistsError):
                control.write_new(path, {"a": 2})

    def test_primary_frames_preserve_original_binary_empty_bytes_and_uint64_without_conversion(self):
        import base64
        raw = b'{"ticks":18446744073709551615,"text":"original"}\r\n' + bytes(range(256)) * 300
        output = io.StringIO()
        with redirect_stdout(output):
            meta = control.emit_original("native/owned-process.wav", raw)
            empty = control.emit_original("preparation.txt", b"")
        rows = [json.loads(line.split(" ", 1)[1]) for line in output.getvalue().splitlines()]
        chunks = [row for row in rows if "data_base64" in row]
        self.assertEqual(b"".join(base64.b64decode(row["data_base64"], validate=True) for row in chunks), raw)
        self.assertEqual([row["number"] for row in chunks], list(range(meta["chunks"])))
        self.assertEqual(meta["sha256"], sha256(raw).hexdigest())
        self.assertEqual(empty["bytes"], 0)
        self.assertEqual(empty["chunks"], 0)
        self.assertEqual(control.CHUNK, 6 * 1024)
        for line in output.getvalue().splitlines(keepends=True):
            self.assertLessEqual(len(line.encode("ascii")), 16 * 1024)
        for row in chunks:
            self.assertLessEqual(len(base64.b64decode(row["data_base64"], validate=True)), 6 * 1024)
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            identities = dict(control=dict(commit=CONTROL), source=dict(control.SOURCE))
            gate = SimpleNamespace(identity=lambda path, expected: dict(expected))
            def inert_final(args, source, evidence, admitted, record):
                record.update(status="SYNTHETIC_RECEIPT_FIXTURE", original_long_field="z" * 100000)
            final_output = io.StringIO()
            with patch.object(control, "context", return_value=(root, root, gate, identities)), \
                 patch.object(control, "final", side_effect=inert_final), \
                 patch.object(control, "retain_originals", return_value=[]), \
                 redirect_stdout(final_output):
                self.assertEqual(control.main(["--phase", "final", "--source", str(root),
                    "--evidence", str(root), "--control-commit", CONTROL]), 0)
            final_raw = (root / "final.json").read_bytes()
            self.assertGreater(len(final_raw), 16 * 1024)
            final_rows = [json.loads(line.split(" ", 1)[1]) for line in final_output.getvalue().splitlines()]
            self.assertEqual(b"".join(base64.b64decode(row["data_base64"], validate=True)
                                     for row in final_rows if "data_base64" in row), final_raw)
            self.assertEqual(final_rows[-1]["receipt"],
                             dict(bytes=len(final_raw), sha256=sha256(final_raw).hexdigest()))
            self.assertIs(final_rows[-1]["complete_original_receipt_emitted"], True)
            self.assertNotIn("original_long_field", final_rows[-1])
            self.assertTrue(all(len(line.encode("ascii")) <= 16 * 1024
                                for line in final_output.getvalue().splitlines(keepends=True)))
        class Stream:
            def __init__(self, write_error=None, flush_error=None, short=False):
                self.write_error, self.flush_error, self.short = write_error, flush_error, short
                self.writes = self.flushes = 0
            def write(self, line):
                self.writes += 1
                if self.write_error is not None:
                    raise self.write_error
                return len(line) - int(self.short)
            def flush(self):
                self.flushes += 1
                if self.flush_error is not None:
                    raise self.flush_error
        first, later = OSError("original frame write"), OSError("later frame flush")
        interrupted = KeyboardInterrupt("original frame interruption")
        for stream, expected in ((Stream(first, later), first), (Stream(flush_error=later), later),
                                 (Stream(interrupted, later), interrupted)):
            with self.subTest(expected=repr(expected)), self.assertRaises(BaseException) as caught:
                control.emit_frame("PROCESS_SCRIPT_NATIVE_ORIGINAL", {"bytes": 1}, stream)
            self.assertIs(caught.exception, expected)
            self.assertEqual((stream.writes, stream.flushes), (1, 1))
        self.assertTrue(any("later frame flush" in note for note in first.__notes__))
        short = Stream(short=True, flush_error=later)
        with self.assertRaises(ValueError) as caught:
            control.emit_frame("PROCESS_SCRIPT_NATIVE_ORIGINAL", {"bytes": 1}, short)
        self.assertIn("short", str(caught.exception))
        self.assertTrue(any("later frame flush" in note for note in caught.exception.__notes__))
        self.assertEqual((short.writes, short.flushes), (1, 1))
        overbound = Stream()
        with self.assertRaises(ValueError):
            control.emit_frame("PROCESS_SCRIPT_NATIVE_CHUNK", {"x": "x" * control.MAX_FRAME}, overbound)
        self.assertEqual((overbound.writes, overbound.flushes), (0, 0))
        for name, payload in (("../outside", b"x"), ("preparation.txt", "not bytes"),
                              ("native/observer-complete.json", b"x" * 65537)):
            with self.assertRaises(ValueError):
                control.emit_original(name, payload)

    def test_original_inventory_rejects_changed_bytes_before_payload_and_json_keeps_types(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            path = root / "preparation.txt"
            path.write_bytes(b"original")
            real, calls = control.original, 0
            def replace_on_second(selected, maximum, *, allow_empty=False):
                nonlocal calls
                calls += 1
                if calls == 2:
                    selected.write_bytes(b"replaced")
                return real(selected, maximum, allow_empty=allow_empty)
            output = io.StringIO()
            with patch.object(control, "ORIGINALS", {"preparation.txt": 100}), \
                 patch.object(control, "original", side_effect=replace_on_second), \
                 redirect_stdout(output), self.assertRaises(ValueError):
                control.retain_originals(root)
            self.assertNotIn("PROCESS_SCRIPT_NATIVE_CHUNK", output.getvalue())
            self.assertEqual(real(path, 100), b"replaced")
            with self.assertRaises(ValueError):
                real(path, 1)
        self.assertFalse(control.same({"count": True}, {"count": 1}))
        for raw in (b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":Infinity}'):
            with self.assertRaises(ValueError):
                control.decode(raw)

    def test_complete_real_unittest_execution_keeps_failure_skip_and_compile_evidence(self):
        for body, expected, check in (
            ("def test_case(self):\n        self.fail('retained original failure')", 1, "failures"),
            ("@unittest.skip('explicit synthetic rejection')\n    def test_case(self):\n        pass", 1, "skipped"),
            ("def test_case(self)\n        pass", 1, "syntax"),
        ):
            with self.subTest(check=check), TemporaryDirectory() as temporary:
                root = Path(temporary).resolve(strict=True)
                tests, output = root / "carr-library/tests/ui", root / "evidence"
                tests.mkdir(parents=True)
                output.mkdir()
                text = "import unittest\nclass ActualCase(unittest.TestCase):\n    " + body + "\n"
                (tests / "test_inert.py").write_text(text, encoding="utf-8")
                record, printed = {}, io.StringIO()
                with redirect_stdout(printed), self.assertRaises((ValueError, SyntaxError)):
                    control.run_suite(root, output, ("test_inert.py",), expected, "fixture", record)
                self.assertEqual(record["modules"], ["test_inert.py"])
                raw = (output / "fixture-original.log").read_bytes()
                self.assertEqual(record["original_log"],
                                 dict(bytes=len(raw), sha256=sha256(raw).hexdigest()))
                if check == "syntax":
                    self.assertNotIn("tests", record)
                else:
                    self.assertEqual(record["tests"][check], 1)
                    self.assertEqual(record["tests"]["run"], 1)
                    self.assertIn("test_case", raw.decode("utf-8"))


    def test_actual_activation_readmission_requires_complete_distinct_operands_and_closed_callback(self):
        value = dict(schema="resonance-process-loopback-activation/1",
            requested_apartment="COINIT_MULTITHREADED", requested_apartment_flag=0,
            coinitialize_hresult=0, device_interface=r"VAD\Process_Loopback",
            requested_interface="1cb9ad4c-dbfa-4c32-b178-c2f568a703b2",
            activation_attempted=True, activation_returned=True, direct_hresult=0,
            operation_returned=True, get_result_hresult=0, activation_result_hresult=0,
            activation_result_valid=True, native_cleanup_complete=True,
            callback=dict(free_threaded_marshaler_hresult=0, completed_calls=1,
                completion_signalled=True, closed=True, remaining_references=0,
                query_overflow=0, error=None, query_interfaces=[]))
        self.assertIs(control.require_activation_observation(value), value)
        initialized = deepcopy(value)
        initialized["coinitialize_hresult"] = 1
        control.require_activation_observation(initialized)
        queried = deepcopy(value)
        queried["callback"]["query_interfaces"] = [
            dict(iid="94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90", hresult=0,
                 route="CALLBACK_IDENTITY", returned_interface=True),
            dict(iid="00000003-0000-0000-c000-000000000046", hresult=0,
                 route="FREE_THREADED_MARSHALER", returned_interface=True),
            dict(iid="1cb9ad4c-dbfa-4c32-b178-c2f568a703b2", hresult=0x80004002,
                 route="NO_INTERFACE", returned_interface=False),
        ]
        control.require_activation_observation(queried)
        for field in tuple(value):
            changed = deepcopy(value)
            changed.pop(field)
            with self.subTest(missing_operand=field), self.assertRaises(ValueError):
                control.require_activation_observation(changed)
        for change in (
            lambda x: x.update(schema="inferred-from-success"),
            lambda x: x.update(requested_apartment="COINIT_APARTMENTTHREADED"),
            lambda x: x.update(requested_apartment_flag=False),
            lambda x: x.update(coinitialize_hresult=True),
            lambda x: x.update(coinitialize_hresult=0x80010106),
            lambda x: x.update(device_interface="default endpoint"),
            lambda x: x.update(requested_interface="00000000-0000-0000-c000-000000000046"),
            lambda x: x.update(activation_attempted=False),
            lambda x: x.update(activation_returned=False),
            lambda x: x.update(direct_hresult=0x8000000E),
            lambda x: x.update(operation_returned=False),
            lambda x: x.update(get_result_hresult=0x80070005),
            lambda x: x.update(activation_result_hresult=0x80070005),
            lambda x: x.update(activation_result_valid=False),
            lambda x: x.update(native_cleanup_complete=False),
            lambda x: x.update(native_pointer=123),
            lambda x: x["callback"].update(free_threaded_marshaler_hresult=0x80004005),
            lambda x: x["callback"].update(completed_calls=0),
            lambda x: x["callback"].update(completed_calls=True),
            lambda x: x["callback"].update(completion_signalled=False),
            lambda x: x["callback"].update(closed=False),
            lambda x: x["callback"].update(remaining_references=1),
            lambda x: x["callback"].update(query_overflow=1),
            lambda x: x["callback"].update(error=dict(type="OSError", message="original failure")),
            lambda x: x["callback"].pop("query_interfaces"),
        ):
            changed = deepcopy(value)
            change(changed)
            with self.subTest(operand=repr(change)), self.assertRaises(ValueError):
                control.require_activation_observation(changed)
        for change in (
            lambda x: x.update(iid="not a canonical IID"),
            lambda x: x.update(hresult=True),
            lambda x: x.update(hresult=-1),
            lambda x: x.update(hresult=2**32),
            lambda x: x.update(route="UNOBSERVED"),
            lambda x: x.update(returned_interface=1),
            lambda x: x.update(pointer_address=123),
            lambda x: x.pop("iid"),
        ):
            changed = deepcopy(queried)
            change(changed["callback"]["query_interfaces"][0])
            with self.subTest(query=repr(change)), self.assertRaises(ValueError):
                control.require_activation_observation(changed)
        bounded = deepcopy(value)
        bounded["callback"]["query_interfaces"] = [deepcopy(queried["callback"]["query_interfaces"][0])
                                                    for unused in range(32)]
        control.require_activation_observation(bounded)
        bounded["callback"]["query_interfaces"].append(deepcopy(queried["callback"]["query_interfaces"][0]))
        with self.assertRaises(ValueError):
            control.require_activation_observation(bounded)


    def test_stream_capacity_metadata_cannot_relax_packet_output_or_time_budget(self):
        raw_format = bytes.fromhex("0100020044ac000010b10200040010000000")
        fmt = dict(kind="pcm", channels=2, sample_rate=44100,
            container_bits=16, valid_bits=16, block_align=4, channel_mask=0,
            waveformat_hex=raw_format.hex(), waveformat_sha256=sha256(raw_format).hexdigest())
        value = dict(schema="resonance-process-loopback-stream-setup/1",
            share_mode=0, stream_flags=0x80060000,
            requested_buffer_duration_100ns=0, requested_periodicity_100ns=0,
            requested_format=fmt, initialize_attempted=True, initialize_hresult=0,
            get_buffer_size_attempted=True, get_buffer_size_hresult=0,
            get_buffer_size_result_valid=True, reported_engine_capacity_frames=0,
            engine_capacity_used_as_copy_size=False, maximum_packet_frames=88200,
            maximum_packet_bytes=352800, native_cleanup_complete=True)
        capture = dict(format=deepcopy(fmt), maximum_audio_bytes=16 * 1024 * 1024,
                       maximum_seconds=20, audio_bytes=8, packets=[dict(frames=2)])
        for capacity in (0, 1, 88201, 2**32 - 1):
            changed = deepcopy(value)
            changed["reported_engine_capacity_frames"] = capacity
            self.assertIs(control.require_stream_setup_observation(changed, capture), changed)
        full_packet = deepcopy(capture)
        full_packet.update(maximum_audio_bytes=352800, audio_bytes=352800, packets=[dict(frames=88200)])
        control.require_stream_setup_observation(value, full_packet)
        for field in tuple(value):
            changed = deepcopy(value)
            changed.pop(field)
            with self.subTest(missing=field), self.assertRaises(ValueError):
                control.require_stream_setup_observation(changed, capture)
        for change in (
            lambda x: x.update(schema="capacity-is-copy-size"),
            lambda x: x.update(share_mode=True),
            lambda x: x.update(stream_flags=0),
            lambda x: x.update(requested_buffer_duration_100ns=20000000),
            lambda x: x.update(requested_periodicity_100ns=1),
            lambda x: x["requested_format"].update(sample_rate=48000),
            lambda x: x.update(initialize_attempted=False),
            lambda x: x.update(initialize_hresult=0x80070005),
            lambda x: x.update(get_buffer_size_attempted=False),
            lambda x: x.update(get_buffer_size_hresult=0x80070005),
            lambda x: x.update(get_buffer_size_result_valid=False),
            lambda x: x.update(reported_engine_capacity_frames=False),
            lambda x: x.update(reported_engine_capacity_frames=-1),
            lambda x: x.update(reported_engine_capacity_frames=2**32),
            lambda x: x.update(engine_capacity_used_as_copy_size=True),
            lambda x: x.update(maximum_packet_frames=88201),
            lambda x: x.update(maximum_packet_bytes=352804),
            lambda x: x.update(native_cleanup_complete=False),
            lambda x: x.update(pointer_address=1),
        ):
            changed = deepcopy(value)
            change(changed)
            with self.subTest(setup=repr(change)), self.assertRaises(ValueError):
                control.require_stream_setup_observation(changed, capture)
        for change in (
            lambda x: x["format"].update(channel_mask=3),
            lambda x: x.update(maximum_audio_bytes=True),
            lambda x: x.update(maximum_audio_bytes=16 * 1024 * 1024 + 1),
            lambda x: x.update(maximum_audio_bytes=0),
            lambda x: x.update(maximum_seconds=True),
            lambda x: x.update(maximum_seconds=.249),
            lambda x: x.update(maximum_seconds=30.001),
            lambda x: x.update(audio_bytes=0),
            lambda x: x.update(audio_bytes=16 * 1024 * 1024 + 1),
            lambda x: x.update(packets=[]),
            lambda x: x.update(packets=None),
            lambda x: x.update(packets=[dict(frames=False)]),
            lambda x: x.update(packets=[dict(frames=0)]),
            lambda x: x.update(packets=[dict(frames=88201)]),
            lambda x: x.update(packets=[dict(frames=2)], maximum_audio_bytes=4, audio_bytes=4),
        ):
            changed = deepcopy(capture)
            change(changed)
            with self.subTest(capture=repr(change)), self.assertRaises(ValueError):
                control.require_stream_setup_observation(value, changed)


if __name__ == "__main__":
    unittest.main()
