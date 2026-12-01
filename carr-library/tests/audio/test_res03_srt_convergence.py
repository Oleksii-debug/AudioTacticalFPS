"""Exercise the joint measured-interval and single-line SRT export contract."""
from copy import deepcopy
from fractions import Fraction
from types import SimpleNamespace

import pytest
from carr_library.audio import production as p
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.models import Line, Pause, SAMPLE_RATES


def _ms(value):
    h, m, tail = value.split(':')
    s, ms = tail.split(',')
    return ((int(h) * 60 + int(m)) * 60 + int(s)) * 1000 + int(ms)


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('offset', [0, 1, 5, 23, 71, 97])
@pytest.mark.parametrize('duration', [1, 2, 5, 23, 1000])
@pytest.mark.parametrize('text,display', [
    ('Так?', 'Так?'), ('Так!\nНі.', 'Так! Ні.'),
    ('Line\r\n\r\n2\n00:00:00,000 --> 00:00:00,001',
     'Line  2 00:00:00,000 --> 00:00:00,001'),
    ('Ре́пліка\u2028далі', 'Ре́пліка далі'),
])
def test_joint_srt_document(rate, offset, duration, text, display):
    start = rate * 3601 + offset
    items = [dict(role='A', text=text, start_frame=start, end_frame=start+duration),
             dict(role='B', text='Так.', start_frame=start+duration, end_frame=start+duration+1)]
    original = deepcopy(items)
    lines = p._srt_document(items, rate).split('\n')
    assert len(lines) == 8
    assert (lines[0], lines[2], lines[3], lines[4], lines[6], lines[7]) == (
        '1', 'A: '+display, '', '2', 'B: Так.', '')
    assert items == original
    for item, timestamp in zip(items, (lines[1], lines[5])):
        a, b = map(_ms, timestamp.split(' --> '))
        assert b > a
        for actual, frame in ((a, item['start_frame']), (b, item['end_frame'])):
            assert abs(actual-Fraction(frame*1000, rate)) < 1


@pytest.mark.parametrize('stop_at', [1, 2, 3])
def test_document_cancellation(stop_at):
    count = 0
    items = [dict(role='A', text='X', start_frame=0, end_frame=1)] * 2
    def stopped():
        nonlocal count
        count += 1
        return count == stop_at
    with pytest.raises(RenderCancelled):
        p._srt_document(items, 8000, cancelled=stopped)


@pytest.mark.parametrize('start,end', [(0, 0), (4, 3), (-1, 4), (True, 4), (0, 1.0)])
def test_document_rejects_bad_geometry(start,end):
    with pytest.raises(ValueError):
        p._srt_document([dict(role='A', text='X', start_frame=start, end_frame=end)], 8000)


@pytest.mark.parametrize('events,payload,timing', [
    ((Pause('p', .1),), None, None),
    ((Line('a', 'A', 'Так?'),), None, 1),
    ((Line('a', 'A', 'Так!', selected_take='take.wav'),), None, 1),
    ((Line('a', 'A', 'First\nSecond', literal=True, source_start=0, source_end=12),), 1, 1),
])
def test_independent_revision_keys(events, payload, timing):
    plan=SimpleNamespace(scenes=(SimpleNamespace(events=events),))
    assert p._subtitle_run_revision(plan) == payload
    assert p._subtitle_timing_revision(plan) == timing
