"""Receiver ordinary and explicit draft-selection proposal display boundary."""
import json

import pytest

from carr_library.assistant.llm import (
    AudioDraftSelection, PlanNeedsInput, _apply_audio_draft_selection,
    parse_local_proposal,
)
from carr_library.assistant.models import Scope

SCRIPT = 'Guide: Початок?\r\n[pause 0.25]\nGuest: End.\n'


def proposal(summary, clarification=False):
    return json.dumps({'schema': 'carr-assistant-plan/1', 'summary': summary,
        'steps': [] if clarification else [{'tool': 'audio.plan',
                  'arguments': {'text': SCRIPT, 'input_kind': 'script'}}]})


@pytest.mark.parametrize('control', ['\x1b', '\x07', '\x08', '\r', '\t', '\x7f', '\x85', '\u202e', '\u2066'])
@pytest.mark.parametrize('clarification', [True, False])
def test_model_summary_rejects_display_controls(control, clarification):
    with pytest.raises(ValueError, match='Invalid local model (clarification|plan summary)'):
        parse_local_proposal(proposal('Review' + control + 'Draft', clarification), Scope())


@pytest.mark.parametrize('summary', ['', 'Огляд сцени — Review 🎵', 'Огляд\nReview'])
def test_printable_summary_retains_exact_script_and_explicit_choices(summary):
    scope = Scope()
    plan = parse_local_proposal(proposal(summary), scope)
    assert plan.scope is scope and plan.summary == summary
    assert plan.steps[0].arguments == {'text': SCRIPT, 'input_kind': 'script'}
    selected = _apply_audio_draft_selection(plan, AudioDraftSelection(title='Мій заголовок', stems=False))
    assert selected.steps[0].arguments == {
        'text': SCRIPT, 'input_kind': 'script', 'title': 'Мій заголовок', 'stems': False}


def test_inert_question_has_no_submission_claim():
    with pytest.raises(PlanNeedsInput, match='No plan was submitted'):
        parse_local_proposal(proposal('Який голос?\nWhich voice?', True), Scope())
