"""Reject malformed/unbounded plans before the typed executor or filesystem."""
import json

import pytest

from carr_library.assistant import models
from carr_library.assistant.models import Plan, Scope, Step


@pytest.mark.parametrize('tool', [[], {}, ['audio.plan'], {'tool': 'audio.plan'}, None, 1, True, 'unknown.tool'])
def test_invalid_tool_identity_is_a_value_error(tool):
    with pytest.raises(ValueError, match='tool is not allowed'):
        Plan.from_dict({'steps': [{'tool': tool, 'arguments': {}}]}, scope=Scope())


def test_deep_tool_arguments_are_a_value_error():
    nested = []
    for _ in range(65):
        nested = [nested]
    with pytest.raises(ValueError, match='bounded JSON'):
        Step('audio.plan', {'script': nested})


def test_opaque_tool_arguments_are_a_value_error():
    with pytest.raises(ValueError, match='bounded JSON'):
        Step('audio.plan', {'script': object()})


def test_over_budget_steps_are_not_constructed(monkeypatch):
    scope = Scope(max_steps=1)
    def forbidden(*args, **kwargs):
        raise AssertionError('An over-budget plan reached per-step JSON conversion')
    monkeypatch.setattr(models, 'Step', forbidden)
    with pytest.raises(ValueError, match='step budget'):
        Plan.from_dict({'steps': [{'tool': 'audio.plan'}] * 2}, scope=scope)


@pytest.mark.parametrize('roots', ['.', {'x': 'y'}, [None], [''], [' ', '.'], ['.', '.']])
def test_invalid_input_roots_are_rejected_before_resolution(monkeypatch, roots):
    def forbidden(*args, **kwargs):
        raise AssertionError('Invalid input roots reached filesystem resolution')
    monkeypatch.setattr(models, 'local_path', forbidden)
    with pytest.raises(ValueError, match='input roots'):
        Scope(input_roots=roots, max_files=1)


@pytest.mark.parametrize('seconds', [10**400, -(10**400), float('inf'), float('nan'), True, 0, -1])
def test_invalid_time_budget(seconds):
    with pytest.raises(ValueError, match='time budget'):
        Scope(max_seconds=seconds)


def test_valid_review_plan_roundtrip_is_inert(tmp_path):
    scope = Scope(input_roots=[str(tmp_path)], max_files=1, max_steps=1, max_seconds=.25)
    doc = {'schema': 'carr-assistant-plan/1', 'summary': 'Review only', 'steps': [
        {'tool': 'audio.plan', 'arguments': {'text': 'Привіт! Hello.', 'voice_ids': ['sapi5:fixture']}}]}
    original = json.dumps(doc, ensure_ascii=False)
    plan = Plan.from_json(original, scope=scope)
    assert plan.scope == scope
    assert plan.steps[0].arguments == doc['steps'][0]['arguments']
    assert Plan.from_json(plan.to_json()).digest == plan.digest
    assert not list(tmp_path.iterdir())


def test_step_arguments_remain_a_detached_copy():
    args = {'text': 'Hello', 'voice_ids': ['sapi5:fixture']}
    step = Step('audio.plan', args)
    args['voice_ids'].append('invented:other')
    assert step.arguments['voice_ids'] == ['sapi5:fixture']


def test_invalid_explicit_scope_is_rejected():
    with pytest.raises(ValueError, match='scope'):
        Plan.from_dict({'steps': [{'tool': 'audio.plan'}]}, scope=object())


def test_scope_cannot_be_expanded_by_proposal(tmp_path):
    scope = Scope(max_files=1)
    with pytest.raises(PermissionError):
        Plan.from_dict({'scope': Scope(input_roots=[tmp_path]).to_dict(),
                        'steps': [{'tool': 'audio.plan'}]}, scope=scope)


def test_normal_nested_structured_proposal_remains_data():
    payload = {'script': {'scenes': [{'events': [{'kind': 'line',
        'delivery': {'profile': 'dry', 'pause_after': .2}}]}]}}
    assert Step('audio.plan', payload).arguments == payload
