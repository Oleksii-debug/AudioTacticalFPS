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


def test_native_ukrainian_keyboard_dialog_and_launcher(tmp_path):
    import sys
    if sys.platform != 'win32':
        pytest.skip('Requires native Windows controls; NVDA is separate.')
    wx = pytest.importorskip('wx')
    from carr_library.application import LibraryApp
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.keyboard_settings import KeyboardSettingsDialog, show_command_launcher

    application = wx.GetApp() or wx.App(False)
    frame = DesktopFrame(LibraryApp(tmp_path / 'library'))
    manager = frame.keyboard_commands
    identity = 'library.new'
    try:
        manager.apply_overrides({identity: 'Ctrl+Alt+9'})
        before = manager.store.path.read_bytes()
        frame.set_interface_language('uk')
        settings = KeyboardSettingsDialog(frame, manager)
        try:
            assert settings.dialog.GetTitle() == 'Клавіатурні скорочення'
            assert settings.context.GetName() == 'Контекст команди'
            assert settings.search.GetName() == 'Фільтр клавіатурних команд'
            assert settings.commands.GetName() == 'Команди та їхні поточні скорочення'
            assert settings.dialog.FindWindowById(wx.ID_OK).GetLabel() == 'Зберегти (&V)'
            settings.search.ChangeValue('нова бібліотека')
            settings.rebuild()
            assert identity in [row.command_id for row in settings.rows]
            settings.search.ChangeValue('Ctrl+Alt+9')
            settings.rebuild()
            assert [row.command_id for row in settings.rows] == [identity]
            assert 'Ctrl+Alt+9' in settings.commands.GetString(0)
            assert settings.shortcut.GetValue() == 'Ctrl+Alt+9'
            settings.search.ChangeValue('unmatched-probe-string')
            settings.rebuild()
            assert not settings.rows
            assert not settings.shortcut.IsEnabled()
        finally:
            settings.dialog.Destroy()
        observed = []
        errors = []

        def inspect_and_cancel():
            dialog = next(window for window in wx.GetTopLevelWindows()
                          if isinstance(window, wx.Dialog) and window.IsModal())
            try:
                assert dialog.GetTitle() == 'Знайти команду'
                search = next(c for c in dialog.GetChildren()
                              if c.GetName() == 'Пошук команд за назвою')
                results = next(c for c in dialog.GetChildren()
                               if c.GetName() == 'Знайдені команди та скорочення')
                search.SetValue('Ctrl+Alt+9')
                assert results.GetCount() == 1
                observed.append(results.GetString(0))
            except BaseException as exc:
                errors.append(exc)
            finally:
                dialog.EndModal(wx.ID_CANCEL)

        wx.CallAfter(inspect_and_cancel)
        invoked = []
        assert not show_command_launcher(frame, manager, invoke=invoked.append,
                                         available=lambda command_id: command_id == identity)
        assert not errors, errors
        assert observed == ['Нова бібліотека — Ctrl+Alt+9']
        assert not invoked
        assert manager.store.path.read_bytes() == before
        frame.set_interface_language('en')
        settings = KeyboardSettingsDialog(frame, manager)
        try:
            assert settings.dialog.GetTitle() == 'Keyboard shortcuts'
            assert settings.context.GetName() == 'Command context'
            settings.search.ChangeValue('New library')
            settings.rebuild()
            assert identity in [row.command_id for row in settings.rows]
        finally:
            settings.dialog.Destroy()
    finally:
        frame.Close()
        wx.YieldIfNeeded()
