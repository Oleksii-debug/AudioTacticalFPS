"""Data-boundary contracts for the NeMo owner pack; no model or native process."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import stat
import tempfile
import time
import unittest
import zipfile


PROJECT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "nemo_owner_pack_contracts", PROJECT / "packaging/build_nemo_owner_pack.py")
PACK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PACK)


class NemoOwnerPackContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="nemo-owner-contract-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / "source"
        self.source.mkdir()
        for name, content in {
            "runtime/native.txt": b"synthetic runtime contract data\n",
            "runtime/empty.txt": b"",
            "model/test.txt": "синтетичні дані; не модель\n".encode("utf-8"),
            "runtime-manifest.json": b'{"synthetic_contract": true}\n',
        }.items():
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        self.files = PACK.file_inventory(self.source)
        self.deadline = time.monotonic() + 20
        self.archive = self.root / "companion.zip"

    def seal(self):
        return PACK.seal_archive(self.source, self.archive, self.files, deadline=self.deadline)

    def malformed(self, entries):
        """Build only synthetic data with explicit native ZIP member attributes."""
        with zipfile.ZipFile(self.archive, "w") as archive:
            for name, raw, mode, compression in entries:
                item = zipfile.ZipInfo(name)
                item.create_system = 3
                item.external_attr = mode << 16
                item.compress_type = compression
                archive.writestr(item, raw)

    def original_entries(self):
        return [(name, (self.source / name).read_bytes(), stat.S_IFREG | 0o644,
                 zipfile.ZIP_DEFLATED) for name in sorted(self.files)]

    @staticmethod
    def metadata():
        return {"files": {
            "runtime.zip": dict(PACK.RUNTIME_PIN),
            "runtime": {"kind": "directory"},
            "runtime/bin": {"kind": "directory"},
            "runtime/bin/native.exe": {"bytes": 1, "sha256": "1" * 64},
            PACK.MODEL_FILE: dict(PACK.MODEL_PIN),
            PACK.CARD_FILE: dict(PACK.CARD_PIN),
            PACK.LICENSE_FILE: dict(PACK.LICENSE_PIN),
            "fixture/source.wav": {"bytes": 3, "sha256": "2" * 64},
            "licenses/fixture-origin.md": {"bytes": 4, "sha256": "3" * 64},
            "provenance/acquisition.json": {"bytes": 5, "sha256": "4" * 64},
        }}

    def test_complete_zip_roundtrip_keeps_source_and_empty_file(self):
        before = PACK.file_inventory(self.source)
        result = self.seal()
        self.assertEqual(len(self.files), result["files"])
        self.assertTrue(result["all_member_bytes_rechecked"])
        destination = self.root / "extracted"
        PACK.extract_archive(self.archive, destination, self.files,
                             expected_sha=result["sha256"], deadline=self.deadline)
        self.assertEqual(self.files, PACK.file_inventory(destination))
        self.assertEqual(before, PACK.file_inventory(self.source))
        self.assertEqual(b"", (destination / "runtime/empty.txt").read_bytes())
        self.assertEqual(hashlib.sha256(self.archive.read_bytes()).hexdigest(), result["sha256"])

    def test_selected_stage_keeps_only_runtime_model_and_original_notices(self):
        meta = self.metadata()
        before = copy.deepcopy(meta)
        selected = PACK.selected_assets(meta, PACK.CARD_PIN["sha256"])
        self.assertEqual({"runtime/bin/native.exe", PACK.MODEL_FILE, PACK.CARD_FILE,
                          PACK.LICENSE_FILE}, set(selected))
        self.assertEqual(meta, before)
        selected[PACK.MODEL_FILE]["sha256"] = "0" * 64
        self.assertEqual(PACK.MODEL_PIN, meta["files"][PACK.MODEL_FILE])

    def test_selected_stage_rejects_changed_reviewed_asset_pins(self):
        for name in ("runtime.zip", PACK.MODEL_FILE, PACK.CARD_FILE, PACK.LICENSE_FILE):
            with self.subTest(name=name):
                meta = self.metadata()
                meta["files"][name]["sha256"] = "0" * 64
                with self.assertRaises(ValueError):
                    PACK.selected_assets(meta, PACK.CARD_PIN["sha256"])
        with self.assertRaises(ValueError):
            PACK.selected_assets(self.metadata(), "0" * 64)

    def test_copy_refuses_changed_source_without_modifying_it(self):
        changed = self.source / "runtime/native.txt"
        changed.write_bytes(b"changed after the retained original inventory\n")
        actual = changed.read_bytes()
        with self.assertRaises(ValueError):
            PACK.copy_selected(self.source, self.root / "stage", self.files, deadline=self.deadline)
        self.assertEqual(actual, changed.read_bytes())
        self.assertFalse(self.archive.exists())

    def test_wrong_whole_archive_digest_is_rejected_before_extraction(self):
        self.seal()
        destination = self.root / "refused"
        with self.assertRaises(ValueError):
            PACK.extract_archive(self.archive, destination, self.files,
                                 expected_sha="0" * 64, deadline=self.deadline)
        self.assertFalse(destination.exists())

    def test_same_length_member_change_is_rejected(self):
        entries = self.original_entries()
        position = next(i for i, row in enumerate(entries) if row[0] == "runtime/native.txt")
        name, content, mode, compression = entries[position]
        entries[position] = (name, b"x" * len(content), mode, compression)
        self.malformed(entries)
        with self.assertRaises(ValueError):
            PACK.audit_archive(self.archive, self.files, deadline=self.deadline)

    def test_missing_and_extra_members_are_rejected(self):
        entries = self.original_entries()
        for altered in (entries[:-1], entries + [("extra.txt", b"unexpected",
                                                 stat.S_IFREG | 0o644, zipfile.ZIP_DEFLATED)]):
            with self.subTest(count=len(altered)):
                self.malformed(altered)
                with self.assertRaises(ValueError):
                    PACK.audit_archive(self.archive, self.files, deadline=self.deadline)

    def test_unsafe_case_colliding_linked_and_stored_members_are_rejected(self):
        normal = stat.S_IFREG | 0o644
        cases = [
            [("../escape", b"x", normal, zipfile.ZIP_DEFLATED)],
            [("runtime\\escape", b"x", normal, zipfile.ZIP_DEFLATED)],
            [("CON.txt", b"x", normal, zipfile.ZIP_DEFLATED)],
            [("file", b"x", normal, zipfile.ZIP_DEFLATED),
             ("FILE", b"x", normal, zipfile.ZIP_DEFLATED)],
            [("linked", b"x", stat.S_IFLNK | 0o777, zipfile.ZIP_DEFLATED)],
            [("stored", b"x", normal, zipfile.ZIP_STORED)],
        ]
        for entries in cases:
            with self.subTest(names=[row[0] for row in entries]):
                self.malformed(entries)
                records = {name: {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
                           for name, raw, _, _ in entries}
                with self.assertRaises(ValueError):
                    PACK.audit_archive(self.archive, records, deadline=self.deadline)
        self.assertFalse((self.root / "escape").exists())

    def test_existing_extraction_destination_is_never_overwritten(self):
        result = self.seal()
        destination = self.root / "existing"
        destination.mkdir()
        original = destination / "owner.txt"
        original.write_bytes(b"retained owner data")
        with self.assertRaises(ValueError):
            PACK.extract_archive(self.archive, destination, self.files,
                                 expected_sha=result["sha256"], deadline=self.deadline)
        self.assertEqual(b"retained owner data", original.read_bytes())
        self.assertEqual(["owner.txt"], sorted(path.name for path in destination.iterdir()))

    def test_expired_deadline_cannot_publish_archive(self):
        with self.assertRaises(ValueError):
            PACK.seal_archive(self.source, self.archive, self.files, deadline=time.monotonic() - 1)
        self.assertFalse(self.archive.exists())
        self.assertEqual(self.files, PACK.file_inventory(self.source))

    def test_linked_source_file_is_not_an_independent_pack_input(self):
        original = self.source / "runtime/native.txt"
        linked = self.root / "second-link"
        os.link(original, linked)
        with self.assertRaises(ValueError):
            PACK.file_inventory(self.source)
        self.assertEqual(original.read_bytes(), linked.read_bytes())

    def test_receipt_write_is_exclusive_and_keeps_existing_bytes(self):
        receipt = self.root / "receipt.json"
        original = b'{"retained": true}\n'
        receipt.write_bytes(original)
        with self.assertRaises(FileExistsError):
            PACK.write_json(receipt, {"replacement": True})
        self.assertEqual(original, receipt.read_bytes())


if __name__ == "__main__":
    unittest.main(verbosity=2)
