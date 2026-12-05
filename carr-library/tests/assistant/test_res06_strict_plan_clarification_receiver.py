"""Receive the remaining strict JSON and clarification contracts from #205."""
import json

import pytest

from carr_library.assistant.llm import PlanNeedsInput, parse_local_proposal
from carr_library.assistant.models import Plan, Scope
from carr_library.assistant.planner import preview


@pytest.mark.parametrize('raw', [
    '{"steps":[{"tool":"shell","tool":"voice.list"}]}',
    '{"steps":[{"tool":"audio.plan","arguments":{"text":"old","text":"new"}}]}',
    '{"steps":[{"tool":"voice.list"}],"st\\u0065ps":[{"tool":"voice.list"}]}',
    '{"steps":[{"tool":"voice.list"}],"summary":"old","summary":"new"}',
    '{"steps":[{"tool":"voice.list"}],"summary":NaN,"summary":"new"}',
    '{"steps":[{"tool":"voice.list"}],"summary":Infinity,"summary":"new"}',
    '{"steps":[{"tool":"voice.list"}],"summary":-Infinity,"summary":"new"}',
    '{"steps":[{"tool":"voice.list"}],"summary":1e999,"summary":"new"}',
    '{"steps":[{"tool":"voice.list"}],"summary":-1e999,"summary":"new"}',
])
def test_direct_and_manual_plan_reject_ambiguous_json(raw):
    scope = Scope()
    for parse in (lambda: Plan.from_json(raw, scope=scope),
                  lambda: preview(raw, scope)):
        with pytest.raises(ValueError):
            parse()


def test_direct_plan_roundtrip_keeps_caller_scope_and_literal():
    scope = Scope(max_steps=1)
    raw = json.dumps({'steps': [{'tool': 'audio.plan', 'arguments': {
        'text': 'Тихий  ранок.\r\nHello 🎵', 'input_kind': 'narration'}}]})
    plan = Plan.from_json(raw, scope=scope)
    assert plan.scope is scope
    assert plan.steps[0].arguments['text'] == 'Тихий  ранок.\r\nHello 🎵'
    assert Plan.from_json(plan.to_json()).digest == plan.digest
    assert preview(raw, scope).digest == plan.digest


def clarification(summary):
    return json.dumps({'schema': 'carr-assistant-plan/1',
                       'summary': summary, 'steps': []})


@pytest.mark.parametrize('summary', [
    'Which voice?', 'Який голос?\nЯка мова?', 'Ktorý hlas?',
    'أي صوت؟', '哪个声音？', 'Quelle voix ?', 'x' * 2049,
])
def test_clarification_is_inert_and_preserves_printable_text(summary):
    with pytest.raises(PlanNeedsInput) as exc:
        parse_local_proposal(clarification(summary), Scope())
    assert summary in str(exc.value)
    assert 'untrusted text' in str(exc.value)
    assert 'No plan was submitted' in str(exc.value)


@pytest.mark.parametrize('summary', [
    '\x1b[31m', 'line\rnext', 'tab\ttext', '\u202efoo', '\u200bfoo',
    '\x00', '\ud800', '', '   ', None, [], {}, 2,
])
def test_control_or_invalid_clarification_never_becomes_displayable_question(summary):
    with pytest.raises(ValueError) as exc:
        parse_local_proposal(clarification(summary), Scope())
    assert not isinstance(exc.value, PlanNeedsInput)
