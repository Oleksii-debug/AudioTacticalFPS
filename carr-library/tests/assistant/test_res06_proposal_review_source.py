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



@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('reviewed', [False, True])
def test_selected_settings_show_request_provenance_without_reapplying_to_json(language, reviewed):
    from carr_library.assistant.llm import AudioDraftSelection
    selected = AudioDraftSelection(title='Selected title', language='uk', format='flac', stems=False)
    selected_before = selected.to_dict()
    arguments = dict(selected_before)
    if reviewed:
        arguments.update(title='Manually edited title', language='pl', format='mp3', stems=True)
    draft = draft_for(narration('Tихий ранок.', input_kind='narration', **arguments))
    before = copy.deepcopy(draft)
    goal = 'Озвуч дослівно: Тихий ранок.'
    encoded, review = format_model_proposal_review(
        goal, draft, language=language, reviewed=reviewed, audio_selection=selected)
    assert encoded == json.dumps(before, ensure_ascii=False, indent=2, allow_nan=False)
    assert json.loads(encoded) == before == draft and selected.to_dict() == selected_before
    settings = json.dumps(selected_before, ensure_ascii=False, indent=2, allow_nan=False)
    if language == 'uk':
        original_label = 'Початкова мета (без змін):'
        choices_label = 'Параметри аудіо, які ви вибрали під час цього запиту:'
        draft_label = ('Поточний перевірений план і дозволи:' if reviewed else
                       'Редагована чернетка з пропозиції моделі та вашого вибору:')
        assert 'Попередження про точність тексту:' in review
        assert 'Нічого не виконано.' in review
        if reviewed:
            assert 'цей перегляд не застосовує їх повторно' in review
            assert 'Виберіть Run лише для явного дозволу поточного плану.' in review
        else:
            assert 'Вибрані вами параметри аудіо застосовано до цієї чернетки.' in review
            assert 'Запуск недоступний до успішного перегляду.' in review
        assert 'Редагована чернетка моделі:\n' not in review
    else:
        original_label = 'Original goal (unchanged):'
        choices_label = 'Audio settings you selected during this request:'
        draft_label = ('Current reviewed plan and permissions:' if reviewed else
                       'Editable draft derived from the model proposal and your choices:')
        assert 'Text-fidelity warning:' in review and 'Nothing has run.' in review
        if reviewed:
            assert 'preview does not apply them again' in review
            assert 'Choose Run only to authorize the current plan.' in review
        else:
            assert 'Your selected audio settings have been applied to this draft.' in review
            assert 'Run remains disabled until that preview succeeds.' in review
        assert 'Editable model draft:\n' not in review
    assert original_label + '\n' + goal in review
    assert choices_label + '\n' + settings in review
    assert draft_label + '\n' + encoded in review
    assert review.index(original_label) < review.index(choices_label) < review.index(draft_label)
    assert '"stems": false' in review
    if reviewed:
        assert '"stems": true' in review and 'Manually edited title' in review
        assert '"language": "pl"' in encoded and '"language": "uk"' in settings


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('reviewed', [False, True])
def test_none_and_all_unselected_settings_preserve_exact_existing_review(language, reviewed):
    from carr_library.assistant.llm import AudioDraftSelection
    goal = 'Read exactly: Keep  two spaces.\nОригінал.'
    draft = draft_for(narration('Changed text.'))
    old = format_model_proposal_review(goal, draft, language=language, reviewed=reviewed)
    for selection in (None, AudioDraftSelection()):
        assert format_model_proposal_review(goal, draft, language=language,
            reviewed=reviewed, audio_selection=selection) == old


def test_provenance_requires_typed_request_choices_not_an_unchecked_mapping():
    draft = draft_for(narration('Original literal.'))
    before = copy.deepcopy(draft)
    with pytest.raises(TypeError, match='typed audio settings'):
        format_model_proposal_review('Read: Original literal.', draft,
                                     audio_selection={'language': 'uk', 'stems': False})
    assert draft == before
