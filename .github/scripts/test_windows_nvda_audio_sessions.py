"""Portable native-boundary contracts; these do not claim Windows observation.

The numeric COM slots, GUIDs and ABI types below are independently taken from
Microsoft's audiopolicy.h, endpointvolume.h and Audioclient.h interfaces. Only
the DLL boundary is substituted: the real diagnostic walker owns every pointer.
"""
import ctypes as C
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import UUID


SPEC = importlib.util.spec_from_file_location(
    "audio_session_diagnostic_subject", Path(__file__).with_name("windows_nvda_audio_sessions.py"))
subject = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(subject)

HRESULT, DWORD, BOOL, PVOID = C.c_int32, C.c_uint32, C.c_int32, C.c_void_p
CALL = getattr(C, "WINFUNCTYPE", C.CFUNCTYPE)
E_FAIL = C.c_int32(0x80004005).value
E_NOINTERFACE = C.c_int32(0x80004002).value
E_NOTFOUND = C.c_int32(0x80070490).value
NO_SINGLE_PROCESS = 0x0889000D
TARGET_PID = 4242
SELECTED = "opaque owned render/Україна&{x}"
OTHER = "opaque other render"
IIDS = {
    "enumerator": "a95664d2-9614-4f35-a746-de8db63617e6",
    "flow": "1be09788-6894-4089-8586-9a2a6c265ac5",
    "manager": "77aa99a0-1bd6-484f-8bc7-2c654c9a9b6f",
    "control2": "bfb7ff88-7239-4fc9-8fa2-07c950be9c6d",
    "simple": "87ce5498-68d6-44e5-9215-6da47ef883d8",
    "channel": "1c158861-b533-4b30-b1cf-e853e51c59b8",
    "meter": "c02216f6-8c67-4b5b-9d00-d008e73e0064",
    "endpoint_volume": "5cdf2c82-841e-4546-9722-0cf74078229a",
}
IID_BYTES = {key: UUID(value).bytes_le for key, value in IIDS.items()}


class Function:
    def __init__(self, callback):
        self.callback = callback

    def __call__(self, *values):
        return self.callback(*values)


def session(name="target", pid=TARGET_PID, **changes):
    result = dict(name=name, pid=pid, pid_hresult=0, state=1,
                  session_id="opaque session " + name,
                  instance_id="opaque instance " + name,
                  master=0.75, mute=0, channels=[0.6, 0.8],
                  peak=0.2, hardware=0)
    result.update(changes)
    return result


class FakeCoreAudio:
    """Counted COM references and UTF-16 allocations, with read-only vtables."""

    def __init__(self, endpoints=None):
        self.endpoints = endpoints if endpoints is not None else [
            dict(endpoint_id=SELECTED, sessions=[session()]),
            dict(endpoint_id=OTHER, sessions=[session("foreign", pid=7777)]),
        ]
        self.default_id = SELECTED
        self.initialize_result = 0
        self.uninitialize_error = None
        self.initialized = self.uninitialized = 0
        self.now = 0.0
        self.expire_after = None
        self.block_after = None
        self.blocked, self.resume = threading.Event(), threading.Event()
        self.worker = None
        self.forced_endpoint_count = None
        self.forced_session_count = None
        self.missing = set()
        self.failures = {}
        self.fail_after_output = set()
        self.objects, self.allocations = [], {}
        self.references, self.events, self.errors = {}, [], []
        self.library = type("FakeOle32", (), {})()
        for name, callback in (
                ("CoInitializeEx", self.initialize), ("CoUninitialize", self.uninitialize),
                ("CoCreateInstance", self.create), ("CoTaskMemFree", self.free),
                ("PropVariantClear", lambda pointer: 0)):
            setattr(self.library, name, Function(callback))
        self.enumerator = self.com("enumerator", {
            3: ([HRESULT, DWORD, C.POINTER(PVOID)], self.enumerate),
            4: ([HRESULT, HRESULT, C.POINTER(PVOID)], self.default),
        })

    def clock(self):
        return self.now

    def record(self, name):
        self.events.append((name, threading.get_ident()))

    def com(self, name, methods):
        table = (PVOID * 21)()
        callbacks = []

        def unexpected(this):
            self.errors.append("Unexpected or mutating COM method: " + name)
            return E_FAIL

        reject = CALL(HRESULT, PVOID)(unexpected)
        callbacks.append(reject)
        for index in range(len(table)):
            table[index] = C.cast(reject, PVOID).value

        def release(this):
            self.references[this] -= 1
            if self.references[this] < 0:
                raise AssertionError("Double release: " + name)
            return self.references[this]

        for index, (arguments, callback) in {**methods, 2: ([], release)}.items():
            label = name + ":" + str(index)

            def invoke(*values, callback=callback, label=label):
                try:
                    self.record(label)
                    if label in self.failures and label not in self.fail_after_output:
                        return self.failures[label]
                    result = callback(*values)
                    if label == self.block_after:
                        self.blocked.set()
                        if not self.resume.wait(3):
                            raise TimeoutError("The controlled native substitute was not released.")
                    if label == self.expire_after:
                        self.now = 3.0
                    return self.failures.get(label, result)
                except BaseException as error:
                    self.errors.append(label + ": " + repr(error))
                    return E_FAIL

            function = CALL(DWORD if index == 2 else HRESULT, PVOID, *arguments)(invoke)
            callbacks.append(function)
            table[index] = C.cast(function, PVOID).value
        instance = (PVOID * 1)(C.cast(table, PVOID).value)
        pointer = C.cast(instance, PVOID)
        self.objects.append((callbacks, table, instance, pointer))
        self.references[pointer.value] = 0
        return pointer

    def out(self, target, pointer):
        C.cast(target, C.POINTER(PVOID))[0] = pointer
        self.references[pointer.value] += 1
        return 0

    @staticmethod
    def number(target, value, kind=DWORD):
        C.cast(target, C.POINTER(kind))[0] = value
        return 0

    def string(self, target, text):
        raw = text.encode("utf-16-le", "surrogatepass")
        units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)] + [0]
        buffer = (C.c_uint16 * len(units))(*units)
        pointer = C.cast(buffer, PVOID)
        self.allocations[pointer.value] = buffer
        C.cast(target, C.POINTER(PVOID))[0] = pointer
        return 0

    def free(self, pointer):
        self.record("CoTaskMemFree")
        del self.allocations[pointer.value]

    def initialize(self, reserved, model):
        self.record("CoInitializeEx")
        self.worker = threading.current_thread()
        if reserved is not None or model != 0:
            raise AssertionError("The diagnostic must use MTA COM initialization.")
        if self.initialize_result >= 0:
            self.initialized += 1
        return self.initialize_result

    def uninitialize(self):
        self.record("CoUninitialize")
        self.initialized -= 1
        self.uninitialized += 1
        if self.uninitialize_error is not None:
            raise self.uninitialize_error

    def create(self, clsid, outer, context, iid, target):
        self.record("CoCreateInstance")
        if (C.string_at(clsid, 16) != UUID("bcde0395-e52f-467c-8e3d-c4579291692e").bytes_le
                or C.string_at(iid, 16) != IID_BYTES["enumerator"]
                or outer is not None or context != 1):
            raise AssertionError("Unexpected COM class, aggregation or activation context.")
        return self.out(target, self.enumerator)

    def enumerate(self, this, flow, state, target):
        if flow != 0 or state != 1:
            raise AssertionError("Only active eRender endpoints may be enumerated.")
        collection = self.com("collection", {
            3: ([C.POINTER(DWORD)], lambda this, out: self.number(
                out, len(self.endpoints) if self.forced_endpoint_count is None
                else self.forced_endpoint_count)),
            4: ([DWORD, C.POINTER(PVOID)], lambda this, index, out: self.out(
                out, self.device(self.endpoints[index]))),
        })
        return self.out(target, collection)

    def default(self, this, flow, role, target):
        if flow != 0 or role != 0:
            raise AssertionError("The diagnostic may only read the eRender/eConsole default.")
        if self.default_id is None:
            return E_NOTFOUND
        row = next((row for row in self.endpoints if row["endpoint_id"] == self.default_id),
                   dict(endpoint_id=self.default_id, sessions=[]))
        return self.out(target, self.device(row))

    def optional(self, kind, target, make):
        if kind in self.missing:
            return E_NOINTERFACE
        return self.out(target, make())

    def meter(self, name, row):
        return self.com(name + "-meter", {
            3: ([C.POINTER(C.c_float)], lambda this, out: self.number(
                out, row.get("peak", 0.4), C.c_float)),
            6: ([C.POINTER(DWORD)], lambda this, out: self.number(out, row.get("hardware", 4))),
        })

    def endpoint_volume(self, name, row):
        return self.com(name + "-volume", {
            9: ([C.POINTER(C.c_float)], lambda this, out: self.number(
                out, row.get("master", 0.9), C.c_float)),
            15: ([C.POINTER(BOOL)], lambda this, out: self.number(out, row.get("mute", 0), BOOL)),
        })

    def device(self, row):
        name = "device:" + row["endpoint_id"]

        def activate(this, iid, context, parameters, target):
            if context != 23 or parameters:
                raise AssertionError("Unexpected native activation arguments.")
            identity = C.string_at(iid, 16)
            if identity == IID_BYTES["manager"]:
                return self.out(target, self.manager(row))
            if identity == IID_BYTES["endpoint_volume"]:
                return self.optional("endpoint_volume", target, lambda: self.endpoint_volume(name, row))
            if identity == IID_BYTES["meter"]:
                return self.optional("endpoint_meter", target, lambda: self.meter(name, row))
            raise AssertionError("Unrequested interface activation.")

        def query(this, iid, target):
            if C.string_at(iid, 16) != IID_BYTES["flow"]:
                return E_NOINTERFACE
            flow = self.com(name + "-flow", {
                3: ([C.POINTER(HRESULT)], lambda this, out: self.number(out, 0, HRESULT))})
            return self.out(target, flow)

        return self.com(name, {
            0: ([PVOID, C.POINTER(PVOID)], query),
            3: ([PVOID, DWORD, PVOID, C.POINTER(PVOID)], activate),
            5: ([C.POINTER(PVOID)], lambda this, out: self.string(out, row["endpoint_id"])),
            6: ([C.POINTER(DWORD)], lambda this, out: self.number(out, row.get("state", 1))),
        })

    def manager(self, row):
        def enumerate_sessions(this, target):
            sessions = self.com("sessions:" + row["endpoint_id"], {
                3: ([C.POINTER(HRESULT)], lambda this, out: self.number(
                    out, len(row["sessions"]) if self.forced_session_count is None
                    else self.forced_session_count, HRESULT)),
                4: ([HRESULT, C.POINTER(PVOID)], lambda this, index, out: self.out(
                    out, self.control(row["sessions"][index]))),
            })
            return self.out(target, sessions)
        return self.com("manager:" + row["endpoint_id"], {
            5: ([C.POINTER(PVOID)], enumerate_sessions)})

    def control(self, row):
        name = row["name"]

        def query(this, iid, target):
            identity = C.string_at(iid, 16)
            if identity == IID_BYTES["control2"]:
                return self.out(target, self.com(name + "-control2", methods))
            if identity == IID_BYTES["simple"]:
                return self.optional("simple", target, lambda: self.com(name + "-simple", {
                    4: ([C.POINTER(C.c_float)], lambda this, out: self.number(out, row["master"], C.c_float)),
                    6: ([C.POINTER(BOOL)], lambda this, out: self.number(out, row["mute"], BOOL)),
                }))
            if identity == IID_BYTES["channel"]:
                def all_volumes(this, count, out):
                    if count != len(row["channels"]):
                        raise AssertionError("Channel buffer does not match the observed channel count.")
                    for index, value in enumerate(row["channels"]):
                        out[index] = value
                    return 0
                return self.optional("channel", target, lambda: self.com(name + "-channel", {
                    3: ([C.POINTER(DWORD)], lambda this, out: self.number(out, len(row["channels"]))),
                    7: ([DWORD, C.POINTER(C.c_float)], all_volumes),
                }))
            if identity == IID_BYTES["meter"]:
                return self.optional("session_meter", target, lambda: self.meter(name, row))
            return E_NOINTERFACE

        def process_id(this, out):
            self.number(out, row["pid"])
            return row["pid_hresult"]

        methods = {
            0: ([PVOID, C.POINTER(PVOID)], query),
            3: ([C.POINTER(HRESULT)], lambda this, out: self.number(out, row["state"], HRESULT)),
            12: ([C.POINTER(PVOID)], lambda this, out: self.string(out, row["session_id"])),
            13: ([C.POINTER(PVOID)], lambda this, out: self.string(out, row["instance_id"])),
            14: ([C.POINTER(DWORD)], process_id),
        }
        return self.com(name + "-control", methods)


class NativeSessionContracts(unittest.TestCase):
    def observe(self, fake, **kwargs):
        return subject._NativeSessions(fake.library, selected_endpoint_id=SELECTED,
                                       nvda_pid=TARGET_PID, clock=fake.clock, **kwargs).observe()

    def settled(self, fake, expected_thread=None):
        self.assertEqual(fake.errors, [])
        self.assertEqual(fake.initialized, 0)
        self.assertFalse(any(fake.references.values()), fake.references)
        self.assertEqual(fake.allocations, {})
        self.assertEqual({thread for _, thread in fake.events},
                         {threading.get_ident() if expected_thread is None else expected_thread})

    def test_exact_native_getters_report_owned_pid_without_changing_routing(self):
        fake = FakeCoreAudio()
        report = self.observe(fake)
        self.assertEqual(report["default_console_endpoint_id"], SELECTED)
        self.assertEqual(report["default_console_status"], "OBSERVED")
        self.assertEqual(report["enumerated_session_count"], 2)
        by_id = {row["endpoint_id"]: row for row in report["endpoints"]}
        selected = by_id[SELECTED]
        self.assertTrue(selected["is_selected"])
        self.assertTrue(selected["is_default_console"])
        self.assertEqual(selected["state"], 1)
        self.assertEqual(selected["data_flow"], "eRender")
        self.assertEqual(by_id[OTHER]["sessions"], [])
        own, = selected["sessions"]
        self.assertEqual(own["process_id"], TARGET_PID)
        self.assertEqual(own["get_process_id_hresult"], "0x00000000")
        self.assertEqual(own["session_instance_id"], "opaque instance target")
        self.assertAlmostEqual(own["volume"]["master_scalar"], 0.75)
        self.assertFalse(own["volume"]["mute"])
        for actual, expected in zip(own["channel_volume"]["levels"], [0.6, 0.8]):
            self.assertAlmostEqual(actual, expected)
        self.assertAlmostEqual(own["meter"]["peak_scalar"], 0.2)
        self.assertEqual(own["meter"]["hardware_support"], 0)
        self.settled(fake)

    def test_same_pid_sessions_on_multiple_endpoints_are_retained_without_selection(self):
        fake = FakeCoreAudio([
            dict(endpoint_id=SELECTED, sessions=[session("first")]),
            dict(endpoint_id=OTHER, sessions=[session("second")]),
        ])
        fake.default_id = OTHER
        report = self.observe(fake)
        self.assertEqual({row["endpoint_id"] for row in report["endpoints"] if row["sessions"]},
                         {SELECTED, OTHER})
        self.assertEqual(report["default_console_endpoint_id"], OTHER)
        self.assertEqual([row["endpoint_id"] for row in report["endpoints"] if row["is_selected"]],
                         [SELECTED])
        self.settled(fake)

    def test_cross_process_creator_pid_is_ambiguous_never_exact_target(self):
        fake = FakeCoreAudio([dict(endpoint_id=SELECTED, sessions=[
            session("shared", pid_hresult=NO_SINGLE_PROCESS),
            session("foreign-shared", pid=7000, pid_hresult=NO_SINGLE_PROCESS),
        ])])
        row, = self.observe(fake)["endpoints"]
        self.assertEqual(row["sessions"], [])
        ambiguous, = row["ambiguous_target_creator_sessions"]
        self.assertEqual(ambiguous["process_id"], TARGET_PID)
        self.assertEqual(ambiguous["get_process_id_hresult"], "0x0889000D")
        self.assertNotIn("volume", ambiguous)
        self.assertNotIn("meter", ambiguous)
        self.settled(fake)

    def test_unknown_success_or_failed_process_identity_never_qualifies_target(self):
        for result in (1, E_FAIL):
            with self.subTest(result=result):
                fake = FakeCoreAudio([dict(endpoint_id=SELECTED, sessions=[session(pid_hresult=result)])])
                with self.assertRaises(subject.DiagnosticError):
                    self.observe(fake)
                self.settled(fake)

    def test_invalid_target_pid_is_rejected_before_com_initialization(self):
        for pid in (True, False, 0, -1, 2**32, 4242.0, "4242", None):
            with self.subTest(pid=pid):
                fake = FakeCoreAudio()
                with self.assertRaises(subject.DiagnosticError):
                    subject._NativeSessions(fake.library, selected_endpoint_id=SELECTED,
                                            nvda_pid=pid, clock=fake.clock).observe()
                self.assertEqual(fake.events, [])

    def test_absent_default_is_observed_without_fallback_or_new_endpoint(self):
        fake = FakeCoreAudio()
        fake.default_id = None
        report = self.observe(fake)
        self.assertIsNone(report["default_console_endpoint_id"])
        self.assertEqual(report["default_console_status"], "NOT_FOUND")
        self.assertFalse(any(row["is_default_console"] for row in report["endpoints"]))
        self.settled(fake)

    def test_optional_unsupported_interfaces_are_explicit_and_never_report_zero(self):
        fake = FakeCoreAudio()
        fake.missing = {"endpoint_volume", "endpoint_meter", "simple", "channel", "session_meter"}
        report = self.observe(fake)
        row = next(row for row in report["endpoints"] if row["is_selected"])
        own, = row["sessions"]
        for value in (row["endpoint_volume"], row["endpoint_meter"], own["volume"],
                      own["channel_volume"], own["meter"]):
            self.assertEqual(value["status"], "UNAVAILABLE")
            self.assertNotIn("peak_scalar", value)
            self.assertNotIn("master_scalar", value)
        self.settled(fake)

    def test_real_native_failure_is_not_relabelled_optional_unavailable(self):
        fake = FakeCoreAudio()
        fake.failures["target-simple:4"] = E_FAIL
        with self.assertRaises(subject.DiagnosticError):
            self.observe(fake)
        self.settled(fake)

    def test_failed_call_with_owned_output_still_releases_its_reference(self):
        fake = FakeCoreAudio()
        label = "manager:" + SELECTED + ":5"
        fake.failures[label] = E_FAIL
        fake.fail_after_output.add(label)
        with self.assertRaises(subject.DiagnosticError):
            self.observe(fake)
        self.settled(fake)

    def test_native_scalar_values_must_be_finite_and_in_the_documented_range(self):
        for field in ("master", "peak"):
            for value in (float("nan"), float("inf"), -0.01, 1.01):
                with self.subTest(field=field, value=value):
                    fake = FakeCoreAudio([dict(endpoint_id=SELECTED, sessions=[session(**{field: value})])])
                    with self.assertRaises(subject.DiagnosticError):
                        self.observe(fake)
                    self.settled(fake)

    def test_channel_values_and_native_session_states_are_validated(self):
        for changed in ({"channels": [0.1, float("nan")]}, {"channels": [1.01]}, {"state": 3}):
            with self.subTest(changed=changed):
                fake = FakeCoreAudio([dict(endpoint_id=SELECTED, sessions=[session(**changed)])])
                with self.assertRaises(subject.DiagnosticError):
                    self.observe(fake)
                self.settled(fake)

    def test_endpoint_session_target_and_channel_cardinality_caps_release_everything(self):
        for kind in ("endpoints", "sessions", "targets", "channels"):
            with self.subTest(kind=kind):
                fake = FakeCoreAudio()
                if kind == "endpoints":
                    fake.forced_endpoint_count = 65
                elif kind == "sessions":
                    fake.forced_session_count = 257
                elif kind == "targets":
                    fake.endpoints[0]["sessions"] = [session("target" + str(i)) for i in range(33)]
                else:
                    fake.endpoints[0]["sessions"][0]["channels"] = [0.5] * 65
                with self.assertRaises(subject.DiagnosticError):
                    self.observe(fake)
                self.settled(fake)

    def test_negative_native_session_count_is_rejected_before_indexing(self):
        fake = FakeCoreAudio()
        fake.forced_session_count = -1
        with self.assertRaises(subject.DiagnosticError):
            self.observe(fake)
        self.settled(fake)

    def test_malformed_allocated_native_string_is_freed_on_decode_error(self):
        fake = FakeCoreAudio([dict(endpoint_id=SELECTED, sessions=[session(session_id="bad\ud800")])])
        with self.assertRaises(subject.DiagnosticError):
            self.observe(fake)
        self.settled(fake)

    def test_deadline_after_native_acquisition_cannot_skip_release(self):
        fake = FakeCoreAudio()
        fake.expire_after = "manager:" + SELECTED + ":5"
        with self.assertRaises(subject.DiagnosticError):
            self.observe(fake)
        self.settled(fake)

    def test_primary_native_failure_retains_cleanup_error_without_masking_it(self):
        fake = FakeCoreAudio()
        fake.failures["target-simple:4"] = E_FAIL
        fake.uninitialize_error = RuntimeError("synthetic COM cleanup failure")
        with self.assertRaises(subject.DiagnosticError) as caught:
            self.observe(fake)
        self.assertIn("80004005", str(caught.exception))
        self.assertTrue(any("synthetic COM cleanup failure" in note
                            for note in getattr(caught.exception, "__notes__", [])))
        self.settled(fake)

    def test_cleanup_only_failure_inside_caller_except_remains_a_failure(self):
        fake = FakeCoreAudio()
        expected = fake.uninitialize_error = RuntimeError("synthetic COM cleanup failure")
        try:
            raise ValueError("unrelated caller exception")
        except ValueError:
            with self.assertRaises(RuntimeError) as caught:
                self.observe(fake)
        self.assertIs(caught.exception, expected)
        self.settled(fake)

    def test_successful_existing_apartment_is_balanced_but_failed_initialization_is_not(self):
        for code in (1, C.c_int32(0x80010106).value):
            with self.subTest(code=code):
                fake = FakeCoreAudio()
                fake.initialize_result = code
                if code == 1:
                    self.observe(fake)
                    self.assertEqual(fake.uninitialized, 1)
                else:
                    with self.assertRaises(subject.DiagnosticError):
                        self.observe(fake)
                    self.assertEqual(fake.uninitialized, 0)
                self.settled(fake)

    def test_public_snapshot_keeps_acquisition_and_release_on_one_fresh_mta_worker(self):
        fake = FakeCoreAudio()
        with patch.object(subject, "IS_WINDOWS", True), \
                patch.object(subject, "_system_library", return_value=fake.library):
            report = subject.observe_sessions(selected_endpoint_id=SELECTED, nvda_pid=TARGET_PID)
        self.assertEqual(report["status"], "OBSERVED")
        self.assertTrue(report["selected_endpoint_present"])
        self.assertEqual(report["audible_output"], "NOT_ESTABLISHED")
        self.assertNotEqual(fake.worker.ident, threading.get_ident())
        self.assertFalse(fake.worker.is_alive())
        self.settled(fake, expected_thread=fake.worker.ident)

    def test_public_worker_preserves_the_original_cleanup_baseexception(self):
        fake = FakeCoreAudio()
        expected = fake.uninitialize_error = KeyboardInterrupt("owned worker interrupted")
        with patch.object(subject, "IS_WINDOWS", True), \
                patch.object(subject, "_system_library", return_value=fake.library):
            with self.assertRaises(KeyboardInterrupt) as caught:
                subject.observe_sessions(selected_endpoint_id=SELECTED, nvda_pid=TARGET_PID)
        self.assertIs(caught.exception, expected)
        self.settled(fake, expected_thread=fake.worker.ident)

    def test_pending_native_call_is_not_returned_as_a_complete_snapshot(self):
        fake = FakeCoreAudio()
        fake.block_after = "manager:" + SELECTED + ":5"
        try:
            with patch.object(subject, "IS_WINDOWS", True), \
                    patch.object(subject, "_system_library", return_value=fake.library), \
                    patch.object(subject, "CLEANUP_WAIT_SECONDS", 0.01):
                with self.assertRaises(subject.CleanupPending):
                    subject.observe_sessions(selected_endpoint_id=SELECTED, nvda_pid=TARGET_PID,
                                             timeout=0.5)
            self.assertTrue(fake.blocked.is_set())
            self.assertTrue(fake.worker.is_alive())
        finally:
            fake.resume.set()
            if fake.worker is not None:
                fake.worker.join(2)
        self.assertFalse(fake.worker.is_alive())
        self.settled(fake, expected_thread=fake.worker.ident)


class SamplingContracts(unittest.TestCase):
    def sample(self, **kwargs):
        return subject.sample_sessions(selected_endpoint_id=SELECTED, nvda_pid=TARGET_PID, **kwargs)

    def test_owner_stop_stops_after_the_current_complete_observation(self):
        calls = []
        def observe(**kwargs):
            calls.append(kwargs)
            return {"sequence": len(calls)}
        report = self.sample(observe=observe, stop_requested=lambda: bool(calls),
                             clock=lambda: 0.0, sleep=lambda seconds: None)
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(report["snapshots"]), 1)
        self.assertEqual(report["ended_by"], "owner_stop")
        self.assertEqual(calls[0]["nvda_pid"], TARGET_PID)
        self.assertEqual(calls[0]["selected_endpoint_id"], SELECTED)

    def test_existing_owner_stop_performs_no_native_observation(self):
        calls = []
        report = self.sample(observe=lambda **kw: calls.append(kw), stop_requested=lambda: True)
        self.assertEqual(calls, [])
        self.assertEqual(report["snapshots"], [])
        self.assertEqual(report["ended_by"], "owner_stop")

    def test_sample_cap_is_independent_of_clock_progress(self):
        calls = []
        def observe(**kwargs):
            calls.append(kwargs)
            return {"sequence": len(calls)}
        report = self.sample(seconds=30.0, observe=observe, clock=lambda: 0.0,
                             sleep=lambda seconds: None)
        self.assertEqual(len(calls), 120)
        self.assertEqual(len(report["snapshots"]), 120)
        self.assertEqual(report["ended_by"], "sample_bound")

    def test_time_bound_stops_fresh_observations(self):
        now, calls = [0.0], []
        def pause(seconds):
            now[0] += seconds
        def observe(**kwargs):
            calls.append(kwargs)
            return {"sequence": len(calls)}
        report = self.sample(seconds=0.5, interval=0.25, observe=observe,
                             clock=lambda: now[0], sleep=pause)
        self.assertLessEqual(len(calls), 2)
        self.assertEqual(report["ended_by"], "time_bound")
        self.assertLessEqual(now[0], 0.5)

    def test_observer_baseexception_is_preserved_and_no_second_sample_is_attempted(self):
        calls, expected = [], KeyboardInterrupt("owned diagnostic stop")
        def observe(**kwargs):
            calls.append(kwargs)
            raise expected
        with self.assertRaises(KeyboardInterrupt) as caught:
            self.sample(observe=observe)
        self.assertIs(caught.exception, expected)
        self.assertEqual(len(calls), 1)

    def test_invalid_finite_bounds_reject_before_observation(self):
        cases = ({"seconds": 31.0}, {"seconds": float("nan")},
                 {"interval": 0.0}, {"interval": float("inf")},
                 {"timeout": 0.0}, {"timeout": float("nan")})
        for values in cases:
            with self.subTest(values=values):
                calls = []
                with self.assertRaises((subject.DiagnosticError, ValueError)):
                    self.sample(observe=lambda **kw: calls.append(kw), **values)
                self.assertEqual(calls, [])

    def test_output_budget_is_enforced_before_another_sample(self):
        calls = []
        def observe(**kwargs):
            calls.append(kwargs)
            return {"oversized": "x" * (4 * 1024**2)}
        with self.assertRaises(subject.DiagnosticError):
            self.sample(observe=observe, clock=lambda: 0.0, sleep=lambda seconds: None)
        self.assertEqual(len(calls), 1)


class CommandLineContracts(unittest.TestCase):
    def test_stop_sentinel_is_absent_initially_and_only_an_empty_regular_file_stops(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "owner-stop"
            stopped = subject._stop_probe(path)
            self.assertFalse(stopped())
            path.touch()
            self.assertTrue(stopped())
            with self.assertRaises(subject.DiagnosticError):
                subject._stop_probe(path)
            path.write_bytes(b"not an owner sentinel")
            with self.assertRaises(subject.DiagnosticError):
                stopped()

    def test_stop_sentinel_refuses_symlink_and_directory_metadata(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "owner-stop"
            stopped = subject._stop_probe(path)
            for mode in (stat.S_IFLNK | 0o777, stat.S_IFDIR | 0o700):
                with self.subTest(mode=mode), patch.object(
                        Path, "lstat", return_value=SimpleNamespace(st_mode=mode, st_size=0)):
                    with self.assertRaises(subject.DiagnosticError):
                        stopped()

    def test_existing_output_is_never_overwritten(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "report.json"
            original = b"existing evidence must remain exact\n"
            path.write_bytes(original)
            with self.assertRaises(FileExistsError):
                subject._save(path, {"status": "OBSERVED"})
            self.assertEqual(path.read_bytes(), original)

    def test_cli_retains_completed_snapshots_and_attempted_status_on_later_native_failure(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "report.json"
            completed = {"schema": 1, "status": "OBSERVED", "endpoints": [],
                         "actual_native": "CORE_AUDIO_SESSIONS_OBSERVED"}
            failure = subject.DiagnosticError("native sample failed after a complete observation")
            failure.add_note("original cleanup detail")
            with patch.object(subject, "observe_sessions", side_effect=[completed, failure]) as observe, \
                    redirect_stdout(io.StringIO()):
                code = subject.main(["--selected-endpoint-id", SELECTED, "--nvda-pid", str(TARGET_PID),
                                     "--output", str(path), "--seconds", "1", "--interval", "0.001"])
            report = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(code, 1)
            self.assertEqual(observe.call_count, 2)
            self.assertEqual(report["status"], "FAIL")
            self.assertNotEqual(report["actual_native"], "NOT_RUN")
            self.assertEqual(report["sample_count"], 1)
            self.assertEqual(report["snapshots"], [completed])
            self.assertIn("native sample failed after a complete observation", report["error"])
            self.assertTrue(any("original cleanup detail" in note for note in report["error_notes"]))

    def test_cli_does_not_call_attempted_native_work_not_run_when_first_observation_fails(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "report.json"
            with patch.object(subject, "observe_sessions", side_effect=subject.DiagnosticError("native failure")), \
                    redirect_stdout(io.StringIO()):
                code = subject.main(["--selected-endpoint-id", SELECTED, "--nvda-pid", str(TARGET_PID),
                                     "--output", str(path)])
            report = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(code, 1)
            self.assertEqual(report["status"], "FAIL")
            self.assertEqual(report["actual_native"], "ATTEMPTED")
            self.assertEqual(report["sample_count"], 0)
            self.assertEqual(report["snapshots"], [])


if __name__ == "__main__":
    unittest.main()
