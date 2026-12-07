"""Model-supplied review metadata must not contain display controls."""
import json

import pytest

from carr_library.assistant.llm import PlanNeedsInput, parse_local_proposal
from carr_library.assistant.models import Scope


SCRIPT = 'Guide: Початок?\r\n[pause 0.25]\nGuest: End.\n'


def proposal(summary, route):
    args = {'selected_source': 'script'} if route == 'selected' else {
        'text': SCRIPT, 'input_kind': 'script'}
    steps = [] if route == 'clarification' else [{'tool': 'audio.plan', 'arguments': args}]
    return json.dumps({'schema': 'carr-assistant-plan/1', 'summary': summary, 'steps': steps})


@pytest.mark.parametrize('route', ['ordinary', 'selected'])
@pytest.mark.parametrize('control', ['\x1b', '\x07', '\x08', '\r', '\t', '\x7f', '\x85', '\u202e', '\u2066'])
def test_model_plan_summary_rejects_display_controls(route, control):
    scope = Scope()
    kwargs = {'selected_script': SCRIPT} if route == 'selected' else {}
    with pytest.raises(ValueError, match='Invalid local model plan summary'):
        parse_local_proposal(proposal('Review' + control + 'Draft', route), scope, **kwargs)


@pytest.mark.parametrize('route', ['ordinary', 'selected'])
@pytest.mark.parametrize('summary', ['', 'Огляд сцени — Review 🎵', 'Огляд\nReview'])
def test_printable_summary_and_exact_script_are_retained(route, summary):
    scope = Scope()
    kwargs = {'selected_script': SCRIPT} if route == 'selected' else {}
    plan = parse_local_proposal(proposal(summary, route), scope, **kwargs)
    assert plan.scope is scope and plan.summary == summary
    step, = plan.steps
    assert step.tool == 'audio.plan'
    assert step.arguments == {'text': SCRIPT, 'input_kind': 'script'}


def test_clarification_keeps_its_inert_display_contract():
    with pytest.raises(ValueError, match='Invalid local model clarification'):
        parse_local_proposal(proposal('Question\x1b', 'clarification'), Scope())
    with pytest.raises(PlanNeedsInput, match='No plan was submitted'):
        parse_local_proposal(proposal('Який голос?\nWhich voice?', 'clarification'), Scope())
