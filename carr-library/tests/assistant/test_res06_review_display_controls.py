"""Keep invisible model text explicit without changing a reviewed plan."""
import copy
import json

import pytest
from carr_library.assistant.proposal_review import format_model_proposal_review


@pytest.mark.parametrize('character', ['\u202e', '\u2066', '\u2069', '\u200b',
                                       '\u200d', '\u2028', '\u2029', '\x7f',
                                       '\x85', '\u00a0', '\U000e0001'])
@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('reviewed', [False, True])
def test_model_controls_are_escaped_without_changing_decoded_plan(character, language, reviewed):
    draft = {'schema': 'carr-assistant-plan/1', 'summary': 'Proposed' + character,
             'steps': [{'tool': 'audio.plan', 'arguments': {
                 'text': 'Українська ' + character + 'English',
                 'title': 'Scene' + character, 'input_kind': 'narration'}}]}
    if reviewed:
        draft['scope'] = {'output_root': 'C:/review' + character}
    original = copy.deepcopy(draft)
    encoded, review = format_model_proposal_review('Create a greeting.', draft,
                                                    language=language, reviewed=reviewed)
    assert character not in encoded and character not in review
    assert json.dumps(character, ensure_ascii=True)[1:-1] in encoded
    assert encoded in review
    assert json.loads(encoded) == original == draft


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_printable_multilingual_text_and_original_goal_remain_exact(language):
    goal = 'Озвуч: Тихий  ранок.\nHello 🎵. ї\u0301. العربية.'
    draft = {'schema': 'carr-assistant-plan/1', 'summary': 'Огляд / Review',
             'steps': [{'tool': 'audio.plan', 'arguments': {'text': goal}}]}
    encoded, review = format_model_proposal_review(goal, draft, language=language)
    assert encoded == json.dumps(draft, ensure_ascii=False, indent=2, allow_nan=False)
    assert goal in review and encoded in review
    assert json.loads(encoded) == draft
