"""Actual ordinary evidence files, including empty successful native stderr."""
import importlib.util
import json
from pathlib import Path
import os
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]

def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value

builder = load("_marian_delivery_builder_contract", "packaging/build_marian_owner_kit.py")
binder = load("_marian_delivery_evidence_contract", "scripts/qualification/marian_pair/retain_marian_owner_delivery.py")

class DeliveryEvidenceContracts(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="marian-ready-evidence-")
        self.addCleanup(temporary.cleanup)
        self.temporary = Path(temporary.name).resolve(strict=True)
        self.root = self.temporary / "evidence"
        self.root.mkdir()
        (self.root / "qualification.json").write_bytes(b"{}\n")
        (self.root / "setup-stderr.log").write_bytes(b"")
        (self.root / "setup-stdout.log").write_bytes(b"ordinary successful setup output\n")
        self.rows = {name: builder.row(self.root / name)
                     for name in ("setup-stderr.log", "setup-stdout.log")}

    def test_real_empty_stderr_is_preserved_with_its_exact_zero_byte_hash(self):
        before = {path.name: path.read_bytes() for path in self.root.iterdir()}
        result = binder.audit_files(builder, self.root, self.rows)
        self.assertEqual(result, self.rows)
        self.assertEqual(result["setup-stderr.log"]["bytes"], 0)
        self.assertEqual(result["setup-stderr.log"]["sha256"],
                         "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")
        self.assertEqual(before, {path.name: path.read_bytes() for path in self.root.iterdir()})

    def test_changed_log_bytes_or_declared_zero_size_are_refused(self):
        (self.root / "setup-stderr.log").write_bytes(b"unexpected error")
        with self.assertRaisesRegex(RuntimeError, "Native evidence bytes differ"):
            binder.audit_files(builder, self.root, self.rows)
        (self.root / "setup-stderr.log").write_bytes(b"")
        altered = json.loads(json.dumps(self.rows))
        altered["setup-stderr.log"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(RuntimeError, "Native evidence bytes differ"):
            binder.audit_files(builder, self.root, altered)

    def test_extra_or_missing_evidence_member_is_not_silently_ignored(self):
        extra = self.root / "unexpected.log"
        extra.write_bytes(b"")
        with self.assertRaisesRegex(RuntimeError, "full native evidence set changed"):
            binder.audit_files(builder, self.root, self.rows)
        extra.unlink()
        (self.root / "setup-stderr.log").unlink()
        with self.assertRaises(FileNotFoundError):
            binder.audit_files(builder, self.root, self.rows)

    def test_real_hardlinked_log_is_refused_even_when_its_bytes_match(self):
        os.link(self.root / "setup-stderr.log", self.temporary / "aliased.log")
        with self.assertRaisesRegex(RuntimeError, "Hard-linked"):
            binder.audit_files(builder, self.root, self.rows)

if __name__ == "__main__":
    unittest.main()
