"""Owned endpoint/profile/capture contracts; actual Windows and NVDA NOT_RUN.

The fixtures stop at native topology, audio capture and child-process boundaries.
They do not replace a synthesizer, render sound, install a driver or qualify a
native result. Tests exercise the shipped adapter and both real profile writers.
"""
from copy import deepcopy
from hashlib import sha256
import importlib.util
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import wave


ROOT = Path(__file__).resolve().parents[2]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


binding = load("nvda_binding_contract", "scripts/nvda_render_capture.py")
reader = load("nvda_binding_reader", "scripts/windows_nvda_reader_smoke.py")
research = load("nvda_binding_research", "tests/ui/native_nvda_research_smoke.py")
endpoints = load("nvda_binding_endpoints", "scripts/windows_render_endpoints.py")
pins = load("nvda_binding_pin_fixtures", "tests/ui/test_nvda_acceptance_evidence.py")
ENDPOINT = {"endpoint_id": "{0.0.0.00000000}.{12345678-1234-1234-1234-123456789abc}",
            "adapter_device_id": r"\\?\ROOT#MEDIA#0000#{synthetic-adapter}",
            "adapter_instance_id": r"ROOT\MEDIA\0000", "state": 1,
            "data_flow": "eRender", "connector_count": 1}


def selected_receipt():
    receipt = pins.RuntimePinTests().receipt()
    receipt["render_capture"] = dict(schema=1, backend="wasapi-loopback", endpoint=dict(ENDPOINT))
    return receipt


class ReceiptBindingTests(unittest.TestCase):
    def test_only_absent_selection_retains_existing_scream_capture(self):
        receipt = pins.RuntimePinTests().receipt()
        reader.validate_runtime_receipt(receipt)
        with patch.object(binding, "_load_script") as native:
            self.assertIsNone(binding.receipt_endpoint(receipt))
            self.assertIsInstance(reader.create_render_capture(receipt, Path("unused.wav")),
                                  reader.LoopbackPcmCapture)
        native.assert_not_called()

    def test_selection_is_exact_and_detached_from_later_receipt_edits(self):
        receipt = selected_receipt()
        reader.validate_runtime_receipt(receipt)
        observed = binding.receipt_endpoint(receipt)
        receipt["render_capture"]["endpoint"]["endpoint_id"] = "other"
        self.assertEqual(observed, ENDPOINT)

    def test_explicit_speakers_receipt_retains_exact_seventh_field_and_detaches(self):
        receipt = selected_receipt()
        receipt["render_capture"]["endpoint"]["form_factor"] = 1
        reader.validate_runtime_receipt(receipt)
        observed = binding.receipt_endpoint(receipt)
        self.assertEqual(observed, {**ENDPOINT, "form_factor": 1})
        receipt["render_capture"]["endpoint"]["form_factor"] = 2
        receipt["render_capture"]["endpoint"]["endpoint_id"] = "other"
        self.assertEqual(observed, {**ENDPOINT, "form_factor": 1})

    def test_explicit_receipt_rejects_non_speakers_untyped_or_extra_selection_metadata(self):
        for factor in (None, True, False, 0, 2, 10, 11, -1, 1.0, "1", [], {}):
            receipt = selected_receipt()
            receipt["render_capture"]["endpoint"]["form_factor"] = factor
            with self.subTest(form_factor=factor), self.assertRaises(AssertionError):
                binding.receipt_endpoint(receipt)
        for extra in ("friendly_name", "requested_form_factor"):
            receipt = selected_receipt()
            receipt["render_capture"]["endpoint"].update(form_factor=1, **{extra: "Speakers"})
            with self.subTest(extra=extra), self.assertRaises(AssertionError):
                binding.receipt_endpoint(receipt)

    def test_speakers_metadata_never_replaces_any_required_topology_field(self):
        for field in ENDPOINT:
            receipt = selected_receipt()
            row = receipt["render_capture"]["endpoint"]
            row["form_factor"] = 1
            del row[field]
            with self.subTest(missing=field), self.assertRaises(AssertionError):
                binding.receipt_endpoint(receipt)

    def test_present_partial_unknown_or_untyped_selection_cannot_fall_back(self):
        for value in (None, False, {}, "wasapi", {"backend": "wasapi-loopback"},
                      {**selected_receipt()["render_capture"], "schema": True},
                      {**selected_receipt()["render_capture"], "backend": "default"},
                      {**selected_receipt()["render_capture"], "extra": "ignored"}):
            receipt = selected_receipt()
            receipt["render_capture"] = value
            with self.subTest(value=value), self.assertRaises(AssertionError):
                reader.create_render_capture(receipt, Path("unused.wav"))

    def test_topology_and_owned_adapter_are_literal_not_friendly_names_or_aliases(self):
        for key, value in (("endpoint_id", "default"), ("endpoint_id", ""),
                           ("state", True), ("state", 2), ("data_flow", "eCapture"),
                           ("connector_count", True), ("connector_count", 2),
                           ("adapter_instance_id", r"root\media\0000"),
                           ("adapter_instance_id", r"ROOT\MEDIA\00000")):
            receipt = selected_receipt()
            receipt["render_capture"]["endpoint"][key] = value
            with self.subTest(field=key, value=value), self.assertRaises(AssertionError):
                binding.receipt_endpoint(receipt)

    def test_render_selection_never_relaxes_existing_driver_signature_or_runtime_pins(self):
        for change in ("signature", "driver_bytes", "nvda_pin"):
            receipt = selected_receipt()
            if change == "signature":
                receipt["audio_endpoint"]["signatures"][0]["status"] = "NotSigned"
            elif change == "driver_bytes":
                receipt["audio_endpoint"]["files"][0]["sha256"] = "0" * 64
            else:
                receipt["download_sha256"] = "0" * 64
            with self.subTest(change=change), self.assertRaises(AssertionError):
                reader.validate_runtime_receipt(receipt)


class ProfileBindingTests(unittest.TestCase):
    def test_literal_configobj_strings_retain_backslashes_comments_and_punctuation(self):
        values = {
            r"endpoint\id,# [] & literal": '[audio]\noutputDevice = "endpoint\\id,# [] & literal"\n',
            'endpoint"quoted': "[audio]\noutputDevice = 'endpoint\"quoted'\n",
            "endpoint'\"quoted": '[audio]\noutputDevice = """endpoint\'"quoted"""\n',
            "ordinary % and %% remain literal": '[audio]\noutputDevice = "ordinary % and %% remain literal"\n',
            "endpoint%20id %(incomplete) %(other)t": '[audio]\noutputDevice = "endpoint%20id %(incomplete) %(other)t"\n',
        }
        for value, expected in values.items():
            with self.subTest(value=value):
                self.assertEqual(binding.profile_audio_section(value), expected)
        self.assertEqual(binding.profile_audio_section(None), "")

    def test_unsafe_profile_scalars_fail_before_any_native_launch(self):
        for value in ("default", "", None, True, "device\n[audio]", "device\rroute", "device\x00id",
                      "device\x85route", "device\u2028route", "device\u2029route", "x" * 1025):
            if value is None:
                continue  # None is the explicit absence of WASAPI selection.
            with self.subTest(value=value), self.assertRaises((AssertionError, UnicodeError)):
                binding.profile_audio_section(value)

        # Exact tokens recognized by NVDA's pinned ConfigObj interpolation
        # engine must fail in both actual profile writers before owned launch.
        values = ("literal %(missing)s endpoint", "%(outputDevice)s",
                  "unicode %(пристрій)s output", "%()s", "prefix %%((nested)s suffix")
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            portable = root / "portable"
            portable.mkdir()
            (portable / "nvda.exe").write_bytes(b"unexecuted profile fixture")
            with patch.object(research.subprocess, "run", return_value=SimpleNamespace(returncode=1)), \
                 patch('carr_library.audio.capture_process.start_owned_process') as launch:
                for index, value in enumerate(values):
                    with self.subTest(value=value):
                        with self.assertRaisesRegex(AssertionError, "ConfigObj interpolation token"):
                            binding.profile_audio_section(value)
                        private = root / ("reader-" + str(index))
                        with self.assertRaisesRegex(AssertionError, "ConfigObj interpolation token"):
                            reader.isolated_profile(private, private / "events.jsonl", output_device=value)
                        self.assertFalse((private / "nvda-profile/nvda.ini").exists())
                        profile = root / ("research-" + str(index))
                        with self.assertRaisesRegex(AssertionError, "ConfigObj interpolation token"):
                            research.start_nvda(portable, profile, root / "nvda.log", "espeak",
                                                output_device=value)
                        self.assertFalse((profile / "nvda.ini").exists())
                launch.assert_not_called()

    def test_reader_profile_contains_exact_device_without_modifying_existing_location(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            profile, plugin, environment = reader.isolated_profile(
                root, root / "events.jsonl", output_device=ENDPOINT["endpoint_id"])
            content = (profile / "nvda.ini").read_text(encoding="utf-8")
            self.assertIn('[audio]\noutputDevice = "' + ENDPOINT["endpoint_id"] + '"\n', content)
            self.assertEqual(content.count("[audio]"), 1)
            self.assertIn("synth = espeak", content)
            self.assertTrue(plugin.is_file())
            self.assertEqual(environment["RESONANCE_NVDA_TARGET_PID"], str(os.getpid()))
            before = (profile / "nvda.ini").read_bytes()
            with self.assertRaises(FileExistsError):
                reader.isolated_profile(root, root / "events.jsonl", output_device="another")
            self.assertEqual((profile / "nvda.ini").read_bytes(), before)

    def test_research_profile_uses_same_literal_setting_before_process_creation(self):
        class LaunchBlocked(RuntimeError):
            pass

        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            portable = root / "portable"
            portable.mkdir()
            (portable / "nvda.exe").write_bytes(b"unexecuted profile fixture")
            with patch.object(research.subprocess, "run", return_value=SimpleNamespace(returncode=1)), \
                 patch('carr_library.audio.capture_process.start_owned_process', side_effect=LaunchBlocked):
                with self.assertRaises(LaunchBlocked):
                    research.start_nvda(portable, root / "profile", root / "nvda.log", "espeak",
                                        output_device=ENDPOINT["endpoint_id"])
            content = (root / "profile/nvda.ini").read_text(encoding="utf-8")
            self.assertIn('[audio]\noutputDevice = "' + ENDPOINT["endpoint_id"] + '"\n', content)
            self.assertIn("synth = espeak", content)
            self.assertIn("askToExit = False", content)

    def test_actual_ready_observation_must_report_the_exact_configured_device(self):
        profile, observer = Path("profile"), Path("profile/plugin.py")
        row = dict(kind="ready", nvda_pid=91, target_pid=17, version=reader.VERSION,
                   synthesizer="espeak", config_path=str(profile), observer_path=str(observer),
                   configured_output_device=ENDPOINT["endpoint_id"])
        kwargs = dict(pid=91, target_pid=17, profile=profile, observer=observer,
                      output_device=ENDPOINT["endpoint_id"])
        reader.validate_ready(row, **kwargs)
        for value in (None, "default", ENDPOINT["endpoint_id"].upper(), [ENDPOINT["endpoint_id"]]):
            with self.subTest(value=value), self.assertRaises(AssertionError):
                reader.validate_ready({**row, "configured_output_device": value}, **kwargs)


def synthetic_wave():
    stream = io.BytesIO()
    with wave.open(stream, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(b"\x00\x10" * 320)
    return stream.getvalue()


class CaptureBindingTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "synthetic-unrendered.wav"
        self.rows = Mock(side_effect=lambda: [dict(ENDPOINT)])
        self.calls = []
        self.exit_error = self.enter_error = None
        self.result_changes = {}
        case = self

        class CaptureBoundary:
            def __init__(self, endpoint, output, **limits):
                case.calls.append(("created", endpoint, output, limits))

            def __enter__(self):
                case.calls.append(("entered",))
                if case.enter_error:
                    raise case.enter_error
                data = synthetic_wave()
                case.path.write_bytes(data)
                case.result = dict(status="PASS", actual_native="WASAPI_CAPTURED",
                    cleanup="OWNED_RESOURCES_CLOSED", ended_by="owner_stop",
                    endpoint_id=ENDPOINT["endpoint_id"], signal_packets=10, nonzero_samples=320,
                    format=dict(kind="pcm", channels=1, sample_rate=16000, container_bits=16),
                    audio_bytes=640, wav_bytes=len(data), wav_sha256=sha256(data).hexdigest(),
                    packets=[dict(frames=32, nonzero_samples=32, payload_sha256=str(index))
                             for index in range(10)], **{})
                case.result.update(case.result_changes)
                return self

            def __exit__(self, kind, primary, tb):
                case.calls.append(("closed", primary))
                if case.exit_error:
                    raise case.exit_error

            def evidence(self):
                if not hasattr(case, "result"):
                    raise RuntimeError("native startup produced no complete result")
                return deepcopy(case.result)

        self.native = SimpleNamespace(__name__="capture_boundary", __file__=__file__,
                                      WasapiLoopbackCapture=CaptureBoundary)
        self.topology = SimpleNamespace(__name__="topology_boundary", __file__=__file__,
            observe_endpoints=lambda **options: self.observe(options),
            select_endpoint=endpoints.select_endpoint)
        self.loader = patch.object(binding, "_load_script", side_effect=lambda name:
            self.topology if name == "windows_render_endpoints" else self.native)
        self.loader.start()
        self.addCleanup(self.loader.stop)

    def observe(self, options):
        self.assertEqual(options, {"timeout": 10.0})
        return self.rows()

    def test_two_real_boundary_observations_surround_capture_and_complete_records_are_retained(self):
        capture = binding.OwnedWasapiCapture(dict(ENDPOINT), self.path)
        with capture:
            pass
        self.assertEqual(self.rows.call_count, 2)
        self.assertEqual(self.calls[0], ("created", ENDPOINT["endpoint_id"], self.path,
                                       {"seconds": 180.0, "max_bytes": 64 * 1024 * 1024}))
        evidence = capture.evidence()
        self.assertEqual(evidence["binding_before"], ENDPOINT)
        self.assertEqual(evidence["binding_after"], ENDPOINT)
        self.assertEqual(evidence["packets"], self.result["packets"])
        self.assertEqual(evidence["format"], self.result["format"])
        self.assertEqual(evidence["wav_sha256"], sha256(self.path.read_bytes()).hexdigest())
        self.assertEqual((evidence["packet_count"], evidence["nonzero_packets"]), (10, 10))
        self.assertEqual(evidence["physical_hearing"], "NOT_RUN")
        self.assertEqual(evidence["speaker_or_process_identity"], "NOT_ESTABLISHED")

    def test_explicit_speakers_selector_is_passed_to_both_observations_of_shared_adapter(self):
        speaker = {**ENDPOINT, "form_factor": 1}
        line = {**ENDPOINT, "endpoint_id": "opaque/line", "form_factor": 2}
        self.rows.side_effect = lambda: [dict(line), dict(speaker)]
        self.topology.select_endpoint = Mock(wraps=endpoints.select_endpoint)
        capture = binding.OwnedWasapiCapture(dict(speaker), self.path)
        with capture:
            pass
        self.assertEqual(self.rows.call_count, 2)
        self.assertEqual(self.topology.select_endpoint.call_count, 2)
        for call in self.topology.select_endpoint.call_args_list:
            self.assertEqual(call.args, ([line, speaker], ENDPOINT["adapter_instance_id"]))
            self.assertEqual(call.kwargs, {"form_factor": 1})
        self.assertEqual(self.calls[0][1], ENDPOINT["endpoint_id"])
        evidence = capture.evidence()
        self.assertEqual((evidence["status"], evidence["binding_status"]), ("PASS", "PASS"))
        self.assertEqual(evidence["selected_endpoint"], speaker)
        self.assertEqual(evidence["binding_before"], speaker)
        self.assertEqual(evidence["binding_after"], speaker)
        self.assertEqual(evidence["physical_hearing"], "NOT_RUN")
        self.assertEqual(evidence["speaker_or_process_identity"], "NOT_ESTABLISHED")

    def test_legacy_receipt_accepts_new_native_field_only_for_unambiguous_adapter(self):
        speaker = {**ENDPOINT, "form_factor": 1}
        self.rows.side_effect = lambda: [dict(speaker)]
        self.topology.select_endpoint = Mock(wraps=endpoints.select_endpoint)
        capture = binding.OwnedWasapiCapture(dict(ENDPOINT), self.path)
        with capture:
            pass
        self.assertEqual(self.rows.call_count, 2)
        for call in self.topology.select_endpoint.call_args_list:
            self.assertEqual(call.kwargs, {})
        self.assertEqual(capture.evidence()["binding_before"], ENDPOINT)
        self.assertEqual(capture.evidence()["binding_after"], ENDPOINT)
        self.calls.clear()
        self.path.unlink()
        self.rows.side_effect = lambda: [dict(speaker), {**speaker, "endpoint_id": "opaque/line", "form_factor": 2}]
        ambiguous = binding.OwnedWasapiCapture(dict(ENDPOINT), self.path)
        with self.assertRaisesRegex(endpoints.InventoryError, "found 2"):
            ambiguous.__enter__()
        self.assertFalse(self.calls)
        self.assertFalse(self.path.exists())
        self.assertEqual(ambiguous.evidence()["status"], "FAIL")

    def test_invalid_speakers_receipt_is_rejected_before_loading_native_helpers(self):
        for factor in (None, True, 2, 1.0, "1"):
            with self.subTest(form_factor=factor), patch.object(binding, "_load_script") as loader:
                with self.assertRaises(AssertionError):
                    binding.OwnedWasapiCapture({**ENDPOINT, "form_factor": factor}, self.path)
                loader.assert_not_called()
        self.assertFalse(self.calls)
        self.assertFalse(self.path.exists())

    def test_explicit_speakers_capture_refuses_changed_or_ambiguous_metadata_before_open(self):
        speaker = {**ENDPOINT, "form_factor": 1}
        line = {**speaker, "endpoint_id": "opaque/line", "form_factor": 2}
        invalid_rows = ([{**speaker, "form_factor": 2}, line],
                        [{**speaker, "form_factor": True}, line],
                        [dict(ENDPOINT), line],
                        [speaker, {**line, "form_factor": 1}],
                        [{**speaker, "adapter_device_id": "changed topology"}, line])
        for rows in invalid_rows:
            self.rows.side_effect = lambda rows=rows: deepcopy(rows)
            capture = binding.OwnedWasapiCapture(speaker, self.path)
            with self.subTest(rows=rows), self.assertRaises((AssertionError, endpoints.InventoryError)):
                capture.__enter__()
            self.assertFalse(self.calls)
            self.assertFalse(self.path.exists())
            self.assertEqual(capture.evidence()["status"], "FAIL")

    def test_form_factor_change_after_capture_retains_audio_and_fails_binding(self):
        speaker = {**ENDPOINT, "form_factor": 1}
        line = {**speaker, "endpoint_id": "opaque/line", "form_factor": 2}
        invalid_rows = ([{**speaker, "form_factor": 2}, line],
                        [{**speaker, "form_factor": True}, line],
                        [dict(ENDPOINT), line],
                        [speaker, {**line, "form_factor": 1}],
                        [{**speaker, "adapter_device_id": "changed topology"}, line])
        for rows in invalid_rows:
            self.rows.side_effect = [[dict(speaker), dict(line)], deepcopy(rows)]
            before = self.rows.call_count
            capture = binding.OwnedWasapiCapture(speaker, self.path)
            with self.subTest(rows=rows), self.assertRaises((AssertionError, endpoints.InventoryError)), capture:
                pass
            self.assertEqual(self.rows.call_count - before, 2)
            evidence = capture.evidence()
            self.assertEqual((evidence["status"], evidence["binding_status"]), ("FAIL", "FAIL"))
            self.assertEqual(evidence["binding_before"], speaker)
            self.assertIsNone(evidence["binding_after"])
            self.assertEqual(evidence["packets"], self.result["packets"])
            self.assertEqual(evidence["wav_sha256"], self.result["wav_sha256"])
            self.assertEqual(sha256(self.path.read_bytes()).hexdigest(), self.result["wav_sha256"])
            self.assertTrue(any(event[0] == "closed" for event in self.calls))

    def test_receipt_mutation_cannot_retarget_recorded_speakers_capture(self):
        speaker = {**ENDPOINT, "form_factor": 1}
        expected = dict(speaker)
        self.rows.side_effect = lambda: [dict(expected)]
        capture = binding.OwnedWasapiCapture(speaker, self.path)
        speaker.update(form_factor=2, endpoint_id="opaque/retargeted")
        with capture:
            pass
        self.assertEqual(capture.evidence()["selected_endpoint"], expected)
        self.assertEqual(capture.evidence()["binding_before"], expected)
        self.assertEqual(capture.evidence()["binding_after"], expected)
        self.assertEqual(self.calls[0][1], ENDPOINT["endpoint_id"])

    def test_changed_topology_before_capture_never_opens_audio_or_falls_back(self):
        self.rows.side_effect = lambda: [{**ENDPOINT, "adapter_device_id": "changed-native-node"}]
        capture = binding.OwnedWasapiCapture(dict(ENDPOINT), self.path)
        with self.assertRaisesRegex(AssertionError, "topology changed"):
            capture.__enter__()
        self.assertFalse(self.calls)
        self.assertFalse(self.path.exists())
        self.assertEqual(capture.evidence()["status"], "FAIL")

    def test_changed_topology_after_capture_fails_without_erasing_actual_audio_records(self):
        self.rows.side_effect = [[dict(ENDPOINT)], [{**ENDPOINT, "adapter_device_id": "other"}]]
        capture = binding.OwnedWasapiCapture(dict(ENDPOINT), self.path)
        with self.assertRaisesRegex(AssertionError, "topology changed"), capture:
            pass
        evidence = capture.evidence()
        self.assertEqual(evidence["status"], "FAIL")
        self.assertEqual(evidence["packets"], self.result["packets"])
        self.assertEqual(evidence["wav_sha256"], self.result["wav_sha256"])
        self.assertIsNone(evidence["binding_after"])

    def test_missing_endpoint_or_native_observer_error_never_selects_another_device(self):
        for failure in ([], RuntimeError("native observer failed")):
            self.rows.side_effect = failure if isinstance(failure, BaseException) else lambda: []
            capture = binding.OwnedWasapiCapture(dict(ENDPOINT), self.path)
            with self.subTest(failure=failure), self.assertRaises(Exception):
                capture.__enter__()
            self.assertFalse(self.calls)

    def test_native_startup_failure_stays_primary_after_close_and_post_observation_failure(self):
        first = self.enter_error = RuntimeError("first native startup failure")
        self.exit_error = RuntimeError("secondary close failure")
        self.rows.side_effect = [[dict(ENDPOINT)], RuntimeError("final observation failure")]
        capture = binding.OwnedWasapiCapture(dict(ENDPOINT), self.path)
        with self.assertRaises(RuntimeError) as raised:
            capture.__enter__()
        self.assertIs(raised.exception, first)
        self.assertEqual(self.rows.call_count, 2)
        self.assertIn("secondary close failure", " ".join(first.__notes__))
        self.assertIn("final observation failure", " ".join(first.__notes__))
        self.assertEqual(capture.evidence()["status"], "FAIL")

    def test_flow_error_survives_capture_cleanup_and_final_observation_errors(self):
        first = ValueError("first product flow failure")
        self.exit_error = RuntimeError("native stop failed")
        self.rows.side_effect = [[dict(ENDPOINT)], RuntimeError("topology read failed")]
        capture = binding.OwnedWasapiCapture(dict(ENDPOINT), self.path)
        with self.assertRaises(ValueError) as raised, capture:
            raise first
        self.assertIs(raised.exception, first)
        self.assertEqual(self.rows.call_count, 2)
        self.assertIn("native stop failed", " ".join(first.__notes__))
        self.assertIn("topology read failed", " ".join(first.__notes__))

    def test_capture_cleanup_error_remains_first_and_post_observation_still_runs(self):
        first = self.exit_error = RuntimeError("first native close failure")
        self.rows.side_effect = [[dict(ENDPOINT)], RuntimeError("secondary endpoint failure")]
        capture = binding.OwnedWasapiCapture(dict(ENDPOINT), self.path)
        with self.assertRaises(RuntimeError) as raised, capture:
            pass
        self.assertIs(raised.exception, first)
        self.assertEqual(self.rows.call_count, 2)
        self.assertIn("secondary endpoint failure", " ".join(first.__notes__))

    def test_silence_protocol_only_or_incomplete_native_results_do_not_qualify(self):
        for changes in ({"status": "CAPTURED"}, {"actual_native": "NOT_ASSERTED_BY_PROTOCOL_CORE"},
                        {"cleanup": "NOT_COMPLETE"}, {"ended_by": "duration"},
                        {"signal_packets": 0}, {"signal_packets": True}, {"nonzero_samples": 0},
                        {"endpoint_id": "another"}):
            self.result_changes = changes
            capture = binding.OwnedWasapiCapture(dict(ENDPOINT), self.path)
            with self.subTest(changes=changes), self.assertRaises(AssertionError), capture:
                pass
            self.assertEqual(capture.evidence()["status"], "FAIL")

    def test_changed_or_missing_wave_bytes_fail_and_do_not_skip_final_identity_check(self):
        for mutation in ("replace", "remove"):
            capture = binding.OwnedWasapiCapture(dict(ENDPOINT), self.path)
            before = self.rows.call_count
            with self.subTest(mutation=mutation), self.assertRaises(AssertionError), capture:
                if mutation == "replace":
                    self.path.write_bytes(b"X" * self.path.stat().st_size)
                else:
                    self.path.unlink()
            self.assertEqual(self.rows.call_count - before, 2)


class ReaderCleanupTests(unittest.TestCase):
    def test_primary_failure_is_retained_while_all_owned_cleanup_is_attempted(self):
        first = RuntimeError("first capture failure")
        process = SimpleNamespace(poll=Mock(return_value=None), terminate=Mock(), wait=Mock())
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            events = root / "events"
            events.write_text("synthetic transcript\n", encoding="utf-8")
            report = {"checks": []}
            with patch.object(reader, "shutdown_owned_nvda", side_effect=RuntimeError("shutdown failed")), \
                 patch('carr_library.audio.capture_process.stop_owned_process') as stop, \
                 patch.object(reader.shutil, "copyfile", side_effect=OSError("copy failed")), \
                 patch.dict(os.environ, {"APPDATA": "temporary", "LOCALAPPDATA": "temporary"}):
                reader.finish_owned_reader(process, object(), events, report, root,
                    {"APPDATA": "original", "LOCALAPPDATA": None}, first)
                self.assertEqual(os.environ["APPDATA"], "original")
                self.assertNotIn("LOCALAPPDATA", os.environ)
            stop.assert_called_once_with(process)
            process.terminate.assert_not_called()
            process.wait.assert_not_called()
            self.assertIn("shutdown failed", " ".join(first.__notes__))
            self.assertIn("copy failed", " ".join(first.__notes__))

    def test_cleanup_only_failure_cannot_turn_a_completed_flow_into_success(self):
        first = RuntimeError("first shutdown failure")
        process = SimpleNamespace(poll=Mock(return_value=0))
        with TemporaryDirectory() as temporary, \
             patch('carr_library.audio.capture_process.stop_owned_process') as stop, \
             patch.object(reader, "shutdown_owned_nvda", side_effect=first):
            root = Path(temporary)
            with self.assertRaises(RuntimeError) as raised:
                reader.finish_owned_reader(process, object(), root / "absent", {"checks": []}, root, {})
        self.assertIs(raised.exception, first)
        stop.assert_called_once_with(process)


if __name__ == "__main__":
    unittest.main()
