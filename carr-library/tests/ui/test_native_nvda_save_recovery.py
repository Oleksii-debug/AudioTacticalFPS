"""Portable refusal tests for the owned crash lease and evidence verifier.

No native desktop, synthesis, rendering, model inference, or crash acceptance is
claimed by these synthetic unit records. Actual acceptance is the Windows job.
"""
from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest


PATH = Path(__file__).with_name("native_nvda_save_recovery.py")
SPEC = importlib.util.spec_from_file_location("portable_owned_save_recovery", PATH)
PROBE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROBE)


class OwnedCrashLeaseTests(unittest.TestCase):
    def test_only_exact_live_owned_process_and_window_is_admitted(self):
        report = dict(status="READY_TO_CRASH", phase="save", challenge="owned-nonce",
            source_commit="a" * 40, ui_language="uk", product_pid=101, application_window=202,
            application_main_loop="LIVE", normal_application_shutdown=False)
        process = SimpleNamespace(pid=101, poll=lambda: None)
        native = SimpleNamespace(IsWindow=lambda hwnd: hwnd == 202)
        support = SimpleNamespace(window_pid=lambda native, hwnd: 101 if hwnd == 202 else 303)
        PROBE.owned_ready(report, process, "owned-nonce", "a" * 40, "uk", native, support)
        for field, value in (("status", "PASS"), ("phase", "restore"), ("challenge", "old-run"),
                             ("source_commit", "b" * 40), ("ui_language", "en"), ("product_pid", 303),
                             ("application_window", 304), ("application_main_loop", "CLOSED"),
                             ("normal_application_shutdown", True)):
            with self.subTest(field=field), self.assertRaises(AssertionError):
                PROBE.owned_ready(dict(report, **{field: value}), process, "owned-nonce", "a" * 40,
                                  "uk", native, support)
        with self.assertRaises(AssertionError):
            PROBE.owned_ready(report, SimpleNamespace(pid=101, poll=lambda: 0), "owned-nonce",
                              "a" * 40, "uk", native, support)
        with self.assertRaises(AssertionError):
            PROBE.owned_ready(report, process, "owned-nonce", "a" * 40, "uk", native,
                              SimpleNamespace(window_pid=lambda native, hwnd: 303))

    def test_flushed_ready_record_is_complete_and_previous_is_not_partially_replaced(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "ready.json"
            PROBE.write_json(path, {"status": "READY_TO_CRASH", "sequence": 1})
            self.assertEqual(json.loads(path.read_text()), {"status": "READY_TO_CRASH", "sequence": 1})
            path.with_suffix(".json.writing").write_text("unfinished previous writer")
            with self.assertRaises(FileExistsError):
                PROBE.write_json(path, {"status": "PASS", "sequence": 2})
            self.assertEqual(json.loads(path.read_text())["sequence"], 1)


class SavedObservationTests(unittest.TestCase):
    def fixture(self, root):
        (root / "profile/scratchpad/globalPlugins").mkdir(parents=True)
        observer = PROBE.CHECKOUT / "tests/ui/nvda_capture_plugin.py"
        (root / "profile/scratchpad/globalPlugins/resonanceAcceptance.py").write_bytes(observer.read_bytes())
        wave = root / "native-output.wav"
        wave.write_bytes(b"UNIT-TEST-ONLY-NOT-NATIVE-PCM")
        endpoint = {"endpoint_id": "unit-endpoint", "adapter_instance_id": "unit-owned-device"}
        ready = dict(sequence=2, kind="ready", pid=404, synth="espeak", configured_output_device="unit-endpoint")
        rows = [dict(sequence=1, kind="observer_loaded", pid=404), ready,
                dict(sequence=3, kind="synth_speech", pid=404, synth="espeak",
                     text=PROBE.FINAL_NOTE, focus={"process_id": 101}),
                dict(sequence=4, kind="observer_stopped", pid=404, synth="espeak",
                     configured_output_device="unit-endpoint")]
        transcript = root / "profile/resonance-speech.jsonl"
        transcript.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        names = ("bootstrap", "carr_library.application", "carr_library.ui.desktop_app", "carr_library.library_backup")
        modules = {}
        for name in names:
            parts = name.split(".")
            source = (PROBE.CHECKOUT if parts[0] == "bootstrap" else PROBE.CHECKOUT / "src").joinpath(*parts)
            source = source / "__init__.py" if source.is_dir() else source.with_suffix(".py")
            modules[name] = sha256(source.read_bytes()).hexdigest()
        helpers = {name: sha256((PROBE.CHECKOUT / "scripts" / name).read_bytes()).hexdigest()
                   for name in ("nvda_render_capture.py", "windows_render_endpoints.py", "windows_wasapi_capture.py")}
        report = dict(source_commit="a" * 40, ui_language="uk", failures=[], mode="source",
            application_installed=False, source_uninstalled_required=True,
            probe_sha256=sha256(PATH.read_bytes()).hexdigest(), product_module_sha256=modules,
            research_helper_sha256=sha256((PROBE.CHECKOUT / "tests/ui/native_nvda_research_smoke.py").read_bytes()).hexdigest(),
            owned_support_sha256=sha256((PROBE.CHECKOUT / "scripts/windows_nvda_reader_smoke.py").read_bytes()).hexdigest(),
            observer_sha256=sha256(observer.read_bytes()).hexdigest(),
            nvda_shutdown=dict(status="PASS", exit_code=0, forced_termination=False, owned_pid=404),
            nvda=ready, transcript_sha256=sha256(transcript.read_bytes()).hexdigest(), product_pid=101,
            speech_assertions=[dict(name="saved note", required_text=[PROBE.FINAL_NOTE], sequences=[3],
                                    actual_text=[PROBE.FINAL_NOTE])],
            owned_source_runtime=dict(render_capture=dict(schema=1, backend="wasapi-loopback", endpoint=endpoint),
                                      audio_endpoint={"device_ids": ["unit-owned-device"]}),
            selected_render_endpoint=endpoint, physical_keyboard="NOT_RUN", manual_listening="NOT_RUN",
            loopback_render_audio=dict(status="PASS", backend="wasapi-loopback", actual_native="WASAPI_CAPTURED",
                binding_status="PASS", selected_endpoint=endpoint, binding_before=endpoint, binding_after=endpoint,
                endpoint_id="unit-endpoint", cleanup="OWNED_RESOURCES_CLOSED", ended_by="owner_stop",
                capture_error=None, capture_errors=[], signal_packets=10, nonzero_samples=10,
                packet_count=10, packets=[{}] * 10, source_helper_sha256=helpers,
                wav_bytes=wave.stat().st_size, wav_sha256=sha256(wave.read_bytes()).hexdigest(),
                physical_hearing="NOT_RUN", speaker_or_process_identity="NOT_ESTABLISHED"))
        return report, rows, transcript, wave

    def test_wrong_speech_process_or_changed_words_cannot_qualify(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            report, rows, transcript, _ = self.fixture(root)
            PROBE.check_observation(report, root, "a" * 40, "uk")
            for change in ("foreign_process", "unspoken_text", "incomplete_shutdown"):
                edited = deepcopy(rows)
                if change == "foreign_process":
                    edited[2]["focus"]["process_id"] = 999
                elif change == "unspoken_text":
                    edited[2]["text"] = "Different actual utterance."
                else:
                    edited.pop()
                transcript.write_text("".join(json.dumps(row) + "\n" for row in edited), encoding="utf-8")
                changed = dict(report, transcript_sha256=sha256(transcript.read_bytes()).hexdigest())
                with self.subTest(change=change), self.assertRaises(AssertionError):
                    PROBE.check_observation(changed, root, "a" * 40, "uk")

    def test_changed_pcm_or_unbound_capture_cannot_qualify(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            report, _, _, wave = self.fixture(root)
            PROBE.check_observation(report, root, "a" * 40, "uk")
            for field, value in (("binding_after", {}), ("signal_packets", 0),
                                 ("ended_by", "deadline"), ("source_helper_sha256", {})):
                changed = deepcopy(report)
                changed["loopback_render_audio"][field] = value
                with self.subTest(field=field), self.assertRaises(AssertionError):
                    PROBE.check_observation(changed, root, "a" * 40, "uk")
            wave.write_bytes(b"modified")
            with self.assertRaises(AssertionError):
                PROBE.check_observation(report, root, "a" * 40, "uk")


if __name__ == "__main__":
    unittest.main()
