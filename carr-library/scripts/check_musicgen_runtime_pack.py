"""Real archive roundtrip and refusal cases for the runtime retention boundary."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import package_windows_musicgen_runtime as pack


class RuntimePackTests(unittest.TestCase):
    def rows(self, root):
        source = root / "python.exe"
        source.write_bytes(b"exact candidate executable bytes\n")
        record = {"bytes": source.stat().st_size, "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
        rows = {"runtime/python.exe": record}
        manifest = {"schema": pack.PACK_SCHEMA, "files": rows}
        return {"runtime/python.exe": source}, rows, manifest

    def test_real_archive_roundtrip_preserves_exact_bytes_and_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources, rows, manifest = self.rows(root)
            archive = root / "runtime.zip"
            raw = pack.write_archive(archive, sources, rows, manifest)
            pack.verify_archive(archive, raw)
            with zipfile.ZipFile(archive) as stream:
                self.assertEqual(set(stream.namelist()), {"runtime/python.exe", "runtime-pack.json"})
                self.assertEqual(stream.read("runtime/python.exe"), sources["runtime/python.exe"].read_bytes())
                self.assertEqual(json.loads(stream.read("runtime-pack.json")), manifest)

    def test_changed_source_cannot_be_accepted_under_the_original_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources, rows, manifest = self.rows(root)
            sources["runtime/python.exe"].write_bytes(b"replacement not qualified\n")
            with self.assertRaisesRegex(ValueError, "qualified identity"):
                pack.write_archive(root / "runtime.zip", sources, rows, manifest)

    def test_alias_parent_and_windows_unsafe_names_are_rejected(self):
        record = {"bytes": 0, "sha256": hashlib.sha256(b"").hexdigest()}
        for rows in ({"runtime/A": record, "runtime/a": record},
                     {"runtime": record, "runtime/python.exe": record},
                     {"runtime/../escape": record}, {"runtime/CON.txt": record},
                     {"runtime/stream:payload": record}, {"runtime/trailing.": record}):
            with self.subTest(names=list(rows)), self.assertRaises(ValueError):
                pack.check_rows(rows)

    def test_another_consistent_manifest_cannot_reuse_the_inference_pass(self):
        observed = {"files": 3, "bytes": 1234, "manifest_sha256": "a" * 64}
        evidence = {"native_inference": {"inventory": dict(observed)},
                    "model_runtime_manifest": dict(observed)}
        self.assertEqual(pack.bind_qualified_inventory(observed, evidence), observed)
        changed = dict(observed, manifest_sha256="b" * 64)
        with self.assertRaisesRegex(ValueError, "qualified inference identity"):
            pack.bind_qualified_inventory(changed, evidence)
        evidence["model_runtime_manifest"] = changed
        with self.assertRaisesRegex(ValueError, "qualified inference identity"):
            pack.bind_qualified_inventory(observed, evidence)

    def test_a_valid_zip_with_an_unlisted_payload_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources, rows, manifest = self.rows(root)
            archive = root / "runtime.zip"
            raw = pack.write_archive(archive, sources, rows, manifest)
            with zipfile.ZipFile(archive, "a") as stream:
                stream.writestr("model-weights.bin", b"unexpected payload")
            with self.assertRaisesRegex(ValueError, "unlisted"):
                pack.verify_archive(archive, raw)


if __name__ == "__main__":
    unittest.main()
