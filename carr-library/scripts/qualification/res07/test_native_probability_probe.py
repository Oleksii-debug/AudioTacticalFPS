"""Synthetic ABI/lifecycle/segmentation controls, never native quality evidence."""
import ctypes as C
import hashlib
import io
import json
from pathlib import Path
import struct
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest import mock
import wave
import zipfile

import native_probability_probe as subject
import native_diarization_probe as probe
import test_fourth_speaker_diagnostic as legacy


class Function:
    def __init__(self, callback):
        self.callback = callback

    def __call__(self, *args):
        return self.callback(*args)


class FakeNative:
    """Writes real ctypes output buffers; faults are before/after ownership."""
    def __init__(self, failure=None):
        self.events, self.failure, self.config = [], failure, None
        self.speakers, self.cadence, self.start, self.frames = 8, C.c_float(.01).value, 0, 3000
        self.segments = [dict(start=.7709999776482582, end=2.0789999552965166, speaker=1)]
        self.values = [0.] * (3000 * 8)
        for frame in range(100, 200):
            self.values[frame * 8] = .9
        self.changed_count, self.null_model, self.null_stream = False, False, False
        names = ("diar_create", "diar_destroy", "diar_num_speakers", "diar_seconds_per_frame",
                 "diar_stream_open", "diar_stream_push_f32", "diar_stream_finish",
                 "diar_stream_close", "diar_frame_count", "diar_frame_probs_start",
                 "diar_frame_probs", "diar_segments", "asr_last_error", "asr_version")
        for name in names:
            setattr(self, "nemo_speech_" + name, Function(getattr(self, name)))
        subject.bind(self)

    def status(self, name):
        self.events.append(name)
        return 3 if self.failure == name else 0

    def diar_create(self, cfg, out):
        self.config = ModelConfigCopy(C.cast(cfg, C.POINTER(subject.ModelConfig)).contents)
        status = self.status("create")
        if not status and not self.null_model:
            C.cast(out, C.POINTER(C.c_void_p))[0] = 100
        return status

    def diar_destroy(self, _):
        self.events.append("destroy")

    def diar_num_speakers(self, _):
        return self.speakers

    def diar_seconds_per_frame(self, _):
        return self.cadence

    def diar_stream_open(self, _, out):
        status = self.status("open")
        if not status and not self.null_stream:
            C.cast(out, C.POINTER(C.c_void_p))[0] = 200
        return status

    def diar_stream_push_f32(self, _, samples, count, rate):
        self.push = (count, rate, samples[0], samples[-1])
        return self.status("push")

    def diar_stream_finish(self, _):
        return self.status("finish")

    def diar_stream_close(self, _):
        self.events.append("close")

    def diar_frame_count(self, _):
        return self.frames if "finish" in self.events else 2112

    def diar_frame_probs_start(self, _):
        return self.start

    def diar_frame_probs(self, _, out, capacity):
        status = self.status("probabilities")
        if not status:
            assert capacity == len(self.values)
            for index, value in enumerate(self.values):
                out[index] = value
        return status

    def diar_segments(self, _, cfg, out, capacity, count):
        assert cfg is None
        status = self.status("segments_fill" if out is not None else "segments_count")
        count = C.cast(count, C.POINTER(C.c_size_t))
        count[0] = len(self.segments) + int(out is not None and self.changed_count)
        if out is not None:
            assert capacity == len(self.segments)
            for index, row in enumerate(self.segments):
                out[index] = subject.Segment(row["start"], row["end"], row["speaker"])
        return status

    def asr_last_error(self):
        return b"original synthetic native failure"

    def asr_version(self):
        return b"nemo-speech-asr 0.3.1"


def ModelConfigCopy(cfg):
    return {name: getattr(cfg, name) for name, _ in cfg._fields_}


def trace(changes):
    values = [0.] * 24000
    for channel, start, end, value in changes:
        for frame in range(start, end):
            values[frame * 8 + channel] = value
    raw = struct.pack("<24000f", *values)
    return dict(frame_count=3000, observed_num_speakers=8, observed_seconds_per_frame=C.c_float(.01).value,
                frame_probs_start=0, raw_sha256=hashlib.sha256(raw).hexdigest()), raw


class NativeProbabilityContracts(unittest.TestCase):
    def setUp(self):
        self.samples = (C.c_float * subject.SAMPLE_COUNT)()

    def test_exact_x64_layout_integer_widths_and_explicit_cpu_lc_profiles(self):
        self.assertEqual(C.sizeof(subject.ModelConfig), 56)
        self.assertEqual(C.sizeof(subject.Segment), 24)
        offsets = {name: getattr(subject.ModelConfig, name).offset for name, _ in subject.ModelConfig._fields_}
        self.assertEqual(offsets, dict(size=0, model_path=8, gpu=16, preset=24, chunk_frames=32,
            right_context_frames=36, left_context_frames=40, fifo_frames=44, spkcache_frames=48,
            update_period_frames=52))
        native = FakeNative()
        self.assertIs(native.nemo_speech_diar_frame_count.restype, C.c_int64)
        self.assertIs(native.nemo_speech_diar_frame_probs_start.restype, C.c_int64)
        self.assertIs(native.nemo_speech_diar_seconds_per_frame.restype, C.c_double)
        self.assertIs(native.nemo_speech_diar_stream_push_f32.argtypes[2], C.c_size_t)
        self.assertIsNone(native.nemo_speech_diar_destroy.restype)
        default = ModelConfigCopy(subject.config_for("fixed.gguf", "default"))
        candidate = ModelConfigCopy(subject.config_for("fixed.gguf", "model-card-offline"))
        self.assertEqual(default, dict(size=56, model_path=b"fixed.gguf", gpu=-1, preset=b"v3-offline",
            chunk_frames=0, right_context_frames=0, left_context_frames=1, fifo_frames=0,
            spkcache_frames=0, update_period_frames=0))
        self.assertEqual(candidate, dict(size=56, model_path=b"fixed.gguf", gpu=-1, preset=None,
            chunk_frames=340, right_context_frames=40, left_context_frames=1, fifo_frames=40,
            spkcache_frames=264, update_period_frames=300))
        for invalid in ("offline", "v3-streaming", "arbitrary", ["default"]):
            with self.subTest(profile=invalid), self.assertRaises(ValueError):
                subject.config_for("fixed.gguf", invalid)

    def test_full_single_push_finish_raw_publication_precedes_segments_and_cleanup(self):
        native, retained = FakeNative(), []
        self.samples[0], self.samples[-1] = -1., 32767 / 32768
        def retain(metadata, raw):
            self.assertEqual(native.events, ["create", "open", "push", "finish", "probabilities"])
            native.events.append("publish_raw")
            retained.append((metadata.copy(), raw))
        metadata, raw, segments = subject.capture(native, "fixed.gguf", self.samples, "default", retain)
        self.assertEqual(native.push, (480000, 16000, -1., 32767 / 32768))
        self.assertEqual(native.events, ["create", "open", "push", "finish", "probabilities",
                                       "publish_raw", "segments_count", "segments_fill", "close", "destroy"])
        self.assertEqual(metadata["frames_before_finish"], 2112)
        self.assertEqual(metadata["observed_seconds_per_frame"], C.c_float(.01).value)
        self.assertNotEqual(metadata["observed_seconds_per_frame"], .01)
        self.assertEqual((metadata["frame_probs_start"], metadata["frame_count"]), (0, 3000))
        self.assertEqual(len(raw), 96000)
        self.assertEqual(struct.unpack_from("<8f", raw, 100 * 8 * 4), (C.c_float(.9).value, 0., 0., 0., 0., 0., 0., 0.))
        self.assertEqual(retained[0][1], raw)
        self.assertEqual(segments, native.segments)
        self.assertTrue(subject.segmentation_stages(metadata, raw, segments)["native_defaults_reproduced"])

    def test_each_native_status_failure_preserves_cause_and_owned_cleanup_order(self):
        for failure in ("create", "open", "push", "finish", "probabilities", "segments_count", "segments_fill"):
            with self.subTest(failure=failure):
                native = FakeNative(failure)
                with self.assertRaisesRegex(RuntimeError, "original synthetic native failure"):
                    subject.capture(native, "fixed.gguf", self.samples, "default", lambda *_: None)
                if failure == "create":
                    self.assertNotIn("destroy", native.events)
                elif failure == "open":
                    self.assertEqual(native.events[-1], "destroy")
                    self.assertNotIn("close", native.events)
                else:
                    self.assertEqual(native.events[-2:], ["close", "destroy"])

    def test_raw_retention_stop_preserves_identity_closes_both_and_never_segments(self):
        native, stop = FakeNative(), KeyboardInterrupt("retained stop")
        def retain(*_):
            raise stop
        with self.assertRaises(KeyboardInterrupt) as caught:
            subject.capture(native, "fixed.gguf", self.samples, "default", retain)
        self.assertIs(caught.exception, stop)
        self.assertEqual(native.events[-2:], ["close", "destroy"])
        self.assertNotIn("segments_count", native.events)

    def test_cleanup_error_does_not_replace_primary_and_model_is_still_destroyed(self):
        native, stop = FakeNative(), InterruptedError("original stop")
        native.nemo_speech_diar_stream_close = Function(lambda _: (_ for _ in ()).throw(OSError("close")))
        with self.assertRaises(InterruptedError) as caught:
            subject.capture(native, "fixed.gguf", self.samples, "default", lambda *_: (_ for _ in ()).throw(stop))
        self.assertIs(caught.exception, stop)
        self.assertEqual(native.events[-1], "destroy")
        self.assertIn("Native cleanup also failed: OSError", stop.__notes__)

    def test_wrong_grid_capacity_probability_and_null_handles_fail_closed(self):
        for field, value in (("speakers", 7), ("cadence", float("nan")), ("cadence", .01),
                             ("cadence", .08), ("start", 1),
                             ("frames", 0), ("frames", 1 << 34), ("null_model", True),
                             ("null_stream", True), ("changed_count", True)):
            with self.subTest(field=field, value=value):
                native = FakeNative()
                setattr(native, field, value)
                with self.assertRaises((ValueError, RuntimeError)):
                    subject.capture(native, "fixed.gguf", self.samples, "default", lambda *_: None)
                self.assertNotEqual(native.events[-1], "segments_fill")
        for value in (float("nan"), float("inf"), -.01, 1.01):
            native = FakeNative()
            native.values[2675 * 8 + 7] = value
            with self.subTest(probability=value), self.assertRaises(ValueError):
                subject.capture(native, "fixed.gguf", self.samples, "default", lambda *_: None)
            self.assertNotIn("segments_count", native.events)

    def test_exact_pcm16_scaling_without_peak_normalization(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixed.wav"
            data = struct.pack("<4h", -32768, 32767, -1, 1234) + b"\0\0" * (480000 - 4)
            with wave.open(str(path), "wb") as wav:
                wav.setparams((1, 2, 16000, 480000, "NONE", "not compressed"))
                wav.writeframes(data)
            samples = subject.pcm_samples(path)
            self.assertEqual(list(samples[:4]), [-1., 32767 / 32768, -1 / 32768, 1234 / 32768])

    def test_reference_short_turn_is_not_automatically_dropped_before_padding(self):
        metadata, raw = trace([(7, 2675, 2711, .9)])
        result = subject.segmentation_stages(metadata, raw,
            [dict(start=26.520999402090908, end=27.18899939404428, speaker=8)])
        row = result["channels"][7]
        self.assertEqual(row["hysteresis_frame_intervals"], [[2675, 2711]])
        self.assertEqual(row["dropped_seconds"], [])
        self.assertEqual(row["windows"][0]["frame_indices"], list(range(2675, 2712)))
        self.assertEqual(row["windows"][1]["frame_indices"], list(range(2837, 2875)))
        self.assertEqual(row["windows"][0]["frames_above_default_onset"], 36)
        self.assertEqual(len(result["channels"]), 8)
        self.assertEqual(result["speaker_identity_inference"], "NOT_PERFORMED")
        self.assertEqual(json.loads(json.dumps(result)), result)

    def test_strict_float32_hysteresis_thresholds_and_lone_spike_drop(self):
        metadata, raw = trace([(0, 100, 101, C.c_float(.641).value), (0, 101, 102, .7),
                               (0, 102, 111, C.c_float(.561).value), (0, 111, 112, .56),
                               (7, 2676, 2677, .9)])
        result = subject.segmentation_stages(metadata, raw, [])
        self.assertEqual(result["channels"][0]["hysteresis_frame_intervals"], [[101, 111]])
        self.assertEqual(result["channels"][7]["hysteresis_frame_intervals"], [[2676, 2677]])
        self.assertEqual(len(result["channels"][7]["dropped_seconds"]), 1)
        self.assertEqual(result["onset"], C.c_float(.641).value)
        self.assertNotEqual(result["onset"], .641)

    def test_padding_and_merge_precede_minimum_duration_filter(self):
        metadata, raw = trace([(3, 100, 110, .9), (3, 150, 160, .9)])
        result = subject.segmentation_stages(metadata, raw,
            [dict(start=.7709999776482582, end=1.678999964237213, speaker=4)])
        row = result["channels"][3]
        self.assertEqual(len(row["padded_seconds"]), 2)
        self.assertTrue(all(end - start < .511 for start, end in row["padded_seconds"]))
        self.assertEqual(len(row["merged_seconds"]), 1)
        self.assertEqual(len(row["retained_seconds"]), 1)

    def test_frame_zero_clamp_and_active_tail_keep_actual_end(self):
        metadata, raw = trace([(1, 0, 100, .9), (5, 2950, 3000, .9)])
        result = subject.segmentation_stages(metadata, raw,
            [dict(start=0., end=1.0789999776482582, speaker=2),
             dict(start=29.270999340623618, end=29.999999329447746, speaker=6)])
        self.assertEqual(result["channels"][1]["padded_seconds"][0][0], 0.)
        self.assertEqual(result["channels"][5]["padded_seconds"][0][1], 29.999999329447746)

    def test_replay_refuses_changed_native_segments_or_raw_identity(self):
        metadata, raw = trace([(0, 100, 200, .9)])
        with self.assertRaisesRegex(ValueError, "differs from actual native"):
            subject.segmentation_stages(metadata, raw, [dict(start=.771, end=2.079, speaker=2)])
        with self.assertRaisesRegex(ValueError, "identity or geometry"):
            subject.segmentation_stages(metadata, raw[:-4], [])
        with self.assertRaisesRegex(ValueError, "identity or geometry"):
            subject.segmentation_stages(dict(metadata, observed_seconds_per_frame=.01), raw, [])

    def test_retained_cli_controls_are_original_two_first_crop_bytes(self):
        self.assertEqual(set(subject.CLI_CONTROLS), {"default", "model-card-offline"})
        for profile, (_, digest) in subject.CLI_CONTROLS.items():
            with self.subTest(profile=profile):
                self.assertEqual(hashlib.sha256(subject.cli_control(profile)).hexdigest(), digest)


class ProbabilityRunnerContracts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.work, self.evidence = root / "work", root / "evidence"
        self.work.mkdir()
        self.evidence.mkdir()
        self.source, self.manifest = "a" * 40, "b" * 64
        self.native = FakeNative()
        self.metadata, self.raw, self.segments = subject.capture(self.native, "fixed.gguf",
            (C.c_float * subject.SAMPLE_COUNT)(), "default", lambda *_: None)
        self.metadata.update(source_commit=self.source, upstream_commit=probe.UPSTREAM,
            manifest_sha256=self.manifest, dll_sha256=subject.DLL_SHA256,
            pcm_sha256=subject.PCM_SHA256, reference_sha256=subject.REFERENCE_SHA256)
        self.expected = subject.render_rttm(self.segments, probe.fixture_for("first-half")["recording_id"])
        for target, name, value in ((subject, "admitted_pack", {"fixed": True}),
                                   (subject, "cli_control", self.expected),
                                   (probe, "cpu_preflight", {}),
                                   (probe, "observe_firewall", {"enforced": True})):
            patcher = mock.patch.object(target, name, return_value=value)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)

    def native_result(self, args, **kwargs):
        self.call = (args, kwargs)
        output = kwargs["cwd"]
        probe._publish(output / subject.RAW_NAME, self.raw)
        probe._json(output / "frame-probabilities.json", self.metadata)
        probe._json(output / "native-segments.json", self.segments)
        probe._publish(output / "hypothesis.rttm", self.expected)
        probe._json(output / "segmentation-stages.json",
                    subject.segmentation_stages(self.metadata, self.raw, self.segments))
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"native original", elapsed=.25)

    def run_case(self, side_effect=None):
        with mock.patch.object(probe, "run_process", side_effect=side_effect or self.native_result):
            return subject.qualify(self.work, self.evidence, self.manifest, self.source,
                                   "default", "owned-python-outbound-rule")

    def test_actual_child_host_firewall_owned_budget_and_sanitized_invocation(self):
        with mock.patch.dict(subject.os.environ, {"NEMO_SPEECH_DIAR_PRESET": "wrong",
                                                 "UNRELATED_PRIVATE_VALUE": "unrelated",
                                                 "PROCESSOR_ARCHITECTURE": "AMD64",
                                                 "PROCESSOR_ARCHITEW6432": "AMD64"}):
            report = self.run_case()
        args, kwargs = self.call
        self.assertEqual(args[1:3], ["-I", "-B"])
        self.assertEqual(kwargs["budget"].timeout, 300)
        self.assertEqual(kwargs["budget"].max_output_bytes, 1024**2)
        self.assertEqual(kwargs["budget"].max_staging_files, 16)
        self.assertTrue(kwargs["owned_tree"])
        self.assertEqual(kwargs["watch"], (kwargs["cwd"],))
        self.assertNotIn("NEMO_SPEECH_DIAR_PRESET", kwargs["env"])
        self.assertNotIn("UNRELATED_PRIVATE_VALUE", kwargs["env"])
        self.assertEqual(kwargs["env"].get("PROCESSOR_ARCHITECTURE"), "AMD64")
        self.assertEqual(kwargs["env"].get("PROCESSOR_ARCHITEW6432"), "AMD64")
        self.assertEqual(kwargs["env"]["OMP_NUM_THREADS"], "2")
        self.assertEqual(self.observe_firewall.call_count, 2)
        for call in self.observe_firewall.call_args_list:
            self.assertEqual(call.args[1], Path(subject.sys.executable).absolute())
        self.assertEqual(report["cli_equivalence"], "BYTE_EXACT")
        self.assertEqual(report["quality_gate"], "NOT_DEFINED")
        self.assertEqual(report["acceptance"], "NOT_CERTIFIED")
        invocation = json.loads((self.evidence / "native-invocation.json").read_text())
        self.assertEqual(invocation["argv"], args)
        self.assertEqual(invocation["environment"], kwargs["env"])
        self.assertEqual((self.evidence / subject.RAW_NAME).read_bytes(), self.raw)

    def test_different_cli_rttm_refuses_equivalence_and_retains_raw_originals(self):
        self.cli_control.return_value = self.expected.replace(b"speaker_1", b"speaker_2")
        with self.assertRaisesRegex(ValueError, "unchanged original CLI RTTM"):
            self.run_case()
        report = json.loads((self.evidence / "report.json").read_text())
        self.assertEqual((report["status"], report["cli_equivalence"]), ("FAIL", "FAIL"))
        self.assertEqual(report["inference"], "NATIVE_CHILD_RETURNED_NOT_ACCEPTED")
        self.assertEqual((self.evidence / subject.RAW_NAME).read_bytes(), self.raw)

    def test_wrong_firewall_program_refuses_before_native_work(self):
        self.observe_firewall.return_value = {"enforced": False}
        with mock.patch.object(probe, "run_process") as native, self.assertRaisesRegex(ValueError, "Python child"):
            subject.qualify(self.work, self.evidence, self.manifest, self.source, "default", "wrong-exe-rule")
        native.assert_not_called()

    def test_changed_pack_after_native_work_cannot_certify_capture(self):
        self.admitted_pack.side_effect = [{"fixed": True}, {"fixed": False}]
        with self.assertRaisesRegex(ValueError, "pack changed"):
            self.run_case()
        self.assertEqual(json.loads((self.evidence / "report.json").read_text())["status"], "FAIL")

    def test_nonzero_child_keeps_original_stderr_and_bounded_raw(self):
        def failed(*args, **kwargs):
            result = self.native_result(*args, **kwargs)
            result.returncode = 23
            return result
        with self.assertRaisesRegex(RuntimeError, "child did not exit successfully"):
            self.run_case(failed)
        self.assertEqual((self.evidence / "native-stderr.txt").read_bytes(), b"native original")
        self.assertEqual((self.evidence / subject.RAW_NAME).read_bytes(), self.raw)
        self.assertEqual(json.loads((self.evidence / "report.json").read_text())["child_exit_code"], 23)

    def test_timeout_after_raw_publication_retains_original_without_replacing_timeout(self):
        primary = TimeoutError("original native deadline")
        def timeout(*args, **kwargs):
            probe._publish(kwargs["cwd"] / subject.RAW_NAME, self.raw)
            raise primary
        with self.assertRaises(TimeoutError) as caught:
            self.run_case(timeout)
        self.assertIs(caught.exception, primary)
        self.assertEqual((self.evidence / subject.RAW_NAME).read_bytes(), self.raw)
        report = json.loads((self.evidence / "report.json").read_text())
        self.assertEqual(report["inference"], "NATIVE_INVOCATION_FAILED_NOT_ACCEPTED")
        self.assertEqual(report["diagnostic_pipes"], "UNAVAILABLE_ON_RUNNER_EXCEPTION")

    def test_pending_owner_settles_before_partial_raw_is_read(self):
        event = threading.Event()
        owner = SimpleNamespace(quiescent_event=event, close=event.set)
        pending = probe.AudioCleanupPending("original ownership failure", cleanup_owner=owner)
        def failed(*args, **kwargs):
            probe._publish(kwargs["cwd"] / subject.RAW_NAME, self.raw)
            raise pending
        original_read = probe.read_bound
        def bound(path, *args, **kwargs):
            if Path(path).name == subject.RAW_NAME:
                self.assertTrue(event.is_set())
            return original_read(path, *args, **kwargs)
        with mock.patch.object(probe, "read_bound", side_effect=bound), \
                self.assertRaises(probe.AudioCleanupPending) as caught:
            self.run_case(failed)
        self.assertIs(caught.exception, pending)
        self.assertEqual((self.evidence / subject.RAW_NAME).read_bytes(), self.raw)

    def test_unsettled_cleanup_interrupt_never_reads_or_publishes_partial_trace(self):
        owner = SimpleNamespace(quiescent_event=threading.Event())
        pending = probe.AudioCleanupPending("unsettled", cleanup_owner=owner)
        stop = KeyboardInterrupt("retained stop")
        def failed(*args, **kwargs):
            probe._publish(kwargs["cwd"] / subject.RAW_NAME, self.raw)
            raise pending
        with mock.patch.object(probe, "wait_for_cleanup", side_effect=stop), \
                self.assertRaises(KeyboardInterrupt) as caught:
            self.run_case(failed)
        self.assertIs(caught.exception, stop)
        self.assertFalse((self.evidence / subject.RAW_NAME).exists())
        self.assertEqual(json.loads((self.evidence / "report.json").read_text())[
            "partial_output_retention"], "NOT_READ_UNSETTLED_CHILD")

    def test_nonzero_primary_survives_evidence_publication_failure(self):
        original_publish = probe._publish
        def publish(path, data):
            if Path(path) == self.evidence / "native-stderr.txt":
                raise OSError("retained publication fault")
            return original_publish(path, data)
        def failed(*args, **kwargs):
            result = self.native_result(*args, **kwargs)
            result.returncode = 23
            return result
        with mock.patch.object(probe, "_publish", side_effect=publish), \
                self.assertRaisesRegex(RuntimeError, "exit 23") as caught:
            self.run_case(failed)
        self.assertIn("Retaining native-stderr.txt also failed: OSError", caught.exception.__notes__)
        self.assertEqual((self.evidence / subject.RAW_NAME).read_bytes(), self.raw)


class ProbabilityPlanContracts(unittest.TestCase):
    def setUp(self):
        legacy.FourthSpeakerContracts.setUp(self)
        dll = b"synthetic DLL never executed".ljust(61440, b"\0")
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr(probe.EXE.removeprefix("runtime/"), b"synthetic native executable")
            output.writestr(subject.DLL_RELATIVE.removeprefix("runtime/"), dll)
        self.assets["runtime.zip"] = archive.getvalue()
        entries = tuple((name, "https://example.invalid/" + name, len(data),
                         hashlib.sha256(data).hexdigest(), None) for name, data in self.assets.items())
        runtime = dict(probe.RUNTIME, archive_bytes=len(self.assets["runtime.zip"]),
                       archive_sha256=hashlib.sha256(self.assets["runtime.zip"]).hexdigest())
        reference = legacy.rttm([("MEE071", 0, 15610), ("FEO070", 2500, 2890), ("MEE073", 2860, 3120),
            ("FEO072", 26750, 27110), ("FEO070", 28030, 30000), ("FEO072", 28370, 28740)],
            "ami_en2002d_2132_5")
        for target, name, value in ((probe, "RUNTIME", runtime), (probe, "ASSETS", entries),
                (subject, "DLL_SHA256", hashlib.sha256(dll).hexdigest()),
                (subject, "PCM_SHA256", hashlib.sha256(legacy.wav_bytes(30)).hexdigest()),
                (subject, "REFERENCE_SHA256", hashlib.sha256(reference).hexdigest()),
                (subject, "MODEL_CARD_SHA256", hashlib.sha256(self.assets["licenses/model-card.md"]).hexdigest())):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def prepare(self):
        return subject.prepare(self.work, self.evidence, self.source)

    def test_prepare_downloads_once_and_copies_exactly_two_independent_first_crops(self):
        with mock.patch.object(probe, "run_process") as native:
            prepared = self.prepare()
        native.assert_not_called()
        self.assertEqual(self.download.call_count, len(self.assets))
        self.assertEqual(prepared["native_case_count"], 2)
        plan = subject.admitted_plan(self.work, prepared["manifest_sha256"], self.source)
        self.assertEqual([(r["name"], r["profile"]) for r in plan["cases"]], list(subject.CASES))
        self.assertEqual(set(p.name for p in self.work.iterdir()), {"seed", "first-default", "first-model-card", subject.PLAN_NAME})
        identities, inventories = [], []
        for row in plan["cases"]:
            target = self.work / row["name"]
            meta = subject.admitted_pack(target, row["manifest_sha256"], self.source)
            inventories.append(meta["files"])
            info = (target / "pack" / probe.MODEL_FILE).stat()
            identities.append((info.st_dev, info.st_ino))
            self.assertEqual(info.st_nlink, 1)
            retained = (self.evidence / row["name"] / "reference.rttm").read_bytes()
            self.assertEqual(hashlib.sha256(retained).hexdigest(), subject.REFERENCE_SHA256)
            self.assertIn(b"26.750 0.360 <NA> <NA> FEO072", retained)
            self.assertIn(b"28.370 0.370 <NA> <NA> FEO072", retained)
        self.assertEqual(len(set(identities)), 2)
        self.assertEqual(inventories[0], inventories[1])

    def test_plan_refuses_changed_case_count_crop_threshold_geometry_and_original_control(self):
        prepared = self.prepare()
        path = self.work / subject.PLAN_NAME
        original = json.loads(path.read_text())
        changes = (lambda p: p.update(fixture="baseline"),
                   lambda p: p["segmentation_defaults"].update(onset=.5),
                   lambda p: p["cases"].append(dict(p["cases"][0])),
                   lambda p: p["cases"].reverse(),
                   lambda p: p["cases"][1]["geometry"].update(chunk=264),
                   lambda p: p["cases"][0].update(cli_control_sha256="0" * 64))
        for change in changes:
            plan = json.loads(json.dumps(original))
            change(plan)
            path.write_text(json.dumps(plan))
            with mock.patch.object(subject, "qualify") as native, self.assertRaises(ValueError):
                subject.qualify_comparison(self.work, self.evidence, probe._digest(path), self.source, "rule")
            native.assert_not_called()
        path.write_text(json.dumps(original))
        with self.assertRaisesRegex(ValueError, "digest differs"):
            subject.admitted_plan(self.work, "0" * 64, self.source)

    def test_changed_dll_cannot_be_relabelled_in_a_rehashed_manifest(self):
        prepared = self.prepare()
        plan = subject.admitted_plan(self.work, prepared["manifest_sha256"], self.source)
        target = self.work / plan["cases"][0]["name"]
        dll = target / "pack" / subject.DLL_RELATIVE
        data = dll.read_bytes()
        dll.write_bytes(b"X" + data[1:])
        manifest_path = target / "pack-manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["files"] = probe.inventory(target / "pack")
        manifest_path.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "originally admitted binary"):
            subject.admitted_pack(target, probe._digest(manifest_path), self.source)

    def test_two_serial_cases_preserve_first_failure_and_try_second_without_quality_pass(self):
        prepared = self.prepare()
        failure = ValueError("first original CLI differs")
        okay = dict(status="PASS", cli_equivalence="BYTE_EXACT", raw_sha256="c" * 64)
        with mock.patch.object(subject, "qualify", side_effect=[failure, okay]) as native, \
                self.assertRaises(ValueError) as caught:
            subject.qualify_comparison(self.work, self.evidence, prepared["manifest_sha256"], self.source, "rule")
        self.assertIs(caught.exception, failure)
        self.assertEqual([c.args[4] for c in native.call_args_list], ["default", "model-card-offline"])
        report = json.loads((self.evidence / "comparison.json").read_text())
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual([c["status"] for c in report["cases"]], ["FAIL", "PASS"])
        self.assertEqual(report["acceptance"], "NOT_CERTIFIED")

    def test_stop_aborts_comparison_without_starting_another_model(self):
        prepared = self.prepare()
        stop = KeyboardInterrupt("retained stop")
        with mock.patch.object(subject, "qualify", side_effect=stop) as native, \
                self.assertRaises(KeyboardInterrupt) as caught:
            subject.qualify_comparison(self.work, self.evidence, prepared["manifest_sha256"], self.source, "rule")
        self.assertIs(caught.exception, stop)
        self.assertEqual(native.call_count, 1)
        self.assertEqual(json.loads((self.evidence / "comparison.json").read_text())["status"], "FAIL")

    def test_workflow_is_one_exact_push_two_cases_actual_python_firewall_and_always_artifact(self):
        root = Path(__file__).resolve().parents[4]
        workflow = (root / ".github/workflows/res07-native-diarization.yml").read_text()
        triggers = workflow.split("permissions:", 1)[0]
        branch = "res07/fourth-speaker-probabilities-20261206-5df"
        self.assertIn("branches: ['" + branch + "']", triggers)
        for event in ("workflow_dispatch:", "workflow_call:", "pull_request:", "workflow_run:"):
            self.assertNotIn(event, triggers)
        self.assertIn("if: github.event_name == 'push' && github.ref == 'refs/heads/" + branch + "'", workflow)
        self.assertNotIn("matrix:", workflow)
        self.assertIn("if ($actual -ne $env:RES07_SOURCE_SHA)", workflow)
        self.assertIn("if ($prepared.native_case_count -ne 2)", workflow)
        self.assertIn("-Program $env:RES07_PYTHON_EXE", workflow)
        self.assertIn("& $env:RES07_PYTHON_EXE -B", workflow)
        self.assertEqual(workflow.count("native_probability_probe.py qualify-comparison"), 1)
        self.assertIn("finally {\n            if ($created) { Remove-NetFirewallRule", workflow)
        self.assertEqual(workflow.count("uses: actions/upload-artifact@"), 1)
        self.assertIn("if: always()", workflow)
        self.assertNotIn("pip install", workflow)


if __name__ == "__main__":
    unittest.main()
