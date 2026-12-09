"""Synthetic PCM qualification of spatial effects and minimum limiter attack."""
from array import array
import math
import shutil
import subprocess
import sys

import pytest
from carr_library.audio.ffmpeg import effect_filters
from carr_library.audio.models import Effect


def effect(kind, **params):
    return Effect(kind, tuple(params.items()))


def render(rate, samples, effects, channels=1):
    ffmpeg = shutil.which('ffmpeg')
    if ffmpeg is None:
        pytest.skip('Local FFmpeg is unavailable')
    raw = array('f', samples)
    if sys.byteorder != 'little':
        raw.byteswap()
    graph = ','.join(effect_filters(effects, sample_rate=rate)) or 'anull'
    result = subprocess.run([
        ffmpeg, '-hide_banner', '-loglevel', 'error', '-f', 'f32le', '-ar', str(rate),
        '-ac', str(channels), '-i', 'pipe:0', '-af', graph, '-ar', str(rate),
        '-ac', str(channels), '-f', 'f32le', 'pipe:1'], input=raw.tobytes(),
        capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr.decode(errors='replace')
    assert not result.stderr, result.stderr.decode(errors='replace')
    output = array('f', result.stdout)
    if sys.byteorder != 'little':
        output.byteswap()
    assert output and all(math.isfinite(v) for v in output)
    return output


@pytest.mark.parametrize('rate', [8000, 11025, 16000, 48000])
@pytest.mark.parametrize('frames', [1, 257, 8001])
def test_minimum_limiter_attack(rate, frames):
    source = array('f', (.8 if i % 2 == 0 else -.8 for i in range(frames)))
    limiter = effect('limiter', ceiling_db=-12, attack_ms=.1, release_ms=50)
    output = render(rate, source, [limiter])
    ceiling = 10 ** (-12 / 20)
    assert len(output) == frames
    assert max(map(abs, output)) <= ceiling + 1e-6
    assert max(map(abs, output)) >= ceiling - 1e-6
    assert limiter.parameters[1] == ('attack_ms', .1)
    print(rate, frames, 'limiter peak', max(map(abs, output)))


@pytest.mark.parametrize('rate', [8000, 16000, 48000])
def test_reverb_reflections(rate):
    # Use an impulse well away from EOF; aecho may append its own reflection tail.
    source = array('f', [0.] * (rate // 2))
    origin = rate // 100
    source[origin] = .25
    wet = render(rate, source, [effect('reverb', room_ms=40, mix=.5, decay=.5)])
    assert len(wet) >= len(source)
    assert abs(wet[origin] - .25 / 1.5) < 1e-6
    for n, factor in enumerate((1, 1.73, 2.39, 3.11), 1):
        pos = origin + int(rate * 40 * factor / 1000)
        peak = max(map(abs, wet[pos-1:pos+2]))
        expected = .25 / 1.5 * .5 * .5 ** n
        assert abs(peak - expected) < 1e-6
        print(rate, 'reflection', n, 'peak', peak)
    dry = render(rate, source, [Effect('reverb', (), False)])
    assert dry == source


@pytest.mark.parametrize('rate', [8000, 16000, 48000])
def test_delay_reflection(rate):
    source = array('f', [0.] * (rate // 4))
    source[0] = .25
    wet = render(rate, source, [effect('delay', delay_ms=50, decay=.5, mix=.5)])
    assert len(wet) >= len(source)
    assert abs(wet[0] - .25 / 1.5) < 1e-6
    assert abs(wet[rate//20] - .25 / 1.5 * .25) < 1e-6
    assert render(rate, source, [Effect('delay', (), False)]) == source


@pytest.mark.parametrize('rate', [8000, 16000, 48000])
def test_stereo_width(rate):
    source = array('f', [.15, .05] * (rate//10))
    for factor, expected in [(0, (.1, .1)), (1, (.15, .05)), (2, (.2, 0.))]:
        output = render(rate, source, [effect('width', factor=factor)], channels=2)
        assert len(output) == len(source)
        assert all(abs(output[i] - expected[i % 2]) < 1e-6 for i in range(len(output)))
    assert render(rate, source, [Effect('width', (), False)], channels=2) == source


@pytest.mark.parametrize('rate', [8000, 16000, 48000])
def test_chorus_and_bypass(rate):
    source = array('f', (.1 * math.sin(2 * math.pi * 440 * i / rate)
                         for i in range(rate // 2)))
    wet = render(rate, source, [effect('chorus', delay_ms=40, mix=.25,
                                        speed_hz=.4, depth_ms=2)])
    assert len(wet) >= len(source)
    assert max(map(abs, wet)) < .2
    assert max(abs(a - b) for a, b in zip(source, wet)) > .01
    assert render(rate, source, [effect('chorus', mix=0)]) == source


@pytest.mark.parametrize('rate', [8000, 16000, 48000])
def test_limiter_revision_is_selective(rate):
    from carr_library.audio.ffmpeg import limiter_cache_identity
    small = effect('limiter', attack_ms=.1)
    normal = effect('limiter', attack_ms=.125)
    assert limiter_cache_identity(iter([effect('gain'), small])) == {'limiter_revision': 1}
    assert limiter_cache_identity([normal, Effect('limiter', small.parameters, False)]) == {}
    assert limiter_cache_identity([effect('limiter')]) == {}
    assert limiter_cache_identity([]) == {}
    graph = effect_filters([normal], sample_rate=rate)
    assert ':attack=0.12500000:' in graph[0]
