"""Read the actual SMF header before testing the FluidSynth alignment plan."""
from fractions import Fraction
from math import gcd, lcm
import pytest
from carr_library.audio import music

@pytest.mark.parametrize('rate', [8000,16000,22050,24000,44100,48000,96000])
@pytest.mark.parametrize('tempo', [90,120,123.5,123.51,137.5,173.5,240])
def test_period_matches_written_tempo(tmp_path, rate, tempo):
    p = tmp_path / 'clock.mid'
    music._write_midi(p, frames=rate//8, sample_rate=rate, tempo=tempo, mood='calm', seed=7,
                      cancelled=lambda:False)
    raw=p.read_bytes()
    assert raw[22:26] == b'\x00\xff\x51\x03'
    division=int.from_bytes(raw[12:14], 'big')
    micros=int.from_bytes(raw[26:29], 'big')
    tick_rate=Fraction(division*1_000_000,micros)
    # Independent exhaustive enumeration of all allowed whole-second origins.
    candidates=[s for s in range(1,33) if s*rate%64==0 and (s*tick_rate).denominator==1]
    assert music._fluidsynth_clock_period(rate,tempo,'library') == (min(candidates) if candidates else None)
    assert music._fluidsynth_clock_period(rate,tempo,'cli') is None

@pytest.mark.parametrize('rate,tempo', [(24000,123.51),(48000,137.5),(44100,123.5),(8000,90)])
@pytest.mark.parametrize('seconds',[60.125,7200.125])
def test_origin_uses_written_clock_at_late_positions(rate,tempo,seconds):
    end=round(rate*seconds)
    wire=Fraction(480_000_000,round(60_000_000/tempo))
    def rank(frame):
        x=wire*frame/rate
        return abs(x-round(x)), -frame
    first=max(0,end-32*rate+1)
    origins=(f for f in range(end-end%64,first-1,-64) if f*1000%rate==0)
    chosen=music._fluidsynth_preroll_start(end,rate,tempo,'library')
    assert chosen==min(origins,key=rank)
