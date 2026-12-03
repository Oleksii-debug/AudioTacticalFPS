"""The review identifies the editable draft, never the read-only original."""
import copy
import json

import pytest

from carr_library.assistant.proposal_review import format_model_proposal_review


@pytest.mark.parametrize('language, hint, obsolete, original, final', [
    ('en', 'Review or edit the model draft', 'Review or edit the goal',
     'Original goal (unchanged):', 'Current reviewed plan and permissions:'),
    ('uk', 'Перегляньте або відредагуйте чернетку моделі', 'Перегляньте або відредагуйте мету',
     'Початкова мета (без змін):', 'Поточний перевірений план і дозволи:'),
])
@pytest.mark.parametrize('arguments, warn', [
    ({'text': 'Тихий ранок.'}, False),
    ({'text': 'Tихий ранок.'}, True),
    ({'text': '[role Narrator]\nNarrator: Hello', 'input_kind': 'script'}, False),
])
@pytest.mark.parametrize('reviewed', [False, True])
def test_edit_target(language, hint, obsolete, original, final, arguments, warn, reviewed):
    goal = 'Озвуч дослівно: Тихий ранок.'
    draft = {'schema': 'carr-assistant-plan/1', 'summary': 'Review',
             'steps': [{'tool': 'audio.plan', 'arguments': copy.deepcopy(arguments)}]}
    if reviewed:
        draft['scope'] = {'allow_create': False, 'allow_full_backup': False}
    before = copy.deepcopy(draft)
    encoded, review = format_model_proposal_review(goal, draft, language=language, reviewed=reviewed)
    assert original + '\n' + goal in review
    assert json.loads(encoded) == draft == before
    marker = 'Text-fidelity warning:' if language == 'en' else 'Попередження про точність тексту:'
    assert (marker in review) == warn
    assert obsolete not in review
    if reviewed:
        assert hint not in review
        assert final in review
    else:
        assert hint in review
        assert final not in review
