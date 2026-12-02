"""Independent integer oracle for bounded FluidSynth phase, using real SMF headers."""
import pytest
from fractions import Fraction
from math import gcd, lcm
from carr_library.audio import music

RATES = (8000, 16000, 22050, 24000, 44100, 48000, 96000)
TEMPOS = (30, 31.25, 45, 59.875, 60, 61, 72, 80, 89.5, 90, 90.125,
          100, 110, 120, 123.5, 123.51, 137.3, 137.5, 150, 173.4567,
          173.5, 180, 200, 239.99, 240)
ORIGINS = (0, 1, 7.125, 31.999, 32, 32.001, 60.125, 300.125, 3600.125, 7200.125)


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('tempo', TEMPOS)
def test_wire_clock_matrix(tmp_path, rate, tempo):
    score = tmp_path / 'clock.mid'
    music._write_midi(score, frames=rate // 8, sample_rate=rate, tempo=tempo,
                      mood='calm', seed=7, cancelled=lambda: False)
    raw = score.read_bytes()
    assert raw[22:26] == b'\x00\xff\x51\x03'
    division = int.from_bytes(raw[12:14], 'big')
    micros = int.from_bytes(raw[26:29], 'big')
    numerator = division * 1_000_000
    denominator = rate * micros
    # Find the legal whole-second period by enumerating the complete budget.
    period = next((p for p in range(1, 33) if p * rate % 64 == 0
                   and p * numerator % micros == 0), None)
    assert music._fluidsynth_clock_period(rate, tempo, 'library') == period
    # Find the integer-millisecond, 64-frame grid without relying on the
    # production lcm expression. Compare in integral units of one MIDI tick.
    step = next(s for s in range(64, rate * 32 + 1, 64) if s * 1000 % rate == 0)

    def phase(frame):
        rem = frame * numerator % denominator
        return min(rem, denominator - rem)

    for seconds in ORIGINS:
        end = round(seconds * rate)
        origin = music._fluidsynth_preroll_start(end, rate, tempo, 'library')
        assert 0 <= origin <= end and end - origin <= 32 * rate
        assert origin % 64 == 0 and origin * 1000 % rate == 0
        if period is None:
            first = max(0, (end - 32 * rate) // step + 1) * step
            assert origin == min(range(first, end + 1, step), key=lambda f: (phase(f), -f))
        else:
            assert phase(origin) == 0
        assert music._fluidsynth_preroll_start(end, rate, tempo, 'cli') == end

    nominal = lcm(64 // gcd(rate, 64), (Fraction(str(tempo)) * 8).denominator)
    nominal = nominal if nominal <= 32 else None
    single = round(4 * music._bar_frame_span(rate, tempo, None))
    revision = 5 if nominal != period else (4 if period is None else 1 if period == 1 else 2)
    for frames, expected in ((single, None), (single + 1, revision),
                             (round(7200.125 * rate), revision)):
        assert music._fluidsynth_preroll_revision(frames, rate, tempo, None, 'library') == expected
        assert music._fluidsynth_preroll_revision(frames, rate, tempo, None, 'cli') is None
