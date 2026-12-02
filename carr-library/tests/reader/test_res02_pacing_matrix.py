"""Deterministic source-level pacing qualification; no GUI or audio claims."""
from hashlib import sha256
import math

import pytest
from carr_library.reader.pacing import PaceOptions, PacedText


MATERIALS = [
    ('uk', ['За́мок', 'замо́к', 'Ґанок', 'п’ять', '42', 'Київ', 'кінець'], [' ', '\r\n', '\t']),
    ('en', ['New', 'York', '42', 'Dr.', 'Smith', 'reads', 'again', 'today'], ['  ', '\n']),
    ('mixed', ['😀', 'за́мок', 'e\u0301', 'New', 'York', '最後。', '2026', 'ďakujem', 'слово'], ['\t', '\r\n', '\u00a0']),
    ('short', ['Ґ', 'one'], ['\u2003']),
]


def material(tokens, separators):
    # Construct expected offsets while composing, independently of tokenizer.
    source = 'excluded prefix\r\n  '
    start = len(source)
    spans = []
    for i, token in enumerate(tokens):
        if i:
            source += separators[(i - 1) % len(separators)]
        first = len(source)
        source += token
        spans.append((first, len(source)))
    end = len(source)
    source += '  \r\nexcluded suffix'
    return source, start, end, spans


@pytest.mark.parametrize('rate', [40, 60, 240, 600, 1200])
@pytest.mark.parametrize('group', [1, 2, 3, 4, 5])
@pytest.mark.parametrize('label,tokens,separators', MATERIALS, ids=[v[0] for v in MATERIALS])
@pytest.mark.parametrize('route', ['timed', 'pause-step'])
def test_exact_groups_and_pacing(rate, group, label, tokens, separators, route):
    source, start, end, spans = material(tokens, separators)
    original = source.encode('utf-8')
    reader = PacedText(source, start, end, PaceOptions(rate, group))
    expected = [(spans[i][0], spans[min(i + group, len(spans)) - 1][1], min(group, len(spans) - i))
                for i in range(0, len(spans), group)]
    now = 100.0
    frame = reader.play(now)
    for i, (first, last, count) in enumerate(expected):
        assert (frame.index, frame.total, frame.start, frame.end, frame.words) == (i, len(expected), first, last, count)
        assert frame.text == source[first:last]
        assert reader.deadline == pytest.approx(now + 60 * count / rate)
        if route == 'pause-step':
            reader.pause()
            assert reader.deadline is None and reader.state == 'paused'
            assert reader.tick(now + 100) is None and reader.current == frame
            assert reader.step(-1).index == max(0, i - 1)
            if i:
                assert reader.step(1) == frame
            now += 101
            assert reader.play(now) == frame
        assert reader.tick(math.nextafter(reader.deadline, -math.inf)) is None
        now = reader.deadline + (17 if route == 'timed' else 0)
        frame = reader.tick(now)
    assert frame is None and reader.state == 'complete' and reader.deadline is None
    assert reader.tick(now + 100) is None
    assert reader.play(now + 101).index == 0
    reader.stop()
    assert reader.current is None and reader.state == 'ready' and reader.deadline is None
    assert reader.source_sha256 == sha256(original).hexdigest()
    assert source.encode('utf-8') == original


@pytest.mark.parametrize('now', [10**400, -(10**400)], ids=['positive-huge', 'negative-huge'])
@pytest.mark.parametrize('action', ['play', 'tick'])
def test_huge_integer_time_rejected_without_state_change(now, action):
    reader = PacedText('one two', 0, 7)
    reader.play(1)
    prior = (reader.current, reader.state, reader.deadline)
    with pytest.raises(ValueError):
        getattr(reader, action)(now)
    assert (reader.current, reader.state, reader.deadline) == prior
