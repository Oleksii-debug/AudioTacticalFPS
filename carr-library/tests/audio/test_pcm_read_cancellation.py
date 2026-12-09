"""Selected actual-read boundary regression from donor a3e777a4e128a7702ff751e6ab23b968d18ce7fb."""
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
