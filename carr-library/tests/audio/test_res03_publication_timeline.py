"""Publication timeline type and stop boundaries without synthesis or devices."""
from copy import deepcopy
import json
from threading import Event

import pytest

from carr_library.audio import publishing
from carr_library.audio.models import Line, ProductionPlan, Role, Scene


def measured(plan):
    rate = plan.sample_rate
    timeline = {'schema_version': plan.schema_version, 'sample_rate': rate,
                'source_sha256': plan.source_sha256, 'chapters': [], 'lines': [], 'scenes': []}
    cursor = 0
    for scene in plan.scenes:
        start = cursor
        events = []
        for line in scene.events:
            frames = 19
            events.append({'event_id': line.id, 'kind': 'line', 'start_frame': cursor - start,
                           'frames': frames, 'sha256': 'a' * 64})
            timeline['lines'].append({'event_id': line.id, 'role': line.role, 'text': line.text,
                'start_frame': cursor, 'end_frame': cursor + frames, 'literal_narration': line.literal,
                'source_start': line.source_start, 'source_end': line.source_end,
                'timing': 'Measured line boundaries; word timings unavailable.'})
            cursor += frames
        timeline['chapters'].append({'id': scene.id, 'title': scene.title, 'start_frame': start,
                                     'end_frame': cursor, 'sample_rate': rate})
        timeline['scenes'].append({'scene_id': scene.id, 'events': events})
    return timeline


def narration(rate, second):
    source = 'Я\f' + second
    scenes = (Scene('first', 'Перша', (Line('first-line', 'Narrator', 'Я', True, 0, 1),)),
              Scene('second', 'Second', (Line('second-line', 'Narrator', second, True, 2, len(source)),)))
    return ProductionPlan('Measured narration', source, (Role('Narrator'),), scenes,
                          sample_rate=rate, input_kind='narration')


@pytest.mark.parametrize('rate', [8000, 24000, 48000, 96000])
@pytest.mark.parametrize('second', ['ї\u0301', '🙂 English'])
@pytest.mark.parametrize('fault', ['valid', 'start-bool', 'end-bool', 'start-float', 'end-float',
                                  'later-start-float', 'later-end-float'])
def test_exact_narration_offsets(rate, second, fault):
    plan = narration(rate, second)
    timeline = measured(plan)
    first, later = timeline['lines']
    changes = {'start-bool': (first, 'source_start', False), 'end-bool': (first, 'source_end', True),
               'start-float': (first, 'source_start', 0.0), 'end-float': (first, 'source_end', 1.0),
               'later-start-float': (later, 'source_start', float(later['source_start'])),
               'later-end-float': (later, 'source_end', float(later['source_end']))}
    if fault != 'valid':
        row, key, value = changes[fault]
        row[key] = value
    # JSON round trip models an actual persisted timeline, including JSON booleans
    # and decimal numbers, rather than a Python-only malformed object.
    timeline = json.loads(json.dumps(timeline, ensure_ascii=False))
    before = json.dumps(timeline, ensure_ascii=False)
    if fault == 'valid':
        chapters, segments, duration = publishing._segments(plan, timeline)
        assert len(chapters) == len(segments) == 2
        assert duration == 38 / rate
        assert [(row['text'], row['source_start'], row['source_end']) for row in segments] == [
            ('Я', 0, 1), (second, 2, len(plan.original_script))]
    else:
        with pytest.raises(ValueError, match='exact source text and sample bounds'):
            publishing._segments(plan, timeline)
    assert json.dumps(timeline, ensure_ascii=False) == before


class ObservedEvents(tuple):
    def __iter__(self):
        for item in super().__iter__():
            self.visits += 1
            yield item


def script(count):
    events = ObservedEvents(Line(f'event-{i}', 'Narrator', f'Line {i}.') for i in range(count))
    events.visits = 0
    scene = Scene('scene', 'Chapter', events)
    plan = ProductionPlan('Measured script', 'Synthetic script', (Role('Narrator'),), (scene,))
    timeline = measured(plan)
    events.visits = 0
    return plan, timeline, events


@pytest.mark.parametrize('count,stop_at', [(24, 1), (24, 12), (4096, 1), (4096, 2048), (4096, 4095)])
def test_cancel_during_event_inventory(count, stop_at):
    plan, timeline, events = script(count)
    before = deepcopy(timeline)
    def check():
        if events.visits >= stop_at:
            raise InterruptedError('cancelled inventory')
    with pytest.raises(InterruptedError, match='cancelled inventory'):
        publishing._segments(plan, timeline, check)
    assert events.visits == stop_at
    assert timeline == before


@pytest.mark.parametrize('count', [1, 24, 4096])
def test_cancel_after_final_line_validation(count, monkeypatch):
    plan, timeline, _ = script(count)
    before = deepcopy(timeline)
    stop, original = Event(), publishing._text
    def text(value, label, **kwargs):
        result = original(value, label, **kwargs)
        if label == 'Spoken line' and value == f'Line {count - 1}.':
            stop.set()
        return result
    monkeypatch.setattr(publishing, '_text', text)
    def check():
        if stop.is_set():
            raise InterruptedError('cancelled assembly')
    with pytest.raises(InterruptedError, match='cancelled assembly'):
        publishing._segments(plan, timeline, check)
    assert stop.is_set() and timeline == before


@pytest.mark.parametrize('count', [1, 24, 4096])
def test_complete_unchanged_timeline(count):
    plan, timeline, _ = script(count)
    before = deepcopy(timeline)
    chapters, segments, duration = publishing._segments(plan, timeline)
    assert len(chapters) == 1 and len(segments) == count
    assert segments[0]['start_frame'] == 0 and segments[-1]['end_frame'] == 19 * count
    assert duration == 19 * count / plan.sample_rate
    assert timeline == before
