import importlib.util
import io
from pathlib import Path
import struct
import wave

import pytest

SPEC = importlib.util.spec_from_file_location("asr_gain_pcm", Path(__file__).with_name("asr_gain_pcm.py"))
gain = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gain)

@pytest.mark.parametrize("samples,expected", [
    ([0, 0], [0, 0]),
    ([1, -2, 0], [10, -20, 0]),
    ([4096, -4096, 2048], [24576, -24576, 12288]),
    ([32767, -32768], [32767, -32768]),
    ([24576, -1], [24576, -1]),
    ([20000, -20000], [20000, -20000]),
    ([4097, -4097, 1], [4097, -4097, 1]),
    ([4095, -4095, 0], [24576, -24576, 0]),
    ([0, 0, -4096], [0, 0, -24576]),
])
def test_bounded_gain(samples, expected):
    result, receipt = gain.normalize_pcm(samples)
    assert result == expected
    assert receipt["frames"] == len(samples)
    assert receipt["applied"] is (0 < max(map(abs, samples)) <= 4096)
    assert receipt["low_level_peak_limit"] == 4096
    assert receipt["output_peak"] == max(map(abs, expected))
    assert 1 <= receipt["gain_numerator"] / receipt["gain_denominator"] <= 10
    assert samples != result or expected == samples

@pytest.mark.parametrize("samples", [[], [32768], [-32769], [True], [1.0], [float("nan")]])
def test_bad_input(samples):
    with pytest.raises(ValueError):
        gain.normalize_pcm(samples)

def test_geometry_and_exact_signed_pcm():
    stream = io.BytesIO()
    with wave.open(stream, "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        w.writeframes(struct.pack("<hhh", -32768, 0, 32767))
    stream.seek(0)
    assert gain.read_bound_pcm(stream) == [-32768, 0, 32767]

@pytest.mark.parametrize("channels,width,rate", [(2,2,16000),(1,1,16000),(1,2,8000)])
def test_wrong_geometry(channels,width,rate):
    stream = io.BytesIO()
    with wave.open(stream, "wb") as w:
        w.setparams((channels,width,rate,0,"NONE","not compressed"))
        w.writeframes(bytes(channels * width))
    stream.seek(0)
    with pytest.raises(ValueError):
        gain.read_bound_pcm(stream)
