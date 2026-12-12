"""Measure three manually composed voice treatments; not speech quality or presets UI."""
from array import array
import hashlib
import math
import shutil
import subprocess
import sys
import wave

import pytest
from carr_library.audio.ffmpeg import process_voice, wav_info
from carr_library.audio.models import Effect


def effect(kind, **values):
    return Effect(kind, tuple(values.items()))


def write_signal(path, rate):
    # Three separated bins exercise low/mid/high response without a speech model.
    tones = (100, 1000, 3500)
    pcm = array('h', (round(sum(1200 * math.sin(2*math.pi*f*i/rate) for f in tones))
                      for i in range(rate)))
    if sys.byteorder != 'little':
        pcm.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, rate, rate, 'NONE', 'not compressed'))
        stream.writeframes(pcm.tobytes())


def read_pcm16(path, ffmpeg):
    # Python 3.11 wave cannot read WAVE_FORMAT_EXTENSIBLE (e.g. 96 kHz).
    # Verify the original geometry before independent PCM decoding; never
    # request channel conversion or resampling, which could hide a defect.
    info = wav_info(path)
    result = subprocess.run([
        ffmpeg, '-hide_banner', '-loglevel', 'error', '-f', 'wav', '-i', str(path),
        '-map', '0:a:0', '-c:a', 'pcm_s16le', '-f', 's16le', 'pipe:1'],
        capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr.decode(errors='replace')
    assert len(result.stdout) == info.frames * info.channels * 2
    pcm = array('h', result.stdout)
    if sys.byteorder != 'little':
        pcm.byteswap()
    return pcm


def read_left(path, ffmpeg):
    pcm = read_pcm16(path, ffmpeg)
    assert all(v == 0 for v in pcm[1::2])
    return pcm[::2]


def amplitude(samples, rate, hz):
    # A 0.4 s steady interval contains integer cycles at all three frequencies.
    start, count = rate//2, 2*rate//5
    omega = 2*math.pi*hz/rate
    window = samples[start:start+count]
    return 2*math.hypot(sum(v*math.sin(omega*i) for i, v in enumerate(window)),
                        sum(v*math.cos(omega*i) for i, v in enumerate(window)))/count


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('mode', ['close', 'distant', 'telephone'])
def test_manual_voice_treatment(tmp_path, rate, mode):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('Local FFmpeg is unavailable')
    source = tmp_path / 'voice.wav'
    dry, wet = tmp_path / 'dry.wav', tmp_path / 'wet.wav'
    write_signal(source, rate)
    original = hashlib.sha256(source.read_bytes()).digest()
    chains = {
        'close': (effect('lowshelf', frequency=200, gain_db=6), effect('gain', gain_db=3)),
        'distant': (effect('gain', gain_db=-12), effect('lowpass', frequency=1800),
                    effect('reverb', room_ms=40, mix=.3, decay=.5)),
        'telephone': (effect('highpass', frequency=300), effect('highpass', frequency=300),
                      effect('lowpass', frequency=2700), effect('lowpass', frequency=2700)),
    }
    process_voice(source, dry, ffmpeg=ffmpeg, sample_rate=rate, pan=-1)
    process_voice(source, wet, ffmpeg=ffmpeg, sample_rate=rate, pan=-1, effects=chains[mode])
    baseline, processed = read_left(dry, ffmpeg), read_left(wet, ffmpeg)
    dry_info, wet_info = wav_info(dry), wav_info(wet)
    assert (dry_info.rate, dry_info.channels, dry_info.frames) == (rate, 2, rate)
    assert (wet_info.rate, wet_info.channels) == (rate, 2)
    gains = [20*math.log10(amplitude(processed, rate, hz)/amplitude(baseline, rate, hz))
             for hz in (100, 1000, 3500)]
    if mode == 'close':
        assert wet_info.frames == rate
        assert gains[0] > 6 and 2.5 < gains[1] < 3.5 and 2.5 < gains[2] < 3.5
    elif mode == 'distant':
        assert wet_info.frames > rate and wet_info.frames <= rate + math.ceil(.125*rate)
        assert any(processed[rate:])
        assert max(gains) < -8 and gains[2] < gains[1]-6
    else:
        assert wet_info.frames == rate
        assert gains[0] < -30 and abs(gains[1]) < 2 and gains[2] < -8
    assert max(map(abs, processed)) < 20000
    assert hashlib.sha256(source.read_bytes()).digest() == original
    print(rate, mode, 'frames', wet_info.frames, 'gains dB', *(round(v, 2) for v in gains))


# Numerical constant-power pan on a nonstationary mono source, no listening claim.
@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('pan', [-1., -.5, 0., .5, 1.])
def test_constant_power_pan_pcm(tmp_path, rate, pan):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('Local FFmpeg is unavailable')
    source, output = tmp_path / 'mono.wav', tmp_path / 'pan.wav'
    frames = rate // 10 + 37
    values = [((i * 131) % 16001) - 8000 for i in range(frames)]
    pcm = array('h', values)
    if sys.byteorder != 'little':
        pcm.byteswap()
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(pcm.tobytes())
    original = hashlib.sha256(source.read_bytes()).digest()
    process_voice(source, output, ffmpeg=ffmpeg, sample_rate=rate, pan=pan, gain=.5)
    info = wav_info(output)
    assert (info.rate, info.channels, info.frames) == (rate, 2, frames)
    actual = read_pcm16(output, ffmpeg)
    assert len(actual) == 2 * frames
    gains = (math.sqrt((1 - pan) / 2) * .5, math.sqrt((1 + pan) / 2) * .5)
    input_energy = sum(v*v for v in values)
    for channel, gain in enumerate(gains):
        samples = actual[channel::2]
        if gain == 0:
            assert not any(samples)
        else:
            assert max(abs(v - s * gain) for v, s in zip(samples, values)) <= 2
        assert sum(v*v for v in samples) / input_energy == pytest.approx(gain*gain, abs=.0001)
    assert sum(v*v for v in actual) / input_energy == pytest.approx(.25, abs=.0002)
    assert hashlib.sha256(source.read_bytes()).digest() == original
