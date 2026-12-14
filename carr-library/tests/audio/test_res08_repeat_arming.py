"""The timer may repeat an active range, but never start saved settings by itself."""
from dataclasses import replace
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import player as module, playback
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.playback import PlaybackStatus


def recording(path, rate=8000):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\0\0' * rate)
    return path


@pytest.fixture
def facade(monkeypatch):
    pcm = playback.PCMPlayer

    class NativeDouble:
        _bounds = pcm._bounds
        _frame = staticmethod(pcm._frame)

        def __init__(self):
            self.snapshot = PlaybackStatus()
            self.calls = []
            self.fail_play = False

        def play(self, selected, *, start_seconds=0, end_seconds=None,
                 device_id=None, start_paused=False):
            if self.fail_play:
                raise RuntimeError('output device disconnected')
            info = wav_info(selected)
            self.calls.append(('play', start_seconds, end_seconds, device_id, start_paused))
            self.snapshot = PlaybackStatus(state='paused' if start_paused else 'playing',
                path=str(selected), position_frames=round(start_seconds * info.rate),
                total_frames=info.frames, sample_rate=info.rate, channels=info.channels,
                device_id=device_id)

        def status(self):
            return self.snapshot

        def complete(self, seconds):
            self.snapshot = replace(self.snapshot, state='completed',
                                    position_frames=round(seconds * self.snapshot.sample_rate))

        def pause(self):
            self.calls.append(('pause',))
            self.snapshot = replace(self.snapshot, state='paused')

        def resume(self):
            self.calls.append(('resume',))
            self.snapshot = replace(self.snapshot, state='playing')

        def stop(self):
            self.calls.append(('stop',))
            self.snapshot = replace(self.snapshot, state='stopped', position_frames=0)

        def close(self):
            self.calls.append(('close',))
            self.snapshot = replace(self.snapshot, state='closed')

    monkeypatch.setattr(module, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(playback, 'PCMPlayer', NativeDouble)
    clock = [0.0]
    player = module.WavePlayer(clock=lambda: clock[0])
    return player, player.native, clock


@pytest.mark.parametrize('state', ['completed', 'stopped'])
@pytest.mark.parametrize('with_next', [False, True])
@pytest.mark.parametrize('end', [.7, 1.0])
def test_configured_idle_range_does_not_autoplay(tmp_path, facade, state, with_next, end):
    player, native, _ = facade
    player.play(recording(tmp_path / 'first.wav'), device_id=7)
    if with_next:
        player.enqueue([recording(tmp_path / 'second.wav')])
    if state == 'completed':
        native.complete(1)
    else:
        player.stop()
    player.set_ab_loop(.2, end)
    calls = list(native.calls)
    for _ in range(3):
        assert player.poll() is None
    assert native.calls == calls and player.playlist_index == 0
    assert player.ab_loop == (.2, end)
    # A deliberate Play arms the saved range and retains the selected device.
    player.play_index(0)
    assert native.calls[-1] == ('play', .2, end, 7, False)
    native.complete(end)
    assert player.poll() == 'repeat'
    assert native.calls[-1] == ('play', .2, end, 7, False)


@pytest.mark.parametrize('action', ['stop', 'close', 'sleep'])
def test_late_completion_cannot_restart_a_stopped_loop(tmp_path, facade, action):
    player, native, clock = facade
    player.play(recording(tmp_path / 'range.wav'))
    player.set_ab_loop(.2, .7)
    if action == 'sleep':
        player.set_sleep_timer(1)
        clock[0] = 1
        assert player.poll() == 'sleep'
    else:
        getattr(player, action)()
    calls = list(native.calls)
    native.complete(.7)  # Delayed completion from the retired backend.
    assert player.poll() is None and native.calls == calls


@pytest.mark.parametrize('fault', ['missing', 'changed', 'device'])
def test_failed_repeat_is_not_retried_each_timer_tick(tmp_path, facade, fault):
    player, native, _ = facade
    source = recording(tmp_path / 'range.wav')
    player.play(source)
    player.enqueue([recording(tmp_path / 'next.wav')])
    player.set_ab_loop(.2, .7)
    native.complete(.7)
    if fault == 'missing':
        source.unlink()
    elif fault == 'changed':
        with source.open('ab') as stream:
            stream.write(b'changed')
    else:
        native.fail_play = True
    with pytest.raises((ValueError, OSError, RuntimeError)):
        player.poll()
    calls = list(native.calls)
    assert player.poll() is None and player.poll() is None
    assert native.calls == calls and player.playlist_index == 0


@pytest.mark.parametrize('rate', [8000, 22050, 44100, 48000, 96000])
def test_paused_range_changes_are_atomic_and_explicit_seek_arms(tmp_path, facade, rate):
    player, native, _ = facade
    player.play(recording(tmp_path / 'range.wav', rate), device_id=3)
    assert player.pause()
    player.set_ab_loop(.2, .7)
    assert player.state == 'paused' and native.calls[-1] == ('play', .2, .7, 3, True)
    player.seek(.4)
    assert player.state == 'paused' and native.calls[-1] == ('play', .4, .7, 3, True)
    player.clear_ab_loop()
    assert player.state == 'paused' and native.calls[-1] == ('play', .4, None, 3, True)
    assert player.resume()
    player.stop()
    player.set_ab_loop(.2, .7)
    player.seek(.4)
    native.complete(.7)
    assert player.poll() == 'repeat'
    assert native.calls[-1] == ('play', .2, .7, 3, False)


def test_clear_active_loop_restores_natural_queue_advance(tmp_path, facade):
    player, native, _ = facade
    player.play(recording(tmp_path / 'first.wav'))
    second = recording(tmp_path / 'second.wav')
    player.enqueue([second])
    player.set_ab_loop(.2, .7)
    player.clear_ab_loop()
    native.complete(1)
    assert player.poll() == 'next' and player.path == second
    assert player.ab_loop is None


@pytest.mark.parametrize('idle', ['stop', 'borrowed_return'])
@pytest.mark.parametrize('use_loop', [False, True])
def test_explicit_seek_resumes_playlist_after_idle(tmp_path, facade, idle, use_loop):
    player, native, _ = facade
    first = recording(tmp_path / 'Перша глава.wav')
    second = recording(tmp_path / 'Друга глава.wav')
    player.set_playlist([first, second])
    player.play_index(0, device_id=7)
    if idle == 'stop':
        player.stop()
    else:
        saved = player.capture_configuration()
        player.play(recording(tmp_path / 'preview.wav'), device_id=2)
        player.restore_configuration(saved)
    if use_loop:
        player.set_ab_loop(.2, .7)
    before = list(native.calls)
    assert player.poll() is None and native.calls == before

    player.seek(.4)
    assert player.state == 'playing' and player.position_seconds == .4
    if use_loop:
        native.complete(.7)
        assert player.poll() == 'repeat'
        player.clear_ab_loop()
    native.complete(1)
    assert player.poll() == 'next'
    assert player.path == second and player.playlist_index == 1
    assert native.calls[-1] == ('play', 0, None, 7, False)


@pytest.mark.parametrize('end', [.7, 1.0])
def test_seek_after_stop_keeps_explicit_one_shot_endpoint(tmp_path, facade, end):
    player, native, _ = facade
    first = recording(tmp_path / 'bounded.wav')
    player.play(first, end_seconds=end)
    player.enqueue([recording(tmp_path / 'later.wav')])
    player.stop()
    player.seek(.4)
    assert native.calls[-1] == ('play', .4, end, None, False)
    native.complete(end)
    before = list(native.calls)
    assert player.poll() is None and native.calls == before
    assert player.path == first and player.playlist_index == 0


def test_refused_seek_after_stop_does_not_arm_playlist(tmp_path, facade):
    player, native, _ = facade
    player.play(recording(tmp_path / 'first.wav'))
    player.enqueue([recording(tmp_path / 'second.wav')])
    player.stop()
    native.fail_play = True
    with pytest.raises(RuntimeError, match='disconnected'):
        player.seek(.4)
    native.fail_play = False
    native.complete(1)  # A late event from the retired playback cannot advance.
    before = list(native.calls)
    assert player.poll() is None and native.calls == before
    assert player.playlist_index == 0


@pytest.mark.parametrize('rate', [8000, 11025, 22050, 44100, 48000, 96000, 192000])
@pytest.mark.parametrize('paused', [False, True])
def test_subframe_loop_boundaries_share_native_frame_geometry(tmp_path, facade, rate, paused):
    player, native, _ = facade
    player.play(recording(tmp_path / 'Межі Ω.wav', rate), device_id=3)
    a, b = rate // 5, rate * 7 // 10
    requested_a, requested_b = (a + .4) / rate, (b + .4) / rate
    player.set_segments([(a / rate, 'A'), (b / rate, 'B')])
    if paused:
        player.pause()
    player.set_ab_loop(requested_a, requested_b)
    assert player.ab_loop == (a / rate, b / rate)
    assert player.status().position_frames == a
    assert player.seek_segment(0) == 'A'
    player.seek(requested_a)
    assert player.status().position_frames == a
    with pytest.raises(ValueError):
        player.seek((a - 1) / rate)
    with pytest.raises(ValueError):
        player.seek((b + 1) / rate)
    assert player.state == ('paused' if paused else 'playing')
    # Moving the range when the actual cursor already equals its rounded B
    # must restart at A instead of launching a zero-frame playback.
    player.seek_segment(1)
    player.set_ab_loop(requested_a, requested_b)
    assert player.status().position_frames == a
    saved = player.capture_configuration()
    player.restore_configuration(saved)
    assert player.ab_loop == (a / rate, b / rate)
    assert player.state == 'stopped'
    player.play_index(0)
    native.complete(b / rate)
    assert player.poll() == 'repeat'
    assert player.status().position_frames == a


@pytest.mark.parametrize('rate', [8000, 11025, 22050, 44100, 48000, 96000, 192000])
def test_minimum_ab_extent_is_measured_in_frames(tmp_path, facade, rate):
    player, native, _ = facade
    player.play(recording(tmp_path / 'minimum.wav', rate))
    a = rate // 4
    minimum = (rate + 19) // 20
    # For 8 kHz, .3 - .25 is slightly less than .05 in binary floating point.
    player.set_ab_loop(a / rate, (a + minimum) / rate)
    before = player.ab_loop
    calls = list(native.calls)
    with pytest.raises(ValueError):
        player.set_ab_loop(a / rate, (a + minimum - 1) / rate)
    assert player.ab_loop == before and native.calls == calls
    saved = player.capture_configuration()
    player.restore_configuration(saved)
    assert player.ab_loop == before
    with pytest.raises(ValueError):
        player.restore_configuration(replace(saved, loop=((a + .1) / rate, before[1])))
    assert player.ab_loop == before


@pytest.mark.parametrize('end', [.7, 1.0])
@pytest.mark.parametrize('paused', [False, True])
def test_clear_active_loop_after_bounded_play_advances_queue(tmp_path, facade, end, paused):
    player, native, _ = facade
    first = recording(tmp_path / 'Перша глава.wav')
    second = recording(tmp_path / 'Друга глава.wav')
    original = (first.read_bytes(), second.read_bytes())
    player.play(first, end_seconds=end, device_id=7)
    player.enqueue([second])
    if paused:
        assert player.pause()
    player.set_ab_loop(.2, .6)
    player.clear_ab_loop()
    assert player.ab_loop is None and player.path == first
    assert native.calls[-1] == ('play', .2, None, 7, paused)
    if paused:
        assert player.state == 'paused' and player.resume()
    native.complete(1)
    assert player.poll() == 'next'
    assert player.path == second and player.playlist_index == 1
    assert native.calls[-1] == ('play', 0, None, 7, False)
    assert (first.read_bytes(), second.read_bytes()) == original


@pytest.mark.parametrize('paused', [False, True])
def test_failed_clear_of_bounded_loop_keeps_range_and_allows_retry(tmp_path, facade, paused):
    player, native, _ = facade
    first = recording(tmp_path / 'first.wav')
    second = recording(tmp_path / 'second.wav')
    player.play(first, end_seconds=.7, device_id=3)
    player.enqueue([second])
    if paused:
        assert player.pause()
    player.set_ab_loop(.2, .6)
    calls = list(native.calls)
    native.fail_play = True
    with pytest.raises(RuntimeError, match='disconnected'):
        player.clear_ab_loop()
    assert player.ab_loop == (.2, .6) and player.playlist_index == 0
    assert native.calls == calls and player._repeat_armed and not player._auto_advance
    native.fail_play = False
    player.clear_ab_loop()
    if paused:
        assert player.resume()
    native.complete(1)
    assert player.poll() == 'next' and player.path == second


@pytest.mark.parametrize('end', [None, .7, 1.0])
def test_control_no_loop_clear_keeps_original_completion_policy(tmp_path, facade, end):
    player, native, _ = facade
    first = recording(tmp_path / 'first.wav')
    second = recording(tmp_path / 'second.wav')
    player.play(first, end_seconds=end)
    player.enqueue([second])
    calls = list(native.calls)
    player.clear_ab_loop()
    assert native.calls == calls
    native.complete(1 if end is None else end)
    assert player.poll() == ('next' if end is None else None)
    assert player.path == (second if end is None else first)


@pytest.mark.parametrize('end', [.7, 1.0])
def test_control_clear_idle_loop_does_not_start_or_advance(tmp_path, facade, end):
    player, native, _ = facade
    first = recording(tmp_path / 'first.wav')
    player.play(first, end_seconds=end)
    player.enqueue([recording(tmp_path / 'second.wav')])
    player.set_ab_loop(.2, .6)
    player.stop()
    calls = list(native.calls)
    player.clear_ab_loop()
    native.complete(1)
    assert player.poll() is None and native.calls == calls
    assert player.path == first
