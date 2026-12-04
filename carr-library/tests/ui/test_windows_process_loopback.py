"""Portable native-boundary contracts; no actual NVDA/WASAPI qualification."""
import ctypes as C
import hashlib
import importlib.util
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock
import uuid

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/windows_process_loopback.py"
spec = importlib.util.spec_from_file_location("_owned_process_loopback_tests", SCRIPT)
m = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = m
spec.loader.exec_module(m)


def setptr(output, value):
    C.cast(output, m.PPTR)[0] = value


class Com:
    def __init__(self, slots=3, iids=()):
        self.refs, self.errors, self.on_zero = 1, [], None
        self.iids = {value.lower() for value in iids} | {m.UNKNOWN_IID.lower()}
        self.functions = {}
        self.vtable = (m.PTR * slots)()
        self.object = (m.PTR * 1)(C.cast(self.vtable, m.PTR).value)
        self.pointer = C.cast(self.object, m.PTR)
        self.method(0, m.HRESULT, (C.POINTER(m.GUID), m.PPTR), self.query)
        self.method(1, m.U32, (), self.addref)
        self.method(2, m.U32, (), self.release)

    def method(self, slot, result, types, callback):
        def boundary(this, *args):
            try:
                return callback(*args)
            except BaseException as error:
                self.errors.append(error)
                return -2147467259
        function = m.CALL(result, m.PTR, *types)(boundary)
        self.functions[slot] = function
        self.vtable[slot] = C.cast(function, m.PTR).value

    def query(self, iid, output):
        name = str(uuid.UUID(bytes_le=C.string_at(iid, 16)))
        if name not in self.iids:
            output[0] = None
            return -2147467262
        self.refs += 1
        output[0] = self.pointer.value
        return 0

    def addref(self):
        self.refs += 1
        return self.refs

    def release(self):
        self.refs -= 1
        if self.refs == 0 and self.on_zero is not None:
            self.on_zero()
        return self.refs


class Api:
    def __init__(self, executable, *, sync_result=0, result=0, deferred=None):
        self.path, self.pid, self.created = str(executable), 201, (456 << 32) | 123
        self.live, self.events, self.closed = True, [], []
        self.sync_result, self.result, self.deferred = sync_result, result, deferred
        self.activated = threading.Event()
        self.callback_thread = None
        self.capture = Com(6, (m.CAPTURE_IID,))
        self.capture.method(5, m.HRESULT, (C.POINTER(m.U32),),
                            lambda out: setattr(out.contents, "value", 0) or 0)
        self.client = Com(15, (m.CLIENT_IID,))
        self.client.method(3, m.HRESULT, (m.I32, m.U32, m.I64, m.I64, m.PTR, m.PTR),
                           self.initialize)
        self.client.method(4, m.HRESULT, (C.POINTER(m.U32),),
                           lambda out: setattr(out.contents, "value", 4410) or 0)
        self.client.method(10, m.HRESULT, (), lambda: self.events.append(("start", threading.get_ident())) or 0)
        self.client.method(11, m.HRESULT, (), lambda: self.events.append(("stop", threading.get_ident())) or 0)
        self.client.method(13, m.HRESULT, (m.PTR,), lambda value: self.events.append(("event", value)) or 0)
        self.client.method(14, m.HRESULT, (C.POINTER(m.GUID), m.PPTR),
                           lambda iid, out: setptr(out, self.capture.pointer.value) or 0)
        self.marshaler = Com(3, (m.MARSHAL_IID,))
        self.operation = Com(4)
        self.operation.method(3, m.HRESULT, (C.POINTER(m.HRESULT), m.PPTR), self.get_result)
        self.kernel = SimpleNamespace(
            GetCurrentProcess=lambda: 1, GetProcessId=lambda handle: self.pid,
            DuplicateHandle=self.duplicate, QueryFullProcessImageNameW=self.image,
            GetProcessTimes=self.times, WaitForSingleObject=self.wait,
            CreateEventW=lambda *args: 999, CloseHandle=self.close)
        self.ole = SimpleNamespace(CoInitializeEx=self.coinit, CoUninitialize=self.couninit,
                                   CoCreateFreeThreadedMarshaler=self.create_marshaler)
        self.audio = SimpleNamespace(ActivateAudioInterfaceAsync=self.activate)

    def coinit(self, unused, mode):
        self.events.append(("coinit", threading.get_ident(), mode))
        return 0

    def couninit(self):
        self.events.append(("couninit", threading.get_ident()))

    def duplicate(self, caller, original, target, output, access, inherit, options):
        self.events.append(("duplicate", original.value, access, inherit, options))
        setptr(output, 77)
        return 1

    def image(self, handle, flags, buffer, size):
        buffer.value = self.path
        C.cast(size, C.POINTER(m.U32))[0] = len(self.path)
        return 1

    def times(self, handle, created, *unused):
        value = C.cast(created, C.POINTER(m.FileTime)).contents
        value.low, value.high = self.created & 0xFFFFFFFF, self.created >> 32
        return 1

    def wait(self, handle, milliseconds):
        if handle.value == 77:
            return 258 if self.live else 0
        return 258

    def close(self, handle):
        self.closed.append(handle.value)
        return 1

    def create_marshaler(self, outer, output):
        self.outer = outer
        setptr(output, self.marshaler.pointer.value)
        return 0

    def initialize(self, mode, flags, duration, period, fmt, session):
        self.events.append(("initialize", mode, flags, duration, period, C.string_at(fmt, 18), session))
        return 0

    def get_result(self, result, output):
        result[0] = self.result
        output[0] = self.client.pointer.value if self.result == 0 else None
        return 0

    def activate(self, path, iid, variant, callback, operation):
        value = C.cast(variant, C.POINTER(m.PropVariant)).contents
        data = C.string_at(value.value.blob.data, value.value.blob.size)
        self.events.append(("activation", path, value.vt, data,
                            str(uuid.UUID(bytes_le=C.string_at(iid, 16)))))
        if self.sync_result:
            return self.sync_result
        m._vcall(callback, 1, m.U32, ())
        setptr(operation, self.operation.pointer.value)
        self.operation.on_zero = lambda: m._vcall(callback, 2, m.U32, ())
        def finish():
            if self.deferred is not None:
                self.deferred.wait()
            m._vcall(callback, 3, m.HRESULT, (m.PTR,), self.operation.pointer)
        self.activated.set()
        if self.deferred is None:
            finish()
        else:
            self.callback_thread = threading.Thread(target=finish)
            self.callback_thread.start()
        return 0


def popen_fixture():
    value = subprocess.Popen.__new__(subprocess.Popen)
    value._child_created, value.returncode, value.pid, value._handle = False, None, 201, 11
    return value


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        self.now += .01
        return self.now


class Backend:
    def __init__(self, packets, *, identity_change=False, on_close=None):
        self.packets = list(packets)
        self.format = m.pcm.MixFormat.parse(m.FORMAT)
        self.cleanup_complete, self.started = False, False
        self.observations, self.identity_change, self.on_close = 0, identity_change, on_close

    def __enter__(self):
        self.thread = threading.get_ident()
        return self

    def observe(self):
        self.observations += 1
        return dict(pid=202 if self.identity_change and self.observations > 1 else 201,
                    image="owned-nvda.exe", creation_filetime="123")

    def start(self):
        self.started = True

    def packet(self, remaining):
        return self.packets.pop(0) if self.packets else None

    def wait(self, seconds):
        time.sleep(.001)

    def __exit__(self, kind, first, tb):
        if self.on_close is not None:
            self.on_close()
        self.cleanup_complete = True
        return False


class ProcessLoopbackContracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.image = self.root / "nvda.exe"
        self.image.write_bytes(b"inert image; no native executable")
        self.popen = popen_fixture()
        self.winfun = mock.patch.object(C, "WINFUNCTYPE", m.CALL, create=True)
        self.winfun.start()
        self.storage = list(m._CALLBACK_STORAGE)
        m._CALLBACK_STORAGE.clear()

    def tearDown(self):
        m._CALLBACK_STORAGE[:] = self.storage
        self.winfun.stop()
        self.temp.cleanup()

    def test_exact_native_activation_and_format_layout(self):
        self.assertEqual(C.sizeof(m.Activation), 12)
        self.assertEqual(C.sizeof(m.PropVariant), 24)
        self.assertEqual(m.PropVariant.value.offset, 8)
        self.assertEqual(C.sizeof(m.GUID), 16)
        self.assertEqual(bytes(m.Activation(1, 201, 0)), struct.pack("<III", 1, 201, 0))
        self.assertEqual(m.DEVICE, r"VAD\Process_Loopback")
        self.assertEqual(m.STREAM_FLAGS, 0x80060000)
        self.assertEqual(struct.unpack("<HHIIHHH", m.FORMAT), (1, 2, 44100, 176400, 4, 16, 0))

    def test_actual_completion_vtable_and_free_threaded_marshaler_delegation(self):
        api = Api(self.image)
        value = m._Completion(api.ole)
        self.assertEqual(api.outer.value, value.pointer.value)
        for iid in (m.UNKNOWN_IID, m.CALLBACK_IID):
            output = m.PTR()
            code = m._vcall(value.pointer, 0, m.HRESULT, (C.POINTER(m.GUID), m.PPTR),
                           C.byref(m.pcm._guid(iid)), C.byref(output))
            self.assertEqual(code, 0)
            self.assertEqual(output.value, value.pointer.value)
            m._release(output)
        marshaler = m.PTR()
        self.assertEqual(m._vcall(value.pointer, 0, m.HRESULT, (C.POINTER(m.GUID), m.PPTR),
                                 C.byref(m.pcm._guid(m.MARSHAL_IID)), C.byref(marshaler)), 0)
        self.assertEqual(marshaler.value, api.marshaler.pointer.value)
        m._release(marshaler)
        self.assertEqual(m._vcall(value.pointer, 3, m.HRESULT, (m.PTR,), api.operation.pointer), 0)
        self.assertTrue(value.done.is_set())
        self.assertEqual(value.calls, 1)
        self.assertIsNone(value.error)
        value.close()
        self.assertTrue(value.closed)
        self.assertEqual((value.count(), api.marshaler.refs), (0, 0))

    def test_callback_refuses_unknown_interface_and_retains_duplicate_completion_error(self):
        api, output = Api(self.image), m.PTR(999)
        value = m._Completion(api.ole)
        self.assertNotEqual(value.query(None, C.pointer(m.pcm._guid(m.CLIENT_IID)), C.pointer(output)), 0)
        self.assertFalse(output.value)
        value.completed(None, api.operation.pointer)
        value.completed(None, api.operation.pointer)
        self.assertTrue(value.done.is_set())
        self.assertIsInstance(value.error, m.Error)
        self.assertIn("repeated", str(value.error))
        value.close()

    def test_owned_handle_identity_uses_duplicate_not_pid_lookup(self):
        api = Api(self.image)
        with m._OwnedNvda(self.popen, self.image, api.kernel) as target:
            self.assertEqual(target.observe()["creation_filetime"], str(api.created))
            self.assertEqual(target.identity["pid"], 201)
            self.assertEqual(api.events[0], ("duplicate", 11, 0x00101000, False, 0))
            self.assertEqual(api.closed, [])
        self.assertEqual(api.closed, [77])
        self.assertEqual(self.popen._handle, 11)

    def test_owned_handle_refuses_dead_image_pid_and_creation_changes(self):
        for kind in ("dead", "image", "creation", "pid"):
            with self.subTest(kind=kind):
                api = Api(self.image)
                with m._OwnedNvda(self.popen, self.image, api.kernel) as target:
                    if kind == "dead":
                        api.live = False
                    elif kind == "image":
                        wrong = self.root / "other.exe"
                        wrong.write_bytes(b"inert")
                        api.path = str(wrong)
                    elif kind == "creation":
                        api.created += 1
                    else:
                        api.pid += 1
                    with self.assertRaises(m.Error):
                        target.observe()
                self.assertEqual(api.closed, [77])

    def test_native_owner_activates_only_include_tree_and_balances_all_interfaces(self):
        api = Api(self.image)
        with mock.patch.object(m, "_WinApi", return_value=api):
            with m._NativeProcessLoopback(self.popen, self.image) as native:
                native.start()
                self.assertIsNone(native.packet(1024))
                self.assertEqual(native.observe()["pid"], 201)
        activation = next(row for row in api.events if row[0] == "activation")
        self.assertEqual(activation[1:], (m.DEVICE, 65, struct.pack("<III", 1, 201, 0), m.CLIENT_IID.lower()))
        initialized = next(row for row in api.events if row[0] == "initialize")
        self.assertEqual(initialized[1:], (0, m.STREAM_FLAGS, 0, 0, m.FORMAT, None))
        self.assertEqual(api.closed, [999, 77])
        self.assertEqual((api.operation.refs, api.client.refs, api.capture.refs, api.marshaler.refs), (0, 0, 0, 0))
        self.assertTrue(native.cleanup_complete)
        self.assertEqual([row[0] for row in api.events if row[0] in ("coinit", "start", "stop", "couninit")],
                         ["coinit", "start", "stop", "couninit"])
        self.assertTrue(all(not com.errors for com in (api.operation, api.client, api.capture, api.marshaler)))

    def test_native_activation_hresult_failure_keeps_original_and_closes_owned_handles(self):
        for synchronous in (True, False):
            with self.subTest(synchronous=synchronous):
                api = Api(self.image, sync_result=-2147024891 if synchronous else 0,
                          result=0 if synchronous else -2147024891)
                with mock.patch.object(m, "_WinApi", return_value=api):
                    native = m._NativeProcessLoopback(self.popen, self.image)
                    with self.assertRaisesRegex(m.Error, "80070005"):
                        native.__enter__()
                self.assertTrue(native.cleanup_complete)
                self.assertEqual(api.closed, [77])
                self.assertEqual(api.marshaler.refs, 0)
                if not synchronous:
                    self.assertEqual(api.operation.refs, 0)

    def test_late_real_callback_retains_outer_file_and_native_owners_past_deadline(self):
        permit, timed_out, done = threading.Event(), threading.Event(), threading.Event()
        api, result, held = Api(self.image, deferred=permit), {}, []
        ticks = [0.0]
        def clock():
            ticks[0] += 1.0
            if ticks[0] > 12:
                timed_out.set()
            return ticks[0]
        def run():
            with self.image.open("rb") as stream:
                held.append(stream)
                try:
                    with m._NativeProcessLoopback(self.popen, self.image):
                        raise AssertionError("A late activation must retain its timeout failure.")
                except BaseException as error:
                    result["error"] = error
            done.set()
        thread = threading.Thread(target=run)
        with mock.patch.object(m, "_WinApi", return_value=api), mock.patch.object(m.time, "monotonic", side_effect=clock):
            try:
                thread.start()
                self.assertTrue(api.activated.wait(2))
                self.assertTrue(timed_out.wait(2))
                self.assertFalse(done.is_set())
                self.assertFalse(held[0].closed)
                self.assertEqual(api.closed, [])
                self.assertNotIn("couninit", [row[0] for row in api.events])
            finally:
                permit.set()
                thread.join(3)
                if api.callback_thread is not None:
                    api.callback_thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertTrue(done.is_set())
        self.assertIsInstance(result["error"], TimeoutError)
        self.assertTrue(held[0].closed)
        self.assertEqual(api.closed, [77])
        self.assertEqual((api.operation.refs, api.marshaler.refs), (0, 0))

    def test_retained_predicate_interrupts_do_not_replace_original_or_unwind_file(self):
        permit, entered, done = threading.Event(), threading.Event(), threading.Event()
        original, observations, result, held = RuntimeError("original"), [], {}, []
        def predicate():
            observations.append(None)
            entered.set()
            if len(observations) == 1:
                raise KeyboardInterrupt("first status")
            if len(observations) == 2:
                raise SystemExit("second status")
            return permit.is_set()
        def run():
            with self.image.open("rb") as stream:
                held.append(stream)
                result["error"] = m._retain_until(predicate, first=original, seconds=.01)
            done.set()
        thread = threading.Thread(target=run)
        try:
            thread.start()
            self.assertTrue(entered.wait(2))
            self.assertFalse(done.wait(.05))
            self.assertFalse(held[0].closed)
        finally:
            permit.set()
            thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertIs(result["error"], original)
        self.assertTrue(held[0].closed)
        self.assertIn("first status", "\n".join(original.__notes__))
        self.assertIn("second status", "\n".join(original.__notes__))
        self.assertIn("deadline", "\n".join(original.__notes__))

    def test_real_wav_packets_keep_original_signal_hash_and_uint64_clocks(self):
        data = struct.pack("<hh", 1024, -1024)
        packet = m.pcm.Packet(data, 1, 1, 2**64 - 2, 2**64 - 1)
        backend, ready = Backend([packet]), []
        path = self.root / "process.wav"
        evidence = m._capture(backend, path, .25, 1024, threading.Event(), ready.append, clock=Clock())
        self.assertEqual(evidence["status"], "CAPTURED")
        self.assertEqual(evidence["actual_native"], "NOT_ASSERTED_BY_PROTOCOL_CORE")
        self.assertEqual(evidence["audio_sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(evidence["packets"][0]["qpc_100ns"], 2**64 - 1)
        self.assertEqual(evidence["packets"][0]["device_position"], 2**64 - 2)
        self.assertEqual(evidence["nonzero_samples"], 2)
        self.assertEqual(evidence["discontinuities"], 1)
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), evidence["wav_sha256"])
        self.assertTrue(evidence["native_cleanup_complete"] and evidence["wav_finalized_and_closed"])
        self.assertEqual(len(ready), 1)

    def test_zero_samples_remain_failure_even_without_silent_flag(self):
        for flags in (0, 2):
            with self.subTest(flags=flags):
                backend = Backend([m.pcm.Packet(b"\0" * 4, 1, flags, 0, 1)])
                with self.assertRaises(m.Error) as caught:
                    m._capture(backend, self.root / ("zero-" + str(flags) + ".wav"), .25, 1024,
                               threading.Event(), lambda value: None, clock=Clock())
                row = caught.exception.evidence
                self.assertEqual(row["status"], "FAIL")
                self.assertFalse(row["signal_requirement_met"])
                self.assertEqual(row["frames"], 1)
                self.assertEqual(row["silent_packets"], int(flags == 2))
                self.assertTrue(row["native_cleanup_complete"] and row["wav_finalized_and_closed"])

    def test_malformed_packet_flags_lengths_limits_and_clocks_refuse_without_truncation(self):
        packets = [
            m.pcm.Packet(b"\0" * 4, 1, 8, 0, 1),
            m.pcm.Packet(b"\0" * 3, 1, 0, 0, 1),
            m.pcm.Packet(b"\0" * 8, 2, 0, 0, 1),
            m.pcm.Packet(b"\0" * 4, 1, 0, -1, 1),
            m.pcm.Packet(b"\0" * 4, 1, 0, 0, 2**64),
            m.pcm.Packet(b"\1" * 4, 1, 2, 0, 1)]
        for index, packet in enumerate(packets):
            with self.subTest(index=index):
                backend = Backend([packet])
                with self.assertRaises(m.Error) as caught:
                    m._capture(backend, self.root / ("bad-" + str(index) + ".wav"), .25, 4,
                               threading.Event(), lambda value: None, clock=Clock())
                self.assertEqual(caught.exception.evidence["audio_bytes"], 0)
                self.assertTrue(caught.exception.evidence["native_cleanup_complete"])
                self.assertTrue(caught.exception.evidence["wav_finalized_and_closed"])

    def test_changed_target_during_capture_refuses_and_finalizes_owned_wav(self):
        backend = Backend([m.pcm.Packet(b"\1\0\2\0", 1, 0, 0, 1)], identity_change=True)
        with self.assertRaises(m.Error) as caught:
            m._capture(backend, self.root / "changed.wav", .25, 1024,
                       threading.Event(), lambda value: None, clock=Clock())
        self.assertIn("owned process changed", str(caught.exception))
        self.assertTrue(caught.exception.evidence["native_cleanup_complete"])
        self.assertEqual(caught.exception.evidence["audio_bytes"], 0)

    def test_caller_action_failure_retains_actual_worker_until_native_scope_closes(self):
        first, closed, held = RuntimeError("original action failure"), threading.Event(), []
        def close():
            self.assertFalse(held[0].closed)
            closed.set()
        backend = Backend([m.pcm.Packet(b"\1\0\2\0", 1, 0, 0, 1)], on_close=close)
        with self.image.open("rb") as stream:
            held.append(stream)
            with mock.patch.object(m.sys, "platform", "win32"), \
                    mock.patch.object(m, "_NativeProcessLoopback", return_value=backend):
                with self.assertRaises(RuntimeError) as caught:
                    m.capture_owned_process(self.popen, self.image, self.root / "action.wav", seconds=.25,
                                            on_ready=lambda value: (_ for _ in ()).throw(first))
            self.assertIs(caught.exception, first)
            self.assertTrue(closed.is_set())
            self.assertFalse(stream.closed)
        self.assertTrue(stream.closed)
        self.assertTrue(backend.cleanup_complete)

    def test_no_arbitrary_pid_or_invalid_numeric_budget_can_start_native_work(self):
        with mock.patch.object(m, "_NativeProcessLoopback") as factory:
            for seconds in (False, 0, float("nan"), float("inf"), 10**400, 31):
                with self.subTest(seconds=repr(seconds)):
                    with self.assertRaises(m.Error):
                        m.capture_owned_process(201, self.image, self.root / "never.wav", seconds=seconds)
            with self.assertRaises(m.Error):
                m.capture_owned_process(201, self.image, self.root / "never.wav")
            for size in (False, 0, m.MAX_BYTES + 1):
                with self.subTest(size=size), self.assertRaises(m.Error):
                    m.capture_owned_process(self.popen, self.image, self.root / "never.wav", max_bytes=size)
            factory.assert_not_called()
        self.assertFalse((self.root / "never.wav").exists())


    def test_external_com_reference_keeps_file_and_apartment_until_last_release(self):
        op_released, done = threading.Event(), threading.Event()
        api, result, held, callback = Api(self.image), {}, [], []
        activate = api.activate
        def with_extra_reference(*args):
            code = activate(*args)
            pointer = args[3]
            callback.append(pointer)
            m._vcall(pointer, 1, m.U32, ())
            release_operation = api.operation.on_zero
            def released():
                release_operation()
                op_released.set()
            api.operation.on_zero = released
            return code
        api.audio.ActivateAudioInterfaceAsync = with_extra_reference
        def run():
            with self.image.open("rb") as stream:
                held.append(stream)
                try:
                    with m._NativeProcessLoopback(self.popen, self.image):
                        pass
                except BaseException as error:
                    result["error"] = error
            done.set()
        thread = threading.Thread(target=run)
        with mock.patch.object(m, "_WinApi", return_value=api):
            try:
                thread.start()
                self.assertTrue(op_released.wait(2))
                self.assertFalse(done.is_set())
                self.assertFalse(held[0].closed)
                self.assertEqual(api.closed, [])
                self.assertNotIn("couninit", [row[0] for row in api.events])
            finally:
                if callback:
                    m._vcall(callback[0], 2, m.U32, ())
                thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result, {})
        self.assertTrue(held[0].closed)
        self.assertEqual(api.closed, [999, 77])

    def test_readiness_action_runs_on_caller_once_without_mutating_native_identity(self):
        threads, called = [], []
        backend = Backend([m.pcm.Packet(b"\1\0\2\0", 1, 0, 0, 1)])
        def ready(value):
            threads.append(threading.get_ident())
            called.append(value)
            value["target"]["pid"] = 999
        with mock.patch.object(m.sys, "platform", "win32"), \
                mock.patch.object(m, "_NativeProcessLoopback", return_value=backend):
            result = m.capture_owned_process(self.popen, self.image, self.root / "ready.wav",
                                             seconds=.25, on_ready=ready)
        self.assertEqual(threads, [threading.get_ident()])
        self.assertEqual(len(called), 1)
        self.assertEqual(result["target"]["pid"], 201)
        self.assertEqual(result["caller_action"]["nvda_script_execution"], "NOT_ESTABLISHED")
        self.assertEqual(result["nvda_utterance_identity"], "NOT_ESTABLISHED")
        self.assertTrue(result["caller_action"]["called"] and result["caller_action"]["returned"])
        self.assertTrue(backend.cleanup_complete)


    def test_agile_marker_uses_same_actual_iunknown_identity_and_balanced_reference(self):
        self.assertEqual(m.AGILE_IID.lower(), "94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90")
        api, agile, unknown = Api(self.image), m.PTR(), m.PTR()
        callback = m._Completion(api.ole)
        code = m._vcall(callback.pointer, 0, m.HRESULT, (C.POINTER(m.GUID), m.PPTR),
                        C.byref(m.pcm._guid(m.AGILE_IID)), C.byref(agile))
        self.assertEqual(code, 0)
        self.assertEqual(agile.value, callback.pointer.value)
        self.assertEqual(callback.count(), 2)
        self.assertEqual(m._vcall(agile, 0, m.HRESULT, (C.POINTER(m.GUID), m.PPTR),
                                 C.byref(m.pcm._guid(m.UNKNOWN_IID)), C.byref(unknown)), 0)
        self.assertEqual(unknown.value, callback.pointer.value)
        self.assertEqual(callback.count(), 3)
        m._release(unknown)
        m._release(agile)
        self.assertEqual(callback.count(), 1)
        self.assertEqual(callback.queries, [
            dict(iid=m.AGILE_IID.lower(), hresult=0, route="CALLBACK_IDENTITY", returned_interface=True),
            dict(iid=m.UNKNOWN_IID.lower(), hresult=0, route="CALLBACK_IDENTITY", returned_interface=True),
        ])
        self.assertEqual(callback.query_overflow, 0)
        callback.close()
        self.assertEqual((callback.count(), api.marshaler.refs), (0, 0))
        self.assertTrue(callback.closed)
        self.assertFalse(api.marshaler.errors)

    def test_native_activation_observation_keeps_distinct_original_failure_operands(self):
        for stage in ("apartment", "direct", "get_result", "activation_result"):
            with self.subTest(stage=stage):
                api = Api(self.image, sync_result=-2147483634 if stage == "direct" else 0,
                          result=-2147024891 if stage == "activation_result" else 0)
                if stage == "apartment":
                    api.ole.CoInitializeEx = lambda unused, mode: -2147417850
                elif stage == "get_result":
                    api.operation.method(3, m.HRESULT, (C.POINTER(m.HRESULT), m.PPTR),
                                         lambda result, output: -2147024891)
                with mock.patch.object(m, "_WinApi", return_value=api):
                    native = m._NativeProcessLoopback(self.popen, self.image)
                    output = self.root / (stage + ".wav")
                    with self.assertRaises(m.Error) as caught:
                        m._capture(native, output, .25, 1024, threading.Event(),
                                   lambda value: None, Clock())
                evidence = caught.exception.evidence
                observed = evidence["activation"]
                self.assertEqual(evidence["status"], "FAIL")
                self.assertEqual(observed["schema"], "resonance-process-loopback-activation/1")
                self.assertEqual(observed["requested_apartment"], "COINIT_MULTITHREADED")
                self.assertEqual(observed["requested_apartment_flag"], 0)
                self.assertEqual(observed["device_interface"], m.DEVICE)
                self.assertEqual(observed["requested_interface"], m.CLIENT_IID.lower())
                self.assertTrue(observed["native_cleanup_complete"])
                self.assertTrue(evidence["native_cleanup_complete"])
                self.assertFalse(output.exists())
                self.assertEqual(api.closed, [77])
                if stage == "apartment":
                    self.assertEqual(observed["coinitialize_hresult"], 0x80010106)
                    self.assertFalse(observed["activation_attempted"])
                    self.assertFalse(observed["activation_returned"])
                    self.assertFalse(observed["operation_returned"])
                    self.assertIsNone(observed["direct_hresult"])
                    self.assertIsNone(observed["callback"])
                    self.assertNotIn("couninit", [row[0] for row in api.events])
                else:
                    self.assertEqual(observed["coinitialize_hresult"], 0)
                    self.assertTrue(observed["activation_attempted"] and observed["activation_returned"])
                    self.assertEqual(observed["direct_hresult"], 0x8000000E if stage == "direct" else 0)
                    self.assertEqual(observed["operation_returned"], stage != "direct")
                    callback = observed["callback"]
                    self.assertEqual(callback["free_threaded_marshaler_hresult"], 0)
                    self.assertEqual(callback["completed_calls"], 0 if stage == "direct" else 1)
                    self.assertEqual(callback["completion_signalled"], stage != "direct")
                    self.assertTrue(callback["closed"])
                    self.assertEqual(callback["remaining_references"], 0)
                    self.assertEqual(callback["query_overflow"], 0)
                    self.assertIsNone(callback["error"])
                    self.assertEqual(api.marshaler.refs, 0)
                    self.assertIn("8000000E" if stage == "direct" else "80070005",
                                  str(caught.exception))
                    self.assertIn("couninit", [row[0] for row in api.events])
                if stage in ("apartment", "direct"):
                    self.assertIsNone(observed["get_result_hresult"])
                    self.assertIsNone(observed["activation_result_hresult"])
                    self.assertIsNone(observed["activation_result_valid"])
                else:
                    self.assertEqual(observed["get_result_hresult"],
                                     0x80070005 if stage == "get_result" else 0)
                    self.assertEqual(observed["activation_result_hresult"],
                                     0 if stage == "get_result" else 0x80070005)
                    self.assertEqual(observed["activation_result_valid"], stage == "activation_result")
                    self.assertEqual(api.operation.refs, 0)
                self.assertTrue(all(not com.errors for com in
                                    (api.operation, api.client, api.capture, api.marshaler)))

    def test_query_observation_is_bounded_without_changing_actual_com_results(self):
        api = Api(self.image)
        callback = m._Completion(api.ole)
        self.assertEqual(m.MAX_QUERY_OBSERVATIONS, 32)
        for unused in range(m.MAX_QUERY_OBSERVATIONS + 2):
            output = m.PTR(999)
            code = m._vcall(callback.pointer, 0, m.HRESULT, (C.POINTER(m.GUID), m.PPTR),
                            C.byref(m.pcm._guid(m.CLIENT_IID)), C.byref(output))
            self.assertEqual(code & 0xFFFFFFFF, 0x80004002)
            self.assertFalse(output.value)
        self.assertEqual(len(callback.queries), 32)
        self.assertEqual(callback.query_overflow, 2)
        self.assertEqual(callback.count(), 1)
        self.assertIsNone(callback.error)
        self.assertTrue(all(row == dict(iid=m.CLIENT_IID.lower(), hresult=0x80004002,
                            route="NO_INTERFACE", returned_interface=False)
                            for row in callback.queries))
        callback.close()
        self.assertEqual((callback.count(), api.marshaler.refs), (0, 0))

    def test_query_bookkeeping_failure_preserves_com_hresult_and_primary_capture_error(self):
        class BrokenList(list):
            def append(self, value):
                raise OSError("inert observation failure")
        api, output = Api(self.image), m.PTR()
        callback = m._Completion(api.ole)
        callback.queries = BrokenList()
        code = m._vcall(callback.pointer, 0, m.HRESULT, (C.POINTER(m.GUID), m.PPTR),
                        C.byref(m.pcm._guid(m.AGILE_IID)), C.byref(output))
        self.assertEqual(code, 0)
        self.assertEqual(output.value, callback.pointer.value)
        self.assertEqual(callback.count(), 2)
        self.assertIsInstance(callback.error, OSError)
        self.assertIn("inert observation failure", str(callback.error))
        m._release(output)
        callback.close()
        self.assertEqual((callback.count(), api.marshaler.refs), (0, 0))

        api = Api(self.image, sync_result=-2147483634)
        with mock.patch.object(m, "_WinApi", return_value=api):
            native = m._NativeProcessLoopback(self.popen, self.image)
            with mock.patch.object(native, "activation_observation",
                                   side_effect=OSError("inert snapshot failure")):
                with self.assertRaisesRegex(m.Error, "8000000E") as caught:
                    m._capture(native, self.root / "failed-snapshot.wav", .25, 1024,
                               threading.Event(), lambda value: None, Clock())
        self.assertIn("8000000E", str(caught.exception.__cause__))
        self.assertTrue(any("Native activation observation also failed: OSError: inert snapshot failure"
                            in note for note in caught.exception.evidence["error_notes"]))
        self.assertTrue(caught.exception.evidence["native_cleanup_complete"])
        self.assertTrue(native.cleanup_complete)
        self.assertEqual(api.closed, [77])
        self.assertEqual(api.marshaler.refs, 0)
        self.assertFalse((self.root / "failed-snapshot.wav").exists())


    def _process_packet_api(self, capacity, *, announced=2, acquired=2, flags=0,
                            result=0, release_result=0, invalid_data=False):
        api = Api(self.image)
        api.packet_calls, api.next_frames = [], announced
        api.packet_payload = b"\x10\0\x20\0\x30\0\x40\0"
        api.packet_storage = C.create_string_buffer(api.packet_payload, len(api.packet_payload))
        api.client.method(4, m.HRESULT, (C.POINTER(m.U32),),
                          lambda out: setattr(out.contents, "value", capacity) or 0)
        def next_size(output):
            api.packet_calls.append(("next", api.next_frames))
            output[0] = api.next_frames
            return 0
        def acquire(output, frames, status, position, qpc):
            api.packet_calls.append(("get", acquired, result))
            output[0] = 1 if invalid_data else C.cast(api.packet_storage, m.PTR).value
            frames[0], status[0], position[0], qpc[0] = acquired, flags, 2**63 + 3, 2**63 + 5
            return result
        def release(frames):
            api.packet_calls.append(("release", frames))
            api.next_frames = 0
            return release_result
        api.capture.method(5, m.HRESULT, (C.POINTER(m.U32),), next_size)
        api.capture.method(3, m.HRESULT,
            (m.PPTR, C.POINTER(m.U32), C.POINTER(m.U32), C.POINTER(m.U64), C.POINTER(m.U64)),
            acquire)
        api.capture.method(4, m.HRESULT, (m.U32,), release)
        return api

    def test_engine_capacity_is_original_metadata_separate_from_fixed_process_packet_budget(self):
        for capacity in (0, 4410, 88200, 88201, 2**32 - 1):
            with self.subTest(capacity=capacity):
                api = self._process_packet_api(capacity)
                with mock.patch.object(m, "_WinApi", return_value=api):
                    with m._NativeProcessLoopback(self.popen, self.image) as native:
                        self.assertEqual(native.buffer_frames, capacity)
                        self.assertEqual(native.maximum_packet_frames, 88200)
                observed = native.stream_setup_observation()
                self.assertEqual(observed["schema"], "resonance-process-loopback-stream-setup/1")
                self.assertEqual(observed["reported_engine_capacity_frames"], capacity)
                self.assertEqual(observed["initialize_hresult"], 0)
                self.assertEqual(observed["get_buffer_size_hresult"], 0)
                self.assertTrue(observed["initialize_attempted"])
                self.assertTrue(observed["get_buffer_size_attempted"])
                self.assertTrue(observed["get_buffer_size_result_valid"])
                self.assertFalse(observed["engine_capacity_used_as_copy_size"])
                self.assertEqual(observed["maximum_packet_frames"], 88200)
                self.assertEqual(observed["maximum_packet_bytes"], 352800)
                self.assertEqual(observed["requested_format"], native.format.record())
                self.assertEqual(observed["requested_buffer_duration_100ns"], 0)
                self.assertEqual(observed["requested_periodicity_100ns"], 0)
                self.assertTrue(observed["native_cleanup_complete"])
                self.assertEqual(api.packet_calls, [])
                initialized = next(row for row in api.events if row[0] == "initialize")
                self.assertEqual(initialized[1:], (0, m.STREAM_FLAGS, 0, 0, m.FORMAT, None))
                self.assertEqual(api.closed, [999, 77])
                self.assertEqual((api.operation.refs, api.client.refs, api.capture.refs, api.marshaler.refs),
                                 (0, 0, 0, 0))

    def test_process_packet_bounds_precede_native_copy_for_announced_and_acquired_frames(self):
        cases = (
            dict(announced=88201, acquired=1, flags=0, remaining=m.MAX_BYTES, acquire=False),
            dict(announced=1, acquired=88201, flags=0, remaining=m.MAX_BYTES, acquire=True),
            dict(announced=1, acquired=1, flags=0, remaining=3, acquire=False),
            dict(announced=1, acquired=2, flags=0, remaining=4, acquire=True),
            dict(announced=1, acquired=0, flags=0, remaining=8, acquire=True),
            dict(announced=1, acquired=1, flags=8, remaining=8, acquire=True),
        )
        for index, case in enumerate(cases):
            with self.subTest(case=case):
                api = self._process_packet_api(0 if index % 2 else 2**32 - 1,
                    announced=case["announced"], acquired=case["acquired"],
                    flags=case["flags"], invalid_data=True)
                with mock.patch.object(m, "_WinApi", return_value=api):
                    with m._NativeProcessLoopback(self.popen, self.image) as native:
                        with mock.patch.object(C, "string_at",
                                               side_effect=AssertionError("No invalid pointer may be read")) as copy:
                            with self.assertRaises(m.Error):
                                native.packet(case["remaining"])
                            copy.assert_not_called()
                self.assertEqual(bool([row for row in api.packet_calls if row[0] == "get"]), case["acquire"])
                self.assertEqual([row for row in api.packet_calls if row[0] == "release"],
                                 [("release", 0)] if case["acquire"] else [])
                self.assertTrue(native.cleanup_complete)
                self.assertEqual(api.closed, [999, 77])
                self.assertTrue(all(not com.errors for com in
                                    (api.operation, api.client, api.capture, api.marshaler)))

    def test_process_packets_keep_exact_bounded_pcm_silence_empty_and_native_uint64_clocks(self):
        for capacity in (0, 2**32 - 1):
            for kind in ("pcm", "silent", "empty"):
                with self.subTest(capacity=capacity, kind=kind):
                    api = self._process_packet_api(capacity,
                        acquired=0 if kind == "empty" else 2,
                        flags=m.pcm.SILENT if kind == "silent" else 0,
                        result=m.pcm.BUFFER_EMPTY if kind == "empty" else 0,
                        invalid_data=kind != "pcm")
                    with mock.patch.object(m, "_WinApi", return_value=api):
                        with m._NativeProcessLoopback(self.popen, self.image) as native:
                            real_copy = C.string_at
                            with mock.patch.object(C, "string_at", wraps=real_copy) as copy:
                                packet = native.packet(8)
                                if kind == "pcm":
                                    copy.assert_called_once()
                                    self.assertEqual(copy.call_args.args[1], 8)
                                else:
                                    copy.assert_not_called()
                    if kind == "empty":
                        self.assertIsNone(packet)
                        self.assertEqual([row for row in api.packet_calls if row[0] == "release"], [])
                    else:
                        self.assertEqual(packet.data, api.packet_payload if kind == "pcm" else b"\0" * 8)
                        self.assertEqual(packet.frames, 2)
                        self.assertEqual(packet.flags, m.pcm.SILENT if kind == "silent" else 0)
                        self.assertEqual((packet.device_position, packet.qpc_100ns), (2**63 + 3, 2**63 + 5))
                        self.assertEqual([row for row in api.packet_calls if row[0] == "release"], [("release", 2)])
                    self.assertTrue(native.cleanup_complete)
                    self.assertEqual((api.operation.refs, api.client.refs, api.capture.refs, api.marshaler.refs),
                                     (0, 0, 0, 0))

    def test_process_packet_copy_and_release_errors_preserve_primary_and_owned_closure(self):
        for copy_fails in (True, False):
            with self.subTest(copy_fails=copy_fails):
                api = self._process_packet_api(2**32 - 1, release_result=-2147024891)
                primary = OSError("original bounded copy failure")
                with mock.patch.object(m, "_WinApi", return_value=api):
                    with m._NativeProcessLoopback(self.popen, self.image) as native:
                        if copy_fails:
                            with mock.patch.object(C, "string_at", side_effect=primary):
                                with self.assertRaises(OSError) as caught:
                                    native.packet(8)
                            self.assertIs(caught.exception, primary)
                            self.assertTrue(any("80070005" in note
                                                for note in getattr(primary, "__notes__", ())))
                        else:
                            with self.assertRaisesRegex(m.Error, "80070005"):
                                native.packet(8)
                self.assertEqual([row for row in api.packet_calls if row[0] == "release"],
                                 [("release", 0 if copy_fails else 2)])
                self.assertTrue(native.cleanup_complete)
                self.assertEqual(api.closed, [999, 77])

    def test_stream_setup_retains_actual_hresult_operands_and_complete_capture_budget(self):
        for stage in ("success", "initialize", "get_buffer_size", "observation"):
            with self.subTest(stage=stage):
                api = self._process_packet_api(0)
                if stage == "initialize":
                    api.client.method(3, m.HRESULT, (m.I32, m.U32, m.I64, m.I64, m.PTR, m.PTR),
                                      lambda *args: -2147024891)
                elif stage in ("get_buffer_size", "observation"):
                    api.client.method(4, m.HRESULT, (C.POINTER(m.U32),),
                                      lambda out: setattr(out.contents, "value", 777) or -2147024891)
                with mock.patch.object(m, "_WinApi", return_value=api):
                    native = m._NativeProcessLoopback(self.popen, self.image)
                    path = self.root / (stage + "-bounded.wav")
                    if stage == "success":
                        evidence = m._capture(native, path, .25, 1024, threading.Event(),
                                              lambda value: None, Clock())
                        self.assertEqual(evidence["status"], "CAPTURED")
                        self.assertEqual(evidence["frames"], 2)
                        self.assertEqual(evidence["audio_bytes"], 8)
                        self.assertEqual(evidence["maximum_audio_bytes"], 1024)
                        self.assertEqual(evidence["maximum_seconds"], .25)
                        self.assertTrue(evidence["wav_finalized_and_closed"])
                        self.assertEqual([row for row in api.packet_calls if row[0] == "release"],
                                         [("release", 2)])
                    elif stage == "observation":
                        with mock.patch.object(native, "stream_setup_observation",
                                               side_effect=OSError("inert stream snapshot failure")):
                            with self.assertRaisesRegex(m.Error, "80070005") as caught:
                                m._capture(native, path, .25, 1024, threading.Event(),
                                           lambda value: None, Clock())
                        evidence = caught.exception.evidence
                        self.assertTrue(any("Native stream setup observation also failed: OSError:"
                                            in note for note in evidence["error_notes"]))
                        self.assertIn("80070005", str(caught.exception.__cause__))
                    else:
                        with self.assertRaisesRegex(m.Error, "80070005") as caught:
                            m._capture(native, path, .25, 1024, threading.Event(),
                                       lambda value: None, Clock())
                        evidence = caught.exception.evidence
                if stage != "observation":
                    observed = evidence["native_stream_setup"]
                    self.assertTrue(observed["initialize_attempted"])
                    self.assertEqual(observed["initialize_hresult"],
                                     0x80070005 if stage == "initialize" else 0)
                    self.assertEqual(observed["get_buffer_size_attempted"], stage != "initialize")
                    self.assertEqual(observed["get_buffer_size_hresult"],
                                     None if stage == "initialize" else
                                     (0x80070005 if stage == "get_buffer_size" else 0))
                    self.assertEqual(observed["reported_engine_capacity_frames"],
                                     None if stage == "initialize" else
                                     (777 if stage == "get_buffer_size" else 0))
                    self.assertEqual(observed["get_buffer_size_result_valid"],
                                     None if stage == "initialize" else stage == "success")
                    self.assertEqual(observed["maximum_packet_frames"], 88200)
                    self.assertEqual(observed["maximum_packet_bytes"], 352800)
                    self.assertTrue(observed["native_cleanup_complete"])
                self.assertTrue(evidence["native_cleanup_complete"])
                self.assertTrue(evidence["activation"]["native_cleanup_complete"])
                self.assertTrue(native.cleanup_complete)
                if stage != "success":
                    self.assertFalse(path.exists())
                    self.assertEqual(api.packet_calls, [])


if __name__ == "__main__":
    unittest.main()
