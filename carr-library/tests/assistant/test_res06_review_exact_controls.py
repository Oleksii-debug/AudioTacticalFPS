import copy
import json
import pytest
from carr_library.assistant.proposal_review import format_model_proposal_review

@pytest.mark.parametrize('language, goal_label, plan_label, explicit', [
    ('en', 'Original goal (exact JSON string):\n', 'Current reviewed plan and permissions:\n', 'Choose Run only'),
    ('uk', 'Початкова мета (точний рядок JSON):\n', 'Поточний перевірений план і дозволи:\n', 'Виберіть Run лише'),
])
@pytest.mark.parametrize('character', ['\x00', '\x1b', '\r', '\t', '\x7f', '\u0085', '\u00a0', '\u200b', '\u2028', '\u2029', '\u202e', '\u2066', '\U000e0001', '\U000e007f'])
def test_control_is_escaped_without_editing_reviewed_authority(language, goal_label, plan_label, explicit, character):
    goal = 'Original \\u202e "quoted"\n' + character + 'Привіт'
    draft = {'schema': 'carr-assistant-plan/1', 'summary': 'Review' + character, 'scope': {'output_root': 'C:/synthetic/' + character, 'max_bytes': 1048576}, 'steps': [{'tool': 'audio.plan', 'arguments': {'text': goal}}]}
    snapshot = copy.deepcopy(draft)
    encoded, review = format_model_proposal_review(goal, draft, language=language, reviewed=True)
    assert json.loads(encoded) == snapshot == draft
    assert character not in encoded and character not in review
    shown_goal = review.split(goal_label, 1)[1].split('\n\n' + plan_label, 1)[0]
    assert json.loads(shown_goal) == goal
    assert plan_label + encoded in review and explicit in review
    assert 'Text-fidelity warning:' not in review and 'Попередження про точність тексту:' not in review

@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('before, after', [('Тихий', 'Tихий'), ('a  b', 'a b'), ('і\u0308', 'ї'), ('a\n b', 'a b'), ('🎵', '🎶')])
def test_warning_survives_reviewed_edits(language, before, after):
    goal = 'Read: ' + before
    draft = {'steps': [{'tool': 'audio.plan', 'arguments': {'text': before}}]}
    encoded, review = format_model_proposal_review(goal, draft, language=language)
    assert 'warning:' not in review and 'Попередження про точність тексту:' not in review
    draft['steps'][0]['arguments']['text'] = after
    draft['scope'] = {'output_root': 'C:/synthetic', 'max_bytes': 1048576}
    snapshot = copy.deepcopy(draft)
    encoded, review = format_model_proposal_review(goal, draft, language=language, reviewed=True)
    assert json.loads(encoded) == snapshot == draft
    assert ('Text-fidelity warning:' if language == 'en' else 'Попередження про точність тексту:') in review
    assert ('Run remains disabled' if language == 'en' else 'Запуск недоступний') not in review

@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('number', [float('nan'), float('inf'), float('-inf')])
def test_nonfinite_review_cannot_generate_editable_json(language, number):
    draft = {'steps': [], 'scope': {'max_bytes': number}}
    with pytest.raises(ValueError):
        format_model_proposal_review('Read', draft, language=language, reviewed=True)
