"""Owned research-NVDA admission and cleanup contracts; no native acceptance.

Fixtures stop at the Windows/process boundary. They do not start NVDA, a
synthesizer, an application, a driver, or a physical keyboard session.
"""
from configparser import ConfigParser
import ast
import importlib.util
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


support = load("owned_research_runtime_contract", ROOT / "scripts/windows_nvda_reader_smoke.py")
research = load("owned_research_probe_contract", ROOT / "tests/ui/native_nvda_research_smoke.py")


class OwnedOptionsTests(unittest.TestCase):
    def options(self, **changes):
        values = dict(owned_source_receipt=None, source_commit=None,
                      source=None, speech_output="espeak")
        values.update(changes)
        return SimpleNamespace(**values)

    def test_legacy_installed_and_source_modes_remain_explicit(self):
        self.assertFalse(research.owned_source_options(self.options()))
        self.assertFalse(research.owned_source_options(
            self.options(source=Path("checkout"), speech_output="text")))

    def test_complete_owned_request_requires_source_and_genuine_espeak(self):
        self.assertTrue(research.owned_source_options(self.options(
            owned_source_receipt=Path("receipt.json"), source=Path("checkout"),
            source_commit="a" * 40)))

    def test_partial_or_text_only_owned_request_cannot_fall_back_to_legacy(self):
        complete = dict(owned_source_receipt=Path("receipt.json"), source=Path("checkout"),
                        source_commit="a" * 40)
        requests = (
            dict(source_commit="a" * 40),
            {**complete, "source": None},
            {**complete, "source_commit": None},
            {**complete, "speech_output": "text"},
        )
        for request in requests:
            with self.subTest(request=request), self.assertRaises(ValueError):
                research.owned_source_options(self.options(**request))


class ResearchProfileTests(unittest.TestCase):
    def test_fresh_profile_disables_modal_prompts_without_overwriting_existing_profile(self):
        # Exercise the real profile writer, but stop exactly before process
        # creation. This fixture never executes NVDA or the dummy executable.
        class LaunchBlocked(RuntimeError):
            pass

        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            portable = root / "portable"
            portable.mkdir()
            executable = portable / "nvda.exe"
            executable.write_bytes(b"Synthetic unexecuted executable fixture")
            profile = root / "fresh-profile"
            log = root / "nvda.log"
            with patch.object(research.subprocess, "run",
                              return_value=SimpleNamespace(returncode=1)) as check_running, \
                 patch.object(research.subprocess, "Popen", side_effect=LaunchBlocked) as launch:
                with self.assertRaises(LaunchBlocked):
                    research.start_nvda(portable, profile, log, "espeak")
                check_running.assert_called_once_with(
                    [str(executable), "--check-running"], timeout=15,
                    check=False, capture_output=True)
                self.assertEqual(launch.call_count, 1)
                self.assertIn("--config-path=" + str(profile), launch.call_args.args[0])
                config_path = profile / "nvda.ini"
                before = config_path.read_bytes()
                config = ConfigParser()
                config.read_string(before.decode("utf-8"))
                self.assertFalse(config.getboolean("general", "askToExit"))
                self.assertFalse(config.getboolean("general", "showWelcomeDialogAtStartup"))
                self.assertFalse(config.getboolean("general", "saveConfigurationOnExit"))
                self.assertTrue(config.getboolean("update", "askedAllowUsageStats"))
                self.assertFalse(config.getboolean("update", "allowUsageStats"))
                self.assertEqual(config.get("speech", "synth"), "espeak")
                self.assertEqual(config.get("keyboard", "keyboardLayout"), "desktop")
                self.assertEqual(config.getint("keyboard", "NVDAModifierKeys"), 4)
                reader_profile, _, _ = support.isolated_profile(root / "reader-private", root / "reader-events")
                reader_config = ConfigParser()
                reader_config.read(reader_profile / "nvda.ini", encoding="utf-8")
                self.assertEqual(reader_config.get("keyboard", "keyboardLayout"), "desktop")
                self.assertEqual(reader_config.getint("keyboard", "NVDAModifierKeys"), 4)
                observer = profile / "scratchpad/globalPlugins/resonanceAcceptance.py"
                self.assertEqual(observer.read_bytes(),
                    (ROOT / "tests/ui/nvda_capture_plugin.py").read_bytes())

                # A repeated call must refuse the existing directory before any
                # profile write or launch, even if no NVDA process is active.
                launch.reset_mock()
                with self.assertRaises(FileExistsError):
                    research.start_nvda(portable, profile, log, "espeak")
                launch.assert_not_called()
                self.assertEqual(config_path.read_bytes(), before)


class OwnedProcess:
    """A process-handle boundary fixture, never an NVDA replacement."""
    pid = 5321

    def __init__(self, *, exit_code=0, timeout=False, already_exited=False):
        self.exit_code = exit_code
        self.returncode = exit_code if already_exited else None
        self.timeout = timeout
        self.terminated = 0
        self.waits = []

    def poll(self):
        return self.returncode

    def wait(self, timeout):
        self.waits.append(timeout)
        if self.timeout and not self.terminated:
            raise subprocess.TimeoutExpired("owned-process-fixture", timeout)
        if self.returncode is None:
            self.returncode = self.exit_code
        return self.returncode

    def terminate(self):
        self.terminated += 1
        self.returncode = -15


class OwnedShutdownTests(unittest.TestCase):
    def native(self, *, hwnd=68, posts=True):
        return SimpleNamespace(FindWindowW=Mock(return_value=hwnd),
                               PostMessageW=Mock(return_value=posts))

    def test_verified_window_receives_quit_and_normal_exit_is_recorded(self):
        process, native, observed = OwnedProcess(), self.native(), {}
        with patch.object(support, "window_pid", return_value=process.pid):
            support.shutdown_owned_nvda(process, native, observed)
        native.PostMessageW.assert_called_once_with(68, 0x0012, 0, 0)
        self.assertEqual(process.terminated, 0)
        self.assertEqual(process.waits, [15])
        self.assertEqual(observed, dict(status="PASS", owned_pid=process.pid,
            forced_termination=False, window_handle=68,
            request="WM_QUIT to owned PID window", exit_code=0))

    def test_foreign_window_is_never_sent_quit_and_only_owned_handle_is_terminated(self):
        process, native, observed = OwnedProcess(), self.native(), {}
        with patch.object(support, "window_pid", return_value=9999), \
             self.assertRaisesRegex(AssertionError, "not owned"):
            support.shutdown_owned_nvda(process, native, observed)
        native.PostMessageW.assert_not_called()
        self.assertEqual(process.terminated, 1)
        self.assertEqual(process.waits, [10])
        self.assertEqual(observed["status"], "FAIL")
        self.assertTrue(observed["forced_termination"])

    def test_absent_window_does_not_authorize_any_native_message(self):
        process, native, observed = OwnedProcess(), self.native(hwnd=0), {}
        with patch.object(support, "window_pid") as owner, self.assertRaises(AssertionError):
            support.shutdown_owned_nvda(process, native, observed)
        owner.assert_not_called()
        native.PostMessageW.assert_not_called()
        self.assertEqual(process.terminated, 1)
        self.assertEqual(observed["status"], "FAIL")

    def test_rejected_quit_is_failure_even_when_owned_fallback_stops_process(self):
        process, native, observed = OwnedProcess(), self.native(posts=False), {}
        with patch.object(support, "window_pid", return_value=process.pid), \
             self.assertRaisesRegex(AssertionError, "Could not close"):
            support.shutdown_owned_nvda(process, native, observed)
        self.assertEqual(process.terminated, 1)
        self.assertEqual(observed["status"], "FAIL")
        self.assertNotIn("request", observed)

    def test_shutdown_timeout_remains_failure_after_owned_fallback(self):
        process, native, observed = OwnedProcess(timeout=True), self.native(), {}
        with patch.object(support, "window_pid", return_value=process.pid), \
             self.assertRaises(subprocess.TimeoutExpired):
            support.shutdown_owned_nvda(process, native, observed)
        self.assertEqual(process.waits, [15, 10])
        self.assertEqual(process.terminated, 1)
        self.assertEqual(observed["status"], "FAIL")

    def test_premature_exit_never_counts_as_controlled_shutdown(self):
        for code in (0, 7):
            process, native, observed = OwnedProcess(exit_code=code, already_exited=True), self.native(), {}
            with self.subTest(code=code), self.assertRaisesRegex(AssertionError, "before controlled"):
                support.shutdown_owned_nvda(process, native, observed)
            native.FindWindowW.assert_not_called()
            native.PostMessageW.assert_not_called()
            self.assertEqual(process.terminated, 0)
            self.assertEqual(observed["status"], "FAIL")

    def test_nonzero_graceful_exit_is_not_passed_or_sent_another_quit(self):
        process, native, observed = OwnedProcess(exit_code=7), self.native(), {}
        with patch.object(support, "window_pid", return_value=process.pid), \
             self.assertRaisesRegex(AssertionError, "successfully"):
            support.shutdown_owned_nvda(process, native, observed)
        self.assertEqual(native.PostMessageW.call_count, 1)
        self.assertEqual(process.terminated, 0)
        self.assertEqual(observed["status"], "FAIL")


class ProductLocationsTests(unittest.TestCase):
    def test_fresh_locations_restore_existing_and_absent_environment_on_failure(self):
        with TemporaryDirectory() as temporary, patch.dict(os.environ, {"APPDATA": "original-profile"}):
            os.environ.pop("LOCALAPPDATA", None)
            root = Path(temporary)
            with self.assertRaisesRegex(RuntimeError, "fixture failure"):
                with support.isolated_product_locations(root):
                    self.assertEqual(Path(os.environ["APPDATA"]), root / "appdata")
                    self.assertEqual(Path(os.environ["LOCALAPPDATA"]), root / "localappdata")
                    self.assertTrue((root / "appdata").is_dir())
                    self.assertTrue((root / "localappdata").is_dir())
                    raise RuntimeError("fixture failure")
            self.assertEqual(os.environ["APPDATA"], "original-profile")
            self.assertNotIn("LOCALAPPDATA", os.environ)


class ResearchModuleOriginsTests(unittest.TestCase):
    required = ("bootstrap", "carr_library.application", "carr_library.ui.desktop_app",
                "carr_library.ui.federated_search")

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.checkout = Path(temporary.name)
        self.modules = {}
        for name in ("carr_library", *self.required):
            pieces = name.split(".")
            directory = self.checkout / ("bootstrap" if pieces[0] == "bootstrap" else "src/carr_library")
            relative = Path("__init__.py") if len(pieces) == 1 else Path(*pieces[1:]).with_suffix(".py")
            filename = directory / relative
            filename.parent.mkdir(parents=True, exist_ok=True)
            filename.write_text("# Synthetic module-origin fixture\n", encoding="utf-8")
            module = ModuleType(name)
            module.__file__ = str(filename)
            if len(pieces) == 1:
                module.__path__ = [str(directory)]
            self.modules[name] = module

    def observe(self):
        # Replace only this helper's sys reference, not the interpreter inventory.
        with patch.object(support, "CHECKOUT", self.checkout), \
             patch.object(support, "sys", SimpleNamespace(modules=self.modules)), \
             patch.object(support.sysconfig, "get_paths", return_value={"purelib": str(self.checkout / "installed")}):
            return support.module_origins("source", required_modules=self.required)

    def test_research_scope_requires_its_real_modules_without_forcing_reader_imports(self):
        self.assertEqual(set(self.observe()), set(self.modules))
        self.assertNotIn("carr_library.reader.reading_state", self.modules)

    def test_research_scope_cannot_omit_bootstrap_identity(self):
        del self.modules["bootstrap"]
        with self.assertRaisesRegex(AssertionError, "Required production module.*bootstrap"):
            self.observe()



class FailureLoopTests(unittest.TestCase):
    def test_failure_schedules_the_retained_outer_loop_even_while_modal_is_active(self):
        # Execute the shipped callback. A queued callback can still run inside
        # the nested modal; only the retained outer loop is the right owner.
        tree = ast.parse((ROOT / "tests/ui/native_nvda_research_smoke.py").read_text(encoding="utf-8"))
        node = next(node for node in ast.walk(tree)
                    if isinstance(node, ast.FunctionDef) and node.name == "fail")
        for modal in (True, False):
            with self.subTest(modal=modal):
                calls, failures = [], []
                class Dialog:
                    def IsModal(self):
                        return modal
                    def EndModal(self, result):
                        calls.append(("end-modal", result))
                class OuterLoop:
                    def ScheduleExit(self, result):
                        calls.append(("owned-outer-exit", result))
                # Neither a global active-loop exit nor a callback queue is
                # provided: both address the wrong lifetime in the baseline.
                wx = SimpleNamespace(Dialog=Dialog, ID_CANCEL=9,
                                     GetTopLevelWindows=lambda: [Dialog()])
                scope = dict(wx=wx, probe_loop=OuterLoop(), failures=failures)
                exec(compile(ast.Module(body=[node], type_ignores=[]),
                             "<actual NVDA failure callback>", "exec"), scope)
                scope["fail"]("the original actual speech failure")
                self.assertEqual(failures, ["the original actual speech failure"])
                expected = [("end-modal", 9)] if modal else []
                self.assertEqual(calls, expected + [("owned-outer-exit", 1)])


class NativeNvdaKeyTests(unittest.TestCase):
    def test_native_command_requires_owned_foreground_and_releases_its_modifier(self):
        calls = []
        def verify():
            calls.append("foreground")
        simulator = SimpleNamespace(
            KeyDown=lambda key: calls.append(("down", key)) or True,
            Char=lambda key: calls.append(("command", key)) or True,
            KeyUp=lambda key: calls.append(("up", key)) or True)
        support.press_nvda_key(simulator, 81, insert_key=45, verify_foreground=verify)
        self.assertEqual(calls, ["foreground", ("down", 45), "foreground",
                                 ("command", 81), ("up", 45)])

    def test_absent_or_changed_foreground_never_sends_a_command(self):
        for fail_at in (1, 2):
            with self.subTest(fail_at=fail_at):
                calls, checks = [], []
                primary = RuntimeError("owned foreground was lost")
                def verify():
                    checks.append(None)
                    if len(checks) == fail_at:
                        raise primary
                simulator = SimpleNamespace(
                    KeyDown=lambda key: calls.append(("down", key)) or True,
                    Char=lambda key: calls.append(("command", key)) or True,
                    KeyUp=lambda key: calls.append(("up", key)) or True)
                with self.assertRaises(RuntimeError) as caught:
                    support.press_nvda_key(simulator, 81, insert_key=45, verify_foreground=verify)
                self.assertIs(caught.exception, primary)
                self.assertEqual(calls, [] if fail_at == 1 else [("down", 45), ("up", 45)])

    def test_command_interrupt_preserves_primary_after_modifier_release_failure(self):
        for primary in (RuntimeError("command failed"), KeyboardInterrupt("command interrupted")):
            with self.subTest(primary=type(primary).__name__):
                simulator = SimpleNamespace(
                    KeyDown=Mock(return_value=True), Char=Mock(side_effect=primary),
                    KeyUp=Mock(side_effect=OSError("owned release failed")))
                with self.assertRaises(type(primary)) as caught:
                    support.press_nvda_key(simulator, 81, insert_key=45, verify_foreground=lambda: None)
                self.assertIs(caught.exception, primary)
                simulator.KeyUp.assert_called_once_with(45)
                self.assertTrue(any("owned release failed" in note
                                    for note in getattr(primary, "__notes__", ())))

    def test_native_refusal_and_release_only_failure_cannot_publish_success(self):
        for down, command, up, message in (
            (False, True, True, "modifier key"),
            (True, False, False, "command key"),
            (True, True, False, "release"),
        ):
            with self.subTest(down=down, command=command, up=up):
                simulator = SimpleNamespace(
                    KeyDown=Mock(return_value=down), Char=Mock(return_value=command),
                    KeyUp=Mock(return_value=up))
                with self.assertRaisesRegex(AssertionError, message):
                    support.press_nvda_key(simulator, 81, insert_key=45, verify_foreground=lambda: None)
                simulator.KeyUp.assert_called_once_with(45)
                self.assertEqual(simulator.Char.call_count, int(down))

class CheckStateEventTests(unittest.TestCase):
    def test_actual_queued_checkbox_state_requires_exact_native_role_owner_and_state(self):
        original = {
            "kind": "synth_speech", "sequence": 17, "text": "not checked",
            "focus": {"process_id": 71, "window_handle": 81,
                      "name": "NVDA synthetic library", "role": "CHECKBOX",
                      "states": ["FOCUSED", "SELECTED"]},
        }
        def observed(row, checked=False):
            return research.observed_check_states(
                [row], event_kind="synth_speech", process_id=71,
                window_handle=81, checked=checked)
        self.assertEqual(observed(original), [original])
        positive = {**original, "text": "checked",
                    "focus": {**original["focus"], "states": ["FOCUSED", "CHECKED"]}}
        self.assertEqual(observed(positive, True), [positive])
        self.assertEqual(observed(positive, False), [])
        self.assertEqual(observed(original, True), [])
        for field, replacement in (
                ("role", "LISTITEM"), ("process_id", 72), ("window_handle", 82),
                ("name", "Different library"), ("states", ["CHECKED"]),
                ("states", ["SELECTED"]), ("states", None)):
            with self.subTest(field=field, replacement=replacement):
                self.assertEqual(observed({**original, "focus": {
                    **original["focus"], field: replacement}}), [])
        self.assertEqual(observed({**original, "kind": "generated_speech"}), [])
        self.assertEqual(observed({**original, "focus": {}}), [])


if __name__ == "__main__":
    unittest.main()
