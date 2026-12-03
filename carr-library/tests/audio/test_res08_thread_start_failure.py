"""Failure to allocate/start a Python worker must not leave a phantom playback."""
import threading
import wave
from types import SimpleNamespace

import pytest
from carr_library.audio import playback


class Sink:
    def __init__(self):
        self.device = SimpleNamespace(id=1, name='Synthetic output')
        self.running = False
        self.closes = 0

    def submit(self, data):
        return object()

    def completed(self, token):
        return self.running

    def release(self, token):
        pass

    def pause(self):
        self.running = False

    def resume(self):
        self.running = True

    def position(self):
        return None

    def close(self):
        self.closes += 1


@pytest.mark.parametrize('rate,channels', [(8000, 1), (11025, 2), (44100, 1), (48000, 2)])
@pytest.mark.parametrize('failure_at', ['construct', 'start'])
@pytest.mark.parametrize('previous', [False, True])
def test_failed_worker_launch_is_terminal_and_retryable(tmp_path, monkeypatch, rate, channels, failure_at, previous):
    path = tmp_path / 'відновлення.wav'
    with wave.open(str(path), 'wb') as out:
        out.setparams((channels, 2, rate, 64, 'NONE', 'PCM'))
        out.writeframes(bytes(64 * channels * 2))
    snapshots, sinks = [], []
    def factory(*_):
        sink = Sink()
        sinks.append(sink)
        return sink
    player = playback.PCMPlayer(buffer_ms=10, _backend_factory=factory, on_status=snapshots.append)
    real_thread = threading.Thread
    class FailingThread(real_thread):
        def __init__(self, *args, **kwargs):
            if failure_at == 'construct':
                raise RuntimeError('synthetic thread construction failure')
            super().__init__(*args, **kwargs)
        def start(self):
            raise RuntimeError('synthetic thread start failure')
    try:
        if previous:
            player.play(path)
            player._thread.join(3)
            assert player.status().state == 'completed'
        with monkeypatch.context() as patch:
            patch.setattr(playback.threading, 'Thread', FailingThread)
            with pytest.raises(playback.PlaybackError, match='start playback worker'):
                player.play(path)
        assert player.status().state == 'error'
        assert 'synthetic thread' in player.status().error
        assert snapshots[-1] == player.status()
        assert player.status().buffered_bytes == 0
        assert player._thread is None
        assert len(sinks) == int(previous)
        for control in (player.pause, player.resume, lambda: player.seek(0)):
            with pytest.raises(playback.PlaybackError):
                control()
        player.play(path)
        player._thread.join(3)
        assert player.status().state == 'completed'
        assert player.status().position_frames == 64
        assert len(sinks) == int(previous) + 1
    finally:
        player.close()
    assert all(sink.closes == 1 for sink in sinks)
