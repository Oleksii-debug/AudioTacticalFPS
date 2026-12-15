"""Portable execution of the actual profile plugins and capture boundaries.

NVDA extension modules are substituted; the complete plugin bodies and the
exact passive feed helper execute against ctypes-owned buffers. No native
screen reader, synthesis, rendering, or audio acceptance is claimed here.
"""
from __future__ import annotations

import ast
from contextlib import contextmanager, ExitStack
import ctypes
import gc
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import weakref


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

    @contextmanager
    def speech_profile(self):
        # The real observer body runs against substitute extension modules.
        # These tests establish correlation contracts, never native speech.
        class FocusLossCancellableSpeechCommand:
            pass

        class IndexCommand:
            def __init__(self, index):
                self.index = index

        with self.profile(PLUGINS[1]) as p:
            focus = SimpleNamespace(name='Confirm provider task',
                role=SimpleNamespace(name='DIALOG'), states=[SimpleNamespace(name='FOCUSABLE')],
                processID=317, windowHandle=2048, appModule=SimpleNamespace(appName='python'))
            driver = SimpleNamespace(name='espeak', speak=Mock(side_effect=AssertionError(
                'The observer must not request synthesis.')))
            manager = SimpleNamespace(_cancelCommandsForUtteranceBeingSpokenBySynth={})
            dependencies = {'speech.commands': module('speech.commands', IndexCommand=IndexCommand),
                            'speech.speech': module('speech.speech', _manager=manager)}
            with patch.dict(sys.modules, dependencies), \
                    patch.object(p.module.api, 'getFocusObject', return_value=focus), \
                    patch.object(p.module.synthDriverHandler, 'getSynth', return_value=driver):
                p.command_type, p.index_type = FocusLossCancellableSpeechCommand, IndexCommand
                p.focus, p.driver, p.manager = focus, driver, manager
                p.generated = lambda sequence: p.plugin._generated(sequence, None, None)
                p.spoken = p.plugin._speech
                yield p
                driver.speak.assert_not_called()

    def test_exact_command_and_actual_index_link_changed_url_pronunciation_once(self):
        cases = (
            ('http://127.0.0.1:65261/v1', 'http: slash  slash 127.0.0.1:65261 slash v 1'),
            ('http://127.0.0.1:62597/v1', 'http: слеш  слеш 127.0.0.1:62597 слеш v 1'),
        )
        for raw, audible in cases:
            with self.subTest(raw=raw), self.speech_profile() as p:
                command = p.command_type()
                original = ['Confirm provider task', raw, command]
                p.generated(original)
                command._utteranceIndex = 17  # The manager's prior normal processing.
                current = p.manager._cancelCommandsForUtteranceBeingSpokenBySynth
                current[command] = 17
                language = type('LangChangeCommand', (), {})()
                spoken = [language, 'Confirm provider task', audible, p.index_type(17)]
                original_ids, spoken_ids = list(map(id, original)), list(map(id, spoken))
                command_state = dict(vars(command))
                p.spoken(spoken)
                generated, synth = p.rows()[-2:]
                original_fields = {'sequence', 'kind', 'pid', 'monotonic', 'perf_counter_ns',
                                   'text', 'commands', 'synth', 'focus'}
                self.assertEqual(set(generated), original_fields)
                self.assertEqual(set(synth), original_fields | {'speech_indices', 'speech_link'})
                self.assertEqual(generated['text'], 'Confirm provider task ' + raw)
                self.assertEqual(synth['text'], 'Confirm provider task ' + audible)
                self.assertEqual(generated['commands'], ['FocusLossCancellableSpeechCommand'])
                self.assertEqual(synth['commands'], ['LangChangeCommand', 'IndexCommand'])
                self.assertEqual(synth['speech_indices'], [17])
                self.assertEqual(synth['speech_link'], dict(schema='nvda-generated-synth-link/1',
                    generated_sequence=generated['sequence'], utterance_index=17))
                self.assertEqual(synth['focus'], generated['focus'])
                self.assertLess(generated['perf_counter_ns'], synth['perf_counter_ns'])
                self.assertEqual(list(map(id, original)), original_ids)
                self.assertEqual(list(map(id, spoken)), spoken_ids)
                self.assertEqual(vars(command), command_state)
                self.assertEqual(list(current.items()), [(command, 17)])
                p.spoken(spoken)
                self.assertNotIn('speech_link', p.rows()[-1])

    def test_identical_looking_equal_command_cannot_borrow_original_identity(self):
        with self.speech_profile() as p:
            command_type = type('FocusLossCancellableSpeechCommand', (), {
                '__eq__': lambda self, other: True, '__hash__': lambda self: 1})
            original, other = command_type(), command_type()
            p.generated(['same dialog and exact same words', original])
            p.manager._cancelCommandsForUtteranceBeingSpokenBySynth[other] = 8
            p.spoken(['same dialog and exact same words', p.index_type(8)])
            self.assertNotIn('speech_link', p.rows()[-1])
            self.assertIs(next(iter(p.manager._cancelCommandsForUtteranceBeingSpokenBySynth)), other)

    def test_missing_or_changed_manager_contract_keeps_original_event_logging(self):
        cases = ('module_missing', 'manager_missing', 'mapping_missing', 'mapping_wrong_type',
                 'mapping_too_large', 'invalid_mapping_index')
        for case in cases:
            with self.subTest(case=case), self.speech_profile() as p:
                command = p.command_type()
                p.generated(['exact raw disclosure', command])
                if case == 'module_missing':
                    del sys.modules['speech.speech']
                elif case == 'manager_missing':
                    del sys.modules['speech.speech']._manager
                elif case == 'mapping_missing':
                    del p.manager._cancelCommandsForUtteranceBeingSpokenBySynth
                elif case == 'mapping_wrong_type':
                    p.manager._cancelCommandsForUtteranceBeingSpokenBySynth = [(command, 8)]
                elif case == 'mapping_too_large':
                    p.manager._cancelCommandsForUtteranceBeingSpokenBySynth = {
                        p.command_type(): 8 for _ in range(129)}
                else:
                    p.manager._cancelCommandsForUtteranceBeingSpokenBySynth = {command: True}
                p.spoken(['actual audible disclosure', p.index_type(8)])
                observed = p.rows()[-1]
                self.assertEqual(observed['kind'], 'synth_speech')
                self.assertEqual(observed['text'], 'actual audible disclosure')
                self.assertEqual(observed['speech_indices'], [8])
                self.assertNotIn('speech_link', observed)

    def test_only_actual_unique_index_commands_can_identify_an_utterance(self):
        cases = ('wrong_index', 'duplicate_index', 'bool_index', 'zero_index',
                 'out_of_range', 'same_name_other_type', 'index_module_missing')
        for case in cases:
            with self.subTest(case=case), self.speech_profile() as p:
                command = p.command_type()
                p.generated(['raw disclosure', command])
                p.manager._cancelCommandsForUtteranceBeingSpokenBySynth[command] = 8
                indices = [p.index_type(8)]
                if case == 'wrong_index':
                    indices = [p.index_type(9)]
                elif case == 'duplicate_index':
                    indices *= 2
                elif case == 'bool_index':
                    indices = [p.index_type(True)]
                elif case == 'zero_index':
                    indices = [p.index_type(0)]
                elif case == 'out_of_range':
                    indices = [p.index_type(10000)]
                elif case == 'same_name_other_type':
                    indices = [type('IndexCommand', (), {'index': 8})()]
                else:
                    del sys.modules['speech.commands']
                p.spoken(['audible disclosure', *indices])
                self.assertNotIn('speech_link', p.rows()[-1])

    def test_multiple_or_unrelated_original_commands_never_supply_a_link(self):
        for case in ('none', 'multiple', 'extra_command', 'unrelated'):
            with self.subTest(case=case), self.speech_profile() as p:
                command = p.command_type()
                commands = {'none': [], 'multiple': [command, p.command_type()],
                            'extra_command': [command, object()], 'unrelated': [object()]}[case]
                p.generated(['raw disclosure', *commands])
                p.manager._cancelCommandsForUtteranceBeingSpokenBySynth[command] = 8
                p.spoken(['audible disclosure', p.index_type(8)])
                self.assertNotIn('speech_link', p.rows()[-1])

    def test_ambiguous_raw_sources_retire_before_a_later_event_can_borrow_one(self):
        for same_command in (False, True):
            with self.subTest(same_command=same_command), self.speech_profile() as p:
                first = p.command_type()
                second = first if same_command else p.command_type()
                p.generated(['first raw disclosure', first])
                p.generated(['second raw disclosure', second])
                current = p.manager._cancelCommandsForUtteranceBeingSpokenBySynth
                current.update({first: 8, second: 8})
                p.spoken(['audible disclosure', p.index_type(8)])
                self.assertNotIn('speech_link', p.rows()[-1])
                current.clear()
                current[first] = 8
                p.spoken(['later audible disclosure', p.index_type(8)])
                self.assertNotIn('speech_link', p.rows()[-1])

    def test_every_focus_identity_field_must_still_match_and_failure_retires_source(self):
        for case in ('name', 'role', 'states', 'processID', 'windowHandle', 'appModule'):
            with self.subTest(case=case), self.speech_profile() as p:
                command = p.command_type()
                p.generated(['raw disclosure', command])
                p.manager._cancelCommandsForUtteranceBeingSpokenBySynth[command] = 8
                previous = getattr(p.focus, case)
                changed = {'name': 'Another dialog', 'role': SimpleNamespace(name='BUTTON'),
                           'states': [], 'processID': 318, 'windowHandle': 2049,
                           'appModule': SimpleNamespace(appName='another')}
                setattr(p.focus, case, changed[case])
                p.spoken(['audible disclosure', p.index_type(8)])
                self.assertNotIn('speech_link', p.rows()[-1])
                setattr(p.focus, case, previous)
                p.spoken(['later audible disclosure', p.index_type(8)])
                self.assertNotIn('speech_link', p.rows()[-1])

    def test_both_original_and_actual_synth_must_be_espeak(self):
        for change_at in ('generated', 'synth'):
            with self.subTest(change_at=change_at), self.speech_profile() as p:
                command = p.command_type()
                p.driver.name = 'silence' if change_at == 'generated' else 'espeak'
                p.generated(['raw disclosure', command])
                p.manager._cancelCommandsForUtteranceBeingSpokenBySynth[command] = 8
                p.driver.name = 'silence' if change_at == 'synth' else 'espeak'
                p.spoken(['audible disclosure', p.index_type(8)])
                self.assertNotIn('speech_link', p.rows()[-1])

    def test_retention_is_bounded_and_original_object_references_retire_on_stop(self):
        with self.speech_profile() as p:
            references = []
            for number in range(129):
                command = p.command_type()
                references.append(weakref.ref(command))
                p.generated([str(number), command])
            del command
            gc.collect()
            self.assertIsNone(references[0]())
            self.assertTrue(all(reference() is not None for reference in references[1:]))
            self.assertEqual(len(p.plugin._speech_links._entries), 128)
            p.stop()
            gc.collect()
            self.assertTrue(all(reference() is None for reference in references))

    def test_observer_extra_fields_survive_existing_event_parser_without_new_acceptance(self):
        with self.speech_profile() as p:
            consumer = load('speech_link_receipt_contract',
                            ROOT / 'tests/ui/native_res14_provider_translation_smoke.py')
            boundary = consumer.confirmation_event_mark(p.rows(), p.module.time.perf_counter_ns())
            command = p.command_type()
            p.generated(['Confirm provider task http://127.0.0.1:62597/v1', command])
            p.manager._cancelCommandsForUtteranceBeingSpokenBySynth[command] = 8
            p.spoken(['Confirm provider task http: слеш  слеш 127.0.0.1:62597 слеш v 1',
                      p.index_type(8)])
            rows = research.read_events(p.events)
            self.assertEqual(rows, p.rows())

            def window_process(hwnd, output):
                output._obj.value = 317
                return 16

            native = SimpleNamespace(IsWindow=lambda hwnd: hwnd == 2048,
                GetWindowThreadProcessId=window_process, IsChild=lambda parent, child: False)
            options = dict(native=native, dialog_hwnd=2048, observer_pid=os.getpid(),
                           process_id=317, required=['Confirm provider task', 'http://127.0.0.1:62597/v1'])
            proof = consumer.paired_confirmation_speech_evidence(rows, boundary, **options)
            self.assertEqual(proof['events'], [rows[-2]])
            self.assertEqual(proof['audible_events'], [rows[-1]])
            self.assertEqual(proof, consumer.paired_confirmation_speech_evidence(rows, boundary, **options))
            self.assertIsNone(consumer.confirmation_speech_evidence(rows, boundary, **options,
                event_kind='synth_speech', synth='espeak'))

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
        start, = [node for node in ast.walk(main) if isinstance(node, ast.If)
                  and any(isinstance(item, ast.Assign) and isinstance(item.value, ast.Call)
                          and isinstance(item.value.func, ast.Attribute)
                          and item.value.func.attr == 'create_render_capture' for item in node.body)]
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
            output=Path('output'), process=None, endpoint=None, private=None, report={'failures': []})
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


if __name__ == '__main__':
    unittest.main()
