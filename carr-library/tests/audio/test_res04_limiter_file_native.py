"""Exercise the voice and master WAV boundaries, not a physical audio device."""
from array import array
import hashlib
import shutil
import sys
import wave

import pytest
from carr_library.audio.ffmpeg import process_voice, wav_info
from carr_library.audio.mastering import process_master
from carr_library.audio.models import Effect


def write_pcm(path, rate, channels, frames):
    pcm = array('h', (value for i in range(frames) for value in
                      ([26214 if i % 2 == 0 else -26214] * channels)))
    if sys.byteorder != 'little':
        pcm.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(pcm.tobytes())


def read_pcm(path):
    info = audio.wav_info(path)
    with path.open('rb') as stream:
        stream.seek(info.data_offset)
        raw = stream.read(info.data_size)
    assert len(raw) == info.data_size
    result = array('h', raw)
    if sys.byteorder != 'little':
        result.byteswap()
    return result


@pytest.mark.parametrize('frames', [1, 257, 8001])
@pytest.mark.parametrize('mode', ['voice', 'master'])
def test_minimum_attack_wav_pipeline(tmp_path, frames, mode):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('Local FFmpeg is unavailable')
    source = tmp_path / 'source.wav'
    output = tmp_path / 'result.wav'
    channels = 1 if mode == 'voice' else 2
    write_pcm(source, 8000, channels, frames)
    original = hashlib.sha256(source.read_bytes()).digest()
    limiter = Effect('limiter', (('ceiling_db', -12), ('attack_ms', .1)))
    if mode == 'voice':
        process_voice(source, output, ffmpeg=ffmpeg, sample_rate=8000,
                      pan=-1, effects=(limiter,))
    else:
        process_master(source, output, ffmpeg=ffmpeg, effects=(limiter,))
    info = wav_info(output)
    assert (info.frames, info.rate, info.channels) == (frames, 8000, 2)
    pcm = read_pcm(output)
    assert len(pcm) == frames * 2
    expected = round(32768 * 10 ** (-12 / 20))
    assert abs(max(map(abs, pcm)) - expected) <= 1
    if mode == 'voice':
        assert all(v == 0 for v in pcm[1::2])
    else:
        assert pcm[::2] == pcm[1::2]
    assert hashlib.sha256(source.read_bytes()).digest() == original
