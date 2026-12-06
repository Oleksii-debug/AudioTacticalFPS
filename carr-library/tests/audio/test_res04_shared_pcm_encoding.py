"""Exercise the shared reference parser against the strict studio paths and native exports."""
from array import array
import hashlib
import math
import shutil
import subprocess
import sys
import wave

import pytest
from carr_library.audio import ffmpeg as audio
from carr_library.audio.models import Effect, SAMPLE_RATES


@pytest.fixture
def binary():
    value = shutil.which('ffmpeg')
    if not value:
        pytest.skip('Native FFmpeg required')
    return value


def pcm(path, rate, channels, frames, width=2):
    if width == 2:
        values = array('h', (round(24576 * math.sin(2 * math.pi * 500 * i / rate))
                             for i in range(frames) for _ in range(channels)))
        if sys.byteorder != 'little':
            values.byteswap()
        data = values.tobytes()
    else:
        data = (b'\x80' if width == 1 else b'\x00' * width) * frames * channels
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, width, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(data)
    return path


def digest(path):
    return hashlib.sha256(path.read_bytes()).digest()


def decode(binary, path):
    return subprocess.run([binary, '-hide_banner', '-nostdin', '-loglevel', 'error',
                           '-i', str(path), '-map', '0:a:0', '-f', 's16le', '-c:a', 'pcm_s16le', '-'],
                          check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=20).stdout


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('channels', (1, 2))
@pytest.mark.parametrize('frames', (1, 257))
@pytest.mark.parametrize('width', (1, 3, 4))
@pytest.mark.parametrize('route', ('voice', 'encode'))
def test_reference_width_does_not_expand_studio_admission(tmp_path, rate, channels, frames, width, route):
    source = pcm(tmp_path/'reference.wav', rate, channels, frames, width)
    original = digest(source)
    info = audio.wav_info(source, allowed_sample_widths=(1, 2, 3, 4))
    assert (info.rate, info.channels, info.frames, info.data_size) == (rate, channels, frames, frames*channels*width)
    output = tmp_path/('result.wav' if route == 'voice' else 'result.flac')
    # The strict studio validator must reject before any external encoder invocation.
    with pytest.raises(ValueError, match='PCM16'):
        if route == 'voice':
            audio.process_voice(source, output, ffmpeg='must-not-run', sample_rate=rate)
        else:
            audio.transcode(source, output, ffmpeg='must-not-run', format='flac')
    assert not output.exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ['reference.wav']
    assert digest(source) == original


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('channels', (1, 2))
@pytest.mark.parametrize('frames', (1, 257, 8001))
def test_limited_pcm_remains_exact_in_lossless_listening_copy(tmp_path, binary, rate, channels, frames):
    source = pcm(tmp_path/'source.wav', rate, channels, frames)
    original = digest(source)
    limited = tmp_path/'limited.wav'
    flac = tmp_path/'limited.flac'
    limiter = Effect('limiter', (('ceiling_db', -12), ('attack_ms', .1)))
    assert audio.limiter_cache_identity((limiter,)) == {'limiter_revision': 1}
    audio.process_voice(source, limited, ffmpeg=binary, sample_rate=rate, pan=-1, effects=(limiter,))
    info = audio.wav_info(limited)
    assert (info.rate, info.channels, info.frames) == (rate, 2, frames)
    raw = decode(binary, limited)
    values = array('h', raw)
    if sys.byteorder != 'little':
        values.byteswap()
    assert len(values) == frames*2
    assert all(v == 0 for v in values[1::2])
    assert max(map(abs, values)) <= round(32768*10**(-12/20)) + 1
    unchanged = digest(limited)
    audio.transcode(limited, flac, ffmpeg=binary, format='flac', gain_db=0)
    assert decode(binary, flac) == raw
    assert digest(source) == original and digest(limited) == unchanged


@pytest.mark.parametrize('rate', (16000, 44100, 48000))
@pytest.mark.parametrize('channels', (1, 2))
@pytest.mark.parametrize('fmt', ('mp3', 'opus'))
@pytest.mark.parametrize('gain', (-1, -6))
def test_listening_copy_gain_is_independent_of_master(tmp_path, binary, rate, channels, fmt, gain):
    source = pcm(tmp_path/'source.wav', rate, channels, rate)
    original = digest(source)
    plain = tmp_path/('plain.'+fmt)
    lower = tmp_path/('lower.'+fmt)
    audio.transcode(source, plain, ffmpeg=binary, format=fmt)
    audio.transcode(source, lower, ffmpeg=binary, format=fmt, gain_db=gain)
    def rms(path):
        values = array('h', decode(binary, path))
        if sys.byteorder != 'little':
            values.byteswap()
        # Avoid encoder edge transients and compare the middle half.
        values = values[len(values)//4:3*len(values)//4]
        return math.sqrt(sum(x*x for x in values)/len(values))
    assert abs(20*math.log10(rms(lower)/rms(plain))-gain) < .35
    assert digest(source) == original
