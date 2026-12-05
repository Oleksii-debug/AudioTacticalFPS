"""Real-file contracts for the qualifier's complete seven-file export admission."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

HELPER = Path(__file__).resolve().parents[2] / "scripts/qualification/madlad7_v2/qualify_madlad7_v2_owner.py"
SPEC = importlib.util.spec_from_file_location("madlad7_v2_full_corpus_export_contracts", HELPER)
assert SPEC is not None and SPEC.loader is not None
controller = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(controller)

PAYLOADS = (
    "translation.narration.json", "translated.txt", "original.txt", "bilingual.txt",
    "structured-translation.json", "structured-bilingual.html",
)


class CompleteExportContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="madlad7-v2-export-contract-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve(strict=True)
        cases = tuple((f"Q{index:03}", f"Original English {index}.",
                       f"Український оригінал {index}.", "Fixed synthetic checklist.")
                      for index in range(1, 33))
        def render_cases(language):
            return "\n\n".join(row[1 if language == "en" else 2] for row in cases)
        self.probe = SimpleNamespace(FILES=frozenset(PAYLOADS), quality=SimpleNamespace(CASES=cases, render_cases=render_cases))
        self.result = {"directions": []}
        for direction in ("en-uk", "uk-en"):
            source, target = direction.split("-")
            folder = self.root / direction
            export = folder
            export.mkdir(parents=True)
            review = {"direction": direction, "cases": [
                {"id": row[0], "source": row[1 if source == "en" else 2],
                 "reference": row[2 if source == "en" else 1],
                 "derivative": f"Unmodified synthetic output {index}."}
                for index, row in enumerate(cases)]}
            review_path = self.root / ("quality-review-" + direction + ".json")
            self.write_json(review_path, review)
            for name in PAYLOADS:
                (export / name).write_bytes(("Fixture payload " + direction + " " + name).encode("utf-8"))
            original_text = "An immutable source note.\n\n" + render_cases(source) + "\n\n" + ("The original long document keeps every line.\n" * 60)
            original = original_text.encode("utf-8")
            (export / "original.txt").write_bytes(original)
            marker = {"schema": "carr-translation-export/4",
                      "source_language": source, "target_language": target,
                      "source_is_immutable": True, "quotation_authority": False,
                      "source_sha256": hashlib.sha256(original).hexdigest(),
                      "files": {name: controller.digest(export / name) for name in PAYLOADS}}
            self.write_json(export / "translation-provenance.json", marker)
            self.result["directions"].append({"direction": direction,
                "source_sha256": hashlib.sha256(original).hexdigest(),
                "source_characters": len(original_text), "quality_review": {
                    "sha256": controller.digest(review_path), "cases": 32}})

    def write_json(self, path, value):
        path.write_bytes((json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))

    def alter_marker(self, action):
        path = self.root / "en-uk/translation-provenance.json"
        marker = json.loads(path.read_bytes())
        action(marker)
        self.write_json(path, marker)

    def alter_review(self, action):
        path = self.root / "quality-review-en-uk.json"
        review = json.loads(path.read_bytes())
        action(review)
        self.write_json(path, review)
        self.result["directions"][0]["quality_review"]["sha256"] = controller.digest(path)

    def admitted(self):
        return controller.exact_reviews(self.probe, self.root, self.result)

    def test_complete_two_directions_keep_64_rows_12_payloads_and_two_markers(self):
        before = {path.relative_to(self.root).as_posix(): path.read_bytes()
                  for path in self.root.rglob("*") if path.is_file()}
        rows, exports = self.admitted()
        self.assertEqual(len(rows), 64)
        self.assertEqual(len(exports), 14)
        self.assertEqual(sum(row["role"] == "payload" for row in exports), 12)
        self.assertEqual(sum(row["role"] == "provenance" for row in exports), 2)
        for row in exports:
            raw = before[row["path"]]
            self.assertEqual((row["bytes"], row["sha256"]),
                             (len(raw), hashlib.sha256(raw).hexdigest()))
        self.assertEqual(before, {path.relative_to(self.root).as_posix(): path.read_bytes()
                                  for path in self.root.rglob("*") if path.is_file()})

    def test_missing_final_marker_refused(self):
        (self.root / "en-uk/translation-provenance.json").unlink()
        with self.assertRaisesRegex(AssertionError, "export inventory"):
            self.admitted()

    def test_missing_payload_refused(self):
        (self.root / "en-uk/structured-bilingual.html").unlink()
        with self.assertRaisesRegex(AssertionError, "export inventory"):
            self.admitted()

    def test_unlisted_extra_export_refused(self):
        (self.root / "en-uk/unlisted.txt").write_bytes(b"extra")
        with self.assertRaisesRegex(AssertionError, "export inventory"):
            self.admitted()

    def test_changed_payload_refused_by_actual_digest(self):
        (self.root / "en-uk/translated.txt").write_bytes(b"changed output")
        with self.assertRaisesRegex(AssertionError, "final provenance marker"):
            self.admitted()

    def test_missing_manifest_payload_refused(self):
        self.alter_marker(lambda marker: marker["files"].pop("translated.txt"))
        with self.assertRaisesRegex(AssertionError, "export provenance"):
            self.admitted()

    def test_wrong_marker_digest_refused(self):
        self.alter_marker(lambda marker: marker["files"].__setitem__("bilingual.txt", "0" * 64))
        with self.assertRaisesRegex(AssertionError, "final provenance marker"):
            self.admitted()

    def test_resealed_changed_original_still_refused(self):
        path = self.root / "en-uk/original.txt"
        path.write_bytes(b"Different source, with a matching new marker.")
        changed = controller.digest(path)
        def reseal(marker):
            marker["files"]["original.txt"] = changed
            marker["source_sha256"] = changed
        self.alter_marker(reseal)
        with self.assertRaisesRegex(AssertionError, "complete original note/corpus/long-document"):
            self.admitted()

    def test_provenance_direction_schema_and_authority_remain_strict(self):
        path = self.root / "en-uk/translation-provenance.json"
        original = path.read_bytes()
        for key, value in (("source_language", "uk"), ("target_language", "en"),
                           ("schema", "carr-translation-export/3"),
                           ("source_is_immutable", False), ("quotation_authority", True)):
            with self.subTest(key=key):
                path.write_bytes(original)
                self.alter_marker(lambda marker: marker.__setitem__(key, value))
                with self.assertRaisesRegex(AssertionError, "export provenance"):
                    self.admitted()

    def test_changed_authored_reference_refused(self):
        self.alter_review(lambda review: review["cases"][0].__setitem__("reference", "Rewritten reference"))
        with self.assertRaisesRegex(AssertionError, "authored reference"):
            self.admitted()

    def test_missing_or_reordered_frozen_case_refused(self):
        path = self.root / "quality-review-en-uk.json"
        original = path.read_bytes()
        self.alter_review(lambda review: review["cases"].pop())
        with self.assertRaisesRegex(AssertionError, "frozen direction"):
            self.admitted()
        path.write_bytes(original)
        def reorder(review):
            review["cases"][0], review["cases"][1] = review["cases"][1], review["cases"][0]
        self.alter_review(reorder)
        with self.assertRaisesRegex(AssertionError, "authored reference"):
            self.admitted()

    def test_directory_with_expected_payload_name_refused(self):
        path = self.root / "en-uk/translated.txt"
        path.unlink()
        path.mkdir()
        with self.assertRaisesRegex(AssertionError, "not ordinary"):
            self.admitted()

    def test_hardlinked_payload_refused(self):
        path = self.root / "en-uk/translated.txt"
        os.link(path, self.root / "second-name")
        self.assertEqual(path.stat().st_nlink, 2)
        with self.assertRaisesRegex(AssertionError, "not ordinary"):
            self.admitted()


    def test_review_byte_change_without_original_receipt_refuses(self):
        path = self.root / "quality-review-en-uk.json"
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(AssertionError, "frozen direction"):
            self.admitted()


if __name__ == "__main__":
    unittest.main()
