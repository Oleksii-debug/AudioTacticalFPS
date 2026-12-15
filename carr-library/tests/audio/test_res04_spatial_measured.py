"""Independent numerical spatial DSP tests (not listening/device evidence)."""
from array import array
import math
import shutil
import subprocess
import sys

import pytest
from carr_library.audio.ffmpeg import effect_filters
from carr_library.audio.models import Effect

RATES = (8000, 16000, 22050, 24000, 44100, 48000, 96000)


def effect(kind, **params):
    return Effect(kind, tuple(params.items()))


def render(rate, channels, source, effects):
    binary = shutil.which('ffmpeg')
    if binary is None:
        pytest.skip('Local FFmpeg is unavailable')
    data = array('f', source)
    if sys.byteorder != 'little':
        data.byteswap()
    graph = ','.join(effect_filters(effects, sample_rate=rate)) or 'anull'
    result = subprocess.run([
        binary, '-hide_banner', '-loglevel', 'error', '-f', 'f32le', '-ar', str(rate),
        '-ac', str(channels), '-i', 'pipe:0', '-af', graph, '-ar', str(rate),
        '-ac', str(channels), '-f', 'f32le', 'pipe:1'], input=data.tobytes(),
        capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr.decode(errors='replace')
    output = array('f', result.stdout)
    if sys.byteorder != 'little':
        output.byteswap()
    assert output and all(math.isfinite(v) for v in output)
    return output


def impulse(rate):
    source = array('f', [0]) * (rate // 2)
    source[-1] = .25
    return source


def taps(output):
    return [(i, v) for i, v in enumerate(output) if abs(v) > 1e-7]


@pytest.mark.parametrize('rate', RATES)
def test_delay_tail_and_dry_identity(rate):
    source = impulse(rate)
    output = render(rate, 1, source, [effect('delay', delay_ms=100, decay=.5, mix=.5)])
    expected = [(len(source)-1, .25/1.5), (len(source)-1+rate//10, .25*.25/1.5)]
    assert len(output) == len(source)+rate//10
    measured = taps(output)
    assert [i for i, _ in measured] == [i for i, _ in expected]
    assert [v for _, v in measured] == pytest.approx([v for _, v in expected], abs=2e-7)
    assert render(rate, 1, source, [effect('delay', mix=0)]) == source
    assert render(rate, 1, source, [Effect('delay', (), False)]) == source
    print(rate, 'delay', measured)


@pytest.mark.parametrize('rate', RATES)
def test_reverb_four_reflections_and_dry_identity(rate):
    source = impulse(rate)
    output = render(rate, 1, source, [effect('reverb', room_ms=100, decay=.5, mix=.5)])
    offsets = [int(rate*d/1000) for d in (100, 173, 239, 311)]
    expected = [.25/1.5] + [.25*.5*.5**i/1.5 for i in range(1,5)]
    measured = taps(output)
    assert len(measured) == 5
    assert len(output) == len(source)+offsets[-1]
    assert [i for i, _ in measured] == [len(source)-1] + [len(source)-1+d for d in offsets]
    assert [v for _, v in measured] == pytest.approx(expected, abs=2e-7)
    assert render(rate, 1, source, [effect('reverb', mix=0)]) == source
    assert render(rate, 1, source, [Effect('reverb', (), False)]) == source
    print(rate, 'reverb', measured)


@pytest.mark.parametrize('rate', RATES)
def test_stereo_width_preserves_mid_and_scales_side(rate):
    source = array('f')
    for i in range(rate//10):
        mid = .1*math.sin(2*math.pi*200*i/rate)
        side = .07*math.sin(2*math.pi*700*i/rate)
        source.extend((mid+side, mid-side))
    for factor in (0, 1, 2):
        output = render(rate, 2, source, [effect('width', factor=factor)])
        assert len(output) == len(source)
        mid_error = max(abs((output[i]+output[i+1])-(source[i]+source[i+1])) for i in range(0,len(source),2))
        side_error = max(abs((output[i]-output[i+1])-factor*(source[i]-source[i+1])) for i in range(0,len(source),2))
        assert mid_error < 2e-7
        assert side_error < 2e-7
        print(rate, 'width', factor, 'mid/side error', mid_error, side_error)
    assert render(rate, 2, source, [Effect('width', (), False)]) == source
