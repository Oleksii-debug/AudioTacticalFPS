"""Bounded original-part and Windows version-resource contracts; no owner assets."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("dev4_full_metadata_contract",
    ROOT / "scripts/inspect_dev4_owner_runtime.py")
inspect = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inspect)


class Dev4RuntimeMetadataContracts(unittest.TestCase):
    @staticmethod
    def part(path, values, compression=zipfile.ZIP_STORED):
        with zipfile.ZipFile(path, "w", compression=compression) as archive:
            for name, raw in values:
                archive.writestr(name, raw)

    @staticmethod
    def candidate():
        return {"engine": "dordiai-voices", "files": {
            "runtime/python.exe": "a" * 64, "worker.py": "b" * 64, "catalog.json": "c" * 64},
            "settings": {"python": "runtime/python.exe", "worker": "worker.py", "catalog": "catalog.json"}}

    def test_four_original_part_contract_is_closed(self):
        self.assertEqual(len(inspect.PARTS), 4)
        self.assertEqual(inspect.PART_BYTES * 4, inspect.ADDON_BYTES)
        self.assertEqual(inspect.ADDON_BYTES, 1767223748)
        self.assertEqual(inspect.ADDON_SHA, "b80f0f2a428ba097b37437ccfd028ce41630b73fd92c5cfa9539da1b08a1b90e")
        self.assertEqual(len(inspect.ADMITTED["files"]), 6)
        self.assertEqual(inspect.ADMITTED["release"]["asset_count"], 8)

    def test_stored_raw_member_is_appended_not_the_outer_zip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "part.zip"
            self.part(path, [("one.part", b"abcde")])
            target, whole = io.BytesIO(b""), hashlib.sha256()
            result = inspect.append_part(path, target, whole, time.monotonic() + 5, 5)
            self.assertEqual(target.getvalue(), b"abcde")
            self.assertEqual(result["bytes"], 5)
            self.assertEqual(result["sha256"], hashlib.sha256(b"abcde").hexdigest())
            self.assertEqual(whole.hexdigest(), result["sha256"])

    def test_extra_directory_compressed_and_wrong_length_parts_are_refused(self):
        cases = [
            ([("a", b"a"), ("b", b"b")], zipfile.ZIP_STORED, 1),
            ([("folder/", b"")], zipfile.ZIP_STORED, 0),
            ([("a", b"abc")], zipfile.ZIP_DEFLATED, 3),
            ([("a", b"abc")], zipfile.ZIP_STORED, 4),
            ([("../a", b"abc")], zipfile.ZIP_STORED, 3),
        ]
        with tempfile.TemporaryDirectory() as directory:
            for index, (values, compression, expected) in enumerate(cases):
                with self.subTest(case=index):
                    path = Path(directory) / (str(index) + ".zip")
                    self.part(path, values, compression)
                    target = io.BytesIO()
                    with self.assertRaises(inspect.Refused):
                        inspect.append_part(path, target, hashlib.sha256(), time.monotonic() + 5, expected)
                    self.assertEqual(target.getvalue(), b"")

    def test_corrupt_crc_never_returns_a_verified_part(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "part.zip"
            self.part(path, [("one.part", b"UNIQUE_PART_BYTES")])
            raw = path.read_bytes()
            self.assertEqual(raw.count(b"UNIQUE_PART_BYTES"), 1)
            path.write_bytes(raw.replace(b"UNIQUE_PART_BYTES", b"UNIQUE_PART_BYTE!"))
            with self.assertRaises(zipfile.BadZipFile):
                inspect.append_part(path, io.BytesIO(), hashlib.sha256(), time.monotonic() + 5, 17)

    def test_candidate_requires_exact_duplicate_documents_and_admitted_paths(self):
        candidate = self.candidate()
        self.assertEqual(inspect.candidate_documents([candidate, {"candidate_manifest": copy.deepcopy(candidate)}]),
                         candidate)
        for field, value in (("python", "elsewhere.exe"), ("worker", "../worker.py")):
            changed = copy.deepcopy(candidate)
            changed["settings"][field] = value
            with self.subTest(field=field), self.assertRaises(inspect.Refused):
                inspect.candidate_documents([changed])
        changed = copy.deepcopy(candidate)
        changed["files"]["worker.py"] = "not-a-digest"
        with self.assertRaises(inspect.Refused):
            inspect.candidate_documents([changed])

    def test_candidate_ambiguity_and_case_aliases_are_refused(self):
        first = self.candidate()
        second = copy.deepcopy(first)
        second["files"]["worker.py"] = "d" * 64
        with self.assertRaises(inspect.Refused):
            inspect.candidate_documents([first, {"candidate_manifest": second}])
        alias = copy.deepcopy(first)
        alias["files"]["WORKER.py"] = "b" * 64
        with self.assertRaises(inspect.Refused):
            inspect.candidate_documents([alias])
        with self.assertRaises(inspect.Refused):
            inspect.candidate_documents([{}])

    def test_worker_ast_never_executes_or_projects_arbitrary_literals(self):
        raw = b"raise RuntimeError('PRIVATE_SENTINEL')\ndef launch(request):\n    return '--stream'\n"
        result = inspect.worker_metadata(raw)
        self.assertEqual(result["status"], "HOST_AST_READ")
        self.assertEqual(result["source_execution"], "NOT_RUN")
        self.assertEqual(result["literal_cli_switches"], ["--stream"])
        self.assertEqual(result["functions"][0]["arguments"], ["request"])
        self.assertNotIn("PRIVATE_SENTINEL", json.dumps(result))
        self.assertEqual(result["sha256"], hashlib.sha256(raw).hexdigest())

    def test_unavailable_host_grammar_is_reported_without_execution(self):
        raw = b"type Item = list[int]\n"
        result = inspect.worker_metadata(raw)
        self.assertEqual(sys.version_info[:2], (3, 11))
        self.assertEqual(result["status"], "HOST_GRAMMAR_UNAVAILABLE")
        self.assertEqual(result["source_execution"], "NOT_RUN")
        self.assertEqual(result["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertNotIn("functions", result)

    def test_real_host_version_resource_is_read_as_data(self):
        self.assertEqual(sys.platform, "win32")
        self.assertEqual(sys.version_info[:3], (3, 11, 9))
        result = inspect.pe_version(Path(sys.executable))
        self.assertEqual(result["status"], "PE_VERSION_RESOURCE_READ")
        self.assertEqual(result["payload_execution"], "NOT_RUN")
        self.assertTrue(any(row["field"] == "ProductVersion" and row["value"] == "3.11.9"
                            for row in result["strings"]))

    def test_streamed_file_hash_rejects_a_real_late_change(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data.bin"
            path.write_bytes(b"abcd")
            self.assertEqual(inspect.sha_file(path, time.monotonic() + 5),
                             (hashlib.sha256(b"abcd").hexdigest(), 4))
            changed = False
            def advance():
                nonlocal changed
                if not changed:
                    changed = True
                    with path.open("ab") as output:
                        output.write(b"late")
                return 0
            with mock.patch.object(inspect, "time", SimpleNamespace(monotonic=advance)):
                with self.assertRaises(inspect.Refused):
                    inspect.sha_file(path, 5)

    @staticmethod
    def addon_fixture(path):
        host = Path(sys.executable).read_bytes()
        release = json.dumps({"format_version": 1, "version": "0.13.1-dev.4"}).encode()
        raw = {"runtime/python.exe": host, "runtime/pythonw.exe": host, "runtime/python314.dll": host,
               "worker.py": b"raise RuntimeError('NEVER_EXECUTE')\ndef stream(request):\n    return '--stream'\n",
               "catalog.json": b'{"version":1}', "dordiai-release.json": release}
        candidate = {"engine": "dordiai-voices", "files": {
            name: hashlib.sha256(value).hexdigest() for name, value in raw.items()},
            "settings": {"python": "runtime/python.exe", "worker": "worker.py", "catalog": "catalog.json"}}
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, value in raw.items():
                archive.writestr("root/" + name, value)
        return candidate, {"bytes": len(release), "sha256": hashlib.sha256(release).hexdigest()}

    def test_complete_small_inventory_and_three_pe_metadata_copies(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "addon.zip"
            candidate, release = self.addon_fixture(path)
            with mock.patch.object(inspect, "ADDON_MEMBERS", 6):
                result = inspect.inspect_addon(path, candidate, release, root, time.monotonic() + 30)
            self.assertEqual(result["member_count"], 6)
            self.assertTrue(result["candidate_all_required_file_hashes_match"])
            self.assertEqual(result["candidate_required_files"], 6)
            self.assertEqual(result["selected_pe_metadata_copies"], 3)
            self.assertFalse(result["archive_members_executed"])
            self.assertFalse(result["full_archive_extraction"])
            self.assertEqual(len(list((root / "selected-pe-metadata").iterdir())), 3)
            self.assertFalse((root / "root").exists())
            self.assertNotIn("NEVER_EXECUTE", json.dumps(result))

    def test_manifest_changed_member_or_missing_member_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "addon.zip"
            candidate, release = self.addon_fixture(path)
            for mode in ("changed", "missing"):
                current = copy.deepcopy(candidate)
                if mode == "changed":
                    current["files"]["worker.py"] = "e" * 64
                else:
                    current["files"]["missing.bin"] = "e" * 64
                with self.subTest(mode=mode), mock.patch.object(inspect, "ADDON_MEMBERS", 6):
                    with self.assertRaises(inspect.Refused):
                        inspect.inspect_addon(path, current, release, root, time.monotonic() + 30)


if __name__ == "__main__":
    unittest.main()
