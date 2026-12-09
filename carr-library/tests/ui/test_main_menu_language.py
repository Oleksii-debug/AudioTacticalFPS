"""Exercise the real Windows menu labels and the existing keyboard manager."""
import sys

import pytest


@pytest.mark.skipif(sys.platform != 'win32', reason='Requires a native Windows desktop')
def test_ukrainian_main_menu_switch_preserves_commands_and_saved_shortcuts(tmp_path):
    wx = pytest.importorskip('wx')
    from carr_library.application import LibraryApp
    from carr_library.ui.desktop_app import DesktopFrame

    application = wx.GetApp() or wx.App(False)
    frame = DesktopFrame(LibraryApp(tmp_path / 'library'))
    bar = frame.GetMenuBar()
    manager = frame.keyboard_commands

    def labels():
        return tuple((bar.GetMenuLabel(index), tuple((item.GetId(), item.GetItemLabel())
                      for item in bar.GetMenu(index).GetMenuItems() if not item.IsSeparator()))
                     for index in range(bar.GetMenuCount()))

    def select(locale, confirm):
        option = bar.GetMenu(bar.GetMenuCount() - 1)
        item = option.GetMenuItems()[-1]

        def answer():
            chooser = next(window for window in wx.GetTopLevelWindows()
                           if isinstance(window, wx.SingleChoiceDialog) and window.IsModal())
            chooser.SetSelection(locale)
            chooser.EndModal(wx.ID_OK if confirm else wx.ID_CANCEL)

        wx.YieldIfNeeded()
        wx.CallAfter(answer)
        event = wx.CommandEvent(wx.EVT_MENU.typeId, item.GetId())
        assert frame.GetEventHandler().ProcessEvent(event)

    try:
        shortcut_id = next(identity for identity, binding in manager.bindings.items()
                           if binding.caption == 'New library')
        manager.apply_overrides({shortcut_id: 'Ctrl+Alt+9'})
        original = labels()
        command_ids = tuple(manager.bindings)
        select(1, False)
        assert labels() == original
        select(1, True)
        assert frame.ui_language == 'uk' and frame.GetTitle() == 'Резонанс'
        help_index = next(i for i, (title, _) in enumerate(original) if title.replace('&', '') == 'Help')
        assert bar.GetMenuLabel(help_index) == 'Довідка (&H)'
        assert frame.cancel_button.GetName() == 'Скасувати поточну операцію'
        manager.refresh()
        assert set(manager.bindings) == set(command_ids)
        localized = labels()
        for (_, en), (uk_title, uk) in zip(original, localized, strict=True):
            assert any('А' <= char <= 'я' for char in uk_title)
            for (en_id, en_label), (uk_id, uk_label) in zip(en, uk, strict=True):
                assert en_id == uk_id
                assert en_label.partition('\t')[1:] == uk_label.partition('\t')[1:]
                assert any('А' <= char <= 'я' for char in uk_label)
        assert manager.bindings[shortcut_id].item.GetItemLabel() == 'Нова бібліотека\tCtrl+Alt+9'
        select(0, True)
        manager.refresh()
        assert labels() == original
        assert manager.store.load() == {shortcut_id: 'Ctrl+Alt+9'}
    finally:
        frame.Close()
        wx.YieldIfNeeded()


@pytest.mark.parametrize(('english', 'ukrainian'), [
    ('&Save current changes', 'Зберегти поточні зміни (&S)'),
    ('Save &all changes', 'Зберегти всі зміни (&A)'),
    ('&New reading copy...', 'Нова копія для читання... (&N)'),
    ('&Import text as a reading copy...', 'Імпортувати текст як копію для читання... (&I)'),
    ('&Open saved reading copy...', 'Відкрити збережену копію для читання... (&O)'),
    ('&Read selected book...', 'Читати вибрану книжку... (&R)'),
    ('&Export reading positions and bookmarks...', 'Експортувати позиції читання й закладки... (&E)'),
    ('&Import reading positions and bookmarks...', 'Імпортувати позиції читання й закладки... (&I)'),
    ('Tasks and &resources...', 'Завдання й ресурси... (&R)'),
    ('&Find a command...', 'Знайти команду... (&F)'),
    ('&Keyboard shortcuts...', 'Клавіатурні скорочення... (&K)'),
    ('&Interface language...', 'Мова інтерфейсу... (&I)'),
    ('New library', 'Нова бібліотека'),
    ('Unknown &command', 'Unknown &command'),
    ('A && B', 'A && B'),
])
def test_ukrainian_action_access_keys(english, ukrainian):
    from carr_library.ui.menu_localization import localized_action_caption

    assert localized_action_caption(english) == ukrainian


def test_localized_menu_roundtrip_keeps_command_identity_and_custom_shortcut():
    from types import SimpleNamespace
    from carr_library.ui.menu_localization import apply_menu_language, capture_menu_labels

    class Item:
        def __init__(self, label):
            self.label = label

        def IsSeparator(self):
            return False

        def GetSubMenu(self):
            return None

        def GetId(self):
            return 9

        def GetItemLabel(self):
            return self.label

        def SetItemLabel(self, label):
            self.label = label

    class Bar:
        title = '&File'

        def __init__(self, menu):
            self.menu = menu

        def GetMenuCount(self):
            return 1

        def GetMenu(self, index):
            assert index == 0
            return self.menu

        def GetMenuLabel(self, index):
            return self.title

        def SetMenuLabel(self, index, title):
            self.title = title

    original = '&Save current changes'
    item = Item(original + '\tCtrl+Alt+9')
    menu = SimpleNamespace(GetMenuItems=lambda: [item])
    bar = Bar(menu)
    binding = SimpleNamespace(item=item, caption=original)
    keyboard = SimpleNamespace(bindings={'save': binding})
    labels = capture_menu_labels(bar)

    apply_menu_language(bar, keyboard, labels, 'uk')
    assert item.GetItemLabel() == 'Зберегти поточні зміни (&S)\tCtrl+Alt+9'
    assert binding.caption == 'Зберегти поточні зміни (&S)'
    assert item.GetId() == 9
    apply_menu_language(bar, keyboard, labels, 'uk')
    assert item.GetItemLabel() == 'Зберегти поточні зміни (&S)\tCtrl+Alt+9'
    apply_menu_language(bar, keyboard, labels, 'en')
    assert item.GetItemLabel() == original + '\tCtrl+Alt+9'
    assert bar.title == '&File'
    assert binding.caption == original


def test_menu_language_rejects_unsupported_locale():
    from carr_library.ui.menu_localization import apply_menu_language

    with pytest.raises(ValueError):
        apply_menu_language(None, None, None, 'xx')
