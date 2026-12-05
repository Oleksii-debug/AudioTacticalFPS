"""Finite profile controls; no installed Setup, model, or native execution.

The genuine 57bb manifest bytes are not available to this source-only suite.
Its measured authority is checked unchanged. A clearly synthetic 4,418-row,
552,748-byte manifest exercises the real SHA-256 branch with only the expected
digest temporarily rebound to those finite bytes. All field, byte and version
refusals execute the real production functions. Both SBOMs are complete exact
APP016 sources; only Git retrieval and installed distribution queries are fixtures.
"""
from __future__ import annotations

import copy
import hashlib
import importlib.metadata
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


APPLICATION = Path(__file__).resolve().parents[2]
SUBJECTS = (
    ("identity", "scripts/qualification/application/installed_core_identity.py",
     "b7f54dbcf4fb560db410516d7230cff74e5c4991"),
    ("runtime", "scripts/qualification/madlad7_v2/madlad7_owner_runtime.py",
     "eb5528cd94983d82c5143b076d7640231f61e96a"),
    ("witness", "scripts/qualification/madlad7_v2/madlad7_v2_session_evidence.py",
     "79733d66a5ae8f9dcbc7aa1a97168a80bb720372"),
)
MEASURED = {
    "manifest_bytes": 552748,
    "manifest_sha256": "57bb7b758f45604091d0b84617da96ae2fbed9f69dd86e0c94f2e2d01d9a0e0d",
    "payload_files": 4418,
    "application_commit": "016373a0dbb7270d5f2da8ba45112a91b4d784fa",
    "application_tree": "a3f2de3c828f153484be9fb28efb37d6c1051203",
    "wheel_relative": "wheelhouse/universal_research_library-0.2.0.dev3-py3-none-any.whl",
    "wheel_bytes": 2737463,
    "wheel_sha256": "24099299ef97b68aef58129c2f2faab49bb934a9a0e2805cdaba1b6d3a556b46",
}
FLAGS = ("bundled_python", "bundled_ocr", "bundled_model", "bundled_launcher",
         "bundled_native_runtime", "bundled_audio_runtime")
BOMS = {
    "PREPARED_CORE18": ("carr-library/packaging/windows-sbom.cdx.json", 18,
        "9999ae35146cc13ffc070e9407829e795eb4df5f"),
    "QUALIFIED_FULL_SETUP55": ("carr-library/packaging/windows-semantic-sbom.cdx.json", 55,
        "a48f8fc90f7b2a42cac79c7ac88b9f59a7a91415"),
}


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def load_source(label, relative, expected):
    path = APPLICATION / relative
    raw = path.read_bytes()
    if blob(raw) != expected:
        raise AssertionError("The real installed profile subject changed.")
    spec = importlib.util.spec_from_file_location("_installed_profile_contract_" + label, path)
    if spec is None or spec.loader is None:
        raise AssertionError("The real installed profile subject cannot be loaded.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class InstalledBundleProfileContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.subjects = {label: load_source(label, relative, expected)
                        for label, relative, expected in SUBJECTS}
        cls.identity = cls.subjects["identity"]
        cls.boms = {}
        for profile, (relative, count, expected) in BOMS.items():
            raw = (APPLICATION.parent / relative).read_bytes()
            if blob(raw) != expected:
                raise AssertionError("The complete real committed SBOM fixture changed.")
            value = json.loads(raw)
            if len(value["components"]) != count:
                raise AssertionError("The complete real SBOM count changed.")
            cls.boms[profile] = raw
        for subject in cls.subjects.values():
            if subject.QUALIFIED_FULL_SETUP != MEASURED or subject.FULL_SETUP_FLAGS != FLAGS:
                raise AssertionError("The production qualified Setup authority changed.")

    def manifest(self):
        files = {f"finite/payload-{index:04d}.txt": "a" * 64
                 for index in range(MEASURED["payload_files"] - 1)}
        files[MEASURED["wheel_relative"]] = MEASURED["wheel_sha256"]
        return {"schema": 1, "source_commit": MEASURED["application_commit"],
                "source_tree": MEASURED["application_tree"],
                "target": "Windows x64 / CPython 3.11", "files": files,
                **{name: True for name in FLAGS}}

    def encoded(self, value):
        raw = json.dumps(value, ensure_ascii=True, sort_keys=True,
                         separators=(",", ":")).encode("ascii")
        self.assertLess(len(raw), MEASURED["manifest_bytes"])
        raw += b" " * (MEASURED["manifest_bytes"] - len(raw) - 1) + b"\n"
        self.assertEqual(json.loads(raw), value)
        self.assertEqual(len(raw), MEASURED["manifest_bytes"])
        self.assertNotEqual(hashlib.sha256(raw).hexdigest(), MEASURED["manifest_sha256"])
        return raw

    def finite_authority(self, subject, raw):
        value = dict(MEASURED, manifest_sha256=hashlib.sha256(raw).hexdigest())
        self.assertEqual({key for key in value if value[key] != MEASURED[key]},
                         {"manifest_sha256"})
        return patch.object(subject, "QUALIFIED_FULL_SETUP", value)

    def source_bytes(self, profile, raw=None):
        relative, _, _ = BOMS[profile]
        selected = self.boms[profile] if raw is None else raw
        def committed(repository, commit, path):
            self.assertEqual(repository, APPLICATION.parent)
            self.assertEqual(commit, MEASURED["application_commit"])
            self.assertEqual(path, relative)
            return selected
        return committed

    def test_original_core_predicate_and_unbound_full_profile_refusal(self):
        for label, subject in self.subjects.items():
            for manifest in ({"bundled_native_runtime": True},
                             {"bundled_native_runtime": True, "bundled_model": False}):
                raw = json.dumps(manifest).encode("ascii")
                with self.subTest(subject=label, manifest=manifest):
                    self.assertEqual(subject.installed_bundle_profile(raw, manifest), "PREPARED_CORE18")
            for manifest in ({"bundled_native_runtime": False},
                             {"bundled_native_runtime": 1},
                             {"bundled_native_runtime": True, "bundled_model": True},
                             {"bundled_native_runtime": True, "bundled_model": 0}):
                with self.subTest(subject=label, rejected=manifest), self.assertRaises((AssertionError, ValueError)):
                    subject.installed_bundle_profile(json.dumps(manifest).encode("ascii"), manifest)
            full = self.manifest()
            with self.subTest(subject=label, authority="unbound synthetic full profile"), self.assertRaises((AssertionError, ValueError)):
                subject.installed_bundle_profile(self.encoded(full), full)

    def test_full_profile_real_hash_and_complete_length_boundary(self):
        manifest = self.manifest()
        raw = self.encoded(manifest)
        for label, subject in self.subjects.items():
            with self.subTest(subject=label), self.finite_authority(subject, raw):
                self.assertEqual(subject.installed_bundle_profile(raw, json.loads(raw)),
                                 "QUALIFIED_FULL_SETUP55")
                for altered in (raw[:-1] + b"\t", raw + b"\n", raw[:-1]):
                    self.assertNotEqual(altered, raw)
                    with self.subTest(bytes=len(altered)), self.assertRaises((AssertionError, ValueError)):
                        subject.installed_bundle_profile(altered, json.loads(altered))
                with self.assertRaises((AssertionError, ValueError)):
                    subject.installed_bundle_profile(raw.decode("ascii"), manifest)

    def test_resealed_full_profile_flags_identity_inventory_and_wheel_refuse(self):
        changes = [(name, lambda value, name=name: value.__setitem__(name, False)) for name in FLAGS]
        changes += [
            ("truthy flag", lambda value: value.__setitem__("bundled_model", 1)),
            ("schema type", lambda value: value.__setitem__("schema", True)),
            ("schema version", lambda value: value.__setitem__("schema", 2)),
            ("application", lambda value: value.__setitem__("source_commit", "0" * 40)),
            ("tree", lambda value: value.__setitem__("source_tree", "1" * 40)),
            ("target", lambda value: value.__setitem__("target", "Windows ARM64")),
            ("missing row", lambda value: value["files"].pop("finite/payload-0000.txt")),
            ("extra row", lambda value: value["files"].__setitem__("finite/extra.txt", "a" * 64)),
            ("wheel hash", lambda value: value["files"].__setitem__(MEASURED["wheel_relative"], "b" * 64)),
            ("inventory type", lambda value: value.__setitem__("files", list(value["files"]))),
        ]
        for name, change in changes:
            manifest = self.manifest()
            change(manifest)
            raw = self.encoded(manifest)
            for label, subject in self.subjects.items():
                # Rebinding only the finite checksum isolates the actual structural refusal.
                with self.subTest(subject=label, mutation=name), self.finite_authority(subject, raw), self.assertRaises((AssertionError, ValueError)):
                    subject.installed_bundle_profile(raw, json.loads(raw))

    def test_real_committed_core18_and_full55_select_every_installed_version(self):
        for profile, (_, count, _) in BOMS.items():
            expected = {row["name"]: row["version"] for row in json.loads(self.boms[profile])["components"]}
            called = []
            def version(name):
                called.append(name)
                return expected[name]
            with self.subTest(profile=profile), patch.object(self.identity, "committed", side_effect=self.source_bytes(profile)) as read, patch.object(self.identity.importlib.metadata, "version", side_effect=version):
                self.assertEqual(self.identity.installed_dependency_versions(APPLICATION, profile), expected)
            self.assertEqual(read.call_count, 1)
            self.assertEqual(called, list(expected))
            self.assertEqual(len(called), count)
        self.assertEqual(json.loads(self.boms["PREPARED_CORE18"])["components"][0]["type"], "library")
        core = {row["name"]: row["version"] for row in json.loads(self.boms["PREPARED_CORE18"])["components"]}
        full = {row["name"]: row["version"] for row in json.loads(self.boms["QUALIFIED_FULL_SETUP55"])["components"]}
        self.assertEqual((core["numpy"], full["numpy"]), ("2.4.6", "2.3.5"))

    def test_full_profile_wrong_or_missing_installed_distribution_refuses(self):
        profile = "QUALIFIED_FULL_SETUP55"
        expected = {row["name"]: row["version"] for row in json.loads(self.boms[profile])["components"]}
        for failure in ("core numpy", "missing distribution", "other changed version"):
            def version(name):
                if name == "numpy":
                    if failure == "missing distribution":
                        raise importlib.metadata.PackageNotFoundError(name)
                    return "2.4.6" if failure == "core numpy" else "0.0.0"
                return expected[name]
            with self.subTest(failure=failure), patch.object(self.identity, "committed", side_effect=self.source_bytes(profile)), patch.object(self.identity.importlib.metadata, "version", side_effect=version), self.assertRaises((ValueError, importlib.metadata.PackageNotFoundError)):
                self.identity.installed_dependency_versions(APPLICATION, profile)

    def test_foreign_profile_and_incomplete_or_duplicate_committed_inventory_refuse(self):
        with patch.object(self.identity, "committed", side_effect=AssertionError("must not read a foreign profile")), self.assertRaises(ValueError):
            self.identity.installed_dependency_versions(APPLICATION, "FULL_SETUP")
        profile = "QUALIFIED_FULL_SETUP55"
        for failure in ("missing", "duplicate", "core inventory", "invalid version"):
            value = json.loads(self.boms[profile])
            if failure == "missing":
                value["components"].pop()
            elif failure == "duplicate":
                value["components"][-1] = copy.deepcopy(value["components"][0])
            elif failure == "core inventory":
                value = json.loads(self.boms["PREPARED_CORE18"])
            else:
                value["components"][0]["version"] = None
            raw = json.dumps(value).encode("ascii")
            with self.subTest(failure=failure), patch.object(self.identity, "committed", side_effect=self.source_bytes(profile, raw)), patch.object(self.identity.importlib.metadata, "version", side_effect=AssertionError("must reject inventory before installed queries")), self.assertRaises(ValueError):
                self.identity.installed_dependency_versions(APPLICATION, profile)


if __name__ == "__main__":
    unittest.main()
