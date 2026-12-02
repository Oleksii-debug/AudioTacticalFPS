"""Bound the fallback clock search and reject incompatible cached phase plans."""
from fractions import Fraction
from math import gcd, lcm

import pytest
from carr_library.audio import music


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('tempo', [91.123456, 123.51, 137.333333])
@pytest.mark.parametrize('origin_seconds', [0, 0.125, 31.999, 33.25, 3600.125, 7200.125])
def test_fallback_is_bounded_and_aligned(rate, tempo, origin_seconds):
    start = round(rate * origin_seconds)
    selected = music._fluidsynth_preroll_start(start, rate, tempo, 'library')
    assert 0 <= selected <= start
    assert start - selected < 32 * rate
    assert selected % 64 == 0
    assert selected * 1000 % rate == 0
    assert music._fluidsynth_preroll_start(start, rate, tempo, 'cli') == start
    if music._fluidsynth_clock_period(rate, tempo, 'library') is None:
        # Independently enumerate aligned milliseconds; no dependency on
        # production's frame-step construction or modular phase scoring.
        ms_step = 64000 // gcd(rate, 64000)
        last_ms = start * 1000 // rate
        first_ms = max(0, last_ms - 32000)
        eligible = (ms * rate // 1000 for ms in range(last_ms - last_ms % ms_step, first_ms - 1, -ms_step))
        ticks = Fraction(str(tempo)) * 8 / rate
        def rank(frame):
            tick = ticks * frame
            return abs(tick - round(tick)), -frame
        best = min((frame for frame in eligible if start - frame < 32 * rate), key=rank)
        assert selected == best


@pytest.mark.parametrize('tempo', [91.123456, 137.333333, 123.456789])
@pytest.mark.parametrize('rate', [8000, 22050, 44100, 96000])
def test_fallback_revision_is_local_to_multichunk_library(rate, tempo):
    direction = music.MusicDirection(meter='6/8')
    boundary = round(rate * 4 * direction.quarter_beats * 60 / tempo)
    assert music._fluidsynth_preroll_revision(boundary, rate, tempo, direction, 'library') is None
    assert music._fluidsynth_preroll_revision(boundary + 1, rate, tempo, direction, 'library') == 3
    assert music._fluidsynth_preroll_revision(boundary + 1, rate, tempo, direction, 'cli') is None
