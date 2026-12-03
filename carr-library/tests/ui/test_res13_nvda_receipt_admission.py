"""Synthetic receipt rejection checks, not actual NVDA execution."""
import copy
import importlib.util
import json
import sys
from types import SimpleNamespace
from pathlib import Path
import unittest
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1] / "nvda/receipt.py"
SPEC = importlib.util.spec_from_file_location("nvda_receipt_admission", PATH)
receipt = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(receipt)
SOURCE = "a" * 40


def focus(pid=9000, root=1000, control=1100):
    return dict(foreground_hwnd=root, foreground_pid=pid, focus_hwnd=control,
                focus_pid=pid, focus_root=root, visible=True, enabled=True)


def valid_report():
    report = {
        "schema": "resonance-nvda-announcements/1", "status": "PASS", "source_sha": SOURCE,
        "nvda_version": "2026.3.2", "nvda_source": "4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42",
        "cases": [], **receipt.LIMITATIONS,
    }
    for language in ("en", "uk"):
        identity = dict(pid=9000, dialog_hwnd=1000, frame_hwnd=2000,
                        check_hwnd=1100, choice_hwnd=1200, owner_hwnd=2100,
                        owner_name="Resonance synthetic owner unit-fixture")
        rows = []
        for number, step in enumerate(receipt.STEPS):
            before = focus(control=1200 if step == "shift_tab" else 1100)
            after = focus(control=1200 if step == "tab_choice" else 1100)
            if step == "escape_owner":
                after = focus(root=2000, control=2100)
                speech = identity["owner_name"]
            elif step == "tab_choice":
                speech = receipt.NAMES[language]["choice"] + " combo box All themes"
            elif step == "toggle_off":
                speech = "not checked"
            elif step == "toggle_on":
                speech = "checked"
            else:
                speech = receipt.NAMES[language]["check"] + " check box checked"
            row = dict(step=step, before=before, after=after, speech_start=number * 2 + 1,
                       speech_end=number * 2 + 2, speech=speech)
            if step in ("toggle_off", "toggle_on"):
                row["native_check_state"] = int(step == "toggle_on")
            rows.append(row)
        report["cases"].append({
            "status": "PASS", "language": language, "identity": identity,
            "fixture_exit": 0, "observations": rows,
            "nvda_server": {"pid": 8000, "address": "127.0.0.1", "port": 8270, "exe_sha256": "b" * 64},
            "installed_origins": {name: {"matched_checkout": True, "outside_checkout": True}
                for name in ("carr_library.ui.literature_matrix", "carr_library.ui.studio_dialog_language")},
        })
    return report


class NvdaReceiptAdmission(unittest.TestCase):
    def rejects(self, report):
        with self.assertRaises((AssertionError, KeyError, TypeError)):
            receipt.validate_report(report, SOURCE)

    def test_complete_scoped_receipt_is_accepted(self):
        self.assertIsNotNone(receipt.validate_report(valid_report(), SOURCE))

    def test_foreground_and_control_identity_are_independently_required(self):
        for key in ("foreground_hwnd", "foreground_pid", "focus_hwnd", "focus_pid", "focus_root"):
            for phase in ("before", "after"):
                with self.subTest(key=key, phase=phase):
                    value = valid_report()
                    value["cases"][0]["observations"][0][phase][key] += 1
                    self.rejects(value)

    def test_invisible_or_disabled_focus_is_not_a_pass(self):
        for key in ("visible", "enabled"):
            value = valid_report()
            value["cases"][0]["observations"][0]["after"][key] = False
            self.rejects(value)

    def test_no_speech_and_wrong_announcement_cannot_pass(self):
        for speech in ("", " ", "An unrelated application says checked"):
            value = valid_report()
            value["cases"][0]["observations"][0]["speech"] = speech
            self.rejects(value)

    def test_old_speech_cannot_be_replayed(self):
        value = valid_report()
        value["cases"][0]["observations"][1]["speech_start"] = 0
        self.rejects(value)
        for start, end in ((0, 0), (-1, 1), (3, 2), (False, 1)):
            value = valid_report()
            value["cases"][0]["observations"][0].update(speech_start=start, speech_end=end)
            self.rejects(value)

    def test_native_checkbox_state_must_match_nvda_announcement(self):
        for index in (1, 2):
            value = valid_report()
            value["cases"][0]["observations"][index]["native_check_state"] ^= 1
            self.rejects(value)
        value = valid_report()
        value["cases"][0]["observations"][2]["speech"] = "not checked"
        self.rejects(value)

    def test_missing_duplicate_or_reordered_observation_is_rejected(self):
        for mutation in ("missing", "duplicate", "reordered"):
            value = valid_report()
            rows = value["cases"][0]["observations"]
            if mutation == "missing":
                rows.pop()
            elif mutation == "duplicate":
                rows[1] = copy.deepcopy(rows[0])
            else:
                rows[1], rows[2] = rows[2], rows[1]
            self.rejects(value)

    def test_both_languages_must_run(self):
        value = valid_report()
        value["cases"].pop()
        self.rejects(value)

    def test_source_and_nvda_identity_cannot_be_carried_forward(self):
        for key, wrong in (("source_sha", "c" * 40), ("nvda_version", "2026.3.1"),
                           ("nvda_source", "d" * 40)):
            value = valid_report()
            value[key] = wrong
            self.rejects(value)

    def test_scope_cannot_claim_manual_hearing_or_braille_acceptance(self):
        for key in receipt.LIMITATIONS:
            value = valid_report()
            value[key] = "PASS"
            self.rejects(value)

    def test_unrelated_server_and_source_imports_are_rejected(self):
        for key, wrong in (("pid", 0), ("address", "0.0.0.0"), ("port", 9000), ("exe_sha256", "")):
            value = valid_report()
            value["cases"][0]["nvda_server"][key] = wrong
            self.rejects(value)
        value = valid_report()
        value["cases"][0]["installed_origins"]["carr_library.ui.literature_matrix"]["outside_checkout"] = False
        self.rejects(value)

    def test_failed_or_unsettled_fixture_cannot_be_accepted(self):
        value = valid_report()
        value["cases"][0]["fixture_exit"] = 1
        self.rejects(value)
        value = valid_report()
        value["cases"][0]["status"] = "FAIL"
        self.rejects(value)


class NvdaServerProcessBoundary(unittest.TestCase):
    def test_system_shell_does_not_inherit_pwsh_module_paths_or_mutate_parent(self):
        spec = importlib.util.spec_from_file_location(
            "nvda_server_process_boundary", PATH.with_name("ResonanceNvda.py"))
        adapter = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"receipt": receipt}):
            spec.loader.exec_module(adapter)
        observed = dict(product_version="2026.3.2", pid=8000, address="127.0.0.1",
                        port=8270, exe_sha256="b" * 64)
        for key in ("PSModulePath", "PSMODULEPATH", "psmodulepath"):
            with self.subTest(key=key):
                inherited = {"SystemRoot": str(PATH.parent / "synthetic Windows"),
                             "ProgramFiles": "synthetic ProgramFiles",
                             key: "incompatible PowerShell 7 modules"}
                before = dict(inherited)
                calls = []
                def checked_output(arguments, **options):
                    calls.append((arguments, options))
                    self.assertFalse(any(name.upper() == "PSMODULEPATH"
                                         for name in options["env"]))
                    self.assertEqual(options["env"]["ProgramFiles"], inherited["ProgramFiles"])
                    return json.dumps(observed)
                with patch.object(adapter, "os", SimpleNamespace(environ=inherited)), \
                        patch.object(adapter.subprocess, "check_output", side_effect=checked_output):
                    self.assertEqual(adapter.ResonanceNvda._server_identity(), observed)
                self.assertEqual(inherited, before)
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0][0][0], str(Path(inherited["SystemRoot"]) /
                    "System32/WindowsPowerShell/v1.0/powershell.exe"))
                self.assertEqual(calls[0][1]["timeout"], 30)

    def test_wrong_native_nvda_version_still_fails(self):
        spec = importlib.util.spec_from_file_location(
            "nvda_server_version_boundary", PATH.with_name("ResonanceNvda.py"))
        adapter = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"receipt": receipt}):
            spec.loader.exec_module(adapter)
        with patch.object(adapter, "os", SimpleNamespace(environ={"SystemRoot": "synthetic Windows"})), \
                patch.object(adapter.subprocess, "check_output",
                             return_value=json.dumps({"product_version": "2026.3.1"})):
            with self.assertRaisesRegex(AssertionError, "unexpected product version"):
                adapter.ResonanceNvda._server_identity()


if __name__ == "__main__":
    unittest.main()
