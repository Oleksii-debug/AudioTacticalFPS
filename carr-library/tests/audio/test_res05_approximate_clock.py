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
        ticks = Fraction(480_000_000, round(60_000_000 / tempo)) / rate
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
    assert music._fluidsynth_preroll_revision(boundary + 1, rate, tempo, direction, 'library') == 4
    assert music._fluidsynth_preroll_revision(boundary + 1, rate, tempo, direction, 'cli') is None



@pytest.mark.parametrize('rate,tempo,seconds', [
    (44100, 173.4567, 45.125), (44100, 123.51, 120.125),
    (24000, 91.123456, 7200.125), (8000, 179.8765, 3600.125),
    (96000, 137.333333, 120.125), (22050, 123.51, 7200.125),
])
def test_fallback_matches_actual_midi_tempo_event(tmp_path, rate, tempo, seconds):
    score = tmp_path / 'clock.mid'
    music._write_midi(score, frames=round(rate * .125), sample_rate=rate,
                      mood='calm', tempo=tempo, seed=13, cancelled=lambda: False)
    raw = score.read_bytes()
    assert raw[:4] == b'MThd' and raw[22:26] == b'\x00\xff\x51\x03'
    division = int.from_bytes(raw[12:14], 'big')
    micros = int.from_bytes(raw[26:29], 'big')
    assert division == 480 and micros > 0
    assert music._fluidsynth_clock_period(rate, tempo, 'library') is None
    start = round(rate * seconds)
    selected = music._fluidsynth_preroll_start(start, rate, tempo, 'library')
    ticks_per_frame = Fraction(division * 1_000_000, micros * rate)
    def rank(frame):
        tick = ticks_per_frame * frame
        return abs(tick - round(tick)), -frame
    candidates = (frame for frame in range(start - start % 64, max(-1, start - 32 * rate), -64)
                  if frame * 1000 % rate == 0)
    assert selected == min(candidates, key=rank)
