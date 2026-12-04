"""Exact private Setup contract admission, with no network or executable access."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import unittest

PATH = Path(__file__).resolve().parents[2] / "scripts/read_standard_setup_owner_assets.py"
spec = importlib.util.spec_from_file_location("setup_private_contracts", PATH)
q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(q)


def fixture():
    return {"schema": 1, "repository": q.REPOSITORY, "application_commit": q.APPLICATION,
        "application_tree": q.TREE,
        "release": {"id": 11, "tag": "resonance-owner-1-1-01234567",
                    "container_commit": "a" * 40, "asset_count": 5},
        "files": {
            "setup": {"id": 21, "name": "ResonanceSetup-" + q.APPLICATION[:12] + ".exe",
                      "bytes": 100, "sha256": "b" * 64},
            "qualification": {"id": 22, "name": "ResonanceSetup-Qualification-" + q.APPLICATION[:12] + ".zip",
                              "bytes": 80, "sha256": "c" * 64}}}


def encoded(value):
    return (json.dumps(value, sort_keys=True) + "\n").encode("utf-8")


class PrivateSetupContracts(unittest.TestCase):
    def rejected(self, value):
        with self.assertRaises((ValueError, TypeError, UnicodeError)):
            q.contract(encoded(value))

    def test_exact_identity_roundtrip_binds_original_contract_bytes(self):
        value = fixture()
        raw = encoded(value)
        admitted, digest = q.contract(raw)
        self.assertEqual(admitted, value)
        self.assertEqual(digest, hashlib.sha256(raw).hexdigest())
        self.assertEqual(raw, encoded(value))

    def test_wrong_schema_repository_application_or_tree_is_rejected(self):
        for key, value in (("schema", True), ("schema", 1.0), ("schema", 2),
                ("repository", "other/repo"), ("application_commit", "d" * 40),
                ("application_tree", "e" * 40)):
            with self.subTest(key=key, value=value):
                changed = fixture()
                changed[key] = value
                self.rejected(changed)

    def test_missing_or_extra_top_level_contract_fields_are_rejected(self):
        for key in fixture():
            with self.subTest(missing=key):
                changed = fixture()
                del changed[key]
                self.rejected(changed)
        changed = fixture()
        changed["token"] = "PRIVATE_CANARY"
        self.rejected(changed)

    def test_only_exact_private_draft_identity_is_admitted(self):
        for key, value in (("id", True), ("id", 0), ("tag", "published-latest"),
                ("tag", "https://private.invalid/?signed=PRIVATE_CANARY"),
                ("container_commit", "short"), ("asset_count", 4), ("asset_count", True)):
            with self.subTest(key=key, value=value):
                changed = fixture()
                changed["release"][key] = value
                self.rejected(changed)
        changed = fixture()
        changed["release"]["draft"] = True
        self.rejected(changed)

    def test_only_the_two_selected_asset_records_are_admitted(self):
        for mutation in ("missing", "extra", "list", "extra-field"):
            with self.subTest(mutation=mutation):
                changed = fixture()
                if mutation == "missing":
                    del changed["files"]["setup"]
                elif mutation == "extra":
                    changed["files"]["other"] = copy.deepcopy(changed["files"]["setup"])
                elif mutation == "list":
                    changed["files"] = list(changed["files"].values())
                else:
                    changed["files"]["setup"]["url"] = "https://private.invalid"
                self.rejected(changed)

    def test_asset_names_cannot_select_another_head_or_path(self):
        for name in ("../payload.exe", "C:\\private\\setup.exe", "ResonanceSetup-latest.exe", ""):
            with self.subTest(name=name):
                changed = fixture()
                changed["files"]["setup"]["name"] = name
                self.rejected(changed)

    def test_measured_asset_sizes_are_positive_bounded_integers(self):
        for key, maximum in (("setup", 1900 * 1024**2), ("qualification", 130 * 1024**2)):
            for value in (True, 1.5, 0, -1, maximum + 1):
                with self.subTest(key=key, value=value):
                    changed = fixture()
                    changed["files"][key]["bytes"] = value
                    self.rejected(changed)
            changed = fixture()
            changed["files"][key]["bytes"] = maximum
            self.assertEqual(q.contract(encoded(changed))[0], changed)

    def test_asset_digests_and_distinct_positive_ids_are_required(self):
        for value in ("", "a" * 63, "A" * 64, "x" * 64, None):
            with self.subTest(digest=value):
                changed = fixture()
                changed["files"]["setup"]["sha256"] = value
                self.rejected(changed)
        for value in (True, 0, -1, 22):
            with self.subTest(id=value):
                changed = fixture()
                changed["files"]["setup"]["id"] = value
                self.rejected(changed)

    def test_duplicate_json_fields_and_oversized_contracts_are_rejected(self):
        raw = encoded(fixture()).replace(b'"schema": 1', b'"schema": 1, "schema": 1')
        with self.assertRaises(ValueError):
            q.contract(raw)
        for raw in (b"", b"x" * 16385):
            with self.subTest(length=len(raw)):
                with self.assertRaises(ValueError):
                    q.contract(raw)

    def test_failure_observation_never_contains_private_exception_text(self):
        original = q.STAGE
        try:
            q.STAGE = "SETUP"
            for error in (ValueError("PRIVATE_CANARY https://private.invalid/?sig=PRIVATE_CANARY"),
                          OSError("C:\\PRIVATE_CANARY\\source"), RuntimeError("PRIVATE_CANARY")):
                observed = q.failure_record(error)
                self.assertEqual(set(observed), {"status", "stage", "error_type"})
                self.assertEqual(observed["stage"], "SETUP")
                self.assertNotIn("PRIVATE_CANARY", json.dumps(observed))
                self.assertNotIn("private.invalid", json.dumps(observed))
        finally:
            q.STAGE = original

    def test_unknown_error_class_or_stage_cannot_expand_public_diagnostics(self):
        original = q.STAGE
        try:
            q.STAGE = "PRIVATE_CANARY"
            error = type("PRIVATE_CANARY", (Exception,), {})("PRIVATE_CANARY")
            value = q.failure_record(error)
            self.assertEqual(value["stage"], "UNKNOWN")
            self.assertEqual(value["error_type"], "Exception")
            self.assertNotIn("PRIVATE_CANARY", json.dumps(value))
        finally:
            q.STAGE = original


if __name__ == "__main__":
    unittest.main()
