"""Literal fidelity prompt and review instructions; no claim of model accuracy."""
import copy
import json

import pytest

from carr_library.assistant.llm import SYSTEM, local_plan_request, parse_local_proposal
from carr_library.assistant.models import Scope
from carr_library.assistant.proposal_review import format_model_proposal_review


@pytest.mark.parametrize('literal', [
    'Тихий ранок.', 'Їжак і ґедзь.', 'Єдність — це сила.',
    'A quiet morning.', 'T is not Т.', 'AI-голос.',
    'one  two.', 'line 1\nline 2.', 'і\u0308', 'ї',
    'Quote: "hello" \\ path.', '🎵',
])
def test_literal_request_and_response_keep_exact_codepoints(literal):
    instruction = 'Озвуч дослівно / Read exactly: ' + literal
    request = local_plan_request(instruction)
    assert 'copy the\nuser-selected passage character for character' in SYSTEM
    assert 'Cyrillic Т is not Latin T' in SYSTEM
    assert 'decoded text is identical' in SYSTEM
    assert 'compare the decoded text' in SYSTEM
    assert json.loads(request.text[len(SYSTEM):]) == {'instruction': instruction}
    raw = json.dumps({'schema': 'carr-assistant-plan/1', 'summary': 'Review',
                      'steps': [{'tool': 'audio.plan',
                                 'arguments': {'text': literal, 'input_kind': 'narration'}}]},
                     ensure_ascii=True)
    scope = Scope()
    plan = parse_local_proposal(raw, scope)
    assert plan.scope is scope
    assert plan.steps[0].arguments['text'] == literal
    assert not scope.allow_create and not scope.allow_full_backup


@pytest.mark.parametrize('language, edit_hint, original_label', [
    ('en', 'Review or edit the model draft', 'Original goal (unchanged):'),
    ('uk', 'Перегляньте або відредагуйте чернетку моделі', 'Початкова мета (без змін):'),
])
@pytest.mark.parametrize('proposed', ['Тихий ранок.', 'Tихий ранок.'])
def test_review_directs_editing_to_draft_not_read_only_original(language, edit_hint, original_label, proposed):
    goal = 'Озвуч дослівно: Тихий ранок.'
    draft = {'schema': 'carr-assistant-plan/1', 'summary': 'Review',
             'steps': [{'tool': 'audio.plan', 'arguments': {'text': proposed}}]}
    before = copy.deepcopy(draft)
    encoded, review = format_model_proposal_review(goal, draft, language=language)
    assert edit_hint in review
    assert original_label + '\n' + goal in review
    assert json.loads(encoded) == draft == before
    assert 'Review or edit the goal' not in review
    assert 'Перегляньте або відредагуйте мету' not in review
    assert ('Text-fidelity warning:' if language == 'en' else
            'Попередження про точність тексту:') in review if proposed != 'Тихий ранок.' else (
                ('Text-fidelity warning:' if language == 'en' else
                 'Попередження про точність тексту:') not in review)
