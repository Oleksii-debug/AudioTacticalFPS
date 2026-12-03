"""A saved multi-chapter plan must agree with the publication event namespace."""
from dataclasses import replace
from itertools import product
import json

import pytest

from carr_library.audio.models import Line, Pause, Sound, Role, Scene, ProductionPlan
from carr_library.audio.production import parse_script, plan_narration, save_plan, load_plan


def event(kind, identifier):
    if kind == 'line':
        return Line(identifier, 'Narrator', 'Same words.')
    if kind == 'pause':
        return Pause(identifier, 0.1)
    return Sound(identifier, 'reaction.wav')


def project(scenes, version):
    return ProductionPlan('Book', 'Same words.', (Role('Narrator'),), tuple(scenes),
                          schema_version=version,
                          audio_schema_version=3 if version == 4 else None)


@pytest.mark.parametrize('first,second,version,gap',
    list(product(('line', 'pause', 'sound'), ('line', 'pause', 'sound'),
                 (1, 2, 3, 4), (0, 1, 11))))
def test_cross_chapter_identity(first, second, version, gap):
    chapters = [Scene('s0', 'First', (event(first, 'event-0'),))]
    chapters += [Scene(f's{i+1}', 'Middle', (Line(f'middle-{i}', 'Narrator', 'Same words.'),))
                 for i in range(gap)]
    chapters.append(Scene('last', 'Last', (event(second, 'event-1'),)))
    valid = project(chapters, version)
    wire = json.loads(json.dumps(valid.to_dict()))
    assert ProductionPlan.from_dict(wire) == valid
    # Distinct chapter IDs do not authorize a repeated global event ID.
    bad_chapters = [*chapters[:-1], replace(chapters[-1], events=(event(second, 'event-0'),))]
    with pytest.raises(ValueError, match='Event identities must be unique'):
        project(bad_chapters, version)
    wire['scenes'][-1]['events'][0]['id'] = 'event-0'
    with pytest.raises(ValueError, match='Event identities must be unique'):
        ProductionPlan.from_dict(wire)


@pytest.mark.parametrize('chapters', (2, 12, 1000, 10000))
def test_late_collision_in_large_project(chapters):
    scenes = tuple(Scene(f's{i}', f'Chapter {i+1}', (Line(f'e{i}', 'Narrator', 'Same words.'),))
                   for i in range(chapters))
    assert len(project(scenes, 1).scenes) == chapters
    bad = (*scenes[:-1], replace(scenes[-1], events=(replace(scenes[-1].events[0], id='e0'),)))
    with pytest.raises(ValueError, match='Event identities must be unique'):
        project(bad, 1)


def test_literal_narration_reopen_preserves_offsets_and_rejects_repeated_id(tmp_path):
    source = 'Мо́ва.\fМо́ва.'
    plan = plan_narration(source, language='uk')
    path = tmp_path / 'plan.json'
    save_plan(plan, path)
    assert load_plan(path) == plan
    wire = json.loads(path.read_text(encoding='utf-8'))
    wire['scenes'][1]['events'][0]['id'] = wire['scenes'][0]['events'][0]['id']
    path.write_text(json.dumps(wire, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(ValueError, match='Event identities must be unique'):
        load_plan(path)


def test_two_roles_repeated_content_and_take_are_valid(tmp_path):
    script = ('[role A voice=v1 language=uk]\n[role B voice=v2 language=uk]\n'
              '# First\n[delivery profile=question]\nA: Так?\n'
              '[take same.wav]\nB: Так.\n[sound reaction.wav]\n'
              '# Second\n[delivery profile=question]\nA: Так?\n'
              '[take same.wav]\nB: Так.\n[sound reaction.wav]\n')
    plan = parse_script(script)
    events = [event for scene in plan.scenes for event in scene.events]
    assert len({event.id for event in events}) == len(events) == 6
    assert events[0].text == events[3].text
    assert events[1].selected_take == events[4].selected_take == 'same.wav'
    path = tmp_path / 'plan.json'
    save_plan(plan, path)
    assert load_plan(path) == plan
