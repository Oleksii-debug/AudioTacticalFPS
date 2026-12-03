"""Denoising must retain the programme timeline, including the first/last frame."""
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


def write_pcm(path, rate, channels, frames, amplitude=12000):
    rng = random.Random(42019)
    samples = array('h', (rng.choice((-1, 1)) * rng.randint(amplitude//2, amplitude)
                          for _ in range(frames*channels)))
    raw = samples[:]
    if sys.byteorder != 'little':
        raw.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(raw.tobytes())
    return samples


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


def render(route, source, output, rate, effects, binary):
    if route.startswith('master'):
        process_master(source, output, ffmpeg=binary, effects=effects,
                       mix=.5 if route == 'master-half' else 1)
    else:
        audio.process_voice(source, output, ffmpeg=binary, sample_rate=rate,
                            effects=effects, pan=-1)


def relative_error(actual, reference):
    return (sum((a-b)**2 for a, b in zip(actual, reference)) /
            max(1, sum(b*b for b in reference)))**.5


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('frames', (1, 17, 257, 1025, 12013))
@pytest.mark.parametrize('route', ('master', 'master-half', 'voice-mono', 'voice-stereo'))
def test_denoise_preserves_first_last_and_middle_frames(tmp_path, binary, rate, frames, route):
    source = tmp_path/'source.wav'
    write_pcm(source, rate, 1 if route == 'voice-mono' else 2, frames)
    original = sha256(source.read_bytes()).digest()
    reference, result = tmp_path/'reference.wav', tmp_path/'result.wav'
    render(route, source, reference, rate, (), binary)
    denoise = Effect('denoise', (('reduction_db', .01), ('floor_db', -80)))
    render(route, source, result, rate, (denoise,), binary)
    info = audio.wav_info(result)
    assert (info.frames, info.rate, info.channels) == (frames, rate, 2)
    expected, actual = read_pcm(reference), read_pcm(result)
    assert len(actual) == len(expected) == frames*2
    # Near-zero requested noise reduction must not shift/delete audible samples.
    assert relative_error(actual, expected) < .02
    assert max(abs(a-b) for a,b in zip(actual[:2], expected[:2])) <= 64
    assert max(abs(a-b) for a,b in zip(actual[-2:], expected[-2:])) <= 64
    assert sha256(source.read_bytes()).digest() == original


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('route', ('master', 'voice-mono'))
def test_denoise_repeat_and_bypass(tmp_path, binary, rate, route):
    source = tmp_path/'source.wav'
    frames = rate//80+3
    write_pcm(source, rate, 1 if route == 'voice-mono' else 2, frames)
    effect = Effect('denoise', (('reduction_db', .01), ('floor_db', -80)))
    bypass = Effect('denoise', effect.parameters, enabled=False)
    reference, disabled, repeated = (tmp_path/(name+'.wav') for name in ('ref','disabled','repeated'))
    render(route, source, reference, rate, (), binary)
    render(route, source, disabled, rate, (bypass,), binary)
    render(route, source, repeated, rate, (effect, effect), binary)
    assert read_pcm(disabled) == read_pcm(reference)
    assert audio.wav_info(repeated).frames == frames
    assert relative_error(read_pcm(repeated), read_pcm(reference)) < .025


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('reduction', (10, 30))
def test_denoise_still_reduces_low_level_noise(tmp_path, binary, rate, reduction):
    source = tmp_path/'noise.wav'
    frames = rate
    write_pcm(source, rate, 2, frames, amplitude=30)
    reference, result = tmp_path/'ref.wav', tmp_path/'result.wav'
    render('master', source, reference, rate, (), binary)
    effect = Effect('denoise', (('reduction_db', reduction), ('floor_db', -20)))
    render('master', source, result, rate, (effect,), binary)
    assert audio.wav_info(result).frames == frames
    # Measured reduction on the middle half, independent of edge transients.
    before, after = read_pcm(reference)[frames//2:3*frames//2], read_pcm(result)[frames//2:3*frames//2]
    assert sum(a*a for a in after) < .65 * sum(b*b for b in before)


def test_denoise_cache_revision_only_for_enabled_effect():
    effect = Effect('denoise')
    disabled = Effect('denoise', enabled=False)
    other = Effect('gain')
    assert audio.denoise_cache_identity(()) == {}
    assert audio.denoise_cache_identity((disabled, other)) == {}
    assert audio.denoise_cache_identity((other, effect)) == {'denoise_revision': 1}


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('route', ('master', 'voice-mono'))
@pytest.mark.parametrize('frames', (257, 48013))
def test_denoise_after_rate_changing_loudnorm(tmp_path, binary, rate, route, frames):
    source = tmp_path/'source.wav'
    write_pcm(source, rate, 1 if route == 'voice-mono' else 2, frames)
    loudness = Effect('loudness', (('target_lufs', -25),))
    gain = Effect('gain')  # Avoid the terminal-loudness-only correction path.
    denoise = Effect('denoise', (('reduction_db', .01), ('floor_db', -80)))
    reference, result = tmp_path/'ref.wav', tmp_path/'result.wav'
    render(route, source, reference, rate, (loudness, gain), binary)
    render(route, source, result, rate, (loudness, denoise, gain), binary)
    expected, actual = read_pcm(reference), read_pcm(result)
    assert len(actual) == len(expected) == frames*2
    assert relative_error(actual, expected) < .10


@pytest.mark.parametrize('rate', (11025, 32000, 44101, 88200, 192000))
def test_denoise_at_other_admitted_input_rates(tmp_path, binary, rate):
    frames = 7001
    source = tmp_path/'source.wav'
    write_pcm(source, rate, 1, frames)
    reference, result = tmp_path/'ref.wav', tmp_path/'result.wav'
    effect = Effect('denoise', (('reduction_db', .01), ('floor_db', -80)))
    for path, effects in ((reference, ()), (result, (effect,))):
        audio.process_voice(source, path, ffmpeg=binary, sample_rate=48000, effects=effects, pan=-1)
    expected, actual = read_pcm(reference), read_pcm(result)
    assert len(actual) == len(expected)
    assert relative_error(actual, expected) < .02


@pytest.mark.parametrize('rate', (11025, 32000, 44101, 88200, 192000))
@pytest.mark.parametrize('frames', (1, 17))
def test_denoise_filter_at_short_nonstandard_rates(tmp_path, binary, rate, frames):
    source, result = tmp_path/'source.wav', tmp_path/'result.wav'
    expected = write_pcm(source, rate, 1, frames)
    effect = Effect('denoise', (('reduction_db', .01), ('floor_db', -80)))
    audio.run_ffmpeg(binary, ['-protocol_whitelist', 'file', '-f', 'wav', '-i', str(source),
        '-af', ','.join(audio.effect_filters((effect,), sample_rate=rate)),
        '-ar', str(rate), '-ac', '1', '-c:a', 'pcm_s16le', '-f', 'wav', '-n', str(result)])
    assert audio.wav_info(result).frames == frames
    assert relative_error(read_pcm(result), expected) < .02


@pytest.mark.parametrize('rate', SAMPLE_RATES)
def test_denoise_zero_wet_master_is_identical(tmp_path, binary, rate):
    source, reference, result = (tmp_path/(name+'.wav') for name in ('source','ref','result'))
    write_pcm(source, rate, 2, 17)
    process_master(source, reference, ffmpeg=binary, effects=(), mix=0)
    process_master(source, result, ffmpeg=binary,
                   effects=(Effect('denoise', (('reduction_db', 48),)),), mix=0)
    assert read_pcm(result) == read_pcm(reference)
