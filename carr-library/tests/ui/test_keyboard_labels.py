from types import SimpleNamespace
import pytest
from carr_library.ui.keyboard_labels import (
    command_label, dialog_text, interface_language, matches_command,
)


@pytest.mark.parametrize(('language', 'expected'), [('uk', 'uk'), ('en', 'en'), ('sk', 'en'), (None, 'en')])
def test_language_uses_current_frame(language, expected):
    manager = SimpleNamespace(frame=SimpleNamespace(ui_language=language))
    assert interface_language(manager) == expected


def test_standalone_manager_defaults_to_english():
    assert interface_language(SimpleNamespace(frame=None)) == 'en'


@pytest.mark.parametrize(('language', 'label'), [('uk', 'Нова бібліотека'), ('en', 'New library')])
def test_main_label_reuses_menu_translation(language, label):
    command = SimpleNamespace(command_id='library.new', label='New library')
    assert command_label(language, command) == label
    assert command.command_id == 'library.new'
    assert command.label == 'New library'


@pytest.mark.parametrize('query', ['нова', 'NEW LIB', ' ctrl+n ', ''])
def test_search_both_languages_and_shortcut(query):
    command = SimpleNamespace(command_id='library.new', label='New library')
    assert matches_command('uk', command, 'Ctrl+N', query)


def test_search_does_not_return_unrelated_command():
    command = SimpleNamespace(command_id='library.new', label='New library')
    assert not matches_command('uk', command, 'Ctrl+N', 'експорт')


def test_reader_command_and_unknown_fallback():
    reader = SimpleNamespace(command_id='reader.where', label='Where am I?')
    unknown = SimpleNamespace(command_id='new.custom', label='Custom operation')
    assert command_label('uk', reader) == 'Де я?'
    assert matches_command('uk', reader, '', 'де я')
    assert command_label('uk', unknown) == 'Custom operation'


@pytest.mark.parametrize(('source', 'translated'), [
    ('Command context', 'Контекст команди'), ('Cancel', 'Скасувати'),
    ('Not assigned', 'Не призначено'), ('Command availability', 'Доступність команди'),
    ('&Run command', 'Виконати команду (&R)'), ('unavailable', 'недоступно'),
])
def test_dialog_labels(source, translated):
    assert dialog_text('uk', source) == translated
    assert dialog_text('en', source) == source


def test_unknown_diagnostic_is_not_discarded():
    assert dialog_text('uk', 'disk error 123') == 'disk error 123'
