"""Source-only rejection controls for exact CORE reuse and wrapper evidence.

These filesystem/structured-record checks do not claim native installation.
The unchanged full native lifecycle and visible NVDA16 remain separate gates.
"""
import copy
import hashlib
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def loaded(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


subject = loaded("progress_rebuild_contracts", ROOT / "scripts/rebuild_standard_setup_progress.py")
original = loaded("progress_original_retention_fixture", ROOT / "tests/packaging/test_setup_owner_retention.py")


class StandardSetupProgressRebuildContracts(unittest.TestCase):
    def test_complete_binary_unicode_and_empty_logs_roundtrip_without_source_changes(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            payload, empty = root / "payload.bin", root / "empty.log"
            raw = bytes(range(256)) * 257
            payload.write_bytes(raw)
            empty.write_bytes(b"")
            target = root / "evidence.zip"
            before = (payload.read_bytes(), empty.read_bytes())
            actual = subject.pack_checked(target, {"core/Україна Ω.bin": payload,
                                                   "native/empty.log": empty}, len(raw))
            self.assertEqual(actual["core/Україна Ω.bin"],
                             {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()})
            self.assertEqual(actual["native/empty.log"],
                             {"bytes": 0, "sha256": hashlib.sha256(b"").hexdigest()})
            with zipfile.ZipFile(target) as archive:
                self.assertEqual(set(archive.namelist()), set(actual))
                self.assertEqual(archive.read("core/Україна Ω.bin"), raw)
                self.assertEqual(archive.read("native/empty.log"), b"")
            self.assertEqual((payload.read_bytes(), empty.read_bytes()), before)

    def test_traversal_aliases_and_capacity_refuse_before_archive_creation(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "safe.bin"
            source.write_bytes(b"exact")
            bad_names = ("../escape", "/absolute", "a/../escape", "a//b",
                         r"a\b", "C:stream", "bad\x00tail", "")
            for number, name in enumerate(bad_names):
                with self.subTest(name=repr(name)):
                    target = root / ("unsafe-" + str(number) + ".zip")
                    with self.assertRaises(ValueError):
                        subject.pack_checked(target, {name: source}, 100)
                    self.assertFalse(target.exists())
            target = root / "case-alias.zip"
            with self.assertRaises(ValueError):
                subject.pack_checked(target, {"Same": source, "same": source}, 100)
            self.assertFalse(target.exists())
            target = root / "oversized.zip"
            with self.assertRaises(ValueError):
                subject.pack_checked(target, {"safe": source}, 4)
            self.assertFalse(target.exists())
            with self.assertRaisesRegex(ValueError, "traversal"):
                subject.ordinary(root / "nested" / ".." / "safe.bin")
            self.assertEqual(source.read_bytes(), b"exact")

    def test_source_mutation_during_real_archive_write_cannot_produce_acceptance(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.txt"
            source.write_bytes(b"original content")
            target = root / "changed.zip"
            original_write = zipfile.ZipFile.write

            def write_then_change(archive, filename, arcname=None, *args, **kwargs):
                result = original_write(archive, filename, arcname, *args, **kwargs)
                Path(filename).write_bytes(b"changed during archival")
                return result

            with patch.object(zipfile.ZipFile, "write", write_then_change):
                with self.assertRaisesRegex(ValueError, "changed during archival"):
                    subject.pack_checked(target, {"source.txt": source}, 100)
            self.assertEqual(source.read_bytes(), b"changed during archival")

    def test_original_core_proof_is_carried_but_old_or_unqualified_setup_cannot_be_relabelled(self):
        def fixture():
            build, lifecycle, delivery, manifest, proof = copy.deepcopy(original.fixture())
            for record in (build, lifecycle, delivery, manifest, proof):
                record["source_commit"] = subject.APP
                if "source_tree" in record:
                    record["source_tree"] = subject.APP_TREE
                if "bundle_manifest_sha256" in record:
                    record["bundle_manifest_sha256"] = subject.MANIFEST_SHA256
                if "prior_full_platform_manifest_sha256" in record:
                    record["prior_full_platform_manifest_sha256"] = subject.MANIFEST_SHA256
            proof.update(required_runtime_files=475, payload_files=547)
            retained = {"bundle_manifest_sha256": subject.MANIFEST_SHA256,
                        "original": {"source_wheel": copy.deepcopy(proof)}}
            return [build, lifecycle, retained, manifest, delivery, proof]

        values = fixture()
        before = copy.deepcopy(values)
        subject.successor_bindings(*values, original.retention)
        self.assertEqual(values, before)
        for variant in ("same-old-executable", "missing-repair", "incomplete-original-proof",
                        "different-original-wheel", "wrong-complete-manifest", "signed-claim"):
            with self.subTest(variant=variant):
                values = fixture()
                build, lifecycle, retained, manifest, delivery, proof = values
                if variant == "same-old-executable":
                    build["setup_sha256"] = lifecycle["setup_sha256"] = subject.INPUTS["setup"]["sha256"]
                elif variant == "missing-repair":
                    lifecycle["actual_repair"] = False
                elif variant == "incomplete-original-proof":
                    proof["required_runtime_files"] = 474
                elif variant == "different-original-wheel":
                    retained["original"]["source_wheel"]["wheel_sha256"] = "f" * 64
                elif variant == "wrong-complete-manifest":
                    retained["bundle_manifest_sha256"] = "f" * 64
                else:
                    lifecycle["authenticode_verified"] = True
                with self.assertRaises(ValueError):
                    subject.successor_bindings(*values, original.retention)


if __name__ == "__main__":
    unittest.main()
