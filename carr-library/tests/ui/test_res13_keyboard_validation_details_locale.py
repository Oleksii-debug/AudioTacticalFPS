"""RES-13: localize exact shortcut-validation details at the presentation boundary."""
import pytest

from carr_library.keyboard_preferences import KeymapError, validate_keymap
from carr_library.ui.command_registry import ShortcutError, normalize_shortcut
from carr_library.ui.keyboard_labels import dialog_text


@pytest.mark.parametrize("value, english, ukrainian", [
    ("xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx", "A shortcut must be text of at most 64 characters.", "Скорочення має бути текстом завдовжки не більше 64 символів."),
    ("Ctrl+\tK", "A shortcut cannot contain control characters.", "Скорочення не може містити керівних символів."),
    ("Ctrl++K", "Use a shortcut such as Ctrl+Shift+K, or leave it empty.", "Введіть скорочення, наприклад Ctrl+Shift+K, або залиште поле порожнім."),
    ("Win+K", "Only Ctrl, Alt and Shift modifiers are supported.", "Підтримуються лише модифікатори Ctrl, Alt і Shift."),
    ("Ctrl+Ctrl+K", "A shortcut cannot repeat a modifier.", "У скороченні не можна повторювати модифікатор."),
    ("Ctrl+F25", "Unsupported key. Use a letter, digit, F1–F24 or a named navigation key.", "Непідтримувана клавіша. Використайте літеру, цифру, F1–F24 або названу клавішу навігації."),
    ("Ctrl+C", "This key combination is reserved for native editing, navigation, screen-reader or operating-system controls.", "Цю комбінацію зарезервовано для редагування, навігації, програми екранного доступу або системного керування."),
])
def test_shortcut_error_localization(value, english, ukrainian):
    with pytest.raises(ShortcutError) as error:
        normalize_shortcut(value)
    assert str(error.value) == english
    assert dialog_text("en", str(error.value)) == english
    assert dialog_text("uk", str(error.value)) == ukrainian


@pytest.mark.parametrize("raw, english, ukrainian", [
    (b"not-json", "The keyboard settings are not valid UTF-8 JSON.", "Налаштування клавіатури не є коректним JSON у кодуванні UTF-8."),
    (b"{}", "The keyboard settings format is unsupported.", "Формат налаштувань клавіатури не підтримується."),
    (b'{"version":1,"version":1,"bindings":{}}', "The keyboard settings contain a duplicate JSON key.", "Налаштування клавіатури містять повторюваний ключ JSON."),
])
def test_keymap_error_localization(raw, english, ukrainian):
    with pytest.raises(KeymapError) as error:
        validate_keymap(raw)
    assert str(error.value) == english
    assert dialog_text("en", str(error.value)) == english
    assert dialog_text("uk", str(error.value)) == ukrainian


@pytest.mark.parametrize("detail", [
    "disk error E123",
    "C:\\Резонанс\\keymap.json: Ctrl+Alt+9",
    "Unsupported key. External provider detail.",
])
def test_unknown_diagnostics_remain_exact(detail):
    assert dialog_text("uk", detail) == detail
    assert dialog_text("en", detail) == detail


@pytest.mark.parametrize("language", ["en", "uk"])
@pytest.mark.parametrize("operation", ["assign", "save"])
def test_dialog_rejects_reserved_key_without_settling_draft(language, operation):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from carr_library.ui.command_registry import CommandRegistry, CommandSpec
    from carr_library.ui.keyboard_settings import KeyboardSettingsDialog

    command = CommandSpec("library.new", "New library", "main", "Ctrl+N")
    registry = CommandRegistry((command,))
    store = object()
    original = {"library.new": "Ctrl+Alt+9"}
    manager = SimpleNamespace(store=store, overrides=dict(original),
                              validate=registry.validate, apply_overrides=Mock())
    settings = SimpleNamespace(
        original_store=store, original_overrides=dict(original), manager=manager,
        draft=dict(original), contexts=["main"], rows=[command],
        context=SimpleNamespace(GetSelection=lambda: 0),
        shortcut=SimpleNamespace(GetValue=lambda: "Ctrl+C"),
        _selected=lambda: command, rebuild=Mock(), dialog=Mock(),
        wx=SimpleNamespace(ID_OK=1), tr=lambda message: dialog_text(language, message),
        _message=Mock())
    getattr(KeyboardSettingsDialog, operation)(settings)
    prefix = ("Keyboard settings error: " if operation == "assign"
              else "Shortcuts were not saved. ")
    detail = ("This key combination is reserved for native editing, navigation, "
              "screen-reader or operating-system controls.")
    settings._message.assert_called_once_with(
        dialog_text(language, prefix) + dialog_text(language, detail))
    assert settings.draft == original
    assert manager.overrides == original
    manager.apply_overrides.assert_not_called()
    settings.rebuild.assert_not_called()
    settings.dialog.EndModal.assert_not_called()
    assert not getattr(settings, "_settled", False)
    assert not getattr(settings, "_saving", False)
