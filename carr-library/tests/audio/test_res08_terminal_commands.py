"""Command admission must end before native cleanup and terminal callbacks."""
import threading
import wave
from types import SimpleNamespace

import pytest
from carr_library.audio import playback


class Sink:
    def __init__(self, fail=False):
        self.device = SimpleNamespace(id=1, name='Synthetic output')
        self.fail = fail
        self.closing = threading.Event()
        self.release_close = threading.Event()
        self.running = False
        self.closed = False

    def submit(self, data):
        if self.fail:
            raise playback.PlaybackError('synthetic submission failure')
        return object()

    def completed(self, token):
        return self.running

    def release(self, token):
        pass

    def pause(self):
        self.running = False

    def resume(self):
        self.running = True

    def reset(self):
        self.running = False

    def position(self):
        return None

    def close(self):
        self.closing.set()
        if not self.release_close.wait(5):
            raise RuntimeError('test cleanup barrier timed out')
        self.running = False
        self.closed = True


@pytest.fixture(params=[(8000, 1), (11025, 2), (44100, 1), (48000, 2)])
def material(tmp_path, request):
    rate, channels = request.param
    path = tmp_path / 'кінець сегмента.wav'
    with wave.open(str(path), 'wb') as out:
        out.setparams((channels, 2, rate, 64, 'NONE', 'PCM'))
        out.writeframes(bytes(64 * channels * 2))
    return path, rate


def command(player, action, rate):
    if action == 'seek':
        player.seek(16 / rate)
    else:
        getattr(player, action)()


@pytest.mark.parametrize('action', ['pause', 'resume', 'seek'])
@pytest.mark.parametrize('failure', [False, True])
def test_reject_controls_during_terminal_cleanup(material, action, failure):
    path, rate = material
    sink = Sink(failure)
    player = playback.PCMPlayer(buffer_ms=10, _backend_factory=lambda *_: sink)
    try:
        player.play(path)
        assert sink.closing.wait(3)
        assert player._thread.is_alive()
        with pytest.raises(playback.PlaybackError):
            command(player, action, rate)
        assert player._commands.empty()
    finally:
        sink.release_close.set()
        player._thread.join(3)
        player.close()
    assert sink.closed
    assert player.status().state == ('error' if failure else 'closed')


@pytest.mark.parametrize('action', ['pause', 'resume', 'seek'])
@pytest.mark.parametrize('failure', [False, True])
def test_reject_controls_from_terminal_observer(material, action, failure):
    path, rate = material
    sink = Sink(failure)
    sink.release_close.set()
    results = []
    def observe(status):
        if status.state == ('error' if failure else 'completed'):
            try:
                command(player, action, rate)
            except playback.PlaybackError:
                results.append('rejected')
            else:
                results.append('silently accepted')
    player = playback.PCMPlayer(buffer_ms=10, on_status=observe, _backend_factory=lambda *_: sink)
    try:
        player.play(path)
        player._thread.join(3)
        assert not player._thread.is_alive()
        assert results == ['rejected']
        assert player._commands.empty()
    finally:
        player.close()


@pytest.mark.parametrize('action', ['pause', 'resume', 'seek'])
def test_new_worker_reopens_command_admission(material, action):
    path, rate = material
    sinks = []
    def factory(*_):
        sink = Sink()
        sink.release_close.set()
        sinks.append(sink)
        return sink
    paused = threading.Event()
    player = playback.PCMPlayer(buffer_ms=10, _backend_factory=factory,
        on_status=lambda status: paused.set() if status.state == 'paused' else None)
    try:
        player.play(path)
        player._thread.join(3)
        assert player.status().state == 'completed'
        player.play(path, start_paused=True)
        assert paused.wait(3)
        command(player, action, rate)
        assert len(sinks) == 2
    finally:
        player.close()
    assert all(sink.closed for sink in sinks)


def test_completion_decision_is_atomic_with_seek(material, monkeypatch):
    path, rate = material
    sink = Sink()
    sink.release_close.set()
    checked, release, seek_done = (threading.Event() for _ in range(3))
    results = []
    original_queue = playback.queue.Queue

    class GatedQueue(original_queue):
        def empty(self):
            value = super().empty()
            if value and threading.current_thread().name == 'CARR native PCM playback' and not checked.is_set():
                checked.set()
                if not release.wait(5):
                    raise RuntimeError('test completion barrier timed out')
            return value

    monkeypatch.setattr(playback.queue, 'Queue', GatedQueue)
    player = playback.PCMPlayer(buffer_ms=10, _backend_factory=lambda *_: sink)
    def seek():
        try:
            player.seek(16 / rate)
        except playback.PlaybackError:
            results.append('rejected')
        else:
            results.append('silently accepted')
        finally:
            seek_done.set()
    seeker = threading.Thread(target=seek)
    try:
        player.play(path)
        assert checked.wait(3)
        seeker.start()
        # On the old source this completes while the empty queue decision is
        # suspended. The corrected decision owns the same lock as seek.
        premature = seek_done.wait(.15)
        release.set()
        seeker.join(3)
        player._thread.join(3)
        assert not seeker.is_alive() and not player._thread.is_alive()
        assert not premature
        assert results == ['rejected']
        assert player._commands.empty()
    finally:
        release.set()
        if seeker.ident is not None:
            seeker.join(3)
        player.close()


def test_seek_admitted_before_completion_is_executed(material):
    path, rate = material
    released, continue_release, reset_seen = (threading.Event() for _ in range(3))

    class GatedSink(Sink):
        def release(self, token):
            if not released.is_set():
                released.set()
                if not continue_release.wait(5):
                    raise RuntimeError('test final buffer barrier timed out')

        def reset(self):
            super().reset()
            reset_seen.set()

    sink = GatedSink()
    sink.release_close.set()
    player = playback.PCMPlayer(buffer_ms=10, _backend_factory=lambda *_: sink)
    try:
        player.play(path)
        assert released.wait(3)
        player.seek(16 / rate)
        continue_release.set()
        assert reset_seen.wait(3)
        player._thread.join(3)
        assert not player._thread.is_alive()
        assert player.status().state == 'completed'
        assert player.status().position_frames == 64
    finally:
        continue_release.set()
        player.close()
