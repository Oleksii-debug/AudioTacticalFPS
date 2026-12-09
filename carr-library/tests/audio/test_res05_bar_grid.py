"""Independent sample-grid regression for procedural and SoundFont score windows."""
import math
import pytest
from carr_library.audio import music
from carr_library.audio.models import MusicDirection

# Each case was reproduced on the old geometry; both +1 and -1 offsets.
HALF_SAMPLE_CASES = [
    (8000, 1, 46.45479730465395),
    (16000, 7, 109.57050238156867),
    (22050, 2, 136.6903222890205),
    (24000, 3, 51.02721303713795),
    (44100, 1, 136.6903222890205),
    (48000, 2, 69.96394002657051),
    (96000, 1, 69.96394002657051),
]

@pytest.mark.parametrize('rate,window,tempo', HALF_SAMPLE_CASES)
@pytest.mark.parametrize('meter', ['3/4', '6/8'])
def test_score_window_boundaries(rate, window, tempo, meter):
    direction = MusicDirection(meter=meter, genre='electronic')
    # The existing disk-backed chunk plan is authoritative: changing its
    # geometry is unnecessary. The score uses the same unrounded unit.
    chunk_size = rate * (4 * direction.quarter_beats) * 60 / tempo
    boundary = round(window * chunk_size)
    frames = round((window + 1) * chunk_size)
    args = dict(sample_rate=rate, tempo=tempo, mood='calm', seed=17,
                total_frames=frames, direction=direction)
    before = music._notes_for_bars(window * 4 - 4, 4, **args)
    after = music._notes_for_bars(window * 4, 4, **args)
    # All sustaining chord notes must terminate/start on the exact PCM join.
    assert max(n.end for n in before) == boundary
    assert min(n.start for n in after) == boundary
    assert all(n.start < n.end <= boundary for n in before)
    assert all(boundary <= n.start < n.end <= frames for n in after)
    assert before + after == music._notes_for_bars(window * 4 - 4, 8, **args)

@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('meter', ['3/4', '4/4', '6/8'])
def test_all_bar_ends_match_next_beginnings(rate, meter):
    direction = MusicDirection(meter=meter, genre='classical')
    tempo = 137.3
    size = rate * (4 * direction.quarter_beats) * 60 / tempo
    frames = round(18 * size)
    args = dict(sample_rate=rate, tempo=tempo, mood='bright', seed=91,
                total_frames=frames, direction=direction)
    for first in range(0, 72, 4):
        start = round(first / 4 * size)
        stop = round((first / 4 + 1) * size)
        notes = music._notes_for_bars(first, 4, **args)
        assert min(n.start for n in notes) == start
        assert max(n.end for n in notes) == stop
        assert all(start <= n.start < n.end <= stop for n in notes)
