"""Protect the source lease, destination admission and cancellation of voice DSP."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import shutil
import wave

import pytest
from carr_library.audio import ffmpeg as dsp
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.models import Effect


def pcm(path):
    with wave.open(str(path), 'wb') as w:
        w.setparams((1, 2, 48000, 4800, 'NONE', 'PCM'))
        w.writeframes(b'\x00\x10' * 4800)
    return path


@pytest.mark.parametrize('controls', [
    {'sample_rate': 48000.0}, {'sample_rate': True}, {'sample_rate': '48000'},
    {'pan': float('nan')}, {'gain': -1}, {'effects': (None,)},
    {'effects': (Effect('highpass', (('frequency', 20000),)),), 'sample_rate': 7999},
    {'expected_identity': ('wrong',)},
])
def test_refused_voice_before_destination(tmp_path, monkeypatch, controls):
    source = pcm(tmp_path / 'source.wav')
    output = tmp_path / 'not-created' / 'voice.wav'
    def unexpected_native(*args, **kwargs):
        pytest.fail('Invalid voice controls reached native processing')
    monkeypatch.setattr(dsp, 'run_ffmpeg', unexpected_native)
    with pytest.raises((ValueError, RuntimeError)):
        dsp.process_voice(source, output, ffmpeg=None, **controls)
    assert not output.parent.exists()


@pytest.mark.parametrize('phase', ['entry', 'stat', 'source_probe', 'native_return', 'output_probe', 'lease_exit'])
def test_stop_voice_at_next_boundary(tmp_path, monkeypatch, phase):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('Native FFmpeg is unavailable')
    source = pcm(tmp_path / 'source.wav')
    output = tmp_path / 'out' / 'voice.wav'
    original_hash = sha256(source.read_bytes()).digest()
    stopped = phase == 'entry'
    events = ['entry'] if stopped else []

    def mark(name):
        nonlocal stopped
        events.append(name)
        if name == phase:
            stopped = True

    original_stat = dsp.regular_file
    def regular(path):
        r = original_stat(path)
        mark('stat' if 'stat' not in events else 'source_recheck')
        return r

    original_dest = dsp._destination
    def destination(path):
        r = original_dest(path)
        mark('destination')
        return r

    original_probe = dsp.wav_info
    def probe(path, **kwargs):
        r = original_probe(path, **kwargs)
        mark('source_probe' if Path(path) == source else 'output_probe')
        return r

    original_native = dsp.run_ffmpeg
    def native(*args, **kwargs):
        r = original_native(*args, **kwargs)
        mark('native_return')
        return r

    original_reader = dsp.verified_reader
    @contextmanager
    def reader(path, **kwargs):
        # wav_info also uses verified_reader. Only the outer explicitly bound
        # source lease is the operation's publication barrier.
        outer = Path(path) == source and kwargs.get('expected_identity') is not None
        with original_reader(path, **kwargs) as stream:
            yield stream
        if outer and not stopped:
            mark('lease_exit')

    original_publish = dsp.publish_noreplace
    def publish(*args, **kwargs):
        mark('publication')
        return original_publish(*args, **kwargs)

    monkeypatch.setattr(dsp, 'regular_file', regular)
    monkeypatch.setattr(dsp, '_destination', destination)
    monkeypatch.setattr(dsp, 'wav_info', probe)
    monkeypatch.setattr(dsp, 'run_ffmpeg', native)
    monkeypatch.setattr(dsp, 'verified_reader', reader)
    monkeypatch.setattr(dsp, 'publish_noreplace', publish)
    with pytest.raises(RenderCancelled):
        dsp.process_voice(source, output, ffmpeg=ffmpeg, cancelled=lambda: stopped)
    assert events[-1] == phase, events
    assert not output.exists()
    assert not list(output.parent.glob('.process-*'))
    assert sha256(source.read_bytes()).digest() == original_hash


def test_refused_final_source_lease_never_publishes(tmp_path, monkeypatch):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('Native FFmpeg is unavailable')
    source = pcm(tmp_path / 'source.wav')
    output = tmp_path / 'out' / 'voice.wav'
    original_reader = dsp.verified_reader
    @contextmanager
    def refused(path, **kwargs):
        with original_reader(path, **kwargs) as stream:
            yield stream
        if Path(path) == source and kwargs.get('expected_identity') is not None:
            raise RuntimeError('Source lease final validation refused')
    monkeypatch.setattr(dsp, 'verified_reader', refused)
    with pytest.raises(RuntimeError, match='lease final validation refused'):
        dsp.process_voice(source, output, ffmpeg=ffmpeg)
    assert not output.exists()
    assert not list(output.parent.glob('.process-*'))


def test_voice_success(tmp_path):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('Native FFmpeg is unavailable')
    source = pcm(tmp_path / 'source.wav')
    output = tmp_path / 'voice.wav'
    assert dsp.process_voice(source, output, ffmpeg=ffmpeg) == output
    info = dsp.wav_info(output)
    assert (info.frames, info.rate, info.channels) == (4800, 48000, 2)
