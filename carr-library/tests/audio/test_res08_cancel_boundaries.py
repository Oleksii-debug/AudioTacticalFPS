"""Stop/Close must not restart output or execute stale commands after cancellation.

Real PCM and worker threads; a controlled sink stalls a driver-call boundary.
No physical-device or driver timing claim.
"""
import threading
import time
import wave
from types import SimpleNamespace

import pytest
from carr_library.audio import playback


class Sink:
    def __init__(self, phase):
        self.phase = phase
        self.device = SimpleNamespace(id=3, name='Synthetic output')
        self.entered, self.release_gate = threading.Event(), threading.Event()
        self.calls = []
        self.armed = phase == 'submit'
        self.blocked = False

    def record(self, name):
        self.calls.append(name)
        if self.armed and name == self.phase and not self.blocked:
            self.blocked = True
            self.entered.set()
            if not self.release_gate.wait(5):
                raise RuntimeError('test barrier timed out')

    def submit(self, data):
        self.record('submit')
        return object()

    def completed(self, token):
        self.record('completed')
        return False

    def release(self, token):
        self.record('release')

    def pause(self):
        self.record('pause')

    def resume(self):
        self.record('resume')

    def reset(self):
        self.record('reset')

    def position(self):
        self.record('position')
        return None

    def close(self):
        self.record('close')


def wait_until(predicate):
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.001)
    pytest.fail('timed out waiting for worker boundary')


@pytest.mark.parametrize('rate,channels', [(8000,1),(11025,2),(44100,1),(48000,2),(96000,1),(192000,2)])
@pytest.mark.parametrize('buffer_ms,count', [(10,2),(80,4),(250,8)])
@pytest.mark.parametrize('phase', ['submit','pause','reset','position'])
@pytest.mark.parametrize('action', ['stop','close'])
def test_cancel_observed_at_native_boundary(tmp_path, rate, channels, buffer_ms, count, phase, action):
    source = tmp_path / 'синтетичний запис.wav'
    with wave.open(str(source), 'wb') as out:
        out.setparams((channels,2,rate,rate*3,'NONE','PCM'))
        out.writeframes(bytes(rate*3*channels*2))
    sink = Sink(phase)
    updates, errors = [], []
    player = playback.PCMPlayer(buffer_ms=buffer_ms, buffer_count=count,
        on_status=lambda status: updates.append((player._cancel.is_set(), status.state)),
        _backend_factory=lambda *_: sink)
    stopper = None
    try:
        player.play(source, device_id=3, start_paused=phase != 'submit')
        if phase != 'submit':
            wait_until(lambda: player.status().state == 'paused')
            sink.armed = True
            if phase == 'pause':
                player.pause()
            elif phase == 'reset':
                player.seek(.5)
            else:
                player.resume()
        assert sink.entered.wait(4)
        # These commands are admitted before Stop, but must be discarded once
        # the worker observes cancellation upon returning from its driver call.
        if phase == 'pause':
            player.seek(.6)
            player.resume()
        call_boundary = len(sink.calls)
        update_boundary = len(updates)
        def cancel():
            try:
                getattr(player, action)()
            except BaseException as exc:
                errors.append(exc)
        stopper = threading.Thread(target=cancel)
        stopper.start()
        assert player._cancel.wait(4)
        sink.release_gate.set()
        stopper.join(4)
        assert not stopper.is_alive() and not errors
        assert sink.calls[call_boundary:] == ['close'], sink.calls[call_boundary:]
        assert all(state not in ('playing','paused') for _,state in updates[update_boundary:])
        assert player.status().state == ('closed' if action == 'close' else 'stopped')
        assert player.status().buffered_bytes == 0
        assert not player._thread.is_alive()
    finally:
        sink.release_gate.set()
        if stopper is not None:
            stopper.join(4)
        player.close()


@pytest.mark.parametrize('rate,channels', [(8000,1),(44100,2),(48000,1),(192000,2)])
@pytest.mark.parametrize('action', ['stop','close'])
@pytest.mark.parametrize('fail_cleanup', [False, True])
def test_cancel_during_terminal_cleanup(tmp_path, rate, channels, action, fail_cleanup):
    source = tmp_path / 'кінець.wav'
    with wave.open(str(source), 'wb') as out:
        out.setparams((channels,2,rate,17,'NONE','PCM'))
        out.writeframes(bytes(17*channels*2))
    sink = Sink('close')
    sink.armed = True
    sink.completed = lambda _: True
    original_close = sink.close
    def close():
        original_close()
        if fail_cleanup:
            raise playback.PlaybackError('synthetic cleanup failure')
    sink.close = close
    states, errors = [], []
    player = playback.PCMPlayer(on_status=lambda s: states.append(s.state), _backend_factory=lambda *_: sink)
    stopper = None
    try:
        player.play(source)
        assert sink.entered.wait(4)
        boundary = len(states)
        def cancel():
            try:
                getattr(player, action)()
            except BaseException as exc:
                errors.append(exc)
        stopper = threading.Thread(target=cancel)
        stopper.start()
        assert player._cancel.wait(4)
        sink.release_gate.set()
        stopper.join(4)
        assert not stopper.is_alive()
        assert 'completed' not in states[boundary:]
        if fail_cleanup:
            assert len(errors) == 1 and isinstance(errors[0], playback.PlaybackError)
            assert player.status().state == 'error'
            assert 'synthetic cleanup failure' in player.status().error
            with pytest.raises(playback.PlaybackError):
                player.play(source)
        else:
            assert not errors
            assert player.status().state == ('closed' if action == 'close' else 'stopped')
        assert not player._thread.is_alive()
    finally:
        sink.release_gate.set()
        if stopper is not None:
            stopper.join(4)
        if fail_cleanup:
            with pytest.raises(playback.PlaybackError):
                player.close()
        else:
            player.close()


@pytest.mark.parametrize('rate,channels', [(8000,1),(44100,2),(192000,2)])
@pytest.mark.parametrize('buffer_ms,count', [(10,2),(80,4),(250,8)])
def test_continuously_replenished_controls_do_not_starve_source_check(tmp_path, rate, channels, buffer_ms, count):
    source = tmp_path / 'черга.wav'
    with wave.open(str(source), 'wb') as out:
        out.setparams((channels,2,rate,rate,'NONE','PCM'))
        out.writeframes(bytes(rate*channels*2))
    sink = Sink('pause')
    count_calls = []
    checked = threading.Event()
    first_check = []
    active = threading.Event()
    player = playback.PCMPlayer(buffer_ms=buffer_ms, buffer_count=count, _backend_factory=lambda *_: sink)
    def pause():
        count_calls.append('pause')
        # Replenish the admitted control queue synchronously; deterministic
        # stand-in for a faster concurrent input producer, no sleeps needed.
        if active.is_set() and len(count_calls) < 100:
            player.pause()
    sink.pause = pause
    def position():
        if active.is_set() and count_calls and not checked.is_set():
            first_check.append(len(count_calls))
            checked.set()
        return None
    sink.position = position
    try:
        player.play(source, start_paused=True)
        wait_until(lambda: player.status().state == 'paused')
        active.set()
        player.pause()
        assert checked.wait(4)
        # Capture first observation in the sink to avoid a polling race.
        assert first_check[0] <= 32
    finally:
        active.clear()
        player.close()


@pytest.mark.parametrize('rate,channels', [(8000,1),(44100,2),(192000,2)])
@pytest.mark.parametrize('action', ['stop','close'])
def test_cancel_during_source_read_does_not_submit(tmp_path, monkeypatch, rate, channels, action):
    from contextlib import contextmanager
    source = tmp_path / 'читання.wav'
    with wave.open(str(source), 'wb') as out:
        out.setparams((channels,2,rate,rate,'NONE','PCM'))
        out.writeframes(bytes(rate*channels*2))
    sink = Sink('read')
    original_reader = playback.verified_reader
    entered, release = threading.Event(), threading.Event()
    errors = []
    class ReadBarrier:
        def __init__(self, stream):
            self.stream = stream
        def __getattr__(self, name):
            return getattr(self.stream, name)
        def read(self, size):
            entered.set()
            if not release.wait(5):
                raise RuntimeError('test barrier timed out')
            return self.stream.read(size)
    @contextmanager
    def reader(*args, **kwargs):
        with original_reader(*args, **kwargs) as stream:
            if threading.current_thread().name == 'CARR native PCM playback':
                yield ReadBarrier(stream)
            else:
                yield stream
    monkeypatch.setattr(playback, 'verified_reader', reader)
    player = playback.PCMPlayer(_backend_factory=lambda *_: sink)
    stopper = None
    try:
        player.play(source)
        assert entered.wait(4)
        def cancel():
            try:
                getattr(player, action)()
            except BaseException as exc:
                errors.append(exc)
        stopper = threading.Thread(target=cancel)
        stopper.start()
        assert player._cancel.wait(4)
        release.set()
        stopper.join(4)
        assert not stopper.is_alive() and not errors
        assert sink.calls == ['close']
        assert player.status().state == ('closed' if action == 'close' else 'stopped')
    finally:
        release.set()
        if stopper is not None:
            stopper.join(4)
        player.close()


@pytest.mark.parametrize('rate,channels', [(8000,1),(44100,2),(192000,2)])
@pytest.mark.parametrize('action', ['stop','close'])
def test_terminal_publication_is_cancel_aware(tmp_path, rate, channels, action):
    source = tmp_path / 'публікація.wav'
    with wave.open(str(source), 'wb') as out:
        out.setparams((channels,2,rate,17,'NONE','PCM'))
        out.writeframes(bytes(17*channels*2))
    sink = Sink('none')
    sink.completed = lambda _: True
    entered, release = threading.Event(), threading.Event()
    states, errors = [], []
    player = playback.PCMPlayer(on_status=lambda s: states.append(s.state), _backend_factory=lambda *_: sink)
    original_update = player._update
    def update(**values):
        if values.get('state') == 'completed':
            entered.set()
            if not release.wait(5):
                raise RuntimeError('test barrier timed out')
        return original_update(**values)
    player._update = update
    stopper = None
    try:
        player.play(source)
        assert entered.wait(4)
        def cancel():
            try:
                getattr(player, action)()
            except BaseException as exc:
                errors.append(exc)
        stopper = threading.Thread(target=cancel)
        stopper.start()
        assert player._cancel.wait(4)
        release.set()
        stopper.join(4)
        assert not stopper.is_alive() and not errors
        assert 'completed' not in states
        assert player.status().state == ('closed' if action == 'close' else 'stopped')
        assert player.status().position_frames == 0
    finally:
        release.set()
        if stopper is not None:
            stopper.join(4)
        player.close()


@pytest.mark.parametrize('rate,channels', [(8000,1),(44100,2),(192000,2)])
@pytest.mark.parametrize('buffer_ms,count', [(10,2),(80,4)])
@pytest.mark.parametrize('target_frame', [0,5])
def test_bounded_control_drain_preserves_admitted_seek_at_endpoint(tmp_path, rate, channels, buffer_ms, count, target_frame):
    source = tmp_path / 'кінець сегмента.wav'
    with wave.open(str(source), 'wb') as out:
        out.setparams((channels,2,rate,17,'NONE','PCM'))
        out.writeframes(bytes(17*channels*2))
    sink = Sink('none')
    sink.completed = lambda _: True
    started = threading.Event()
    commands = []
    def observer(status):
        if status.state == 'paused' and not started.is_set():
            started.set()
            for _ in range(31):
                player.pause()
            player.resume()
    player = playback.PCMPlayer(buffer_ms=buffer_ms, buffer_count=count,
        on_status=observer, _backend_factory=lambda *_: sink)
    def pause():
        if not commands:
            commands.append('seek')
            player.seek(target_frame / rate)
    sink.pause = pause
    try:
        player.play(source, start_paused=True)
        wait_until(lambda: player.status().state == 'completed')
        player._thread.join(4)
        assert not player._thread.is_alive()
        assert commands == ['seek']
        assert sink.calls.count('reset') == 1
        assert sink.calls.count('submit') == 2
        assert sink.calls.count('close') == 1
        assert player.status().position_frames == 17
    finally:
        player.close()
