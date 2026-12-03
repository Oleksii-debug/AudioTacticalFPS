"""Stock-source contracts for the diagnostic-only plain-output override.

No model, socket, source rewrite, semantic benchmark change, or default selection.
The actual frozen application adapter and probe are loaded from the admitted
separate checkout; only an in-memory transport is used to test observation.
"""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
import uuid

PROJECT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "qwen_plain_diagnostic_contracts", PROJECT / "scripts/qualification/res09/qwen_plain_output.py")
plain = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plain)


class PlainOutputContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="qwen-plain-contract-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        application = Path(os.environ["QWEN_APPLICATION"]).resolve(strict=True)
        project = application / "carr-library"
        old_path = list(sys.path)
        sys.path.insert(0, str(project / "scripts"))
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), old_path))
        def load(relative):
            name = "plain_actual_" + uuid.uuid4().hex
            spec = importlib.util.spec_from_file_location(name, project / relative)
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            self.addCleanup(lambda: sys.modules.pop(name, None))
            spec.loader.exec_module(module)
            return module
        self.adapter = load("src/carr_library/assistant/translation_qwen.py")
        self.probe = load("scripts/res09_qwen_runtime_probe.py")
        self.originals = {name: getattr(self.adapter, name) for name in plain.SYMBOLS}
        self.original_post = self.probe.ObservedTransport.post

    @contextmanager
    def scope(self):
        output = self.root / uuid.uuid4().hex
        output.mkdir()
        record = {}
        with plain.plain_output(self.adapter, self.probe, output, record):
            yield output, record
        self.assertEqual(record["restoration"], "PASS")
        self.assertTrue(record["all_adapter_symbols_restored"])
        self.assertTrue(record["source_bytes_unchanged"])
        self.assertEqual(record["before"], record["after"])

    def completion(self, content, text="The door is closed.", source="en", target="uk"):
        body = self.adapter.wire(text, source, target)
        return {"index": 0, "content": content, "model": self.adapter.MODEL,
                "prompt": body["prompt"], "stop": True, "stop_type": "eos",
                "stopping_word": "", "truncated": False, "tokens_evaluated": 90,
                "tokens_predicted": 12,
                "generation_settings": {"max_tokens": 1536, "seed": 42, "temperature": 0,
                    "top_k": 1, "top_p": 1, "min_p": 0, "repeat_penalty": 1,
                    "ignore_eos": False, "stream": False, "stop": [], "grammar": ""}}

    def response(self, row, text="The door is closed."):
        return self.adapter.response(json.dumps(row, ensure_ascii=False).encode("utf-8"),
            operation="text", text=text, source="en", target="uk")

    def test_wire_changes_only_explicit_output_format(self):
        for source, target, text in (("en", "uk", "Keep runtime_json and 42 units."),
                                     ("uk", "en", "Збережіть runtime_json та 42 одиниці.")):
            original = self.adapter.wire(text, source, target)
            with self.scope():
                actual = self.adapter.wire(text, source, target)
                expected = deepcopy(original)
                expected.pop("json_schema")
                expected["prompt"] = expected["prompt"].replace(
                    'Return exactly one JSON object with the string field "translation".',
                    "Return only the translated text.")
                self.assertEqual(actual, expected)
                self.assertNotIn("json_schema", actual)
                user = json.loads(actual["prompt"].split("<|im_start|>user\n", 1)[1].split("<|im_end|>", 1)[0])
                self.assertEqual(user, {"source_text": text})

    def test_existing_segmentation_and_every_source_character_remain(self):
        text = "\n  " + ("The identifier runtime_json stays literal. \n\n" * 90) + " Кінець.\t"
        original = self.adapter.split_text(text)
        self.assertGreater(len(original), 3)
        with self.scope():
            self.assertEqual(self.adapter.split_text(text), original)
            self.assertEqual("".join(self.adapter.split_text(text)), text)

    def test_raw_completion_whitespace_is_retained(self):
        content = " \nДвері зачинені.\t "
        with self.scope():
            self.assertEqual(self.response(self.completion(content))["text"], content)

    def test_json_looking_model_text_is_not_repaired_or_unwrapped(self):
        content = '{"translation":"Двері зачинені."}'
        with self.scope():
            self.assertEqual(self.response(self.completion(content))["text"], content)

    def test_native_grammar_constraint_is_refused(self):
        with self.scope():
            row = self.completion("Двері зачинені.")
            for grammar in ('root ::= "synthetic"', None):
                with self.subTest(grammar=grammar), self.assertRaisesRegex(ValueError, "grammar"):
                    bad = deepcopy(row)
                    bad["generation_settings"]["grammar"] = grammar
                    self.response(bad)

    def test_complete_native_response_receipts_are_still_required(self):
        with self.scope():
            row = self.completion("Двері зачинені.")
            for field, value in (("truncated", True), ("stop", False), ("stop_type", "limit"),
                                 ("prompt", "a different source"), ("model", "unreviewed")):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    bad = deepcopy(row); bad[field] = value
                    self.response(bad)

    def test_token_and_sampler_allowances_are_not_relaxed(self):
        with self.scope():
            row = self.completion("Двері зачинені.")
            for field, value in (("tokens_evaluated", 2049), ("tokens_predicted", 1537),
                                 ("tokens_evaluated", True), ("tokens_predicted", 0)):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    bad = deepcopy(row); bad[field] = value
                    self.response(bad)
            bad = deepcopy(row); bad["generation_settings"]["temperature"] = 1
            with self.assertRaises(ValueError):
                self.response(bad)

    def test_exact_source_identifier_guard_remains(self):
        text = "Keep runtime_json."
        with self.scope():
            with self.assertRaisesRegex(ValueError, "identifier"):
                self.response(self.completion("Збережіть runtime_yaml.", text), text)

    def test_empty_null_and_control_token_outputs_are_refused(self):
        with self.scope():
            for content in ("", " \n\t", "текст\0", "<|im_end|>"):
                with self.subTest(content=content), self.assertRaises(ValueError):
                    self.response(self.completion(content))

    def test_exception_restores_original_callables_and_saved_identity(self):
        output = self.root / "exception"; output.mkdir()
        record = {}
        with self.assertRaisesRegex(RuntimeError, "synthetic callback failure"):
            with plain.plain_output(self.adapter, self.probe, output, record):
                raise RuntimeError("synthetic callback failure")
        self.assertTrue(all(getattr(self.adapter, key) is value for key, value in self.originals.items()))
        self.assertIs(self.probe.ObservedTransport.post, self.original_post)
        saved = json.loads((output / "plain-adapter-identity.json").read_bytes())
        self.assertEqual(saved["restoration"], "PASS")
        self.assertEqual(saved["callback_error"]["type"], "RuntimeError")
        self.assertEqual(saved["before"], saved["after"])

    def test_nested_override_is_refused_without_disturbing_outer_owner(self):
        with self.scope():
            active = self.adapter.wire
            inner = self.root / "nested"; inner.mkdir()
            with self.assertRaisesRegex(AssertionError, "original module-owned"):
                with plain.plain_output(self.adapter, self.probe, inner, {}):
                    self.fail("Nested override was admitted.")
            self.assertIs(self.adapter.wire, active)
        self.assertIs(self.adapter.wire, self.originals["wire"])

    def test_changed_frozen_source_is_refused_before_override(self):
        original_file = self.adapter.__file__
        altered = self.root / "changed.py"
        altered.write_bytes(Path(original_file).read_bytes() + b"\n# synthetic source change\n")
        self.adapter.__file__ = str(altered)
        output = self.root / "rejected"; output.mkdir()
        try:
            with self.assertRaisesRegex(AssertionError, "frozen diagnostic source"):
                with plain.plain_output(self.adapter, self.probe, output, {}):
                    self.fail("Changed source was admitted.")
            self.assertEqual(list(output.iterdir()), [])
            self.assertIs(self.adapter.wire, self.originals["wire"])
        finally:
            self.adapter.__file__ = original_file

    def test_failed_transport_retains_exact_request_before_delegating(self):
        class Transport:
            def post(self, *arguments, **options):
                self.arguments, self.options = arguments, options
                raise OSError("synthetic transport failure")
        transport = Transport()
        with self.scope() as (output, record):
            folder = output / "requests"; folder.mkdir()
            observed = self.probe.ObservedTransport(transport, folder)
            payload = json.dumps(self.adapter.wire("The door is closed.", "en", "uk")).encode()
            profile = SimpleNamespace(local=True)
            with self.assertRaisesRegex(OSError, "synthetic transport failure"):
                observed.post(profile, "/completion", payload, {}, cancelled=lambda: False)
            self.assertEqual((folder / "request-1.json").read_bytes(), payload)
            self.assertEqual(transport.arguments, (profile, "/completion", payload, {}))
            self.assertEqual(len(observed.calls), 1)
            self.assertNotIn("response_sha256", observed.calls[0])
            self.assertEqual(record["request_files"][0]["sha256"], plain.digest(payload))

    def test_successful_observer_preserves_original_response_and_delegation(self):
        raw = b'{"synthetic":"unchanged original observer response"}'
        class Transport:
            def post(self, *arguments, **options):
                self.arguments, self.options = arguments, options
                return raw
        transport = Transport()
        with self.scope() as (output, record):
            folder = output / "requests"; folder.mkdir()
            observed = self.probe.ObservedTransport(transport, folder)
            payload = json.dumps(self.adapter.wire("The door is closed.", "en", "uk")).encode()
            profile = SimpleNamespace(local=True)
            self.assertEqual(observed.post(profile, "/completion", payload, {}), raw)
            self.assertEqual(observed.raw, [raw])
            self.assertEqual((folder / "response-1.json").read_bytes(), raw)
            self.assertEqual((folder / "request-1.json").read_bytes(), payload)
            self.assertEqual(transport.arguments, (profile, "/completion", payload, {}))
            self.assertEqual(len(record["request_files"]), 1)


if __name__ == "__main__":
    unittest.main()
