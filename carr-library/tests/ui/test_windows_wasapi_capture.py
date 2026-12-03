"""Portable contracts for the actual WASAPI receiver; no native PASS is claimed."""
import ctypes
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import uuid

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/windows_wasapi_capture.py"
SPEC = importlib.util.spec_from_file_location("wasapi_capture_contract_subject", SCRIPT)
capture = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = capture
SPEC.loader.exec_module(capture)


def pcm(bits=16, channels=1, rate=48000):
    align = channels * bits // 8
    return struct.pack("<HHIIHHH", 1, channels, rate, rate * align, align, bits, 0)


def extensible(*, floating=False, bits=32, valid_bits=None, channels=2, mask=3):
    align = channels * bits // 8
    raw = struct.pack("<HHIIHHH", 0xFFFE, channels, 48000, 48000 * align, align, bits, 22)
    return raw + struct.pack("<HI", valid_bits or bits, mask) + uuid.UUID(
        capture.FLOAT_SUBFORMAT if floating else capture.PCM_SUBFORMAT).bytes_le


class Clock:
    def __init__(self):
        self.value = 0.0

    def __call__(self):
        return self.value

    def wait(self, seconds):
        self.value += seconds


class Backend:
    def __init__(self, fmt, packets=(), *, identity="explicit-render-id", changed=None,
                 repeat=False, close_error=False):
        self.format = fmt
        self.packets = list(packets)
        self.identity, self.changed = identity, changed
        self.repeat, self.close_error = repeat, close_error
        self.events, self.reads = [], 0

    def __enter__(self):
        self.events.append("open")
        return self

    def __exit__(self, kind, primary, tb):
        self.events.append("close")
        if self.close_error:
            raise capture.CaptureError("owned close failed")
        return False

    def snapshot(self):
        row = dict(endpoint_id=self.identity, state=1, flow=0, format_bytes=self.format.raw)
        if self.changed is not None and self.reads:
            row.update(self.changed)
        return row

    def start(self):
        self.events.append("start")

    def packet(self, remaining):
        self.reads += 1
        if self.repeat:
            return self.packets[0]
        return self.packets.pop(0) if self.packets else None


def sample_packet(raw=None, flags=0):
    return capture.Packet(raw if raw is not None else struct.pack("<hh", 0, 16384),
                          2, flags, 100, 2000)


class WasapiContracts(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "captured.wav"

    def run_core(self, backend, *, seconds=.25, max_bytes=4096, **options):
        clock = Clock()
        return capture._capture_session(backend, "explicit-render-id", self.path,
            seconds, max_bytes, clock=clock, wait=clock.wait, **options)

    def test_exact_extensible_pcm_and_float_metadata_is_preserved(self):
        for floating, bits, valid in ((False, 24, 20), (True, 32, 32), (True, 64, 64)):
            with self.subTest(floating=floating, bits=bits):
                raw = extensible(floating=floating, bits=bits, valid_bits=valid)
                fmt = capture.MixFormat.parse(raw)
                self.assertEqual(fmt.raw, raw)
                self.assertEqual(fmt.record()["waveformat_hex"], raw.hex())
                self.assertEqual(fmt.record()["waveformat_sha256"], hashlib.sha256(raw).hexdigest())
                self.assertEqual((fmt.valid_bits, fmt.channel_mask), (valid, 3))

    def test_malformed_or_uninterpretable_negotiated_formats_fail(self):
        good = pcm()
        bad = [
            good[:-1], good + b"\0",
            struct.pack("<HHIIHHH", 1, 0, 48000, 96000, 2, 16, 0),
            struct.pack("<HHIIHHH", 1, 1, 48000, 96001, 2, 16, 0),
            struct.pack("<HHIIHHH", 1, 1, 48000, 96000, 4, 16, 0),
            struct.pack("<HHIIHHH", 3, 1, 48000, 96000, 2, 16, 0),
            extensible(mask=1), extensible(valid_bits=33),
            extensible()[:24] + uuid.UUID("00000002-0000-0010-8000-00aa00389b71").bytes_le,
        ]
        for raw in bad:
            with self.subTest(raw=raw.hex()):
                self.assertRaises(capture.CaptureError, capture.MixFormat.parse, raw)

    def test_silence_means_samples_not_nonzero_container_bytes(self):
        unsigned = capture.MixFormat.parse(pcm(bits=8))
        self.assertEqual(unsigned.silence(3), b"\x80" * 3)
        self.assertEqual(unsigned.signal(b"\x80" * 3), (0, 0.0))
        self.assertEqual(unsigned.signal(b"\x00"), (1, 1.0))
        floating = capture.MixFormat.parse(extensible(floating=True))
        self.assertEqual(floating.signal(struct.pack("<ff", -0.0, 0.0)), (0, 0.0))
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                self.assertRaises(capture.CaptureError, floating.signal,
                                  struct.pack("<ff", value, 0.0))

    def test_pcm_valid_bit_padding_is_checked_without_converting_samples(self):
        fmt = capture.MixFormat.parse(extensible(bits=24, valid_bits=20))
        exact = b"\x00\x00\x40" * 2
        self.assertEqual(fmt.signal(exact), (2, .5))
        self.assertRaises(capture.CaptureError, fmt.signal, b"\x01\x00\x40" * 2)

    def test_capture_writes_exact_payload_format_and_bounded_sample_evidence(self):
        fmt = capture.MixFormat.parse(pcm())
        packet = sample_packet(flags=capture.DISCONTINUITY | capture.TIMESTAMP_ERROR)
        backend = Backend(fmt, [packet])
        result = self.run_core(backend)
        data = self.path.read_bytes()
        self.assertEqual(result["status"], "CAPTURED")
        self.assertEqual(result["actual_native"], "NOT_ASSERTED_BY_PROTOCOL_CORE")
        self.assertEqual(result["physical_hearing"], "NOT_RUN")
        self.assertEqual(backend.events, ["open", "start", "close"])
        self.assertEqual(result["frames"], 2)
        self.assertEqual(result["nonzero_samples"], 1)
        self.assertEqual(result["peak_normalized"], .5)
        self.assertEqual((result["discontinuities"], result["timestamp_errors"]), (1, 1))
        self.assertEqual(result["packets"][0]["device_position"], 100)
        self.assertEqual(result["packets"][0]["qpc_100ns"], 2000)
        self.assertEqual(result["audio_sha256"], hashlib.sha256(packet.data).hexdigest())
        self.assertEqual(result["wav_sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(struct.unpack_from("<I", data, 4)[0], len(data) - 8)
        self.assertEqual(data[20:20 + len(fmt.raw)], fmt.raw)
        offset = 20 + len(fmt.raw)
        self.assertEqual(data[offset:offset + 4], b"fact")
        self.assertEqual(struct.unpack_from("<I", data, offset + 8)[0], 2)
        self.assertEqual(data[offset + 12:offset + 16], b"data")
        self.assertEqual(data[offset + 20:], packet.data)

    def test_silent_or_empty_capture_never_qualifies(self):
        for packets in ([], [sample_packet(b"\0" * 4, capture.SILENT)],
                        [sample_packet(b"\0" * 4)]):
            with self.subTest(packets=packets):
                path = self.path.with_name("case-%d.wav" % len(list(Path(self.directory.name).iterdir())))
                backend = Backend(capture.MixFormat.parse(pcm()), packets)
                clock = Clock()
                with self.assertRaises(capture.CaptureError) as caught:
                    capture._capture_session(backend, "explicit-render-id", path, .25, 4096,
                                             clock=clock, wait=clock.wait)
                self.assertEqual(caught.exception.evidence["status"], "FAIL")
                self.assertEqual(backend.events[-1], "close")
                self.assertEqual(caught.exception.evidence["signal_packets"], 0)

    def test_changed_endpoint_state_direction_and_format_are_all_refused(self):
        for changed in ({"endpoint_id": "replacement"}, {"state": 4}, {"flow": 1},
                        {"format_bytes": pcm(rate=44100)}):
            with self.subTest(changed=changed):
                if self.path.exists():
                    self.path.unlink()
                backend = Backend(capture.MixFormat.parse(pcm()), [sample_packet()], changed=changed)
                with self.assertRaises(capture.CaptureError) as caught:
                    self.run_core(backend)
                self.assertEqual(caught.exception.evidence["status"], "FAIL")
                self.assertEqual(backend.events[-1], "close")

    def test_byte_exhaustion_fails_without_truncating_a_packet(self):
        backend = Backend(capture.MixFormat.parse(pcm()), [sample_packet()], repeat=True)
        with self.assertRaises(capture.CaptureError) as caught:
            self.run_core(backend, max_bytes=4)
        self.assertEqual(caught.exception.evidence["audio_bytes"], 4)
        self.assertEqual(len(caught.exception.evidence["packets"]), 1)
        self.assertEqual(backend.events[-1], "close")
        self.assertTrue(self.path.read_bytes().endswith(sample_packet().data))

    def test_packet_count_and_owner_duration_exhaustion_are_not_success(self):
        backend = Backend(capture.MixFormat.parse(pcm()), [sample_packet()], repeat=True)
        with patch.object(capture, "MAX_PACKETS", 2):
            with self.assertRaises(capture.CaptureError) as caught:
                self.run_core(backend)
        self.assertEqual(len(caught.exception.evidence["packets"]), 2)
        self.path.unlink()
        backend = Backend(capture.MixFormat.parse(pcm()), [sample_packet()])
        with self.assertRaises(capture.CaptureError) as caught:
            self.run_core(backend, stop=threading.Event())
        self.assertIn("before the owner stopped", str(caught.exception))
        self.assertEqual(backend.events[-1], "close")

    def test_existing_output_is_never_overwritten_or_started(self):
        self.path.write_bytes(b"existing sentinel")
        backend = Backend(capture.MixFormat.parse(pcm()), [sample_packet()])
        self.assertRaises(capture.CaptureError, self.run_core, backend)
        self.assertEqual(self.path.read_bytes(), b"existing sentinel")
        self.assertEqual(backend.events, ["open", "close"])

    def test_close_failure_cannot_publish_successful_sample_evidence(self):
        backend = Backend(capture.MixFormat.parse(pcm()), [sample_packet()], close_error=True)
        with self.assertRaises(capture.CaptureError) as caught:
            self.run_core(backend)
        self.assertEqual(caught.exception.evidence["status"], "FAIL")
        self.assertNotIn("cleanup", caught.exception.evidence)

    def native_packet_subject(self, *, frames=2, flags=0, pointer=True, empty=False,
                              release_error=False, fmt=None):
        subject = capture._NativeWasapi("explicit-render-id")
        subject.format = fmt or capture.MixFormat.parse(pcm())
        subject.buffer_frames = 100
        payload = ctypes.create_string_buffer(b"\x01" * max(1, frames * subject.format.block_align))
        releases = []
        def put(argument, ctype, value):
            ctypes.cast(argument, ctypes.POINTER(ctype)).contents.value = value
        def call(interface, slot, types, args, operation, allowed=(0,)):
            if slot == 5:
                put(args[0], capture.U32, max(1, frames))
            elif slot == 3:
                for argument, ctype, value in zip(args,
                    (capture.PTR, capture.U32, capture.U32, capture.U64, capture.U64),
                    (ctypes.addressof(payload) if pointer else None,
                     0 if empty else frames, flags, 123, 456)):
                    put(argument, ctype, value)
                return capture.BUFFER_EMPTY if empty else 0
            elif slot == 4:
                releases.append(args[0])
                if release_error:
                    raise capture.CaptureError("ReleaseBuffer failed")
            else:
                self.fail("Unexpected native boundary call")
            return 0
        subject._call = call
        return subject, releases

    def test_actual_packet_adapter_copies_then_releases_the_exact_frame_count(self):
        subject, releases = self.native_packet_subject()
        packet = subject.packet(100)
        self.assertEqual(packet.data, b"\x01" * 4)
        self.assertEqual((packet.device_position, packet.qpc_100ns), (123, 456))
        self.assertEqual(releases, [2])

    def test_native_silent_flag_never_reads_undefined_pointer_bytes(self):
        fmt = capture.MixFormat.parse(pcm(bits=8))
        subject, releases = self.native_packet_subject(fmt=fmt, pointer=False, flags=capture.SILENT)
        with patch.object(capture.ctypes, "string_at", side_effect=AssertionError("undefined read")):
            packet = subject.packet(100)
        self.assertEqual(packet.data, b"\x80" * 2)
        self.assertEqual(fmt.signal(packet.data), (0, 0.0))
        self.assertEqual(releases, [2])

    def test_native_invalid_packet_is_released_without_reading_or_truncating(self):
        for options, allowance in (({"frames": 3}, 4), ({"flags": 8}, 100),
                                   ({"pointer": False}, 100)):
            with self.subTest(options=options):
                subject, releases = self.native_packet_subject(**options)
                with patch.object(capture.ctypes, "string_at", side_effect=AssertionError("forbidden read")):
                    self.assertRaises(capture.CaptureError, subject.packet, allowance)
                self.assertEqual(releases, [0])

    def test_empty_native_buffer_is_not_released_and_release_error_is_not_hidden(self):
        subject, releases = self.native_packet_subject(empty=True)
        self.assertIsNone(subject.packet(100))
        self.assertEqual(releases, [])
        subject, releases = self.native_packet_subject(release_error=True)
        self.assertRaises(capture.CaptureError, subject.packet, 100)
        self.assertEqual(releases, [2])

    def test_owned_close_releases_every_reference_even_after_stop_failure(self):
        subject = capture._NativeWasapi("explicit-render-id")
        subject.thread = threading.get_ident()
        subject.initialized = subject.started = True
        released, holders, uninitialized = [], [], []
        factory = ctypes.CFUNCTYPE(capture.U32, capture.PTR)
        for name in ("enumerator", "device", "endpoint", "client", "capture"):
            callback = factory(lambda this, name=name: released.append(name) or 0)
            table = (capture.PTR * 3)(None, None, ctypes.cast(callback, capture.PTR).value)
            body = (ctypes.POINTER(capture.PTR) * 1)(ctypes.cast(table, ctypes.POINTER(capture.PTR)))
            holders.append((callback, table, body))
            subject.references.append(ctypes.cast(body, capture.PTR))
        subject.client = subject.references[-2]
        class Ole:
            def CoUninitialize(self):
                uninitialized.append(True)
        subject.ole = Ole()
        subject._call = lambda *args, **kwargs: (_ for _ in ()).throw(capture.CaptureError("Stop failed"))
        with patch.object(capture.ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, create=True):
            self.assertRaises(capture.CaptureError, subject.close)
            subject.close()
        self.assertEqual(released, ["capture", "client", "endpoint", "device", "enumerator"])
        self.assertEqual(uninitialized, [True])
        self.assertFalse(subject.references)


    def native_audio_subject(self, *, count=2, unavailable=False, fail_state=False,
                             invalid_volume=False, multiprocess=False):
        """Native-call boundary, retaining real ctypes release-table ownership."""
        subject = capture._NativeWasapi("explicit-render-id")
        subject.thread = threading.get_ident()
        subject.device = capture.PTR(123)
        events, released, holders, names = [], [], [], {123: ("device", None)}
        factory = ctypes.CFUNCTYPE(capture.U32, capture.PTR)
        def pointer(name, index=None):
            callback = factory(lambda this, name=name, index=index:
                               released.append((name, index)) or 0)
            table = (capture.PTR * 3)(None, None, ctypes.cast(callback, capture.PTR).value)
            body = (ctypes.POINTER(capture.PTR) * 1)(ctypes.cast(table, ctypes.POINTER(capture.PTR)))
            holders.append((callback, table, body))
            result = ctypes.cast(body, capture.PTR)
            names[result.value] = (name, index)
            return result
        def put(argument, kind, value):
            ctypes.cast(argument, ctypes.POINTER(kind)).contents.value = value
        expected_slots = {
            "IMMDevice.Activate(IAudioEndpointVolume)": 3,
            "IMMDevice.Activate(IAudioMeterInformation)": 3,
            "IMMDevice.Activate(IAudioSessionManager2)": 3,
            "IAudioSessionManager2.GetSessionEnumerator": 5,
            "IAudioSessionEnumerator.GetCount": 3,
            "IAudioSessionEnumerator.GetSession": 4,
            "IAudioSessionControl.QueryInterface(IAudioSessionControl2)": 0,
            "IAudioSessionControl2.GetProcessId": 14,
            "IAudioSessionControl.GetState": 3,
            "IAudioSessionControl.QueryInterface(ISimpleAudioVolume)": 0,
            "IAudioSessionControl.QueryInterface(IAudioMeterInformation)": 0,
            "IAudioEndpointVolume.GetMasterVolumeLevelScalar": 9,
            "IAudioEndpointVolume.GetMute": 15,
            "ISimpleAudioVolume.GetMasterVolume": 4,
            "ISimpleAudioVolume.GetMute": 6,
            "IAudioMeterInformation.GetPeakValue": 3,
        }
        def call(owner, slot, types, args, operation, allowed=(0,)):
            self.assertIn(operation, expected_slots, "a setter/unreviewed API was called")
            self.assertEqual(slot, expected_slots[operation])
            name, index = names[owner.value]
            events.append((operation, name, index))
            if "Activate(" in operation or "QueryInterface(" in operation:
                if "IAudioMeterInformation)" in operation and unavailable:
                    self.assertIn(0x80004002, allowed)
                    put(args[-1], capture.PTR, None)
                    return 0x80004002
                child = operation[operation.index("(") + 1:-1]
                result = pointer(child, index)
                put(args[-1], capture.PTR, result.value)
            elif operation == "IAudioSessionManager2.GetSessionEnumerator":
                put(args[-1], capture.PTR, pointer("enumerator").value)
            elif operation == "IAudioSessionEnumerator.GetCount":
                put(args[0], capture.I32, count)
            elif operation == "IAudioSessionEnumerator.GetSession":
                put(args[-1], capture.PTR, pointer("control", args[0]).value)
            elif operation == "IAudioSessionControl2.GetProcessId":
                put(args[0], capture.U32, 987 if index == 0 else 77)
                return 0x0889000D if multiprocess and index == 1 else 0
            elif operation == "IAudioSessionControl.GetState":
                if fail_state:
                    raise capture.CaptureError("original state read failed")
                put(args[0], capture.I32, 1)
            elif operation.endswith("GetMute"):
                put(args[0], capture.I32, 1 if name == "ISimpleAudioVolume" else 0)
            elif operation.endswith("GetMasterVolumeLevelScalar"):
                put(args[0], ctypes.c_float, float("nan") if invalid_volume else .75)
            elif operation.endswith("GetMasterVolume"):
                put(args[0], ctypes.c_float, .5)
            elif operation.endswith("GetPeakValue"):
                put(args[0], ctypes.c_float, .125)
            else:
                self.fail("Unhandled real native diagnostic API")
            return 0
        subject._call = call
        # Keep real callback/table allocations alive until every counted Release.
        subject._diagnostic_test_owners = holders
        return subject, events, released

    def test_readonly_native_audio_snapshot_keeps_only_the_requested_process(self):
        subject, events, released = self.native_audio_subject()
        with patch.object(capture.ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, create=True):
            row = subject.audio_diagnostics(77)
        self.assertEqual(row["status"], "OBSERVED")
        self.assertEqual(row["endpoint_volume"], {"master_volume": .75, "muted": False})
        self.assertEqual(row["endpoint_meter"], {"status": "OBSERVED", "peak": .125})
        self.assertEqual((row["enumerated_sessions"], row["other_process_sessions"],
                          row["matching_sessions"]), (2, 1, 1))
        self.assertEqual(row["sessions"], [dict(enumeration_index=1, reported_process_id=77,
            attribution="SINGLE_PROCESS", state=1, master_volume=.5, muted=True,
            meter={"status": "OBSERVED", "peak": .125})])
        self.assertFalse(subject.references)
        self.assertEqual(len(released), 10)
        self.assertEqual(released[0], ("IAudioMeterInformation", 1))
        self.assertEqual(released[-1], ("IAudioEndpointVolume", None))
        self.assertFalse(any("GetState" in op and index == 0 for op, _, index in events))

    def test_readonly_audio_unavailable_meter_and_shared_session_are_explicit(self):
        subject, events, released = self.native_audio_subject(unavailable=True, multiprocess=True)
        with patch.object(capture.ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, create=True):
            row = subject.audio_diagnostics(77)
        absent = {"status": "UNAVAILABLE", "hresult": "0x80004002"}
        self.assertEqual(row["endpoint_meter"], absent)
        self.assertEqual(row["sessions"][0]["meter"], absent)
        self.assertEqual(row["sessions"][0]["attribution"], "MULTI_PROCESS_INITIAL_PID")
        self.assertEqual(len(released), 8)
        self.assertFalse(subject.references)

    def test_readonly_audio_bounds_and_primary_failures_release_all_temporary_owners(self):
        for options, message in (({"count": 65}, "64-session bound"),
                                 ({"fail_state": True}, "original state read failed"),
                                 ({"invalid_volume": True}, "invalid normalized value")):
            with self.subTest(options=options):
                subject, events, released = self.native_audio_subject(**options)
                with patch.object(capture.ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, create=True):
                    with self.assertRaisesRegex(capture.CaptureError, message) as caught:
                        subject.audio_diagnostics(77)
                self.assertEqual(caught.exception.evidence["status"], "ERROR")
                self.assertTrue(released)
                self.assertFalse(subject.references)
                if "count" in options:
                    self.assertFalse(any(op == "IAudioSessionEnumerator.GetSession"
                                         for op, _, _ in events))
        subject, events, released = self.native_audio_subject()
        for pid in (None, True, 0, -1, 2 ** 32):
            with self.subTest(pid=pid), self.assertRaises(capture.CaptureError):
                subject.audio_diagnostics(pid)
        self.assertEqual(events, [])
        self.assertEqual(released, [])

    def test_audio_diagnostics_do_not_turn_real_silence_into_signal(self):
        clock = Clock()
        backend = Backend(capture.MixFormat.parse(pcm()),
                          [sample_packet(raw=b"\x00\x00" * 2)])
        calls = []
        def audio(process_id):
            calls.append(process_id)
            return {"status": "OBSERVED", "endpoint_meter": {"peak": .5},
                    "sessions": [{"reported_process_id": process_id, "state": 1}]}
        backend.audio_diagnostics = audio
        with self.assertRaises(capture.CaptureError) as caught:
            capture._capture_session(backend, "explicit-render-id", self.path,
                .25, 1024, clock=clock, wait=clock.wait, observed_process_id=77)
        evidence = caught.exception.evidence
        self.assertEqual(evidence["status"], "FAIL")
        self.assertEqual(evidence["nonzero_samples"], 0)
        self.assertIn("no non-silent sample", evidence["error"])
        self.assertEqual(calls, [77, 77])
        self.assertEqual([r["phase"] for r in evidence["audio_observations"]],
                         ["capture_started", "capture_finishing"])
        self.assertEqual(backend.events[-1], "close")

    def test_context_starts_and_stops_only_its_owned_worker(self):
        ids = []
        def fake(endpoint, output, *, seconds, max_bytes, stop, ready):
            ids.append(threading.get_ident())
            ready({})
            self.assertTrue(stop.wait(2))
            return {"status": "CONTRACT_TEST_ONLY"}
        with patch.object(capture, "capture_endpoint", fake):
            with capture.WasapiLoopbackCapture("explicit-render-id", self.path) as owner:
                self.assertNotEqual(ids[0], threading.get_ident())
                self.assertRaises(capture.CaptureError, owner.evidence)
            self.assertEqual(owner.evidence()["status"], "CONTRACT_TEST_ONLY")
            self.assertFalse(owner._thread.is_alive())

    def test_context_reports_a_real_worker_failure_after_readiness(self):
        def fake(endpoint, output, *, seconds, max_bytes, stop, ready):
            ready({})
            stop.wait(2)
            raise capture.CaptureError("native read failed", {"status": "FAIL"})
        with patch.object(capture, "capture_endpoint", fake):
            with self.assertRaisesRegex(capture.CaptureError, "native read failed"):
                with capture.WasapiLoopbackCapture("explicit-render-id", self.path):
                    pass

    def test_wav_header_failure_survives_a_secondary_close_failure(self):
        owned = self.path.open("x+b", buffering=0)
        class Broken:
            def write(self, data):
                raise OSError("primary header write")
            def close(self):
                owned.close()
                raise OSError("secondary close")
        with patch.object(Path, "open", return_value=Broken()):
            with self.assertRaisesRegex(OSError, "primary header write") as caught:
                with capture._WaveSink(self.path, capture.MixFormat.parse(pcm())):
                    self.fail("a failed header must not enter the body")
        self.assertTrue(owned.closed)
        self.assertTrue(any("secondary close" in note for note in caught.exception.__notes__))

    def test_wav_body_and_finalization_failures_survive_close_failure(self):
        for phase in ("body", "finalization"):
            with self.subTest(phase=phase):
                path = self.path.with_name(phase + ".wav")
                owned = path.open("x+b", buffering=0)
                class Broken:
                    writes = 0
                    def __getattr__(self, name):
                        return getattr(owned, name)
                    def write(self, data):
                        self.writes += 1
                        if phase == "finalization" and self.writes > 1 and owned.tell() == 0:
                            raise OSError("primary finalization")
                        return owned.write(data)
                    def close(self):
                        owned.close()
                        raise OSError("secondary close")
                expected = ValueError if phase == "body" else OSError
                with patch.object(Path, "open", return_value=Broken()):
                    with self.assertRaisesRegex(expected, "primary " + phase) as caught:
                        with capture._WaveSink(path, capture.MixFormat.parse(pcm())) as sink:
                            sink.write(sample_packet().data)
                            if phase == "body":
                                raise ValueError("primary body")
                self.assertTrue(owned.closed)
                self.assertTrue(any("secondary close" in note for note in caught.exception.__notes__))

    def test_wav_close_failure_alone_rejects_an_otherwise_complete_capture(self):
        owned = self.path.open("x+b", buffering=0)
        class Broken:
            def __getattr__(self, name):
                return getattr(owned, name)
            def close(self):
                owned.close()
                raise OSError("primary close failure")
        sink = capture._WaveSink(self.path, capture.MixFormat.parse(pcm()))
        with patch.object(Path, "open", return_value=Broken()):
            with self.assertRaisesRegex(OSError, "primary close failure"):
                with sink:
                    sink.write(sample_packet().data)
        self.assertTrue(owned.closed)
        self.assertGreater(sink.wav_bytes, sink.audio_bytes)
        self.assertEqual(len(sink.wav_sha256), 64)

    def test_limits_reject_ambiguous_or_unbounded_requests(self):
        for endpoint, seconds, size in (("", 1, 1), ("id\0tail", 1, 1),
            ("id", float("nan"), 1), ("id", 181, 1), ("id", True, 1),
            ("id", 1, True), ("id", 1, capture.MAX_AUDIO_BYTES + 1)):
            with self.subTest(endpoint=endpoint, seconds=seconds, size=size):
                self.assertRaises(capture.CaptureError, capture._limits, endpoint, seconds, size)

    def test_non_windows_cli_records_not_run_without_creating_audio(self):
        report = self.path.with_suffix(".json")
        with patch.object(capture.sys, "platform", "linux"):
            code = capture.main(["--endpoint-id", "explicit-render-id",
                                 "--output", str(self.path), "--report", str(report)])
        self.assertEqual(code, 77)
        self.assertEqual(json.loads(report.read_text())["status"], "NOT_RUN")
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
