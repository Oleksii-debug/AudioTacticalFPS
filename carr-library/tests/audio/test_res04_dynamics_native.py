"""Measured synthetic DSP contracts, not microphone or listening evidence."""
from array import array
import math
import random
import shutil
import subprocess
import sys

import pytest
from carr_library.audio.ffmpeg import effect_filters
from carr_library.audio.models import Effect


@pytest.fixture(scope='module')
def ffmpeg():
    binary = shutil.which('ffmpeg')
    if binary is None:
        pytest.skip('Local FFmpeg is unavailable')
    return binary


def effect(kind, **params):
    return Effect(kind, tuple(params.items()))


def render(ffmpeg, rate, samples, effects):
    data = array('f', samples)
    if sys.byteorder != 'little':
        data.byteswap()
    graph = ','.join(effect_filters(effects, sample_rate=rate)) or 'anull'
    result = subprocess.run([
        ffmpeg, '-hide_banner', '-loglevel', 'error', '-f', 'f32le', '-ar', str(rate),
        '-ac', '1', '-i', 'pipe:0', '-af', graph, '-ar', str(rate), '-ac', '1',
        '-f', 'f32le', 'pipe:1'], input=data.tobytes(), capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr.decode(errors='replace')
    output = array('f', result.stdout)
    if sys.byteorder != 'little':
        output.byteswap()
    assert output and all(math.isfinite(v) for v in output)
    return output


def tone(rate, hz, amplitude, seconds=3):
    return array('f', (amplitude*math.sin(2*math.pi*hz*i/rate) for i in range(round(rate*seconds))))


def db(value):
    return 20*math.log10(max(value, 1e-12))


def rms(samples, rate, a, b):
    span = samples[round(a*rate):round(b*rate)]
    assert span
    return math.sqrt(sum(v*v for v in span)/len(span))


def amplitude(samples, rate, hz, a, b):
    start, end = round(a*rate), round(b*rate)
    real = sum(samples[i]*math.cos(2*math.pi*hz*i/rate) for i in range(start, end))
    imag = sum(samples[i]*math.sin(2*math.pi*hz*i/rate) for i in range(start, end))
    return 2*math.hypot(real, imag)/(end-start)


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
def test_gate_and_compressor(ffmpeg, rate):
    source = tone(rate, 400, .01, 2) + tone(rate, 400, .4, 2) + tone(rate, 400, .01, 2)
    gate = render(ffmpeg, rate, source, [effect('gate', threshold_db=-25, ratio=8,
                                               reduction_db=-30, attack_ms=5, release_ms=50)])
    comp = render(ffmpeg, rate, source, [effect('compressor', threshold_db=-20, ratio=4,
                                               attack_ms=5, release_ms=50, knee=1)])
    assert len(source) == len(gate) == len(comp)
    for a, b in [(1, 1.8), (5, 5.8)]:
        assert db(rms(gate, rate, a, b)/rms(source, rate, a, b)) < -25
        assert abs(db(rms(comp, rate, a, b)/rms(source, rate, a, b))) < .2
    loud_gate = db(rms(gate, rate, 3, 3.8)/rms(source, rate, 3, 3.8))
    loud_comp = db(rms(comp, rate, 3, 3.8)/rms(source, rate, 3, 3.8))
    print(rate, 'gate quiet/loud', db(rms(gate,rate,1,1.8)/rms(source,rate,1,1.8)), loud_gate,
          'compressor loud', loud_comp)
    assert abs(loud_gate) < .2
    assert -18 < loud_comp < -5
    bypass = render(ffmpeg, rate, source, [Effect('gate', (), False), Effect('compressor', (), False)])
    assert bypass == source


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
def test_equalizer_selectivity(ffmpeg, rate):
    source = array('f', (a+b for a,b in zip(tone(rate, 1000, .1), tone(rate, 200, .1))))
    output = render(ffmpeg, rate, source, [effect('equalizer', frequency=1000, q=4, gain_db=-12)])
    assert len(output) == len(source)
    target = db(amplitude(output,rate,1000,1,2)/amplitude(source,rate,1000,1,2))
    other = db(amplitude(output,rate,200,1,2)/amplitude(source,rate,200,1,2))
    print(rate, 'EQ target/other', target, other)
    assert -12.3 < target < -11.7
    assert abs(other) < 1


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
def test_denoise_reduces_seeded_noise(ffmpeg, rate):
    rng = random.Random(2418)
    noise = array('f', (rng.uniform(-.005,.005) for _ in range(4*rate)))
    speech_proxy = tone(rate, 500, .1, 4)
    source = array('f', (a+b if i >= 2*rate else a for i,(a,b) in enumerate(zip(noise,speech_proxy))))
    output = render(ffmpeg, rate, source, [effect('denoise', reduction_db=24, floor_db=-40)])
    assert len(output) == len(source)
    reduction = db(rms(output,rate,1,1.8)/rms(source,rate,1,1.8))
    retained = db(amplitude(output,rate,500,3,3.8)/amplitude(source,rate,500,3,3.8))
    print(rate, 'denoise noise/tone', reduction, retained)
    assert reduction < -8
    assert abs(retained) < 3


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
def test_deesser_reduces_high_band(ffmpeg, rate):
    low = tone(rate, 300, .08, 4)
    high = tone(rate, rate//3, .4, 4)
    source = array('f', (a+b if i >= 2*rate else a for i,(a,b) in enumerate(zip(low,high))))
    output = render(ffmpeg, rate, source, [effect('deesser', intensity=1, max_reduction=.5, frequency=.5)])
    assert len(output) == len(source)
    high_db = db(amplitude(output,rate,rate//3,3,4)/amplitude(source,rate,rate//3,3,4))
    low_db = db(amplitude(output,rate,300,1,2)/amplitude(source,rate,300,1,2))
    print(rate, 'deesser high/low-only', high_db, low_db)
    assert high_db < -1
    assert abs(low_db) < 1
