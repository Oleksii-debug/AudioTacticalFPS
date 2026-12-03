"""Retained ZIP admission uses synthetic bytes; no native payload is executed."""
from contextlib import ExitStack
import hashlib
import importlib.util
import json
from pathlib import Path
import stat
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def load_module(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


materializer = load_module("_retained_musicgen_materializer", "scripts/materialize_musicgen_owner_kit.py")
setup = load_module("_retained_musicgen_setup", "packaging/setup_musicgen.py")


class RetainedMusicGenArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="synthetic-retained-musicgen-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.patches = ExitStack()
        self.addCleanup(self.patches.close)
        lock = b'{"synthetic_runtime":"never executed"}\n'
        self.patches.enter_context(patch.object(setup, "RUNTIME_LOCK_SHA", hashlib.sha256(lock).hexdigest()))
        self.payload = {
            "runtime/python.exe": b"synthetic interpreter; never executed",
            "runtime/python311.dll": b"synthetic library; never loaded",
            "runtime/LICENSE.txt": b"synthetic notice",
            "tools/setup_musicgen.py": Path(setup.__file__).read_bytes(),
            "source-lock.json": lock,
        }
        self.record = {
            "schema": setup.SCHEMA, "runtime_python": "runtime/python.exe",
            "runtime_python_version": "3.11.9", "audiocraft_revision": setup.AUDIOCRAFT_REVISION,
            "model_revision": setup.MODEL_REVISION, "text_encoder_revision": setup.T5_REVISION,
            "assets": [setup.asset_record(row) for row in setup.ASSETS],
            "files": {name: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                      for name, data in self.payload.items()},
            "install_files": sorted(name for name in self.payload if name.startswith("runtime/")),
        }
        self.number = 0

    def make_archive(self, *, members=None, raw_manifest=None):
        self.number += 1
        manifest = (json.dumps(self.record, sort_keys=True).encode("utf-8")
                    if raw_manifest is None else raw_manifest)
        rows = ([(name, data, stat.S_IFREG, zipfile.ZIP_STORED)
                 for name, data in self.payload.items()]
                + [("musicgen-kit.json", manifest, stat.S_IFREG, zipfile.ZIP_STORED)]
                if members is None else members(manifest))
        archive = self.root / ("synthetic-%d.zip" % self.number)
        with zipfile.ZipFile(archive, "x") as zipped:
            for name, data, mode, compression in rows:
                row = zipfile.ZipInfo(name)
                row.create_system = 3
                row.external_attr = (mode | 0o600) << 16
                row.compress_type = compression
                zipped.writestr(row, data)
        pins = dict(materializer.RETAINED_OWNER_KIT)
        pins.update(archive_bytes=archive.stat().st_size,
                    archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),
                    manifest_sha256=hashlib.sha256(manifest).hexdigest(),
                    files=len(rows), expanded_bytes=sum(len(row[1]) for row in rows))
        return archive, pins, manifest

    def original_members(self, manifest):
        return [(name, data, stat.S_IFREG, zipfile.ZIP_STORED)
                for name, data in self.payload.items()] + [
                    ("musicgen-kit.json", manifest, stat.S_IFREG, zipfile.ZIP_STORED)]

    def admit(self, archive, pins, *, tools=None, deadline=None):
        with patch.dict(materializer.RETAINED_OWNER_KIT, pins, clear=True):
            return materializer.retained_manifest(
                archive, archive.stat(), vars(setup) if tools is None else tools,
                deadline=time.monotonic() + 10 if deadline is None else deadline)

    def assert_metadata_removed(self):
        self.assertEqual(list(self.root.glob(".musicgen-manifest-*")), [])
        self.assertFalse((self.root / "runtime").exists())

    def test_complete_metadata_is_admitted_without_payload_execution_or_network(self):
        archive, pins, raw = self.make_archive()
        before = archive.read_bytes()
        with patch.object(subprocess, "Popen", side_effect=AssertionError("No payload execution")), \
                patch.object(setup, "opener", side_effect=AssertionError("No acquisition")):
            record, checksum, returned = self.admit(archive, pins)
        self.assertEqual(record, self.record)
        self.assertEqual(checksum, hashlib.sha256(raw).hexdigest())
        self.assertEqual(returned, raw)
        self.assertEqual(archive.read_bytes(), before)
        self.assert_metadata_removed()

    def test_wrong_archive_size_and_expired_deadline_fail_before_zip_parsing(self):
        archive, pins, _ = self.make_archive()
        for change in ("size", "deadline"):
            with self.subTest(change=change), \
                    patch.object(zipfile, "ZipFile", side_effect=AssertionError("ZIP must not open")):
                selected = dict(pins)
                if change == "size":
                    selected["archive_bytes"] += 1
                with self.assertRaises(ValueError):
                    self.admit(archive, selected, deadline=0 if change == "deadline" else None)
        self.assert_metadata_removed()

    def test_manifest_checksum_is_bound_before_parser_use(self):
        archive, pins, _ = self.make_archive()
        pins["manifest_sha256"] = "0" * 64
        with patch.object(setup, "kit_record", side_effect=AssertionError("Parser must not run")):
            with self.assertRaisesRegex(ValueError, "qualified identity"):
                self.admit(archive, pins)
        self.assert_metadata_removed()

    def test_case_collisions_and_missing_manifest_are_rejected(self):
        for change in ("case", "missing"):
            with self.subTest(change=change):
                def rows(raw):
                    values = self.original_members(raw)
                    if change == "case":
                        values.append(("RUNTIME/PYTHON.EXE", b"duplicate", stat.S_IFREG, zipfile.ZIP_STORED))
                    else:
                        values = [row for row in values if row[0] != "musicgen-kit.json"]
                    return values
                archive, pins, _ = self.make_archive(members=rows)
                with self.assertRaises(ValueError):
                    self.admit(archive, pins)
                self.assert_metadata_removed()

    def test_manifest_byte_bound_is_checked_before_parser_use(self):
        archive, pins, raw = self.make_archive()
        tools = dict(vars(setup))
        tools["MAX_JSON"] = len(raw) - 1
        with self.assertRaisesRegex(ValueError, "byte bound"):
            self.admit(archive, pins, tools=tools)
        self.assert_metadata_removed()

    def test_duplicate_json_keys_are_rejected_and_metadata_stage_is_removed(self):
        raw = b'{"schema":"duplicate",' + json.dumps(self.record).encode("utf-8")[1:]
        archive, pins, _ = self.make_archive(raw_manifest=raw)
        with self.assertRaises(ValueError):
            self.admit(archive, pins)
        self.assert_metadata_removed()

    def test_changed_fixed_model_revision_is_rejected_by_original_parser(self):
        self.record["model_revision"] = "0" * 40
        archive, pins, _ = self.make_archive()
        with self.assertRaisesRegex(ValueError, "fixed reviewed"):
            self.admit(archive, pins)
        self.assert_metadata_removed()

    def test_changed_runtime_lock_or_setup_identity_is_rejected_by_original_parser(self):
        for name in ("source-lock.json", "tools/setup_musicgen.py"):
            with self.subTest(name=name):
                original = self.record["files"][name]["sha256"]
                self.record["files"][name]["sha256"] = "0" * 64
                archive, pins, _ = self.make_archive()
                with self.assertRaises(ValueError):
                    self.admit(archive, pins)
                self.record["files"][name]["sha256"] = original
                self.assert_metadata_removed()

    def test_inventory_count_and_expanded_size_are_bound_to_qualification(self):
        archive, pins, _ = self.make_archive()
        for field in ("files", "expanded_bytes"):
            with self.subTest(field=field):
                changed = dict(pins)
                changed[field] += 1
                with self.assertRaises(ValueError):
                    self.admit(archive, changed)
                self.assert_metadata_removed()

    def test_same_count_replaced_member_cannot_escape_manifest_membership(self):
        def rows(raw):
            values = self.original_members(raw)
            first = values[0]
            values[0] = ("runtime/unreviewed.exe", first[1], first[2], first[3])
            return values
        archive, pins, _ = self.make_archive(members=rows)
        with self.assertRaisesRegex(ValueError, "sealed manifest inventory"):
            self.admit(archive, pins)
        self.assert_metadata_removed()

    def test_member_type_compression_and_declared_size_are_not_inferred_from_manifest(self):
        for change in ("symlink", "compression", "size"):
            with self.subTest(change=change):
                def rows(raw):
                    values = self.original_members(raw)
                    name, data, mode, compression = values[0]
                    if change == "symlink":
                        mode = stat.S_IFLNK
                    elif change == "compression":
                        compression = zipfile.ZIP_BZIP2
                    else:
                        data += b"unreviewed bytes"
                    values[0] = name, data, mode, compression
                    return values
                archive, pins, _ = self.make_archive(members=rows)
                if change == "size":
                    pins["expanded_bytes"] = sum(row["bytes"] for row in self.record["files"].values()) \
                        + len(json.dumps(self.record, sort_keys=True).encode("utf-8"))
                with self.assertRaisesRegex(ValueError, "unadmitted type, compression, name or size"):
                    self.admit(archive, pins)
                self.assert_metadata_removed()

    def test_traversal_in_manifest_is_rejected_without_extraction(self):
        self.payload["../outside.txt"] = b"untrusted bytes"
        self.record["files"]["../outside.txt"] = {
            "bytes": len(self.payload["../outside.txt"]),
            "sha256": hashlib.sha256(self.payload["../outside.txt"]).hexdigest(),
        }
        archive, pins, _ = self.make_archive()
        with self.assertRaises(ValueError):
            self.admit(archive, pins)
        self.assert_metadata_removed()
        self.assertFalse((self.root.parent / "outside.txt").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
