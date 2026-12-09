"""Exact-text narration boundaries and completed-output recipe revision."""
from types import SimpleNamespace
import unicodedata

import pytest

from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.models import Line
from carr_library.audio.production import speech_segments, _speech_segment_revision


@pytest.mark.parametrize('maximum', [2, 3, 4, 5, 7, 16, 31, 63, 128, 7000])
@pytest.mark.parametrize('tail', ['кінець', 'end', '\r\nnext', 'а\u0301'])
def test_crlf_stays_together_at_forced_boundary(maximum, tail):
    text = 'x' * (maximum - 1) + '\r\n' + tail
    parts = speech_segments(text, maximum)
    assert ''.join(parts) == text
    assert all(0 < len(part) <= maximum for part in parts)
    assert all(not (a.endswith('\r') and b.startswith('\n')) for a, b in zip(parts, parts[1:]))
    assert all(not unicodedata.category(part[0]).startswith('M') for part in parts)


@pytest.mark.parametrize('maximum', [3, 4, 5, 7, 16, 64, 7000])
@pytest.mark.parametrize('marks', ['\u0301', '\u0301\u0323'])
def test_stress_stays_with_its_base(maximum, marks):
    text = 'x' * (maximum - 1) + 'а' + marks + '\r\nкінець'
    parts = speech_segments(text, maximum)
    assert ''.join(parts) == text
    assert all(0 < len(part) <= maximum for part in parts)
    assert all(not unicodedata.category(part[0]).startswith('M') for part in parts)
    assert all(not (a.endswith('\r') and b.startswith('\n')) for a, b in zip(parts, parts[1:]))


@pytest.mark.parametrize('value', ['\r\n', 'a\r\nb', 'а\u0301', 'aа\u0301b'])
def test_limit_too_small_rejected_without_splitting(value):
    with pytest.raises(ValueError):
        speech_segments(value, 1)


@pytest.mark.parametrize('value', ['', 'a', 'текст', 'one two. three', 'a\rb', 'a\nb'])
def test_unaffected_text_remains_exact(value):
    parts = speech_segments(value, 2)
    assert ''.join(parts) == value
    assert all(0 < len(part) <= 2 for part in parts)


def _line(value, *, take=None, role='Narrator'):
    return Line('line', role, value, selected_take=take)


def _plan(*events):
    return SimpleNamespace(scenes=(SimpleNamespace(events=events),))


@pytest.mark.parametrize('value,limit,take,expected', [
    ('short', 7, None, None), ('1234567', 7, None, None),
    ('12345678', 7, None, 1), ('123456\r\n', 7, None, 2),
    ('123456\r\n', 7, 'take.wav', None), ('a\r\n', 7, None, None),
    pytest.param('a' * 7000, None, None, None, id='exact-default-limit'),
    pytest.param('a' * 7001, None, None, 1, id='one-over-default-limit'),
    pytest.param('a' * 6999 + '\r\n', None, None, 2, id='default-limit-crlf'),
    pytest.param('а' * 7001, None, 'take.wav', None, id='retained-long-cyrillic-take'),
])
def test_completed_revision_excludes_short_and_retained_takes(value, limit, take, expected):
    limits = {} if limit is None else {'Narrator': limit}
    assert _speech_segment_revision(_plan(_line(value, take=take)), limits,
                                    cancelled=lambda: False) == expected


def test_revision_uses_each_role_limit_and_preserves_highest():
    first = _line('123456\r\n', role='Alice')
    second = _line('longer', role='Bob')
    limits = {'Alice': 7, 'Bob': 3}
    for events in [(first, second), (second, first)]:
        assert _speech_segment_revision(_plan(*events), limits, cancelled=lambda: False) == 2
    assert _speech_segment_revision(_plan(first), {'Alice': 8}, cancelled=lambda: False) is None


@pytest.mark.parametrize('stop_at', [1, 2, 3, 4])
def test_stop_throughout_revision_scan(stop_at):
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= stop_at
    with pytest.raises(RenderCancelled):
        _speech_segment_revision(_plan(_line('123456\r\n'), _line('abc')), {'Narrator': 7}, cancelled=cancelled)
    assert calls == stop_at
