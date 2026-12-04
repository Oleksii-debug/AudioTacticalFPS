"""Finite real-core MADLAD adapter contracts; synthetic tokenizer/native result only."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import re
import tempfile
import types
import unittest

ROOT = Path(os.environ.get("TRANSLATION_DIAGNOSTIC_ROOT",
                           str(Path(__file__).resolve().parents[3])))
def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

adapter = load("_madlad7_adapter_tests", "carr-library/scripts/qualification/madlad7/madlad7_backend.py")
driver = load("_madlad7_driver_tests", "carr-library/scripts/qualification/translation_diagnostic/diagnostic_driver.py")


class Tokenizer:
    def piece_to_id(self, value):
        return 1 if value in ("<2en>", "<2uk>") else 0

    def unk_id(self):
        return 0

    def encode(self, text, *, out_type):
        if out_type is not str:
            raise AssertionError("wrong fixture API")
        marker, source = text.split(" ", 1)
        return [marker] + re.findall(r"<2[A-Za-z0-9_-]+>|</s>|.", source, flags=re.S)

    def decode(self, pieces):
        return "".join(pieces)


class Native:
    def __init__(self, mode="echo"):
        self.mode = mode
        self.calls = []
        self.result = None
        self.error = RuntimeError("NATIVE_DETAIL_NOT_FOR_JOURNAL")

    def translate_batch(self, sources, **kwargs):
        self.calls.append((sources, kwargs))
        if self.mode == "raise":
            raise self.error
        output = list(sources[0][1:-1]) + ["</s>"]
        if self.mode == "missing_eos":
            output = ["text"]
        elif self.mode == "early_eos":
            output = ["text", "</s>", "more", "</s>"]
        elif self.mode == "limit":
            output = ["x"] * kwargs["max_decoding_length"] + ["</s>"]
        self.result = [types.SimpleNamespace(hypotheses=[output])]
        return self.result


class MadladAdapterContracts(unittest.TestCase):
    def setUp(self):
        self.core = adapter.load_core(ROOT)
        self.sp = Tokenizer()
        self.native = Native()
        self.identity = {
            "schema": "resonance-madlad7-admitted-runtime/1", "admission": "PASS",
            "manifest_sha256": "a" * 64, "model": dict(adapter.MODEL),
            "runtime": dict(adapter.RUNTIME), "source_fixture_only": True}
        self.events = []

    def backend(self, native=None, identity=None):
        return adapter.MadladBackend(self.core, self.sp, native or self.native,
                                     identity or self.identity)

    def body(self, q="A sentence.", source="en", target="uk"):
        return {"q": q, "source": source, "target": target, "format": "text"}

    def test_exact_new_model_and_two_cpu_runtime_required(self):
        changes = [
            ("model", "repository", "Nextcloud-AI/madlad400-3b-mt-ct2-int8"),
            ("model", "revision", "a" * 40),
            ("model", "sha256", "0" * 64),
            ("model", "bytes", adapter.MODEL["bytes"] - 1),
            ("runtime", "intra_threads", 4),
            ("runtime", "inter_threads", 2),
            ("runtime", "device", "cuda"),
            ("runtime", "compute_type", "int8"),
            ("runtime", "ctranslate2", "4.9.0"),
        ]
        for section, key, value in changes:
            with self.subTest(section=section, key=key):
                identity = copy.deepcopy(self.identity)
                identity[section][key] = value
                with self.assertRaises(ValueError):
                    self.backend(identity=identity)
        self.assertEqual(self.native.calls, [])

    def test_core_file_mutation_refuses_before_native_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "core.py"
            raw = Path(self.core.__file__).read_bytes()
            path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
            candidate = types.SimpleNamespace(__file__=str(path))
            with self.assertRaises(ValueError):
                adapter.MadladBackend(candidate, self.sp, self.native, self.identity)
        self.assertEqual(self.native.calls, [])

    def test_four_wire_fields_and_explicit_direction_refuse_extra_context(self):
        cases = []
        missing = self.body()
        del missing["format"]
        cases.append(missing)
        wrong = self.body()
        wrong["format"] = "html"
        cases.append(wrong)
        extra = self.body()
        extra["reference"] = "not permitted"
        cases.append(extra)
        cases.append(self.body(source="auto"))
        cases.append(self.body(q="x" * 1001))
        for body in cases:
            with self.subTest(body=sorted(body)):
                with self.assertRaises(ValueError):
                    self.backend().translate(body, emit=self.events.append, cancelled=lambda: False)
        self.assertEqual(self.native.calls, [])

    def test_all93_full_source_and_segment_preflight_performs_no_inference(self):
        workload, _ = driver.load_frozen_inputs(ROOT)
        bodies = tuple(driver._body(row) for row in workload["all_expected_ordered_requests"])
        result = self.backend().preflight(bodies, emit=self.events.append, cancelled=lambda: False)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["model_inference_calls"], 0)
        self.assertEqual(len(result["rows"]), 93)
        self.assertEqual(self.native.calls, [])
        for body, row in zip(bodies, result["rows"], strict=True):
            self.assertEqual("".join(part["source"] for part in row["segments"]), body["q"])
            self.assertTrue(all(part["tokens"] is None or len(part["tokens"]) <= 256
                                for part in row["segments"]))
            self.assertEqual(row["complete_source_tokens"][-1], "</s>")

    def test_late_marker_refusal_occurs_in_preflight_before_any_model_call(self):
        bodies = [self.body() for _ in range(93)]
        bodies[-1] = self.body(q="Do not hide <2en> in a late source.")
        with self.assertRaises(ValueError):
            self.backend().preflight(tuple(bodies), emit=self.events.append, cancelled=lambda: False)
        self.assertEqual(self.native.calls, [])
        self.assertEqual(len(self.events), 92)

    def test_real_unchanged_core_preserves_whitespace_and_observes_every_segment(self):
        q = " \t" + "A complete sentence. " * 15 + "\nLast sentence. "
        result = self.backend().translate(self.body(q), emit=self.events.append, cancelled=lambda: False)
        self.assertEqual(result, q)
        self.assertGreater(len(self.native.calls), 1)
        begins = [event for event in self.events if event["phase"] == "translate_batch_begin"]
        returns = [event for event in self.events if event["phase"] == "translate_batch_returned"]
        decoded = [event for event in self.events if event["phase"] == "decode_returned"]
        self.assertEqual(len(begins), len(self.native.calls))
        self.assertEqual(len(returns), len(self.native.calls))
        self.assertEqual(len(decoded), len(self.native.calls))
        self.assertTrue(all(event["kwargs"]["beam_size"] == 2 for event in begins))
        self.assertTrue(all(event["hypotheses"][0][0][-1] == "</s>" for event in returns))

    def test_observer_delegates_original_objects_and_returns_original_native_result(self):
        sources = [["<2uk>", "x", "</s>"]]
        kwargs = {"beam_size": 2, "max_input_length": 0,
                  "max_decoding_length": 64, "return_end_token": True}
        observed = adapter.ObservedTranslator(self.native, self.events.append)
        result = observed.translate_batch(sources, **kwargs)
        self.assertIs(self.native.calls[0][0], sources)
        self.assertIs(result, self.native.result)
        self.assertEqual(sources, [["<2uk>", "x", "</s>"]])
        self.assertEqual(self.native.calls[0][1], kwargs)

    def test_native_failure_is_recorded_once_without_retry_or_error_text(self):
        native = Native("raise")
        with self.assertRaises(RuntimeError) as caught:
            self.backend(native=native).translate(self.body(), emit=self.events.append, cancelled=lambda: False)
        self.assertIs(caught.exception, native.error)
        self.assertEqual(len(native.calls), 1)
        errors = [event for event in self.events if event["phase"] == "translate_batch_error"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["error_type"], "RuntimeError")
        self.assertNotIn("NATIVE_DETAIL_NOT_FOR_JOURNAL", json.dumps(self.events))

    def test_genuine_eos_and_output_limit_refusals_keep_actual_hypotheses(self):
        for mode in ("missing_eos", "early_eos", "limit"):
            with self.subTest(mode=mode):
                events = []
                native = Native(mode)
                with self.assertRaises(RuntimeError):
                    self.backend(native=native).translate(self.body(), emit=events.append, cancelled=lambda: False)
                self.assertEqual(len(native.calls), 1)
                recorded = [event for event in events if event["phase"] == "translate_batch_returned"]
                self.assertEqual(len(recorded), 1)
                self.assertEqual(recorded[0]["hypotheses"], [native.result[0].hypotheses])
                self.assertFalse(any(event["phase"] == "decode_returned" for event in events))

    def test_cancellation_after_native_return_retains_hypothesis_and_stops(self):
        with self.assertRaises(InterruptedError):
            self.backend().translate(self.body(), emit=self.events.append,
                                     cancelled=lambda: bool(self.native.calls))
        self.assertEqual(len(self.native.calls), 1)
        self.assertTrue(any(event["phase"] == "translate_batch_returned" for event in self.events))
        # The unchanged core decodes the admitted segment inside infer_segment,
        # then observes cancellation before appending it or invoking another one.
        self.assertEqual(sum(event["phase"] == "decode_returned" for event in self.events), 1)
        self.assertFalse(any(event["phase"] == "core_infer_returned" for event in self.events))

    def test_generation_or_token_bounds_cannot_be_retuned_by_observer(self):
        for sources, kwargs in (
            ([["<2uk>", "x", "</s>"]], {"beam_size": 3, "max_input_length": 0,
                                       "max_decoding_length": 64, "return_end_token": True}),
            ([["<2uk>"] + ["x"] * 255 + ["</s>"]], {"beam_size": 2, "max_input_length": 0,
                                                        "max_decoding_length": 768, "return_end_token": True}),
        ):
            with self.subTest(tokens=len(sources[0])):
                with self.assertRaises(ValueError):
                    adapter.ObservedTranslator(self.native, self.events.append).translate_batch(sources, **kwargs)
        self.assertEqual(self.native.calls, [])

    def test_close_is_idempotent_and_does_not_claim_context_handle_cleanup(self):
        backend = self.backend()
        backend.close(emit=self.events.append)
        backend.close(emit=self.events.append)
        self.assertEqual(len(self.events), 1)
        self.assertEqual(self.events[0]["status"], "OBSERVER_CLOSED")
        self.assertEqual(self.events[0]["native_input_handle_settlement"],
                         "SURROUNDING_ADMITTED_RUNTIME_CONTEXT")
        with self.assertRaises(RuntimeError):
            backend.translate(self.body(), emit=self.events.append, cancelled=lambda: False)
        with self.assertRaises(RuntimeError):
            backend.preflight([self.body()] * 93, emit=self.events.append, cancelled=lambda: False)
        self.assertEqual(self.native.calls, [])


if __name__ == "__main__":
    unittest.main()
