#!/usr/bin/env python3
"""Source-only contracts for the public Qwen experiment; no model or inference fixtures."""
from __future__ import annotations

import copy
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest

DIAGNOSTIC = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location("_qwen_quality_experiment",
    Path(__file__).with_name("res09_qwen_quality_experiment.py"))
experiment = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(experiment)
PRODUCT = Path(os.environ["RES09_EXPERIMENT_PRODUCT"]).resolve(strict=True)
ADAPTER = experiment.load_module("_experiment_source_adapter",
    PRODUCT / "carr-library/src/carr_library/assistant/translation_qwen.py")


def native_receipt(body, text="Перевір джерело."):
    settings = {"max_tokens": body["n_predict"], "seed": body["seed"],
        "top_k": body["top_k"], "ignore_eos": False, "stream": False, "stop": [],
        "samplers": list(experiment.DEFAULT_SAMPLERS), "repeat_last_n": 64,
        **experiment.INACTIVE_DEFAULTS}
    settings.update({key: body[key] for key in ("temperature", "top_p", "min_p", "repeat_penalty")})
    return {"index": 0, "content": ADAPTER._json({"translation": text}),
        "model": ADAPTER.MODEL, "prompt": body["prompt"], "stop": True,
        "stop_type": "eos", "stopping_word": "", "truncated": False,
        "tokens_evaluated": 200, "tokens_predicted": 12, "generation_settings": settings}


class ExperimentContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = [json.loads(line) for line in (DIAGNOSTIC / experiment.PAIR_PATH)
                    .read_text(encoding="utf-8").splitlines()]

    def body(self, arm=None, text="Check the source."):
        return experiment.request_body(ADAPTER, arm or experiment.ARMS[0], text, "en", "uk")

    def validate(self, value, body, source="Check the source."):
        return experiment.validate_response(ADAPTER, ADAPTER._json(value).encode("utf-8"), body, source)

    def test_actual_source_origin_corpus_and_all_variant_budgets_before_assets(self):
        owned, providers, adapter, plans, modules = experiment.bind_inputs(
            PRODUCT, DIAGNOSTIC, os.environ["GITHUB_SHA"])
        self.assertEqual(len(plans), 26)
        self.assertIs(adapter, __import__("carr_library.assistant.translation_qwen", fromlist=["x"]))
        self.assertIn("carr-library/src/carr_library/providers.py", modules)
        self.assertEqual(owned.REVISION, "293ca9a10157b0e5fc5cb32af8b636a88bede891")
        self.assertEqual(providers.QWEN_TRANSLATION_PROVIDER, adapter.ADAPTER)
        binary = DIAGNOSTIC / "owned-runtime/build/bin/llama-server"
        environment = experiment.native_environment(owned, PRODUCT, binary)
        self.assertEqual(environment["LD_LIBRARY_PATH"], str(binary.parent))
        self.assertEqual(environment["OMP_NUM_THREADS"], "2")
        for row, parts, mask in plans:
            self.assertEqual("".join(parts), row["source"])
            self.assertEqual(len(parts), len(mask))

    def test_original_arm_is_exact_current_request(self):
        self.assertEqual(self.body(), ADAPTER.wire("Check the source.", "en", "uk"))

    def test_sampling_arm_changes_only_reviewed_four_fields(self):
        original, sampled = self.body(), self.body(experiment.ARMS[1])
        self.assertEqual({key for key in original if original[key] != sampled[key]}, set(experiment.PRESET))
        self.assertEqual(sampled["seed"], 42)
        self.assertEqual(sampled["repeat_penalty"], 1.05)
        self.assertNotIn("repetition_penalty", sampled)

    def test_target_instruction_preserves_exact_user_data_and_all_other_settings(self):
        for source, target, expected in (("en", "uk", experiment.UK_SYSTEM),
                                        ("uk", "en", experiment.EN_SYSTEM)):
            text = 'Literal "text", QX-17 and 42.\nNext line.'
            original = ADAPTER.wire(text, source, target)
            changed = experiment.request_body(ADAPTER, experiment.ARMS[2], text, source, target)
            self.assertEqual({key for key in original if original[key] != changed[key]}, {"prompt"})
            rows = ADAPTER.messages(text, source, target)
            rows[0]["content"] = expected
            self.assertEqual(changed["prompt"], ADAPTER.rendered_prompt(rows))
            self.assertIn(ADAPTER._json({"source_text": text}), changed["prompt"])

    def test_frozen_selection_is_exact_and_never_mutates_all64(self):
        before = copy.deepcopy(self.rows)
        selected = experiment.select_pairs(self.rows)
        self.assertEqual([row["direction"] + "/" + row["id"] for row in selected],
                         list((*experiment.FAILURES, *experiment.CONTROLS, *experiment.SENTINELS)))
        self.assertEqual(self.rows, before)
        self.assertEqual(len(self.rows), 64)

    def test_changed_original_answer_is_refused(self):
        rows = copy.deepcopy(self.rows)
        rows[0]["derivative"] += " changed"
        with self.assertRaisesRegex(ValueError, "original source or model answer changed"):
            experiment.select_pairs(rows)

    def test_original_receipt_acceptance_matches_real_adapter(self):
        body = self.body()
        value = native_receipt(body)
        output, _ = self.validate(value, body)
        production = ADAPTER.response(ADAPTER._json(value).encode("utf-8"),
            operation="text", text="Check the source.", source="en", target="uk")
        self.assertEqual(output, production["text"])

    def test_sampling_float32_echo_is_admitted_but_different_numeric_value_is_not(self):
        body = self.body(experiment.ARMS[1])
        value = native_receipt(body)
        for key in ("temperature", "top_p", "repeat_penalty"):
            value["generation_settings"][key] = experiment.fp32(body[key])
        self.assertEqual(self.validate(value, body)[0], "Перевір джерело.")
        value["generation_settings"]["temperature"] = 0.71
        with self.assertRaisesRegex(ValueError, "effective sampling"):
            self.validate(value, body)

    def test_boolean_seed_is_not_an_integer_generation_receipt(self):
        body = self.body()
        value = native_receipt(body)
        value["generation_settings"]["seed"] = True
        with self.assertRaisesRegex(ValueError, "integer generation"):
            self.validate(value, body)

    def test_truncated_response_is_refused(self):
        body = self.body()
        value = native_receipt(body)
        value["truncated"] = True
        with self.assertRaisesRegex(ValueError, "untruncated"):
            self.validate(value, body)

    def test_token_overflow_is_refused(self):
        body = self.body()
        value = native_receipt(body)
        value["tokens_predicted"] = ADAPTER.MAX_OUTPUT_TOKENS + 1
        with self.assertRaisesRegex(ValueError, "Token allowance"):
            self.validate(value, body)

    def test_unexpected_active_default_sampler_is_refused(self):
        body = self.body()
        value = native_receipt(body)
        value["generation_settings"]["top_n_sigma"] = 1
        with self.assertRaisesRegex(ValueError, "active default"):
            self.validate(value, body)

    def test_original_identifier_rule_is_retained_in_sampled_arm(self):
        body = self.body(experiment.ARMS[1], "Keep QX-17.")
        value = native_receipt(body, "Збережи QX-18.")
        with self.assertRaisesRegex(ValueError, "identifier changed"):
            self.validate(value, body, "Keep QX-17.")

    def test_owned_child_log_must_prove_the_exact_port_bind(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "server.log"
            path.write_bytes(b"main: HTTP server is listening, hostname: 127.0.0.1, port: 12001, http threads: 4\n")
            with self.assertRaisesRegex(ValueError, "exact loopback bind"):
                experiment.owned_bind_receipt(path, 12002)
            receipt = experiment.owned_bind_receipt(path, 12001)
            self.assertEqual(receipt["bind_port"], 12001)
            self.assertEqual(receipt["startup_log_sha256"], experiment.digest(path.read_bytes()))

    def test_complete_runtime_inventory_rejects_a_real_link(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "ordinary").write_bytes(b"source")
            self.assertEqual(set(experiment.strict_inventory(root)), {"ordinary"})
            (root / "alias").symlink_to(root / "ordinary")
            with self.assertRaisesRegex(ValueError, "link"):
                experiment.strict_inventory(root)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ExperimentContracts)
    if suite.countTestCases() != 15:
        raise SystemExit("Expected the complete 15 source contracts.")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print("SOURCE_CONTRACT_RESULT " + json.dumps({"tests": result.testsRun,
        "failures": len(result.failures), "errors": len(result.errors),
        "skips": len(result.skipped), "inference": "NOT_RUN"}), flush=True)
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun == 15 and not result.skipped else 1)
