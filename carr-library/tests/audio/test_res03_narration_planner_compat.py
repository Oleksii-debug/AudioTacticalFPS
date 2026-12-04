"""The canonical literal planner must satisfy the exact scene partition contract."""
import hashlib
import json

import pytest

from carr_library.audio.models import ProductionPlan
from carr_library.audio.production import plan_narration


@pytest.mark.parametrize('source', [
    'Narrator: literal role label',
    '# Heading\n[pause 2]\nLiteral text',
    '\fFirst',
    'Last\f',
    'One\f\fTwo',
    '\f\fОдин\f\f',
    'One\f \t\fTwo',
    'ма\u0301ма\r\n\fSlovak: ľščťžýáíé',
    'x' * 6999 + 'а\u0301' + 'y' * 7001 + '\fEnd',
    'x' * 6999 + '\r\n' + 'y' * 7001 + '\fEnd',
    pytest.param('a' * 21001 + '\f\f' + 'b' * 14001, id='long-empty-chapter'),
    '\f'.join(['Chapter', '', ' \t', 'Глава'] * 250),
])
def test_canonical_narration_preserves_each_source_segment(source):
    plan = plan_narration(source, language='uk')
    assert plan.original_script == source
    assert plan.source_sha256 == hashlib.sha256(source.encode('utf-8')).hexdigest()
    pages = source.split('\f')
    assert len(plan.scenes) == len(pages)
    offset = 0
    for page, scene in zip(pages, plan.scenes, strict=True):
        assert ''.join(event.text for event in scene.events) == page
        assert scene.events[0].source_start == offset
        assert scene.events[-1].source_end == offset + len(page)
        if not page:
            assert len(scene.events) == 1
        else:
            assert all(event.text for event in scene.events)
        offset += len(page) + 1
    assert ProductionPlan.from_dict(json.loads(json.dumps(plan.to_dict()))) == plan
