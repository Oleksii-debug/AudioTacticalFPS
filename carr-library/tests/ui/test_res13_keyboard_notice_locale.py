"""Presentation-only keyboard notices preserve technical diagnostics and language switching."""
from types import SimpleNamespace
import pytest
from carr_library.ui.keyboard_settings import KeyboardManager

@pytest.mark.parametrize(("prefix", "translated"), [
    ("Keyboard settings could not be loaded. Default shortcuts are active. The existing file was kept. Open Options, Keyboard shortcuts to repair it. ", "Не вдалося завантажити налаштування клавіатури. Діють типові скорочення. Наявний файл збережено. Для виправлення відкрийте Параметри, Клавіатурні скорочення. "),
    ("Some keyboard settings conflict with newly installed commands. Safe defaults are active; conflicting defaults are unassigned. The saved file was kept. Review Options, Keyboard shortcuts. ", "Деякі налаштування клавіатури конфліктують із новими командами. Діють безпечні типові скорочення; конфліктні типові скорочення не призначено. Збережений файл не змінено. Перевірте Параметри, Клавіатурні скорочення. "),
    ("The canonical keyboard preferences were kept unchanged. Review Options, Keyboard shortcuts before using them. ", "Канонічні налаштування клавіатури залишено без змін. Перед використанням перевірте Параметри, Клавіатурні скорочення. "),
    ("The older keyboard preferences were kept unchanged. Review Options, Keyboard shortcuts before using them. ", "Попередні налаштування клавіатури залишено без змін. Перед використанням перевірте Параметри, Клавіатурні скорочення. "),
])
def test_notice_switches_without_mutating_original(prefix, translated):
    frame = SimpleNamespace(ui_language="en")
    manager = KeyboardManager(frame)
    detail = "C:\\Резонанс\\keymap.json: Ctrl+Alt+9 / E123"
    manager.load_notice = prefix + detail
    assert manager.load_notice == prefix + detail
    frame.ui_language = "uk"
    assert manager.load_notice == translated + detail
    frame.ui_language = "en"
    assert manager.load_notice == prefix + detail

@pytest.mark.parametrize("notice", ["", "Unexpected diagnostic: Ctrl+N", "Помилка диска"])
def test_unknown_notices_are_preserved(notice):
    from carr_library.ui.keyboard_labels import localize_load_notice
    assert localize_load_notice("uk", notice) == notice
    assert localize_load_notice("en", notice) == notice

def test_invalid_store_uses_localized_notice_without_writing():
    class BrokenStore:
        def load(self):
            raise ValueError("fixture error E123")
        def save(self, *args, **kwargs):
            pytest.fail("invalid preferences must not be overwritten")
    frame = SimpleNamespace(ui_language="uk")
    manager = KeyboardManager(frame, store=BrokenStore())
    assert manager.overrides == {}
    assert manager.load_notice.startswith("Не вдалося завантажити")
    assert manager.load_notice.endswith("fixture error E123")
    frame.ui_language = "en"
    assert manager.load_notice.startswith("Keyboard settings could not be loaded.")
    assert manager.load_notice.endswith("fixture error E123")
