"""Actual-file refusal contracts for the complete Marian conversion handoff."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
import zipfile

ROOT = Path(os.environ["MARIAN_PREPARATION_ROOT"]).resolve(strict=True)
spec = importlib.util.spec_from_file_location("_marian_handoff_contract", ROOT / "retain_marian_conversion.py")
binder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(binder)


class HandoffContracts(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve(strict=True)

    def test_owned_child_needs_real_settlement_and_exact_original_receipt(self):
        child = {"status": "PASS"}
        path = self.root / "child.json"
        path.write_text(json.dumps(child), encoding="utf-8")
        identity = binder.file_row(path)
        owner = {
            "schema": "resonance-marian-conversion-owner/1", "status": "PASS", "mode": "convert",
            "direction": "en-uk", "cleanup_settled": True, "owned_pid": 123, "owned_uid": 1000,
            "host_netns": "net:[11]", "native_netns": "net:[12]", "child_returncode": 0,
            "limit_seconds": 1800, "child_blob": binder.CONVERTER, "input_auditor_blob": binder.INPUTS,
            "child_receipt_sha256": identity["sha256"], "child_status": "PASS", "elapsed_seconds": 4.5,
        }
        def admit(value):
            return binder.owner_gate(value, child, identity, mode="convert", direction="en-uk",
                                     child_blob=binder.CONVERTER, limit=1800)
        self.assertTrue(admit(owner))
        for field, value in (("cleanup_settled", False), ("owned_uid", 0), ("owned_pid", True),
                             ("child_returncode", False), ("native_netns", "net:[11]"),
                             ("elapsed_seconds", 1816), ("child_receipt_sha256", "0" * 64)):
            changed = copy.deepcopy(owner)
            changed[field] = value
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                admit(changed)

    def test_sealed_archive_retains_all_bytes_including_empty_original_evidence(self):
        paths = []
        for name, raw in (("model.bin", b"converted public fixture"), ("empty.log", b"")):
            path = self.root / name
            path.write_bytes(raw)
            paths.append(path)
        selected = {"models/en-uk/ct2/model.bin": (paths[0], binder.file_row(paths[0])),
                    "evidence/empty.log": (paths[1], binder.file_row(paths[1]))}
        result = binder.archive_files(self.root / "retained.zip", selected)
        self.assertTrue(result["full_crc_hash_readback"])
        self.assertTrue(result["same_volume_closed_move"])
        self.assertEqual(result["bytes"], (self.root / "retained.zip").stat().st_size)
        self.assertEqual(result["sha256"], hashlib.sha256((self.root / "retained.zip").read_bytes()).hexdigest())
        self.assertEqual({row["path"] for row in result["files"]}, set(selected))
        with zipfile.ZipFile(self.root / "retained.zip") as archive:
            for name, (path, _) in selected.items():
                self.assertEqual(archive.read(name), path.read_bytes())
        self.assertFalse((self.root / "retained.zip.partial").exists())

    def test_changed_original_and_existing_final_destination_are_refused(self):
        path = self.root / "source"
        path.write_bytes(b"original")
        original = binder.file_row(path)
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(RuntimeError, "Source changed before"):
            binder.archive_files(self.root / "changed.zip", {"source": (path, original)})
        target = self.root / "existing.zip"
        target.write_bytes(b"do not overwrite")
        with self.assertRaises(FileExistsError):
            binder.archive_files(target, {"source": (path, binder.file_row(path))})
        self.assertEqual(target.read_bytes(), b"do not overwrite")

    def test_hardlink_and_unsafe_zip_member_cannot_enter_retained_handoff(self):
        path = self.root / "source"
        path.write_bytes(b"owned")
        os.link(path, self.root / "second")
        with self.assertRaises(RuntimeError):
            binder.file_row(path)
        (self.root / "second").unlink()
        with self.assertRaisesRegex(RuntimeError, "Unsafe retained ZIP"):
            binder.archive_files(self.root / "unsafe.zip", {"../outside": (path, binder.file_row(path))})
        self.assertFalse((self.root / "unsafe.zip").exists())


if __name__ == "__main__":
    unittest.main()
