"""Measured native presentation boundaries; no fake audio-device acceptance."""
from dataclasses import replace
import json
from pathlib import Path
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import PropertyMock, patch
from tempfile import TemporaryDirectory

from carr_library.progress import (ProgressHub, ProgressPreferences, decode_preferences,
    encode_preferences, finish_result, load_preferences)
from carr_library.progress_audio import (LocalNotificationOutput, NotificationWorker,
                                        voice_fingerprint)
from carr_library.ui.operation_progress import OperationProgress


class Control:
    def __init__(self):
        self.value, self.label, self.name, self.pulses = 0, '', '', 0
    def SetName(self, value):
        self.name = value
    def SetRange(self, value):
        self.range = value
    def SetValue(self, value):
        self.value = value
    def SetLabel(self, value):
        self.label = value
    def Pulse(self):
        self.pulses += 1


class Notifications:
    def __init__(self):
        self.preferences, self.events = ProgressPreferences(), ()
        self.quiescent, self.error, self.closed = True, '', False
        self.configured, self.clears, self.registry = [], 0, None
    def configure(self, value):
        self.preferences = value
        self.configured.append(value)
    def clear(self):
        self.events = ()
        self.clears += 1
    def set_registry(self, value):
        self.registry = value
    def environment(self, **values):
        self.environment_values = values
    def offer(self, events):
        self.events = events
    def close(self):
        self.closed = True


class Later:
    def __init__(self, action):
        self.action, self.stopped = action, False
    def Stop(self):
        self.stopped = True
    def run(self):
        if not self.stopped:
            self.stopped = True
            self.action()


class NativeBoundary:
    """Only a deterministic event queue; native wx acceptance is separate."""
    def __init__(self):
        self.active, self.later, self.posted = None, [], []
    def GetActiveWindow(self):
        return self.active
    def CallLater(self, delay, action):
        value = Later(action)
        self.later.append(value)
        return value
    def CallAfter(self, action):
        self.posted.append(action)


class PresenterTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.frame = SimpleNamespace(library=SimpleNamespace(root=self.root), messages=[])
        self.frame.report = self.frame.messages.append
        self.wx, self.gauge, self.label = NativeBoundary(), Control(), Control()
        self.wx.active = self.frame
        self.audio = Notifications()
        self.now = [0.]
        self.presenter = OperationProgress(self.frame, self.gauge, self.label,
            wx_module=self.wx, notifications=self.audio, clock=lambda: self.now[0], start_timer=False)
        self.addCleanup(self.presenter.close)

    def test_changed_library_migrates_canonical_settings_with_speech_explicitly_muted(self):
        root = self.root / 'canonical-library'
        path = root / 'state' / 'ui' / 'progress.json'
        path.parent.mkdir(parents=True)
        raw = (json.dumps({'schema': 1, 'preferences': {
            'mode': 'both', 'interval_seconds': 120, 'volume': .4,
            'quiet': False, 'background': True, 'mute_during_audio': True}}) + '\r\n').encode('utf-8')
        path.write_bytes(raw)
        self.frame.library = SimpleNamespace(root=root)
        self.presenter.change_root()
        prefs = self.presenter.preferences
        self.assertEqual((prefs.mode, prefs.interval_seconds, prefs.voice_id), ('beep_speech', 120, ''))
        self.assertTrue(prefs.muted)
        self.assertIsNone(self.audio.registry)
        self.assertIn('Speech stays muted', self.presenter.load_notice)
        self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(load_preferences(root), prefs)
        with self.assertRaisesRegex(ValueError, 'explicit local voice'):
            self.presenter.configure(replace(prefs, muted=False))

    def test_unknown_total_is_indeterminate_and_does_not_take_focus(self):
        self.presenter.start('Hashing source')
        self.presenter.tick()
        self.assertEqual(self.gauge.pulses, 1)
        self.assertIn('total unknown', self.label.label)
        self.assertIn('measured', self.gauge.name)
        self.assertEqual(self.frame.messages, [])
        self.presenter.read_status()
        self.assertIn('total unknown', self.frame.messages[-1])

    def test_audio_diagnostic_visible_and_keyboard_status_follow_current_locale(self):
        raw = 'Progress audio unavailable: The local audio device could not play a progress notification.'
        expected = 'Звукові повідомлення про перебіг недоступні: Локальний аудіопристрій не зміг відтворити повідомлення про перебіг.'
        self.audio.error = raw
        self.presenter.start('Import', total=4, unit='files')
        self.now[0] = 3
        self.presenter.update(2)
        for language, detail, elapsed in (('uk', expected, 'Минуло секунд: 3.'),
                                           ('en', raw, 'Elapsed 3 seconds.'),
                                           ('uk', expected, 'Минуло секунд: 3.')):
            with self.subTest(language=language):
                self.frame.ui_language = language
                self.presenter.tick()
                self.assertTrue(self.label.label.endswith(detail))
                self.assertEqual(self.gauge.value, 50)
                self.presenter.read_status()
                self.assertTrue(self.frame.messages[-1].endswith(elapsed + ' ' + detail))
                self.assertEqual(self.frame.messages[-1].count(detail), 1)
        self.assertEqual(self.audio.error, raw)
        self.assertEqual(self.presenter.event.state, 'running')

    def test_known_gauge_never_reaches_100_before_actual_completion(self):
        event = self.presenter.start('Import', total=4, unit='files')
        self.presenter.update(2, token=event.token)
        self.presenter.tick()
        self.assertEqual(self.gauge.value, 50)
        self.assertIn('2 of 4 files', self.label.label)
        self.presenter.update(4, token=event.token)
        self.presenter.tick()
        self.assertEqual(self.gauge.value, 99)
        self.presenter.finish_result([{'state': 'complete'}] * 4, token=event.token)
        self.presenter.tick()
        self.assertEqual(self.gauge.value, 100)
        self.assertTrue(self.presenter.event.verified)

    def test_cancel_request_is_not_acknowledgement_or_hidden_failure(self):
        event = self.presenter.start('Write')
        self.presenter.request_cancel()
        self.assertEqual(self.presenter.event.state, 'running')
        self.presenter.finish_result([{'state': 'failed'}], cancelled=True, token=event.token)
        self.assertEqual(self.presenter.event.state, 'failed')
        self.assertNotEqual(self.presenter.event.percent, 100)

    def test_timeout_and_nested_unknown_states_require_review(self):
        for result, expected in (({'rows': [{'state': 'timed_out'}]}, 'failed'),
                                 ([{'results': [{'status': 'new-unknown'}]}], 'paused'),
                                 ([{'state': 'cancelled'}], 'cancelled')):
            with self.subTest(expected=expected):
                event = self.presenter.start('Import')
                self.presenter.finish_result(result, token=event.token)
                self.assertEqual(self.presenter.event.state, expected)

    def test_late_cancel_does_not_erase_a_committed_typed_result(self):
        event = self.presenter.start('Export')
        self.presenter.finish_result({'status': 'complete'}, cancelled=True, token=event.token)
        self.assertEqual(self.presenter.event.percent, 100)

    def test_old_operation_callbacks_and_notices_cannot_change_new_work(self):
        old = self.presenter.start('Old')
        self.presenter.succeed(token=old.token)
        new = self.presenter.start('Current', total=3)
        self.assertIsNone(self.presenter.update(99, token=old.token))
        self.assertIsNone(self.presenter.fail('late failure', token=old.token))
        self.presenter.tick()
        self.assertEqual(self.presenter.event.token, new.token)
        self.assertEqual([event.token for event in self.audio.events], [new.token])

    def test_worker_binding_updates_the_existing_hub(self):
        event = self.presenter.start('Read')
        from carr_library.progress import report_progress
        with self.presenter.bind(event.token):
            report_progress(completed=2, total=5, phase='Reading verified units')
        self.presenter.tick()
        self.assertEqual(self.gauge.value, 40)
        self.assertEqual(len(self.presenter.hub.snapshot()), 1)

    def test_library_change_discards_voices_old_callbacks_and_final_notices(self):
        event = self.presenter.start('Old')
        self.audio.registry = object()
        newroot = self.root / 'another'
        newroot.mkdir()
        self.frame.library = SimpleNamespace(root=newroot)
        self.assertIsNone(self.presenter.update(1, token=event.token))
        self.presenter.tick()
        self.assertIsNone(self.presenter.event)
        self.assertIsNone(self.audio.registry)
        self.assertEqual(self.audio.events, ())
        self.assertEqual(self.gauge.value, 0)

    def test_legacy_preferences_decode_and_selected_voice_roundtrip(self):
        raw = json.loads(encode_preferences(ProgressPreferences()))
        raw['version'] = 1
        for name in ('voice_id', 'voice_language', 'voice_fingerprint'):
            del raw['preferences'][name]
        self.assertEqual(decode_preferences(json.dumps(raw).encode()).mode, 'off')
        selected = ProgressPreferences(mode='speech', quiet=True, voice_id='local:chosen',
            voice_language='uk', voice_fingerprint='a' * 64)
        self.presenter.configure(selected)
        self.assertEqual(load_preferences(self.root), selected)
        with self.assertRaisesRegex(ValueError, 'explicit local voice'):
            self.presenter.configure(ProgressPreferences(mode='speech'))

    def test_session_quiet_does_not_change_saved_choice(self):
        selected = ProgressPreferences(mode='beep')
        self.presenter.configure(selected)
        self.presenter.set_session_quiet(True)
        self.assertTrue(self.audio.preferences.quiet)
        self.assertEqual(load_preferences(self.root), selected)
        self.presenter.set_session_quiet(False)
        self.assertFalse(self.audio.preferences.quiet)

    def test_content_waits_for_our_actual_output_release(self):
        self.presenter.configure(ProgressPreferences(mode='beep', suppress_during_media=False))
        self.audio.quiescent = False
        calls = []
        request = self.presenter.media_action(lambda: calls.append('started'))
        self.assertTrue(self.audio.preferences.quiet)
        self.assertEqual(calls, [])
        self.assertFalse(request.closed)
        self.audio.quiescent = True
        self.wx.later.pop(0).run()
        self.assertEqual(calls, ['started'])
        self.assertTrue(request.closed)
        self.assertFalse(self.audio.preferences.quiet)

    def test_failed_release_and_stale_library_never_start_content(self):
        self.audio.quiescent = False
        calls, failures = [], []
        self.presenter.media_action(lambda: calls.append('started'), failed=failures.append, timeout=2)
        self.now[0] = 3
        self.wx.later.pop(0).run()
        self.assertEqual(calls, [])
        self.assertEqual(len(failures), 1)
        self.presenter.media_action(lambda: calls.append('stale'))
        self.frame.library = SimpleNamespace(root=self.root / 'other')
        self.audio.quiescent = True
        self.wx.later.pop(0).run()
        self.assertEqual(calls, [])

    def test_cancelled_or_closed_content_request_ignores_late_native_timer(self):
        self.audio.quiescent = False
        calls = []
        request = self.presenter.media_action(lambda: calls.append('started'))
        timer = self.wx.later[-1]
        request.close()
        self.audio.quiescent = True
        timer.action()
        self.assertEqual(calls, [])
        self.presenter.start('Closing')
        self.presenter.close()
        self.presenter.tick()
        self.assertTrue(self.audio.closed)

    def _deferred_fault(self, fault):
        self.audio.quiescent = False
        played, failures, releases = [], [], []
        error = RuntimeError('Synthetic native lifetime error')
        request = self.presenter.media_action(lambda: played.append(True),
            failed=failures.append, on_close=lambda: releases.append(True))
        timer = self.wx.later[-1]
        if fault == 'alive':
            injected = patch.object(request, 'alive', side_effect=error)
        elif fault == 'ready':
            injected = patch.object(type(request.hold), 'ready', new_callable=PropertyMock,
                                    side_effect=error)
        elif fault == 'clock':
            injected = patch.object(self.presenter, 'clock', side_effect=error)
        else:
            injected = patch.object(self.wx, 'CallLater', side_effect=error)
        with injected:
            timer.run()
        self.assertTrue(request.closed)
        self.assertIsNone(request.timer)
        self.assertFalse(self.presenter._requests)
        self.assertFalse(self.presenter._holds)
        self.assertFalse(self.audio.preferences.quiet)
        self.assertEqual(failures, [error])
        self.assertEqual(releases, [True])
        self.assertEqual(played, [])
        timer.action()
        self.assertEqual(failures, [error])
        self.assertEqual(releases, [True])
        hold = self.presenter.hold_audio(recording=True)
        hold.close()
        self.audio.quiescent = True
        self.presenter.media_action(lambda: played.append(True))
        self.assertEqual(played, [True])

    def test_deferred_destroyed_owner_releases_media_admission(self):
        self._deferred_fault('alive')

    def test_deferred_device_status_error_releases_media_admission(self):
        self._deferred_fault('ready')

    def test_deferred_clock_error_releases_media_admission(self):
        self._deferred_fault('clock')

    def test_deferred_timer_rejection_releases_media_admission(self):
        self._deferred_fault('schedule')

    def test_deferred_report_failure_does_not_retain_admission(self):
        self.audio.quiescent = False
        errors, releases = [], []
        error = RuntimeError('Destroyed owner')
        def failed(exc):
            errors.append(exc)
            raise ValueError('Reporting failed')
        request = self.presenter.media_action(lambda: self.fail('unexpected playback'),
            failed=failed, on_close=lambda: releases.append(True))
        timer = self.wx.later[-1]
        with patch.object(request, 'alive', side_effect=error):
            with self.assertRaisesRegex(ValueError, 'Reporting failed'):
                timer.run()
        self.assertTrue(request.closed)
        self.assertFalse(self.presenter._requests)
        self.assertFalse(self.presenter._holds)
        self.assertEqual(errors, [error])
        self.assertEqual(releases, [True])

    def test_deferred_action_failure_reported_only_once(self):
        self.audio.quiescent = False
        errors, releases = [], []
        error = RuntimeError('Playback failed')
        def action():
            raise error
        def failed(exc):
            errors.append(exc)
            raise ValueError('Reporting failed')
        request = self.presenter.media_action(action, failed=failed,
            on_close=lambda: releases.append(True))
        self.audio.quiescent = True
        with self.assertRaisesRegex(ValueError, 'Reporting failed'):
            self.wx.later[-1].run()
        self.assertTrue(request.closed)
        self.assertFalse(self.presenter._requests)
        self.assertFalse(self.presenter._holds)
        self.assertEqual(errors, [error])
        self.assertEqual(releases, [True])

    def test_observed_player_state_suppresses_media_and_paused_is_not_playing(self):
        class Player:
            state = 'playing'
        player = Player()
        remove = self.presenter.register_player(player)
        self.assertTrue(self.audio.environment_values['media_active'])
        player.state = 'paused'
        self.presenter.tick()
        self.assertFalse(self.audio.environment_values['media_active'])
        player.state = 'starting'
        self.presenter.tick()
        self.assertTrue(self.audio.environment_values['media_active'])
        remove()
        self.assertFalse(self.audio.environment_values['media_active'])


    def test_recording_hold_requires_known_stopped_content_and_quiet_notifications(self):
        class Player:
            state = 'playing'
        player = Player()
        remove = self.presenter.register_player(player)
        hold = self.presenter.hold_audio(recording=True)
        self.assertFalse(hold.ready)
        player.state = 'paused'
        self.assertFalse(hold.ready)
        player.state = 'stopped'
        self.audio.quiescent = False
        self.assertFalse(hold.ready)
        self.audio.quiescent = True
        self.assertTrue(hold.ready)
        self.assertTrue(self.audio.preferences.quiet)
        hold.close()
        remove()
        self.assertFalse(self.presenter._recording_holds)

    def test_unknown_content_status_never_grants_microphone_admission(self):
        class Player:
            @property
            def state(self):
                raise OSError('Native output status is unknown')
        player = Player()
        self.presenter.register_player(player)
        hold = self.presenter.hold_audio(recording=True)
        try:
            self.assertFalse(hold.ready)
        finally:
            hold.close()

    def test_recording_hold_blocks_new_playback_and_other_recording_holds(self):
        hold = self.presenter.hold_audio(recording=True)
        starts, errors = [], []
        self.assertIsNone(self.presenter.media_action(lambda: starts.append(True), failed=errors.append))
        self.assertEqual(starts, [])
        self.assertEqual(len(errors), 1)
        with self.assertRaisesRegex(RuntimeError, 'Another recording'):
            self.presenter.hold_audio(recording=True)
        hold.close()
        self.presenter.media_action(lambda: starts.append(True), failed=errors.append)
        self.assertEqual(starts, [True])

    def test_default_media_refusal_reports_in_current_locale_without_starting_content(self):
        starts = []
        for language, expected in (
            ('uk', 'Зупиніть запис із мікрофона та підтвердьте звільнення ресурсів перед початком відтворення.'),
            ('en', 'Stop the microphone recording and confirm cleanup before starting playback.'),
        ):
            self.frame.ui_language = language
            hold = self.presenter.hold_audio(recording=True)
            try:
                self.assertIsNone(self.presenter.media_action(lambda: starts.append(True)))
                self.assertEqual(self.frame.messages[-1], expected)
                self.assertFalse(starts)
            finally:
                hold.close()
        self.assertFalse(self.presenter._holds)
        self.assertFalse(self.presenter._requests)

    def test_default_media_timeout_reports_current_locale_and_releases_request(self):
        starts = []
        self.audio.quiescent = False
        for language, expected in (
            ('uk', 'Звукові повідомлення про перебіг не звільнили пристрій. Відтворення не розпочато.'),
            ('en', 'Progress audio has not released its device. Playback was not started.'),
        ):
            self.frame.ui_language = language
            request = self.presenter.media_action(lambda: starts.append(True), timeout=1)
            self.now[0] += 2
            self.wx.later[-1].run()
            self.assertTrue(request.closed)
            self.assertEqual(self.frame.messages[-1], expected)
            self.assertFalse(self.presenter._holds)
            self.assertFalse(self.presenter._requests)
        self.assertFalse(starts)

    def test_capture_cannot_overtake_an_existing_queued_content_handoff(self):
        self.audio.quiescent = False
        request = self.presenter.media_action(lambda: None)
        with self.assertRaisesRegex(RuntimeError, 'playback handoff'):
            self.presenter.hold_audio(recording=True)
        self.assertFalse(self.presenter._recording_holds)
        request.close()

    def test_native_cleanup_thread_keeps_quiet_until_main_loop_observes_release(self):
        hold = self.presenter.hold_audio(recording=True)
        thread = threading.Thread(target=hold.close)
        thread.start()
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertTrue(self.presenter._recording_holds)
        self.assertTrue(self.audio.preferences.quiet)
        self.assertEqual(len(self.wx.posted), 1)
        self.wx.posted.pop(0)()
        self.assertFalse(self.presenter._recording_holds)
        self.assertFalse(self.presenter._holds)

    def test_failed_quiet_admission_does_not_leave_an_unreachable_recording_token(self):
        with patch.object(self.audio, 'configure', side_effect=RuntimeError('Rejected notification change')):
            with self.assertRaisesRegex(RuntimeError, 'Rejected notification'):
                self.presenter.hold_audio(recording=True)
        self.assertFalse(self.presenter._recording_holds)
        self.assertFalse(self.presenter._holds)


class VoiceBindingTests(unittest.TestCase):
    def registry(self, identity='model-a'):
        voice = SimpleNamespace(id='local:chosen', name='Chosen', available=True,
            languages=('uk-UA',), controls=('volume',), engine='test-local', revision='1')
        return SimpleNamespace(voices=lambda **kwargs: (voice,),
                               cache_identity=lambda *args, **kwargs: identity)

    def test_voice_runtime_and_language_are_bound(self):
        registry = self.registry()
        original = voice_fingerprint(registry, 'local:chosen', 'uk')
        self.assertEqual(len(original), 64)
        self.assertNotEqual(original, voice_fingerprint(self.registry('model-b'), 'local:chosen', 'uk'))
        with self.assertRaises(ValueError):
            voice_fingerprint(registry, 'other:voice', 'uk')
        with self.assertRaises(ValueError):
            voice_fingerprint(registry, 'local:chosen', 'en')

    def test_no_automatic_voice_fallback_or_runtime_launch_without_selection(self):
        calls = []
        output = LocalNotificationOutput(registry_factory=lambda: calls.append('discovery'))
        with self.assertRaisesRegex(RuntimeError, 'Choose a local progress voice'):
            output.speak('synthetic notice', volume=.1, cancelled=lambda: False)
        self.assertEqual(calls, [])

    def test_changed_runtime_cannot_synthesize_the_old_selection(self):
        registry = self.registry('changed')
        calls = []
        registry.synthesize = lambda *args, **kwargs: calls.append('synthesized')
        output = LocalNotificationOutput(registry_factory=lambda: registry)
        with self.assertRaisesRegex(RuntimeError, 'runtime changed'):
            output.speak('synthetic notice', volume=.1, cancelled=lambda: False,
                selection=('local:chosen', 'uk', 'f' * 64))
        self.assertEqual(calls, [])

    def test_expected_quiet_preemption_does_not_disable_the_selected_voice(self):
        entered, finished = threading.Event(), threading.Event()
        class Output:
            quiescent = True
            def speak(self, text, *, cancelled, **kwargs):
                entered.set()
                if not finished.wait(2):
                    raise AssertionError('The synthetic output was not released.')
                if cancelled():
                    raise InterruptedError('quiet acknowledged')
            def beep(self, *args, **kwargs):
                raise AssertionError('Speech mode did not request a beep.')
        worker = NotificationWorker(ProgressPreferences(mode='speech',
            voice_id='local:chosen', voice_language='uk', voice_fingerprint='a' * 64), output=Output())
        try:
            reporter = ProgressHub().start('Synthetic')
            worker.offer((reporter.event,))
            self.assertTrue(entered.wait(2))
            worker.configure(replace(worker._preferences, quiet=True))
            finished.set()
            worker._thread.join(.3)
            self.assertEqual(worker.error, '')
            self.assertEqual(worker._preferences.mode, 'speech')
            self.assertTrue(worker._preferences.quiet)
        finally:
            finished.set()
            worker.close()
            if worker._thread is not None:
                worker._thread.join(2)


def test_selected_voice_and_quiet_preferences_survive_complete_backup(tmp_path):
    from carr_library.application import LibraryApp
    from carr_library.library_backup import create_backup, restore_backup, verify_backup
    from carr_library.progress import save_preferences
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Synthetic voice preferences backup')
    selected = ProgressPreferences(mode='speech', quiet=True, voice_id='local:chosen',
        voice_language='sk', voice_fingerprint='b' * 64)
    save_preferences(app.root, selected)
    target = tmp_path / 'backup'
    digest = create_backup(app, target)
    verify_backup(target, digest)
    restored = restore_backup(target, tmp_path / 'restored', digest)
    assert load_preferences(restored) == selected


if __name__ == '__main__':
    unittest.main()


class PlayerRegistrationRollbackTests(unittest.TestCase):
    def test_registration_failure_rolls_back_only_new_weak_reference(self):
        import weakref

        class Player:
            pass

        for existing in (False, True):
            for error in (RuntimeError, KeyboardInterrupt):
                with self.subTest(existing=existing, error=error.__name__):
                    p = OperationProgress.__new__(OperationProgress)
                    old, candidate = Player(), Player()
                    p._players = {object(): weakref.ref(old)} if existing else {}
                    previous = p._players.copy()
                    failure = error('exact environment failure')
                    with patch.object(p, '_environment', side_effect=failure):
                        with self.assertRaises(error) as raised:
                            p.register_player(candidate)
                    self.assertIs(raised.exception, failure)
                    self.assertEqual(p._players, previous)
                    with patch.object(p, '_environment'):
                        remove = p.register_player(candidate)
                        self.assertEqual(sum(ref() is candidate for ref in p._players.values()), 1)
                        remove()
                    self.assertEqual(p._players, previous)


class ProgressShutdownTests(unittest.TestCase):
    def fixture(self):
        from unittest.mock import Mock
        p = OperationProgress.__new__(OperationProgress)
        p.closed = False
        a, b = Mock(), Mock()
        p._requests = {a, b}
        p.timer, p._voice_cancel, p.notifications, p._voice_executor = [Mock() for _ in range(4)]
        return p, a, b

    def assert_settled(self, p, a, b):
        self.assertTrue(p.closed)
        a.close.assert_called_once_with()
        b.close.assert_called_once_with()
        p.timer.Stop.assert_called_once_with()
        p._voice_cancel.set.assert_called_once_with()
        p.notifications.close.assert_called_once_with()
        p._voice_executor.shutdown.assert_called_once_with(wait=False, cancel_futures=True)
        p.close()
        a.close.assert_called_once_with()
        p.notifications.close.assert_called_once_with()

    def single(self, target, exc_type=RuntimeError):
        p, a, b = self.fixture()
        error = exc_type('Synthetic close error')
        {'request': a.close, 'timer': p.timer.Stop, 'cancel': p._voice_cancel.set,
         'notifications': p.notifications.close, 'executor': p._voice_executor.shutdown}[target].side_effect = error
        with self.assertRaises(exc_type) as caught:
            p.close()
        self.assertIs(caught.exception, error)
        self.assert_settled(p, a, b)

    def test_request(self): self.single('request')
    def test_timer(self): self.single('timer')
    def test_cancel(self): self.single('cancel')
    def test_notifications(self): self.single('notifications')
    def test_executor(self): self.single('executor')
    def test_interrupt(self): self.single('request', KeyboardInterrupt)

    def test_multiple(self):
        p, a, b = self.fixture()
        first, second = RuntimeError('timer'), OSError('notifications')
        p.timer.Stop.side_effect = first
        p.notifications.close.side_effect = second
        with self.assertRaises(BaseExceptionGroup) as caught:
            p.close()
        self.assertEqual(caught.exception.exceptions, (first, second))
        self.assert_settled(p, a, b)

    def test_normal(self):
        p, a, b = self.fixture()
        p.close()
        self.assert_settled(p, a, b)


class ReentrantMediaAdmissionTests(unittest.TestCase):
    def fixture(self):
        from unittest.mock import Mock
        p = OperationProgress.__new__(OperationProgress)
        p.clock, p.closed = lambda: 0, False
        p.library = object()
        p.frame = SimpleNamespace(library=p.library)
        p._requests, p._holds, p._recording_holds = set(), set(), set()
        p.wx = NativeBoundary()
        p.notifications = SimpleNamespace(quiescent=False)
        p._environment = Mock()
        self.p = p
        self.action, self.failure, self.release = Mock(), Mock(), Mock()
        self.alive = Mock(return_value=True)
        self.request = p.media_action(self.action, alive=self.alive, failed=self.failure,
                                      on_close=self.release)
        self.assertFalse(self.request.closed)
        self.timer = p.wx.later.pop(0)

    def assert_rejected(self):
        self.assertTrue(self.request.closed)
        self.assertFalse(self.p._requests)
        self.assertFalse(self.p._holds)
        self.action.assert_not_called()
        self.failure.assert_not_called()
        self.release.assert_called_once_with()
        self.assertEqual(self.p.wx.later, [])
        self.timer.action()
        self.release.assert_called_once_with()

    def test_alive_changes_root(self):
        self.fixture()
        def alive():
            self.p.frame.library = object()
            return True
        self.alive.side_effect = alive
        self.p.notifications.quiescent = True
        self.timer.run()
        self.assert_rejected()

    def test_alive_closes_request(self):
        self.fixture()
        def alive():
            self.request.close()
            return True
        self.alive.side_effect = alive
        self.timer.run()
        self.assert_rejected()

    def test_ready_closes_request(self):
        self.fixture()
        def ready():
            self.request.close()
            return True
        with patch.object(type(self.request.hold), 'ready', new_callable=PropertyMock,
                          side_effect=ready):
            self.timer.run()
        self.assert_rejected()

    def test_ready_changes_root(self):
        self.fixture()
        def ready():
            self.p.frame.library = object()
            return False
        with patch.object(type(self.request.hold), 'ready', new_callable=PropertyMock,
                          side_effect=ready):
            self.timer.run()
        self.assert_rejected()

    def test_ready_closes_presenter(self):
        self.fixture()
        def ready():
            self.p.closed = True
            return True
        with patch.object(type(self.request.hold), 'ready', new_callable=PropertyMock,
                          side_effect=ready):
            self.timer.run()
        self.assert_rejected()

    def test_normal(self):
        self.fixture()
        self.p.notifications.quiescent = True
        self.timer.run()
        self.action.assert_called_once_with()
        self.release.assert_called_once_with()
        self.failure.assert_not_called()
        self.assertTrue(self.request.closed)

    def test_ready_invalidates_only_owner(self):
        self.fixture()
        def ready():
            self.alive.return_value = False
            return True
        with patch.object(type(self.request.hold), 'ready', new_callable=PropertyMock,
                          side_effect=ready):
            self.timer.run()
        self.assert_rejected()

    def test_waiting_invalidates_only_owner(self):
        self.fixture()
        def ready():
            self.alive.return_value = False
            return False
        with patch.object(type(self.request.hold), 'ready', new_callable=PropertyMock,
                          side_effect=ready):
            self.timer.run()
        self.assert_rejected()
