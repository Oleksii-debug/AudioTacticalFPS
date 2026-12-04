"""Pure original-source/token-boundary contracts; no framework or inference."""
import hashlib
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest

ROOT = Path(os.environ["MARIAN_PREPARATION_ROOT"]).resolve(strict=True)
APP = Path(os.environ["MARIAN_APPLICATION"]).resolve(strict=True)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helper = load("_long_source_contracts", ROOT / "check_marian_long_sources.py")
core = load("_long_source_core", ROOT / "marian_pair_core.py")


class Tokenizer:
    eos_token_id = 0
    pad_token_id = 61586
    def __init__(self):
        self.calls = []
    def encode(self, text, **kwargs):
        self.calls.append((text, kwargs))
        return [ord(character) + 1 for character in text] + [0]
    def convert_ids_to_tokens(self, values):
        return ["</s>" if value == 0 else chr(value - 1) for value in values]


class LongSourceContracts(unittest.TestCase):
    def test_actual_original_sources_and_generic_splitter_are_admitted(self):
        fixtures, splitter, receipts = helper.original_sources(APP)
        self.assertEqual(set(fixtures), {"en", "uk"})
        self.assertEqual(set(receipts), set(helper.PINNED))
        for language, original in fixtures.items():
            with self.subTest(language=language):
                self.assertGreater(len(original), 4500)
                fragments = splitter(original)
                self.assertGreaterEqual(len(fragments), 2)
                self.assertEqual("".join(fragments), original)
                self.assertTrue(all(len(fragment) <= 4500 for fragment in fragments))

    def test_complete_existing_long_sources_keep_hashes_gaps_and_every_token_unit(self):
        fixtures, splitter, _ = helper.original_sources(APP)
        for language, original in fixtures.items():
            with self.subTest(language=language):
                tokenizer = Tokenizer()
                result = helper.analyze(tokenizer, original, splitter, core)
                self.assertEqual(result["source_sha256"], hashlib.sha256(original.encode()).hexdigest())
                self.assertEqual(result["source_characters"], len(original))
                self.assertTrue(result["complete_raw_roundtrip"])
                self.assertEqual(result["model_calls"], 0)
                self.assertFalse(result["truncation"])
                self.assertLessEqual(result["max_input_tokens"], 512)
                self.assertGreater(result["segment_count"], result["generic_fragment_count"])
                self.assertEqual(sum(row["characters"] for row in result["generic_fragments"]), len(original))
                for fragment in result["generic_fragments"]:
                    self.assertEqual(sum(unit["characters"] for unit in fragment["segments"]), fragment["characters"])
                    self.assertTrue(fragment["roundtrip_equal"])
                self.assertTrue(all(options == {"add_special_tokens": True, "truncation": False}
                                    for _, options in tokenizer.calls))

    def test_changed_original_source_and_missing_selected_definition_are_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary).resolve(strict=True) / "changed.py"
            original = APP / "carr-library/scripts/res09_local_runtime_probe.py"
            path.write_bytes(original.read_bytes() + b"\n")
            with self.assertRaisesRegex(RuntimeError, "original public source changed"):
                helper.source(path, helper.PINNED["carr-library/scripts/res09_local_runtime_probe.py"])
        with self.assertRaisesRegex(RuntimeError, "Complete original"):
            helper.select_nodes(b"def another():\n    pass\n", functions=("split_text",))

    def test_fragment_loss_is_refused_before_tokenizer_work(self):
        fixtures, _, _ = helper.original_sources(APP)
        tokenizer = Tokenizer()
        with self.assertRaisesRegex(RuntimeError, "lost a generic fragment"):
            helper.analyze(tokenizer, fixtures["en"],
                           lambda text: (text[:4000], text[4001:]), core)
        self.assertEqual(tokenizer.calls, [])


if __name__ == "__main__":
    unittest.main()
