"""Final approval review preserves original model text and current authority."""
import copy
import json

import pytest

from carr_library.assistant.proposal_review import format_model_proposal_review


@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('text, warned', [
    ('Тихий ранок.', False),
    ('Tихий ранок.', True),
    ('Тихий  ранок.', True),
    ('Нова репліка.', True),
    ('Тихий ранок.\nДруга репліка.', False),
])
def test_final_review_recalculates_warning_and_shows_scope(language, text, warned):
    goal = 'Озвуч дослівно: Тихий ранок.\nДруга репліка.'
    plan = {'schema': 'carr-assistant-plan/1', 'summary': 'Edited',
            'steps': [{'tool': 'audio.plan', 'arguments': {'text': text}}],
            'scope': {'output_root': '/synthetic/output', 'max_bytes': 1048576}}
    before = copy.deepcopy(plan)
    encoded, review = format_model_proposal_review(goal, plan, language=language, reviewed=True)
    assert json.loads(encoded) == before == plan
    original = 'Початкова мета (без змін):' if language == 'uk' else 'Original goal (unchanged):'
    current = 'Поточний перевірений план і дозволи:' if language == 'uk' else 'Current reviewed plan and permissions:'
    warning = 'Попередження про точність тексту:' if language == 'uk' else 'Text-fidelity warning:'
    assert original + '\n' + goal in review
    assert current + '\n' + encoded in review
    assert (warning in review) is warned
    assert '/synthetic/output' in review
    assert 'Run' in review
    assert ('Нічого не виконано.' if language == 'uk' else 'Nothing has run.') in review
    assert 'Run remains disabled' not in review
    assert 'Запуск недоступний' not in review
    assert 'Editable model draft:' not in review


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_new_preview_after_edit_does_not_inherit_the_first_warning(language):
    goal = 'Read: Тихий ранок.'
    draft = {'schema': 'carr-assistant-plan/1', 'summary': 'Draft',
             'steps': [{'tool': 'audio.plan', 'arguments': {'text': 'Tихий ранок.'}}]}
    _, first = format_model_proposal_review(goal, draft, language=language)
    warning = 'Попередження про точність тексту:' if language == 'uk' else 'Text-fidelity warning:'
    assert warning in first
    draft['steps'][0]['arguments']['text'] = 'Тихий ранок.'
    draft['scope'] = {'output_root': '/synthetic/edited'}
    _, final = format_model_proposal_review(goal, draft, language=language, reviewed=True)
    assert warning not in final
    assert '/synthetic/edited' in final
