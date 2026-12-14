"""Finite acceptance-oracle refusals; generated PCM is source evidence only."""
from array import array
from hashlib import sha256
import importlib.util
import inspect
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "scripts")]
import qualify_res04_native_input as qualification


def write(path, samples, channels=1):
    raw = array("h", samples)
    if sys.byteorder != "little":
        raw.byteswap()
    with wave.open(str(path), "wb") as writer:
        writer.setparams((channels, 2, qualification.RATE, len(raw) // channels, "NONE", "PCM"))
        writer.writeframes(raw.tobytes())
    return raw.tobytes()


class NativeInputContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tone = qualification.helper("windows_nvda_player_smoke")

    def test_worker_failure_retains_only_bounded_fixed_observations(self):
        from carr_library.audio.capture_process import AudioWorkerExit, run_process
        from carr_library.audio.capture_types import AudioBudget
        private = b"private-test-marker-4e8d\n"
        payload = b"Could not run graph\nInput/output error\n" + private
        with self.assertRaises(AudioWorkerExit) as caught:
            run_process([str(Path(sys.executable).resolve()), "-c",
                         "import sys; sys.stderr.buffer.write(" + repr(payload) + "); sys.exit(5)"],
                        budget=AudioBudget(timeout=5, max_log_bytes=65536))
        result = qualification.observed_worker_failure(caught.exception)
        self.assertEqual(result["native_returncode"], 5)
        self.assertEqual(result["stderr_bytes"], len(payload))
        self.assertEqual(result["stderr_sha256"], sha256(payload).hexdigest())
        self.assertEqual(result["observed_markers"], ["graph_run", "io_error"])
        self.assertNotIn(private.decode().strip(), json.dumps(result))
        self.assertNotIn(private.decode().strip(), str(caught.exception))

    def test_directshow_stage_messages_are_distinguished_without_payload(self):
        from carr_library.audio.capture_process import _diagnostic_exit_receipt
        cases = (
            (b"Unable to BindToObject for", "moniker_bind"),
            (b"Could not query pin id", "pin_query"),
            (b"Could not set audio options", "pin_options"),
            (b"Could not find output pin from audio capture device", "pin_missing"),
            (b"Could not RenderStream to connect pins", "pin_connect"),
            (b"Could not add device filter to graph", "device_filter_add"),
            (b"Could not add capture filter to graph", "capture_filter_add"),
            (b"Could not create capture graph", "capture_graph_create"),
            (b"Could not enumerate system devices", "device_enum"),
        )
        private = b"private-test-opaque-device-7b98"
        for message, marker in cases:
            with self.subTest(marker=marker):
                payload = b"[in#0 @ 0000000000000000] " + message + b" " + private + b"\nError opening input\n"
                receipt = _diagnostic_exit_receipt(payload)
                self.assertEqual(receipt["observed_markers"], [marker, "input_open"])
                self.assertEqual(receipt["stderr_bytes"], len(payload))
                self.assertEqual(receipt["stderr_sha256"], sha256(payload).hexdigest())
                self.assertEqual(set(receipt), {"stderr_bytes", "stderr_sha256", "observed_markers"})
                self.assertNotIn(private.decode(), json.dumps(receipt))

    def test_first_directshow_error_retains_cause_without_raw_output(self):
        from carr_library.audio.capture_process import AudioWorkerExit, _diagnostic_exit_receipt
        from carr_library.audio.recording import DirectShowStartError
        original = AudioWorkerExit(4294967291)
        original.diagnostic_exit_receipt = _diagnostic_exit_receipt(b"unclassified fixture failure")
        try:
            raise DirectShowStartError(original.returncode) from original
        except DirectShowStartError as exc:
            receipt = qualification.observed_worker_failure(exc)
        self.assertEqual(receipt["error_kind"], "DirectShowStartError")
        self.assertEqual(receipt["signed_returncode"], -5)
        self.assertEqual(receipt["observed_markers"], [])
        self.assertNotIn("unclassified fixture failure", json.dumps(receipt))
        self.assertIsNone(qualification.observed_worker_failure(ValueError("unrelated")))

    def test_selects_opaque_production_identity_bound_to_exact_owned_adapter(self):
        device = SimpleNamespace(backend="winmm", alternative="interface", name="irrelevant")
        rows = [dict(interface="interface", endpoint_id="opaque")]
        topology = [dict(endpoint_id="opaque", adapter_instance_id="owned", data_flow="eCapture", state=1)]
        self.assertIs(qualification.select_input([device], rows, topology, "owned")[0], device)
        for change in (dict(adapter_instance_id="other"), dict(data_flow="eRender"), dict(state=0)):
            with self.subTest(change=change), self.assertRaises(AssertionError):
                qualification.select_input([device], rows, [{**topology[0], **change}], "owned")

    def test_rejects_name_match_without_exact_interface_and_endpoint(self):
        device = SimpleNamespace(backend="winmm", alternative="unowned", name="Same name")
        rows = [dict(interface="interface", endpoint_id="opaque")]
        topology = [dict(endpoint_id="opaque", adapter_instance_id="owned", data_flow="eCapture", state=1)]
        with self.assertRaises(AssertionError):
            qualification.select_input([device], rows, topology, "owned")

    def test_rejects_duplicate_endpoint_or_input_inventory(self):
        device = SimpleNamespace(backend="winmm", alternative="interface")
        rows = [dict(interface="interface", endpoint_id="opaque")]
        topology = [dict(endpoint_id="opaque", adapter_instance_id="owned", data_flow="eCapture", state=1)]
        for native, endpoints in ((rows * 2, topology), (rows, topology * 2)):
            with self.subTest(native=native), self.assertRaises(AssertionError):
                qualification.select_input([device], native, endpoints, "owned")

    def test_directshow_requires_exact_moniker_wavein_and_owned_topology(self):
        device = SimpleNamespace(backend="dshow", alternative="@device_moniker")
        rows = [dict(index=2, interface="interface", endpoint_id="opaque")]
        topology = [dict(endpoint_id="opaque", adapter_instance_id="owned", data_flow="eCapture", state=1)]
        moniker = dict(moniker="@device:moniker", alternative="@device_moniker", wave_in_id=2)
        self.assertIs(qualification.select_input([device], rows, topology, "owned", [moniker])[0], device)
        for entries in ([], [moniker, moniker], [{**moniker, "wave_in_id": 1}],
                        [{**moniker, "alternative": "other"}]):
            with self.subTest(entries=entries), self.assertRaises(AssertionError):
                qualification.select_input([device], rows, topology, "owned", entries)

    def test_virtual_output_is_playing_before_each_capture_open(self):
        source = inspect.getsource(qualification.exercise_capture)
        play = "player.play(stimulus, device_id=output_id)"
        wait = 'player_wait(player, "playing")'
        def positions(needle):
            result, start = [], 0
            while True:
                index = source.find(needle, start)
                if index < 0:
                    return result
                result.append(index)
                start = index + len(needle)
        plays, waits = positions(play), positions(wait)
        self.assertEqual((len(plays), len(waits)), (3, 3))
        first_capture = source.index("first = CaptureWorker")
        resume = source.index("first.pause.clear()")
        second_capture = source.index("second = CaptureWorker")
        self.assertLess(plays[0], waits[0])
        self.assertLess(waits[0], first_capture)
        self.assertLess(plays[1], waits[1])
        self.assertLess(waits[1], resume)
        self.assertLess(plays[2], waits[2])
        self.assertLess(waits[2], second_capture)

    def test_complete_ordered_six_tone_cycles_use_unchanged_scorer(self):
        samples = self.tone.synthetic_samples(cycles=3)
        proof = qualification.tone_proof(samples.tobytes(), self.tone)
        self.assertEqual([row["tone"] for row in proof["matched_groups"]], list(range(6)) * 2)
        self.assertEqual((proof["speed"], proof["minimum_windows"], proof["minimum_tone_ratio"],
                          proof["maximum_other_tone_ratio"], proof["slot_tolerance_seconds"]),
                         (1.0, 4, .75, .12, .10))

    def test_silence_one_cycle_and_wrong_order_do_not_qualify(self):
        samples = (array("h", [0] * 24000), self.tone.synthetic_samples(cycles=1),
                   self.tone.synthetic_samples(cycles=3, frequencies=tuple(reversed(self.tone.FREQUENCIES))))
        for signal in samples:
            with self.subTest(length=len(signal)), self.assertRaises(AssertionError):
                qualification.tone_proof(signal.tobytes(), self.tone)

    def test_independent_pcm_rejects_truncation_trailing_bytes_and_wrong_channels(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.wav"
            write(path, [1] * 24000)
            original = path.read_bytes()
            for corrupted in (original[:-2], original + b"xx"):
                path.write_bytes(corrupted)
                with self.assertRaises(AssertionError):
                    qualification.pcm(path)

    def test_recorded_segments_require_exact_join_and_each_tone_cycle(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "take.wav"
            signal = self.tone.synthetic_samples(cycles=3)
            data = write(path, signal + signal)
            frames = len(signal)
            receipt = dict(audio=dict(sha256=qualification.digest(path), frames=2 * frames), segments=[
                dict(start_frame=0, frames=frames, ended_by="paused", pcm_sha256=sha256(data[:frames * 2]).hexdigest()),
                dict(start_frame=frames, frames=frames, ended_by="stopped", pcm_sha256=sha256(data[frames * 2:]).hexdigest())])
            self.assertTrue(qualification.retained_segments(path, receipt, self.tone)["exact_joined_pcm"])
            receipt["segments"][1]["start_frame"] += 1
            with self.assertRaises(AssertionError):
                qualification.retained_segments(path, receipt, self.tone)

    def test_segment_hash_and_silence_cannot_inherit_other_segment_proof(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "take.wav"
            signal = self.tone.synthetic_samples(cycles=3)
            silent = array("h", [0] * len(signal))
            data = write(path, signal + silent)
            frames = len(signal)
            receipt = dict(audio=dict(sha256=qualification.digest(path), frames=2 * frames), segments=[
                dict(start_frame=0, frames=frames, ended_by="paused", pcm_sha256=sha256(data[:frames * 2]).hexdigest()),
                dict(start_frame=frames, frames=frames, ended_by="stopped", pcm_sha256=sha256(data[frames * 2:]).hexdigest())])
            with self.assertRaises(AssertionError):
                qualification.retained_segments(path, receipt, self.tone)
            receipt["segments"][0]["pcm_sha256"] = "0" * 64
            with self.assertRaises(AssertionError):
                qualification.retained_segments(path, receipt, self.tone)

    def test_mix_requires_every_sample_of_both_stems_and_inactive_limiter(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            a, b, master = (root / name for name in ("a.wav", "b.wav", "master.wav"))
            write(a, [1000, -1000] * 100, channels=2)
            write(b, [2000, -2000] * 100, channels=2)
            gain = 10 ** (-3 / 20)
            write(master, [round(3000 * gain), -round(3000 * gain)] * 100, channels=2)
            self.assertEqual(qualification.verify_mix(master, [a, b])["all_samples_compared"], 200)
            write(master, [round(1000 * gain), -round(1000 * gain)] * 100, channels=2)
            with self.assertRaises(AssertionError):
                qualification.verify_mix(master, [a, b])
            write(b, [0] * 200, channels=2)
            with self.assertRaises(AssertionError):
                qualification.verify_mix(master, [a, b])

    def test_normal_clip_edit_ffmpeg_two_stem_master_mp3_and_reopen(self):
        from carr_library.audio.runtime import resolve_ffmpeg
        from carr_library.operations import ResourceBroker
        ffmpeg = resolve_ffmpeg()
        self.assertIsNotNone(ffmpeg, "Source qualification requires an actual explicit/installed FFmpeg.")
        with TemporaryDirectory() as folder:
            root = Path(folder)
            take = root / "take.wav"
            write(take, self.tone.synthetic_samples(cycles=6))
            library, project = root / "library", root / "production"
            library.mkdir()
            project.mkdir()
            edit, mix, master = qualification.edit_and_export(dict(path=str(take)), project,
                ffmpeg, ResourceBroker.for_app(library))
            self.assertEqual((edit["status"], mix["status"]), ("PASS", "PASS"))
            self.assertEqual(qualification.pcm(master)[0]["frames"], 9 * qualification.RATE)


def main():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(NativeInputContractTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    summary = dict(status="PASS" if result.wasSuccessful() and not result.skipped else "FAIL",
                   tests=result.testsRun, failures=len(result.failures), errors=len(result.errors),
                   skipped=len(result.skipped), actual_windows_capture="NOT_RUN")
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary), flush=True)
    return 0 if summary["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
