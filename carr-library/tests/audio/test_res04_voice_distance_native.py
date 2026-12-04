"""Measure three manually composed voice treatments; not speech quality or presets UI."""
from array import array
import hashlib
import math
import shutil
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


def read_left(path):
    with wave.open(str(path), 'rb') as stream:
        pcm = array('h', stream.readframes(stream.getnframes()))
    if sys.byteorder != 'little':
        pcm.byteswap()
    assert all(v == 0 for v in pcm[1::2])
    return pcm[::2]


def amplitude(samples, rate, hz):
    # A 0.4 s steady interval contains integer cycles at all three frequencies.
    start, count = rate//2, 2*rate//5
    omega = 2*math.pi*hz/rate
    window = samples[start:start+count]
    return 2*math.hypot(sum(v*math.sin(omega*i) for i, v in enumerate(window)),
                        sum(v*math.cos(omega*i) for i, v in enumerate(window)))/count


@pytest.mark.parametrize('rate', [8000, 16000, 48000])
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
    baseline, processed = read_left(dry), read_left(wet)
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
