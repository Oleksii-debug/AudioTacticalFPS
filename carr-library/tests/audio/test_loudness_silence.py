"""Loudness DSP must preserve digital silence and independent stereo channels."""
from array import array
import math
from pathlib import Path
import shutil
import sys
import wave

import pytest
from carr_library.audio import ffmpeg as audio
from carr_library.audio.mastering import process_master
from carr_library.audio.models import Effect


def pcm(path, rate, *, silent=False, frames=None):
    frames = frames if frames is not None else rate * 2
    samples = array('h')
    for i in range(frames):
        amplitude = 0 if silent else 5000
        samples.extend((round(amplitude * math.sin(2 * math.pi * 220 * i / rate)),
                        round(amplitude * math.sin(2 * math.pi * 331 * i / rate))))
    if sys.byteorder != 'little':
        samples.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, rate, 0, 'NONE', ''))
        stream.writeframes(samples.tobytes())
    return path


def samples(path):
    with wave.open(str(path), 'rb') as stream:
        shape = stream.getnframes(), stream.getframerate(), stream.getnchannels()
        values = array('h', stream.readframes(stream.getnframes()))
    if sys.byteorder != 'little':
        values.byteswap()
    return shape, values


@pytest.fixture
def binary():
    path = shutil.which('ffmpeg')
    if not path:
        pytest.skip('Requires installed FFmpeg')
    return Path(path)


@pytest.mark.parametrize('rate', [24000, 48000])
@pytest.mark.parametrize('route', ['master', 'role'])
@pytest.mark.parametrize('mix', [0.5, 1.0])
def test_loudness_keeps_digital_silence(tmp_path, binary, rate, route, mix):
    source = pcm(tmp_path / 'silence.wav', rate, silent=True)
    output = tmp_path / 'output.wav'
    original = source.read_bytes()
    effects = (Effect('loudness'),)
    if route == 'master':
        process_master(source, output, ffmpeg=binary, effects=effects, mix=mix)
    else:
        audio.process_voice(source, output, ffmpeg=binary, effects=effects, sample_rate=rate, gain=mix)
    shape, values = samples(output)
    assert shape == (rate * 2, rate, 2)
    assert max(map(abs, values)) == 0
    assert source.read_bytes() == original


@pytest.mark.parametrize('rate', [24000, 48000])
def test_loudness_preserves_independent_stereo_channels(tmp_path, binary, rate):
    source = pcm(tmp_path / 'stereo.wav', rate)
    output = tmp_path / 'output.wav'
    process_master(source, output, ffmpeg=binary, effects=(Effect('loudness'),))
    shape, values = samples(output)
    assert shape == (rate * 2, rate, 2)
    assert max(map(abs, values)) > 100
    assert sum(a != b for a, b in zip(values[::2], values[1::2])) > rate


def test_loudness_after_muted_role(tmp_path, binary):
    source = pcm(tmp_path / 'tone.wav', 24000)
    output = tmp_path / 'output.wav'
    audio.process_voice(source, output, ffmpeg=binary, effects=(Effect('loudness'),), sample_rate=24000, gain=0)
    shape, values = samples(output)
    assert shape == (48000, 24000, 2)
    assert max(map(abs, values)) == 0


def test_loudness_revision_only_for_enabled_effect():
    assert audio.loudness_cache_identity(()) == {}
    assert audio.loudness_cache_identity((Effect('gain'), Effect('loudness', enabled=False))) == {}
    assert audio.loudness_cache_identity(iter((Effect('gain'), Effect('loudness')))) == {
        'loudness_revision': audio.LOUDNESS_REVISION}
