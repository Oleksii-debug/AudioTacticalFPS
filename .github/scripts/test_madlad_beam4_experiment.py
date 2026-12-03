"""Real retained source/ZIP contracts and synthetic forwarding; no model inference."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import runpy
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
API = runpy.run_path(str(ROOT / ".github/scripts/madlad_beam4_experiment.py"))
PRODUCT = ROOT / "carr-library"


class BeamExperiment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.baseline = API["historical"](PRODUCT)

    def test_actual_historical_bytes_bind_all_cases_and_dependency_artifacts(self):
        self.assertEqual(len(self.baseline["cases"]), 64)
        self.assertEqual(sum(row["triage"] == "MATERIAL" for row in self.baseline["triage"]["cases"]), 8)
        for name in ("server", "client"):
            text, versions = API["requirements"](self.baseline["reports"][name], only_wheels=(name == "server"))
            self.assertEqual(len(text.splitlines()), len(versions))
            self.assertIn("--hash=sha256:", text)
            if name == "server":
                self.assertEqual((versions["ctranslate2"], versions["sentencepiece"], versions["pytest"]),
                                 ("4.9.1", "0.2.3", "9.0.2"))

    def test_only_beam_changes_and_exact_arguments_result_and_factory_are_preserved(self):
        inputs, extra, result = [["<2uk>", "unmodified", "</s>"]], object(), object()
        constructor, calls, observations = [], [], []
        class Original:
            arbitrary_attribute = extra
            def __init__(self, *args, **kwargs):
                constructor.append((args, kwargs))
            def translate_batch(self, *args, **kwargs):
                calls.append((args, kwargs))
                return result
        module = SimpleNamespace(Translator=Original)
        options = {"beam_size": 2, "max_input_length": 0, "max_decoding_length": 64,
                   "return_end_token": True, "unrelated_option": extra}
        with API["beam_four"](module, observations.append):
            model = module.Translator("actual-model-path", device="cpu", compute_type="int8",
                                      intra_threads=4, inter_threads=1)
            actual = model.translate_batch(inputs, **options)
            self.assertIs(actual, result)
            self.assertIs(model.arbitrary_attribute, extra)
        self.assertIs(module.Translator, Original)
        self.assertEqual(constructor, [(("actual-model-path",), {"device": "cpu", "compute_type": "int8",
                          "intra_threads": 4, "inter_threads": 1})])
        self.assertIs(calls[0][0][0], inputs)
        self.assertEqual(calls[0][1], {**options, "beam_size": 4})
        self.assertEqual(options["beam_size"], 2)
        self.assertEqual(observations, [{"baseline_beam_size": 2, "actual_beam_size": 4,
            "max_input_length": 0, "max_decoding_length": 64, "return_end_token": True}])

    def test_actual_frozen_service_still_enforces_eos_and_original_decoding_limits(self):
        service = runpy.run_path(str(PRODUCT / "scripts/res09_madlad_diagnostic.py"))
        tokens = ["<2uk>", "an", "unchanged", "source", "</s>"]
        for hypothesis in (["actual", "raw", "derivative", "</s>"], ["missing", "EOS"], ["</s>"]):
            with self.subTest(hypothesis=hypothesis):
                calls, observations = [], []
                class Original:
                    def __init__(self, *a, **k): pass
                    def translate_batch(self, batch, **kwargs):
                        calls.append((batch, kwargs))
                        return [SimpleNamespace(hypotheses=[hypothesis])]
                module = SimpleNamespace(Translator=Original)
                tokenizer = SimpleNamespace(decode=lambda values: " ".join(values))
                with API["beam_four"](module, observations.append):
                    if hypothesis == ["actual", "raw", "derivative", "</s>"]:
                        self.assertEqual(service["infer_segment"](tokenizer, module.Translator(), tokens),
                                         ("actual raw derivative", 3))
                    else:
                        with self.assertRaises(RuntimeError):
                            service["infer_segment"](tokenizer, module.Translator(), tokens)
                self.assertEqual(calls, [([tokens], {"beam_size": 4, "max_input_length": 0,
                                         "max_decoding_length": 64, "return_end_token": True})])
                self.assertIs(module.Translator, Original)

    def test_original_native_failure_and_factory_restoration_are_not_replaced(self):
        failure = RuntimeError("actual native failure")
        observations = []
        class Original:
            def __init__(self, *a, **k): pass
            def translate_batch(self, *a, **k): raise failure
        module = SimpleNamespace(Translator=Original)
        with self.assertRaises(RuntimeError) as caught:
            with API["beam_four"](module, observations.append):
                module.Translator().translate_batch([["source"]], beam_size=2)
        self.assertIs(caught.exception, failure)
        self.assertIs(module.Translator, Original)
        self.assertEqual(observations, [])

    def test_nonoriginal_beam_never_reaches_the_native_translator(self):
        calls = []
        class Original:
            def __init__(self, *a, **k): pass
            def translate_batch(self, *a, **k): calls.append((a, k))
        module = SimpleNamespace(Translator=Original)
        for value in (None, True, 1, 4, "2"):
            with self.subTest(value=value):
                with API["beam_four"](module, lambda _: None):
                    with self.assertRaises(ValueError):
                        module.Translator().translate_batch([["source"]], beam_size=value)
        self.assertEqual(calls, [])
        self.assertIs(module.Translator, Original)

    def test_raw_changes_and_reference_equality_never_become_quality_acceptance(self):
        original = self.baseline["cases"]
        current = deepcopy(original)
        key = next(key for key, row in current.items() if row["derivative"] != row["reference"])
        current[key]["derivative"] = current[key]["reference"]
        current[key]["derivative_sha256"] = API["digest"](current[key]["derivative"].encode("utf-8"))
        rows = API["compare_rows"](original, current)
        self.assertEqual(sum(row["changed"] for row in rows), 1)
        row = next(row for row in rows if (row["direction"], row["id"]) == key)
        self.assertEqual(row["candidate_derivative"], current[key]["reference"])
        self.assertEqual(row["baseline_derivative"], original[key]["derivative"])
        self.assertEqual((row["semantic_review"], row["fluency_review"]), ("NOT_RUN", "NOT_RUN"))
        self.assertEqual(len(rows), 64)

    def test_missing_case_changed_source_or_unbound_output_is_not_comparable(self):
        original = self.baseline["cases"]
        for kind in ("missing", "source", "bytes"):
            with self.subTest(kind=kind):
                current = deepcopy(original)
                key = next(iter(current))
                if kind == "missing":
                    current.pop(key)
                elif kind == "source":
                    current[key]["source"] += " changed"
                else:
                    current[key]["derivative"] += " changed"
                with self.assertRaises(ValueError):
                    API["compare_rows"](original, current)

    def test_historical_package_hashes_cannot_be_redirected_or_aliased(self):
        report = deepcopy(self.baseline["reports"]["server"])
        for kind in ("host", "hash", "alias", "source"):
            with self.subTest(kind=kind):
                current = deepcopy(report)
                first = current["install"][0]
                if kind == "host":
                    first["download_info"]["url"] = "https://example.org/unreviewed.whl"
                elif kind == "hash":
                    first["download_info"]["archive_info"]["hashes"]["sha256"] = "changed"
                elif kind == "alias":
                    current["install"].append(deepcopy(first))
                else:
                    first["download_info"]["url"] = "https://files.pythonhosted.org/not-a-reviewed-wheel.tar.gz"
                with self.assertRaises(ValueError):
                    API["requirements"](current, only_wheels=True)


if __name__ == "__main__":
    unittest.main()
