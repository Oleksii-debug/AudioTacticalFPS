"""Close must prevent new PCM admission and join an admitted worker."""
import threading
import wave
from types import SimpleNamespace

import pytest
from carr_library.audio import playback


@pytest.fixture(params=[(8000, 1), (24000, 1), (44100, 2), (48000, 2)])
def source(tmp_path, request):
    rate, channels = request.param
    path = tmp_path / 'закриття.wav'
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, rate, 'NONE', 'PCM'))
        stream.writeframes(bytes(rate * channels * 2))
    return path


class Sink:
    def __init__(self):
        self.device = SimpleNamespace(id=1, name='Synthetic output')
        self.closed = False
    def submit(self, data):
        return object()
    def completed(self, token):
        return False
    def release(self, token):
        pass
    def pause(self):
        pass
    def resume(self):
        pass
    def position(self):
        return None
    def close(self):
        self.closed = True


@pytest.mark.parametrize('paused', [False, True])
@pytest.mark.parametrize('active', [False, True])
def test_close_rejects_reentrant_play(source, paused, active):
    armed, attempted, opened = [], [], []
    def factory(*args):
        sink = Sink()
        opened.append(sink)
        return sink
    def observer(status):
        if armed and status.state in ('stopped', 'closed') and not attempted:
            attempted.append('attempt')
            try:
                player.play(source, start_paused=paused)
            except playback.PlaybackError:
                attempted.append('rejected')
    player = playback.PCMPlayer(on_status=observer, _backend_factory=factory)
    try:
        if active:
            player.play(source, start_paused=True)
        armed.append(True)
        player.close()
        assert attempted == ['attempt', 'rejected']
        assert player.status().state == 'closed'
        assert player._thread is None or not player._thread.is_alive()
        assert all(sink.closed for sink in opened)
    finally:
        player.on_status = None
        player.close()


@pytest.mark.parametrize('paused', [False, True])
def test_close_during_thread_launch(source, monkeypatch, paused):
    real_thread = threading.Thread
    entering_start, release, closing, closed = (threading.Event() for _ in range(4))
    errors, opened = [], []
    class DelayedStart(real_thread):
        def start(self):
            entering_start.set()
            if not release.wait(5):
                raise RuntimeError('test launch barrier timed out')
            super().start()
    monkeypatch.setattr(playback, 'threading', SimpleNamespace(
        Lock=threading.Lock, Event=threading.Event,
        current_thread=threading.current_thread, Thread=DelayedStart))
    def factory(*args):
        sink = Sink()
        opened.append(sink)
        return sink
    player = playback.PCMPlayer(_backend_factory=factory)
    def launch():
        try:
            player.play(source, start_paused=paused)
        except BaseException as exc:
            errors.append(exc)
    def close():
        closing.set()
        try:
            player.close()
        except BaseException as exc:
            errors.append(exc)
        finally:
            closed.set()
    starter, closer = real_thread(target=launch), real_thread(target=close)
    starter.start()
    try:
        assert entering_start.wait(5)
        closer.start()
        assert closing.wait(5)
        returned_before_launch = closed.wait(.1)
    finally:
        release.set()
        starter.join(5)
        if closer.ident is not None:
            closer.join(5)
    try:
        assert not starter.is_alive() and not closer.is_alive()
        assert not errors
        assert not returned_before_launch
        assert player._thread is None or not player._thread.is_alive()
        assert all(sink.closed for sink in opened)
        assert player.status().state == 'closed'
    finally:
        player.close()


@pytest.mark.parametrize('paused', [False, True])
def test_close_before_start_notification(source, paused):
    entered, release = threading.Event(), threading.Event()
    states, errors, opened = [], [], []
    player = playback.PCMPlayer(on_status=lambda status: states.append(status.state),
                                _backend_factory=lambda *args: opened.append(args))
    original_update = player._update
    def delayed_update(**values):
        if values.get('state') == 'starting':
            entered.set()
            if not release.wait(5):
                raise RuntimeError('test notification barrier timed out')
        original_update(**values)
    player._update = delayed_update
    def launch():
        try:
            player.play(source, start_paused=paused)
        except BaseException as exc:
            errors.append(exc)
    starter = threading.Thread(target=launch)
    starter.start()
    try:
        assert entered.wait(5)
        player.close()
        assert player.status().state == 'closed'
    finally:
        release.set()
        starter.join(5)
    assert not starter.is_alive()
    assert not errors and not opened
    assert player.status().state == 'closed'
    assert states[-1] == 'closed'


def test_failed_close_retains_cleanup_diagnostic(source):
    entered = threading.Event()
    class RetainedSink(Sink):
        def close(self):
            raise playback.PlaybackError('Synthetic retained buffer')
    sink = RetainedSink()
    def factory(*args):
        entered.set()
        return sink
    player = playback.PCMPlayer(_backend_factory=factory)
    player.play(source, start_paused=True)
    assert entered.wait(5)
    with pytest.raises(playback.PlaybackError, match='Restart.*retained buffer'):
        player.close()
    assert player.status().state == 'error'
    with pytest.raises(playback.PlaybackError, match='Restart.*retained buffer'):
        player.play(source)
    assert player._thread is not None and not player._thread.is_alive()
