"""Real-file packaging contracts for the separately owned Marian pair."""
from __future__ import annotations
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import warnings
import zipfile

PROJECT = Path(__file__).resolve().parents[2]
BUILDER = PROJECT / "packaging/build_marian_owner_kit.py"
SPEC = importlib.util.spec_from_file_location("marian_packager_contract_target", BUILDER)
assert SPEC is not None and SPEC.loader is not None
b = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(b)


class OwnerKitContracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve(strict=True)

    def put(self, relative, raw):
        target = self.root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        return target

    def kit(self):
        root = self.root / "kit"
        root.mkdir()
        for index in range(12):
            target = root / ("file-%02d.txt" % index)
            target.write_bytes(b"" if index == 0 else ("payload-%d\n" % index).encode())
        value = {"schema": "resonance-marian-owner-kit/1", "engine": b.ENGINE,
                 "model": b.MODEL, "protocol": b.PROTOCOL, "endpoint": b.ENDPOINT,
                 "complete_model_runtime_included": True, "files": b.inventory(root)}
        (root / b.KIT_MANIFEST).write_bytes(b.encoded(value))
        return root, b.verify_kit(root)[1]

    def direction(self, direction="en-uk"):
        root = self.root / ("input-" + direction)
        model = root / "models" / direction
        (root / "evidence").mkdir(parents=True)
        model.mkdir(parents=True)
        fixed = b.MODEL_PAIR[direction]
        original = {}
        inputs = {}
        names = ("README.md", "config.json", "generation_config.json", "source.spm",
                 "target.spm", "vocab.json", "tokenizer_config.json")
        for name in names:
            raw = ("synthetic original " + direction + "/" + name + "\n").encode()
            path = model / "tokenizer" / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(raw)
            measured = b.row(path)
            original[name] = {"kind": "sha256", "bytes": measured["bytes"], "digest": measured["sha256"]}
            inputs[name] = dict(measured, git_blob="a" * 40)
        original["pytorch_model.bin"] = {"kind": "sha256", "bytes": 305081481,
                                       "digest": fixed["source_weight_sha256"]}
        inputs["pytorch_model.bin"] = {"bytes": 305081481,
            "sha256": fixed["source_weight_sha256"], "git_blob": "b" * 40}
        ct2 = model / "ct2"
        ct2.mkdir()
        (ct2 / "model.bin").write_bytes(b"synthetic converted weights")
        (ct2 / "config.json").write_bytes(b'{"decoder_start_token":"</s>"}\n')
        converted = {name: dict(b.row(ct2 / name), git_blob="c" * 40)
                     for name in ("model.bin", "config.json")}
        notices = model / "notices"
        notices.mkdir()
        apache = PROJECT / "scripts/qualification/marian_pair/APACHE-2.0.txt"
        (notices / "APACHE-2.0.txt").write_bytes(apache.read_bytes())
        (notices / "MODEL-CARD.md").write_bytes((model / "tokenizer/README.md").read_bytes())
        contract_identity = {"bytes": 1234, "sha256": b.CONTRACT_SHA, "git_blob": "d" * 40}
        license_identity = dict(b.row(notices / "APACHE-2.0.txt"), git_blob="e" * 40)
        provenance = {"schema": "resonance-marian-converted-direction/1",
                      "direction": direction, "repository": fixed["repository"],
                      "revision": fixed["revision"],
                      "source_weight_sha256": fixed["source_weight_sha256"],
                      "original_inputs": inputs, "converted_files": converted,
                      "metadata_contract": contract_identity, "apache_license": license_identity}
        (model / "provenance.json").write_bytes(b.encoded(provenance))
        record = {"status": "PASS", "conversion": "PASS", "direction": direction,
                  "upstream_repository": fixed["repository"], "upstream_revision": fixed["revision"],
                  "quantization": "int8", "inference": "NOT_RUN", "quality": "NOT_EVALUATED",
                  "generation_equivalence": "NOT_CLAIMED", "metadata_contract": contract_identity,
                  "apache_license": license_identity, "inputs_before": inputs,
                  "inputs_after": copy.deepcopy(inputs), "converted_files": converted,
                  "delivered_files": {name: dict(row, git_blob="f" * 40)
                                      for name, row in b.inventory(model).items()},
                  "loading": [
                      {"kind": "model", "class": "MarianMTModel", "weights_only": True,
                       "local_files_only": True, "trust_remote_code": False,
                       "use_safetensors": False, "dtype": "float32"},
                      {"kind": "tokenizer", "class": "MarianTokenizer", "local_files_only": True,
                       "trust_remote_code": False, "use_fast": False}]}
        receipt = root / "evidence" / ("conversion-" + direction + ".json")
        receipt.write_bytes(b.encoded(record))
        return root, model, receipt, record, {"models": {direction: {"files": original}}}

    def test_empty_package_initializer_is_exact_but_wrong_empty_hash_refuses(self):
        path = self.put("site/pkg/__init__.py", b"")
        expected = {"bytes": 0, "sha256": hashlib.sha256(b"").hexdigest()}
        self.assertEqual(b.check_row(path, expected), expected)
        with self.assertRaises(RuntimeError):
            b.check_row(path, {"bytes": 0, "sha256": "0" * 64})
        with self.assertRaises(RuntimeError):
            b.check_row(path, expected, empty=False)

    def test_real_hardlink_refuses_before_copy(self):
        source = self.put("source.bin", b"source")
        linked = self.root / "linked.bin"
        os.link(source, linked)
        with self.assertRaises(RuntimeError):
            b.copy_exact(source, self.root / "copied.bin",
                         {"bytes": 6, "sha256": hashlib.sha256(b"source").hexdigest()})
        self.assertFalse((self.root / "copied.bin").exists())

    def test_windows_unsafe_members_refuse(self):
        for name in ("../outside", "/absolute", "a\\b", "a:b", "NUL.txt", "x/COM1",
                     "x/../y", "x//y", "x./y", "x /y", "x/\0bad", "a\nb"):
            with self.subTest(name=name), self.assertRaises(RuntimeError):
                b.relative(name)
        self.assertEqual(b.relative("site/package/__init__.py"), "site/package/__init__.py")

    def test_real_archive_complete_thirteen_members_and_empty_file_roundtrip(self):
        root, expected = self.kit()
        archive = self.root / "kit.zip"
        identity = b.make_archive(root, expected, archive)
        extracted = self.root / "extracted"
        self.assertEqual(b.extract_kit(archive, expected, extracted), identity)
        self.assertEqual(b.verify_kit(extracted)[1], expected)
        self.assertEqual(len(expected), 13)
        self.assertEqual((extracted / "file-00.txt").read_bytes(), b"")
        self.assertEqual(b.inventory(root), expected)

    def test_archive_extra_and_duplicate_members_refuse_before_destination(self):
        root, expected = self.kit()
        for mode in ("extra", "duplicate"):
            archive = self.root / (mode + ".zip")
            b.make_archive(root, expected, archive)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                with zipfile.ZipFile(archive, "a") as output:
                    output.writestr("extra.txt" if mode == "extra" else "file-00.txt", b"")
            destination = self.root / ("output-" + mode)
            with self.subTest(mode=mode), self.assertRaises(RuntimeError):
                b.extract_kit(archive, expected, destination)
            self.assertFalse(destination.exists())

    def test_archive_wrong_member_digest_refuses(self):
        root, expected = self.kit()
        archive = self.root / "kit.zip"
        b.make_archive(root, expected, archive)
        changed = copy.deepcopy(expected)
        changed["file-01.txt"]["sha256"] = "0" * 64
        with zipfile.ZipFile(archive) as zipped, self.assertRaises(RuntimeError):
            b.check_archive(zipped, changed)

    def test_archive_symlink_mode_refuses_without_writing_target(self):
        archive = self.root / "link.zip"
        info = zipfile.ZipInfo("target")
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        raw = b"outside"
        with zipfile.ZipFile(archive, "x") as output:
            output.writestr(info, raw)
        expected = {"target": {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}}
        destination = self.root / "unsafe"
        with self.assertRaises(RuntimeError):
            b.extract_kit(archive, expected, destination)
        self.assertFalse(destination.exists())

    def test_extraction_never_overwrites_existing_directory(self):
        root, expected = self.kit()
        archive = self.root / "kit.zip"
        b.make_archive(root, expected, archive)
        destination = self.root / "existing"
        destination.mkdir()
        marker = destination / "owner.txt"
        marker.write_bytes(b"keep")
        with self.assertRaises(RuntimeError):
            b.extract_kit(archive, expected, destination)
        self.assertEqual(marker.read_bytes(), b"keep")

    def test_full_kit_extra_file_or_modified_payload_refuses(self):
        root, expected = self.kit()
        extra = root / "unexpected.txt"
        extra.write_bytes(b"extra")
        with self.assertRaises(RuntimeError):
            b.verify_kit(root)
        extra.unlink()
        (root / "file-01.txt").write_bytes(b"changed")
        with self.assertRaises(RuntimeError):
            b.verify_kit(root)
        self.assertEqual(set(expected), {p.name for p in root.iterdir()})

    def test_actual_owner_template_binds_one_measured_lock_and_compiles(self):
        template = (PROJECT / "packaging/marian-pair-setup/setup_marian_translation.py.in").read_text(encoding="utf-8")
        digest = "a" * 64
        output = b.render_setup(template, digest).decode("utf-8")
        self.assertEqual(output, template.replace("__MARIAN_SOURCE_LOCK_SHA256__", digest))
        self.assertNotIn("__MARIAN_", output)
        compile(output, "delivered_setup.py", "exec")
        with self.assertRaises(RuntimeError):
            b.render_setup(template, "A" * 64)
        with self.assertRaises(RuntimeError):
            b.render_setup(template + "\n__MARIAN_SOURCE_LOCK_SHA256__\n", digest)

    def test_complete_original_direction_and_converter_receipt_admit(self):
        for direction in ("en-uk", "uk-en"):
            root, model, receipt, record, contract = self.direction(direction)
            admitted = b.verified_direction(root, direction, contract)
            self.assertEqual(admitted["files"], b.inventory(model))
            self.assertEqual(admitted["receipt"], b.row(receipt))
            self.assertEqual(admitted["source_weight_sha256"], b.MODEL_PAIR[direction]["source_weight_sha256"])
            self.assertEqual(len(record["inputs_before"]), 8)

    def test_modified_converted_file_refuses_without_touching_other_inputs(self):
        root, model, receipt, record, contract = self.direction()
        original = receipt.read_bytes()
        tokenizer = (model / "tokenizer/source.spm").read_bytes()
        (model / "ct2/model.bin").write_bytes(b"changed converted weights")
        with self.assertRaises(RuntimeError):
            b.verified_direction(root, "en-uk", contract)
        self.assertEqual(receipt.read_bytes(), original)
        self.assertEqual((model / "tokenizer/source.spm").read_bytes(), tokenizer)

    def test_missing_original_tokenizer_member_refuses(self):
        root, model, receipt, record, contract = self.direction()
        (model / "tokenizer/target.spm").unlink()
        with self.assertRaises(RuntimeError):
            b.verified_direction(root, "en-uk", contract)

    def test_loading_or_original_input_changes_refuse(self):
        root, model, receipt, record, contract = self.direction()
        for index, key, value in ((0, "weights_only", False), (0, "local_files_only", False),
                                  (0, "trust_remote_code", True), (0, "dtype", "float16"),
                                  (1, "use_fast", True), (1, "trust_remote_code", True)):
            changed = copy.deepcopy(record)
            changed["loading"][index][key] = value
            receipt.write_bytes(b.encoded(changed))
            with self.subTest(index=index, key=key), self.assertRaises(RuntimeError):
                b.verified_direction(root, "en-uk", contract)
        changed = copy.deepcopy(record)
        changed["inputs_after"]["source.spm"]["sha256"] = "0" * 64
        receipt.write_bytes(b.encoded(changed))
        with self.assertRaises(RuntimeError):
            b.verified_direction(root, "en-uk", contract)

    def test_provenance_identity_refuses_even_with_resealed_inventory(self):
        root, model, receipt, record, contract = self.direction()
        provenance = b.decode((model / "provenance.json").read_bytes())
        provenance["source_weight_sha256"] = "0" * 64
        (model / "provenance.json").write_bytes(b.encoded(provenance))
        record["delivered_files"]["provenance.json"] = dict(
            b.row(model / "provenance.json"), git_blob="f" * 40)
        receipt.write_bytes(b.encoded(record))
        with self.assertRaises(RuntimeError):
            b.verified_direction(root, "en-uk", contract)

    def test_private_qualification_digest_refuses_before_metadata(self):
        self.put("conversion-qualification.json", b'{"status":"PASS"}\n')
        with mock.patch.object(b, "fixed_metadata", side_effect=AssertionError("must not read")):
            with self.assertRaises(RuntimeError):
                b.admitted_conversion(self.root, "0" * 64)

    def test_site_action_uses_fixed_source_cli_and_checks_complete_real_files(self):
        qualification = self.root / "qualification"
        converted = self.root / "converted"
        qualification.mkdir()
        converted.mkdir()
        args = SimpleNamespace(qualification_source=qualification, converted_inputs=converted)
        for extra in (False, True):
            site = self.root / ("site-extra" if extra else "site")
            receipt = self.root / ("site-extra.json" if extra else "site.json")
            def fake_run(command, **options):
                self.assertEqual(command[:3], [str(Path(sys.executable).resolve(strict=True)), "-I", "-B"])
                self.assertEqual(command[3], str(qualification / b.PREFIX / "prepare_marian_inputs.py"))
                self.assertEqual(command[4], "install-target")
                self.assertEqual(command[5:9], [
                    "--metadata", str(converted / "metadata/marian-input-metadata.json"),
                    "--metadata-sha256", b.METADATA_SHA])
                self.assertEqual(command[9:], [
                    "--phase", "runtime", "--wheels", str(converted / "runtime-wheels"),
                    "--output", str(site), "--receipt", str(receipt)])
                self.assertEqual(options["timeout"], 600)
                self.assertEqual(options["stdin"], subprocess.DEVNULL)
                site.mkdir()
                (site / "__init__.py").write_bytes(b"")
                files = b.inventory(site)
                receipt.write_bytes(b.encoded({"schema": "resonance-marian-target-site/1",
                    "status": "PASS", "files": files, "versions": {}, "selected_wheels": []}))
                if extra:
                    (site / "unexpected.py").write_bytes(b"extra")
                return SimpleNamespace(returncode=0)
            with mock.patch.object(b.subprocess, "run", side_effect=fake_run):
                if extra:
                    with self.assertRaises(RuntimeError):
                        b.site_action(args, "install-target", site, receipt)
                else:
                    result = b.site_action(args, "install-target", site, receipt)
                    self.assertEqual(result["files"], b.inventory(site))
                    self.assertEqual(result["files"]["__init__.py"]["bytes"], 0)

    def test_archive_source_mutation_between_inventory_and_packaging_refuses(self):
        root, expected = self.kit()
        (root / "file-01.txt").write_bytes(b"changed before packaging")
        archive = self.root / "never-created.zip"
        with self.assertRaises(RuntimeError):
            b.make_archive(root, expected, archive)
        self.assertFalse(archive.exists())


if __name__ == "__main__":
    unittest.main()
