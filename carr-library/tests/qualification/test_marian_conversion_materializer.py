"""Data-only real-ZIP contracts for the private Marian conversion materializer."""
from __future__ import annotations
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


b = load("marian_conversion_test_packager", ROOT / "packaging/build_marian_owner_kit.py")
m = load("marian_conversion_materializer_contracts",
         ROOT / "scripts/qualification/marian_pair/extract_marian_conversion.py")


class MaterializerContracts(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="marian-input-zip-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve(strict=True)
        self.assets = self.root / "assets"
        self.assets.mkdir()
        self.source = self.root / "source"
        self.source.mkdir()
        self.payloads = {
            "models/en-uk/ct2/model.bin": b"synthetic direction one",
            "models/uk-en/ct2/model.bin": b"synthetic direction two",
            "runtime-wheels/synthetic.whl": b"data-only synthetic wheel",
            "metadata/marian-input-metadata.json": b'{"synthetic":true}\n',
            "evidence/conversion-en-uk.json": b"{}\n",
            "evidence/empty.log": b"",
        }
        for name, raw in self.payloads.items():
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        self.archive = self.assets / m.ARCHIVE_NAME
        rows = b.inventory(self.source)
        b.make_archive(self.source, rows, self.archive)
        self.qualification = {
            "schema": "resonance-marian-conversion-qualification/1", "status": "PASS",
            "application": {"repository": m.REPOSITORY, "commit": m.APP, "tree": m.TREE},
            "official_metadata_sha256": b.METADATA_SHA,
            "metadata_contract": {"sha256": b.CONTRACT_SHA},
            "apache_license": {"sha256": b.APACHE_SHA},
            "source_gate": {"test_count": 72, "failed": 0, "skipped": 0},
            "linguistic_quality": "NOT_EVALUATED", "windows_native": "NOT_RUN",
            "converter": {"blob": m.CONVERTER, "safe_weights_only": True,
                "both_directions": "PASS", "original_inputs_before_after": "IDENTICAL",
                "installed_before_after": "ALL_ORIGINAL_WHEEL_BYTES_IDENTICAL",
                "original_long_source_tokenizer": "PASS_NO_INFERENCE"},
            "archive": {"file": m.ARCHIVE_NAME, **b.row(self.archive),
                "full_crc_hash_readback": True, "same_volume_closed_move": True,
                "files": [{"path": name, **row} for name, row in sorted(rows.items())]},
        }
        self.qualification_path = self.assets / m.QUALIFICATION_NAME
        self.receipt_path = self.root / "input-reader.json"
        self.args = SimpleNamespace(qualification_commit="a" * 40,
            input_receipt=self.receipt_path, output=self.root / "converted-inputs")
        self.receipt = {"schema": 2, "status": "PASS", "repository": m.REPOSITORY,
            "engine": "marian-conversion", "input_provenance_application": m.APP,
            "consuming_application": m.APP, "input_provenance_tree": m.TREE,
            "consuming_application_tree": m.TREE, "qualification_commit": self.args.qualification_commit,
            "anonymous_draft_asset_denial": "PASS", "private_payload_execution": "NOT_RUN",
            "input_contract_sha256": "b" * 64, "inputs": {}}
        self.reseal()

    def reseal(self):
        self.qualification_path.write_bytes(b.encoded(self.qualification))
        self.receipt["inputs"] = {
            key: {"id": index, "name": path.name, "path": str(path), **b.row(path)}
            for index, (key, path) in enumerate(
                (("archive", self.archive), ("conversion", self.qualification_path)), 1)}
        self.receipt_path.write_bytes(b.encoded(self.receipt))
        self.args.input_receipt_sha256 = b.digest(self.receipt_path)

    def admitted_stub(self, root, digest):
        self.assertEqual(self.receipt["inputs"]["conversion"]["sha256"], digest)
        self.assertEqual(self.qualification_path.read_bytes(),
                         (root / "conversion-qualification.json").read_bytes())
        for name, raw in self.payloads.items():
            self.assertEqual(raw, (root / name).read_bytes())
        return {"synthetic_admission": True, "qualification_sha256": digest}

    def materialize(self):
        with patch.object(b, "admitted_conversion", side_effect=self.admitted_stub) as admitted:
            value = m.materialize(b, self.args)
            self.assertEqual(2, admitted.call_count)
            return value

    def test_complete_crc_checked_archive_and_raw_qualification_publish_unchanged(self):
        originals = {path.name: path.read_bytes() for path in self.assets.iterdir()}
        result = self.materialize()
        self.assertEqual("PASS", result["status"])
        self.assertEqual("NOT_RUN", result["payload_execution"])
        self.assertEqual(len(self.payloads) + 1, len(result["files"]))
        self.assertEqual(0, result["files"]["evidence/empty.log"]["bytes"])
        self.assertEqual(originals, {path.name: path.read_bytes() for path in self.assets.iterdir()})
        self.assertEqual([], list(self.root.glob("converted-inputs.partial-*")))
        self.assertEqual(b.inventory(self.args.output), result["files"])

    def test_reader_digest_mismatch_refuses_before_payload_admission(self):
        self.args.input_receipt_sha256 = "0" * 64
        with patch.object(b, "admitted_conversion", side_effect=AssertionError("must not admit")):
            with self.assertRaisesRegex(RuntimeError, "private-reader receipt"):
                m.materialize(b, self.args)
        self.assertFalse(self.args.output.exists())

    def test_input_provenance_or_missing_asset_refuses(self):
        original = copy.deepcopy(self.receipt)
        for change in ("donor", "tree", "missing"):
            self.receipt = copy.deepcopy(original)
            if change == "donor":
                self.receipt["input_provenance_application"] = "0" * 40
            elif change == "tree":
                self.receipt["consuming_application_tree"] = "0" * 40
            else:
                self.receipt["inputs"].pop("archive")
            self.receipt_path.write_bytes(b.encoded(self.receipt))
            self.args.input_receipt_sha256 = b.digest(self.receipt_path)
            with self.subTest(change=change), self.assertRaisesRegex(RuntimeError, "private input admission"):
                m.materialize(b, self.args)
        self.assertFalse(self.args.output.exists())

    def test_long_source_or_safe_loading_gate_cannot_be_relabelled(self):
        original = copy.deepcopy(self.qualification)
        for field, value in (("safe_weights_only", False),
                             ("original_long_source_tokenizer", "NOT_RUN"),
                             ("both_directions", "NOT_RUN")):
            self.qualification = copy.deepcopy(original)
            self.qualification["converter"][field] = value
            self.reseal()
            with self.subTest(field=field), self.assertRaisesRegex(RuntimeError, "safe conversion"):
                m.materialize(b, self.args)
        self.assertFalse(self.args.output.exists())

    def test_unlisted_or_foreign_zip_members_refuse_before_output(self):
        with zipfile.ZipFile(self.archive, "a") as archive:
            archive.writestr("foreign.py", b"never imported")
        self.qualification["archive"].update(b.row(self.archive))
        self.reseal()
        with self.assertRaisesRegex(RuntimeError, "member set"):
            m.materialize(b, self.args)
        self.qualification["archive"]["files"].append({
            "path": "foreign.py", "bytes": 14, "sha256": hashlib.sha256(b"never imported").hexdigest()})
        self.reseal()
        with self.assertRaisesRegex(RuntimeError, "foreign conversion"):
            m.materialize(b, self.args)
        self.assertFalse(self.args.output.exists())

    def test_symbolic_link_member_refuses_before_stage_or_output(self):
        changed = self.assets / "changed.zip"
        with zipfile.ZipFile(changed, "x") as archive:
            for name, raw in self.payloads.items():
                info = zipfile.ZipInfo(name)
                info.create_system = 3
                info.external_attr = ((stat.S_IFLNK if name.endswith("empty.log") else stat.S_IFREG) | 0o644) << 16
                archive.writestr(info, raw)
        self.archive.unlink()
        changed.rename(self.archive)
        self.qualification["archive"].update(b.row(self.archive))
        self.reseal()
        with self.assertRaisesRegex(RuntimeError, "Unsafe archive"):
            m.materialize(b, self.args)
        self.assertFalse(self.args.output.exists())
        self.assertEqual([], list(self.root.glob("converted-inputs.partial-*")))

    def test_existing_destination_remains_untouched(self):
        self.args.output.mkdir()
        marker = self.args.output / "owner.txt"
        marker.write_bytes(b"existing owner data")
        with self.assertRaisesRegex(RuntimeError, "new directory"):
            m.materialize(b, self.args)
        self.assertEqual(b"existing owner data", marker.read_bytes())

    def test_payload_admission_failure_removes_only_owned_stage(self):
        originals = {path.name: path.read_bytes() for path in self.assets.iterdir()}
        with patch.object(b, "admitted_conversion", side_effect=RuntimeError("synthetic complete admission refusal")):
            with self.assertRaisesRegex(RuntimeError, "complete admission refusal"):
                m.materialize(b, self.args)
        self.assertFalse(self.args.output.exists())
        self.assertEqual([], list(self.root.glob("converted-inputs.partial-*")))
        self.assertEqual(originals, {path.name: path.read_bytes() for path in self.assets.iterdir()})


if __name__ == "__main__":
    unittest.main()
