"""Selected-script proposals retain their exact source and review-display boundary."""
import json

import pytest

from carr_library.assistant.llm import parse_local_proposal
from carr_library.assistant.models import Scope


SCRIPT = 'Guide: Початок?\r\n[pause 0.25]\nGuest: End.\n'


def proposal(summary):
    return json.dumps({'schema': 'carr-assistant-plan/1', 'summary': summary,
                       'steps': [{'tool': 'audio.plan',
                                  'arguments': {'selected_source': 'script'}}]})


@pytest.mark.parametrize('control', ['\x1b', '\x07', '\x08', '\r', '\t', '\x7f', '\x85', '\u202e', '\u2066'])
def test_selected_script_summary_rejects_display_controls(control, tmp_path):
    scope = Scope(output_root=tmp_path)
    with pytest.raises(ValueError, match='Invalid local model plan summary'):
        parse_local_proposal(proposal('Review' + control + 'Draft'), scope, selected_script=SCRIPT)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('summary', ['', 'Огляд сцени — Review 🎵', 'Огляд\nReview'])
def test_selected_script_summary_keeps_printable_text_and_exact_source(summary, tmp_path):
    scope = Scope(output_root=tmp_path)
    plan = parse_local_proposal(proposal(summary), scope, selected_script=SCRIPT)
    assert plan.scope is scope and plan.summary == summary
    step, = plan.steps
    assert step.tool == 'audio.plan'
    assert step.arguments == {'text': SCRIPT, 'input_kind': 'script'}
    assert step.arguments['text'].encode('utf-8') == SCRIPT.encode('utf-8')
    assert not list(tmp_path.iterdir())
