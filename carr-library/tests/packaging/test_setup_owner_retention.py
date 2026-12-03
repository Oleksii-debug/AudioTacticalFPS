"""Closed acceptance bindings for retaining the actual unsigned standard Setup."""
import copy
import importlib.util
from pathlib import Path
import unittest

SOURCE = Path(__file__).resolve().parents[2] / "scripts/retain_standard_setup.py"
SPEC = importlib.util.spec_from_file_location("standard_setup_retention_contracts", SOURCE)
retention = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(retention)

COMMIT, TREE, MANIFEST, SETUP, WHEEL = "a" * 40, "b" * 40, "c" * 64, "d" * 64, "e" * 64


def fixture():
    build = dict(schema=1, status="BUILT_NOT_INSTALLED", source_commit=COMMIT,
                 bundle_manifest_sha256=MANIFEST, setup_sha256=SETUP,
                 release_status="unsigned-private-candidate",
                 authenticode_verified=False, nvda_verified=False)
    lifecycle = dict(source_commit=COMMIT, status="PASS",
                     bundle_manifest_sha256=MANIFEST, setup_sha256=SETUP,
                     release_status="unsigned-private-candidate",
                     authenticode_verified=False, nvda_verified=False,
                     unprivileged_account_qualification="NOT_RUN",
                     native_network_trace="NOT_RUN",
                     **{name: True for name in retention.LIFECYCLE})
    delivery = dict(source_commit=COMMIT, source_tree=TREE, status="PASS",
                    prior_full_platform_manifest_sha256=MANIFEST,
                    third_party_dependencies=55, installed_semantic_cases=10,
                    actual_ukrainian_desktop_checks=8,
                    every_transferred_file_identical_in_accepted_full_platform=True,
                    every_transferred_file_identical_in_tested_installation=True,
                    signed_release="NOT_RUN", nvda_audio_listening="NOT_RUN",
                    human_nvda_acceptance="NOT_RUN", first_party_wheel_sha256=WHEEL,
                    **{name: "PASS" for name in retention.DELIVERY})
    for name in ("native_academic_publication_editions", "nvda_research_generated_text"):
        delivery[name] = {language: {"status": "PASS"} for language in ("en", "uk")}
    manifest = dict(source_commit=COMMIT, source_tree=TREE,
                    **{name: True for name in
                       ("bundled_python", "bundled_ocr", "bundled_model", "bundled_launcher",
                        "bundled_native_runtime", "bundled_audio_runtime")})
    proof = dict(source_commit=COMMIT, source_tree=TREE, wheel_sha256=WHEEL)
    return [build, lifecycle, delivery, manifest, proof]


def verify(values):
    return retention.validate_bindings(*values, COMMIT, TREE, MANIFEST)


class StandardSetupRetentionContracts(unittest.TestCase):
    def test_actual_windows_native_receipt_path_maps_to_the_same_relative_file(self):
        self.assertEqual(retention.native_receipt_relative(r"ci-results\full-transfer-nvda\nvda.log"),
                         "ci-results/full-transfer-nvda/nvda.log")
        self.assertEqual(retention.native_receipt_relative("ci-results/full-transfer-nvda/nvda.log"),
                         "ci-results/full-transfer-nvda/nvda.log")

    def test_native_receipt_path_cannot_escape_or_use_device_drive_or_stream_alias(self):
        for value in (r"C:\outside\nvda.log", r"C:nvda.log", r"\\server\share\nvda.log",
                      r"\\?\C:\outside\nvda.log", r"\outside\nvda.log", "/outside/nvda.log",
                      "../nvda.log", "ci-results/../nvda.log", "ci-results/./nvda.log",
                      "ci-results//nvda.log", "ci-results/nvda.log:stream", "", "a\0b"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                retention.native_receipt_relative(value)

    def test_exact_original_records_remain_unchanged_and_unsigned(self):
        values = fixture()
        original = copy.deepcopy(values)
        verify(values)
        self.assertEqual(values, original)
        self.assertFalse(values[0]["authenticode_verified"])
        self.assertFalse(values[1]["nvda_verified"])
        self.assertEqual(values[2]["signed_release"], "NOT_RUN")

    def test_every_record_must_bind_the_same_exact_application_source(self):
        for index in range(5):
            values = fixture()
            values[index]["source_commit"] = "f" * 40
            with self.subTest(record=index), self.assertRaisesRegex(ValueError, "source differ"):
                verify(values)

    def test_tree_and_original_complete_manifest_cannot_be_substituted(self):
        mutations = ((2, "source_tree"), (3, "source_tree"), (4, "source_tree"),
                     (0, "bundle_manifest_sha256"), (1, "bundle_manifest_sha256"),
                     (2, "prior_full_platform_manifest_sha256"))
        for index, key in mutations:
            values = fixture()
            values[index][key] = "f" * (40 if key == "source_tree" else 64)
            with self.subTest(record=index, key=key), self.assertRaises(ValueError):
                verify(values)

    def test_compilation_only_or_a_different_executable_is_not_retained(self):
        for index, key, wrong in ((0, "status", "SOURCE_PREPARED"),
                                  (1, "status", "NOT_RUN"),
                                  (1, "setup_sha256", "f" * 64)):
            values = fixture()
            values[index][key] = wrong
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify(values)

    def test_every_actual_install_repair_uninstall_preservation_check_is_required(self):
        for key in retention.LIFECYCLE:
            values = fixture()
            values[1][key] = False
            with self.subTest(check=key), self.assertRaisesRegex(ValueError, "lifecycle check"):
                verify(values)

    def test_installer_signature_and_separate_human_scope_cannot_be_relabelled(self):
        mutations = [(index, name, True) for index in (0, 1)
                     for name in ("authenticode_verified", "nvda_verified")]
        mutations += [(index, "release_status", "signed-release") for index in (0, 1)]
        mutations += [(1, name, "PASS") for name in
                      ("unprivileged_account_qualification", "native_network_trace")]
        mutations += [(2, name, "PASS") for name in
                      ("signed_release", "nvda_audio_listening", "human_nvda_acceptance")]
        for index, key, wrong in mutations:
            values = fixture()
            values[index][key] = wrong
            with self.subTest(record=index, key=key), self.assertRaises(ValueError):
                verify(values)

    def test_all_original_full55_transfer_and_native_gates_remain_required(self):
        for key in retention.DELIVERY:
            values = fixture()
            values[2][key] = "NOT_RUN"
            with self.subTest(gate=key), self.assertRaisesRegex(ValueError, "full55"):
                verify(values)
        for key, wrong in (("third_party_dependencies", 18), ("installed_semantic_cases", 9),
                           ("actual_ukrainian_desktop_checks", 7),
                           ("every_transferred_file_identical_in_accepted_full_platform", False),
                           ("every_transferred_file_identical_in_tested_installation", False)):
            values = fixture()
            values[2][key] = wrong
            with self.subTest(gate=key), self.assertRaises(ValueError):
                verify(values)

    def test_both_original_native_research_locales_must_pass(self):
        for group in ("native_academic_publication_editions", "nvda_research_generated_text"):
            for language in ("en", "uk"):
                for change in ("missing", "failed"):
                    values = fixture()
                    if change == "missing":
                        del values[2][group][language]
                    else:
                        values[2][group][language]["status"] = "FAIL"
                    with self.subTest(group=group, language=language, change=change), self.assertRaises(ValueError):
                        verify(values)

    def test_standard_setup_keeps_every_original_full_payload_component(self):
        for key in ("bundled_python", "bundled_ocr", "bundled_model", "bundled_launcher",
                    "bundled_native_runtime", "bundled_audio_runtime"):
            values = fixture()
            values[3][key] = False
            with self.subTest(component=key), self.assertRaises(ValueError):
                verify(values)

    def test_transferred_and_compiled_application_wheels_are_the_same_bytes(self):
        values = fixture()
        values[4]["wheel_sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "transferred wheel"):
            verify(values)


if __name__ == "__main__":
    unittest.main()
