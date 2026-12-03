"""Exercise localized dialogue choices through the real script transformations."""
from types import SimpleNamespace
import threading

import pytest

from carr_library.audio.models import DELIVERY_PROFILES
from carr_library.ui import dialogue_take


class Dialogs:
    def __init__(self, choices):
        self.choices = list(choices)
        self.prompts = []
        self.field_prompts = []
        self.before_choice = None

    def choose(self, parent, title, message, choices):
        self.prompts.append((title, message, tuple(choices)))
        if self.before_choice:
            self.before_choice()
        return self.choices.pop(0)

    def fields(self, parent, title, fields):
        self.field_prompts.append((title, tuple(fields)))
        return {key: value for key, _, value, _ in fields}


@pytest.fixture
def studio(monkeypatch):
    controller = SimpleNamespace(input_kind='script', project_id='stable-project',
        voice='sapi5:old', language='en',
        script='[role Question voice=sapi5:old language=en]\nQuestion: Statement {literal}\n',
        draft=SimpleNamespace(assert_source=lambda: None))
    edits = []

    def edit_script(value):
        edits.append(value)
        controller.script = value
        return True

    controller.edit_script = edit_script
    owner = SimpleNamespace(ui_language='en')
    parent = SimpleNamespace(GetParent=lambda: owner)
    messages, errors, refreshes = [], [], []
    value = SimpleNamespace(busy=False, closed=False, close_pending=False,
        controller=controller, dialog=parent, owner=owner, script=object(),
        cancelled=threading.Event(), _capture=lambda: None,
        _refresh_text=lambda: refreshes.append(True),
        _message=lambda text, **kwargs: messages.append((text, kwargs)),
        _error=lambda error: errors.append(str(error)),
        voice_rows=[dict(id='sapi5:new', name='Question {voice}', languages=['en', 'uk'], available=True)],
        messages=messages, errors=errors, edits=edits, refreshes=refreshes)
    monkeypatch.setattr(dialogue_take, 'selected_source_offsets',
        lambda control, text: (text.index('Question:') + 10, text.index('Question:') + 10))
    return value


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_role_voice_localization_keeps_role_voice_id_name_and_language_literal(monkeypatch, studio, language):
    studio.owner.ui_language = language
    dialogs = Dialogs([0, 1])
    monkeypatch.setattr(dialogue_take, 'NativeDialogs', lambda: dialogs)
    dialogue_take.show_role_voice(studio)
    assert not studio.errors and len(studio.edits) == 1
    _, _, _, line, plan = dialogue_take._current_line(studio)
    role = next(role for role in plan.roles if role.name == 'Question')
    assert role.voice == 'sapi5:new' and role.language == 'uk'
    assert line.text == 'Statement {literal}'
    assert dialogs.prompts[0][2] == ('Question {voice} — en, uk — sapi5:new',)
    assert dialogs.prompts[1][1] == 'Question {voice}'
    assert dialogs.prompts[1][2] == ('en', 'uk')
    assert 'Question' in dialogs.prompts[0][1]
    assert studio.messages[-1][1] == {'focus': True}
    if language == 'uk':
        assert dialogs.prompts[0][0] == 'Локальний голос для цієї ролі'
        assert dialogs.prompts[1][0] == 'Мова для цієї ролі'
        assert studio.messages[-1][0] == ('Для ролі Question встановлено голос Question {voice}, мова uk. '
                                         'Натисніть Ctrl+S, щоб зберегти.')
    else:
        assert dialogs.prompts[0][0] == 'Local voice for this role'
        assert studio.messages[-1][0] == ('Voice for Question set to Question {voice}, language uk. '
                                         'Press Ctrl+S to save.')


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_line_language_localization_does_not_translate_text_or_rewrite_role(monkeypatch, studio, language):
    studio.owner.ui_language = language
    studio.voice_rows[0]['id'] = 'sapi5:old'
    dialogs = Dialogs([2])
    monkeypatch.setattr(dialogue_take, 'NativeDialogs', lambda: dialogs)
    dialogue_take.show_line_language(studio)
    assert not studio.errors and len(studio.edits) == 1
    _, _, _, line, plan = dialogue_take._current_line(studio)
    role = next(role for role in plan.roles if role.name == 'Question')
    assert role.voice == 'sapi5:old' and role.language == 'en'
    assert line.language == 'uk' and line.text == 'Statement {literal}'
    assert dialogs.prompts[0][2][1:] == ('en', 'uk')
    assert 'Statement {literal}' in dialogs.prompts[0][1]
    if language == 'uk':
        assert dialogs.prompts[0][0] == 'Мова цієї репліки'
        assert dialogs.prompts[0][2][0] == 'Використовувати мову ролі (en)'
        assert studio.messages[-1][0] == 'Для репліки встановлено мову uk. Натисніть Ctrl+S, щоб зберегти.'
    else:
        assert dialogs.prompts[0][0] == 'Language for this dialogue line'
        assert dialogs.prompts[0][2][0] == 'Use role language (en)'


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('selection', range(6))
def test_delivery_choices_preserve_canonical_profile_keys_and_numeric_fields(monkeypatch, studio, language, selection):
    studio.owner.ui_language = language
    dialogs = Dialogs([selection])
    monkeypatch.setattr(dialogue_take, 'NativeDialogs', lambda: dialogs)
    dialogue_take.show_line_delivery(studio)
    assert not studio.errors and len(studio.edits) == 1
    line = dialogue_take._current_line(studio)[3]
    assert line.text == dialogs.prompts[0][1] == 'Statement {literal}'
    if selection < len(DELIVERY_PROFILES):
        assert line.delivery.profile == tuple(DELIVERY_PROFILES)[selection]
        assert tuple(field[0] for field in dialogs.field_prompts[0][1]) == ('tempo', 'pitch', 'gain', 'pause_after')
    else:
        assert line.delivery is None and not dialogs.field_prompts
    if language == 'uk':
        assert dialogs.prompts[0][0] == 'Подача цієї репліки'
        assert dialogs.prompts[0][2] == ('Твердження', 'Запитання', 'Вигук', 'Стримана відповідь',
                                         'Іронічна відповідь', 'Використовувати лише налаштування ролі')
        assert studio.messages[-1][0] == 'Подачу репліки оновлено. Збережіть проєкт, щоб зберегти зміну.'
    else:
        assert dialogs.prompts[0][0] == 'Delivery for this line'


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_cancelled_or_stale_voice_choice_does_not_mutate_the_script(monkeypatch, studio, language):
    studio.owner.ui_language = language
    original = studio.controller.script
    dialogs = Dialogs([None])
    monkeypatch.setattr(dialogue_take, 'NativeDialogs', lambda: dialogs)
    dialogue_take.show_role_voice(studio)
    assert studio.controller.script == original and not studio.edits
    dialogs.choices = [0, 1]
    dialogs.before_choice = lambda: setattr(studio.controller, 'project_id', 'another-project')
    dialogue_take.show_role_voice(studio)
    assert studio.controller.script == original and not studio.edits
    assert not studio.messages
    assert studio.errors == [(
        'Сценарій змінився під час вибору голосу. Виберіть роль знову.' if language == 'uk' else
        'The script changed while choosing the voice. Choose the role again.'
    )]


def test_async_voice_result_uses_captured_language_without_touching_native_parent(monkeypatch, studio):
    studio.owner.ui_language = 'uk'
    studio.voice_rows = []
    pending = []
    studio._run = lambda title, work, done: pending.append((title, done))
    monkeypatch.setattr(dialogue_take, 'NativeDialogs', lambda: Dialogs([]))
    dialogue_take.show_role_voice(studio)
    assert pending[0][0] == 'Пошук установлених локальних голосів для цієї ролі'
    studio.dialog.GetParent = lambda: pytest.fail('A late callback must not traverse a native parent.')
    pending[0][1]([])
    assert studio.errors == ['Немає доступного локального голосу із заявленою мовою. Перевірте профілі локальних рушіїв.']
    assert not studio.edits
