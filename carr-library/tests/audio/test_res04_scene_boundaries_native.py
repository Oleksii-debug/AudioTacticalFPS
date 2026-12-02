"""Synthetic sample-grid and metering edge cases; no device or listening claim."""
from array import array
import hashlib
import math
import os
from pathlib import Path
import random
import shutil
import sys
import wave

import pytest
from carr_library.audio import ffmpeg as audio


@pytest.fixture(scope='module')
def ffmpeg():
    binary = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is unavailable')
    return Path(binary).absolute()


def write_pcm(path, rate, channels, samples):
    pcm = array('h', samples)
    if sys.byteorder != 'little':
        pcm.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(pcm.tobytes())
    return path


def read_pcm(path, rate, frames, channels=2):
    info = audio.wav_info(path)
    assert (info.rate, info.frames, info.channels) == (rate, frames, channels)
    with path.open('rb') as stream:
        stream.seek(info.data_offset)
        pcm = stream.read(info.data_size)
    assert len(pcm) == frames * channels * 2
    samples = array('h', pcm)
    if sys.byteorder != 'little':
        samples.byteswap()
    return samples


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize('rate', [8000, 48000, 192000])
@pytest.mark.parametrize('frames', [1, 7, 257, 1023, 1024, 1025, 4097])
@pytest.mark.parametrize('bed_channels', [1, 2])
def test_scene_zero_music_gain_is_exact_dry_pcm(tmp_path, ffmpeg, rate, frames, bed_channels):
    # Full-range nonidentical stereo samples also exercise limiter latency.
    rng = random.Random(243)
    voice = write_pcm(tmp_path/'voice.wav', rate, 2,
                      (rng.randrange(-32768, 32768) for _ in range(2*frames)))
    music = write_pcm(tmp_path/'bed.wav', rate, bed_channels,
                      (rng.randrange(-32768, 32768) for _ in range(bed_channels*frames)))
    original = fingerprint(voice), fingerprint(music)
    dry, muted = tmp_path/'dry.wav', tmp_path/'muted.wav'
    audio.mix_scene(voice, None, dry, ffmpeg=ffmpeg)
    audio.mix_scene(voice, music, muted, ffmpeg=ffmpeg, music_gain=0)
    assert read_pcm(dry, rate, frames) == read_pcm(muted, rate, frames)
    assert (fingerprint(voice), fingerprint(music)) == original


@pytest.mark.parametrize('rate', [8000, 48000, 192000])
@pytest.mark.parametrize('frames', [7, 257, 1023, 1024, 1025, 4097])
@pytest.mark.parametrize('bed_channels', [1, 2])
def test_scene_active_music_survives_short_and_partial_blocks(tmp_path, ffmpeg, rate, frames, bed_channels):
    voice = write_pcm(tmp_path/'silence.wav', rate, 2, [0]*(2*frames))
    # Distinct signs detect stereo swaps; mono should be symmetric.
    values = [12000] if bed_channels == 1 else [12000, -6000]
    music = write_pcm(tmp_path/'bed.wav', rate, bed_channels, values*frames)
    original = fingerprint(voice), fingerprint(music)
    result = tmp_path/'master.wav'
    audio.mix_scene(voice, music, result, ffmpeg=ffmpeg, music_gain=.5)
    pcm = read_pcm(result, rate, frames)
    left, right = pcm[::2], pcm[1::2]
    assert max(left) > 1000
    assert min(left) >= 0
    assert left[0] == right[0] == 0
    if bed_channels == 1:
        assert left == right
    else:
        assert min(right) < -500 and max(right) <= 0
    assert (fingerprint(voice), fingerprint(music)) == original


@pytest.mark.parametrize('rate', [8000, 16000, 48000])
def test_true_peak_and_sample_peak_are_distinct(tmp_path, ffmpeg, rate):
    # Fs/4 with a pi/4 phase puts the continuous sine peak between samples.
    source = write_pcm(tmp_path/'intersample.wav', rate, 2,
        (round(.8*32767*math.sin(math.pi*i/2+math.pi/4))
         for i in range(2*rate) for _ in range(2)))
    original = fingerprint(source)
    pcm = audio.measure_peak(source)
    measured = audio.measure_loudness(source, ffmpeg=ffmpeg)
    sample_dbfs = 20*math.log10(pcm['peak'])
    assert pcm['frames'] == 2*rate and pcm['channels'] == 2
    assert not pcm['clipped']
    assert -5.0 < sample_dbfs < -4.8
    assert measured['true_peak_dbfs'] - sample_dbfs > 2.0
    assert math.isfinite(measured['integrated_lufs'])
    assert math.isfinite(measured['loudness_range_lu'])
    assert fingerprint(source) == original
    print(f'{rate}: sample {sample_dbfs:.2f} dBFS, true {measured["true_peak_dbfs"]:.2f} dBTP, '
          f'integrated {measured["integrated_lufs"]:.2f} LUFS')


@pytest.mark.parametrize('rate', [8000, 16000, 48000])
def test_digital_silence_has_no_finite_lufs_or_true_peak(tmp_path, ffmpeg, rate):
    source = write_pcm(tmp_path/'silence.wav', rate, 2, [0]*(4*rate))
    original = fingerprint(source)
    pcm = audio.measure_peak(source)
    measured = audio.measure_loudness(source, ffmpeg=ffmpeg)
    assert pcm['peak'] == 0 and not pcm['clipped']
    assert measured['integrated_lufs'] is None
    assert measured['true_peak_dbfs'] is None
    assert fingerprint(source) == original
