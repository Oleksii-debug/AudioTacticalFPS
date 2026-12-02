from fractions import Fraction
from types import SimpleNamespace

import pytest
from carr_library.audio import production
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.models import Line, Pause, SAMPLE_RATES


def _millis(timestamp):
    hours, minutes, seconds_ms = timestamp.split(':')
    seconds, ms = seconds_ms.split(',')
    return ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(ms)


def _bounds(start, end, rate):
    # The fallback exactly mirrors the original inline SRT expression.
    helper = getattr(production, '_srt_interval', None)
    value = (helper(start, end, rate) if helper else
             f'{production._timestamp(start, rate, srt=True)} --> {production._timestamp(end, rate, srt=True)}')
    return tuple(map(_millis, value.split(' --> ')))


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('start_offset', [0, 1, 2, 3, 5, 7, 11, 17, 23, 31, 47, 71, 95, 96, 97])
@pytest.mark.parametrize('duration', [1, 2, 3, 5, 11, 23, 47, 97, 1000])
def test_positive_and_bounded_cue(rate, start_offset, duration):
    start = rate * 3601 + start_offset
    end = start + duration
    actual_start, actual_end = _bounds(start, end, rate)
    nearest_start = round(Fraction(start * 1000, rate))
    nearest_end = round(Fraction(end * 1000, rate))
    assert actual_end > actual_start
    assert abs(actual_start * rate - start * 1000) < rate
    assert abs(actual_end * rate - end * 1000) < rate
    if nearest_start != nearest_end:
        assert (actual_start, actual_end) == (nearest_start, nearest_end)
    else:
        assert actual_start * rate <= start * 1000
        assert actual_end * rate >= end * 1000


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('seconds', [0, 59, 60, 3599, 3600, 359999, 360000])
def test_timestamp_boundary(rate, seconds):
    for offset in (-1, 0, 1, rate // 2, rate - 1):
        frame = max(0, seconds * rate + offset)
        expected = round(Fraction(frame * 1000, rate))
        assert _millis(production._timestamp(frame, rate, srt=True)) == expected


@pytest.mark.parametrize('args', [(0, 0, 8000), (3, 2, 8000), (-1, 2, 8000),
                                  (0, 1, 0), (0, 1, -1), (False, 1, 8000),
                                  (0, 1.0, 8000), (0, 1, 8000.0)])
def test_invalid_interval(args):
    with pytest.raises(ValueError):
        _bounds(*args)


@pytest.mark.parametrize('event', [Line('a', 'A', 'Так?'),
                                  Line('a', 'A', 'Так!', selected_take='take.wav'),
                                  Line('a', 'A', 'Так.', literal=True, source_start=0, source_end=4)])
def test_completed_speech_export_revision(event):
    plan = SimpleNamespace(scenes=(SimpleNamespace(events=(Pause('p', .1), event)),))
    helper = getattr(production, '_subtitle_timing_revision', lambda plan: None)
    assert helper(plan) == 1


def test_no_speech_does_not_change_revision():
    plan = SimpleNamespace(scenes=(SimpleNamespace(events=(Pause('p', .1),)),))
    helper = getattr(production, '_subtitle_timing_revision', lambda plan: None)
    assert helper(plan) is None


@pytest.mark.parametrize('stop_at', [1, 2, 3, 4, 5, 6, 7])
def test_revision_scan_cancel(stop_at):
    plan = SimpleNamespace(scenes=tuple(SimpleNamespace(events=(Pause('p', .1),)) for _ in range(3)))
    count = 0
    def stopped():
        nonlocal count
        count += 1
        return count == stop_at
    helper = getattr(production, '_subtitle_timing_revision', lambda plan, **kwargs: None)
    with pytest.raises(RenderCancelled):
        helper(plan, cancelled=stopped)
