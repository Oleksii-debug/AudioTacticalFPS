"""Short fixed-timeline voice inputs share the already bounded clip resampler."""
from array import array
from hashlib import sha256
import shutil
import sys
import wave

import pytest
from carr_library.audio import ffmpeg as audio
from carr_library.audio.clip_audio import process_clip
from carr_library.audio.models import Clip, Effect, SAMPLE_RATES


@pytest.fixture
def binary():
    value = shutil.which('ffmpeg')
    if not value:
        pytest.skip('Native FFmpeg required')
    return value


def write(path, rate, frames):
    values = array('h', (8000+i%193 for i in range(frames)))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(values.tobytes())


def read(path):
    info = audio.wav_info(path)
    with path.open('rb') as stream:
        stream.seek(info.data_offset)
        raw = stream.read(info.data_size)
    assert len(raw) == info.data_size
    result = array('h', raw)
    if sys.byteorder != 'little':
        result.byteswap()
    return result


PAIRS = [(source, target) for source in SAMPLE_RATES for target in SAMPLE_RATES if source != target]

@pytest.mark.parametrize('source_rate,target_rate', PAIRS)
@pytest.mark.parametrize('frames', (1, 17, 63))
def test_short_voice_matches_exact_positioned_clip(tmp_path, binary, source_rate, target_rate, frames):
    source, voice, clip = (tmp_path/(name+'.wav') for name in ('source', 'voice', 'clip'))
    write(source, source_rate, frames)
    original = sha256(source.read_bytes()).digest()
    expected = max(1, round(frames * target_rate / source_rate))
    audio.process_voice(source, voice, ffmpeg=binary, sample_rate=target_rate, pan=-1)
    process_clip(source, clip, Clip('clip', source.name, pan=-1), ffmpeg=binary, sample_rate=target_rate)
    info = audio.wav_info(voice)
    assert (info.frames, info.rate, info.channels) == (expected, target_rate, 2)
    a, b = read(voice), read(clip)
    assert len(a) == len(b) == expected*2
    assert all(v == 0 for v in a[1::2])
    assert any(v != 0 for v in a[::2])
    assert max(abs(x-y) for x,y in zip(a,b)) <= 2
    assert sha256(source.read_bytes()).digest() == original


@pytest.mark.parametrize('source_rate', (11025, 32000, 44101, 88200, 192000))
@pytest.mark.parametrize('target_rate', (8000, 48000, 96000))
@pytest.mark.parametrize('mode', ('gain', 'denoise', 'bypass'))
def test_short_voice_fixed_effects_keep_geometry(tmp_path, binary, source_rate, target_rate, mode):
    source, result = tmp_path/'source.wav', tmp_path/'result.wav'
    frames = 17
    write(source, source_rate, frames)
    effects = {'gain': (Effect('gain', (('gain_db', -6),)),),
               'denoise': (Effect('denoise', (('reduction_db', .01), ('floor_db', -80))),),
               'bypass': (Effect('tempo', (('factor', 2),), enabled=False),)}[mode]
    audio.process_voice(source, result, ffmpeg=binary, sample_rate=target_rate, pan=-1, effects=effects)
    expected = max(1, round(frames * target_rate / source_rate))
    info = audio.wav_info(result)
    assert (info.frames, info.rate, info.channels) == (expected, target_rate, 2)
    assert any(read(result)[::2])
    assert audio.short_voice_resample_cache_identity(source_rate, frames, target_rate, effects) == {
        'short_voice_resample_revision': 1}


def test_short_resample_identity_does_not_change_long_or_variable_timing():
    assert audio.short_voice_resample_cache_identity(48000, 17, 48000) == {}
    assert audio.short_voice_resample_cache_identity(48000, 10000, 8000) == {}
    assert audio.short_voice_resample_cache_identity(48000, 17, 8000, (Effect('tempo', (('factor', 2),)),)) == {}
    assert audio.short_voice_resample_cache_identity(48000, 17, 8000, (Effect('tempo'),)) == {
        'short_voice_resample_revision': 1}
    assert audio.short_voice_resample_cache_identity(48000, 17, 8000) == {'short_voice_resample_revision': 1}


@pytest.mark.parametrize('source_rate,target_rate', ((8000, 48000), (48000, 8000),
                                                      (16000, 48000), (48000, 16000)))
@pytest.mark.parametrize('frames', (1, 7, 17, 31))
@pytest.mark.parametrize('effect', (Effect('tempo'), Effect('tempo', (('factor', 1),)),
                                    Effect('pitch'), Effect('pitch', (('semitones', 0),))))
def test_short_neutral_timing_matches_dry_route(tmp_path, binary, source_rate, target_rate, frames, effect):
    source, dry, neutral = (tmp_path/(name+'.wav') for name in ('source', 'dry', 'neutral'))
    write(source, source_rate, frames)
    original = sha256(source.read_bytes()).digest()
    audio.process_voice(source, dry, ffmpeg=binary, sample_rate=target_rate, pan=-1)
    audio.process_voice(source, neutral, ffmpeg=binary, sample_rate=target_rate, pan=-1, effects=(effect,))
    info = audio.wav_info(neutral)
    expected = max(1, round(frames * target_rate / source_rate))
    assert (info.frames, info.rate, info.channels) == (expected, target_rate, 2)
    assert read(dry) == read(neutral)
    assert any(read(neutral)[::2]) and not any(read(neutral)[1::2])
    assert audio.short_voice_resample_cache_identity(source_rate, frames, target_rate, (effect,)) == {
        'short_voice_resample_revision': 1}
    assert sha256(source.read_bytes()).digest() == original


@pytest.mark.parametrize('effects', ((Effect('tempo'), Effect('reverb')),
                                     (Effect('pitch'), Effect('pitch', (('semitones', 1),))),
                                     (Effect('tempo'), Effect('tempo', (('factor', .75),)))))
def test_neutral_does_not_hide_variable_duration_effect(effects):
    assert audio.short_voice_resample_cache_identity(8000, 7, 48000, effects) == {}


@pytest.mark.parametrize('fixed', (Effect('gain'), Effect('denoise')))
def test_neutral_with_fixed_timeline_effect_retains_resample_identity(fixed):
    assert audio.short_voice_resample_cache_identity(8000, 7, 48000, (Effect('tempo'), fixed)) == {
        'short_voice_resample_revision': 1}
