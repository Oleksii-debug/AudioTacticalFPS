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


if __name__ == "__main__":
    unittest.main()
