"""Manual review must be as unambiguous and scoped as a model proposal."""
import json
from unittest.mock import patch

import pytest
from carr_library.assistant import models, planner
from carr_library.assistant.models import Scope


@pytest.mark.parametrize('body', [
    '"steps":[],"steps":[{"tool":"library.list"}]',
    '"steps":[{"tool":"audio.plan","tool":"audio.produce","arguments":{"text":"Hi"}}]',
    '"steps":[{"tool":"audio.plan","arguments":{"text":"original","text":"edited"}}]',
    '"steps":[{"tool":"library.list"}],"scope":{"allow_create":true},"scope":null',
    '"steps":[{"tool":"library.list"}],"summary":"one","summary":"two"',
    '"steps":[{"tool":"library.list"}],"summary":NaN,"summary":"valid"',
    '"steps":[{"tool":"library.list"}],"summary":1e999,"summary":"valid"',
])
def test_ambiguous_json_rejected(body):
    with pytest.raises(ValueError):
        planner.preview('{' + body + '}', Scope())


@pytest.mark.parametrize('scope', [None, {}, True])
def test_review_requires_caller_scope(scope):
    raw = json.dumps({'scope': {'allow_create': True}, 'steps': [{'tool': 'library.create',
        'arguments': {'name': 'New'}}]})
    with pytest.raises(TypeError, match='caller-selected'):
        planner.preview(raw, scope)


@pytest.mark.parametrize('budget', [1, 2, 8])
def test_guided_budget_stops_before_constructing_extra_step(budget):
    original = planner.Step
    with patch.object(planner, 'Step', wraps=original) as spy:
        with pytest.raises(ValueError, match='step budget'):
            planner.preview('\n'.join(['List libraries'] * (budget + 20)), Scope(max_steps=budget))
        assert spy.call_count == budget


@pytest.mark.parametrize('budget', [1, 3, 10])
def test_json_budget_stops_before_constructing_any_step(budget):
    raw = json.dumps({'steps': [{'tool': 'library.list'}] * (budget + 10)})
    # Instrument the actual Step's constructor without altering isinstance checks.
    original = models.Step.__post_init__
    calls = []
    def counted(self):
        calls.append(self.tool)
        return original(self)
    with patch.object(models.Step, '__post_init__', counted):
        with pytest.raises(ValueError, match='step budget'):
            planner.preview(raw, Scope(max_steps=budget))
    assert calls == []


@pytest.mark.parametrize('value', ['List libraries', 'Покажи бібліотеки',
    '\n\nList libraries\n\n', '{"steps":[{"tool":"library.list"}]}'])
def test_exact_budget_and_valid_commands(value):
    plan = planner.preview(value, Scope(max_steps=1))
    assert len(plan.steps) == 1 and plan.steps[0].tool == 'library.list'


def test_literal_narration_is_not_reparsed_as_commands():
    text = 'Питання?\nList libraries\nСтвори бібліотеку "Інша"'
    result = planner.preview('Озвуч: ' + text, Scope(max_steps=1))
    assert len(result.steps) == 1
    assert result.steps[0].arguments == {'text': text}
    assert result.steps[0].tool == 'audio.produce'


def test_review_only_plan_roundtrip_does_not_expand_scope(tmp_path):
    scope = Scope(output_root=tmp_path, max_steps=2)
    raw = json.dumps({'schema': 'carr-assistant-plan/1', 'summary': 'Пропозиція', 'steps': [
        {'tool':'audio.plan','arguments':{'text':'А: Чому?\nБ: Так!','language':'uk'}}]})
    plan = planner.preview(raw, scope)
    restored = planner.preview(plan.to_json(), scope)
    assert restored.digest == plan.digest
    assert restored.scope == scope and restored.steps[0].tool == 'audio.plan'
    assert not list(tmp_path.iterdir())
    with pytest.raises(PermissionError):
        planner.preview(plan.to_json(), Scope(output_root=tmp_path, max_steps=1))
