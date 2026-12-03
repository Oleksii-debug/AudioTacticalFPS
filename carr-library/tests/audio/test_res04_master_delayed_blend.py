"""A delayed wet chain must not silence or shift a partial dry/wet master."""
from array import array
from hashlib import sha256
import random
import shutil
import sys
import wave

import pytest
from carr_library.audio import ffmpeg as audio
from carr_library.audio.mastering import process_master
from carr_library.audio.models import Effect, SAMPLE_RATES


@pytest.fixture
def binary():
    value = shutil.which('ffmpeg')
    if not value:
        pytest.skip('Native FFmpeg required')
    return value


def pcm(path, rate, frames):
    rng = random.Random(147)
    values = array('h', (rng.randint(-9000, 9000) for _ in range(frames * 2)))
    raw = values[:]
    if sys.byteorder != 'little':
        raw.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(raw.tobytes())
    return values


def read_pcm(path, rate, frames):
    info = audio.wav_info(path)
    assert (info.frames, info.rate, info.channels) == (frames, rate, 2)
    with path.open('rb') as stream:
        stream.seek(info.data_offset)
        raw = stream.read(info.data_size)
    assert len(raw) == frames * 4
    values = array('h', raw)
    if sys.byteorder != 'little':
        values.byteswap()
    return values


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('frames', (1, 17, 257, 1023, 1024, 1025))
@pytest.mark.parametrize('mix', (.25, .5, .75))
@pytest.mark.parametrize('gain_db', (-12, 3))
def test_delayed_wet_master_is_a_linear_frame_aligned_blend(tmp_path, binary, rate, frames, mix, gain_db):
    source = tmp_path/'source.wav'
    expected_dry = pcm(source, rate, frames)
    digest = sha256(source.read_bytes()).digest()
    # Near-zero denoising still buffers samples; the gain distinguishes wet from dry.
    effects = (Effect('denoise', (('reduction_db', .01), ('floor_db', -80))),
               Effect('gain', (('gain_db', gain_db),)))
    wet, mixed = tmp_path/'wet.wav', tmp_path/'mixed.wav'
    process_master(source, wet, ffmpeg=binary, effects=effects, mix=1)
    process_master(source, mixed, ffmpeg=binary, effects=effects, mix=mix)
    expected_wet = read_pcm(wet, rate, frames)
    actual = read_pcm(mixed, rate, frames)
    assert max(map(abs, expected_wet)) > 0
    assert max(abs(a - round(d*(1-mix) + w*mix))
               for a,d,w in zip(actual, expected_dry, expected_wet)) <= 2
    assert sha256(source.read_bytes()).digest() == digest
