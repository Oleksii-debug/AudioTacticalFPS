"""A synchronous status observer must not orphan or resurrect a PCM worker."""
from contextlib import contextmanager
from types import SimpleNamespace
import threading
import wave

import pytest
from carr_library.audio import playback


@pytest.fixture(params=[(8000, 1), (24000, 1), (48000, 2)])
def source(tmp_path, request):
    rate, channels = request.param
    path = tmp_path / 'синтетика.wav'
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(channels)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(bytes(rate * channels * 2))
    return path


@pytest.fixture
def fake_threads(monkeypatch):
    launched = []
    class Thread:
        def __init__(self, *, target, args, name, daemon):
            self.args = args
        def start(self):
            launched.append(self)
        def is_alive(self):
            return False
    monkeypatch.setattr(playback, 'threading', SimpleNamespace(
        Lock=threading.Lock, Event=threading.Event,
        current_thread=threading.current_thread, Thread=Thread))
    return launched


@pytest.mark.parametrize('phase', ['stopped', 'starting'])
@pytest.mark.parametrize('paused', [False, True])
def test_observer_cannot_reenter_play(source, fake_threads, phase, paused):
    attempts, states = [], []
    def observer(status):
        states.append(status.state)
        if status.state == phase and not attempts:
            attempts.append('attempted')
            try:
                player.play(source, start_seconds=.5, start_paused=not paused)
            except playback.PlaybackError:
                attempts.append('rejected')
    player = playback.PCMPlayer(on_status=observer, _backend_factory=lambda *_: None)
    player.play(source, start_seconds=.25, start_paused=paused)
    assert attempts == ['attempted', 'rejected']
    assert len(fake_threads) == 1
    assert player._thread is fake_threads[0]
    assert fake_threads[0].args[4] == player.status().sample_rate // 4
    assert fake_threads[0].args[-1] is paused


@pytest.mark.parametrize('action', ['stop', 'close'])
@pytest.mark.parametrize('paused', [False, True])
def test_starting_observer_can_cancel_before_worker(source, fake_threads, action, paused):
    called = []
    def observer(status):
        if status.state == 'starting':
            called.append(action)
            getattr(player, action)()
    player = playback.PCMPlayer(on_status=observer, _backend_factory=lambda *_: None)
    player.play(source, start_paused=paused)
    assert called == [action]
    assert fake_threads == []
    assert player.status().state == ('closed' if action == 'close' else 'stopped')
    if action == 'stop':
        player.on_status = None
        player.play(source)
        assert len(fake_threads) == 1
    else:
        with pytest.raises(playback.PlaybackError, match='closed'):
            player.play(source)


def test_close_during_prior_stop_cannot_resurrect_player(source, fake_threads):
    called = []
    def observer(status):
        if status.state == 'stopped' and not called:
            called.append(True)
            player.close()
    player = playback.PCMPlayer(on_status=observer, _backend_factory=lambda *_: None)
    with pytest.raises(playback.PlaybackError, match='closed'):
        player.play(source)
    assert called == [True]
    assert player.status().state == 'closed'
    assert fake_threads == []


@pytest.mark.parametrize('kwargs', [{'device_id': -1}, {'start_paused': 1}, {'start_seconds': 2}])
def test_failed_admission_releases_guard(source, fake_threads, kwargs):
    player = playback.PCMPlayer(_backend_factory=lambda *_: None)
    with pytest.raises(ValueError):
        player.play(source, **kwargs)
    assert fake_threads == []
    player.play(source, device_id=1)
    assert len(fake_threads) == 1


def test_parallel_play_during_observer_is_rejected(source, fake_threads):
    entered, release = threading.Event(), threading.Event()
    failure = []
    def observer(status):
        if status.state == 'starting' and not entered.is_set():
            entered.set()
            if not release.wait(5):
                failure.append('observer timeout')
    player = playback.PCMPlayer(on_status=observer, _backend_factory=lambda *_: None)
    def first():
        try:
            player.play(source)
        except BaseException as exc:
            failure.append(exc)
    caller = threading.Thread(target=first)
    caller.start()
    try:
        assert entered.wait(5)
        with pytest.raises(playback.PlaybackError, match='in progress'):
            player.play(source, start_seconds=.5)
    finally:
        release.set()
        caller.join(5)
    assert not caller.is_alive()
    assert not failure
    assert len(fake_threads) == 1


@pytest.mark.parametrize('when', ['before-read', 'after-read'])
def test_cancelled_worker_never_opens_device(source, monkeypatch, when):
    selected = playback.local_path(source)
    identity = playback._identity(playback.regular_file(selected))
    with playback.verified_reader(selected, expected_identity=identity) as reader:
        change = playback.stream_change_time(reader)
    info = playback.wav_info(selected)
    opened = []
    def factory(*args):
        opened.append(args)
        raise AssertionError('cancelled worker opened device')
    player = playback.PCMPlayer(_backend_factory=factory)
    original_reader = playback.verified_reader
    if when == 'before-read':
        player._cancel.set()
    else:
        @contextmanager
        def cancel_on_read(*args, **kwargs):
            with original_reader(*args, **kwargs) as reader:
                player._cancel.set()
                yield reader
        monkeypatch.setattr(playback, 'verified_reader', cancel_on_read)
    player._run(selected, identity, change, info, 0, info.frames, None, False)
    assert opened == []
    assert player.status().state == 'stopped'
    assert player.status().error is None
