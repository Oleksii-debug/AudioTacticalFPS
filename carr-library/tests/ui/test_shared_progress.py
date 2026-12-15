"""Shared event/state and notification tests; these are synthetic UI earcons.

No test below claims real speech, acoustic listening, native wx or NVDA.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError, replace
import io
import json
import math
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch
import wave

import pytest

from carr_library.progress import (FILENAME, MAX_BYTES, ProgressHub, ProgressPreferences,
    batch_progress, current_progress, decode_preferences, encode_preferences,
    finish_result, load_preferences, report_progress, save_preferences)
from carr_library.progress_audio import (NotificationSchedule, NotificationWorker,
    cue_wav, progress_frequency, speech_text)


def pcm(event, volume=.25):
    with wave.open(io.BytesIO(cue_wav(event, volume=volume)), 'rb') as source:
        assert source.getnchannels() == 1
        assert source.getsampwidth() == 2
        rate, frames = source.getframerate(), source.getnframes()
        return rate, struct.unpack('<' + str(frames) + 'h', source.readframes(frames))


def measured_frequency(samples, rate):
    # Independent waveform measurement: interpolate rising zero crossings,
    # rather than consulting the production note list or frequency helper.
    crossings = [i - samples[i] / (samples[i + 1] - samples[i])
                 for i in range(len(samples) - 1)
                 if samples[i] <= 0 < samples[i + 1]]
    if len(crossings) < 3:
        raise AssertionError('The emitted cue has too few waveform cycles.')
    return (len(crossings) - 1) * rate / (crossings[-1] - crossings[0])


class ProgressStateTests(unittest.TestCase):
    def test_measured_percent_and_verified_completion(self):
        reporter = ProgressHub().start('Import', total=4, unit='files')
        self.assertEqual(reporter.event.percent, 0)
        for completed, expected in ((1, 25), (2, 50), (3, 75), (4, 99)):
            reporter.update(completed=completed)
            self.assertEqual(reporter.event.percent, expected)
        with self.assertRaises(ValueError):
            reporter.complete()
        reporter.complete(verified=True)
        self.assertEqual(reporter.event.percent, 100)
        with self.assertRaises(ValueError):
            reporter.update(completed=3)
        with self.assertRaises(FrozenInstanceError):
            reporter.event.completed = 0

    def test_known_work_cannot_be_skipped_or_regress(self):
        reporter = ProgressHub().start('Render', total=5)
        reporter.update(completed=2)
        for values in ({'completed': 1}, {'completed': -1},
                       {'completed': True}, {'completed': 6}, {'total': 10}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                reporter.update(**values)
        with self.assertRaises(ValueError):
            reporter.complete(verified=True)
        self.assertEqual(reporter.event.completed, 2)

    def test_changed_total_explained_and_eta_reset(self):
        clock = [0.]
        reporter = ProgressHub(clock=lambda: clock[0]).start('Index', total=10)
        self.assertIsNone(reporter.event.eta_seconds)
        clock[0] = 4.
        reporter.update(completed=2)
        self.assertEqual(reporter.event.eta_seconds, 16.)
        reporter.update(total=20, total_changed_reason='Ten additional selected files.')
        self.assertIsNone(reporter.event.eta_seconds)
        self.assertIn('Total changed', reporter.event.text)
        reporter.update(total=None, total_changed_reason='The converter cannot report its remaining units.')
        self.assertIsNone(reporter.event.percent)
        self.assertIsNone(reporter.event.eta_seconds)

    def test_unknown_pause_resume_failure_cancel_never_100(self):
        for terminal in ('fail', 'cancel'):
            reporter = ProgressHub().start('Unknown render duration')
            self.assertIsNone(reporter.event.percent)
            reporter.update(phase='Verifying completed chunks')
            reporter.pause('Checkpoint saved')
            self.assertEqual(reporter.event.transition, 'pause')
            with self.assertRaises(ValueError):
                reporter.complete(verified=True)
            reporter.resume()
            self.assertEqual(reporter.event.transition, 'resume')
            getattr(reporter, terminal)('Stopped')
            self.assertNotEqual(reporter.event.percent, 100)

    def test_known_total_zero_requires_completion_assertion(self):
        reporter = ProgressHub().start('Empty search', total=0)
        self.assertEqual(reporter.event.percent, 0)
        reporter.complete(verified=True)
        self.assertEqual(reporter.event.percent, 100)

    def test_separate_concurrent_subtasks_and_context(self):
        hub = ProgressHub()
        overall = hub.start('Assistant', total=2)
        child = overall.child('Audio chapter', total=4)
        with overall.bind():
            self.assertIs(current_progress(), overall)
            with child.bind():
                report_progress(completed=3, phase='Mixing')
            report_progress(completed=1)
        self.assertIsNone(current_progress())
        self.assertEqual(overall.event.percent, 50)
        self.assertEqual(child.event.percent, 75)
        self.assertEqual(child.event.parent_id, overall.operation_id)
        self.assertIsNone(report_progress(completed=100))
        def another():
            self.assertIsNone(current_progress())
            reporter = hub.start('Backup', total=1)
            reporter.update(completed=1)
            reporter.complete(verified=True)
        with ThreadPoolExecutor(max_workers=1) as executor:
            executor.submit(another).result()
        self.assertEqual(len(hub.snapshot()), 3)

    def test_bounded_snapshot_does_not_drop_active_work(self):
        hub = ProgressHub(maximum=2)
        first, second = hub.start('One'), hub.start('Two')
        for i in range(1000):
            first.update(message=f'Checkpoint {i}')
        self.assertEqual(len(hub.snapshot()), 2)
        with self.assertRaises(ValueError):
            hub.start('Three')
        second.cancel()
        hub.start('Three')
        self.assertIn(first.operation_id, {item.operation_id for item in hub.snapshot()})

    def test_media_activity_is_nested_and_exception_safe(self):
        hub = ProgressHub()
        with hub.media_activity():
            with hub.media_activity():
                self.assertTrue(hub.media_active)
            self.assertTrue(hub.media_active)
        self.assertFalse(hub.media_active)
        with self.assertRaises(RuntimeError):
            with hub.media_activity():
                raise RuntimeError('device gone')
        self.assertFalse(hub.media_active)

    def test_import_review_failure_and_cancel_are_not_complete(self):
        for counts, expected in (({'complete': 1, 'quarantined': 1}, 'paused'),
                                 ({'complete': 1, 'failed': 1}, 'failed'),
                                 ({'complete': 1, 'queued': 1}, 'paused')):
            reporter = ProgressHub().start('Import')
            batch = {'total': 2, 'counts': counts}
            batch_progress(reporter, batch)
            finish_result(reporter, batch)
            self.assertEqual(reporter.event.state, expected)
            self.assertNotEqual(reporter.event.percent, 100)
        for result, expected in (({'state': 'cancelled'}, 'cancelled'),
                                 ({'status': 'attention'}, 'paused'),
                                 ({'status': 'future-unknown-state'}, 'paused')):
            reporter = ProgressHub().start('Operation')
            finish_result(reporter, result)
            self.assertEqual(reporter.event.state, expected)

    def test_committed_typed_result_survives_late_cancellation_request(self):
        reporter = ProgressHub().start('Save')
        finish_result(reporter, {'state': 'complete'}, cancelled=True)
        self.assertEqual(reporter.event.percent, 100)
        reporter = ProgressHub().start('Untyped operation')
        finish_result(reporter, None, cancelled=True)
        self.assertEqual(reporter.event.state, 'cancelled')


class PreferencesTests(unittest.TestCase):
    def test_defaults_roundtrip_and_strict_structure(self):
        default = ProgressPreferences()
        self.assertEqual(default.mode, 'off')
        self.assertFalse(default.background)
        self.assertTrue(default.suppress_during_media)
        self.assertEqual(decode_preferences(encode_preferences(default)), default)
        good = json.loads(encode_preferences(default))
        variants = []
        for key, value in [('mode', 'network'), ('volume', True), ('volume', float('nan')),
                           ('volume', -1), ('interval_seconds', 0), ('muted', 1)]:
            changed = json.loads(encode_preferences(default))
            changed['preferences'][key] = value
            variants.append(json.dumps(changed).encode())
        variants.extend((b'{}', b'\xff', b' ' * (MAX_BYTES + 1),
                         encode_preferences(default).replace(b'"version": 2', b'"version": 2, "version": 2')))
        for raw in variants:
            with self.subTest(raw=raw[:80]), self.assertRaises(ValueError):
                decode_preferences(raw)

    def test_atomic_settings_preserve_old_file_on_failed_replace(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            self.assertEqual(load_preferences(root).mode, 'off')
            selected = ProgressPreferences(mode='beep', interval_seconds=3, volume=.2)
            save_preferences(root, selected)
            previous = (root / FILENAME).read_bytes()
            self.assertEqual(load_preferences(root), selected)
            with patch('carr_library.progress.os.replace', side_effect=OSError('blocked')):
                with self.assertRaises(OSError):
                    save_preferences(root, ProgressPreferences(mode='speech'))
            self.assertEqual((root / FILENAME).read_bytes(), previous)
            self.assertFalse(tuple(root.glob('.progress-*.tmp')))

    def test_malformed_preferences_are_retained(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / FILENAME).write_bytes(b'not JSON')
            with self.assertRaises(ValueError):
                load_preferences(root)
            self.assertEqual((root / FILENAME).read_bytes(), b'not JSON')

    @unittest.skipUnless(hasattr(os, 'link'), 'Hard links unavailable.')
    def test_hardlinked_preferences_are_rejected(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            original = root / 'other.json'
            original.write_bytes(encode_preferences(ProgressPreferences()))
            try:
                os.link(original, root / FILENAME)
            except OSError:
                self.skipTest('This filesystem does not support hard links.')
            with self.assertRaises(ValueError):
                load_preferences(root)
            with self.assertRaises(ValueError):
                save_preferences(root, ProgressPreferences(mode='beep'))


class EarconTests(unittest.TestCase):
    def test_actual_wave_pitch_at_0_25_50_75_100(self):
        measured = []
        for percent in (0, 25, 50, 75, 100):
            reporter = ProgressHub().start('Synthetic fixture', total=100)
            reporter.update(completed=percent)
            if percent == 100:
                reporter.complete(verified=True)
            rate, samples = pcm(reporter.event)
            tone = samples[-round(rate * .12):] if percent == 100 else samples
            measured.append(measured_frequency(tone[round(rate * .006):-round(rate * .006)], rate))
            self.assertAlmostEqual(measured[-1], 220 * 4 ** (percent / 100), delta=1.)
            self.assertLessEqual(max(abs(value) for value in samples), 4000)
            self.assertEqual(samples[0], 0)
            self.assertEqual(samples[-1], 0)
            expected = .225 if percent == 100 else .09
            self.assertAlmostEqual(len(samples) / rate, expected, delta=3 / rate)
        self.assertEqual(measured, sorted(measured))

    def test_volume_scaling_silence_and_distinct_state_cues(self):
        hub = ProgressHub()
        event = hub.start('Unknown total').event
        rate, loud = pcm(event, .5)
        _, quiet = pcm(event, .25)
        self.assertAlmostEqual(sum(x*x for x in quiet) / sum(x*x for x in loud), .25, delta=.001)
        self.assertGreater(sum(value == 0 for value in quiet), round(rate * .08))
        self.assertTrue(all(value == 0 for value in pcm(event, 0)[1]))
        cues = {cue_wav(event)}
        for state in ('fail', 'cancel', 'pause'):
            reporter = hub.start('Unknown total')
            getattr(reporter, state)()
            cues.add(cue_wav(reporter.event))
        reporter = hub.start('Unknown total')
        reporter.pause()
        reporter.resume()
        cues.add(cue_wav(reporter.event))
        self.assertEqual(len(cues), 5)
        self.assertIn('Total unknown', speech_text(event))
        for value in (-1, 101, True, float('nan')):
            with self.assertRaises(ValueError):
                progress_frequency(value)

    def test_schedule_throttles_busy_concurrency_and_avoids_nested_duplicate(self):
        hub = ProgressHub()
        one = hub.start('One')
        child = one.child('Subtask', total=4)
        child.update(completed=1)
        two = hub.start('Two', total=4)
        schedule = NotificationSchedule()
        prefs = ProgressPreferences(mode='beep', interval_seconds=5)
        self.assertEqual(schedule.choose(hub.snapshot(), prefs, now=0).operation_id, one.operation_id)
        self.assertIsNone(schedule.choose(hub.snapshot(), prefs, now=4.99))
        self.assertEqual(schedule.choose(hub.snapshot(), prefs, now=5).operation_id, two.operation_id)
        self.assertEqual(schedule.choose(hub.snapshot(), prefs, now=10).operation_id, one.operation_id)
        one.fail()
        self.assertEqual(schedule.choose(hub.snapshot(), prefs, now=10.25).state, 'failed')
        self.assertIsNone(schedule.choose(hub.snapshot(), prefs, now=10.5))

    def test_off_mute_quiet_background_media_suppress_and_do_not_replay_completion(self):
        reporter = ProgressHub().start('Job')
        event = reporter.event
        prefs = ProgressPreferences(mode='beep')
        for preferences, environment in (
                (ProgressPreferences(), {}),
                (replace(prefs, muted=True), {}),
                (replace(prefs, quiet=True), {}),
                (prefs, {'foreground': False}),
                (prefs, {'media_active': True})):
            self.assertIsNone(NotificationSchedule().choose((event,), preferences, now=0, **environment))
        self.assertIsNotNone(NotificationSchedule().choose((event,), replace(prefs, background=True),
                                                           now=0, foreground=False))
        reporter.complete(verified=True)
        schedule = NotificationSchedule()
        self.assertIsNone(schedule.choose((reporter.event,), prefs, now=0, media_active=True))
        self.assertIsNone(schedule.choose((reporter.event,), prefs, now=10))

    def test_worker_is_lazy_nonblocking_and_cancels_own_output(self):
        entered, stopped = threading.Event(), threading.Event()
        thread_ids = []
        class Output:
            def beep(self, raw, *, cancelled):
                thread_ids.append(threading.get_ident())
                entered.set()
                deadline = time.monotonic() + 4
                while not cancelled() and time.monotonic() < deadline:
                    stopped.wait(.01)
                stopped.set()
            def speak(self, *args, **kwargs):
                raise AssertionError('Speech was not selected.')
        hub = ProgressHub()
        reporter = hub.start('Job', total=1000)
        worker = NotificationWorker(output=Output())
        try:
            worker.offer(hub.snapshot())
            self.assertIsNone(worker._thread)
            worker.configure(ProgressPreferences(mode='beep'))
            worker.offer(hub.snapshot())
            self.assertTrue(entered.wait(3))
            self.assertNotEqual(thread_ids[0], threading.get_ident())
            for completed in range(100):
                reporter.update(completed=completed)
                worker.offer(hub.snapshot())
            self.assertFalse(stopped.is_set(), 'Offering updates must not wait for audio output.')
            self.assertEqual(len(worker._events), 1)
            worker.environment(foreground=True, media_active=True)
            self.assertTrue(stopped.wait(3), 'Media activity must cancel notification playback.')
        finally:
            worker.close()
        if worker._thread is not None:
            worker._thread.join(3)
            self.assertFalse(worker._thread.is_alive())


class NotificationSettlementTests(unittest.TestCase):
    def test_new_settings_win_after_old_failure(self):
        failing, checked, attempting, configured = [threading.Event() for _ in range(4)]

        class Output:
            quiescent = True

            def beep(self, *args, **kwargs):
                failing.set()
                raise OSError('old output failure')

        worker = NotificationWorker(ProgressPreferences(mode='beep'), output=Output())
        original = worker._cancelled

        def race(revision, event):
            answer = original(revision, event)
            if failing.is_set() and not answer:
                checked.set()
                if not attempting.wait(3):
                    raise AssertionError('configure not attempted')
                # Old code releases the condition between the cancellation
                # observation and its write; the corrected code holds it.
                configured.wait(.5)
            return answer

        worker._cancelled = race
        selected = ProgressPreferences(mode='beep', quiet=True)

        def reconfigure():
            attempting.set()
            worker.configure(selected)
            configured.set()

        config = threading.Thread(target=reconfigure, daemon=True)
        try:
            worker.offer((ProgressHub().start('Synthetic notification').event,))
            self.assertTrue(checked.wait(3))
            config.start()
            self.assertTrue(configured.wait(3))
            with worker._condition:
                self.assertTrue(worker._condition.wait_for(
                    lambda: not worker._active_output, timeout=3))
            self.assertEqual(worker._preferences, selected)
            self.assertEqual(worker.error, '')
        finally:
            attempting.set()
            worker.close()
            if worker._thread is not None:
                worker._thread.join(3)
            if config.ident is not None:
                config.join(3)

    def test_current_failure_disables(self):
        class Output:
            quiescent = True

            def beep(self, *args, **kwargs):
                raise OSError('current output failure')

        worker = NotificationWorker(ProgressPreferences(mode='beep'), output=Output())
        try:
            worker.offer((ProgressHub().start('Synthetic notification').event,))
            with worker._condition:
                self.assertTrue(worker._condition.wait_for(
                    lambda: bool(worker.error), timeout=3))
            self.assertEqual(worker._preferences.mode, 'off')
            self.assertIn('current output failure', worker.error)
        finally:
            worker.close()
            if worker._thread is not None:
                worker._thread.join(3)

    def test_failed_close_prevents_second_device(self):
        from carr_library.progress_audio import LocalNotificationOutput

        calls = []

        class Player:
            state = 'stopped'

            def play(self, path):
                calls.append('play')

            def close(self):
                calls.append('close')
                raise OSError('device still open')

        def factory():
            calls.append('factory')
            return Player()

        output = LocalNotificationOutput(player_factory=factory)
        try:
            with self.assertRaisesRegex(OSError, 'device still open'):
                output.beep(b'cue', cancelled=lambda: False)
            self.assertFalse(output.quiescent)
            with self.assertRaisesRegex(RuntimeError, 'has not released'):
                output.beep(b'cue', cancelled=lambda: False)
            self.assertEqual(calls, ['factory', 'play', 'close'])
        finally:
            for item in output._retained:
                if isinstance(item, TemporaryDirectory):
                    item.cleanup()

    def test_cancel_before_play_failed_close_is_retained(self):
        from carr_library.progress_audio import LocalNotificationOutput

        calls = []
        stopped = False

        class Player:
            def play(self, path):
                calls.append('play')

            def close(self):
                calls.append('close')
                raise OSError('close failed')

        def factory():
            nonlocal stopped
            stopped = True
            calls.append('factory')
            return Player()

        output = LocalNotificationOutput(player_factory=factory)
        try:
            with self.assertRaisesRegex(OSError, 'close failed'):
                output.beep(b'cue', cancelled=lambda: stopped)
            self.assertEqual(calls, ['factory', 'close'])
            self.assertFalse(output.quiescent)
            self.assertEqual(sum(isinstance(x, Player) for x in output._retained), 1)
        finally:
            for item in output._retained:
                if isinstance(item, TemporaryDirectory):
                    item.cleanup()

    def test_successful_close_allows_next_device(self):
        from carr_library.progress_audio import LocalNotificationOutput

        calls = []

        class Player:
            state = 'stopped'

            def play(self, path):
                calls.append('play')

            def close(self):
                calls.append('close')

        output = LocalNotificationOutput(player_factory=Player)
        for _ in range(2):
            output.beep(b'cue', cancelled=lambda: False)
            self.assertTrue(output.quiescent)
        self.assertEqual(calls, ['play', 'close'] * 2)


if __name__ == '__main__':
    unittest.main()


@pytest.mark.parametrize('suppressed', [
    {'quiet': True}, {'muted': True}, {'mode': 'off'}, {'volume': 0},
], ids=['quiet', 'mute', 'off', 'zero-volume'])
@pytest.mark.parametrize('boundary', ['complete', 'fail', 'cancel', 'pause'])
def test_notification_configure_suppresses_retained_boundary_before_worker_wakes(suppressed, boundary):
    hub = ProgressHub()
    retained = hub.start('Retained operation')
    if boundary == 'complete':
        retained.complete(verified=True)
    else:
        getattr(retained, boundary)()
    live = hub.start('Current operation', total=10)
    active = ProgressPreferences(mode='beep')
    expected = cue_wav(live.event, volume=active.volume)
    assert expected != cue_wav(retained.event, volume=active.volume)
    received, emitted = [], threading.Event()

    class Output:
        def beep(self, raw, *, cancelled):
            received.append(raw)
            emitted.set()

    worker = NotificationWorker(active, output=Output(), clock=lambda: 100)
    try:
        # Hold the actual condition until the complete UI settings round trip.
        # The worker cannot observe the intermediate suppressed preference.
        with worker._condition:
            worker.offer(hub.snapshot())
            worker.configure(replace(active, **suppressed))
            worker.configure(active)
        assert emitted.wait(3), 'The current operation must still notify.'
        assert received == [expected]
        assert worker.error == ''
    finally:
        worker.close()
        if worker._thread is not None:
            worker._thread.join(3)
            assert not worker._thread.is_alive()

@pytest.mark.parametrize('suppressed', [
    {'quiet': True}, {'muted': True}, {'mode': 'off'}, {'volume': 0},
], ids=['quiet', 'mute', 'off', 'zero-volume'])
def test_notification_configure_suppresses_retained_resume_before_worker_wakes(suppressed):
    hub = ProgressHub()
    retained = hub.start('Retained operation')
    retained.pause()
    retained.resume()
    live = hub.start('Current operation', total=10)
    active = ProgressPreferences(mode='beep')
    expected = cue_wav(live.event, volume=active.volume)
    assert expected != cue_wav(retained.event, volume=active.volume)
    received, emitted = [], threading.Event()

    class Output:
        def beep(self, raw, *, cancelled):
            received.append(raw)
            emitted.set()

    worker = NotificationWorker(active, output=Output(), clock=lambda: 100)
    try:
        # Keep the real worker behind its condition until settings are restored.
        # The retained Resume event must be consumed; current work still notifies.
        with worker._condition:
            worker.offer(hub.snapshot())
            worker.configure(replace(active, **suppressed))
            worker.configure(active)
        assert emitted.wait(3), 'The current operation must still notify.'
        assert received == [expected]
        assert worker.error == ''
    finally:
        worker.close()
        if worker._thread is not None:
            worker._thread.join(3)
            assert not worker._thread.is_alive()

@pytest.mark.parametrize('suppressed', [
    {'quiet': True}, {'muted': True}, {'mode': 'off'}, {'volume': 0},
], ids=['quiet', 'mute', 'off', 'zero-volume'])
def test_notification_configure_does_not_replay_retained_resume_after_throttle_window(suppressed):
    hub = ProgressHub()
    retained = hub.start('Retained operation')
    retained.pause()
    retained.resume()
    live = hub.start('Current operation', total=10)
    active = ProgressPreferences(mode='beep')
    expected = cue_wav(live.event, volume=active.volume)
    received, emitted = [], threading.Event()
    ticks = iter((100.0, 100.0, 100.3))

    def clock():
        return next(ticks, 100.6)

    class Output:
        def beep(self, raw, *, cancelled):
            received.append(raw)
            emitted.set()

    worker = NotificationWorker(active, output=Output(), clock=clock)
    try:
        # First clock value belongs to the suppressed configure operation.
        # The first worker tick is still within the 250ms transition throttle;
        # the next tick crosses it and must not replay the retained Resume cue.
        with worker._condition:
            worker.offer(hub.snapshot())
            worker.configure(replace(active, **suppressed))
            worker.configure(active)
        assert emitted.wait(3), 'The current operation must still notify.'
        time.sleep(.35)
        assert received == [expected]
        assert worker.error == ''
    finally:
        worker.close()
        if worker._thread is not None:
            worker._thread.join(3)
            assert not worker._thread.is_alive()

@pytest.mark.parametrize('signal', [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_process_control_from_native_player_close_retains_handle_and_tempdir(signal):
    from tempfile import TemporaryDirectory
    from carr_library.progress_audio import LocalNotificationOutput

    calls = []

    class Player:
        state = 'stopped'

        def play(self, path):
            calls.append('play')

        def close(self):
            calls.append('close')
            raise signal('native close interrupted')

    def factory():
        calls.append('factory')
        return Player()

    output = LocalNotificationOutput(player_factory=factory)
    try:
        with pytest.raises(signal, match='native close interrupted'):
            output.beep(b'cue', cancelled=lambda: False)

        assert calls == ['factory', 'play', 'close']
        assert not output.quiescent
        retained_players = [item for item in output._retained if isinstance(item, Player)]
        retained_directories = [item for item in output._retained if isinstance(item, TemporaryDirectory)]
        assert len(retained_players) == 1
        assert len(retained_directories) == 1

        # A process-control close failure must not permit a second native device.
        with pytest.raises(RuntimeError, match='has not released'):
            output.beep(b'cue', cancelled=lambda: False)
        assert calls == ['factory', 'play', 'close']
    finally:
        for item in output._retained:
            if isinstance(item, TemporaryDirectory):
                item.cleanup()

@pytest.mark.parametrize('primary_fails', [False, True], ids=['cleanup-only', 'primary-playback-error'])
def test_temporary_directory_cleanup_failure_is_retained_and_retried(
        tmp_path, monkeypatch, primary_fails):
    import shutil
    from pathlib import Path
    from carr_library import progress_audio

    cleanup_error = OSError('Synthetic temporary notification cleanup failure')
    primary = OSError('Synthetic notification playback failure')
    created = []
    plays = []

    class Directory:
        def __init__(self):
            self.name = str(tmp_path / f'notification-{len(created)}')
            Path(self.name).mkdir()
            self.cleanup_attempts = 0
            self.fail_first_cleanup = not created

        def cleanup(self):
            self.cleanup_attempts += 1
            if self.fail_first_cleanup and self.cleanup_attempts == 1:
                raise cleanup_error
            shutil.rmtree(self.name)

    def make_directory(**kwargs):
        directory = Directory()
        created.append(directory)
        return directory

    class Player:
        state = 'stopped'

        def play(self, path):
            plays.append(Path(path).read_bytes())
            if primary_fails and len(plays) == 1:
                raise primary

        def close(self):
            pass

    monkeypatch.setattr(progress_audio, 'TemporaryDirectory', make_directory)
    output = progress_audio.LocalNotificationOutput(player_factory=Player)
    try:
        with pytest.raises(OSError) as caught:
            output.beep(b'first cue', cancelled=lambda: False)

        if primary_fails:
            assert caught.value is primary
            assert any(
                'Temporary notification directory cleanup also failed: OSError' in note
                for note in primary.__notes__
            )
        else:
            assert caught.value is cleanup_error

        assert len(created) == 1
        assert created[0].cleanup_attempts == 1
        assert Path(created[0].name).is_dir()
        assert output._retained == [created[0]]
        assert output._retained_directories == [created[0]]
        assert output.quiescent  # The device closed; only filesystem cleanup is pending.

        # A later output retries the failed cleanup before opening another player.
        output.beep(b'retry cue', cancelled=lambda: False)
        assert created[0].cleanup_attempts == 2
        assert not Path(created[0].name).exists()
        assert len(created) == 2 and not Path(created[1].name).exists()
        assert plays == [b'first cue', b'retry cue']
        assert output._retained == []
        assert output._retained_directories == []
        assert output.quiescent
    finally:
        for directory in created:
            if Path(directory.name).exists():
                shutil.rmtree(directory.name)


@pytest.mark.parametrize('signal', [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_temporary_directory_cleanup_process_control_is_retained_and_propagated(
        tmp_path, monkeypatch, signal):
    import shutil
    from pathlib import Path
    from carr_library import progress_audio

    interrupted = signal('Temporary notification cleanup interrupted')
    created = []

    class Directory:
        def __init__(self):
            self.name = str(tmp_path / f'notification-process-control-{len(created)}')
            Path(self.name).mkdir()
            self.cleanup_attempts = 0
            self.fail_first_cleanup = not created

        def cleanup(self):
            self.cleanup_attempts += 1
            if self.fail_first_cleanup and self.cleanup_attempts == 1:
                raise interrupted
            shutil.rmtree(self.name)

    def make_directory(**kwargs):
        value = Directory()
        created.append(value)
        return value

    monkeypatch.setattr(progress_audio, 'TemporaryDirectory', make_directory)

    plays = []

    class Player:
        state = 'stopped'

        def play(self, path):
            plays.append(Path(path).read_bytes())

        def close(self):
            pass

    output = progress_audio.LocalNotificationOutput(player_factory=Player)
    try:
        with pytest.raises(signal) as caught:
            output.beep(b'cue', cancelled=lambda: False)
        assert caught.value is interrupted
        assert len(created) == 1
        assert created[0].cleanup_attempts == 1
        assert Path(created[0].name).is_dir()
        assert output._retained == [created[0]]
        assert output._retained_directories == [created[0]]
        assert output.quiescent

        output.beep(b'retry', cancelled=lambda: False)
        assert created[0].cleanup_attempts == 2
        assert not Path(created[0].name).exists()
        assert len(created) == 2 and not Path(created[1].name).exists()
        assert plays == [b'cue', b'retry']
        assert output._retained == []
        assert output._retained_directories == []
        assert output.quiescent
    finally:
        for item in created:
            if Path(item.name).exists():
                shutil.rmtree(item.name)

@pytest.mark.parametrize('signal', [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_worker_restarts_after_process_control_terminates_notification_output(
        monkeypatch, signal):
    from carr_library.progress_audio import NotificationWorker

    hub = ProgressHub()
    first = hub.start('First notification')
    failed, reported, recovered = threading.Event(), threading.Event(), threading.Event()
    calls, thread_errors = [], []
    interrupted = signal('Synthetic process-control from notification output')

    def thread_exception(args):
        thread_errors.append(args.exc_value)
        reported.set()

    monkeypatch.setattr(threading, 'excepthook', thread_exception)

    class Output:
        quiescent = True

        def beep(self, raw, *, cancelled):
            calls.append(threading.get_ident())
            if len(calls) == 1:
                failed.set()
                raise interrupted
            recovered.set()

        def speak(self, *args, **kwargs):
            raise AssertionError('Speech was not selected.')

    worker = NotificationWorker(ProgressPreferences(mode='beep'), output=Output())
    try:
        worker.offer(hub.snapshot())
        assert failed.wait(3)
        assert reported.wait(3)
        with worker._condition:
            assert worker._condition.wait_for(lambda: worker._thread is None, timeout=3)
            assert not worker._active_output
            assert not worker._closed

        # A fresh terminal event is not throttled by the retained running event.
        second = hub.start('Second notification')
        second.complete(verified=True)
        worker.offer(hub.snapshot())
        assert recovered.wait(3)
        assert len(calls) == 2
        assert thread_errors == [interrupted]
        assert worker.error == ''
    finally:
        thread = worker._thread
        worker.close()
        if thread is not None:
            thread.join(3)
            assert not thread.is_alive()


@pytest.mark.parametrize('signal', [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_worker_restarts_when_new_event_arrives_during_process_control_unwind(
        monkeypatch, signal):
    hub = ProgressHub()
    first = hub.start('First notification')
    entered, release, reported, recovered = (
        threading.Event(), threading.Event(), threading.Event(), threading.Event())
    calls, thread_errors = [], []
    interrupted = signal('Synthetic process-control during output shutdown')

    def thread_exception(args):
        thread_errors.append(args.exc_value)
        reported.set()

    monkeypatch.setattr(threading, 'excepthook', thread_exception)

    class Output:
        quiescent = True

        def beep(self, raw, *, cancelled):
            calls.append(threading.get_ident())
            if len(calls) == 1:
                entered.set()
                assert release.wait(3), 'The test must release the first output.'
                raise interrupted
            recovered.set()

        def speak(self, *args, **kwargs):
            raise AssertionError('Speech was not selected.')

    worker = NotificationWorker(ProgressPreferences(mode='beep'), output=Output())
    old_thread = None
    try:
        worker.offer((first.event,))
        old_thread = worker._thread
        assert entered.wait(3)

        # This offer arrives while the failed worker is still registered.
        # It must be handed to a successor when the old worker unwinds.
        second = hub.start('Second notification')
        second.complete(verified=True)
        worker.offer((second.event,))
        release.set()

        assert reported.wait(3), 'The original process-control signal must escape.'
        assert recovered.wait(3), 'The successor must emit the newer event.'
        assert len(calls) == 2
        assert calls[0] != calls[1]
        assert thread_errors == [interrupted]
        assert worker.error == ''
    finally:
        release.set()
        current_thread = worker._thread
        worker.close()
        for thread in (old_thread, current_thread):
            if thread is not None:
                thread.join(3)
                assert not thread.is_alive()



@pytest.mark.parametrize(
    'play_error_type,close_error_type,expected',
    [
        (OSError, OSError, 'play'),
        (KeyboardInterrupt, OSError, 'play'),
        (OSError, KeyboardInterrupt, 'close'),
        (KeyboardInterrupt, SystemExit, 'play'),
    ],
    ids=[
        'ordinary-play-and-close-failure',
        'process-control-play-and-ordinary-close-failure',
        'ordinary-play-and-process-control-close-failure',
        'process-control-play-and-process-control-close-failure',
    ],
)
def test_native_player_close_preserves_primary_and_process_control(
        play_error_type, close_error_type, expected):
    from tempfile import TemporaryDirectory
    from carr_library.progress_audio import LocalNotificationOutput

    play_error = play_error_type('Synthetic primary playback failure')
    close_error = close_error_type('Synthetic native close failure')
    calls = []

    class Player:
        state = 'stopped'

        def play(self, path):
            calls.append('play')
            raise play_error

        def close(self):
            calls.append('close')
            raise close_error

    output = LocalNotificationOutput(player_factory=Player)
    try:
        expected_error = play_error if expected == 'play' else close_error
        expected_type = type(expected_error)
        with pytest.raises(expected_type) as caught:
            output.beep(b'cue', cancelled=lambda: False)

        assert caught.value is expected_error
        assert calls == ['play', 'close']
        assert not output.quiescent
        assert len([item for item in output._retained if isinstance(item, Player)]) == 1
        directories = [
            item for item in output._retained
            if isinstance(item, TemporaryDirectory)
        ]
        assert len(directories) == 1
        notes = getattr(caught.value, '__notes__', [])
        if expected == 'play':
            assert any(
                'Native notification player close also failed:' in note
                for note in notes
            )
        else:
            assert any(
                'Notification playback also failed: OSError' in note
                for note in notes
            )
    finally:
        for item in output._retained:
            if isinstance(item, TemporaryDirectory):
                item.cleanup()


def test_speak_rejects_runtime_identity_change_after_synthesis_and_allows_valid_retry():
    from types import SimpleNamespace
    from carr_library.progress_audio import LocalNotificationOutput, voice_fingerprint

    class Registry:
        runtime = 'runtime-a'
        change_after_synthesis = True

        def voices(self, *, cancelled=lambda: False):
            if cancelled():
                raise InterruptedError('voice lookup cancelled')
            return [SimpleNamespace(
                id='local-voice', available=True, languages=('en',),
                controls={'volume'}, engine='synthetic', revision='1',
            )]

        def cache_identity(self, voice_id, *, cancelled=lambda: False):
            if cancelled():
                raise InterruptedError('identity lookup cancelled')
            assert voice_id == 'local-voice'
            return self.runtime

        def synthesize(self, text, path, *, voice, language, volume, cancelled):
            assert voice == 'local-voice'
            assert language == 'en'
            assert not cancelled()
            Path(path).write_bytes(b'synthetic notification audio')
            if self.change_after_synthesis:
                self.runtime = 'runtime-b'

    registry = Registry()
    expected = voice_fingerprint(registry, 'local-voice', 'en')
    calls = []

    class Player:
        state = 'stopped'

        def play(self, path):
            calls.append('play')

        def close(self):
            calls.append('close')

    def player_factory():
        calls.append('factory')
        return Player()

    output = LocalNotificationOutput(
        registry_factory=lambda: registry,
        player_factory=player_factory,
    )
    arguments = dict(
        volume=0.5,
        cancelled=lambda: False,
        selection=('local-voice', 'en', expected),
    )

    with pytest.raises(RuntimeError, match='selected progress voice or runtime changed'):
        output.speak('Synthetic notification', **arguments)

    # A→B during synthesis must fail closed before creating or using a player.
    assert registry.runtime == 'runtime-b'
    assert calls == []
    assert output.quiescent

    # Restoring the exact selected identity permits a normal retry.
    registry.runtime = 'runtime-a'
    registry.change_after_synthesis = False
    output.speak('Synthetic notification', **arguments)
    assert calls == ['factory', 'play', 'close']
    assert output.quiescent
