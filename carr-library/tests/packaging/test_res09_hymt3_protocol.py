"""Inert contracts for the prospective Hy-MT3 token-vector protocol.

Vocabulary and special IDs are copied from the exact inspected official
metadata retained at5729995507329fbbfa8fde7e36028e68045ea4aa. Ordinary tokens90/91
are inert fixtures; this module does not tokenize text or execute the model.
"""
import copy
import importlib.util
import json
from pathlib import Path
import struct
import unittest

PATH = Path(__file__).resolve().parents[2] / "scripts/res09_hymt3_protocol.py"
SPEC = importlib.util.spec_from_file_location("hymt3_wire", PATH)
wire = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wire)

META = {"vocabulary_size": 128167, "control_ids": {
    "<|startoftext|>": 127958, "<|eos|>": 127960,
    "<|extra_0|>": 127962, "<|extra_4|>": 127966}}
META.update(raw_special_token_ids=list(range(127957, 128166)),
            named_runtime_tokens={**wire.CONTROL_IDS, "<|endoftext|>": 127957,
                                  "<|extra_5|>": 127967})
IDS = [127958, 90, 91, 127962]
TEXT = "Open A-17."
OUTPUT = "Відкрийте A-17."


def completion():
    settings = dict(wire.SAMPLING, max_tokens=768, ignore_eos=False,
                    stream=False, stop=[])
    return dict(index=0, content=OUTPUT, model=wire.FAMILY,
        prompt=wire.prompt(TEXT, "en", "uk"), stop=True, stop_type="eos",
        stopping_word="", truncated=False, tokens_evaluated=len(IDS),
        tokens_predicted=7, generation_settings=settings,
        timings={"prompt_n": len(IDS), "prompt_ms": 50.0,
                 "prompt_per_token_ms": 50.0 / len(IDS),
                 "prompt_per_second": 1000.0 / 50.0 * len(IDS),
                 "predicted_n": 7, "predicted_ms": 100.0,
                 "predicted_per_token_ms": 100.0 / 7,
                 "predicted_per_second": 70.0})


def response(value=None, body=None, text=TEXT):
    return wire.response(wire.encode(completion() if value is None else value),
        wire.request(IDS, META) if body is None else body, META, text, "en", "uk")


class HyMT3ProtocolContracts(unittest.TestCase):
    def test_official_single_user_prompt_preserves_complete_source_bytes(self):
        text = "  A-17\n\nЇжак e\u0301 😀\r\n"
        for source, target, language in (("en", "uk", "Ukrainian"),
                                         ("uk", "en", "English")):
            with self.subTest(direction=(source, target)):
                actual = wire.prompt(text, source, target)
                expected = ("<|startoftext|>Translate the following text into "
                    + language + ". Note that you should only output the translated "
                    "result without any additional explanation:\n\n"
                    + text + "<|extra_0|>")
                self.assertEqual(actual, expected)
                self.assertEqual(actual.count("<|startoftext|>"), 1)
                self.assertEqual(actual.count("<|extra_0|>"), 1)

    def test_input_controls_empty_oversize_and_undeclared_directions_fail(self):
        for text in ("", " \t", "a\0b", "a\x01b", "x" * 16385,
                     "<|extra_0|>", "<|startoftext|>", "<bos>", "<end_of_turn>"):
            with self.subTest(text=text[:30]):
                with self.assertRaises(ValueError):
                    wire.prompt(text, "en", "uk")
        for source, target in (("en", "en"), ("uk", "uk"), ("auto", "uk"),
                               ("en", "fr"), (None, "uk"), ("EN", "uk")):
            with self.subTest(direction=(source, target)):
                with self.assertRaises(ValueError):
                    wire.prompt(TEXT, source, target)

    def test_native_tokenization_explicitly_uses_the_full_turn_without_auto_tokens(self):
        self.assertEqual(wire.tokenize_request(TEXT, "en", "uk"), {
            "content": wire.prompt(TEXT, "en", "uk"), "add_special": False,
            "parse_special": True, "with_pieces": False})

    def test_admitted_tokens_and_completion_request_own_their_lists(self):
        original = list(IDS)
        admitted = wire.admit_tokens(wire.encode({"tokens": original}), META)
        body = wire.request(admitted, META)
        original[1] = 123
        admitted[1] = 456
        self.assertEqual(body["prompt"], IDS)
        self.assertIs(type(body["prompt"]), list)
        self.assertTrue(all(type(value) is int for value in body["prompt"]))

    def test_changed_missing_duplicate_or_untyped_metadata_cannot_admit_tokens(self):
        variations = []
        for marker in META["control_ids"]:
            missing = copy.deepcopy(META)
            del missing["control_ids"][marker]
            variations.append(missing)
            changed = copy.deepcopy(META)
            changed["control_ids"][marker] = 1
            variations.append(changed)
        for key in ("vocabulary_size", "control_ids", "raw_special_token_ids", "named_runtime_tokens"):
            value = copy.deepcopy(META)
            del value[key]
            variations.append(value)
        for vocabulary in (True, 128166, 128167.0):
            value = copy.deepcopy(META)
            value["vocabulary_size"] = vocabulary
            variations.append(value)
        for marker, token in (("<|startoftext|>", 127959), ("<|eos|>", 127959),
                              ("<|extra_0|>", 127966), ("<|extra_0|>", True),
                              ("<|extra_4|>", -1), ("<|extra_4|>", 128167)):
            value = copy.deepcopy(META)
            value["control_ids"][marker] = token
            variations.append(value)
        value = copy.deepcopy(META)
        value["control_ids"]["<|extra_1|>"] = 42
        variations.append(value)
        for field, replacement in (
            ("raw_special_token_ids", [True]), ("raw_special_token_ids", [127957, 127957]),
            ("raw_special_token_ids", list(range(127957, 128165))),
            ("named_runtime_tokens", {"<|extra_5|>": True}),
            ("named_runtime_tokens", []),
        ):
            value = copy.deepcopy(META)
            value[field] = replacement
            variations.append(value)
        for value in variations:
            with self.subTest(metadata=value):
                with self.assertRaises(ValueError):
                    wire.admit_ids(IDS, value)

    def test_extra_bos_eos_system_turn_and_invalid_token_shapes_are_refused(self):
        invalid = ([], IDS[:2], IDS[1:], IDS[:-1], [127958, *IDS],
            [127958, 127960, 127962], [127958, 127966, 127962], [127958, 127962, 90, 127962],
            [127958, True, 127962], [127958, 1.0, 127962], [127958, "1", 127962],
            [127958, -1, 127962], [127958, 128167, 127962], tuple(IDS),
            [127958] + [90] * 1279 + [127962])
        for ids in invalid:
            with self.subTest(ids=str(ids)[:120]):
                with self.assertRaises(ValueError):
                    wire.request(ids, META)
        for token in range(127957, 128166):
            with self.subTest(actual_special_id=token), self.assertRaises(ValueError):
                wire.request([127958, token, 127962], META)
        self.assertEqual(wire.admit_ids([127958, 127956, 127962], META),
                         [127958, 127956, 127962])

    def test_completion_request_has_fixed_original_limits_and_sampling(self):
        body = wire.request(IDS, META)
        self.assertEqual(body["n_predict"], 768)
        self.assertEqual(body["repeat_last_n"], 2048)
        self.assertEqual(body["temperature"], 0.7)
        self.assertEqual(body["top_p"], 0.6)
        self.assertEqual(body["top_k"], 20)
        self.assertEqual(body["repeat_penalty"], 1.05)
        self.assertEqual(body["seed"], 42)
        self.assertIs(body["cache_prompt"], False)
        self.assertIs(body["ignore_eos"], False)
        self.assertIs(body["stream"], False)
        self.assertEqual(body["stop"], [])
        self.assertEqual(body["response_fields"], list(wire.RESPONSE_FIELDS))
        self.assertNotIn("reference", body)
        self.assertNotIn("messages", body)

    def test_bounded_json_rejects_duplicates_nonfinite_invalid_utf8_and_overflow(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}',
                    b'{"x":1e999}', b'{"x":"\\ud800"}', b'\xff',
                    b" " * (wire.MAX_RESPONSE + 1)):
            with self.subTest(raw=raw[:60]):
                with self.assertRaises(ValueError):
                    wire.decode(raw)

    def test_the_exact_single_dense_bpe_model_declaration_is_required(self):
        value = {"models": [{"name": wire.FAMILY, "model": wire.FAMILY,
            "type": "model", "capabilities": ["completion"],
            "details": {"format": "gguf"}}], "object": "list", "data": [{
                "id": wire.FAMILY, "object": "model", "owned_by": "llamacpp",
                "meta": {"vocab_type": 2, "n_ctx_train": 32768,
                         "n_vocab": 128167, "n_embd": 4096}}]}
        self.assertEqual(wire.model_declaration(wire.encode(value)), value)
        for field, replacement in (("vocab_type", 1), ("vocab_type", True),
                                    ("n_ctx_train", 2047), ("n_ctx_train", 2048.0),
                                    ("n_vocab", 128166), ("n_vocab", 128167.0),
                                    ("n_embd", 4095), ("n_embd", True)):
            wrong = copy.deepcopy(value)
            wrong["data"][0]["meta"][field] = replacement
            with self.assertRaises(ValueError):
                wire.model_declaration(wire.encode(wrong))
        for field in ("n_vocab", "n_embd"):
            wrong = copy.deepcopy(value)
            del wrong["data"][0]["meta"][field]
            with self.assertRaises(ValueError):
                wire.model_declaration(wire.encode(wrong))
        for change in ("extra_model", "wrong_alias", "wrong_format", "extra_key"):
            wrong = copy.deepcopy(value)
            if change == "extra_model":
                wrong["models"].append(copy.deepcopy(wrong["models"][0]))
            elif change == "wrong_alias":
                wrong["data"][0]["id"] = "another-model"
            elif change == "wrong_format":
                wrong["models"][0]["details"]["format"] = "remote"
            else:
                wrong["another"] = 1
            with self.assertRaises(ValueError):
                wire.model_declaration(wire.encode(wrong))

    def test_complete_exact_prompt_completion_preserves_original_output(self):
        self.assertEqual(response(), OUTPUT)
        value = completion()
        value["content"] = "\n" + OUTPUT + "\n\n"
        self.assertEqual(response(value), value["content"])

    def test_native_float32_sampling_receipts_are_admitted_without_tolerance(self):
        value = completion()
        for key in ("temperature", "top_p", "min_p", "repeat_penalty",
                    "presence_penalty", "frequency_penalty"):
            value["generation_settings"][key] = struct.unpack(
                "<f", struct.pack("<f", wire.SAMPLING[key]))[0]
        self.assertEqual(response(value), OUTPUT)
        value["generation_settings"]["temperature"] += 0.00001
        with self.assertRaises(ValueError):
            response(value)

    def test_processed_prompt_rejects_extra_bos_changed_source_or_wrong_template(self):
        for rendered in ("<|startoftext|>" + wire.prompt(TEXT, "en", "uk"),
                         wire.prompt("Open A-18.", "en", "uk"),
                         wire.prompt(TEXT, "en", "uk") + " ",
                         wire.prompt(TEXT, "uk", "en"),
                         "<start_of_turn>user\n" + TEXT):
            value = completion()
            value["prompt"] = rendered
            with self.subTest(rendered=rendered):
                with self.assertRaises(ValueError):
                    response(value)

    def test_incomplete_foreign_or_untyped_completion_outcomes_fail(self):
        for field, replacement in (("model", "another"), ("index", True),
            ("index", 1), ("stop", False), ("stop", 1),
            ("stop_type", "limit"), ("stopping_word", "END"),
            ("truncated", True), ("truncated", 0), ("content", None)):
            value = completion()
            value[field] = replacement
            with self.subTest(field=field, replacement=replacement):
                with self.assertRaises(ValueError):
                    response(value)
        for change in ("missing", "extra"):
            value = completion()
            if change == "missing":
                del value["timings"]
            else:
                value["unknown"] = 1
            with self.assertRaises(ValueError):
                response(value)

    def test_original_token_counts_and_completion_budget_are_required(self):
        for field, replacement in (("tokens_evaluated", len(IDS) - 1),
            ("tokens_evaluated", float(len(IDS))), ("tokens_evaluated", True),
            ("tokens_predicted", 0), ("tokens_predicted", -1),
            ("tokens_predicted", 769), ("tokens_predicted", 7.0),
            ("tokens_predicted", True)):
            value = completion()
            value[field] = replacement
            with self.subTest(field=field, replacement=replacement):
                with self.assertRaises(ValueError):
                    response(value)

    def test_completion_settings_cannot_replace_fixed_sampling_or_stop_rules(self):
        for field, replacement in (("temperature", 0.0), ("top_p", 1.0),
            ("top_k", 0), ("repeat_penalty", 1.0), ("repeat_last_n", 64),
            ("seed", 43), ("seed", 42.0), ("min_p", 0.1),
            ("presence_penalty", 1.0), ("frequency_penalty", 1.0),
            ("max_tokens", 4096), ("stream", True), ("ignore_eos", True),
            ("stop", ["END"]), ("temperature", True)):
            value = completion()
            value["generation_settings"][field] = replacement
            with self.subTest(field=field, replacement=replacement):
                with self.assertRaises(ValueError):
                    response(value)

    def test_changed_original_request_is_not_accepted_as_the_fixed_protocol(self):
        for field, replacement in (("prompt", "<|startoftext|>" + TEXT),
            ("temperature", 0.0), ("top_k", 21), ("cache_prompt", True),
            ("n_predict", 4096), ("stream", True), ("seed", 42.0)):
            body = wire.request(IDS, META)
            body[field] = replacement
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    response(body=body)
        body = wire.request(IDS, META)
        body["system"] = "another prompt"
        with self.assertRaises(ValueError):
            response(body=body)

    def test_identifier_multisets_are_checked_without_claiming_translation_quality(self):
        for output in ("Відкрийте A-18.", "Відкрийте.", "A-17 A-17"):
            value = completion()
            value["content"] = output
            with self.subTest(output=output):
                with self.assertRaises(ValueError):
                    response(value)
        value = completion()
        value["content"] = "A-17"
        self.assertEqual(response(value), "A-17")

    def test_ambiguous_tokenizer_response_is_refused(self):
        for value in ({}, {"tokens": IDS, "pieces": []}, {"tokens": "90"},
                      {"tokens": None}, [], [IDS], {"tokens": [127958, 90, 127960]}):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    wire.admit_tokens(wire.encode(value), META)

    def test_nonfinite_or_negative_native_timings_are_refused(self):
        for value in (-1, -0.1, float("inf"), float("nan")):
            record = completion()
            record["timings"]["predicted_ms"] = value
            raw = json.dumps(record).encode("utf-8")
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    wire.response(raw, wire.request(IDS, META), META, TEXT, "en", "uk")
        for field in completion()["timings"]:
            for replacement in (True, "1", None):
                record = completion()
                record["timings"][field] = replacement
                with self.subTest(field=field, replacement=replacement):
                    with self.assertRaises(ValueError):
                        response(record)
        for change in ("empty", "missing", "extra", "prompt_count", "predicted_count"):
            record = completion()
            if change == "empty":
                record["timings"] = {}
            elif change == "missing":
                del record["timings"]["prompt_ms"]
            elif change == "extra":
                record["timings"]["draft_n"] = 1
            elif change == "prompt_count":
                record["timings"]["prompt_n"] -= 1
            else:
                record["timings"]["predicted_n"] += 1
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    response(record)

    def test_context_input_bound_is_exact_and_cannot_be_bypassed_with_boolean_ids(self):
        ids = [127958] + [90] * (1280 - 2) + [127962]
        self.assertEqual(len(wire.admit_ids(ids, META)), 1280)
        with self.assertRaises(ValueError):
            wire.admit_ids(ids[:-1] + [90, 127962], META)
        ids[5] = False
        with self.assertRaises(ValueError):
            wire.admit_ids(ids, META)


if __name__ == "__main__":
    unittest.main(verbosity=2)
