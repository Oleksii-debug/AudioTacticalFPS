"""Stop invalidates a start even while its source is being validated."""
import threading
import wave
from types import SimpleNamespace

import pytest
from carr_library.audio import playback


@pytest.fixture(params=[(8000, 1), (24000, 1), (44100, 2), (48000, 2)])
def source(tmp_path, request):
    rate, channels = request.param
    path = tmp_path / 'зупинка.wav'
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
@pytest.mark.parametrize('phase', ['validation', 'starting-notification'])
def test_stop_cancels_pending_start(source, monkeypatch, paused, phase):
    entered, release = threading.Event(), threading.Event()
    errors, opened, states = [], [], []
    def factory(*args):
        sink = Sink()
        opened.append(sink)
        return sink
    player = playback.PCMPlayer(on_status=lambda status: states.append(status.state),
                                _backend_factory=factory)
    original_wav_info = playback.wav_info
    original_update = player._update
    def barrier():
        entered.set()
        if not release.wait(5):
            raise RuntimeError('test barrier timed out')
    def delayed_validation(*args, **kwargs):
        barrier()
        return original_wav_info(*args, **kwargs)
    def delayed_update(**values):
        if values.get('state') == 'starting':
            barrier()
        original_update(**values)
    if phase == 'validation':
        monkeypatch.setattr(playback, 'wav_info', delayed_validation)
    else:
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
        player.stop()
        assert player.status().state == 'stopped'
    finally:
        release.set()
        starter.join(5)
    try:
        assert not starter.is_alive()
        assert not errors
        assert player._thread is None or not player._thread.is_alive()
        assert not opened
        assert player.status().state == 'stopped'
        assert states[-1] == 'stopped'
        # An explicit later Play is not cancelled by the earlier Stop.
        monkeypatch.setattr(playback, 'wav_info', original_wav_info)
        player._update = original_update
        player.play(source, start_paused=True)
        player.stop()
        assert player.status().state == 'stopped'
    finally:
        player.close()


@pytest.mark.parametrize('paused', [False, True])
def test_stop_from_prior_stopped_observer_cancels_pending_start(source, paused):
    requested, opened = [], []
    def observer(status):
        if status.state == 'stopped' and not requested:
            requested.append(True)
            player.stop()
    def factory(*args):
        sink = Sink()
        opened.append(sink)
        return sink
    player = playback.PCMPlayer(on_status=observer, _backend_factory=factory)
    try:
        player.play(source, start_paused=paused)
        assert requested == [True]
        assert player._thread is None or not player._thread.is_alive()
        assert not opened
        assert player.status().state == 'stopped'
        player.play(source, start_paused=True)
        player.stop()
        assert player.status().state == 'stopped'
    finally:
        player.close()


@pytest.mark.parametrize('paused', [False, True])
def test_old_stop_cannot_publish_stopped_over_new_start(source, paused):
    entered, release, playing = threading.Event(), threading.Event(), threading.Event()
    errors, states = [], []
    def observer(status):
        states.append((threading.current_thread().name, status.state))
        if status.state == ('paused' if paused else 'playing'):
            playing.set()
    player = playback.PCMPlayer(on_status=observer, _backend_factory=lambda *_: Sink())
    original_update = player._update
    def delayed_update(**values):
        if threading.current_thread().name == 'old-stop' and values.get('state') == 'stopped':
            entered.set()
            if not release.wait(5):
                raise RuntimeError('test barrier timed out')
        original_update(**values)
    player._update = delayed_update
    def stop():
        try:
            player.stop()
        except BaseException as exc:
            errors.append(exc)
    stopper = threading.Thread(target=stop, name='old-stop')
    stopper.start()
    try:
        assert entered.wait(5)
        player.play(source, start_paused=paused)
        assert playing.wait(5)
    finally:
        release.set()
        stopper.join(5)
    try:
        assert not stopper.is_alive() and not errors
        assert ('old-stop', 'stopped') not in states
        assert player.status().state == ('paused' if paused else 'playing')
        assert player._thread is not None and player._thread.is_alive()
    finally:
        player.close()
