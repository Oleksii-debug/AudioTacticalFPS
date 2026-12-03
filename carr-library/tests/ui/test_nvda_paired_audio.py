"""Portable contracts for the paired native diagnostic; no Windows/audio PASS."""
from copy import deepcopy
import ctypes as C
from hashlib import sha256
import importlib.util
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


probe = load("paired_audio_contract_subject", ROOT / "scripts/windows_nvda_paired_audio.py")
endpoint_fixture = load("paired_audio_endpoint_fixture", ROOT / "tests/ui/test_windows_render_endpoints.py")
capture_fixture = load("paired_audio_capture_fixture", ROOT / "tests/ui/test_windows_wasapi_capture.py")
endpoints = endpoint_fixture.subject
capture = capture_fixture.capture
reader = probe.load_source("windows_nvda_reader_smoke")
ADAPTER = r"ROOT\OWNED_AUDIO\0000"


class BothFlowMMDevice(endpoint_fixture.PropertyMMDevice):
    """Extend only COM-boundary fixtures; actual eAll walker/pair logic executes."""
    def __init__(self):
        super().__init__()
        self.enum_flows = []
        for rows in self.snapshots:
            rows.append(dict(state=1, flow=1, connectors=1, vt=31, endpoint="capture",
                             adapter="different opaque capture topology", instance=ADAPTER,
                             part="opaque capture connector"))
        self.property_rows["capture"] = []
        for name, factor, jack in (
                ("one", 1, str(endpoints.KSNODETYPE_SPEAKER)),
                ("two", 2, "dff21fe3-f70f-11d0-b917-00a0c9223196"),
                ("capture", 2, "dff21fe3-f70f-11d0-b917-00a0c9223196")):
            self.property_rows[name] = [
                (endpoints.AUDIO_ENDPOINT_PROPERTIES, 0, 19, factor),
                (endpoints.AUDIO_ENDPOINT_PROPERTIES, 8, 31, jack),
                (endpoints.CONTAINER_PROPERTY["fmtid"], 2, 72, str(endpoints.SYSTEM_CONTAINER))]
        self.property_rows["foreign"] = []

    def enumerate(self, this, flow, state, output):
        self.enum_flows.append(flow)
        if flow != 2:
            return endpoint_fixture.FAILURE
        return super().enumerate(this, 0, state, output)

    def property_store(self, endpoint):
        pointer = super().property_store(endpoint)
        callbacks, table, _, _ = self.objects[-1]
        signature = endpoints.CALL(endpoints.HRESULT, endpoints.PVOID,
                                  C.POINTER(endpoints._PropertyKey), C.POINTER(endpoints._PropVariant))
        original = signature(table[5])
        def value(this, key, output):
            identity = (str(UUID(bytes_le=bytes(key.contents.fmtid))), key.contents.pid)
            if identity != (endpoints.CONTAINER_PROPERTY["fmtid"], 2):
                return original(this, key, output)
            row = next(row for row in self.property_rows[endpoint] if row[:2] == identity)
            output.contents.vt = row[2]
            if row[2] == 72:
                blob = (C.c_ubyte * 16).from_buffer_copy(UUID(row[3]).bytes_le)
                address = C.cast(blob, endpoints.PVOID)
                self.buffers[address.value] = blob
                output.contents.value.pointer = address.value
            return 0
        callback = signature(value)
        callbacks.append((original, callback))
        table[5] = C.cast(callback, endpoints.PVOID).value
        return pointer

    def clear(self, pointer):
        value = pointer._obj
        if value.vt == 72 and value.value.pointer:
            self.free(endpoints.PVOID(value.value.pointer))
            value.value.pointer = None
        return super().clear(pointer)


class FlowBackend(capture_fixture.Backend):
    """Synthetic native boundary; real packet/WAV/refusal code is retained."""
    def __init__(self, flow, *, zero=False, close_error=False):
        raw = capture_fixture.pcm()
        packet = capture.Packet(b"\0" * 4 if zero else struct.pack("<hh", 0, 16384), 2, 0, 10, 20)
        super().__init__(capture.MixFormat.parse(raw), [packet],
                         identity="render" if flow == 0 else "capture", close_error=close_error)
        self.flow = flow
        self.buffer_frames = 480
        self.cleanup_complete = False

    def snapshot(self):
        row = super().snapshot()
        row["flow"] = self.flow
        return row

    def __exit__(self, kind, primary, tb):
        result = super().__exit__(kind, primary, tb)
        self.cleanup_complete = True
        return result


class PairedAudioContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name).resolve(strict=True)

    def observed(self):
        fake = BothFlowMMDevice()
        observer = endpoints._AllEndpointDiagnosticNative(
            fake.library, adapter_instance_id=ADAPTER, clock=fake.clock)
        rows = observer.observe()
        fake.assert_clean(self)
        return fake, dict(rows=rows, property_observations=observer.observations)

    def selected(self, outcome):
        return next(row for row in outcome["rows"] if row["endpoint_id"] == "one")

    def core(self, backend, leaf="stream.wav", **changes):
        clock = capture_fixture.Clock()
        return capture._capture_session(backend, backend.identity, self.directory / leaf,
            .25, 4096, clock=clock, wait=clock.wait, data_flow=backend.flow, **changes)

    def zero_core(self, leaf="zero.wav"):
        backend = FlowBackend(0, zero=True)
        with self.assertRaises(capture.CaptureError) as caught:
            self.core(backend, leaf)
        return caught.exception.evidence

    def test_actual_eall_walker_retains_both_flows_properties_and_all_owned_releases(self):
        fake, outcome = self.observed()
        pair = endpoints._capture_pair(outcome, self.selected(outcome))
        self.assertEqual(fake.enum_flows, [2, 2])
        self.assertEqual(pair["capture_endpoint"]["data_flow"], "eCapture")
        self.assertNotEqual(pair["capture_endpoint"]["adapter_device_id"],
                            pair["render_endpoint"]["adapter_device_id"])
        self.assertEqual(pair["capture_endpoint"]["adapter_instance_id"], ADAPTER)
        self.assertEqual(pair["container_scope"], "CORROBORATION_ONLY")
        self.assertTrue(pair["containers"]["eCapture"]["system_container"])
        self.assertEqual(pair["property_observations"][0], pair["property_observations"][1])
        self.assertEqual(endpoints._Native.data_flow, 0)

    def test_public_pair_worker_owns_native_library_and_unknown_policy_never_loads_it(self):
        fake = BothFlowMMDevice()
        prepared = dict(endpoint_id="one", adapter_device_id="topology-one",
                        adapter_instance_id=ADAPTER, state=1, data_flow="eRender", connector_count=1)
        with patch.object(endpoints, "IS_WINDOWS", True), \
             patch.object(endpoints, "_system_library", return_value=fake.library):
            pair = endpoints.observe_capture_pair(prepared, selection_policy=endpoints.OWNED_SPEAKERS_POLICY)
        self.assertEqual(pair["render_endpoint"], prepared)
        self.assertNotEqual(fake.worker.ident, threading.get_ident())
        fake.assert_clean(self, owner_thread=fake.worker.ident)
        with patch.object(endpoints, "_system_library") as library:
            for value in (None, False, "default", "owned-speakers-v2"):
                with self.subTest(value=value), self.assertRaises(endpoints.InventoryError):
                    endpoints.observe_capture_pair(prepared, selection_policy=value)
            library.assert_not_called()
        native_error = RuntimeError("can't start new thread")
        with patch.object(endpoints, "IS_WINDOWS", True), \
             patch.object(threading, "_start_new_thread", side_effect=native_error), \
             patch.object(endpoints, "_system_library") as library:
            with self.assertRaises(RuntimeError) as refused:
                endpoints.observe_capture_pair(prepared, selection_policy=endpoints.OWNED_SPEAKERS_POLICY)
            self.assertIs(refused.exception, native_error)
            library.assert_not_called()

    def test_missing_multiple_and_foreign_capture_are_refused_despite_shared_container(self):
        _, original = self.observed()
        render = self.selected(original)
        for mode in ("missing", "multiple", "foreign"):
            outcome = deepcopy(original)
            captures = [row for row in outcome["rows"] if row["data_flow"] == "eCapture"]
            row, = captures
            if mode == "missing":
                outcome["rows"].remove(row)
                for items in outcome["property_observations"]:
                    items[:] = [item for item in items if item["endpoint"]["data_flow"] != "eCapture"]
            elif mode == "multiple":
                extra = {**row, "endpoint_id": "another opaque capture"}
                outcome["rows"].append(extra)
                for items in outcome["property_observations"]:
                    item = deepcopy(next(item for item in items if item["endpoint"] == row))
                    item["endpoint"] = dict(extra)
                    items.append(item)
                    items.sort(key=lambda item: item["endpoint"]["endpoint_id"])
            else:
                row["adapter_instance_id"] = r"ROOT\FOREIGN\0000"
                for items in outcome["property_observations"]:
                    items[:] = [item for item in items if item["endpoint"]["data_flow"] != "eCapture"]
            with self.subTest(mode=mode), self.assertRaises(endpoints.InventoryError):
                endpoints._capture_pair(outcome, render)

    def test_capture_properties_connector_or_container_cannot_change_between_passes(self):
        _, original = self.observed()
        for field in ("connected_connector_id", "properties", "endpoint"):
            changed = deepcopy(original)
            row = next(item for item in changed["property_observations"][1]
                       if item["endpoint"]["data_flow"] == "eCapture")
            if field == "connected_connector_id":
                row[field] += " changed"
            elif field == "properties":
                row[field][-1]["value"] = "changed"
            else:
                row[field]["adapter_device_id"] += " changed"
            with self.subTest(field=field), self.assertRaises(endpoints.InventoryError):
                endpoints._capture_pair(changed, self.selected(original))

    def test_container_type_zero_missing_and_other_value_remain_refused(self):
        _, original = self.observed()
        for mode in ("type", "zero", "missing", "other"):
            changed = deepcopy(original)
            for items in changed["property_observations"]:
                item = next(item for item in items if item["endpoint"]["data_flow"] == "eCapture")
                container = next(row for row in item["properties"] if row["key"] == endpoints.CONTAINER_PROPERTY)
                if mode == "type":
                    container["vartype"] = 31
                elif mode == "missing":
                    item["properties"].remove(container)
                else:
                    container["value"] = ("00000000-0000-0000-0000-000000000000" if mode == "zero"
                                          else "11111111-1111-1111-1111-111111111111")
            with self.subTest(mode=mode), self.assertRaises(endpoints.InventoryError):
                endpoints._capture_pair(changed, self.selected(original))

    def test_prepared_speaker_full_identity_is_independent_of_new_capture(self):
        _, outcome = self.observed()
        for key in ("endpoint_id", "adapter_device_id", "adapter_instance_id", "data_flow"):
            wrong = dict(self.selected(outcome))
            wrong[key] += " different"
            with self.subTest(key=key), self.assertRaises(endpoints.InventoryError):
                endpoints._capture_pair(outcome, wrong)
        for key in ("state", "connector_count"):
            wrong = {**self.selected(outcome), key: True}
            self.assertRaises(endpoints.InventoryError, endpoints._capture_pair, outcome, wrong)

    def test_actual_native_initialize_uses_loopback_only_for_render(self):
        for flow, flags in ((0, 0x20000), (1, 0)):
            native = capture._NativeWasapi("literal endpoint", data_flow=flow)
            raw = capture_fixture.pcm()
            calls = []
            class Function:
                def __init__(self, callback):
                    self.callback = callback
                def __call__(self, *args):
                    return self.callback(*args)
            def create(clsid, outer, context, iid, output):
                C.cast(output, capture.PPTR)[0] = capture.PTR(101)
                return 0
            ole = SimpleNamespace(CoInitializeEx=Function(lambda *a: 0),
                CoUninitialize=Function(lambda: None), CoTaskMemFree=Function(lambda *a: None),
                CoCreateInstance=Function(create))
            def invoke(pointer, slot, types, args, operation, allowed=(0,)):
                calls.append((operation, types, args))
                if operation == "IMMDevice.GetState":
                    C.cast(args[0], C.POINTER(capture.U32))[0] = 1
                elif operation == "IMMEndpoint.GetDataFlow":
                    C.cast(args[0], C.POINTER(capture.I32))[0] = flow
                elif operation == "IAudioClient.GetBufferSize":
                    C.cast(args[0], C.POINTER(capture.U32))[0] = 480
                return 0
            with self.subTest(flow=flow), patch.object(capture.sys, "platform", "win32"), \
                 patch.object(capture.ctypes, "WinDLL", return_value=ole, create=True), \
                 patch.object(native, "_call", side_effect=invoke), \
                 patch.object(native, "_interface", return_value=capture.PTR(102)), \
                 patch.object(native, "_id", return_value="literal endpoint"), \
                 patch.object(native, "_mix", return_value=raw), \
                 patch.object(native, "close") as close:
                try:
                    self.assertIs(native.__enter__(), native)
                    initialized = [row for row in calls if row[0].startswith("IAudioClient.Initialize")]
                    self.assertEqual(len(initialized), 1)
                    self.assertEqual(initialized[0][2][:4], (0, flags, 10_000_000, 0))
                    self.assertEqual(initialized[0][1], (capture.I32, capture.U32, capture.I64,
                                                        capture.I64, capture.PTR, capture.PTR))
                    self.assertEqual(native.buffer_frames, 480)
                finally:
                    # These fixture pointer numbers are never dereferenced/released as real COM.
                    native.close()
                    native.references.clear()
                close.assert_called_once()
        for invalid in (True, 2, -1, "eCapture"):
            self.assertRaises(capture.CaptureError, capture._NativeWasapi, "literal", data_flow=invalid)

    def test_actual_capture_protocol_preserves_capture_payload_format_and_closed_wav(self):
        backend = FlowBackend(1)
        core = self.core(backend)
        self.assertEqual(core["capture_api"], "WASAPI IAudioCaptureClient eCapture")
        self.assertEqual(core["stream_flags"], 0)
        self.assertEqual(core["nonzero_samples"], 1)
        self.assertEqual(core["native_buffer_frames"], 480)
        self.assertTrue(core["native_cleanup_complete"] and core["wav_finalized_and_closed"])
        result = probe.stream_observation(core, endpoint_id="capture", data_flow=1,
                                          path=self.directory / "stream.wav")
        self.assertEqual(result["signal_observation"], "NON_SILENT_SAMPLES")
        self.assertEqual(result["audio_acceptance"], "NOT_QUALIFIED_BY_DIAGNOSTIC")
        self.assertNotEqual(core["status"], "PASS")

    def test_all_zero_original_signal_failure_retains_actual_closed_bytes_and_hash(self):
        core = self.zero_core()
        self.assertEqual(core["status"], "FAIL")
        self.assertEqual(core["nonzero_samples"], 0)
        self.assertEqual(core["audio_sha256"], sha256(b"\0" * 4).hexdigest())
        self.assertEqual(core["packets"][0]["payload_sha256"], sha256(b"\0" * 4).hexdigest())
        result = probe.stream_observation(core, endpoint_id="render", data_flow=0,
                                          path=self.directory / "zero.wav")
        self.assertEqual(result["strict_capture_status"], "FAIL")
        self.assertEqual(result["signal_observation"], "ZERO_SAMPLES")
        self.assertNotEqual(result["observation"], "PASS")

    def test_wrong_flow_or_mid_capture_change_never_becomes_a_complete_observation(self):
        for change in ("initial", "during"):
            backend = FlowBackend(1)
            real = backend.snapshot
            def snapshot():
                row = real()
                if change == "initial" or backend.reads:
                    row["flow"] = 0
                return row
            backend.snapshot = snapshot
            with self.subTest(change=change), self.assertRaises(capture.CaptureError) as caught:
                self.core(backend, change + ".wav")
            self.assertFalse(caught.exception.evidence.get("observation_completed", False))
            self.assertTrue(backend.cleanup_complete)

    def test_failed_native_close_and_wav_close_cannot_be_observed_as_complete(self):
        backend = FlowBackend(0, close_error=True)
        with self.assertRaises(capture.CaptureError) as caught:
            self.core(backend, "close.wav")
        self.assertFalse(caught.exception.evidence["native_cleanup_complete"])
        self.assertRaises(AssertionError, probe.stream_observation, caught.exception.evidence,
                          endpoint_id="render", data_flow=0, path=self.directory / "close.wav")
        valid = self.zero_core()
        for field in ("native_cleanup_complete", "wav_finalized_and_closed", "observation_completed"):
            invalid = {**valid, field: False}
            self.assertRaises(AssertionError, probe.stream_observation, invalid,
                              endpoint_id="render", data_flow=0, path=self.directory / "zero.wav")

    def test_hash_route_or_error_substitution_cannot_relabel_an_observation(self):
        valid = self.zero_core()
        for update in ({"wav_sha256": "0" * 64}, {"status": "PASS"},
                       {"error": "CaptureError: device disconnected"}, {"data_flow": "eCapture"},
                       {"error_notes": ["owned release failed"]}, {"stream_flags": 0}):
            self.assertRaises(AssertionError, probe.stream_observation, {**valid, **update},
                              endpoint_id="render", data_flow=0, path=self.directory / "zero.wav")

    def test_queued_nonce_requires_fresh_full_owned_native_source(self):
        marker = reader.spoken_source_marker("a" * 32)
        source = "Paired audio diagnostic " + marker + "."
        row = dict(kind="speech", sequence=8, target_pid=42, text=[source],
                   focus=dict(process_id=42, hwnd=77, role="EDITABLETEXT",
                              name=probe.SOURCE_NAME, text_info=source))
        options = dict(after=7, pid=42, hwnd=77, marker=marker, source=source)
        self.assertIs(probe.queued_nonce(reader, [row], **options), row)
        for key, value in (("sequence", 7), ("target_pid", 99), ("text", [marker[:-1]])):
            self.assertIsNone(probe.queued_nonce(reader, [{**row, key: value}], **options))
        for key, value in (("hwnd", 78), ("role", "STATICTEXT"), ("text_info", source + " changed")):
            altered = {**row, "focus": {**row["focus"], key: value}}
            with self.subTest(key=key), self.assertRaises(AssertionError):
                probe.queued_nonce(reader, [altered], **options)

    def test_both_real_worker_scopes_settle_and_keep_zero_render_separate_from_capture_signal(self):
        pair = dict(render_endpoint=dict(endpoint_id="render"),
                    capture_endpoint=dict(endpoint_id="capture"))
        backends = []
        def backend(endpoint, *, data_flow):
            value = FlowBackend(data_flow, zero=data_flow == 0)
            self.assertEqual(value.identity, endpoint)
            backends.append(value)
            return value
        streams = probe.PairedStreams(capture, pair, self.directory, 123)
        # Render session observation stops at the native read-only boundary.
        with patch.object(capture, "_NativeWasapi", side_effect=backend), \
             patch.object(FlowBackend, "audio_diagnostics",
                          return_value={"status": "FIXTURE_NOT_NATIVE"}, create=True):
            streams.start()
            end = time.monotonic() + 1
            while (len(backends) < 2 or not all(value.reads for value in backends)) and time.monotonic() < end:
                time.sleep(.005)
            report = {}
            streams.finish(report)
        self.assertTrue(all(value.cleanup_complete for value in backends))
        self.assertTrue(all(row["native_worker_settled"] for row in report.values()))
        self.assertEqual(report["render_loopback"]["strict_capture_status"], "FAIL")
        self.assertEqual(report["paired_capture"]["signal_observation"], "NON_SILENT_SAMPLES")
        self.assertTrue(all(not row["thread"].is_alive() for row in streams.rows.values()))

    def test_interrupted_first_join_still_stops_and_attempts_both_owners(self):
        pair = dict(render_endpoint=dict(endpoint_id="render"),
                    capture_endpoint=dict(endpoint_id="capture"))
        streams = probe.PairedStreams(capture, pair, self.directory, 123)
        calls, primary = [], KeyboardInterrupt("first join interrupted")
        class Owner:
            def __init__(self, name):
                self.name, self.attempts, self.settled = name, 0, False
            def join(self, timeout):
                if not streams.stop.is_set():
                    raise AssertionError("Both streams must stop before either join")
                calls.append(self.name)
                self.attempts += 1
                if self.name == "render" and self.attempts <= 2:
                    raise primary
                self.settled = True
            def is_alive(self):
                return not self.settled
        streams.rows["render_loopback"]["thread"] = Owner("render")
        streams.rows["paired_capture"]["thread"] = Owner("capture")
        for row in streams.rows.values():
            row["done"].set()  # fixture target has already left its native scope
        report = {}
        with self.assertRaises(KeyboardInterrupt) as caught:
            streams.finish(report)
        self.assertIs(caught.exception, primary)
        self.assertEqual(calls, ["render", "capture", "render", "render"])
        self.assertEqual(set(report), {"render_loopback", "paired_capture"})
        self.assertTrue(all(row["native_worker_settled"] for row in report.values()))
        self.assertTrue(streams.cleanup_wait["all_workers_settled"])

    def test_cleanup_deadline_retains_enclosing_scope_until_real_capture_worker_settles(self):
        pair = dict(render_endpoint=dict(endpoint_id="render"),
                    capture_endpoint=dict(endpoint_id="capture"))
        blocked, release, exited = threading.Event(), threading.Event(), threading.Event()
        backends, held, errors, report = [], [], [], {}
        class BlockedBackend(FlowBackend):
            def packet(self, remaining):
                blocked.set()
                if not release.wait(3):
                    raise TimeoutError("controlled native fixture was not released")
                return super().packet(remaining)
        def backend(endpoint, *, data_flow):
            value = BlockedBackend(1) if data_flow else FlowBackend(0, zero=True)
            backends.append(value)
            return value
        with patch.object(probe, "CLEANUP_DEADLINE_SECONDS", .02), \
             patch.object(capture, "_NativeWasapi", side_effect=backend), \
             patch.object(FlowBackend, "audio_diagnostics",
                          return_value={"status": "FIXTURE_NOT_NATIVE"}, create=True):
            streams = probe.PairedStreams(capture, pair, self.directory, 123)
            streams.start()
            self.assertTrue(blocked.wait(1))
            def finish():
                try:
                    with (self.directory / "held-enclosing-owner").open("xb") as stream:
                        held.append(stream)
                        streams.finish(report)
                except BaseException as error:
                    errors.append(error)
                finally:
                    exited.set()
            target = streams.rows["paired_capture"]
            real_join, joins = target["thread"].join, []
            def interrupted_join(timeout):
                self.assertTrue(target["done"].is_set())
                joins.append(timeout)
                if len(joins) <= 2:
                    raise KeyboardInterrupt("interrupted target join")
                return real_join(timeout)
            # Model CPython's interrupted-join sentinel defect while the real
            # native target is still blocked. Its own finally event is decisive.
            with patch.object(target["thread"], "is_alive", return_value=False), \
                 patch.object(target["thread"], "join", side_effect=interrupted_join):
                caller = threading.Thread(target=finish)
                caller.start()
                try:
                    deadline = time.monotonic() + 1
                    while not streams.cleanup_wait["deadline_exceeded"] and time.monotonic() < deadline:
                        time.sleep(.005)
                    self.assertTrue(streams.cleanup_wait["deadline_exceeded"])
                    self.assertTrue(caller.is_alive())
                    self.assertFalse(exited.is_set())
                    self.assertTrue(held and not held[0].closed)
                    self.assertFalse(target["done"].is_set())
                    self.assertFalse(joins)
                    self.assertFalse(streams.cleanup_wait["all_workers_settled"])
                finally:
                    release.set()
                    caller.join(3)
            self.assertEqual(len(joins), 3)
            self.assertFalse(caller.is_alive())
            self.assertEqual(len(errors), 1)
            self.assertIsInstance(errors[0], TimeoutError)
            self.assertTrue(held[0].closed)
            self.assertTrue(streams.cleanup_wait["all_workers_settled"])
            self.assertTrue(all(value.cleanup_complete for value in backends))
            self.assertTrue(all(row["native_worker_settled"] for row in report.values()))

    def test_paired_inventory_deadline_retains_scope_until_actual_com_worker_cleanup(self):
        fake = BothFlowMMDevice()
        fake.block_on = "collection1:3"
        prepared = dict(endpoint_id="one", adapter_device_id="topology-one",
                        adapter_instance_id=ADAPTER, state=1, data_flow="eRender", connector_count=1)
        held, errors, results = [], [], []
        exited = threading.Event()
        retained_wait = endpoints._retain_observer_until_settled
        with patch.object(endpoints, "IS_WINDOWS", True), \
             patch.object(endpoints, "_retain_observer_until_settled",
                          side_effect=lambda worker, completed, seconds: retained_wait(worker, completed, .03)), \
             patch.object(endpoints, "_system_library", return_value=fake.library):
            def observe():
                try:
                    with (self.directory / "held-inventory-owner").open("xb") as stream:
                        held.append(stream)
                        results.append(endpoints.observe_capture_pair(prepared,
                            selection_policy=endpoints.OWNED_SPEAKERS_POLICY, timeout=2))
                except BaseException as error:
                    errors.append(error)
                finally:
                    exited.set()
            caller = threading.Thread(target=observe)
            caller.start()
            try:
                self.assertTrue(fake.blocked.wait(1))
                with patch.object(fake.worker, "is_alive", return_value=False):
                    caller.join(.15)
                    self.assertTrue(caller.is_alive())
                    self.assertFalse(exited.is_set())
                    self.assertTrue(held and not held[0].closed)
                    fake.resume.set()
                    caller.join(3)
            finally:
                fake.resume.set()
                caller.join(3)
            self.assertFalse(caller.is_alive())
            self.assertFalse(results)
            self.assertEqual(len(errors), 1)
            self.assertIsInstance(errors[0], endpoints.InventoryError)
            self.assertIn("cleanup deadline", str(errors[0]))
            self.assertTrue(held[0].closed)
            fake.assert_clean(self, owner_thread=fake.worker.ident)

    def test_partial_startup_native_error_stays_primary_and_other_owner_is_stopped(self):
        pair = dict(render_endpoint=dict(endpoint_id="render"),
                    capture_endpoint=dict(endpoint_id="capture"))
        streams = probe.PairedStreams(capture, pair, self.directory, 123)
        original = capture.CaptureError("actual native startup failure")
        def backend(endpoint, *, data_flow):
            if data_flow == 0:
                raise original
            return FlowBackend(data_flow)
        with patch.object(capture, "_NativeWasapi", side_effect=backend):
            with self.assertRaises(capture.CaptureError) as caught:
                streams.start()
            self.assertIs(caught.exception, original)
            report = {}
            with self.assertRaises(capture.CaptureError) as finished:
                streams.finish(report)
            self.assertIs(finished.exception, original)
        self.assertTrue(all(not row["thread"].is_alive() for row in streams.rows.values()))
        self.assertIn("actual native startup failure", report["render_loopback"]["original_error"])
        # Exercise the real Thread.start cleanup of _limbo when its native
        # creation primitive refuses the second worker. No done event is invented.
        refused = RuntimeError("can't start new thread")
        refused_directory = self.directory / "creation-refused"
        refused_directory.mkdir()
        refused_streams = probe.PairedStreams(capture, pair, refused_directory, 123)
        native_factory = threading._start_new_thread
        starts, backends, failed, settled = [], [], [], []
        def refuse_second(function, args):
            starts.append(function)
            if len(starts) == 2:
                raise refused
            return native_factory(function, args)
        def acquired_backend(endpoint, *, data_flow):
            value = FlowBackend(data_flow, zero=data_flow == 0)
            backends.append(value)
            return value
        report = {}
        with patch.object(threading, "_start_new_thread", side_effect=refuse_second), \
             patch.object(capture, "_NativeWasapi", side_effect=acquired_backend), \
             patch.object(FlowBackend, "audio_diagnostics",
                          return_value={"status": "FIXTURE_NOT_NATIVE"}, create=True):
            try:
                refused_streams.start()
            except BaseException as error:
                failed.append(error)
            finally:
                try:
                    refused_streams.finish(report)
                except BaseException as error:
                    settled.append(error)
        self.assertEqual(len(starts), 2)
        self.assertEqual(failed, [refused])
        self.assertEqual(settled, [refused])
        acquired = refused_streams.rows["render_loopback"]
        missing = refused_streams.rows["paired_capture"]
        self.assertTrue(acquired["done"].is_set())
        self.assertFalse(acquired["thread"].is_alive())
        self.assertEqual(len(backends), 1)
        self.assertTrue(backends[0].cleanup_complete)
        self.assertTrue(report["render_loopback"]["native_worker_settled"])
        self.assertEqual(missing["acquisition"], "NOT_ACQUIRED")
        self.assertIsNone(missing["thread"].ident)
        self.assertFalse(missing["done"].is_set())
        self.assertEqual(report["paired_capture"]["observation"], "NOT_STARTED")
        self.assertNotIn("native_worker_settled", report["paired_capture"])
        self.assertTrue(refused_streams.cleanup_wait["all_workers_settled"])

        # A native target can exist before Thread._bootstrap sets ident/_started.
        # Interrupt that real handoff and keep the caller's file open until the
        # target actually enters, leaves its native/WAV scope and sets done.
        uncertain_directory = self.directory / "handoff-interrupted"
        uncertain_directory.mkdir()
        uncertain = probe.PairedStreams(capture, pair, uncertain_directory, 123)
        entered, release, exited = threading.Event(), threading.Event(), threading.Event()
        interrupt = KeyboardInterrupt("native thread handoff interrupted")
        starts, held, failures, finish_errors, report = [], [], [], [], {}
        def interrupt_second(function, args):
            starts.append(function)
            if len(starts) == 2:
                def delayed_bootstrap():
                    entered.set()
                    release.wait(3)
                    function(*args)
                native_factory(delayed_bootstrap, ())
                raise interrupt
            return native_factory(function, args)
        with patch.object(probe, "CLEANUP_DEADLINE_SECONDS", .02), \
             patch.object(capture, "_NativeWasapi", side_effect=acquired_backend), \
             patch.object(FlowBackend, "audio_diagnostics",
                          return_value={"status": "FIXTURE_NOT_NATIVE"}, create=True):
            with patch.object(threading, "_start_new_thread", side_effect=interrupt_second):
                try:
                    uncertain.start()
                except BaseException as error:
                    failures.append(error)
            target = uncertain.rows["paired_capture"]
            def finish_uncertain():
                try:
                    with (uncertain_directory / "held-owner").open("xb") as stream:
                        held.append(stream)
                        uncertain.finish(report)
                except BaseException as error:
                    finish_errors.append(error)
                finally:
                    exited.set()
            caller = threading.Thread(target=finish_uncertain)
            caller.start()
            try:
                self.assertTrue(entered.wait(1))
                self.assertEqual(failures, [interrupt])
                self.assertEqual(target["acquisition"], "START_UNCONFIRMED")
                self.assertIsNone(target["thread"].ident)
                self.assertFalse(target["done"].is_set())
                self.assertFalse(endpoints._confirmed_thread_creation_failure(
                    target["thread"], RuntimeError("can't start new thread")))
                deadline = time.monotonic() + 1
                while not uncertain.cleanup_wait["deadline_exceeded"] and time.monotonic() < deadline:
                    time.sleep(.005)
                self.assertTrue(uncertain.cleanup_wait["deadline_exceeded"])
                self.assertTrue(held and not held[0].closed)
                self.assertFalse(exited.is_set())
                self.assertFalse(target["done"].is_set())
            finally:
                release.set()
                caller.join(3)
            self.assertFalse(caller.is_alive())
            self.assertEqual(finish_errors, [interrupt])
            self.assertTrue(any("deadline" in note for note in getattr(interrupt, "__notes__", ())))
            self.assertTrue(held[0].closed)
            self.assertTrue(target["done"].is_set())
            self.assertTrue(report["paired_capture"]["target_finally_observed"])
            self.assertTrue(report["paired_capture"]["native_worker_settled"])
            self.assertEqual(report["paired_capture"]["acquisition"], "START_UNCONFIRMED")
            self.assertTrue(uncertain.cleanup_wait["all_workers_settled"])

        # Failure of the final timestamp must not erase the target-finally witness.
        clock_error = RuntimeError("final target clock failed")
        other = probe.PairedStreams(capture, pair, self.directory, 123)
        row = other.rows["render_loopback"]
        core = {"status": "CAPTURED", "fixture": "not native evidence"}
        with patch.object(capture, "_NativeWasapi", return_value=object()), \
             patch.object(capture, "_capture_session", return_value=core), \
             patch.object(probe.time, "monotonic", side_effect=clock_error):
            other._run(row)
        self.assertTrue(row["done"].is_set())
        self.assertIs(row["error"], clock_error)
        self.assertIs(row["core"], core)

    def test_speech_interval_must_overlap_both_complete_original_captures(self):
        row = dict(observation="COMPLETE", native_worker_settled=True,
                   target_finally_observed=True, ready_at=1.0, finished_at=5.0)
        report = dict(gesture_started_at=2.0, queued_speech_observed_at=3.0,
                      streams=dict(render_loopback=dict(row), paired_capture=dict(row)))
        probe.validate_overlap(report)
        for change in ({"ready_at": 2.5}, {"finished_at": 3.0}, {"native_worker_settled": False},
                       {"observation": "CLEANUP_NOT_CONFIRMED"}, {"target_finally_observed": False}):
            invalid = deepcopy(report)
            invalid["streams"]["paired_capture"].update(change)
            self.assertRaises(AssertionError, probe.validate_overlap, invalid)
        self.assertRaises(AssertionError, probe.validate_overlap, {**report, "streams": {}})

    def test_explicit_render_observation_keeps_capture_access_denial_primary(self):
        pair = dict(render_endpoint=dict(endpoint_id="render"),
                    capture_endpoint=dict(endpoint_id="capture"))
        backends = []
        class Denied(FlowBackend):
            def __enter__(self):
                self.cleanup_complete = True
                raise capture.CaptureError(
                    "IAudioClient.Initialize(shared eCapture) failed: HRESULT 0x80070005")
        def backend(endpoint, *, data_flow):
            value = Denied(data_flow) if data_flow else FlowBackend(data_flow)
            backends.append(value)
            return value
        streams = probe.PairedStreams(capture, pair, self.directory, 123)
        report, finished, original = {}, [], None
        with patch.object(capture, "_NativeWasapi", side_effect=backend), \
             patch.object(FlowBackend, "audio_diagnostics",
                          return_value={"status": "FIXTURE_NOT_NATIVE"}, create=True):
            try:
                with self.assertRaises(capture.CaptureError) as caught:
                    streams.start()  # The unchanged default still refuses the pair.
                original = caught.exception
                followup = streams.observe_render_after_capture_denial(original)
                self.assertEqual(followup["paired_capture"], "FAIL_ACCESS_DENIED")
                self.assertEqual(followup["capture_retries"], 0)
                self.assertEqual(followup["privacy_changes"], "NONE")
                self.assertFalse(streams.stop.is_set())
                start = time.monotonic()
                deadline = start + 1
                while not any(value.flow == 0 and value.reads for value in backends):
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(.005)
                queued = time.monotonic()
                time.sleep(.03)
            finally:
                try:
                    streams.finish(report)
                except BaseException as error:
                    finished.append(error)
        self.assertEqual(finished, [original])
        self.assertTrue(all(value.cleanup_complete for value in backends))
        self.assertTrue(all(not row["thread"].is_alive() for row in streams.rows.values()))
        self.assertTrue(streams.cleanup_wait["all_workers_settled"])
        self.assertEqual(report["render_loopback"]["signal_observation"], "NON_SILENT_SAMPLES")
        self.assertEqual(report["paired_capture"]["capture"]["status"], "FAIL")
        interval = dict(streams=report, gesture_started_at=start, queued_speech_observed_at=queued)
        self.assertEqual(probe.validate_render_overlap(interval)["paired_audio_acceptance"], "FAIL")
        self.assertRaises(AssertionError, probe.validate_overlap, interval)

    def test_render_followup_refuses_other_failures_and_unsettled_capture(self):
        expected = "IAudioClient.Initialize(shared eCapture) failed: HRESULT 0x80070005"
        def candidate():
            pair = dict(render_endpoint=dict(endpoint_id="render"),
                        capture_endpoint=dict(endpoint_id="capture"))
            value = probe.PairedStreams(capture, pair, self.directory, 123)
            value.started = True
            row = value.rows["paired_capture"]
            core = dict(status="FAIL", endpoint_id="capture", data_flow="eCapture", stream_flags=0,
                error="CaptureError: " + expected, error_notes=[], native_cleanup_complete=True,
                wav_finalized_and_closed=False, frames=0, nonzero_samples=0)
            error = capture.CaptureError("WASAPI capture did not qualify: " + expected, core)
            row.update(acquisition="STARTED", core=core, error=error)
            row["done"].set()
            render = value.rows["render_loopback"]
            render.update(acquisition="STARTED", ready_at=1.0)
            render["ready"].set()
            return value, error
        for changed in ("other-error-object", "capture-running", "capture-ready", "cleanup-pending",
                        "wrong-flow", "wrong-endpoint", "other-hresult", "cleanup-note",
                        "started-samples", "render-ended", "owner-stopped", "capture-unconfirmed"):
            with self.subTest(changed=changed):
                value, error = candidate()
                denied, render = value.rows["paired_capture"], value.rows["render_loopback"]
                if changed == "other-error-object":
                    error = capture.CaptureError(str(error), error.evidence)
                elif changed == "capture-running":
                    denied["done"].clear()
                elif changed == "capture-ready":
                    denied["ready"].set()
                elif changed == "cleanup-pending":
                    denied["core"]["native_cleanup_complete"] = False
                elif changed == "wrong-flow":
                    denied["core"]["data_flow"] = "eRender"
                elif changed == "wrong-endpoint":
                    denied["core"]["endpoint_id"] = "foreign"
                elif changed == "other-hresult":
                    denied["core"]["error"] = "CaptureError: HRESULT 0x88890004"
                elif changed == "cleanup-note":
                    error.add_note("Native cleanup remains uncertain")
                elif changed == "started-samples":
                    denied["core"]["frames"] = 1
                elif changed == "render-ended":
                    render["done"].set()
                elif changed == "owner-stopped":
                    value.stop.set()
                elif changed == "capture-unconfirmed":
                    denied["acquisition"] = "START_UNCONFIRMED"
                with self.assertRaises(AssertionError):
                    value.observe_render_after_capture_denial(error)

    def test_private_profile_snapshots_preserve_exact_before_and_after_bytes(self):
        source = self.directory / "nvda.ini"
        initial = b"\xef\xbb\xbf[general]\r\nsaveConfigurationOnExit = False\r\n"
        source.write_bytes(initial)
        before = self.directory / "profile-before.ini"
        first = probe.preserve_profile_snapshot(source, before)
        self.assertEqual(first, dict(file=before.name, bytes=len(initial),
                                     sha256=sha256(initial).hexdigest()))
        changed = initial + b"schemaVersion = 20\r\n"
        source.write_bytes(changed)
        after = self.directory / "profile-after.ini"
        second = probe.preserve_profile_snapshot(source, after)
        self.assertEqual(before.read_bytes(), initial)
        self.assertEqual(after.read_bytes(), changed)
        self.assertEqual(source.read_bytes(), changed)
        self.assertNotEqual(first["sha256"], second["sha256"])
        with self.assertRaises(FileExistsError):
            probe.preserve_profile_snapshot(source, before)
        self.assertEqual(before.read_bytes(), initial)
        source.write_bytes(b"x" * 65537)
        with self.assertRaises(AssertionError):
            probe.preserve_profile_snapshot(source, self.directory / "oversized.ini")
        self.assertFalse((self.directory / "oversized.ini").exists())

    def test_render_overlap_keeps_failed_pair_and_existing_interval_bounds(self):
        row = dict(observation="COMPLETE", native_worker_settled=True,
                   target_finally_observed=True, ready_at=1.0, finished_at=5.0,
                   signal_observation="NO_PACKETS", strict_capture_status="FAIL")
        report = dict(gesture_started_at=2.0, queued_speech_observed_at=3.0,
                      streams=dict(render_loopback=row, paired_capture={"observation": "FAIL"}))
        result = probe.validate_render_overlap(report)
        self.assertEqual(result["signal_observation"], "NO_PACKETS")
        self.assertEqual(result["strict_capture_status"], "FAIL")
        self.assertEqual(result["paired_audio_acceptance"], "FAIL")
        self.assertRaises(AssertionError, probe.validate_overlap, report)
        for change in ({"ready_at": 2.5}, {"finished_at": 3.0}, {"native_worker_settled": False},
                       {"observation": "CLEANUP_NOT_CONFIRMED"}, {"target_finally_observed": False}):
            invalid = deepcopy(report)
            invalid["streams"]["render_loopback"].update(change)
            self.assertRaises(AssertionError, probe.validate_render_overlap, invalid)

    def test_arbitrary_source_loader_and_replaced_original_wave_are_refused(self):
        with patch.object(probe.importlib.util, "spec_from_file_location") as loader:
            self.assertRaises(AssertionError, probe.load_source, "../../unrelated")
            loader.assert_not_called()
        valid = self.zero_core()
        path = self.directory / "zero.wav"
        raw = bytearray(path.read_bytes())
        raw[-1] ^= 1
        path.write_bytes(raw)
        self.assertRaises(AssertionError, probe.stream_observation, valid,
                          endpoint_id="render", data_flow=0, path=path)


if __name__ == "__main__":
    unittest.main()
