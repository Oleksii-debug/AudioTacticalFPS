"""RES-13: real registry/manager diagnostics preserve literal command labels."""
from types import SimpleNamespace
from unittest.mock import Mock
import pytest

from carr_library.ui.command_registry import CommandRegistry, CommandSpec, ShortcutError
from carr_library.ui.keyboard_labels import dialog_text, localize_load_notice
from carr_library.ui.keyboard_settings import KeyboardManager, KeyboardSettingsDialog

FIRST = 'Alpha" and "Beta & {x}'
SECOND = 'Другий in the reader context. Clear or change one assignment.'
EN = f'Ctrl+J is assigned to both "{SECOND}" and "{FIRST}" in the main context. Clear or change one assignment.'
UK = f'Ctrl+J призначено двом командам: "{SECOND}" і "{FIRST}" у контексті Головне вікно. Вилучіть або змініть одне призначення.'


def registry():
    return CommandRegistry((CommandSpec('a', FIRST, 'main', 'Ctrl+J'),
                            CommandSpec('b', SECOND, 'main', 'Ctrl+K')))


def draft(manager, language, value):
    command = manager.registry.get('b')
    return SimpleNamespace(
        original_store=manager.store, original_overrides={}, manager=manager,
        draft={}, contexts=['main'], rows=[command],
        context=SimpleNamespace(GetSelection=lambda: 0),
        shortcut=SimpleNamespace(GetValue=lambda: value),
        _selected=lambda: command, rebuild=Mock(), dialog=Mock(),
        wx=SimpleNamespace(ID_OK=1), tr=lambda message: dialog_text(language, message),
        _message=Mock())


@pytest.mark.parametrize('language, expected', [('en', EN), ('uk', UK)])
def test_registry_conflict_reaches_dialog_without_parsing_labels(language, expected):
    manager = KeyboardManager(registry=registry())
    manager.apply_overrides = Mock()
    settings = draft(manager, language, 'Ctrl+J')
    KeyboardSettingsDialog.assign(settings)
    settings._message.assert_called_once_with(dialog_text(language, 'Keyboard settings error: ') + expected)
    assert settings.draft == manager.overrides == {}
    settings.rebuild.assert_not_called()
    manager.apply_overrides.assert_not_called()


def test_startup_conflict_changes_language_without_reloading_or_saving():
    store = Mock()
    store.load.return_value = {'b': 'Ctrl+J'}
    frame = SimpleNamespace(ui_language='en')
    manager = KeyboardManager(frame, store=store, registry=registry())
    assert manager.load_notice.endswith(EN)
    frame.ui_language = 'uk'
    assert manager.load_notice.endswith(UK)
    frame.ui_language = 'en'
    assert manager.load_notice.endswith(EN)
    assert manager.overrides == {}
    store.load.assert_called_once_with()
    store.save.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_unmanaged_conflict_reaches_dialog(language):
    manager = KeyboardManager(registry=registry())
    label = 'Назва. Choose a different shortcut. & {literal}'
    manager._unmanaged = {'Ctrl+L': label}
    settings = draft(manager, language, 'Ctrl+L')
    KeyboardSettingsDialog.assign(settings)
    detail = (f'Ctrl+L is used by {label}. Choose a different shortcut.' if language == 'en'
              else f'Ctrl+L використовується командою {label}. Виберіть інше скорочення.')
    settings._message.assert_called_once_with(dialog_text(language, 'Keyboard settings error: ') + detail)
    assert settings.draft == manager.overrides == {}


@pytest.mark.parametrize('message, translated', [
    ("Native main-window menus require the main context.", "Системні меню головного вікна потребують контексту main."),
    ("This command is already waiting for keyboard registration.", "Ця команда вже очікує реєстрації клавіатурного скорочення."),
    ("A historical command path has no unique live command.", "Історичному шляху команди не відповідає єдина чинна команда."),
    ("An older shortcut refers to a command unavailable in this version.", "Попереднє скорочення посилається на команду, недоступну в цій версії."),
    ("Several older shortcuts refer to the same command.", "Кілька попередніх скорочень посилаються на одну команду."),
    ("Duplicate canonical preference field.", "Повторюване поле канонічних налаштувань."),
    ("Canonical preferences are empty or exceed their size limit.", "Канонічні налаштування порожні або перевищують допустимий розмір."),
    ("Non-finite canonical preference value.", "Нескінченне або невизначене значення канонічних налаштувань."),
    ("Canonical preferences must be bounded UTF-8 JSON.", "Канонічні налаштування мають бути JSON у кодуванні UTF-8 обмеженого розміру."),
    ("Invalid canonical shortcut.", "Некоректне канонічне скорочення."),
    ("Invalid canonical shortcut modifiers.", "Некоректні модифікатори канонічного скорочення."),
    ("Unsupported canonical shortcut key.", "Непідтримувана клавіша канонічного скорочення."),
    ("Canonical letter shortcuts require Ctrl.", "Канонічні скорочення з літерами потребують Ctrl."),
    ("Unsupported canonical shortcut schema.", "Непідтримувана схема канонічних скорочень."),
    ("Invalid canonical menu action path.", "Некоректний канонічний шлях команди меню."),
    ("Canonical shortcut overrides cannot claim a reserved key.", "Канонічні перевизначення скорочень не можуть використовувати зарезервовану клавішу."),
    ("Canonical shortcut overrides conflict.", "Канонічні перевизначення скорочень конфліктують."),
    ("Canonical preferences exceed their size limit.", "Канонічні налаштування перевищують допустимий розмір."),
    ("Canonical preferences changed while opening.", "Канонічні налаштування змінилися під час відкриття."),
    ("Canonical preferences changed while reading.", "Канонічні налаштування змінилися під час читання."),
    ("Canonical UI preferences are being saved. Retry when idle.", "Канонічні налаштування інтерфейсу зберігаються. Повторіть спробу після завершення."),
    ("Canonical UI preferences changed after migration was reviewed.", "Канонічні налаштування інтерфейсу змінилися після перевірки перенесення."),
    ("Open the native keyboard settings before importing menu shortcuts.", "Відкрийте системні налаштування клавіатури програми перед імпортом скорочень меню."),
    ("The current native menu has an ambiguous command path.", "Поточне системне меню має неоднозначний шлях команди."),
    ("The current native menu has duplicate command paths.", "Поточне системне меню має повторювані шляхи команд."),
    ("The current native menu has an ambiguous root path.", "Поточне системне меню має неоднозначний кореневий шлях."),
    ("Two older shortcut formats are present. Review their assignments before saving a current map.", "Виявлено два попередні формати скорочень. Перевірте їхні призначення перед збереженням поточних скорочень."),
    ("Several canonical shortcuts would retarget the same command.", "Кілька канонічних скорочень було б перенесено на одну команду."),
    ("Previous native-menu shortcuts imported; the original file was kept.", "Попередні скорочення системного меню імпортовано; оригінальний файл збережено."),
])
def test_owned_migration_diagnostics(message, translated):
    assert dialog_text('en', message) == message
    assert dialog_text('uk', message) == translated
    assert localize_load_notice('uk', message) == translated


def test_dynamic_migration_diagnostics_preserve_path():
    path = 'A/B. Review it before assigning a new key. & {literal}'
    assert dialog_text('uk', 'An older shortcut command is unavailable: ' + path) == (
        'Попередня команда скорочення недоступна: ' + path)
    assert dialog_text('uk', 'The original shortcut changed for ' + path +
                       '. Review it before assigning a new key.') == (
        'Початкове скорочення змінилося для ' + path +
        '. Перевірте його перед призначенням нової клавіші.')


def test_unknown_conflict_like_external_message_is_not_parsed():
    assert dialog_text('uk', EN) == EN
    assert localize_load_notice('uk', 'External error: ' + EN) == 'External error: ' + EN


def test_registration_conflict_still_raises_shortcut_error_and_keeps_registry():
    reg = registry()
    with pytest.raises(ShortcutError) as caught:
        reg.register(CommandSpec('c', 'Third', 'main', 'Ctrl+J'))
    assert str(caught.value) == f'Ctrl+J is assigned to both "Third" and "{FIRST}" in the main context. Clear or change one assignment.'
    assert tuple(reg.specs) == ('a', 'b')
