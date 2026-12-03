"""Bound the extended FluidSynth preroll grid and scope checkpoint changes."""
from fractions import Fraction
from types import SimpleNamespace

import pytest
from carr_library.audio import music


@pytest.mark.parametrize('rate,tempo,expected', [
    (24000, 123.5, None), (44100, 123.5, None), (22050, 90, None),
    (24000, 123.51, None), (48000, 90.125, None), (8000, 123.51, None),
    (96000, 123.51, None), (44100, 123.51, None),
    (24000, 123.456789, None), (16000, 90, None),
    (24000, 120, 1), (44100, 120, 16), (22050, 120, 32),
])
@pytest.mark.parametrize('backend', ['library', 'cli'])
def test_period(rate, tempo, expected, backend):
    period = music._fluidsynth_clock_period(rate, tempo, backend)
    assert period == (expected if backend == 'library' else None)
    if period is not None:
        assert 1 <= period <= 32
        assert period * rate % 64 == 0
        assert (Fraction(480_000_000, round(60_000_000 / tempo)) * period).denominator == 1


@pytest.mark.parametrize('rate,tempo,period', [
    (44100, 123.5, None), (22050, 90, None), (24000, 123.51, None),
    (24000, 123.5, None), (44100, 123.51, None), (24000, 123.456789, None),
    (44100, 120, 16), (22050, 120, 32), (24000, 120, 1),
])
@pytest.mark.parametrize('first_bar', [0, 4, 8, 40, 1000])
@pytest.mark.parametrize('backend', ['library', 'cli'])
def test_wrapper_plan(tmp_path, monkeypatch, rate, tempo, period, first_bar, backend):
    direction = music.MusicDirection(meter='6/8')
    start = round(first_bar * rate * direction.quarter_beats * 60 / tempo)
    original = round(max(0, first_bar - 1) * rate * direction.quarter_beats * 60 / tempo)
    expected = original
    if period is not None and backend == 'library':
        expected -= expected % (rate * period)
    captured = {}

    def stop_after_midi_plan(path, **kwargs):
        captured.update(kwargs)
        raise InterruptedError('fixture: stop at MIDI plan')

    monkeypatch.setattr(music, '_write_midi', stop_after_midi_plan)
    with pytest.raises(InterruptedError, match='MIDI plan'):
        music._render_fluidsynth_chunk(
            tmp_path / 'cue.wav', first_bar=first_bar, start_frame=start, frame_count=rate,
            sample_rate=rate, tempo=tempo, mood='calm', seed=13, gain=.18,
            ffmpeg='fixture', manifest=SimpleNamespace(settings={'backend': backend}),
            cancelled=lambda:False, direction=direction)
    assert captured['first_bar'] == max(0, first_bar - 1)
    if backend == 'library' and (period is None or period > 32):
        actual = captured['start_frame']
        assert actual % 64 == 0
        assert actual * 1000 % rate == 0
        assert 0 <= original - actual < 32 * rate
        phase = Fraction(480_000_000, round(60_000_000 / tempo)) * actual / rate
        error = abs(phase - round(phase))
        step = 64
        # Independent oracle: every integer millisecond / block aligned origin.
        for other in range(original - original % step, max(-1, original - 32 * rate), -step):
            if other * 1000 % rate == 0:
                tick = Fraction(480_000_000, round(60_000_000 / tempo)) * other / rate
                other_error = abs(tick - round(tick))
                assert (error, -actual) <= (other_error, -other)
    else:
        assert captured['start_frame'] == expected
    assert captured['start_frame'] + captured['frames'] == start + rate
    assert 0 <= original - captured['start_frame'] < 32 * rate
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('rate,tempo,backend,revision', [
    (24000,123.5,'library',5), (44100,123.5,'library',5),
    (22050,90,'library',5), (24000,123.51,'library',5),
    (24000,120,'library',1), (44100,120,'library',2), (22050,120,'library',2),
    (44100,123.51,'library',4), (24000,123.456789,'library',4),
    (44100,123.5,'cli',None),
])
def test_revision_at_chunk_boundary(rate, tempo, backend, revision):
    direction = music.MusicDirection(meter='6/8')
    boundary = round(rate * (4 * direction.quarter_beats) * 60 / tempo)
    for frames in (1, boundary-1, boundary):
        assert music._fluidsynth_preroll_revision(frames, rate, tempo, direction, backend) is None
    assert music._fluidsynth_preroll_revision(boundary+1, rate, tempo, direction, backend) == revision
