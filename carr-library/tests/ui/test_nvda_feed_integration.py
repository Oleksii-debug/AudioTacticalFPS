"""Portable execution of the actual profile plugins and capture boundaries.

NVDA extension modules are substituted; the complete plugin bodies and the
exact passive feed helper execute against ctypes-owned buffers. No native
screen reader, synthesis, rendering, or audio acceptance is claimed here.
"""
from __future__ import annotations

import ast
from contextlib import contextmanager, ExitStack
import ctypes
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import traceback
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / 'scripts/nvda_pcm_observer.py'
PLUGINS = (
    ('reader', ROOT / 'scripts/nvda_acceptance_observer.py', 'on_started', 'stopped'),
    ('research', ROOT / 'tests/ui/nvda_capture_plugin.py', '_started', 'observer_stopped'),
)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


reader = load('feed_integration_reader', ROOT / 'scripts/windows_nvda_reader_smoke.py')
research = load('feed_integration_research', ROOT / 'tests/ui/native_nvda_research_smoke.py')


class Extension:
    def __init__(self):
        self.handlers = []

    def register(self, handler):
        self.handlers.append(handler)

    def unregister(self, handler):
        self.handlers.remove(handler)


def module(name, **values):
    result = ModuleType(name)
    vars(result).update(values)
    return result


class NativeFeedIntegrationTests(unittest.TestCase):
    def retirement_fixture(self):
        order, handlers = [], []
        timer = SimpleNamespace(running=True)
        timer.IsRunning = lambda: timer.running
        progress = SimpleNamespace(closed=False, timer=timer)
        frame = SimpleNamespace(_closing=False, operation_progress=progress)

        def close():
            order.append('normal_close')
            frame._closing = progress.closed = True
            timer.running = False
            return True

        frame.Close = close
        frame.Bind = lambda event, handler: handlers.append((event, handler))
        frame.Destroy = Mock(side_effect=AssertionError('Raw destruction bypassed normal close.'))
        wx = SimpleNamespace(EVT_WINDOW_DESTROY=object())
        gui = SimpleNamespace(SetTopWindow=lambda window: order.append(('top_window', window)),
                              IsMainLoopRunning=lambda: True, GetExitOnFrameDelete=lambda: False)

        def destroyed(window):
            event = SimpleNamespace(GetEventObject=lambda: window, Skip=lambda: order.append('event_skip'))
            for kind, handler in handlers:
                self.assertIs(kind, wx.EVT_WINDOW_DESTROY)
                handler(event)

        return SimpleNamespace(wx=wx, gui=gui, frame=frame, order=order, destroyed=destroyed)

    def test_native_retirement_uses_normal_close_and_waits_for_exact_source_window(self):
        value = self.retirement_fixture()
        route = research.retire_source_desktop(value.wx, value.gui, value.frame)
        predicate, label, timeout = next(route)
        self.assertEqual(value.order, [('top_window', None), 'normal_close'])
        self.assertEqual(timeout, 20)
        self.assertIn('native retirement', label)
        self.assertFalse(predicate())
        value.destroyed(object())  # A child destruction cannot release the source data root.
        self.assertFalse(predicate())
        value.destroyed(value.frame)
        self.assertTrue(predicate())
        with self.assertRaises(StopIteration) as completed:
            next(route)
        self.assertEqual(completed.exception.value, dict(source_destroyed=True,
            progress_closed=True, progress_timer_stopped=True, main_loop_running=True,
            exit_on_frame_delete=False))
        value.frame.Destroy.assert_not_called()

    def test_native_retirement_refuses_veto_or_live_progress_callback(self):
        for fault in ('veto', 'frame_open', 'progress_open', 'timer_running'):
            with self.subTest(fault=fault):
                value = self.retirement_fixture()
                close = value.frame.Close

                def faulty_close():
                    if fault == 'veto':
                        return False
                    close()
                    if fault == 'frame_open': value.frame._closing = False
                    if fault == 'progress_open': value.frame.operation_progress.closed = False
                    if fault == 'timer_running': value.frame.operation_progress.timer.running = True
                    return True

                value.frame.Close = faulty_close
                with self.assertRaises(AssertionError):
                    next(research.retire_source_desktop(value.wx, value.gui, value.frame))
                value.frame.Destroy.assert_not_called()

    def test_native_retirement_precedes_source_detach_and_requires_live_loop(self):
        tree = ast.parse((ROOT / 'tests/ui/native_nvda_research_smoke.py').read_text(encoding='utf-8'))
        block, = [node for node in ast.walk(tree) if isinstance(node, ast.If)
                  and any(isinstance(item, ast.Assign) and isinstance(item.value, ast.YieldFrom)
                          and isinstance(item.value.value, ast.Call)
                          and isinstance(item.value.value.func, ast.Name)
                          and item.value.value.func.id == 'retire_source_desktop' for item in node.body)]
        calls = [(index, call) for index, item in enumerate(block.body)
                 for call in ast.walk(item) if isinstance(call, ast.Call)]
        retire, = [index for index, call in calls if isinstance(call.func, ast.Name)
                   and call.func.id == 'retire_source_desktop']
        detach, = [index for index, call in calls if isinstance(call.func, ast.Attribute)
                   and call.func.attr == 'rename' and isinstance(call.func.value, ast.Name)
                   and call.func.value.id == 'old_root']
        self.assertLess(retire, detach)
        self.assertFalse(any(isinstance(call.func, ast.Attribute) and call.func.attr == 'Destroy'
                             for _, call in calls))
        value = self.retirement_fixture()
        value.gui.IsMainLoopRunning = lambda: False
        route = research.retire_source_desktop(value.wx, value.gui, value.frame)
        next(route)
        value.destroyed(value.frame)
        with self.assertRaisesRegex(AssertionError, 'bounded native retirement'):
            next(route)

    @contextmanager
    def profile(self, row, *, synth='espeak', copy_helper=True, loaded_player=True):
        name, source, started, stopped = row
        with TemporaryDirectory() as temporary, ExitStack() as stack:
            root = Path(temporary)
            scratchpad = root / 'scratchpad'
            plugin_path = scratchpad / 'globalPlugins/resonanceAcceptance.py'
            plugin_path.parent.mkdir(parents=True)
            shutil.copyfile(source, plugin_path)
            if copy_helper:
                shutil.copyfile(HELPER, scratchpad / 'nvda_pcm_observer.py')
            events = root / ('reader.ndjson' if name == 'reader' else 'resonance-speech.jsonl')
            calls, outcomes, cleanups = [], [], []
            returned = object()

            def original(*args, **kwargs):
                calls.append((args, kwargs))
                if outcomes:
                    raise outcomes.pop(0)
                return returned

            class PluginBase:
                def terminate(self):
                    cleanups.append('base_terminated')

            driver = SimpleNamespace(name=synth, voice='uk', language='uk')
            wasapi = module('wasapi', wasPlay_feed=original)
            espeak = module('synthDrivers._espeak', player=SimpleNamespace(_player=0x1234))
            nvwave = module('nvwave', wasapi=wasapi)
            extensions = module('speech.extensions', pre_speechQueued=Extension(), pre_speech=Extension())
            dependencies = {
                'api': module('api', getFocusObject=lambda: None),
                'config': module('config', conf={'audio': {'outputDevice': 'literal endpoint'}}),
                'core': module('core', postNvdaStartup=Extension()),
                'controlTypes': module('controlTypes', Role=SimpleNamespace(EDITABLETEXT='edit')),
                'globalPluginHandler': module('globalPluginHandler', GlobalPlugin=PluginBase),
                'globalVars': module('globalVars', appArgs=SimpleNamespace(configPath=str(root))),
                'speech': module('speech', extensions=extensions),
                'speech.extensions': extensions,
                'synthDriverHandler': module('synthDriverHandler', getSynth=lambda: driver,
                    pre_synthSpeak=Extension(), synthDoneSpeaking=Extension()),
                'textInfos': module('textInfos', POSITION_ALL='all'),
                'versionInfo': module('versionInfo', version='2026.3.2'),
            }
            if loaded_player:
                dependencies.update(nvwave=nvwave, **{'synthDrivers._espeak': espeak})
            stack.enter_context(patch.dict(sys.modules, dependencies))
            if not loaded_player:
                sys.modules.pop('nvwave', None)
                sys.modules.pop('synthDrivers._espeak', None)
            stack.enter_context(patch.dict(os.environ,
                RESONANCE_NVDA_TARGET_PID='317', RESONANCE_NVDA_EVENTS=str(events)))
            actual = load('feed_plugin_' + name, plugin_path)
            plugin = actual.GlobalPlugin()
            stream = plugin.stream if name == 'reader' else plugin._stream
            fixture = SimpleNamespace(root=root, module=actual, plugin=plugin, events=events,
                start=lambda: getattr(plugin, started)(), stop=plugin.terminate,
                stopped=stopped, wasapi=wasapi, original=original, espeak=espeak,
                calls=calls, outcomes=outcomes, returned=returned, cleanups=cleanups,
                rows=lambda: [json.loads(line) for line in events.read_text(encoding='utf-8').splitlines()])
            try:
                yield fixture
            finally:
                if not stream.closed:
                    plugin.terminate()

    @staticmethod
    def buffer(data=b'\x00\x01\x00\x02'):
        owned = ctypes.create_string_buffer(data, len(data))
        return owned, ctypes.cast(owned, ctypes.c_char_p)

    def test_complete_plugins_retain_ready_baseline_and_closing_prefix_only(self):
        for row in PLUGINS:
            with self.subTest(plugin=row[0]), self.profile(row) as p:
                p.start()
                ready = next(item for item in p.rows() if item['kind'] == 'ready')
                self.assertEqual(ready['native_feed']['phase'], 'ready_baseline')
                self.assertEqual(ready['native_feed']['observed_calls'], 0)
                self.assertTrue(ready['native_feed']['hook_owned'])
                self.assertEqual(ready['native_feed']['helper_sha256'], sha256(HELPER.read_bytes()).hexdigest())
                owned, data = self.buffer()
                self.assertIs(p.wasapi.wasPlay_feed(0x1234, data, 4, None), p.returned)
                p.stop()
                closing = p.rows()[-1]
                self.assertEqual(closing['kind'], p.stopped)
                observed = closing['native_feed']
                self.assertEqual(observed['phase'], 'closing')
                self.assertEqual(observed['observed_calls'], 1)
                self.assertEqual(observed['prefix_observed_bytes'], 4)
                self.assertEqual(observed['nonzero_prefix_bytes'], 2)
                self.assertEqual(observed['render_audio_acceptance'], 'NOT_ESTABLISHED')
                self.assertFalse(observed['zero_prefix_proves_full_silence'])
                self.assertFalse(observed['hook_owned'])
                self.assertTrue(observed['retired'])
                self.assertIs(p.wasapi.wasPlay_feed, p.original)
                self.assertGreaterEqual(closing['perf_counter_ns'], ready['perf_counter_ns'])
                self.assertEqual(p.cleanups, ['base_terminated'])

    def test_plugin_wrapper_forwards_exact_arguments_once_and_same_return(self):
        for row in PLUGINS:
            with self.subTest(plugin=row[0]), self.profile(row) as p:
                p.start()
                owned, data = self.buffer()
                identifier = ctypes.c_uint()
                args = (ctypes.c_void_p(0x1234), data, ctypes.c_uint(4), ctypes.byref(identifier))
                self.assertIs(p.wasapi.wasPlay_feed(*args), p.returned)
                self.assertEqual(len(p.calls), 1)
                for actual, expected in zip(p.calls[0][0], args):
                    self.assertIs(actual, expected)
                self.assertEqual(p.calls[0][1], {})

    def test_dynamic_current_player_rejects_old_handle_without_reading_it(self):
        for row in PLUGINS:
            with self.subTest(plugin=row[0]), self.profile(row) as p:
                p.start()
                owned, data = self.buffer()
                p.wasapi.wasPlay_feed(0x1234, data, 4, None)
                p.espeak.player = SimpleNamespace(_player=0x5678)
                p.wasapi.wasPlay_feed(0x1234, ctypes.c_char_p(1), 4, None)
                p.wasapi.wasPlay_feed(0x5678, data, 4, None)
                p.stop()
                self.assertEqual(len(p.calls), 3)
                self.assertEqual(p.rows()[-1]['native_feed']['observed_calls'], 2)

    def test_original_native_exception_identity_survives_plugin_observation(self):
        for row in PLUGINS:
            with self.subTest(plugin=row[0]), self.profile(row) as p:
                p.start()
                owned, data = self.buffer()
                primary = OSError('original native failure')
                p.outcomes.append(primary)
                with self.assertRaises(OSError) as caught:
                    p.wasapi.wasPlay_feed(0x1234, data, 4, None)
                self.assertIs(caught.exception, primary)
                p.stop()
                self.assertEqual(p.rows()[-1]['native_feed']['native_raised_calls'], 1)
                self.assertEqual(len(p.calls), 1)

    def test_text_synth_never_loads_helper_or_initializes_player(self):
        for row in PLUGINS:
            with self.subTest(plugin=row[0]), self.profile(row, synth='silence',
                    copy_helper=False, loaded_player=False) as p:
                p.start()
                p.stop()
                for item in p.rows():
                    if item['kind'] in ('ready', p.stopped):
                        self.assertEqual(item['native_feed']['status'], 'NOT_RUN')
                        self.assertEqual(item['native_feed']['reason'], 'actual_synth_not_espeak')
                        self.assertEqual(item['native_feed']['render_audio_acceptance'], 'NOT_ESTABLISHED')
                self.assertNotIn('nvwave', sys.modules)
                self.assertNotIn('synthDrivers._espeak', sys.modules)
                self.assertEqual(p.calls, [])

    def test_missing_helper_is_diagnostic_and_keeps_real_synth_ready(self):
        for row in PLUGINS:
            with self.subTest(plugin=row[0]), self.profile(row, copy_helper=False) as p:
                p.start()
                ready = next(item for item in p.rows() if item['kind'] == 'ready')
                self.assertEqual(ready['native_feed']['status'], 'DIAGNOSTIC_ERROR')
                self.assertEqual(ready['native_feed']['error_type'], 'FileNotFoundError')
                self.assertEqual(ready['voice'], 'uk')
                self.assertIs(p.wasapi.wasPlay_feed, p.original)

    def test_missing_existing_player_is_not_imported_as_recovery(self):
        for row in PLUGINS:
            with self.subTest(plugin=row[0]), self.profile(row, loaded_player=False) as p:
                p.start()
                ready = next(item for item in p.rows() if item['kind'] == 'ready')
                self.assertEqual(ready['native_feed']['status'], 'DIAGNOSTIC_ERROR')
                self.assertEqual(ready['native_feed']['error_type'], 'KeyError')
                self.assertNotIn('nvwave', sys.modules)
                self.assertNotIn('synthDrivers._espeak', sys.modules)

    def test_failed_closing_transcript_still_retires_owned_hook(self):
        for row in PLUGINS:
            with self.subTest(plugin=row[0]), self.profile(row) as p:
                p.start()
                primary = OSError('original transcript failure')
                writer = 'write' if row[0] == 'reader' else '_write'
                with patch.object(p.plugin, writer, side_effect=primary):
                    with self.assertRaises(OSError) as caught:
                        p.stop()
                self.assertIs(caught.exception, primary)
                self.assertIs(p.wasapi.wasPlay_feed, p.original)
                self.assertTrue(p.plugin._feed_observer.snapshot()['retired'])
                self.assertEqual(p.cleanups, ['base_terminated'])

    def test_closing_preserves_a_newer_hook(self):
        for row in PLUGINS:
            with self.subTest(plugin=row[0]), self.profile(row) as p:
                p.start()
                newer = Mock()
                p.wasapi.wasPlay_feed = newer
                p.stop()
                self.assertIs(p.wasapi.wasPlay_feed, newer)
                newer.assert_not_called()
                self.assertTrue(p.rows()[-1]['native_feed']['retired'])

    def test_real_plugin_quota_is_finite_and_no_summary_callback_runs_on_feed(self):
        for row in PLUGINS:
            with self.subTest(plugin=row[0]), self.profile(row) as p:
                p.start()
                before = p.rows()
                owned, data = self.buffer(b'\x00\x00\x00\x00')
                p.wasapi.wasPlay_feed(0x1234, data, 4, None)
                self.assertEqual(p.rows(), before)
                p.stop()
                snapshot = p.rows()[-1]['native_feed']
                self.assertEqual(snapshot['limits'], dict(prefix_bytes=4096,
                    total_bytes=1024 * 1024, calls=4096, reports=8))
                self.assertEqual(snapshot['report_attempts'], 0)
                self.assertEqual(snapshot['all_zero_observed_prefix_calls'], 1)
                self.assertNotEqual(snapshot['status'], 'PASS')

    def test_reader_profile_copies_exact_helper_outside_global_plugin_autoload(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            profile, plugin, environment = reader.isolated_profile(root, root / 'events')
            helper = profile / 'scratchpad/nvda_pcm_observer.py'
            self.assertEqual(helper.read_bytes(), HELPER.read_bytes())
            self.assertEqual(list(plugin.parent.iterdir()), [plugin])

    def test_research_profile_copies_helper_only_for_espeak_outside_autoload(self):
        class LaunchObserved(Exception):
            pass
        process_module = module('carr_library.audio.capture_process',
            start_owned_process=Mock(side_effect=LaunchObserved), stop_owned_process=Mock())
        for synth in ('espeak', 'silence'):
            with self.subTest(synth=synth), TemporaryDirectory() as temporary:
                root = Path(temporary)
                (root / 'nvda.exe').write_bytes(b'never executed')
                profile = root / 'profile'
                with patch.dict(sys.modules, {'carr_library.audio.capture_process': process_module}), \
                     patch.object(research.subprocess, 'run', return_value=SimpleNamespace(returncode=1)):
                    with self.assertRaises(LaunchObserved):
                        research.start_nvda(root, profile, root / 'nvda.log', synth)
                helper = profile / 'scratchpad/nvda_pcm_observer.py'
                self.assertEqual(helper.exists(), synth == 'espeak')
                if helper.exists():
                    self.assertEqual(helper.read_bytes(), HELPER.read_bytes())
                self.assertEqual([p.name for p in (profile / 'scratchpad/globalPlugins').iterdir()],
                                 ['resonanceAcceptance.py'])

    def test_capture_boundary_keeps_qpc_and_monotonic_domains_separate(self):
        report = {}
        with patch.object(reader, 'perf_counter_ns', side_effect=(100_000, 200_000)), \
             patch.object(reader, 'monotonic_ns', side_effect=(7, 9)):
            reader.record_capture_boundary(report, 'start')
            reader.record_capture_boundary(report, 'end')
        window = report['capture_window']
        self.assertEqual((window['start_perf_counter_ns'], window['end_perf_counter_ns']),
                         (100_000, 200_000))
        self.assertEqual((window['start_monotonic_ns'], window['end_monotonic_ns']), (7, 9))
        self.assertEqual(window['render_audio_acceptance'], 'NOT_ESTABLISHED')
        self.assertIn('before capture exit', window['bounds'])

    def test_clock_diagnostic_failure_does_not_replace_scenario_outcome(self):
        report = {}
        with patch.object(reader, 'perf_counter_ns', side_effect=OSError('clock unavailable')), \
             patch.object(reader, 'monotonic_ns', return_value=8):
            reader.record_capture_boundary(report, 'end')
        self.assertIsNone(report['capture_window']['end_perf_counter_ns'])
        self.assertEqual(report['capture_window']['end_perf_counter_ns_error'], 'OSError')
        self.assertEqual(report['capture_window']['end_monotonic_ns'], 8)
        self.assertEqual(report['capture_window']['render_audio_acceptance'], 'NOT_ESTABLISHED')

    def test_reader_actual_capture_block_records_boundaries_even_when_scenario_fails(self):
        tree = ast.parse((ROOT / 'scripts/windows_nvda_reader_smoke.py').read_text(encoding='utf-8'))
        run = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'run')
        block, = [node for node in ast.walk(run) if isinstance(node, ast.With)
                  and any(isinstance(item.context_expr, ast.Name) and item.context_expr.id == 'capture'
                          for item in node.items)]
        order = []
        primary = RuntimeError('original scenario failure')

        class Capture:
            def __enter__(self):
                order.append('capture_enter')

            def __exit__(self, kind, value, tb):
                order.append('capture_exit')
                self.error = value

        capture = Capture()
        def scenario(*args):
            order.append('scenario')
            raise primary
        namespace = dict(capture=capture, report={}, nvda=None, output_device='literal endpoint',
            private=None, events=None, native=None, args=SimpleNamespace(report=Path('result.json')),
            start_audio_sampler=lambda *args: order.append('sampler'), exercise_reader=scenario,
            record_capture_boundary=lambda report, phase: order.append(phase))
        with self.assertRaises(RuntimeError) as caught:
            exec(compile(ast.Module(body=[block], type_ignores=[]), '<actual reader capture block>', 'exec'), namespace)
        self.assertIs(caught.exception, primary)
        self.assertIs(capture.error, primary)
        self.assertEqual(order, ['capture_enter', 'start', 'sampler', 'scenario', 'end', 'capture_exit'])

    def test_nonzero_feed_diagnostics_cannot_qualify_either_silent_pcm_gate(self):
        for path, function in ((ROOT / 'scripts/windows_nvda_reader_smoke.py', 'run'),
                               (ROOT / 'tests/ui/native_nvda_research_smoke.py', 'main')):
            with self.subTest(probe=path.name):
                tree = ast.parse(path.read_text(encoding='utf-8'))
                owner = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == function)
                call, = [node for node in ast.walk(owner) if isinstance(node, ast.Call)
                         and len(node.args) == 2 and isinstance(node.args[1], ast.Constant)
                         and isinstance(node.args[1].value, str)
                         and 'non-silent loopback PCM' in node.args[1].value]
                namespace = dict(capture=SimpleNamespace(error=None, packet_count=10,
                    nonzero_packets=0, path=SimpleNamespace(is_file=lambda: True)),
                    capture_started=True, require=reader.require,
                    support=SimpleNamespace(require=reader.require),
                    report={'native_feed': {'nonzero_prefix_bytes': 4000, 'native_returned_calls': 20}})
                with self.assertRaises(AssertionError):
                    exec(compile(ast.fix_missing_locations(ast.Module(
                        body=[ast.Expr(value=call)], type_ignores=[])),
                                 '<actual PCM gate>', 'exec'), namespace)

    def test_research_actual_capture_blocks_record_inside_successful_entry_and_exit(self):
        tree = ast.parse((ROOT / 'tests/ui/native_nvda_research_smoke.py').read_text(encoding='utf-8'))
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'main')

        def capture_creation(item, filename):
            return (isinstance(item, ast.Assign) and isinstance(item.value, ast.Call)
                    and isinstance(item.value.func, ast.Attribute)
                    and item.value.func.attr == 'create_render_capture'
                    and any(isinstance(part, ast.Constant) and part.value == filename
                            for part in ast.walk(item.value)))

        start, = [node for node in ast.walk(main) if isinstance(node, ast.If)
                  and any(capture_creation(item, 'synthetic-research-output.wav')
                          for item in node.body)]
        end, = [node for node in ast.walk(main) if isinstance(node, ast.If)
                and isinstance(node.test, ast.Compare) and isinstance(node.test.left, ast.Name)
                and node.test.left.id == 'capture']
        order = []

        class Capture:
            error = None
            packet_count = nonzero_packets = 10
            path = SimpleNamespace(is_file=lambda: True)

            def __enter__(self):
                order.append('capture_enter')

            def __exit__(self, *args):
                order.append('capture_exit')

            def evidence(self):
                return {'capture': 'fixture only'}

        capture = Capture()
        support = SimpleNamespace(create_render_capture=lambda *args: capture,
            record_capture_boundary=lambda report, phase: order.append(phase), require=reader.require,
            start_audio_sampler=lambda *args: order.append('sampler'))
        namespace = dict(support=support, capture=None, capture_started=False, receipt={},
            output=Path('output'), process=None, endpoint=None, private=None, traceback=traceback,
            report={'failures': []})
        execute = lambda node: exec(compile(ast.Module(body=[node], type_ignores=[]),
                                            '<actual research capture block>', 'exec'), namespace)
        execute(start)
        execute(end)
        self.assertEqual(order, ['capture_enter', 'start', 'sampler', 'end', 'capture_exit'])
        self.assertEqual(namespace['report']['failures'], [])
        order.clear()
        with patch.object(Capture, '__enter__', side_effect=OSError('capture did not open')):
            with self.assertRaises(OSError):
                execute(start)
        self.assertEqual(order, [])

        # Execute both real capture phases of the crash/reopen route, not a
        # hand-written surrogate. Keep the original one-phase contract above.
        recovery, = [node for node in ast.walk(main) if isinstance(node, ast.If)
                     and any(capture_creation(item, 'synthetic-recovered-note-output.wav')
                             for item in node.body)]
        body = recovery.body
        first_end, = [i for i, item in enumerate(body) if isinstance(item, ast.Expr)
                      and isinstance(item.value, ast.Call)
                      and isinstance(item.value.func, ast.Attribute)
                      and item.value.func.attr == 'record_capture_boundary'
                      and isinstance(item.value.args[-1], ast.Constant)
                      and item.value.args[-1].value == 'end']
        first_reset, = [i for i, item in enumerate(body) if isinstance(item, ast.Assign)
                        and any(isinstance(t, ast.Name) and t.id == 'capture_started'
                                for t in item.targets)
                        and isinstance(item.value, ast.Constant) and item.value.value is False]
        second_start, = [i for i, item in enumerate(body)
                         if capture_creation(item, 'synthetic-recovered-note-output.wav')]
        second_boundary, = [i for i, item in enumerate(body) if i > second_start
                            and isinstance(item, ast.Expr) and isinstance(item.value, ast.Call)
                            and isinstance(item.value.func, ast.Attribute)
                            and item.value.func.attr == 'record_capture_boundary']
        self.assertLess(first_end, first_reset)
        self.assertLess(first_reset, second_start)
        self.assertLess(second_start, second_boundary)
        first_close = body[first_end:first_reset + 1]
        second_open = body[second_start:second_boundary + 1]
        execute_statements = lambda statements: exec(compile(ast.Module(
            body=statements, type_ignores=[]), '<actual split capture phase>', 'exec'), namespace)

        order.clear()
        created, boundaries = [], []

        def create(receipt, path):
            name = path.name
            created.append(name)
            instance = Capture()
            instance.evidence = lambda: {'fixture_name': name}
            return instance

        def boundary(report, phase):
            boundaries.append((report, phase))
            order.append(phase)

        support.create_render_capture = create
        support.record_capture_boundary = boundary
        namespace.update(capture=None, capture_started=False, report={'failures': []})
        execute(start)
        execute_statements(first_close)
        self.assertIsNone(namespace['capture'])
        self.assertFalse(namespace['capture_started'])
        execute_statements(second_open)
        self.assertTrue(namespace['capture_started'])
        execute(end)
        self.assertEqual(created, ['synthetic-research-output.wav',
                                   'synthetic-recovered-note-output.wav'])
        self.assertEqual(order, ['capture_enter', 'start', 'sampler', 'end', 'capture_exit',
                                 'capture_enter', 'start', 'end', 'capture_exit'])
        report = namespace['report']
        self.assertEqual(report['failures'], [])
        self.assertEqual(report['loopback_render_audio'],
                         {'fixture_name': created[0]})
        self.assertEqual(report['recovered_note_render_audio'],
                         {'fixture_name': created[1]})
        self.assertEqual([phase for _, phase in boundaries], ['start', 'end', 'start', 'end'])
        self.assertIs(boundaries[0][0], report)
        self.assertIs(boundaries[1][0], report)
        self.assertIs(boundaries[2][0], report['recovered_note_capture_window'])
        self.assertIs(boundaries[3][0], report['recovered_note_capture_window'])

        # Silent first phase must fail before any second capture is created.
        namespace.update(capture=None, capture_started=False, report={'failures': []})
        execute(start)
        namespace['capture'].nonzero_packets = 0
        with self.assertRaises(AssertionError):
            execute_statements(first_close)
        self.assertEqual(created[-1], 'synthetic-research-output.wav')
        self.assertNotIn('recovered_note_render_audio', namespace['report'])

        # Silent recovered phase must also fail the final gate and remain in
        # the report; no native-feed diagnostic can substitute for PCM.
        namespace.update(capture=None, capture_started=False, report={'failures': []})
        execute(start)
        execute_statements(first_close)
        execute_statements(second_open)
        namespace['capture'].nonzero_packets = 0
        execute(end)
        self.assertTrue(namespace['report']['failures'])
        self.assertIn('non-silent loopback PCM', namespace['report']['failures'][0])


if __name__ == '__main__':
    unittest.main()
