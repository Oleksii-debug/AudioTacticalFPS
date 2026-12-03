"""Literal narration scenes retain every form-feed boundary on save/reopen."""
from dataclasses import replace
import json

import pytest

from carr_library.audio.models import Line, ProductionPlan, Role, Scene


def make_plan(source, groups):
    """groups: one tuple of (start, end) spans per scene."""
    scenes = tuple(
        Scene(f'scene-{i}', f'Chapter {i}', tuple(
            Line(f'line-{i}-{j}', 'Narrator', source[start:end], literal=True,
                 source_start=start, source_end=end)
            for j, (start, end) in enumerate(group)))
        for i, group in enumerate(groups))
    return ProductionPlan('Source', source, (Role('Narrator'),), scenes,
                          input_kind='narration')


VALID = [
    ('abc', (((0, 3),),)),
    ('abc', (((0, 1), (1, 3)),)),
    ('a\fb', (((0, 1),), ((2, 3),))),
    ('\fa', (((0, 0),), ((1, 2),))),
    ('a\f', (((0, 1),), ((2, 2),))),
    ('a\f\fb', (((0, 1),), ((2, 2),), ((3, 4),))),
    ('\f\fa\f', (((0, 0),), ((1, 1),), ((2, 3),), ((4, 4),))),
    ('a\f \t\fb', (((0, 1),), ((2, 4),), ((5, 6),))),
    ('ма\u0301ма\r\n\ftext', (((0, 5), (5, 7)), ((8, 12),))),
    ('', (((0, 0),),)),
]

INVALID = [
    # Missing or collapsed form-feed boundaries.
    ('a\fb', (((0, 1), (2, 3)),)),
    ('\fa', (((1, 2),),)),
    ('a\f', (((0, 1),),)),
    ('a\f\fb', (((0, 1),), ((3, 4),))),
    ('\f\fa\f', (((2, 3),),)),
    # Invented scenes where the source has no separator.
    ('abc', (((0, 1),), ((1, 3),))),
    ('a', (((0, 0),), ((0, 1),))),
    ('a', (((0, 1),), ((1, 1),))),
    # Correct scene count but different partition, including relocated empty scenes.
    ('a\fb', (((0, 0),), ((0, 1), (2, 3)))),
    ('a\fb', (((0, 1), (2, 3)), ((3, 3),))),
    ('ab\fc', (((0, 1),), ((1, 2), (3, 4)))),
    ('a\fbc', (((0, 1), (2, 3)), ((3, 4),))),
    ('a\f\fb', (((0, 1),), ((3, 3),), ((3, 4),))),
    ('\fa', (((1, 1),), ((1, 2),))),
    ('a\f', (((0, 1),), ((1, 1),))),
    # Added silent events alter programme length without changing source text.
    ('abc', (((0, 0), (0, 3)),)),
    ('abc', (((0, 1), (1, 1), (1, 3)),)),
    ('abc', (((0, 3), (3, 3)),)),
    ('\fa', (((0, 0), (0, 0)), ((1, 2),))),
    ('a\f\fb', (((0, 1),), ((2, 2), (2, 2)), ((3, 4),))),
    # Previously rejected omitted/duplicated non-separator text stays rejected.
    ('abc', (((0, 1), (2, 3)),)),
    ('abc', (((0, 2), (1, 3)),)),
    ('abc', (((0, 2),),)),
]


@pytest.mark.parametrize('source,groups', VALID)
def test_source_partition_roundtrip(source, groups):
    plan = make_plan(source, groups)
    reopened = ProductionPlan.from_dict(json.loads(json.dumps(plan.to_dict())))
    assert reopened == plan
    assert reopened.source_sha256 == plan.source_sha256
    assert len(reopened.scenes) == source.count('\f') + 1


@pytest.mark.parametrize('source,groups', INVALID)
def test_rejects_modified_partition(source, groups):
    with pytest.raises(ValueError, match='Literal narration|empty source segment'):
        make_plan(source, groups)


def test_rejects_saved_json_with_collapsed_empty_chapter():
    plan = make_plan('a\f\fb', (((0, 1),), ((2, 2),), ((3, 4),)))
    wire = json.loads(json.dumps(plan.to_dict()))
    del wire['scenes'][1]
    with pytest.raises(ValueError, match='Literal narration'):
        ProductionPlan.from_dict(wire)


def test_rejects_edit_that_moves_source_boundary():
    plan = make_plan('ab\fc', (((0, 1), (1, 2)), ((3, 4),)))
    left, right = plan.scenes
    with pytest.raises(ValueError, match='Literal narration'):
        replace(plan, scenes=(replace(left, events=left.events[:1]),
                              replace(right, events=(left.events[1], *right.events))))


def test_large_partition_roundtrip():
    source = '\f'.join(['abc', '', 'x', ' \t'] * 250)
    groups, offset = [], 0
    for part in source.split('\f'):
        groups.append(((offset, offset + len(part)),))
        offset += len(part) + 1
    plan = make_plan(source, groups)
    reopened = ProductionPlan.from_dict(json.loads(json.dumps(plan.to_dict())))
    assert reopened == plan
    assert len(reopened.scenes) == 1000
