"""Synthetic receipt and child-environment checks, not actual NVDA execution."""
import copy
import importlib.util
import json
import sys
import tempfile
from types import SimpleNamespace
from pathlib import Path
import unittest
from unittest import mock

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


class NvdaIdentityEnvironment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = PATH.with_name("ResonanceNvda.py")
        spec = importlib.util.spec_from_file_location("nvda_identity_environment", path)
        cls.harness = importlib.util.module_from_spec(spec)
        # The adapter's receipt import is its real sibling; no NVDA/Robot
        # instance or native speech result is created by these source tests.
        with mock.patch.dict(sys.modules, {"receipt": receipt}):
            spec.loader.exec_module(cls.harness)

    def test_identity_child_rebuilds_module_paths_without_mutating_parent_environment(self):
        observed = {"product_version": "2026.3.2.0", "pid": 8012,
                    "exe_path": r"C:\Program Files\nvda\nvda.exe", "exe_sha256": "e" * 64}
        for key in ("PSModulePath", "PSMODULEPATH", "psmodulepath", None):
            with self.subTest(environment_key=key):
                required = {"ProgramFiles": r"C:\Program Files", "SystemRoot": r"C:\Windows",
                            "PATH": r"C:\Windows\System32", "RESONANCE_NVDA_SOURCE_SHA": SOURCE}
                parent = dict(required)
                if key is not None:
                    parent[key] = r"C:\Program Files\PowerShell\7\Modules"
                original = dict(parent)
                with mock.patch.object(self.harness.os, "environ", parent), \
                     mock.patch.object(self.harness.subprocess, "check_output",
                                       return_value=json.dumps(observed)) as invoke:
                    self.assertEqual(self.harness.ResonanceNvda._server_identity(), observed)
                self.assertEqual(invoke.call_args.kwargs["env"], required)
                self.assertEqual(parent, original)
                self.assertEqual(invoke.call_args.args[0][:4],
                                 ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command"])
                self.assertEqual(invoke.call_args.kwargs["timeout"], 30)
                self.assertEqual(invoke.call_args.kwargs["encoding"], "utf-8")

    def test_clean_module_environment_does_not_admit_an_unexpected_nvda_version(self):
        with mock.patch.object(self.harness.os, "environ",
                               {"PSMODULEPATH": r"C:\Program Files\PowerShell\7\Modules"}), \
             mock.patch.object(self.harness.subprocess, "check_output",
                               return_value=json.dumps({"product_version": "2026.3.1"})) as invoke:
            with self.assertRaisesRegex(AssertionError, "unexpected product version"):
                self.harness.ResonanceNvda._server_identity()
        self.assertEqual(invoke.call_args.kwargs["env"], {})



class NvdaDirectFixtureRuntime(unittest.TestCase):
    """Synthetic launch/identity regressions; the Windows job proves real PIDs."""

    @classmethod
    def setUpClass(cls):
        path = PATH.with_name("ResonanceNvda.py")
        spec = importlib.util.spec_from_file_location("nvda_direct_fixture", path)
        cls.harness = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {"receipt": receipt}):
            spec.loader.exec_module(cls.harness)
        spec = importlib.util.spec_from_file_location("nvda_fixture_runtime", PATH.with_name("fixture_host.py"))
        cls.fixture = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.fixture)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.adapter = object.__new__(self.harness.ResonanceNvda)
        self.adapter.project = self.root / "checkout"
        self.adapter.output = self.root / "results"
        self.adapter.output.mkdir()
        self.adapter.app_python = self.root / "selected venv/Scripts/python.exe"
        self.adapter.app_base_python = self.root / "selected base/python.exe"
        for path in (self.adapter.app_python, self.adapter.app_base_python):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        self.adapter.report = {"status": "FAIL", "cases": []}
        self.adapter._save = mock.Mock()
        self.names = ("carr_library.ui.literature_matrix", "carr_library.ui.studio_dialog_language")

    def runtime(self):
        site = self.adapter.app_python.parent.parent / "Lib/site-packages"
        return {
            "schema": "resonance-nvda-runtime/1", "phase": "runtime_preflight", "pid": 9012,
            "executable": str(self.adapter.app_python), "base_executable": str(self.adapter.app_base_python),
            "prefix": str(self.adapter.app_python.parent.parent),
            "base_prefix": str(self.adapter.app_base_python.parent),
            "isolated": True, "version": [3, 11], "pointer_bits": 64, "implementation": "cpython",
            "installed_origins": {name: {
                "origin": str(site / Path(*name.split(".")).with_suffix(".py")),
                "matched_checkout": True, "outside_checkout": True, "inside_selected_environment": True,
            } for name in self.names},
        }

    def write_runtime(self, value):
        (self.adapter.output / "app-python-preflight.json").write_text(json.dumps(value), encoding="utf-8")

    def test_owned_fixture_starts_base_with_selected_venv_and_preserves_parent_environment(self):
        self.write_runtime(self.runtime())
        parent = {"Path": "unchanged search path", "PSModulePath": "unchanged shell modules",
                  "__PyVeNv_LaUnChEr__": "wrong venv", "pythonexecutable": "wrong interpreter",
                  "RESONANCE_NVDA_APP_PYTHON": str(self.adapter.app_python),
                  "RESONANCE_NVDA_APP_BASE_PYTHON": str(self.adapter.app_base_python)}
        original = dict(parent)
        child = mock.Mock(pid=9012)
        child.wait.return_value = 0
        with mock.patch.object(self.harness.os, "environ", parent), \
             mock.patch.object(self.harness.subprocess, "Popen", return_value=child) as start:
            self.adapter._runtime_preflight()
        self.assertEqual(parent, original)
        command = start.call_args.args[0]
        self.assertEqual(command[:5], [str(self.adapter.app_base_python), "-I", "-B", "-X", "utf8"])
        self.assertEqual(command[5], str(self.adapter.project / "tests/nvda/fixture_host.py"))
        self.assertIn("--runtime-preflight", command)
        expected = {key: value for key, value in original.items()
                    if key.upper() not in ("__PYVENV_LAUNCHER__", "PYTHONEXECUTABLE")}
        expected["__PYVENV_LAUNCHER__"] = str(self.adapter.app_python)
        self.assertEqual(start.call_args.kwargs["env"], expected)
        child.wait.assert_called_once_with(timeout=20)
        child.kill.assert_not_called()
        self.assertEqual(self.adapter.report["interpreter_preflight"]["pid"], child.pid)
        self.assertEqual(self.adapter.report["status"], "FAIL")
        self.assertEqual(self.adapter.report["cases"], [])

    def test_runtime_preflight_requires_exact_owned_pid_and_selected_runtime(self):
        for key, wrong in (
                ("pid", 9013), ("pid", True), ("executable", str(self.root / "other.exe")),
                ("base_executable", str(self.root / "other.exe")), ("prefix", str(self.root / "other")),
                ("base_prefix", str(self.root / "other")), ("isolated", False),
                ("version", [3, 13]), ("pointer_bits", 32), ("implementation", "other")):
            with self.subTest(field=key, value=wrong):
                value = self.runtime()
                value[key] = wrong
                self.write_runtime(value)
                child = mock.Mock(pid=9012)
                child.wait.return_value = 0
                with mock.patch.object(self.harness.subprocess, "Popen", return_value=child):
                    with self.assertRaises(AssertionError):
                        self.adapter._runtime_preflight()
                self.assertNotIn("interpreter_preflight", self.adapter.report)
                self.assertEqual(self.adapter.report["status"], "FAIL")

    def test_runtime_preflight_rejects_unselected_installed_module_origins(self):
        for field, wrong in (("origin", str(self.root / "global/site-packages/module.py")),
                             ("outside_checkout", False), ("matched_checkout", False),
                             ("inside_selected_environment", False)):
            with self.subTest(field=field):
                value = self.runtime()
                value["installed_origins"][self.names[0]][field] = wrong
                with self.assertRaisesRegex(AssertionError, "selected installed venv"):
                    self.adapter._check_runtime_identity(value, pid=9012)

    def test_runtime_preflight_rejects_failed_child_even_with_a_valid_receipt(self):
        self.write_runtime(self.runtime())
        child = mock.Mock(pid=9012)
        child.wait.return_value = 3
        with mock.patch.object(self.harness.subprocess, "Popen", return_value=child):
            with self.assertRaisesRegex(AssertionError, "exited with code 3"):
                self.adapter._runtime_preflight()
        self.assertNotIn("interpreter_preflight", self.adapter.report)
        self.assertEqual(self.adapter.report["status"], "FAIL")

    def test_runtime_preflight_settles_only_its_owned_timed_out_child(self):
        child = mock.Mock(pid=9012)
        child.wait.side_effect = [self.harness.subprocess.TimeoutExpired(["owned"], 20), 0]
        with mock.patch.object(self.harness.subprocess, "Popen", return_value=child):
            with self.assertRaisesRegex(AssertionError, "exceeded its deadline"):
                self.adapter._runtime_preflight()
        child.kill.assert_called_once_with()
        self.assertEqual(child.wait.call_args_list, [mock.call(timeout=20), mock.call(timeout=5)])
        self.assertNotIn("interpreter_preflight", self.adapter.report)

    def test_live_fixture_still_rejects_an_unrelated_state_pid(self):
        self.adapter.host = mock.Mock(pid=9012)
        self.adapter.host.poll.return_value = None
        self.adapter.state_path = self.root / "state.json"
        self.adapter.state_path.write_text(json.dumps({"phase": "ready", "pid": 9013}), encoding="utf-8")
        with self.assertRaisesRegex(AssertionError, "belongs to another process"):
            self.adapter._wait_state("ready")

    def test_fixture_runtime_checks_selected_venv_and_base_before_loading_application(self):
        environment = {"RESONANCE_NVDA_APP_PYTHON": str(self.adapter.app_python),
                       "RESONANCE_NVDA_APP_BASE_PYTHON": str(self.adapter.app_base_python)}
        attributes = {
            "platform": "win32", "flags": SimpleNamespace(isolated=1), "version_info": (3, 11, 9),
            "implementation": SimpleNamespace(name="cpython"), "executable": str(self.adapter.app_python),
            "_base_executable": str(self.adapter.app_base_python),
            "prefix": str(self.adapter.app_python.parent.parent),
            "base_prefix": str(self.adapter.app_base_python.parent),
        }
        with mock.patch.object(self.fixture.os, "environ", environment), \
             mock.patch.multiple(self.fixture.sys, **attributes):
            observed = self.fixture.runtime_identity()
        self.assertEqual(observed["executable"], str(self.adapter.app_python))
        self.assertEqual(observed["base_executable"], str(self.adapter.app_base_python))
        self.assertTrue(observed["isolated"])
        for key in ("executable", "_base_executable", "prefix", "base_prefix"):
            wrong = dict(attributes, **{key: str(self.root / "unselected")})
            with self.subTest(field=key), mock.patch.object(self.fixture.os, "environ", environment), \
                 mock.patch.multiple(self.fixture.sys, **wrong):
                with self.assertRaisesRegex(AssertionError, "selected application venv"):
                    self.fixture.runtime_identity()

    def test_matching_global_package_bytes_are_not_selected_venv_acceptance(self):
        project = self.adapter.project
        site = self.adapter.app_python.parent.parent / "Lib/site-packages"
        modules = {}
        for name in self.names:
            suffix = Path(*name.split(".")).with_suffix(".py")
            source, installed = project / "src" / suffix, site / suffix
            for path in (source, installed):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"# exact synthetic module bytes\n")
            modules[name] = SimpleNamespace(__file__=str(installed))
        with mock.patch.object(self.fixture.importlib, "import_module", side_effect=modules.__getitem__):
            observed = self.fixture.installed_origins(project, site)
            self.assertTrue(all(row["inside_selected_environment"] for row in observed.values()))
            original = modules[self.names[0]].__file__
            global_module = self.root / "global/site-packages/module.py"
            global_module.parent.mkdir(parents=True)
            global_module.write_bytes(Path(original).read_bytes())
            modules[self.names[0]].__file__ = str(global_module)
            with self.assertRaisesRegex(AssertionError, "selected venv and exact checkout"):
                self.fixture.installed_origins(project, site)
            modules[self.names[0]].__file__ = original
            Path(original).write_bytes(b"# changed module bytes\n")
            with self.assertRaisesRegex(AssertionError, "selected venv and exact checkout"):
                self.fixture.installed_origins(project, site)

class NvdaSyntheticOwnerCaption(unittest.TestCase):
    """Synthetic label/receipt contracts; no native speech is generated here."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location(
            "nvda_synthetic_owner_caption", PATH.with_name("fixture_host.py"))
        cls.fixture = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.fixture)

    def test_caption_keeps_all_nonce_values_in_a_unique_lowercase_alphabet(self):
        self.assertEqual(
            self.fixture.owner_caption("0123456789abcdef" * 2),
            "Resonance synthetic owner abcdefghijklmnopabcdefghijklmnop",
        )
        captions = set()
        for position in range(32):
            for digit in "0123456789abcdef":
                nonce = "0" * position + digit + "0" * (31 - position)
                caption = self.fixture.owner_caption(nonce)
                suffix = caption.removeprefix("Resonance synthetic owner ")
                self.assertRegex(suffix, r"^[a-p]{32}$")
                self.assertEqual(
                    "".join("0123456789abcdef"[ord(letter) - ord("a")] for letter in suffix),
                    nonce,
                )
                captions.add(caption)
        self.assertEqual(len(captions), 1 + 32 * 15)

    def test_original_mixed_nonce_announcements_still_fail_exact_caption_admission(self):
        # Both original ac262 artifact observations. NVDA's builtin dictionary
        # inserts spaces before a digit after a letter; admission must not be
        # weakened to erase those boundaries or accept a partial identity.
        observations = (
            ("en", "082e32fa365743109cb46b70a020bb73",
             "Resonance synthetic owner 082e 32fa 365743109cb 46b 70a 020bb 73  button"),
            ("uk", "6aada22363c04f3bacb1ebaae344df38",
             "Resonance synthetic owner 6aada 22363c 04f 3bacb 1ebaae 344df 38  button"),
        )
        for language, nonce, speech in observations:
            with self.subTest(language=language):
                case = next(row for row in valid_report()["cases"] if row["language"] == language)
                case["identity"]["owner_name"] = "Resonance synthetic owner " + nonce
                row = case["observations"][-1]
                row["speech"] = speech
                with self.assertRaisesRegex(AssertionError, "expected real control or state"):
                    receipt.validate_observation(row, case["identity"], language)

    def test_escape_requires_the_complete_encoded_caption_for_this_fixture(self):
        nonces = ("082e32fa365743109cb46b70a020bb73", "6aada22363c04f3bacb1ebaae344df38")
        for language, nonce, other_nonce in (("en", *nonces), ("uk", *reversed(nonces))):
            with self.subTest(language=language):
                case = next(row for row in valid_report()["cases"] if row["language"] == language)
                caption = self.fixture.owner_caption(nonce)
                case["identity"]["owner_name"] = caption
                row = case["observations"][-1]
                row["speech"] = caption + "  button"
                receipt.validate_observation(row, case["identity"], language)
                for wrong in (
                    self.fixture.owner_caption(other_nonce) + "  button",
                    caption[:-1] + "  button",
                    caption[:-16] + " " + caption[-16:] + "  button",
                    "Resonance synthetic owner button",
                ):
                    with self.subTest(speech=wrong):
                        row["speech"] = wrong
                        with self.assertRaisesRegex(AssertionError, "expected real control or state"):
                            receipt.validate_observation(row, case["identity"], language)


if __name__ == "__main__":
    unittest.main()
