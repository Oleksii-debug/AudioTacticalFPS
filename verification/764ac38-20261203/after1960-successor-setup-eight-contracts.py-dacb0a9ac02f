"""Finite source boundaries for the explicit application-successor Setup.

These tests use actual temporary wheel/JSON/helper files and the committed
legacy file/hash validators. Native lifecycle dictionaries are synthetic:
no installation, payload recovery, subprocess, network or model is executed.
The separate ten reseal contracts cover real Git/source-wheel derivation.
"""
from __future__ import annotations

from copy import deepcopy
import base64
import csv
import hashlib
import io
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from zipfile import ZipFile

PROJECT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssertionError("A concrete source module is required.")
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    spec.loader.exec_module(value)
    return value


subject = load("_successor_setup_subject",
               PROJECT / "scripts/rebuild_application_successor_setup.py")
legacy = load("_successor_setup_legacy",
              PROJECT / "scripts/rebuild_standard_setup_progress.py")
retention = load("_successor_setup_retention",
                 PROJECT / "scripts/retain_standard_setup.py")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       indent=2, allow_nan=False) + "\n").encode("utf-8")


def boundary_fixture():
    """The admission shape is finite evidence, not invented native acceptance."""
    wheel_name = "wheelhouse/universal_research_library-0.2.0.dev3-py3-none-any.whl"
    wheel_hash, manifest_hash, setup_hash = sha(b"finite wheel"), sha(b"finite seal"), sha(b"finite setup")
    files = {wheel_name: wheel_hash, "application-source.json": sha(b"finite proof"),
             "install.lock": sha(b"finite lock")}
    files.update({"unchanged/" + str(index) + ".bin": sha(str(index).encode("ascii"))
                  for index in range(4415)})
    manifest = {"schema": 1, "source_commit": subject.APP,
                "source_tree": subject.APP_TREE, "files": files}
    proof = {"source_commit": subject.APP, "source_tree": subject.APP_TREE,
             "wheel_sha256": wheel_hash, "payload_files": 547,
             "required_runtime_files": 475}
    build = {"schema": 1, "status": "BUILT_NOT_INSTALLED",
             "source_commit": subject.APP, "bundle_manifest_sha256": manifest_hash,
             "setup_sha256": setup_hash, "release_status": "unsigned-private-candidate",
             "authenticode_verified": False, "nvda_verified": False}
    lifecycle = {"schema": 1, "status": "PASS", "source_commit": subject.APP,
                 "bundle_manifest_sha256": manifest_hash, "setup_sha256": setup_hash,
                 "release_status": "unsigned-private-candidate",
                 "authenticode_verified": False, "nvda_verified": False,
                 "unprivileged_account_qualification": "NOT_RUN", "native_network_trace": "NOT_RUN",
                 **{name: True for name in retention.LIFECYCLE}}
    resealed = {"schema": "resonance-reviewed-application-successor-payload/1",
                "status": "RESEALED_NOT_INSTALLED", "source_commit": subject.APP,
                "source_tree": subject.APP_TREE, "manifest_sha256": manifest_hash,
                "source_wheel": deepcopy(proof), "qualified_wheel_sha256": wheel_hash,
                "original_source_commit": subject.ORIGINAL_APP,
                "original_source_tree": subject.ORIGINAL_TREE,
                "original_manifest_sha256": subject.MANIFEST_SHA256,
                "changed_payload_files": [wheel_name, "application-source.json", "install.lock"],
                "unchanged_payload_files": 4415, "all_other_payload_files_byte_identical": True,
                "original_payload_unchanged": True, "installed_venv_or_mutable_data_copied": False,
                "inherited_acceptance_relabelled": False, "native_installation": "NOT_RUN",
                "nvda": "NOT_RUN"}
    return dict(build=build, lifecycle=lifecycle, manifest=manifest,
                proof=proof, resealed=resealed)


def validate(value):
    return subject.validate_successor(**value, retention=retention)


class ApplicationSuccessorSetupContracts(unittest.TestCase):
    def test_complete_boundary_accepts_only_explicit_new_lifecycle_and_preserves_inputs(self):
        value = boundary_fixture()
        before = deepcopy(value)
        self.assertEqual(12, len(retention.LIFECYCLE))
        self.assertEqual(4418, len(value["manifest"]["files"]))
        self.assertIsNone(validate(value))
        self.assertEqual(before, value)
        self.assertFalse(value["build"]["nvda_verified"])
        self.assertFalse(value["resealed"]["inherited_acceptance_relabelled"])
        self.assertEqual(subject.ORIGINAL_APP, value["resealed"]["original_source_commit"])
        self.assertNotEqual(subject.ORIGINAL_APP, value["build"]["source_commit"])

    def test_current_and_original_source_lineage_cannot_be_substituted(self):
        for record, field in (
            ("build", "source_commit"), ("lifecycle", "source_commit"),
            ("manifest", "source_commit"), ("manifest", "source_tree"),
            ("proof", "source_commit"), ("proof", "source_tree"),
            ("resealed", "source_commit"), ("resealed", "source_tree"),
            ("resealed", "original_source_commit"), ("resealed", "original_source_tree"),
            ("resealed", "original_manifest_sha256"),
        ):
            value = boundary_fixture()
            value[record][field] = "0" * len(value[record][field])
            with self.subTest(record=record, field=field), self.assertRaises(ValueError):
                validate(value)

    def test_every_native_lifecycle_flag_and_executable_payload_binding_is_required(self):
        for name in retention.LIFECYCLE:
            for replacement in (False, 1, "PASS", None):
                value = boundary_fixture()
                value["lifecycle"][name] = replacement
                with self.subTest(name=name, value=replacement), self.assertRaises(ValueError):
                    validate(value)
            value = boundary_fixture()
            del value["lifecycle"][name]
            with self.subTest(name=name, missing=True), self.assertRaises(ValueError):
                validate(value)
        for record, field, replacement in (
            ("lifecycle", "status", "NOT_COMPLETED"),
            ("build", "status", "SOURCE_PREPARED"),
            ("build", "bundle_manifest_sha256", "0" * 64),
            ("lifecycle", "bundle_manifest_sha256", "0" * 64),
            ("resealed", "manifest_sha256", "0" * 64),
            ("lifecycle", "setup_sha256", "0" * 64),
        ):
            value = boundary_fixture()
            value[record][field] = replacement
            with self.subTest(record=record, field=field), self.assertRaises(ValueError):
                validate(value)

    def test_signing_nvda_and_historical_acceptance_cannot_be_relabelled(self):
        cases = []
        for record in ("build", "lifecycle"):
            cases.extend((record, field, replacement) for field, replacement in (
                ("release_status", "public-signed-release"),
                ("authenticode_verified", True), ("authenticode_verified", 0),
                ("nvda_verified", True), ("nvda_verified", 0)))
        cases.extend((
            ("lifecycle", "unprivileged_account_qualification", "PASS"),
            ("lifecycle", "native_network_trace", "PASS"),
            ("resealed", "status", "INSTALLED"),
            ("resealed", "all_other_payload_files_byte_identical", False),
            ("resealed", "original_payload_unchanged", False),
            ("resealed", "installed_venv_or_mutable_data_copied", True),
            ("resealed", "inherited_acceptance_relabelled", True),
        ))
        for record, field, replacement in cases:
            value = boundary_fixture()
            value[record][field] = replacement
            with self.subTest(record=record, field=field, value=replacement), self.assertRaises(ValueError):
                validate(value)

    def test_exact_three_file_delta_and_complete_original_payload_inventory_are_required(self):
        variants = (
            lambda value: value["resealed"].__setitem__("unchanged_payload_files", 4414),
            lambda value: value["resealed"]["changed_payload_files"].remove("install.lock"),
            lambda value: value["resealed"]["changed_payload_files"].append("runtime/python.exe"),
            lambda value: value["manifest"]["files"].pop("unchanged/0.bin"),
            lambda value: value["manifest"]["files"].__setitem__(
                "wheelhouse/universal_research_library-foreign.whl", "0" * 64),
            lambda value: value["manifest"]["files"].__setitem__(
                value["resealed"]["changed_payload_files"][0], "0" * 64),
            lambda value: value["resealed"].__setitem__("qualified_wheel_sha256", "0" * 64),
            lambda value: value["resealed"]["source_wheel"].__setitem__("source_tree", "0" * 40),
        )
        for index, mutate in enumerate(variants):
            value = boundary_fixture()
            mutate(value)
            with self.subTest(index=index), self.assertRaises(ValueError):
                validate(value)

    def wheel_fixture(self, directory):
        wheel = directory / "universal_research_library-0.2.0.dev3-py3-none-any.whl"
        # The archive is a real finite ZIP. These tests deliberately do not
        # impersonate the separate full source-wheel verification or CORE run.
        dist = "universal_research_library-0.2.0.dev3.dist-info/"
        contents = {
            "carr_library/__init__.py": b"",
            dist + "METADATA": b"Metadata-Version: 2.4\nName: universal-research-library\nVersion: 0.2.0.dev3\n",
            dist + "WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        }
        record = io.StringIO(newline="")
        writer = csv.writer(record, lineterminator="\n")
        for name, raw in sorted(contents.items()):
            writer.writerow([name, "sha256=" + base64.urlsafe_b64encode(
                hashlib.sha256(raw).digest()).decode("ascii").rstrip("="), str(len(raw))])
        writer.writerow([dist + "RECORD", "", ""])
        contents[dist + "RECORD"] = record.getvalue().encode("utf-8")
        with ZipFile(wheel, "w") as archive:
            for name, raw in sorted(contents.items()):
                archive.writestr(name, raw)
        raw = wheel.read_bytes()
        value = {"schema": subject.SOURCE_SCHEMA, "status": "PASS",
                 "stage": "INSTALLED_CORE_SOURCE_IDENTITY_PASS",
                 "application_commit": subject.APP, "application_tree": subject.APP_TREE,
                 "wheel": {"name": wheel.name, "bytes": len(raw), "sha256": sha(raw)},
                 "source_proof": {"source_commit": subject.APP, "source_tree": subject.APP_TREE,
                                  "wheel_sha256": sha(raw), "payload_files": 547,
                                  "required_runtime_files": 475},
                 "fixture_scope": "Finite metadata/hash admission only; no actual installed CORE."}
        path = directory / "qualified-wheel.json"
        receipt = encoded(value)
        path.write_bytes(receipt)
        args = SimpleNamespace(wheel=wheel, wheel_receipt=path,
            qualified_wheel_sha256=sha(raw), wheel_receipt_sha256=sha(receipt))
        return args, value, raw, receipt

    def test_real_wheel_and_exact_qualified_receipt_bytes_are_admitted_without_rewriting(self):
        with tempfile.TemporaryDirectory() as temporary:
            args, value, wheel_raw, receipt_raw = self.wheel_fixture(Path(temporary))
            admitted, raw = subject.wheel_authority(args, legacy)
            self.assertEqual(value, admitted)
            self.assertEqual(receipt_raw, raw)
            self.assertEqual(wheel_raw, args.wheel.read_bytes())
            self.assertEqual(receipt_raw, args.wheel_receipt.read_bytes())
            self.assertEqual({"bytes": len(wheel_raw), "sha256": sha(wheel_raw)},
                             legacy.hashed(args.wheel, 64 * 1024**2))

    def test_qualified_receipt_semantics_and_both_actual_file_hashes_refuse_tampering(self):
        with tempfile.TemporaryDirectory() as temporary:
            args, original, wheel_raw, receipt_raw = self.wheel_fixture(Path(temporary))
            variants = (
                lambda value: value.__setitem__("schema", "legacy-full-application-PASS"),
                lambda value: value.__setitem__("status", "NOT_COMPLETED"),
                lambda value: value.__setitem__("stage", "BUILT_NOT_INSTALLED"),
                lambda value: value.__setitem__("application_commit", subject.ORIGINAL_APP),
                lambda value: value.__setitem__("application_tree", subject.ORIGINAL_TREE),
                lambda value: value["wheel"].__setitem__("name", "foreign.whl"),
                lambda value: value["wheel"].__setitem__("bytes", len(wheel_raw) + 1),
                lambda value: value["wheel"].__setitem__("sha256", "0" * 64),
                lambda value: value["wheel"].__setitem__("extra", "unadmitted"),
                lambda value: value["source_proof"].__setitem__("source_commit", subject.ORIGINAL_APP),
                lambda value: value["source_proof"].__setitem__("source_tree", subject.ORIGINAL_TREE),
                lambda value: value["source_proof"].__setitem__("wheel_sha256", "0" * 64),
                lambda value: value["source_proof"].__setitem__("payload_files", 546),
                lambda value: value["source_proof"].__setitem__("required_runtime_files", 474),
            )
            for index, mutate in enumerate(variants):
                value = deepcopy(original)
                mutate(value)
                raw = encoded(value)
                args.wheel_receipt.write_bytes(raw)
                args.wheel_receipt_sha256 = sha(raw)
                with self.subTest(semantic_variant=index), self.assertRaises(ValueError):
                    subject.wheel_authority(args, legacy)
                self.assertEqual(wheel_raw, args.wheel.read_bytes())
                self.assertEqual(raw, args.wheel_receipt.read_bytes())
            args.wheel_receipt.write_bytes(receipt_raw + b"\n")
            args.wheel_receipt_sha256 = sha(receipt_raw)
            with self.assertRaisesRegex(ValueError, "receipt changed"):
                subject.wheel_authority(args, legacy)
            args.wheel_receipt.write_bytes(receipt_raw)
            args.wheel.write_bytes(wheel_raw + b"changed-after-qualification")
            with self.assertRaisesRegex(ValueError, "exact wheel consumed"):
                subject.wheel_authority(args, legacy)
            args.wheel.write_bytes(wheel_raw)
            duplicate = b'{"status":"PASS",' + receipt_raw.lstrip()[1:]
            args.wheel_receipt.write_bytes(duplicate)
            args.wheel_receipt_sha256 = sha(duplicate)
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                subject.wheel_authority(args, legacy)
            args.wheel_receipt.write_bytes(receipt_raw)
            args.wheel_receipt_sha256 = sha(receipt_raw)
            self.assertEqual((original, receipt_raw), subject.wheel_authority(args, legacy))

    def test_wrong_helper_blob_is_refused_before_any_module_execution(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            sentinel = directory / "executed.txt"
            path = directory / "finite_helper.py"
            raw = ("from pathlib import Path\nPath(" + repr(str(sentinel))
                   + ").write_bytes(b'admitted only')\nVALUE = 7\n").encode("utf-8")
            path.write_bytes(raw)
            name = "_successor_setup_contract_admitted_helper"
            sys.modules.pop(name, None)
            self.addCleanup(sys.modules.pop, name, None)
            with self.assertRaisesRegex(ValueError, "exact reviewed bytes"):
                subject.module(name, path, "0" * 40)
            self.assertFalse(sentinel.exists())
            self.assertNotIn(name, sys.modules)
            admitted = subject.module(name, path, subject.git_blob(raw))
            self.assertEqual(7, admitted.VALUE)
            self.assertEqual(b"admitted only", sentinel.read_bytes())
            self.assertEqual(raw, path.read_bytes())


if __name__ == "__main__":
    unittest.main()
