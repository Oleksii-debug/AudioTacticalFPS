"""An exact goal is retained for comparison, not injected into review controls."""
import json

import pytest
from carr_library.assistant.proposal_review import format_model_proposal_review


@pytest.mark.parametrize('character', ['\u202e', '\u2066', '\u2069', '\x1b', '\r', '\t',
                                       '\u2028', '\u2029', '\u200b', '\U000e0001'])
@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('reviewed', [False, True])
def test_original_goal_controls_are_losslessly_escaped(character, language, reviewed):
    passage = 'Тихий' + character + ' ранок. Literal \\u202e.\nHello.'
    goal = 'Read: ' + passage
    draft = {'schema': 'carr-assistant-plan/1', 'summary': 'Review',
             'steps': [{'tool': 'audio.plan', 'arguments': {'text': passage}}]}
    encoded, review = format_model_proposal_review(goal, draft, language=language, reviewed=reviewed)
    label = ('Початкова мета (точний рядок JSON):' if language == 'uk' else
             'Original goal (exact JSON string):')
    display = review.split(label + '\n', 1)[1].split('\n\n', 1)[0]
    assert json.loads(display) == goal
    assert character not in review and character not in encoded
    assert json.loads(encoded) == draft
    warning = 'Попередження про точність тексту:' if language == 'uk' else 'Text-fidelity warning:'
    assert warning not in review
    draft['steps'][0]['arguments']['text'] = passage.replace(character, '', 1)
    _, drift_review = format_model_proposal_review(goal, draft, language=language, reviewed=reviewed)
    assert warning in drift_review


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_normal_multiline_goal_remains_directly_readable(language):
    goal = 'Озвуч: Тихий  ранок.\nHello 🎵. ї\u0301. العربية. Literal \\u202e.'
    draft = {'steps': [{'tool': 'audio.plan', 'arguments': {'text': goal}}]}
    encoded, review = format_model_proposal_review(goal, draft, language=language)
    label = 'Початкова мета (без змін):' if language == 'uk' else 'Original goal (unchanged):'
    assert label + '\n' + goal in review
    assert json.loads(encoded) == draft
