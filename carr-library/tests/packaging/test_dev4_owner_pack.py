"""Public byte-preservation and refusal contracts for the original dev4 owner pack."""
import copy
import hashlib
import importlib.util
import os
from pathlib import Path
import tempfile
import time
import unittest
import zipfile

PATH = Path(__file__).resolve().parents[2] / "scripts/prepare_dev4_owner_pack.py"
spec = importlib.util.spec_from_file_location("dev4_pack_contract", PATH)
q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(q)


class OwnerPackContracts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        (self.source / "runtime").mkdir()
        (self.source / "runtime/original.bin").write_bytes(bytes(range(256)) * 31)
        (self.source / "довідка.txt").write_bytes("Незмінені оригінальні байти.\r\n".encode("utf-8"))
        self.deadline = time.monotonic() + 30
        self.expected = q.inventory(self.source, self.deadline)

    def tearDown(self):
        self.tmp.cleanup()

    def archive(self, name="pack.zip", rows=None, compression=zipfile.ZIP_DEFLATED):
        target = self.root / name
        with zipfile.ZipFile(target, "x", compression=compression) as archive:
            for relative, raw in (rows or [(name, (self.source / name).read_bytes()) for name in self.expected]):
                archive.writestr(relative, raw)
        return target

    def test_complete_seal_extract_move_preserves_every_original_byte(self):
        archive = self.root / "sealed.zip"
        result = q.write_archive(self.source, archive, self.expected, self.deadline)
        self.assertTrue(result["all_member_bytes_rechecked"])
        extracted = self.root / "extracted"
        q.extract_archive(archive, extracted, self.expected, self.deadline)
        moved = self.root / "moved"
        os.rename(extracted, moved)
        self.assertFalse(extracted.exists())
        self.assertEqual(q.inventory(moved, self.deadline), self.expected)
        self.assertEqual(q.inventory(self.source, self.deadline), self.expected)
        self.assertEqual(result["sha256"], hashlib.sha256(archive.read_bytes()).hexdigest())

    def test_tampered_same_size_member_is_refused(self):
        rows = [(name, (self.source / name).read_bytes()) for name in self.expected]
        name, raw = rows[0]
        rows[0] = name, bytes((raw[0] ^ 1,)) + raw[1:]
        with self.assertRaises(q.Refused):
            q.verify_archive(self.archive(rows=rows), self.expected, self.deadline)

    def test_duplicate_case_alias_is_refused(self):
        target = self.archive(rows=[("runtime/original.bin", b"x"), ("RUNTIME/original.bin", b"x")])
        pins = {key: {"bytes": 1, "sha256": hashlib.sha256(b"x").hexdigest()}
                for key in ("runtime/original.bin", "RUNTIME/original.bin")}
        with self.assertRaises(q.Refused):
            q.verify_archive(target, pins, self.deadline)

    def test_unlisted_member_is_refused(self):
        rows = [(name, (self.source / name).read_bytes()) for name in self.expected]
        rows.append(("extra.bin", b"unadmitted"))
        with self.assertRaises(q.Refused):
            q.verify_archive(self.archive(rows=rows), self.expected, self.deadline)

    def test_stored_member_cannot_replace_the_selected_archive_format(self):
        with self.assertRaises(q.Refused):
            q.verify_archive(self.archive(compression=zipfile.ZIP_STORED), self.expected, self.deadline)

    def test_manifest_extension_preserves_every_original_field_and_input_object(self):
        original = {"engine": "dordiai-voices", "files": {"runtime/original.bin": "a"*64},
                    "settings": {"python": "runtime/original.bin", "nested": {"mode": "original"}},
                    "private_origin": {"version": "synthetic"}}
        before = copy.deepcopy(original)
        after = q.extend_manifest(original, {"START_VOICES_UK.txt": "b"*64})
        self.assertEqual(original, before)
        self.assertEqual({key:value for key,value in after.items() if key != "files"},
                         {key:value for key,value in before.items() if key != "files"})
        self.assertEqual(after["files"], {**before["files"], "START_VOICES_UK.txt": "b"*64})

    def test_manifest_extension_refuses_original_or_case_alias_replacement(self):
        original = {"engine": "dordiai-voices", "files": {"runtime/original.bin": "a"*64}, "settings": {}}
        for name in ("runtime/original.bin", "RUNTIME/original.bin"):
            with self.subTest(name=name), self.assertRaises(q.Refused):
                q.extend_manifest(original, {name:"b"*64})

    def test_unsafe_archive_paths_are_refused(self):
        for name in ("../outside", "/absolute", "C:/absolute", "bad\\name", "a/../b", "a//b"):
            with self.subTest(name=name), self.assertRaises(q.Refused):
                q.checked_name(name)

    def test_invalid_manifest_digest_is_refused(self):
        for digest in ("", "a"*63, "G"*64, 1, None):
            with self.subTest(digest=digest), self.assertRaises(q.Refused):
                q.extend_manifest({"engine":"dordiai-voices","files":{}}, {"guide.txt":digest})

    def test_expired_deadline_refuses_before_archive_creation(self):
        target = self.root / "absent.zip"
        with self.assertRaises(q.Refused):
            q.write_archive(self.source, target, self.expected, time.monotonic()-1)
        self.assertFalse(target.exists())

    def test_extract_refuses_existing_destination_without_overwriting(self):
        destination = self.root / "existing"
        destination.mkdir()
        sentinel = destination / "sentinel"
        sentinel.write_bytes(b"retained")
        with self.assertRaises(q.Refused):
            q.extract_archive(self.archive(), destination, self.expected, self.deadline)
        self.assertEqual(sentinel.read_bytes(), b"retained")

    def test_archive_refuses_existing_output_without_overwriting(self):
        target = self.root / "existing.zip"
        target.write_bytes(b"retained")
        with self.assertRaises(q.Refused):
            q.write_archive(self.source, target, self.expected, self.deadline)
        self.assertEqual(target.read_bytes(), b"retained")

    def test_hardlinked_payload_is_refused(self):
        target = self.source / "runtime/original.bin"
        os.link(target, self.root / "outside-link.bin")
        with self.assertRaises(q.Refused):
            q.inventory(self.source, self.deadline)

    def test_modified_source_is_refused_before_sealing(self):
        (self.source / "довідка.txt").write_bytes(b"changed")
        target = self.root / "absent.zip"
        with self.assertRaises(q.Refused):
            q.write_archive(self.source, target, self.expected, self.deadline)
        self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
