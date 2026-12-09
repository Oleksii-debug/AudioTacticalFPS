"""Cross-contract regression: literal source, bounded chunks and completed recipe."""
from dataclasses import replace
import hashlib
import unicodedata
from types import SimpleNamespace

import pytest

from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.models import Line
from carr_library.audio.production import plan_narration, speech_segments, _speech_segment_revision


@pytest.mark.parametrize('glyph', ['a', 'і', 'č', '語', 'א', '🙂'])
@pytest.mark.parametrize('tail', ['\r\nNext', 'а\u0301Next', 'а\u0301\u0323Next', '\r\nа\u0301Next'])
@pytest.mark.parametrize('limit', [3, 7, 31])
def test_planned_and_engine_bounded_chunks_preserve_physical_source(glyph, tail, limit):
    page = glyph * 6999 + tail + glyph * 17
    pages = ['', 'First chapter', page, '', 'Остання глава']
    source = '\f'.join(pages)
    plan = plan_narration(source, language='uk')
    assert plan.original_script == source
    assert plan.source_sha256 == hashlib.sha256(source.encode('utf-8')).hexdigest()
    assert len(plan.scenes) == len(pages)
    offset = 0
    for original, scene in zip(pages, plan.scenes, strict=True):
        assert scene.events[0].source_start == offset
        assert scene.events[-1].source_end == offset + len(original)
        assert ''.join(event.text for event in scene.events) == original
        if not original:
            assert len(scene.events) == 1
        parts = [part for event in scene.events for part in speech_segments(event.text, limit)]
        assert ''.join(parts) == original
        assert all(0 < len(part) <= limit for part in parts)
        assert all(not unicodedata.category(part[0]).startswith('M') for part in parts)
        assert all(not (a.endswith('\r') and b.startswith('\n')) for a, b in zip(parts, parts[1:]))
        offset += len(original) + 1


@pytest.mark.parametrize('count', [2, 5, 37, 1000])
@pytest.mark.parametrize('mutation', ['merge', 'move', 'silence'])
def test_saved_partition_cannot_change_programme_without_changing_source(count, mutation):
    source = '\f'.join(f'Глава {i}' for i in range(count))
    plan = plan_narration(source, language='uk')
    first, second, *rest = plan.scenes
    if mutation == 'merge':
        altered = (replace(first, events=first.events + second.events), *rest)
    elif mutation == 'move':
        # Same number of chapters; an empty synthetic line cannot replace a source segment.
        silent = Line('synthetic-empty', first.events[0].role, '', literal=True,
                      source_start=0, source_end=0)
        altered = (replace(first, events=(silent,)),
                   replace(second, events=first.events + second.events), *rest)
    else:
        old = first.events[0]
        silent = Line('synthetic-empty', old.role, '', literal=True,
                      source_start=old.source_start, source_end=old.source_start)
        altered = (replace(first, events=(silent, *first.events)), second, *rest)
    with pytest.raises(ValueError, match='Literal narration|empty source segment'):
        replace(plan, scenes=altered)


@pytest.mark.parametrize('limit', [3, 7, 31, 99])
def test_revision_detects_runtime_resegmentation_of_a_literal_chapter(limit):
    plan = plan_narration('a' * 100 + '\r\n' + 'b' * 100 + '\fEnd')
    assert _speech_segment_revision(plan, {}, cancelled=lambda: False) is None
    assert _speech_segment_revision(plan, {'Narrator': limit}, cancelled=lambda: False) == 2
    assert _speech_segment_revision(plan, {'Narrator': 202}, cancelled=lambda: False) is None


@pytest.mark.parametrize('stop_at', [1, 2, 3, 5, 8, 10, 11])
def test_revision_checks_cancellation_across_chapters(stop_at):
    plan = plan_narration('A\fB\fC\fD\fE')
    checks = 0

    def cancelled():
        nonlocal checks
        checks += 1
        return checks >= stop_at

    with pytest.raises(RenderCancelled):
        _speech_segment_revision(plan, {'Narrator': 1}, cancelled=cancelled)
    assert checks == stop_at


def test_revision_preserves_retained_take_and_unaffected_role():
    events = (Line('recorded', 'A', 'a' * 100 + '\r\nb', selected_take='take.wav'),
              Line('short', 'B', 'short'), Line('long', 'C', 'c' * 100))
    plan = SimpleNamespace(scenes=(SimpleNamespace(events=events),))
    assert _speech_segment_revision(plan, {'A': 1, 'B': 5, 'C': 100}, cancelled=lambda: False) is None
    assert _speech_segment_revision(plan, {'A': 1, 'B': 5, 'C': 99}, cancelled=lambda: False) == 1
