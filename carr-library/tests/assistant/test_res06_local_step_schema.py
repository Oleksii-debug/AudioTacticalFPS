"""The model wire contract must not silently fill in a missing arguments object."""
import json

import pytest

from carr_library.assistant.llm import PlanNeedsInput, parse_local_proposal
from carr_library.assistant.models import Plan, Scope


def proposal(*steps, summary='Review'):
    return {'schema': 'carr-assistant-plan/1', 'summary': summary, 'steps': list(steps)}


@pytest.mark.parametrize('tool', ['library.list', 'library.catalog', 'voice.list', 'audio.plan', 'audio.produce'])
def test_model_omitted_arguments_is_not_an_empty_object(tool):
    with pytest.raises(ValueError, match='explicit arguments object'):
        parse_local_proposal(json.dumps(proposal({'tool': tool})), Scope())


def test_model_cannot_hide_omitted_arguments_after_valid_audio_step():
    draft = proposal({'tool': 'audio.plan', 'arguments': {'text': 'Тихий ранок.'}},
                     {'tool': 'voice.list'})
    with pytest.raises(ValueError, match='explicit arguments object'):
        parse_local_proposal(json.dumps(draft), Scope())


@pytest.mark.parametrize('arguments', [None, [], '', 0, False])
def test_non_object_arguments_remain_invalid(arguments):
    with pytest.raises(ValueError):
        parse_local_proposal(json.dumps(proposal({'tool': 'voice.list', 'arguments': arguments})), Scope())


@pytest.mark.parametrize('tool', ['library.list', 'library.catalog', 'voice.list'])
def test_explicit_empty_arguments_preserve_zero_argument_tool(tool):
    scope = Scope()
    plan = parse_local_proposal(json.dumps(proposal({'tool': tool, 'arguments': {}})), scope)
    assert plan.scope is scope
    assert plan.steps[0].to_dict() == {'tool': tool, 'arguments': {}}


def test_explicit_audio_arguments_preserve_exact_literal_and_scope():
    scope = Scope(max_steps=1)
    args = {'text': 'Тихий  ранок.\r\nHello 🎵', 'input_kind': 'narration'}
    plan = parse_local_proposal(json.dumps(proposal({'tool': 'audio.plan', 'arguments': args})), scope)
    assert plan.scope is scope
    assert plan.steps[0].arguments == args


def test_generic_manual_or_saved_plan_compatibility_is_unchanged():
    plan = Plan.from_dict(proposal({'tool': 'voice.list'}), scope=Scope())
    assert plan.steps[0].arguments == {}


def test_empty_clarification_has_no_plan():
    with pytest.raises(PlanNeedsInput, match='Which voice'):
        parse_local_proposal(json.dumps(proposal(summary='Which voice?')), Scope())


def test_over_budget_steps_are_rejected_before_missing_arguments_check():
    with pytest.raises(ValueError, match='step budget'):
        parse_local_proposal(json.dumps(proposal({'tool': 'voice.list'}, {'tool': 'library.list'})),
                             Scope(max_steps=1))


@pytest.mark.parametrize('steps', [None, {}, 'voice.list', 1])
def test_non_array_steps_remain_invalid(steps):
    draft = proposal()
    draft['steps'] = steps
    with pytest.raises(ValueError, match='array'):
        parse_local_proposal(json.dumps(draft), Scope())
