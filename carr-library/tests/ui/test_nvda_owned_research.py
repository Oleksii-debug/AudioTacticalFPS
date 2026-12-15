"""Owned research-NVDA admission and cleanup contracts; no native acceptance.

Fixtures stop at the Windows/process boundary. They do not start NVDA, a
synthesizer, an application, a driver, or a physical keyboard session.
"""
from configparser import ConfigParser
from concurrent.futures import ThreadPoolExecutor
import ast
import importlib.util
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Event
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from carr_library.audio import capture_process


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
                 patch.object(capture_process, "start_owned_process", side_effect=LaunchBlocked) as launch:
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

    def test_verified_window_receives_close_and_normal_exit_is_recorded(self):
        process, native, observed = OwnedProcess(), self.native(), {}
        with patch.object(support, "window_pid", return_value=process.pid):
            support.shutdown_owned_nvda(process, native, observed)
        native.FindWindowW.assert_called_once_with('wxWindowNR', 'NVDA')
        native.PostMessageW.assert_called_once_with(68, 0x0010, 0, 0)
        self.assertEqual(process.terminated, 0)
        self.assertEqual(process.waits, [15])
        self.assertEqual(observed, dict(status="PASS", owned_pid=process.pid,
            forced_termination=False, window_handle=68,
            request="WM_CLOSE to owned PID window", exit_code=0))

    def test_foreign_window_is_never_sent_close_and_only_owned_handle_is_terminated(self):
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

    def test_compatibility_message_window_cannot_substitute_for_main_frame(self):
        process, native, observed = OwnedProcess(), self.native(), {}
        windows = {('wxWindowClassNR', 'NVDA'): 91}
        native.FindWindowW.side_effect = lambda cls, title: windows.get((cls, title), 0)
        with patch.object(support, "window_pid", return_value=process.pid) as owner, \
             self.assertRaisesRegex(AssertionError, "not owned"):
            support.shutdown_owned_nvda(process, native, observed)
        native.FindWindowW.assert_called_once_with('wxWindowNR', 'NVDA')
        owner.assert_not_called()
        native.PostMessageW.assert_not_called()
        self.assertEqual(process.terminated, 1)
        self.assertEqual(process.waits, [10])
        self.assertEqual(observed, dict(status="FAIL", owned_pid=process.pid,
            forced_termination=True, exit_code=-15))

    def test_rejected_close_is_failure_even_when_owned_fallback_stops_process(self):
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

    def test_nonzero_exit_is_retained_without_pass_or_another_close(self):
        for code in (7, 0xC0000005):
            with self.subTest(code=code):
                process, native, observed = OwnedProcess(exit_code=code), self.native(), {}
                with patch.object(support, "window_pid", return_value=process.pid), \
                     self.assertRaisesRegex(AssertionError, "successfully"):
                    support.shutdown_owned_nvda(process, native, observed)
                native.PostMessageW.assert_called_once_with(68, 0x0010, 0, 0)
                self.assertEqual(process.waits, [15])
                self.assertEqual(process.terminated, 0)
                self.assertEqual(observed, dict(status="FAIL", owned_pid=process.pid,
                    forced_termination=False, window_handle=68,
                    request="WM_CLOSE to owned PID window", exit_code=code))


class DirectorLiveShutdownTests(unittest.TestCase):
    """Exercise the actual generator against the existing process boundary."""

    def fixture(self, process=None, *, running=True, window_owner=None):
        process = process or OwnedProcess()
        state = SimpleNamespace(running=running, report={}, retirement={}, process=process)
        native = SimpleNamespace(FindWindowW=Mock(return_value=68),
                                 PostMessageW=Mock(return_value=True))
        executor = ThreadPoolExecutor(max_workers=1)
        self.addCleanup(executor.shutdown, wait=True)
        self.enterContext(patch.object(support, "window_pid",
            return_value=process.pid if window_owner is None else window_owner))
        def wait(predicate, label, timeout):
            yield predicate, label, timeout
        api = SimpleNamespace(require=support.require,
            shutdown_owned_nvda=support.shutdown_owned_nvda,
            observe_owned_audio=Mock(return_value={"status": "observed before shutdown"}))
        namespace = dict(support=api, process=process, native=native,
            report=state.report, retirement=state.retirement, endpoint=None,
            gui=SimpleNamespace(IsMainLoopRunning=lambda: state.running),
            frame=SimpleNamespace(executor=executor), wait=wait)
        tree = ast.parse(Path(research.__file__).read_text(encoding="utf-8"))
        node, = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
                 and n.name == "retire_director_nvda"]
        exec(compile(ast.Module(body=[node], type_ignores=[]), research.__file__, "exec"), namespace)
        state.driver = namespace["retire_director_nvda"]()
        state.native, state.api = native, api
        return state

    def test_owned_exit_can_wait_for_gui_dispatch_without_blocking_its_thread(self):
        entered, dispatched = Event(), Event()
        class AwaitingDispatch(OwnedProcess):
            def wait(self, timeout):
                self.waits.append(timeout)
                entered.set()
                if not dispatched.wait(0.5):
                    raise subprocess.TimeoutExpired("GUI dispatch was blocked", timeout)
                self.returncode = 0
                return 0
        f = self.fixture(AwaitingDispatch())
        ready, _, timeout = next(f.driver)
        self.assertEqual(timeout, 27)
        self.assertTrue(entered.wait(0.5))
        self.assertFalse(ready())
        self.assertTrue(f.running)
        dispatched.set()  # The same caller remains able to dispatch the GUI.
        f.retirement["future"].result(timeout=1)
        self.assertTrue(ready())
        with self.assertRaises(StopIteration):
            next(f.driver)
        self.assertEqual(f.process.waits, [15])
        self.assertEqual(f.process.terminated, 0)
        self.assertEqual(f.native.PostMessageW.call_count, 1)
        self.assertEqual(f.report["nvda_shutdown"]["exit_code"], 0)
        self.assertEqual(f.report["nvda_shutdown_dispatch"], "native_main_loop")
        f.api.observe_owned_audio.assert_called_once_with(None, f.process)

    def test_stopped_dispatcher_refuses_before_native_quit_or_worker_submission(self):
        f = self.fixture(running=False)
        with self.assertRaisesRegex(AssertionError, "live native GUI"):
            next(f.driver)
        self.assertEqual(f.retirement, {})
        self.assertEqual(f.process.waits, [])
        f.native.PostMessageW.assert_not_called()
        f.api.observe_owned_audio.assert_not_called()

    def test_dispatcher_must_still_be_alive_after_normal_process_exit(self):
        f = self.fixture()
        next(f.driver)
        f.retirement["future"].result(timeout=1)
        f.running = False
        with self.assertRaisesRegex(AssertionError, "before native GUI retirement"):
            next(f.driver)
        self.assertNotIn("nvda_shutdown_dispatch", f.report)
        self.assertEqual(f.process.returncode, 0)

    def test_foreign_window_worker_failure_is_never_promoted_to_retirement(self):
        f = self.fixture(window_owner=9999)
        next(f.driver)
        with self.assertRaisesRegex(AssertionError, "not owned"):
            f.retirement["future"].result(timeout=1)
        with self.assertRaisesRegex(AssertionError, "not owned"):
            next(f.driver)
        f.native.PostMessageW.assert_not_called()
        self.assertTrue(f.report["nvda_shutdown"]["forced_termination"])
        self.assertNotIn("nvda_shutdown_dispatch", f.report)

    def test_nonzero_process_exit_remains_failure_through_the_worker(self):
        f = self.fixture(OwnedProcess(exit_code=7))
        next(f.driver)
        with self.assertRaisesRegex(AssertionError, "successfully"):
            f.retirement["future"].result(timeout=1)
        with self.assertRaisesRegex(AssertionError, "successfully"):
            next(f.driver)
        self.assertEqual(f.native.PostMessageW.call_count, 1)
        self.assertEqual(f.process.terminated, 0)
        self.assertNotIn("nvda_shutdown_dispatch", f.report)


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


class NativeFailureRegressionTests(unittest.TestCase):
    def test_both_fresh_profiles_explicitly_choose_the_pinned_language_voice(self):
        for language, voice in (("en", "en"), ("uk", "uk")):
            with self.subTest(language=language), TemporaryDirectory() as temporary:
                root = Path(temporary)
                (root / "nvda.exe").write_bytes(b"Never executed")
                with patch.object(research.subprocess, "run", return_value=SimpleNamespace(returncode=1)), \
                     patch.object(capture_process, "start_owned_process", side_effect=RuntimeError("launch boundary")):
                    with self.assertRaisesRegex(RuntimeError, "launch boundary"):
                        research.start_nvda(root, root / "profile", root / "nvda.log", "espeak",
                                            ui_language=language)
                config = ConfigParser()
                config.read(root / "profile/nvda.ini", encoding="utf-8")
                self.assertEqual(config.get("[espeak]", "voice"), voice)
                self.assertEqual(config.get("general", "language"), "en")
                self.assertEqual(config.get("keyboard", "keyboardLayout"), 'desktop')
                self.assertEqual(config.getint("keyboard", "NVDAModifierKeys"), 6)

    def test_failure_inside_modal_schedules_the_outer_loop_and_preserves_reason(self):
        failures, actions, state = [], [], {}
        class Modal:
            def IsModal(self):
                return True
            def EndModal(self, value):
                actions.append(("modal", value))
        outer = SimpleNamespace(ScheduleExit=lambda: actions.append("outer exit"))
        namespace = dict(failures=failures, state=state,
            args=SimpleNamespace(journey="research"),
            timers=[SimpleNamespace(Stop=lambda: actions.append("timer stopped"))],
            wx=SimpleNamespace(Dialog=Modal, ID_CANCEL=0, GetTopLevelWindows=lambda: [Modal()]),
            gui=SimpleNamespace(GetMainLoop=lambda: outer,
                ExitMainLoop=lambda: actions.append("ineffective active-loop exit")),
            traceback=research.traceback)
        tree = ast.parse(Path(research.__file__).read_text(encoding="utf-8"))
        node, = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "fail"]
        exec(compile(ast.Module(body=[node], type_ignores=[]), research.__file__, "exec"), namespace)
        namespace["fail"]("original speech timeout")
        self.assertEqual(failures, ["original speech timeout"])
        self.assertIn("outer exit", actions)
        self.assertIn("timer stopped", actions)
        self.assertIn(("modal", 0), actions)
        self.assertNotIn("ineffective active-loop exit", actions)

    def test_primary_reason_survives_all_cleanup_errors_and_repeated_watchdog(self):
        failures, actions, state = [], [], {}
        def broken(label):
            def invoke(*args):
                actions.append(label)
                raise RuntimeError(label)
            return invoke
        class Modal:
            def IsModal(self):
                return True
            EndModal = broken('modal')
        state['native_reader'] = SimpleNamespace(close=broken('keys'))
        outer = SimpleNamespace(ScheduleExit=broken('outer'))
        namespace = dict(failures=failures, state=state,
            args=SimpleNamespace(journey="research"),
            timers=[SimpleNamespace(Stop=broken('timer'))],
            wx=SimpleNamespace(Dialog=Modal, ID_CANCEL=0, GetTopLevelWindows=lambda: [Modal()]),
            gui=SimpleNamespace(GetMainLoop=lambda: outer), traceback=research.traceback)
        tree = ast.parse(Path(research.__file__).read_text(encoding='utf-8'))
        node, = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'fail']
        exec(compile(ast.Module(body=[node], type_ignores=[]), research.__file__, 'exec'), namespace)
        namespace['fail']('original speech timeout')
        namespace['fail']('later watchdog')
        self.assertEqual(actions, ['keys', 'timer', 'outer', 'modal'])
        self.assertEqual(failures[0], 'original speech timeout')
        self.assertEqual(len(failures), 5)
        self.assertNotIn('later watchdog', failures)


    def test_director_failure_dispatches_only_one_deferred_unwind(self):
        failures, actions, state = [], [], {}
        unwind = object()
        namespace = dict(failures=failures, state=state,
            args=SimpleNamespace(journey="director"), unwind_director=unwind,
            timers=[SimpleNamespace(Stop=lambda: actions.append("timer stopped"))],
            wx=SimpleNamespace(CallAfter=lambda callback: actions.append(callback)),
            gui=SimpleNamespace(), traceback=research.traceback)
        tree = ast.parse(Path(research.__file__).read_text(encoding="utf-8"))
        node, = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "fail"]
        exec(compile(ast.Module(body=[node], type_ignores=[]), research.__file__, "exec"), namespace)
        namespace["fail"]("original director error")
        namespace["fail"]("later watchdog")
        self.assertEqual(failures, ["original director error"])
        self.assertEqual(actions, ["timer stopped", unwind])
        self.assertTrue(state["failed"])


class DirectorDiscoveryDiagnosticTests(unittest.TestCase):
    def test_live_worker_stack_is_read_without_locals_or_interrupting_the_job(self):
        entered, release = Event(), Event()

        def discovery_wait():
            private_value = "synthetic private value must not enter the receipt"
            entered.set()
            release.wait()
            return private_value

        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="audio-studio") as executor:
            future = executor.submit(discovery_wait)
            try:
                self.assertTrue(entered.wait(2))
                observed = research.director_voice_discovery_snapshot([])
                worker, = [row for row in observed["threads"]
                           if row["name"].startswith("audio-studio")]
                self.assertIn("discovery_wait", [row["function"] for row in worker["stack"]])
                self.assertNotIn("synthetic private value", research.json.dumps(observed))
                self.assertFalse(future.done())
                self.assertFalse(release.is_set())
            finally:
                release.set()
            self.assertEqual(future.result(2), "synthetic private value must not enter the receipt")

    def test_native_state_is_read_without_values_or_control_mutation(self):
        parent = SimpleNamespace(GetHandle=lambda: 81)
        control = SimpleNamespace(GetHandle=lambda: 82, GetName=lambda: "Script",
            GetParent=lambda: parent, IsShown=lambda: True, IsEnabled=lambda: False,
            IsThisEnabled=lambda: True, GetChildren=lambda: [],
            GetValue=Mock(side_effect=AssertionError("private value read")), Enable=Mock(), SetFocus=Mock())
        observed = research.director_voice_discovery_snapshot([control], waiting_control=control)
        self.assertEqual(observed["controls"], [dict(type="SimpleNamespace", handle=82,
            name="Script", parent_handle=81, shown=True, enabled=False, this_enabled=True)])
        control.GetValue.assert_not_called()
        control.Enable.assert_not_called()
        control.SetFocus.assert_not_called()

    def test_control_walk_is_bounded_and_survives_cycles_and_destroyed_windows(self):
        def control(handle, children):
            return SimpleNamespace(GetHandle=lambda: handle, GetName=lambda: "control" * 100,
                GetParent=lambda: None, IsShown=lambda: True, IsEnabled=lambda: False,
                IsThisEnabled=lambda: False, GetChildren=lambda: children)
        children = []
        root = control(1, children)
        destroyed = SimpleNamespace(GetParent=Mock(side_effect=RuntimeError("private error text")))
        children.extend([root, destroyed] + [control(index, []) for index in range(2, 200)])
        observed = research.director_voice_discovery_snapshot([root])
        self.assertLessEqual(len(observed["threads"]), 16)
        self.assertTrue(all(len(row["stack"]) <= 24 for row in observed["threads"]))
        self.assertLessEqual(len(observed["controls"]), 96)
        self.assertTrue(observed["controls_truncated"])
        self.assertEqual(sum(row.get("handle") == 1 for row in observed["controls"]), 1)
        self.assertIn({"type": "SimpleNamespace", "unavailable": "RuntimeError"}, observed["controls"])
        self.assertTrue(all(len(row.get("name", "")) <= 160 for row in observed["controls"]))
        self.assertNotIn("private error text", research.json.dumps(observed))

    def step_fixture(self, *, ready=False, journey="director", label="Studio voice discovery settled"):
        failures, report = [], {"status": "RUNNING", "checks": []}
        snapshot = Mock(return_value={"threads": [], "controls": []})
        native = SimpleNamespace(CallLater=Mock())
        class WaitingControl:
            def IsEnabled(self):
                return ready
        control = WaitingControl()
        namespace = dict(failures=failures, report=report,
            pending=[(control.IsEnabled, label, 0)], args=SimpleNamespace(journey=journey),
            state={"director_modal_stack": [object()]}, monotonic=lambda: 1,
            director_voice_discovery_snapshot=snapshot,
            driver=iter([(lambda: False, "next gate", 30)]), timers=[], wx=native,
            traceback=research.traceback, fail=failures.append)
        tree = ast.parse(Path(research.__file__).read_text(encoding="utf-8"))
        node, = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "step"]
        exec(compile(ast.Module(body=[node], type_ignores=[]), research.__file__, "exec"), namespace)
        return namespace, snapshot

    def test_timeout_records_snapshot_and_keeps_original_failure(self):
        namespace, snapshot = self.step_fixture()
        namespace["step"]()
        snapshot.assert_called_once_with(namespace["state"]["director_modal_stack"],
                                         waiting_control=namespace["pending"][0][0].__self__)
        self.assertEqual(namespace["report"]["voice_discovery_timeout"], snapshot.return_value)
        self.assertIn("TimeoutError: Studio voice discovery settled", namespace["failures"][0])
        self.assertEqual(namespace["report"]["checks"], [])
        namespace["wx"].CallLater.assert_not_called()

    def test_snapshot_error_cannot_replace_the_original_timeout(self):
        namespace, snapshot = self.step_fixture()
        snapshot.side_effect = RuntimeError("private diagnostic failure")
        namespace["step"]()
        self.assertEqual(namespace["report"]["voice_discovery_timeout"], {"unavailable": "RuntimeError"})
        self.assertIn("TimeoutError: Studio voice discovery settled", namespace["failures"][0])
        self.assertNotIn("private diagnostic failure", namespace["failures"][0])

    def test_composed_discovery_predicate_retains_the_exact_pending_control(self):
        namespace, snapshot = self.step_fixture()
        cancel_control = object()
        namespace["state"]["director_voice_discovery_control"] = cancel_control
        namespace["pending"][0] = (lambda: False, "Studio voice discovery settled", 0)
        namespace["step"]()
        snapshot.assert_called_once_with(namespace["state"]["director_modal_stack"],
                                         waiting_control=cancel_control)
        self.assertIn("TimeoutError: Studio voice discovery settled", namespace["failures"][0])
        self.assertEqual(namespace["report"]["checks"], [])
        namespace["wx"].CallLater.assert_not_called()

    def test_success_and_unrelated_timeouts_do_not_collect_diagnostic(self):
        for options in ({"ready": True}, {"journey": "research"}, {"label": "another gate"}):
            with self.subTest(options=options):
                namespace, snapshot = self.step_fixture(**options)
                namespace["step"]()
                snapshot.assert_not_called()
                self.assertNotIn("voice_discovery_timeout", namespace["report"])
                if options.get("ready"):
                    self.assertEqual(namespace["failures"], [])
                    self.assertEqual(namespace["report"]["checks"], ["Studio voice discovery settled"])
                    self.assertEqual(namespace["pending"][0][2], 31)
                    namespace["wx"].CallLater.assert_called_once()
                else:
                    self.assertIn("TimeoutError:", namespace["failures"][0])
                    namespace["wx"].CallLater.assert_not_called()


class NativeSearchPageTests(unittest.TestCase):
    """Native input boundary fixtures; these do not claim NVDA execution."""

    def fixture(self, before_continuation=None):
        state = SimpleNamespace(now=0.0, count=0, next_enabled=False, status='old result')
        query = SimpleNamespace(GetName=lambda: 'query')
        results = SimpleNamespace(GetCount=lambda: state.count, GetName=lambda: 'results')
        next_page = SimpleNamespace(IsEnabled=lambda: state.next_enabled)
        status = SimpleNamespace(GetValue=lambda: state.status, GetName=lambda: 'status')
        state.focus = query
        frame = SimpleNamespace(working=False,
            operation_progress=SimpleNamespace(event=SimpleNamespace(token='old')))
        wx = SimpleNamespace(WXK_RETURN=13, MOD_ALT=1,
                             Window=SimpleNamespace(FindFocus=lambda: state.focus))
        keys, report = [], {}

        def wait(predicate, label, timeout):
            yield predicate, label, timeout

        driver = research.search_source_pages(wx, frame, results, next_page, status,
            lambda key, modifiers=0: keys.append((key, modifiers)), wait, report,
            before_continuation=before_continuation, clock=lambda: state.now)
        return SimpleNamespace(state=state, frame=frame, results=results, status=status,
                               driver=driver, keys=keys, report=report)

    def publish(self, f, token, *, count, more, focused=True):
        f.frame.operation_progress.event = SimpleNamespace(token=token)
        f.state.count, f.state.next_enabled = count, more
        f.state.status = 'complete page'
        f.state.focus = f.results if count and focused else f.status
        f.frame.working = False

    def test_empty_window_uses_native_next_mnemonic_and_one_shared_deadline(self):
        f = self.fixture()
        ready, _, timeout = next(f.driver)
        self.assertEqual(f.keys, [(13, 0)])
        self.assertEqual(timeout, 20)
        self.assertFalse(ready())  # The old completed job is not the new search.
        f.state.now = 7
        self.publish(f, 'first', count=0, more=True)
        self.assertTrue(ready())
        second, _, timeout = next(f.driver)
        self.assertEqual(f.keys, [(13, 0), (ord('P'), 1)])
        self.assertEqual(timeout, 13)
        self.assertFalse(second())  # Do not send Next twice before input arrives.
        f.state.now = 11
        self.publish(f, 'second', count=1, more=False, focused=False)
        self.assertTrue(second())
        focused, _, timeout = next(f.driver)
        self.assertEqual(timeout, 9)
        self.assertFalse(focused())  # A found row does not replace native focus.
        f.state.focus = f.results
        self.assertTrue(focused())
        with self.assertRaises(StopIteration):
            next(f.driver)
        self.assertEqual([page['results'] for page in f.report['source_search_pages']], [0, 1])

    def test_first_page_result_keeps_exact_single_result_and_focus_requirement(self):
        for count in (1, 2):
            with self.subTest(count=count):
                f = self.fixture()
                ready, _, _ = next(f.driver)
                self.publish(f, 'first', count=count, more=True)
                self.assertTrue(ready())
                if count == 1:
                    focused, _, _ = next(f.driver)
                    self.assertTrue(focused())
                    with self.assertRaises(StopIteration):
                        next(f.driver)
                else:
                    with self.assertRaisesRegex(AssertionError, 'exactly one'):
                        next(f.driver)
                self.assertEqual(f.keys, [(13, 0)])

    def test_exhausted_empty_search_is_failure_not_an_unbounded_retry(self):
        f = self.fixture()
        ready, _, _ = next(f.driver)
        self.publish(f, 'first', count=0, more=False)
        self.assertTrue(ready())
        with self.assertRaisesRegex(AssertionError, 'exhausted every page'):
            next(f.driver)
        self.assertEqual(f.keys, [(13, 0)])
        self.assertEqual(f.report['source_search_observation']['results'], 0)
        self.assertEqual(f.report['source_search_observation']['focus_name'], 'status')

    def test_expired_total_deadline_never_accepts_late_results_or_sends_another_key(self):
        f = self.fixture()
        ready, _, _ = next(f.driver)
        self.publish(f, 'first', count=0, more=True)
        self.assertTrue(ready())
        f.state.now = 20
        self.assertFalse(ready())
        with self.assertRaisesRegex(TimeoutError, 'source search and result focus'):
            next(f.driver)
        self.assertEqual(f.keys, [(13, 0)])


    def test_continuation_observation_consumes_the_same_native_search_deadline(self):
        def observe(remaining):
            yield lambda: True, 'continuation speech', min(12, remaining())
        f = self.fixture(observe)
        first, _, _ = next(f.driver)
        f.state.now = 7
        self.publish(f, 'first', count=0, more=True)
        self.assertTrue(first())
        _, label, timeout = next(f.driver)
        self.assertEqual((label, timeout), ('continuation speech', 12))
        self.assertEqual(f.keys, [(13, 0)])
        f.state.now = 15
        _, _, timeout = next(f.driver)
        self.assertEqual(timeout, 5)
        self.assertEqual(f.keys, [(13, 0), (ord('P'), 1)])

    def test_expired_continuation_observation_cannot_send_the_next_key(self):
        def observe(remaining):
            yield lambda: True, 'continuation speech', min(12, remaining())
        f = self.fixture(observe)
        first, _, _ = next(f.driver)
        f.state.now = 19
        self.publish(f, 'first', count=0, more=True)
        self.assertTrue(first())
        _, _, timeout = next(f.driver)
        self.assertEqual(timeout, 1)
        f.state.now = 20
        with self.assertRaisesRegex(TimeoutError, 'source search and result focus'):
            next(f.driver)
        self.assertEqual(f.keys, [(13, 0)])
        self.assertNotIn('native_next_page_key', f.report['native_source_search'])


class NativeContinuationFocusTests(unittest.TestCase):
    def fixture(self, *, target_after=4, enabled=True, shown=True):
        state = SimpleNamespace(focus=None, now=0)
        button = SimpleNamespace(IsEnabled=lambda: enabled, IsShownOnScreen=lambda: shown)
        wx = SimpleNamespace(WXK_TAB=9, MOD_SHIFT=4,
                             Window=SimpleNamespace(FindFocus=lambda: state.focus))
        keys = []

        def press(key, modifiers):
            keys.append((key, modifiers))
            if len(keys) == target_after:
                state.focus = button

        def remaining():
            if state.now >= 20:
                raise TimeoutError('source search and result focus')
            return 20 - state.now

        def wait(predicate, label, timeout):
            yield predicate, label, timeout

        driver = research.focus_source_continuation(wx, button, press, wait, remaining)
        return SimpleNamespace(state=state, button=button, keys=keys, driver=driver)

    def test_continuation_focus_uses_only_bounded_native_reverse_tabs(self):
        for target in (4, 24):
            with self.subTest(target=target):
                f = self.fixture(target_after=target)
                waits = list(f.driver)
                self.assertEqual(f.keys, [(9, 4)] * target)
                self.assertEqual(f.state.focus, f.button)
                self.assertTrue(all(timeout <= 2 for _, _, timeout in waits))

    def test_hidden_or_disabled_continuation_refuses_native_input(self):
        for choices in (dict(enabled=False), dict(shown=False)):
            with self.subTest(choices=choices):
                f = self.fixture(**choices)
                with self.assertRaisesRegex(AssertionError, 'accessible continuation'):
                    list(f.driver)
                self.assertEqual(f.keys, [])

    def test_missing_native_focus_fails_after_the_existing_key_bound(self):
        f = self.fixture(target_after=None)
        with self.assertRaisesRegex(AssertionError, 'did not reach'):
            list(f.driver)
        self.assertEqual(f.keys, [(9, 4)] * 24)

    def test_focus_navigation_cannot_outlive_the_shared_search_deadline(self):
        f = self.fixture(target_after=4)
        f.state.now = 19
        _, _, timeout = next(f.driver)
        self.assertEqual(timeout, 1)
        f.state.now = 20
        with self.assertRaisesRegex(TimeoutError, 'source search and result focus'):
            next(f.driver)
        self.assertEqual(f.keys, [(9, 4)])


class VoiceObservationTests(unittest.TestCase):
    def test_passive_observers_read_voice_identity_from_actual_driver(self):
        for path, method in ((ROOT / 'scripts/nvda_acceptance_observer.py', 'on_started'),
                             (ROOT / 'tests/ui/nvda_capture_plugin.py', '_started')):
            for voice, language in (('uk', 'uk'), ('en', 'en-gb'), ('unexpected', 'changed')):
                rows = []
                synth = SimpleNamespace(name='espeak', voice=voice, language=language)
                namespace = dict(synthDriverHandler=SimpleNamespace(getSynth=lambda: synth),
                    config=SimpleNamespace(conf={'audio': {'outputDevice': 'literal endpoint'}}),
                    versionInfo=SimpleNamespace(version=research.NVDA_VERSION),
                    globalVars=SimpleNamespace(appArgs=SimpleNamespace(configPath='owned profile')),
                    Path=Path, sys=SimpleNamespace(executable='owned nvda.exe'), __file__=str(path))
                tree = ast.parse(path.read_text(encoding='utf-8'))
                node, = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == method]
                exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), namespace)
                observe = lambda kind, **values: rows.append((kind, values))
                namespace[method](SimpleNamespace(write=observe, _write=observe))
                self.assertEqual(rows[0][0], 'ready')
                self.assertEqual(rows[0][1]['voice'], voice)
                self.assertEqual(rows[0][1]['voice_language'], language)

    def test_research_startup_rejects_missing_or_wrong_actual_voice_before_returning(self):
        for change in ({}, {'voice': 'en'}, {'voice': None}, {'voice_language': 'en-gb'},
                       {'voice_language': None}):
            with self.subTest(change=change), TemporaryDirectory() as temporary:
                root = Path(temporary)
                executable, profile = root / 'nvda.exe', root / 'profile'
                executable.write_bytes(b'Never executed')
                process = SimpleNamespace(pid=921, poll=lambda: None)
                ready = dict(kind='ready', nvda_version=research.NVDA_VERSION, pid=921,
                    executable_path=str(executable), config_path=str(profile),
                    observer_path=str(profile / 'scratchpad/globalPlugins/resonanceAcceptance.py'),
                    synth='espeak', voice='uk', voice_language='uk')
                ready.update(change)
                with patch.object(research.subprocess, 'run', return_value=SimpleNamespace(returncode=1)), \
                     patch.object(capture_process, 'start_owned_process', return_value=process), \
                     patch.object(capture_process, 'stop_owned_process') as stop:
                    if change:
                        with self.assertRaisesRegex(AssertionError, 'actual eSpeak voice'):
                            research.start_nvda(root, profile, root / 'log', 'espeak',
                                event_reader=lambda path: [ready], ui_language='uk')
                        stop.assert_called_once_with(process)
                    else:
                        returned, _events, observed = research.start_nvda(root, profile, root / 'log',
                            'espeak', event_reader=lambda path: [ready], ui_language='uk')
                        self.assertIs(returned, process)
                        self.assertIs(observed, ready)
                        stop.assert_not_called()

    def test_reader_fresh_profile_uses_the_actual_uk_interface_voice(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            profile, _observer, _environment = support.isolated_profile(root, root / 'events')
            config = ConfigParser()
            config.read(profile / 'nvda.ini', encoding='utf-8')
            self.assertEqual(config.get('[espeak]', 'voice'), 'uk')
            self.assertEqual(config.get('general', 'language'), 'en')


class AudioDiagnosticHookTests(unittest.TestCase):
    def test_only_exact_live_owned_pid_and_endpoint_are_passed_to_passive_observer(self):
        process = SimpleNamespace(pid=921, poll=lambda: None)
        result = dict(status='PASS_READ_ONLY_OBSERVATION', audio_acceptance='NOT_ESTABLISHED',
                      audio_settings_changed=False)
        observer = SimpleNamespace(observe_audio_state=Mock(return_value=result))
        with patch.object(support, 'audio_state_support', return_value=observer):
            self.assertIs(support.observe_owned_audio('literal endpoint', process), result)
        observer.observe_audio_state.assert_called_once_with('literal endpoint', 921)

    def test_absent_endpoint_or_dead_process_never_selects_default_or_calls_observer(self):
        for endpoint, process in ((None, SimpleNamespace(pid=921, poll=Mock())),
                                  ('literal endpoint', None),
                                  ('literal endpoint', SimpleNamespace(pid=921, poll=lambda: 0))):
            with patch.object(support, 'audio_state_support') as load:
                result = support.observe_owned_audio(endpoint, process)
            load.assert_not_called()
            self.assertEqual(result['status'], 'NOT_RUN')
            self.assertEqual(result['audio_acceptance'], 'NOT_ESTABLISHED')
            self.assertFalse(result['audio_settings_changed'])

    def test_diagnostic_error_is_data_while_interrupts_remain_interrupts(self):
        process = SimpleNamespace(pid=921, poll=lambda: None)
        with patch.object(support, 'audio_state_support', side_effect=OSError('diagnostic boundary')):
            result = support.observe_owned_audio('literal endpoint', process)
        self.assertEqual(result['status'], 'DIAGNOSTIC_ERROR')
        self.assertIn('diagnostic boundary', result['error'])
        self.assertEqual(result['audio_acceptance'], 'NOT_ESTABLISHED')
        with patch.object(support, 'audio_state_support', side_effect=KeyboardInterrupt), \
             self.assertRaises(KeyboardInterrupt):
            support.observe_owned_audio('literal endpoint', process)


class NativeReadAllTests(unittest.TestCase):
    def fixture(self):
        class Text:
            def __init__(self):
                self.handle = 0x100000001
                self.value = 'Header\n' + research.RAW_SOURCE + '\n' + 'x' * 652
                self.editable = False
                self.caret = 0
            def GetHandle(self):
                return self.handle
            def GetValue(self):
                return self.value
            def IsEditable(self):
                return self.editable
            def GetInsertionPoint(self):
                return self.caret
        control, calls, actions = Text(), [], []
        owner = SimpleNamespace(GetHandle=lambda: 0x200000001)
        state = SimpleNamespace(focus=control, foreground=owner.GetHandle())
        wx = SimpleNamespace(TextCtrl=Text, Window=SimpleNamespace(FindFocus=lambda: state.focus),
            GetTopLevelParent=lambda focus: owner, WXK_CONTROL=1, WXK_HOME=2, WXK_INSERT=3, WXK_DOWN=4)
        def inject(direction, key):
            calls.append((direction, key))
            return True
        simulator = SimpleNamespace(KeyDown=lambda key: inject('down', key),
                                    KeyUp=lambda key: inject('up', key))
        reader = research.NativeReadAll(wx, simulator, lambda: state.foreground,
                                       actions, control, research.QUOTE)
        return SimpleNamespace(reader=reader, control=control, state=state, wx=wx,
                               simulator=simulator, calls=calls, actions=actions)

    def test_long_unchanged_source_uses_real_ctrl_home_then_nvda_down_with_separate_turns(self):
        f = self.fixture()
        original = f.control.value
        expected = [('down', 1), ('down', 2), ('up', 2), ('up', 1),
                    ('down', 3), ('down', 4), ('up', 4), ('up', 3)]
        for index, edge in enumerate(expected):
            self.assertFalse(f.reader())
            self.assertEqual(f.calls[index:], [edge])
        self.assertTrue(f.reader())
        self.assertTrue(f.reader())
        self.assertEqual(f.calls, expected)
        self.assertEqual(f.control.value, original)
        self.assertGreater(len(original), 512)
        self.assertEqual(len({row['tick'] for row in f.actions}), 8)
        self.assertTrue(all(row['wx_accepted'] and not row['cleanup'] for row in f.actions))

    def test_native_caret_must_reach_start_before_nvda_receives_read_command(self):
        f = self.fixture()
        f.control.caret = 23
        for _ in range(4):
            f.reader()
        with self.assertRaisesRegex(AssertionError, 'Ctrl.Home'):
            f.reader()
        self.assertEqual(f.calls, [('down', 1), ('down', 2), ('up', 2), ('up', 1)])
        self.assertFalse(f.reader.reported)

    def test_wrong_focus_owner_mutability_handle_or_changed_bytes_stop_before_input(self):
        for reason in ('focus', 'owner', 'editable', 'handle', 'text'):
            f = self.fixture()
            if reason == 'focus':
                f.state.focus = object()
            elif reason == 'owner':
                f.state.foreground = 1
            elif reason == 'editable':
                f.control.editable = True
            elif reason == 'handle':
                f.control.handle += 1
            else:
                f.control.value += ' '
            with self.subTest(reason=reason), self.assertRaisesRegex(RuntimeError, 'exact immutable'):
                f.reader()
            self.assertEqual(f.calls, [])

    def test_changed_source_mid_chord_releases_only_this_reader_keys(self):
        f = self.fixture()
        f.reader()
        f.control.value = f.control.value.replace('Railway', 'Changed')
        with self.assertRaises(RuntimeError):
            f.reader()
        self.assertEqual(f.calls, [('down', 1), ('up', 1)])
        self.assertTrue(f.actions[-1]['cleanup'])
        self.assertFalse(f.reader.reported)

    def test_keydown_false_or_exception_releases_all_attempted_edges(self):
        for failed_key in (1, 2, 3, 4):
            for raises in (False, True):
                f = self.fixture()
                original = f.simulator.KeyDown
                def down(key):
                    accepted = original(key)
                    if key == failed_key:
                        if raises:
                            raise OSError('native down failure')
                        return False
                    return accepted
                f.simulator.KeyDown = down
                with self.subTest(key=failed_key, raises=raises), self.assertRaises((OSError, RuntimeError)):
                    for _ in range(9):
                        f.reader()
                self.assertEqual(f.reader.held, [])
                self.assertEqual(f.reader.pending, [])
                self.assertFalse(f.reader.reported)
                attempted = [1, 2] if failed_key <= 2 else [3, 4]
                attempted = attempted[:attempted.index(failed_key) + 1]
                self.assertEqual(f.calls[-len(attempted):], [('up', key) for key in reversed(attempted)])

    def test_primary_input_exception_survives_failed_cleanup_of_owned_keys(self):
        f = self.fixture()
        primary = ValueError('original native failure')
        def down(key):
            f.calls.append(('down', key))
            raise primary
        def up(key):
            f.calls.append(('up', key))
            raise OSError('secondary release failure')
        f.simulator.KeyDown, f.simulator.KeyUp = down, up
        with self.assertRaises(ValueError) as caught:
            f.reader()
        self.assertIs(caught.exception, primary)
        self.assertEqual(f.calls, [('down', 1), ('up', 1)])
        self.assertEqual(f.reader.held, [])
        self.assertEqual(f.actions[-1]['error'], 'OSError')

    def test_release_failure_keeps_releasing_other_owned_modifiers(self):
        f = self.fixture()
        for _ in range(6):
            f.reader()
        original = f.simulator.KeyUp
        def up(key):
            original(key)
            return key != 4
        f.simulator.KeyUp = up
        with self.assertRaises(RuntimeError):
            f.reader()
        self.assertEqual(f.calls[-3:], [('up', 4), ('up', 4), ('up', 3)])
        self.assertEqual(f.reader.held, [])

    def test_abort_releases_pending_keys_once_and_prohibits_further_input(self):
        f = self.fixture()
        f.reader()
        f.reader.close()
        before = list(f.calls)
        f.reader.close()
        with self.assertRaisesRegex(RuntimeError, 'already been closed'):
            f.reader()
        self.assertEqual(f.calls, before)
        self.assertEqual(f.calls, [('down', 1), ('up', 1)])

    def test_missing_exact_quotation_cannot_start_reading(self):
        f = self.fixture()
        with self.assertRaisesRegex(AssertionError, 'exact source quotation'):
            research.NativeReadAll(f.wx, f.simulator, lambda: f.state.foreground,
                                   f.actions, f.control, 'A different quotation')
        self.assertEqual(f.calls, [])

    def test_generator_keeps_read_command_and_actual_synth_check_in_one_12_second_wait(self):
        f, state = self.fixture(), {}
        namespace = dict(NativeReadAll=lambda *args: f.reader, wx=f.wx, simulator=f.simulator,
            foreground=lambda: f.state.foreground, actions=f.actions, state=state,
            mark=lambda name: None, spoken=lambda mark, parts: False,
            record_speech=lambda *args: self.fail('generated speech cannot qualify'),
            wait=lambda predicate, label: iter([(predicate, label, 12)]))
        tree = ast.parse(Path(research.__file__).read_text(encoding='utf-8'))
        node, = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'read_source']
        exec(compile(ast.Module(body=[node], type_ignores=[]), research.__file__, 'exec'), namespace)
        generator = namespace['read_source'](f.control, research.QUOTE, 'excerpt', [research.QUOTE], 'quote')
        predicate, label, timeout = next(generator)
        self.assertEqual(timeout, 12)
        self.assertEqual(label, 'NVDA speech: quote')
        for _ in range(10):
            self.assertFalse(predicate())
        self.assertTrue(f.reader.reported)
        generator.close()
        self.assertEqual(state, {})
        self.assertTrue(f.reader.closed)

    def test_generator_primary_exception_survives_owned_release_failure(self):
        f, state = self.fixture(), {}
        namespace = dict(NativeReadAll=lambda *args: f.reader, wx=f.wx, simulator=f.simulator,
            foreground=lambda: f.state.foreground, actions=f.actions, state=state,
            mark=lambda name: None, spoken=lambda mark, parts: False,
            record_speech=lambda *args: None,
            wait=lambda predicate, label: iter([(predicate, label, 12)]))
        tree = ast.parse(Path(research.__file__).read_text(encoding='utf-8'))
        node, = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'read_source']
        exec(compile(ast.Module(body=[node], type_ignores=[]), research.__file__, 'exec'), namespace)
        generator = namespace['read_source'](f.control, research.QUOTE, 'excerpt', [research.QUOTE], 'quote')
        predicate, _label, _timeout = next(generator)
        predicate()
        f.simulator.KeyUp = Mock(side_effect=RuntimeError('secondary release failure'))
        primary = ValueError('original checkpoint failure')
        with self.assertRaises(ValueError) as caught:
            generator.throw(primary)
        self.assertIs(caught.exception, primary)
        self.assertEqual(state, {})
        self.assertEqual(f.reader.held, [])
        f.simulator.KeyUp.assert_called_once_with(1)


class NativeExcerptNavigationTests(unittest.TestCase):
    def fixture(self, *, source=None, extra_wrap=None):
        f = NativeReadAllTests().fixture()
        f.control.value = source or ('Бібліотека: fixture\n' + 'Long source notice.\n' * 8
                                    + research.RAW_SOURCE + '\nCitation follows unchanged.')
        native = f.control.value.replace('\n', '\r\n').encode('utf-16-le')
        starts = [0]
        for line in f.control.value.splitlines(keepends=True)[:-1]:
            starts.append(starts[-1] + len(line.replace('\n', '\r\n').encode('utf-16-le')) // 2)
        if extra_wrap is not None:
            starts.append(extra_wrap)
            starts.sort()
        f.control.GetRange = lambda begin, end: native[begin * 2:end * 2].decode('utf-16-le').replace('\r\n', '\n')
        held, read_at = set(), []
        def edge(direction, key):
            f.calls.append((direction, key))
            if direction == 'down':
                held.add(key)
                if key == f.wx.WXK_HOME and f.wx.WXK_CONTROL in held:
                    f.control.caret = 0
                if key == f.wx.WXK_DOWN:
                    if f.wx.WXK_INSERT in held:
                        read_at.append(f.control.caret)
                    else:
                        position = starts.index(f.control.caret)
                        f.control.caret = starts[min(position + 1, len(starts) - 1)]
            else:
                held.remove(key)
            return True
        f.simulator.KeyDown = lambda key: edge('down', key)
        f.simulator.KeyUp = lambda key: edge('up', key)
        f.reader = research.NativeReadAll(f.wx, f.simulator, lambda: f.state.foreground,
                                         f.actions, f.control, research.RAW_SOURCE, True)
        f.read_at, f.starts = read_at, starts
        return f

    def finish(self, f):
        for _ in range(80):
            if f.reader():
                return
        self.fail('Native excerpt navigation exceeded its finite key-edge bound.')

    def test_exact_native_prefix_reaches_quotation_before_real_read_all(self):
        f = self.fixture()
        original = f.control.value
        self.finish(f)
        self.assertEqual(len(f.read_at), 1)
        prefix = f.control.GetRange(0, f.read_at[0])
        self.assertEqual(prefix, original[:original.index(research.RAW_SOURCE)])
        self.assertEqual(f.control.value, original)
        self.assertLessEqual(len(f.calls), 72)
        self.assertEqual(f.calls[-4:], [('down', 3), ('down', 4), ('up', 4), ('up', 3)])

    def test_native_crlf_utf16_and_wrapped_lines_preserve_exact_source(self):
        source = 'Long 😀 Ukrainian header that wraps.\nЩе один рядок.\n' + research.RAW_SOURCE
        f = self.fixture(source=source, extra_wrap=12)
        self.finish(f)
        self.assertEqual(f.control.GetRange(0, f.read_at[0]), source[:source.index(research.RAW_SOURCE)])
        self.assertEqual(f.control.value, source)

    def test_ambiguous_or_midline_quotation_cannot_start_native_input(self):
        for source in (research.RAW_SOURCE + '\n' + research.RAW_SOURCE,
                       'Wrong line prefix: ' + research.RAW_SOURCE):
            with self.subTest(source=source), self.assertRaises(AssertionError):
                self.fixture(source=source)

    def test_stalled_native_down_fails_before_read_all(self):
        f = self.fixture()
        old = f.simulator.KeyDown
        def down(key):
            before = f.control.caret
            accepted = old(key)
            if key == f.wx.WXK_DOWN:
                f.control.caret = before
            return accepted
        f.simulator.KeyDown = down
        with self.assertRaises(AssertionError):
            self.finish(f)
        self.assertEqual(f.read_at, [])
        self.assertEqual(f.reader.held, [])

    def test_native_caret_overshoot_cannot_qualify_another_line(self):
        f = self.fixture()
        old = f.simulator.KeyDown
        def down(key):
            accepted = old(key)
            if key == f.wx.WXK_DOWN:
                f.control.caret = f.starts[-1]
            return accepted
        f.simulator.KeyDown = down
        with self.assertRaises(AssertionError):
            self.finish(f)
        self.assertEqual(f.read_at, [])

    def test_inconsistent_native_prefix_never_becomes_a_caret_position(self):
        f = self.fixture()
        f.control.GetRange = lambda begin, end: 'Different source'
        with self.assertRaises(AssertionError):
            self.finish(f)
        self.assertEqual(f.read_at, [])

    def test_32_native_lines_are_a_hard_input_bound(self):
        f = self.fixture(source='x\n' * 33 + research.RAW_SOURCE)
        with self.assertRaises(AssertionError):
            self.finish(f)
        self.assertEqual(f.read_at, [])
        self.assertEqual(sum(call == ('down', 4) for call in f.calls), 32)
        self.assertEqual(f.reader.held, [])

    def test_exact_32_line_boundary_can_reach_original_quote(self):
        f = self.fixture(source='x\n' * 32 + research.RAW_SOURCE)
        self.finish(f)
        self.assertEqual(len(f.read_at), 1)
        self.assertEqual(f.control.GetRange(0, f.read_at[0]), 'x\n' * 32)

    def test_mutation_after_cursor_move_preserves_failure_and_releases_owned_key(self):
        f = self.fixture()
        for _ in range(5):
            f.reader()
        f.control.value += 'changed'
        with self.assertRaisesRegex(RuntimeError, 'exact immutable'):
            f.reader()
        self.assertEqual(f.read_at, [])
        self.assertEqual(f.reader.held, [])
        self.assertEqual(f.calls[-1], ('up', f.wx.WXK_DOWN))


class NativeClipboardExpectationTests(unittest.TestCase):
    def exercise(self, actual, *, loaded=True, expected=None, source_text=None, primary=None):
        data = SimpleNamespace(GetText=lambda: actual)
        clipboard = SimpleNamespace(GetData=Mock(return_value=loaded, side_effect=primary), Close=Mock())
        wx = SimpleNamespace(TextDataObject=lambda: data, TheClipboard=clipboard)
        report, checks = {}, []
        def check(name, condition):
            if not condition:
                raise AssertionError(name)
            checks.append(name)
        namespace = dict(wx=wx, QUOTE=research.QUOTE if expected is None else expected,
                         hit=SimpleNamespace(quote='Railway'), report=report, check=check)
        tree = ast.parse(source_text or Path(research.__file__).read_text(encoding='utf-8'))
        node, = [n for n in ast.walk(tree) if isinstance(n, ast.Try)
                 and any(isinstance(c, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'clipboard'
                         for t in c.targets) for c in n.body)]
        try:
            exec(compile(ast.Module(body=[node], type_ignores=[]), research.__file__, 'exec'), namespace)
        finally:
            clipboard.Close.assert_called_once_with()
        return report, checks

    def test_native_short_sentence_is_independent_of_default_fixture_match(self):
        report, checks = self.exercise(research.QUOTE)
        self.assertEqual(report['clipboard']['expected_text'], research.QUOTE)
        self.assertEqual(report['clipboard']['actual_text'], research.QUOTE)
        self.assertTrue(report['clipboard']['data_loaded'])
        self.assertEqual(checks, ['native copy publishes the exact source quotation'])

    def test_word_only_changed_case_or_extra_text_cannot_replace_the_quote(self):
        for actual in ('Railway', research.QUOTE.lower(), research.QUOTE + ' ', research.QUOTE + '\r\n'):
            with self.subTest(actual=actual), self.assertRaises(AssertionError):
                self.exercise(actual)

    def test_clipboard_comparison_does_not_normalize_line_endings(self):
        self.exercise('first\nsecond', expected='first\nsecond')
        with self.assertRaises(AssertionError):
            self.exercise('first\r\nsecond', expected='first\nsecond')

    def test_unavailable_or_failed_clipboard_read_cannot_accept_stale_text(self):
        with self.assertRaises(AssertionError):
            self.exercise(research.QUOTE, loaded=False)
        primary = OSError('native clipboard read failed')
        with self.assertRaises(OSError) as caught:
            self.exercise(research.QUOTE, primary=primary)
        self.assertIs(caught.exception, primary)


class FreshCopyPublicationTests(unittest.TestCase):
    def test_exact_localized_success_and_existing_flush_suffix_are_accepted(self):
        for language, success, suffix in (
                ('en', 'Quote copied from NVDA synthetic library.', ' Keep the application open while pasting.'),
                ('uk', 'Цитату скопійовано з бібліотеки NVDA synthetic library.',
                 ' Не закривайте застосунок, доки не вставите текст.')):
            for ending in ('', suffix):
                with self.subTest(language=language, ending=ending):
                    self.assertTrue(research.fresh_copy_status('Verifying selected quote…', success + ending,
                                                             language, 'NVDA synthetic library'))

    def test_prior_success_cannot_make_stale_clipboard_a_fresh_publication(self):
        success = 'Quote copied from NVDA synthetic library.'
        variants = (success, success + ' Keep the application open while pasting.')
        for before in variants:
            for after in variants:
                self.assertFalse(research.fresh_copy_status(before, after, 'en', 'NVDA synthetic library'))

    def test_wrong_library_locale_or_unapproved_suffix_never_qualifies(self):
        for current in ('Quote copied from Other library.', 'Citation copied from NVDA synthetic library.',
                        'quote copied from NVDA synthetic library.', 'Quote copied from NVDA synthetic library. ',
                        'Quote copied from NVDA synthetic library. Unexpected warning.',
                        'Цитату скопійовано з бібліотеки NVDA synthetic library.'):
            with self.subTest(current=current):
                self.assertFalse(research.fresh_copy_status('Before', current, 'en', 'NVDA synthetic library'))

    def test_idle_restored_focus_cannot_precede_actual_copy_status(self):
        tree = ast.parse(Path(research.__file__).read_text(encoding='utf-8'))
        call, = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                 and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant)
                 and node.args[1].value == 'verified copy completes and restores selected result']
        state = SimpleNamespace(working=False, focus=object(), status='Verifying selected quote…')
        results = state.focus
        namespace = dict(frame=state, wx=SimpleNamespace(Window=SimpleNamespace(FindFocus=lambda: state.focus)),
                         results=results, fresh_copy_status=research.fresh_copy_status,
                         copy_status_before='Context opened.', status_control=SimpleNamespace(GetValue=lambda: state.status),
                         args=SimpleNamespace(ui_language='en'), library_name='NVDA synthetic library')
        predicate = eval(compile(ast.Expression(call.args[0]), research.__file__, 'eval'), namespace)
        self.assertEqual(call.args[2].value, 20)
        self.assertFalse(predicate())
        state.status = 'Quote copied from NVDA synthetic library.'
        self.assertTrue(predicate())
        state.working = True
        self.assertFalse(predicate())
        state.working, state.focus = False, object()
        self.assertFalse(predicate())

    def test_failed_or_missing_status_never_qualifies_matching_clipboard_text(self):
        for before, current in ((None, 'Quote copied from NVDA synthetic library.'),
                                ('Before', None), ('Before', 'Operation not completed: clipboard busy.'),
                                ('Before', 'Verifying selected quote…')):
            self.assertFalse(research.fresh_copy_status(before, current, 'en', 'NVDA synthetic library'))

    def test_unknown_copy_locale_is_refused(self):
        with self.assertRaises(ValueError):
            research.fresh_copy_status('Before', 'Quote copied from NVDA synthetic library.',
                                       'unqualified-locale', 'NVDA synthetic library')


class NativeSearchContinuationTests(unittest.TestCase):
    def fixture(self, *, restored=True):
        state = SimpleNamespace(working=True, count=0, focus=None, next_enabled=False, now=0,
            operation_progress=SimpleNamespace(event=SimpleNamespace(token='old')))
        results = SimpleNamespace(GetCount=lambda: state.count, GetName=lambda: 'results')
        next_page = SimpleNamespace(IsEnabled=lambda: state.next_enabled)
        status = SimpleNamespace(GetValue=lambda: 'Observed native search status')
        wx = SimpleNamespace(WXK_RETURN=13, MOD_ALT=8,
                             Window=SimpleNamespace(FindFocus=lambda: state.focus))
        initial, press, mark, report = Mock(), Mock(), Mock(), {}

        def native_key(key, modifiers=0):
            if key == wx.WXK_RETURN:
                initial(key, modifiers)
            else:
                press(key, modifiers)

        def wait(predicate, label, timeout=12):
            yield predicate, label, timeout

        driver = research.search_source_pages(wx, state, results, next_page, status,
            native_key, wait, report, restored=restored, mark=mark, clock=lambda: state.now)
        return SimpleNamespace(state=state, results=results, next_page=next_page,
            wx=wx, initial=initial, press=press, mark=mark, report=report, driver=driver)

    def test_empty_page_requires_real_next_key_and_original_result_focus_with_one_deadline(self):
        f = self.fixture()
        first, label, seconds = next(f.driver)
        self.assertEqual(seconds, 20)
        self.assertIn('empty source page', label)
        f.initial.assert_called_once_with(f.wx.WXK_RETURN, 0)
        self.assertFalse(first())
        f.state.next_enabled = True
        self.assertFalse(first())  # A still-running page cannot accept another key.
        f.state.working = False
        self.assertFalse(first())  # A stale completed operation is not this search.
        f.state.operation_progress.event.token = 'first'
        self.assertTrue(first())
        f.press.assert_not_called()
        f.state.now = 2
        page, label, seconds = next(f.driver)
        self.assertEqual((label, seconds), ('source search and result focus', 18))
        f.mark.assert_called_once_with('results')
        f.press.assert_called_once_with(ord('P'), f.wx.MOD_ALT)
        self.assertFalse(page())
        f.state.count = 1
        self.assertFalse(page())  # Alt+P must reach a fresh operation before acceptance.
        f.state.operation_progress.event.token = 'second'
        self.assertTrue(page())
        final, label, seconds = next(f.driver)
        self.assertEqual((label, seconds), ('source search and result focus', 18))
        self.assertFalse(final())
        f.state.focus = f.results
        f.state.working = True
        self.assertFalse(final())
        f.state.working = False
        self.assertTrue(final())
        f.state.count = 2
        self.assertFalse(final())
        f.state.count = 1
        with self.assertRaises(StopIteration):
            next(f.driver)
        self.assertEqual(f.report['native_source_search'], dict(empty_first_page=True, first_page_results=0,
            native_next_page_key='Alt+P', result_count=1, result_focus=True,
            shared_deadline_seconds=20))
        self.assertEqual([page['operation'] for page in f.report['source_search_pages']],
                         ['first', 'second'])

    def test_expired_initial_deadline_never_sends_continuation_or_grants_new_budget(self):
        f = self.fixture()
        next(f.driver)
        f.state.working = False
        f.state.next_enabled = True
        f.state.now = 20
        with self.assertRaisesRegex(TimeoutError, 'source search and result focus'):
            next(f.driver)
        f.press.assert_not_called()
        self.assertNotIn('result_focus', f.report['native_source_search'])

    def test_failed_native_continuation_key_cannot_receive_success_receipt(self):
        f = self.fixture()
        first, _, _ = next(f.driver)
        f.state.working = False
        f.state.next_enabled = True
        f.state.operation_progress.event.token = 'first'
        self.assertTrue(first())
        f.press.side_effect = RuntimeError('Native foreground input refused')
        with self.assertRaisesRegex(RuntimeError, 'foreground input refused'):
            next(f.driver)
        self.assertNotIn('native_next_page_key', f.report['native_source_search'])
        self.assertNotIn('result_focus', f.report['native_source_search'])

    def test_small_original_journey_keeps_result_assertion_without_next_key(self):
        f = self.fixture(restored=False)
        page, label, seconds = next(f.driver)
        self.assertEqual((label, seconds), ('source search and result focus', 20))
        self.assertFalse(page())
        f.state.working, f.state.count, f.state.focus = False, 1, f.results
        self.assertFalse(page())
        f.state.operation_progress.event.token = 'first'
        self.assertTrue(page())
        final, label, seconds = next(f.driver)
        self.assertEqual((label, seconds), ('source search and result focus', 20))
        self.assertTrue(final())
        with self.assertRaises(StopIteration):
            next(f.driver)
        f.press.assert_not_called()
        f.mark.assert_not_called()
        self.assertEqual(f.report['native_source_search'],
                         dict(result_count=1, result_focus=True, shared_deadline_seconds=20))

    def test_target_created_first_can_follow_an_empty_restored_source_page(self):
        # A small real library reproduces the same edition-order boundary as
        # the 520-original native case, without repeating its bulk import.
        import shutil
        from carr_library.application import LibraryApp
        from carr_library.library_backup import restore_backup
        from carr_library.search.federated import FederatedSearch

        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            library = LibraryApp(root / 'original')
            workspace = library.create_workspace('Source continuation regression')
            source = library.add_text(workspace, 'NVDA source title', research.RAW_SOURCE,
                                      edition_id=research.SOURCE_EDITION)
            for index in range(2):
                library.add_text(workspace, f'Archive {index}', f'Independent source {index}.',
                                 edition_id=f'nvda-archive-{index:04d}')
            original = library.assets.resolve(source['asset']).read_bytes()
            archive = root / 'backup'
            digest = library.backup(archive)
            shutil.rmtree(library.root)
            restored = LibraryApp(restore_backup(archive, root / 'restored', digest))
            service = FederatedSearch(restored)
            first = service.search_page((workspace,), 'Railway', result_mode='short', page_budget=2)
            self.assertEqual((first.scanned_segments, first.session.hits), (2, ()))
            self.assertIsNotNone(first.next_cursor)
            second = service.search_page((workspace,), 'Railway', result_mode='short',
                                         page_budget=2, cursor=first.next_cursor)
            self.assertEqual(second.scanned_segments, 1)
            self.assertIsNone(second.next_cursor)
            self.assertEqual(len(second.session.hits), 1)
            hit, = second.session.hits
            self.assertTrue(hit.result.verified)
            self.assertEqual(service.copy(hit, 'quote'), research.QUOTE)
            self.assertEqual(restored.assets.resolve(source['asset']).read_bytes(), original)


class DirectorFavoriteEvidenceTests(unittest.TestCase):
    """Real saved PCM/documents qualify the verifier, never a native UI claim."""

    def setUp(self):
        import json
        from hashlib import sha256
        from carr_library.application import LibraryApp
        from carr_library.audio.managed import ManagedProjects
        self.root = Path(self.enterContext(TemporaryDirectory()))
        app = LibraryApp(self.root / "library")
        app.create_workspace("Native favorite verifier fixture")
        studio, source, recipe = research.director_favorite_fixture(app, self.root)
        self.studio, self.source, self.recipe = studio, source, recipe
        self.original = source.read_bytes()
        self.evidence = dict(status="PASS", fixture="owned synthetic PCM; no generation",
            routes=["save", "reuse", "remove", "reopen"], project_id=studio.project_id,
            source_preserved=True, reopened_by_keyboard=True, artifacts={})

        def retain(leaf, data):
            (self.root / leaf).write_bytes(data)
            self.evidence["artifacts"][leaf] = sha256(data).hexdigest()

        self.retain = retain

        def edit(request):
            editor = studio.clip_editor(studio.clip_snapshot())
            studio.accept_clip_edit(studio.prepare_clip_edit(editor, request))
            studio.save()

        retain("favorite-baseline.json", studio.project_path.read_bytes())
        clip, = studio.plan().scenes[0].clips
        self.assertEqual(studio.asset_favorites, [])
        edit(dict(action="favorite", scene_id="scene-000001", clip_id=clip.id,
            fields=dict(name=research.FAVORITE_NAME, rights=research.FAVORITE_RIGHTS,
                        provenance=research.FAVORITE_SOURCE, recipe_path=str(recipe))))
        retain("favorite-saved.json", studio.project_path.read_bytes())
        selected, = ManagedProjects(app.root).audio_favorites()
        edit(dict(action="add_favorite", scene_id="scene-000001", position=.5, selected=selected))
        retain("favorite-reused.json", studio.project_path.read_bytes())
        favorite, = studio.asset_favorites
        edit(dict(action="remove_favorite", scene_id="scene-000001", favorite_id=favorite["id"]))
        retain("favorite-removed.json", studio.project_path.read_bytes())
        retain("favorite-original.wav", source.read_bytes())
        retain("favorite-retained.wav", (studio.output_dir / "assets" / clip.asset).read_bytes())
        retain("favorite-recipe.json", recipe.read_bytes())

    def commit_wait(self, stage):
        from carr_library.ui.audio_studio import StudioController
        tree = ast.parse(Path(research.__file__).read_text(encoding="utf-8"))
        sequence, = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                     and node.name == "favorite_sequence"]
        function, = [node for node in sequence.body if isinstance(node, ast.FunctionDef)
                     and node.name == "save_stage"]
        call, = [node for node in ast.walk(sequence) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Name) and node.func.id == "save_stage"
                 and ast.literal_eval(node.args[0]) == stage]
        opened = lambda name: StudioController(private_root=self.studio.private_root).open(
            self.root / ("favorite-" + name + ".json"))
        namespace = dict(vars(research), StudioController=StudioController,
            fixture=SimpleNamespace(project_path=self.studio.project_path, script=opened("baseline").script),
            library=SimpleNamespace(root=self.studio.private_root),
            original_recipe=self.recipe.read_bytes(), original_pcm=self.original,
            saved_favorite=opened("saved"), reused=opened("reused"),
            press=Mock(), wx=SimpleNamespace(MOD_CONTROL=2), retain=self.retain)
        def wait(predicate, label, timeout):
            yield predicate, label, timeout
        namespace["wait"] = wait
        exec(compile(ast.Module(body=[function], type_ignores=[]), research.__file__, "exec"), namespace)
        expected = eval(compile(ast.Expression(call.args[1]), research.__file__, "eval"), namespace)
        return namespace["save_stage"](stage, expected), namespace["press"]

    def test_native_save_wait_requires_each_real_committed_favorite_transition(self):
        snapshots = {stage: (self.root / ("favorite-" + stage + ".json")).read_bytes()
                     for stage in ("baseline", "saved", "reused", "removed")}
        for stage, before in (("saved", "baseline"), ("reused", "saved"), ("removed", "reused")):
            with self.subTest(stage=stage):
                path = self.studio.project_path
                path.write_bytes(snapshots[before])
                generator, press = self.commit_wait(stage)
                predicate, label, timeout = next(generator)
                press.assert_called_once_with(ord("S"), 2)
                self.assertEqual((label, timeout), (stage + " ordinary Save project committed", 30))
                self.assertFalse(predicate())  # Idle controls or unchanged bytes cannot pass.
                for other, raw in snapshots.items():
                    path.write_bytes(raw + b"\n")
                    self.assertEqual(predicate(), other == stage, (stage, other))
                path.write_bytes(snapshots[stage])
                self.assertTrue(predicate())
                with self.assertRaises(StopIteration) as done:
                    next(generator)
                self.assertEqual(json.loads(json.dumps(done.exception.value.to_dict())),
                                 json.loads(snapshots[stage]))

    def test_changed_but_corrupt_saved_document_remains_a_failure(self):
        self.studio.project_path.write_bytes((self.root / "favorite-baseline.json").read_bytes())
        generator, _ = self.commit_wait("saved")
        predicate, _, _ = next(generator)
        self.studio.project_path.write_bytes(b"not-json")
        with self.assertRaises(ValueError):
            predicate()

    def test_exact_saved_original_controls_notices_recipe_and_removal_are_required(self):
        self.assertTrue(research.verify_director_favorites(self.root, self.evidence))
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertTrue(self.recipe.read_bytes().endswith(b"\r\n"))

    def test_favorable_report_flags_cannot_replace_missing_or_changed_artifacts(self):
        path = self.root / "favorite-saved.json"
        original = path.read_bytes()
        path.write_bytes(original + b" ")
        with self.assertRaises(AssertionError):
            research.verify_director_favorites(self.root, self.evidence)
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            research.verify_director_favorites(self.root, self.evidence)

    def test_updated_artifact_digest_cannot_hide_changed_rights_provenance_recipe_or_controls(self):
        import json
        leaf = "favorite-saved.json"
        original = (self.root / leaf).read_bytes()
        cases = (("rights", "Unreviewed replacement"), ("provenance", "Unreviewed source"),
                 ("recipe", None), ("sha256", "a" * 64))
        for field, value in cases:
            with self.subTest(field=field):
                payload = json.loads(original)
                payload["asset_favorites"][0][field] = value
                self.retain(leaf, json.dumps(payload).encode("utf-8"))
                with self.assertRaises((AssertionError, ValueError)):
                    research.verify_director_favorites(self.root, self.evidence)
        payload = json.loads(original)
        payload["asset_favorites"][0]["clip"]["pan"] = -.25
        self.retain(leaf, json.dumps(payload).encode("utf-8"))
        with self.assertRaises(AssertionError):
            research.verify_director_favorites(self.root, self.evidence)

    def test_removal_cannot_drop_a_clip_or_leave_favorite_metadata(self):
        for replacement in ("favorite-baseline.json", "favorite-reused.json"):
            with self.subTest(replacement=replacement):
                self.retain("favorite-removed.json", (self.root / replacement).read_bytes())
                with self.assertRaises(AssertionError):
                    research.verify_director_favorites(self.root, self.evidence)

    def test_retained_pcm_must_match_original_even_with_updated_declared_hash(self):
        self.retain("favorite-retained.wav", self.original[:-2] + b"\x00\x00")
        with self.assertRaises(AssertionError):
            research.verify_director_favorites(self.root, self.evidence)

    def test_native_scope_requires_each_route_and_exact_success_flags(self):
        for key, value in (("status", "NOT_RUN"), ("reopened_by_keyboard", "true"),
                           ("source_preserved", False), ("routes", ["save", "reuse"])):
            with self.subTest(key=key), self.assertRaises(AssertionError):
                research.verify_director_favorites(self.root, {**self.evidence, key: value})


class DirectorFavoriteChoiceTests(unittest.TestCase):
    def test_favorite_worker_idle_survives_autosave_status_without_admitting_busy_controls(self):
        tree = ast.parse(Path(research.__file__).read_text(encoding="utf-8"))
        sequence, = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                     and node.name == "favorite_sequence"]
        settled, = [node for node in sequence.body if isinstance(node, ast.FunctionDef)
                    and node.name == "settled"]
        def wait(predicate, label, timeout):
            yield predicate, label, timeout
        for modal_open, enabled, busy in ((False, True, False), (True, True, False),
                                         (False, False, False), (False, True, True)):
            with self.subTest(modal=modal_open, enabled=enabled, busy=busy):
                namespace = dict(wait=wait, text=lambda value: value,
                    modal=lambda caption: object() if modal_open else None,
                    script=SimpleNamespace(IsEnabled=lambda: enabled),
                    discovery_cancel=SimpleNamespace(IsEnabled=lambda: busy),
                    status=SimpleNamespace(GetValue=lambda: "Чернетку відновлення збережено. Ctrl+S зберігає проєкт."))
                exec(compile(ast.Module(body=[settled], type_ignores=[]), research.__file__, "exec"), namespace)
                predicate, label, timeout = next(namespace["settled"]("favorite_saved"))
                self.assertEqual(timeout, 30)
                self.assertEqual(label, "favorite_saved draft favorite worker completed")
                self.assertEqual(predicate(), not modal_open and enabled and not busy)

    def test_editable_script_does_not_replace_finished_voice_discovery(self):
        tree = ast.parse(Path(research.__file__).read_text(encoding="utf-8"))
        favorite, = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                     and node.name == "favorite_sequence"]
        wait_call, = [node for node in ast.walk(favorite) if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name) and node.func.id == "wait"
            and len(node.args) == 3 and isinstance(node.args[1], ast.Constant)
            and node.args[1].value == "Studio voice discovery settled"]
        self.assertEqual(ast.literal_eval(wait_call.args[2]), 30)
        for enabled, busy in ((False, False), (False, True), (True, True), (True, False)):
            with self.subTest(script_enabled=enabled, cancel_enabled=busy):
                namespace = dict(script=SimpleNamespace(IsEnabled=lambda: enabled),
                                 discovery_cancel=SimpleNamespace(IsEnabled=lambda: busy))
                predicate = eval(compile(ast.Expression(wait_call.args[0]), research.__file__, "eval"), namespace)
                self.assertEqual(predicate(), enabled and not busy)

    def fixture(self, values, *, selected=-1):
        class ListBox:
            def __init__(self): self.selected = selected
            def GetCount(self): return len(values)
            def GetString(self, index): return values[index]
            def GetSelection(self): return self.selected
        control = ListBox()
        shown, keys, observations = [True], [], []
        chooser = SimpleNamespace(IsShown=lambda: shown[0])
        def check(name, condition):
            if not condition: raise AssertionError(name)
        def wait(predicate, label, timeout=12):
            yield predicate, label, timeout
        def walk(target, stage):
            self.assertIs(target, control)
            observations.append(("walk", stage))
            yield lambda: True, "native focus boundary fixture", 3
        def press(key):
            keys.append(key)
            if key == 1: control.selected = 0
            elif key == 2: control.selected += 1
            elif key == 3: shown[0] = False
        def speech(stage, required, assertion):
            observations.append(("speech", stage, required, assertion))
            yield lambda: True, "synthetic speech boundary; not native acceptance", 12
        namespace = dict(wait=wait, walk=walk, press=press, speech=speech, check=check,
            modal=lambda caption: chooser if shown[0] else None, text=lambda caption: caption,
            descendants=lambda dialog: [control],
            wx=SimpleNamespace(ListBox=ListBox, WXK_HOME=1, WXK_DOWN=2, WXK_RETURN=3))
        tree = ast.parse(Path(research.__file__).read_text(encoding="utf-8"))
        favorite, = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                     and node.name == "favorite_sequence"]
        choice, = [node for node in favorite.body if isinstance(node, ast.FunctionDef) and node.name == "choice"]
        exec(compile(ast.Module(body=[choice], type_ignores=[]), research.__file__, "exec"), namespace)
        return namespace["choice"], control, keys, observations

    def drive(self, generator):
        for predicate, label, _ in generator:
            self.assertTrue(predicate(), label)

    def test_exact_choice_is_reached_by_native_keys_before_fresh_speech_and_submit(self):
        choice, control, keys, observations = self.fixture(["Other", research.FAVORITE_NAME])
        self.drive(choice("Choose", lambda value: value == research.FAVORITE_NAME,
                          "fixture", "favorite remove choice"))
        self.assertEqual(keys, [1, 2, 3])
        self.assertEqual(control.GetSelection(), 1)
        self.assertEqual(observations[-1], ("speech", "fixture", [research.FAVORITE_NAME], "favorite remove choice"))

    def test_selected_default_waits_for_fresh_synth_before_any_redundant_key_or_submit(self):
        # Native SingleChoiceDialog already selects its first entry. The real
        # UK failure recorded focus speech intent, then Home cancelled the
        # pending synth utterance without changing that selection.
        for values in ([research.FAVORITE_NAME], [research.FAVORITE_NAME, "Cancel"]):
            with self.subTest(values=values):
                choice, control, keys, observations = self.fixture(values, selected=0)
                generator = choice("Choose", lambda value: value == research.FAVORITE_NAME,
                                   "fresh-consent", "favorite explicit use")
                for predicate, label, timeout in generator:
                    self.assertTrue(predicate(), label)
                    if label == "synthetic speech boundary; not native acceptance":
                        self.assertEqual(timeout, 12)
                        self.assertEqual(keys, [])
                        self.assertEqual(control.GetSelection(), 0)
                        break
                else:
                    self.fail("The fresh synth-speech gate must run before Enter.")
                self.drive(generator)
                self.assertEqual(keys, [3])
                self.assertEqual(observations[-1], ("speech", "fresh-consent",
                    [research.FAVORITE_NAME], "favorite explicit use"))

    def test_first_choice_still_uses_home_when_another_item_is_selected(self):
        choice, control, keys, observations = self.fixture([research.FAVORITE_NAME, "Other"], selected=1)
        self.drive(choice("Choose", lambda value: value == research.FAVORITE_NAME,
                          "fixture", "favorite explicit use"))
        self.assertEqual(keys, [1, 3])
        self.assertEqual(control.GetSelection(), 0)
        self.assertEqual(observations[-1], ("speech", "fixture", [research.FAVORITE_NAME], "favorite explicit use"))

    def test_empty_oversized_absent_or_ambiguous_choice_cannot_send_input(self):
        for values in ([], [research.FAVORITE_NAME] * 9, ["Other"], [research.FAVORITE_NAME] * 2):
            with self.subTest(values=values):
                choice, _, keys, observations = self.fixture(values)
                with self.assertRaises(AssertionError):
                    self.drive(choice("Choose", lambda value: value == research.FAVORITE_NAME, "fixture"))
                self.assertEqual((keys, observations), ([], []))


if __name__ == "__main__":
    unittest.main()
