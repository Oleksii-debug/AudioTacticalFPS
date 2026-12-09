"""The minimum duration follows the selected PCM rate, not a 48 kHz constant."""
import math
import pytest
from carr_library.audio.music import _settings

RATES = (8000, 16000, 22050, 24000, 44100, 48000, 96000)

@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('frames', (1, 2, 3, 17, 1000))
def test_exact_positive_pcm_frame_count(rate, frames):
    assert _settings(frames / rate, 'calm', 90, 0, .18, rate) == (frames, 90)

@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('factor', (0, .1, .49, .5))
def test_duration_rounding_to_zero_frames_is_rejected(rate, factor):
    with pytest.raises(ValueError):
        _settings(factor / rate, 'calm', 90, 0, .18, rate)

@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('factor', (.51, .75, .99))
def test_positive_rounded_pcm_frame_is_accepted(rate, factor):
    assert _settings(factor / rate, 'calm', 90, 0, .18, rate) == (1, 90)

@pytest.mark.parametrize('duration', (True, False, -1, math.inf, -math.inf, math.nan, '1', None, 1e13))
def test_invalid_duration_rejected(duration):
    with pytest.raises(ValueError):
        _settings(duration, 'calm', 90, 0, .18, 96000)

@pytest.mark.parametrize('rate', (0, -1, 44100.0, True, 192000, '96000', None))
def test_invalid_sample_rate_rejected(rate):
    with pytest.raises(ValueError):
        _settings(1, 'calm', 90, 0, .18, rate)
