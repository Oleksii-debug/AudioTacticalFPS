"""Stdlib contracts for retained NVDA evidence; no simulated NVDA PASS."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/windows_installed_nvda_smoke.py'
spec = importlib.util.spec_from_file_location('installed_nvda_probe_contracts', SCRIPT)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def segment(text):
    return ('IO - inputCore.InputManager.executeGesture (12:00:00.000) - winInputHook (1):\n'
            'Input: kb(desktop):NVDA+tab\n'
            'IO - speech.speech.speak (12:00:00.020) - MainThread (2):\n'
            'Speaking ' + repr([text, 'button']) + '\n').encode('utf-8')


class RetainedAnnouncementContracts(unittest.TestCase):
    def evidence(self):
        raw, observations = b'', []
        for control, label, action in probe.EXPECTED:
            start = len(raw)
            raw += segment(label)
            observations.append(dict(control=control, expected_name=label, navigation=action,
                query='NVDA+Tab', speech=probe.captured_speech(raw[start:]),
                log_start=start, log_end=len(raw), native_focus='PASS', foreground_owner='PASS'))
        return raw, observations

    def test_requires_an_actual_focus_query_before_speech(self):
        stale = b"Speaking ['old label']\n"
        self.assertEqual(probe.captured_speech(stale), [])
        raw = stale + segment('Бібліотека й тема дослідження')
        self.assertEqual(probe.captured_speech(raw), ['Бібліотека й тема дослідження button'])

    def test_handles_utf8_and_nonliteral_speech_commands_without_execution(self):
        with tempfile.TemporaryDirectory() as temporary:
            marker = Path(temporary) / 'must-not-exist'
            expression = ("[LangChangeCommand('uk'), 'Назва', "
                          "__import__('pathlib').Path(" + repr(str(marker)) + ").touch(), 'button']")
            raw = ('Input: kb(desktop):NVDA+tab\nSpeaking ' + expression + '\n').encode('utf-8')
            self.assertEqual(probe.captured_speech(raw), ['Назва button'])
            self.assertFalse(marker.exists())

    def test_wrong_input_and_incomplete_logger_records_are_not_evidence(self):
        self.assertEqual(probe.captured_speech(b"Input: kb(desktop):tab\nSpeaking ['label']\n"), [])
        self.assertEqual(probe.captured_speech(b"Input: kb(desktop):NVDA+tab\nSpeaking ['unfinished\n"), [])

    def test_parent_rederives_every_retained_announcement(self):
        raw, observations = self.evidence()
        probe.validate_observations(observations, raw)
        observations[2]['speech'] = ['fabricated announcement']
        with self.assertRaisesRegex(AssertionError, 'retained NVDA log'):
            probe.validate_observations(observations, raw)

    def test_stale_log_ranges_and_missing_focus_are_refused(self):
        raw, observations = self.evidence()
        observations[1]['log_start'] = 0
        with self.assertRaisesRegex(AssertionError, 'log boundaries'):
            probe.validate_observations(observations, raw)
        raw, observations = self.evidence()
        observations[3]['native_focus'] = 'NOT_RUN'
        with self.assertRaisesRegex(AssertionError, 'retained NVDA log'):
            probe.validate_observations(observations, raw)

    def test_missing_case_cannot_be_a_success(self):
        raw, observations = self.evidence()
        with self.assertRaisesRegex(AssertionError, 'five'):
            probe.validate_observations(observations[:-1], raw)

    def test_launch_is_profile_scoped_and_never_uses_global_quit(self):
        args = probe.nvda_arguments(Path('private-profile'), Path('private.log'))
        self.assertIn('--config-path=private-profile', args)
        self.assertIn('--log-file=private.log', args)
        self.assertIn('--ease-of-access', args)
        self.assertIn('--disable-addons', args)
        self.assertIn('--no-sr-flag', args)
        self.assertNotIn('--quit', args)
        self.assertNotIn('-q', args)

    def test_non_windows_never_creates_a_portable_copy_or_reports_pass(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            report, work = root / 'result.json', root / 'portable'
            with patch.object(probe.sys, 'platform', 'linux'):
                code = probe.main(['--run', '--bundle', str(root / 'absent-bundle'),
                                   '--source-commit', 'a' * 40, '--work-dir', str(work),
                                   '--report', str(report)])
            value = json.loads(report.read_bytes())
            self.assertEqual(code, 77)
            self.assertEqual(value['status'], 'NOT_RUN')
            self.assertEqual(value['nvda_generated_speech'], 'NOT_RUN')
            self.assertEqual(value['audio_listening'], 'NOT_RUN')
            self.assertFalse(work.exists())



class ObserverLifetimeContracts(unittest.TestCase):
    def test_waits_for_main_loop_before_touching_application_wrapper(self):
        with tempfile.TemporaryDirectory() as temporary:
            error = Path(temporary) / 'observer-error.json'
            application, callback = object(), Mock()
            states = iter((False, False, True))
            ready = {'value': False}

            def running():
                ready['value'] = next(states)
                return ready['value']

            def current():
                self.assertTrue(ready['value'], 'GetApp was touched before MainLoop.')
                return application

            wx = SimpleNamespace(App=SimpleNamespace(IsMainLoopRunning=Mock(side_effect=running)),
                                 GetApp=Mock(side_effect=current), CallAfter=Mock())
            stop = Mock()
            stop.wait.return_value = False
            with patch.dict(probe.sys.modules, {'wx': wx}), patch.object(probe, 'monotonic', return_value=0):
                self.assertTrue(probe.queue_observer_when_ready(stop, 1, callback, error))
            self.assertEqual(wx.App.IsMainLoopRunning.call_count, 3)
            wx.GetApp.assert_called_once_with()
            wx.CallAfter.assert_called_once_with(callback, application)
            callback.assert_not_called()
            self.assertFalse(error.exists())

    def test_partial_wx_import_waits_for_complete_running_application(self):
        with tempfile.TemporaryDirectory() as temporary:
            error = Path(temporary) / 'observer-error.json'
            application, callback = object(), Mock()
            partial = SimpleNamespace(GetApp=Mock(side_effect=AssertionError('partial application access')))
            complete = SimpleNamespace(App=SimpleNamespace(IsMainLoopRunning=Mock(return_value=True)),
                                       GetApp=Mock(return_value=application), CallAfter=Mock())
            turn = {'value': 0}

            def wait(_):
                turn['value'] += 1
                probe.sys.modules['wx'] = partial if turn['value'] == 1 else complete
                return False

            stop = Mock()
            stop.wait.side_effect = wait
            with patch.dict(probe.sys.modules, {'wx': partial}), patch.object(probe, 'monotonic', return_value=0):
                self.assertTrue(probe.queue_observer_when_ready(stop, 1, callback, error))
            partial.GetApp.assert_not_called()
            complete.GetApp.assert_called_once_with()
            complete.CallAfter.assert_called_once_with(callback, application)
            self.assertEqual(turn['value'], 2)
            self.assertFalse(error.exists())

    def test_stop_before_start_never_touches_or_queues_an_application(self):
        with tempfile.TemporaryDirectory() as temporary:
            error = Path(temporary) / 'observer-error.json'
            wx = SimpleNamespace(App=SimpleNamespace(IsMainLoopRunning=Mock()),
                                 GetApp=Mock(), CallAfter=Mock())
            stop = Mock()
            stop.wait.return_value = True
            with patch.dict(probe.sys.modules, {'wx': wx}):
                self.assertFalse(probe.queue_observer_when_ready(stop, 1, Mock(), error))
            wx.App.IsMainLoopRunning.assert_not_called()
            wx.GetApp.assert_not_called()
            wx.CallAfter.assert_not_called()
            self.assertFalse(error.exists())

    def test_native_post_failure_is_retained_once_instead_of_silent_daemon_death(self):
        with tempfile.TemporaryDirectory() as temporary:
            error = Path(temporary) / 'observer-error.json'
            application = object()
            message = 'wrapped C/C++ object of type PyApp has been deleted'
            wx = SimpleNamespace(App=SimpleNamespace(IsMainLoopRunning=Mock(return_value=True)),
                                 GetApp=Mock(return_value=application),
                                 CallAfter=Mock(side_effect=RuntimeError(message)))
            stop = Mock()
            stop.wait.return_value = False
            with patch.dict(probe.sys.modules, {'wx': wx}), patch.object(probe, 'monotonic', return_value=0), \
                    patch.object(probe.traceback, 'print_exc'):
                self.assertFalse(probe.queue_observer_when_ready(stop, 1, Mock(), error))
            value = json.loads(error.read_bytes())
            self.assertEqual(value['status'], 'FAIL')
            self.assertEqual(value['error_type'], 'RuntimeError')
            self.assertEqual(value['error'], message)
            self.assertIn('RuntimeError: ' + message, value['traceback'])
            self.assertEqual(wx.CallAfter.call_count, 1)
            self.assertEqual(stop.wait.call_count, 1)

    def test_readiness_deadline_retains_failure_without_posting(self):
        with tempfile.TemporaryDirectory() as temporary:
            error = Path(temporary) / 'observer-error.json'
            wx = SimpleNamespace(App=SimpleNamespace(IsMainLoopRunning=Mock()),
                                 GetApp=Mock(), CallAfter=Mock())
            stop = Mock()
            stop.wait.return_value = False
            with patch.dict(probe.sys.modules, {'wx': wx}), patch.object(probe, 'monotonic', return_value=1), \
                    patch.object(probe.traceback, 'print_exc'):
                self.assertFalse(probe.queue_observer_when_ready(stop, 1, Mock(), error))
            value = json.loads(error.read_bytes())
            self.assertEqual(value['status'], 'FAIL')
            self.assertEqual(value['error_type'], 'AssertionError')
            self.assertIn('main loop did not become ready', value['error'])
            wx.App.IsMainLoopRunning.assert_not_called()
            wx.GetApp.assert_not_called()
            wx.CallAfter.assert_not_called()

    def test_parent_fails_on_observer_marker_without_waiting_for_process_timeout(self):
        with tempfile.TemporaryDirectory() as temporary:
            error = Path(temporary) / 'observer-error.json'
            error.write_text('{"status":"FAIL","error":"native post failed"}', encoding='utf-8')
            for poll_result in (None, 0):
                with self.subTest(poll_result=poll_result):
                    child = Mock()
                    child.poll.return_value = poll_result
                    child.returncode = 0
                    with patch.object(probe, 'monotonic', side_effect=AssertionError('unnecessary deadline wait')):
                        with self.assertRaisesRegex(AssertionError, 'application observer failed'):
                            probe.wait_owned(child, 1, (), observer_error=error)
                    child.wait.assert_not_called()


if __name__ == '__main__':
    unittest.main()
