"""Seek must validate and enqueue against the same live playback epoch."""
import threading
import wave
from types import SimpleNamespace

import pytest
from carr_library.audio import playback


class Sink:
    def __init__(self):
        self.device = SimpleNamespace(id=1, name='Synthetic output')
        self.resets = 0
        self.reset_seen = threading.Event()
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
    def reset(self):
        self.resets += 1
        self.reset_seen.set()
    def position(self):
        return None
    def close(self):
        pass


def write_pcm(path, rate, channels, frames):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, frames, 'NONE', 'PCM'))
        stream.writeframes(bytes(frames * channels * 2))


@pytest.mark.parametrize('rate', [8000, 11025, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
def test_seek_cannot_cross_replacement_epoch(tmp_path, monkeypatch, rate, channels):
    old, new = tmp_path / 'old.wav', tmp_path / 'new.wav'
    write_pcm(old, rate, channels, rate)
    write_pcm(new, 8000, 1, 1000)
    sinks, errors = [], []
    old_paused, new_paused = threading.Event(), threading.Event()
    def factory(*args):
        sink = Sink()
        sinks.append(sink)
        return sink
    def observe(status):
        if status.state == 'paused':
            (old_paused if status.path == str(old) else new_paused).set()
    player = playback.PCMPlayer(_backend_factory=factory, on_status=observe)
    entered, release, replaced = threading.Event(), threading.Event(), threading.Event()
    original_frame = player._frame
    def frame(*args):
        value = original_frame(*args)
        if threading.current_thread().name == 'old-seek':
            entered.set()
            if not release.wait(5):
                raise RuntimeError('test barrier timed out')
        return value
    # The classmethod _bounds uses the class implementation, not this instance override.
    monkeypatch.setattr(player, '_frame', frame)
    def seek():
        try:
            player.seek(.75)
        except BaseException as exc:
            errors.append(exc)
    def replace():
        try:
            player.play(new, start_paused=True)
        except BaseException as exc:
            errors.append(exc)
        finally:
            replaced.set()
    seeker = threading.Thread(target=seek, name='old-seek')
    replacer = threading.Thread(target=replace)
    try:
        player.play(old, start_paused=True)
        assert old_paused.wait(3)
        seeker.start()
        assert entered.wait(3)
        replacer.start()
        # Replacement may not finish while old seek validation owns admission.
        premature = replaced.wait(.2)
        release.set()
        seeker.join(3)
        replacer.join(3)
        assert not seeker.is_alive() and not replacer.is_alive()
        assert not errors
        assert new_paused.wait(3)
        assert len(sinks) == 2
        assert not sinks[1].reset_seen.wait(.1), (premature, player.status())
        assert sinks[1].resets == 0
        assert not premature
        assert player.status().position_frames == 0
        assert player.status().total_frames == 1000
    finally:
        release.set()
        if seeker.ident is not None:
            seeker.join(3)
        if replacer.ident is not None:
            replacer.join(3)
        player.close()
