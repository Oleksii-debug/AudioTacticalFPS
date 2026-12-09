"""Exact original-goal visibility and advisory literal-narration comparison."""
import copy
import json

import pytest

from carr_library.assistant.proposal_review import format_model_proposal_review


def draft_for(*steps):
    return {'schema': 'carr-assistant-plan/1', 'summary': 'Review', 'steps': list(steps)}


def narration(text, *, tool='audio.plan', **args):
    return {'tool': tool, 'arguments': {'text': text, **args}}


@pytest.mark.parametrize('goal, proposed, warning', [
    ('Озвуч дослівно: Тихий ранок.', 'Тихий ранок.', False),
    ('Озвуч дослівно: Тихий ранок.', 'Tихий ранок.', True),  # Latin T, real model regression
    ('Read exactly: A quiet morning.', 'A quiet morning.', False),
    ('Read exactly: A quiet morning.', 'A Quiet morning.', True),
    ('Read exactly: one  two.', 'one two.', True),
    ('Read exactly: line 1\nline 2.', 'line 1\nline 2.', False),
    ('Read exactly: line 1\nline 2.', 'line 1 line 2.', True),
    ('Озвуч: ї.', 'ї.', True),  # canonically equivalent, not codepoint-exact
    ('Read: 🎵.', '🎵.', False),
    ('Generate an original greeting.', 'Hello, world.', True),
    ('Read: AI-голос.', 'AI-голос.', False),
])
def test_exact_literal_comparison_is_advisory_and_preserves_input(goal, proposed, warning):
    draft = draft_for(narration(proposed))
    before = copy.deepcopy(draft)
    encoded, review = format_model_proposal_review(goal, draft)
    assert json.loads(encoded) == before == draft
    assert 'Original goal (unchanged):\n' + goal in review
    assert 'Editable model draft:\n' + encoded in review
    assert ('Text-fidelity warning:' in review) is warning
    assert 'does not establish text fidelity' in review
    assert 'Nothing has run.' in review
    assert 'Run remains disabled' in review


def test_only_literal_narration_steps_receive_precise_one_based_warnings():
    draft = draft_for(
        {'tool': 'voice.list', 'arguments': {}},
        narration('altered', tool='audio.produce'),
        narration('structured text', input_kind='script'),
        {'tool': 'audio.plan', 'arguments': {'script': {'title': 'A scene'}}},
        narration('exact'),
        narration('invented'))
    encoded, review = format_model_proposal_review('Read exact.', draft)
    assert json.loads(encoded) == draft
    assert 'step(s) 2, 6 does not occur verbatim' in review
    assert 'This may be expected for newly generated text' in review


def test_original_goal_and_draft_are_separate_even_with_quotes_and_newlines():
    goal = 'Original "quote"\nSecond line\nУкраїнська.'
    draft = draft_for(narration('Second line'))
    encoded, review = format_model_proposal_review(goal, draft)
    assert review.index('Original goal (unchanged):\n') < review.index('Editable model draft:\n')
    assert 'Original goal (unchanged):\n' + goal + '\n\nEditable model draft:\n' + encoded in review
    assert 'scope' not in json.loads(encoded)


@pytest.mark.parametrize('language, label, warning', [
    ('uk', 'Початкова мета (без змін):', 'Попередження про точність тексту:'),
    ('en', 'Original goal (unchanged):', 'Text-fidelity warning:'),
])
def test_release_interface_languages_preserve_the_same_model_json(language, label, warning):
    goal = 'Озвуч дослівно: Тихий ранок.'
    draft = draft_for(narration('Tихий ранок.'))
    encoded, review = format_model_proposal_review(goal, draft, language=language)
    assert label + '\n' + goal in review
    assert warning in review
    assert json.loads(encoded) == draft
    assert encoded == format_model_proposal_review(goal, draft)[0]
