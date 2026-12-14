"""Real Windows modal cancellation with queued native button events.

Programmatic native dispatch only: no physical keyboard, NVDA or audio claim.
The saved keymap, library paths and command handlers are synthetic fixtures.
"""
import sys

import pytest


pytestmark = pytest.mark.skipif(sys.platform != 'win32', reason='Requires real Windows wx modal controls.')


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_keyboard_cancel_refuses_queued_save_and_run(tmp_path, language):
    import wx
    from carr_library.keyboard_preferences import KeymapStore
    from carr_library.ui.command_registry import CommandRegistry, CommandSpec
    from carr_library.ui.keyboard_settings import KeyboardManager, KeyboardSettingsDialog, show_command_launcher

    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None, title='Synthetic keyboard modal lifecycle')
    frame.ui_language = language
    origin = wx.TextCtrl(frame, value='Synthetic unsaved note — Україна')
    menu = wx.Menu()
    item = menu.Append(wx.ID_ANY, 'Import books\tCtrl+I')
    bar = wx.MenuBar()
    bar.Append(menu, '&Library')
    frame.SetMenuBar(bar)
    identity = 'library.import'
    registry = CommandRegistry((CommandSpec(identity, 'Import books', 'main', 'Ctrl+I'),))
    manager = KeyboardManager(frame, store=KeymapStore(tmp_path / 'keyboard-shortcuts.json'), registry=registry)
    manager.refresh()
    manager.apply_overrides({identity: 'Ctrl+K'})
    before = manager.store.path.read_bytes()
    errors, delivered, invoked = [], [], []
    frame.Bind(wx.EVT_MENU, lambda event: invoked.append(event.GetId()), item)
    frame.Show()
    origin.SetFocus()

    def dispatch(control):
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, control.GetId())
        event.SetEventObject(control)
        control.GetEventHandler().ProcessEvent(event)

    def queued_confirm(dialog):
        control = dialog.FindWindow(wx.ID_OK)

        def late_event():
            delivered.append((dialog.IsModal(), dialog.IsShown()))
            dispatch(control)

        wx.CallAfter(late_event)
        app.Yield()
        assert delivered[-1] == (True, False)

    def dismiss_with_pending_confirm(settings):
        try:
            assert settings.dialog.IsModal() and settings.dialog.IsShown()
            assert settings.rows[0].command_id == identity
            settings.shortcut.ChangeValue('Ctrl+J')
            dispatch(settings.dialog.FindWindow(wx.ID_CANCEL))
            assert settings.dialog.IsModal() and not settings.dialog.IsShown()
            assert not settings._settled
            before_rows = tuple(row.command_id for row in settings.rows)
            before_draft = dict(settings.draft)
            # Queue actual native selection/filter events while MSW is in the
            # hidden-but-still-modal state. They must not touch the draft UI.
            settings.search.ChangeValue('no-matching-command-fixture-12345')
            def late_selection_events():
                for control, event_type in ((settings.commands, wx.EVT_LISTBOX),
                                            (settings.search, wx.EVT_TEXT)):
                    event = wx.CommandEvent(event_type.typeId, control.GetId())
                    event.SetEventObject(control)
                    control.GetEventHandler().ProcessEvent(event)
            wx.CallAfter(late_selection_events)
            app.Yield()
            assert settings.dialog.IsModal() and not settings.dialog.IsShown()
            assert tuple(row.command_id for row in settings.rows) == before_rows
            assert settings.draft == before_draft
            assert settings.shortcut.GetValue() == 'Ctrl+J'
            queued_confirm(settings.dialog)
            assert settings.dialog.GetReturnCode() == wx.ID_CANCEL
            assert manager.store.path.read_bytes() == before
            assert manager.overrides == {identity: 'Ctrl+K'}
            assert item.GetItemLabel().endswith('\tCtrl+K')
        except BaseException as exc:
            errors.append(exc)
        finally:
            if settings.dialog.IsShown():
                settings.dialog.EndModal(wx.ID_CANCEL)

    try:
        settings = KeyboardSettingsDialog(frame, manager)
        wx.CallAfter(dismiss_with_pending_confirm, settings)
        assert not settings.show()
        assert not errors, errors

        def cancel_launcher():
            dialog = next(window for window in wx.GetTopLevelWindows()
                          if isinstance(window, wx.Dialog) and window.IsModal())
            try:
                dispatch(dialog.FindWindow(wx.ID_CANCEL))
                assert dialog.IsModal() and not dialog.IsShown()
                queued_confirm(dialog)
                assert dialog.GetReturnCode() == wx.ID_CANCEL
            except BaseException as exc:
                errors.append(exc)
            finally:
                if dialog.IsShown():
                    dialog.EndModal(wx.ID_CANCEL)

        wx.CallAfter(cancel_launcher)
        assert not show_command_launcher(frame, manager)
        assert not errors, errors
        assert not invoked
        assert len(delivered) == 2
        assert manager.store.path.read_bytes() == before
        assert origin.GetValue() == 'Synthetic unsaved note — Україна'

        # A visible modal still saves through the same actual native button.
        settings = KeyboardSettingsDialog(frame, manager)

        def ordinary_save():
            try:
                settings.shortcut.ChangeValue('Ctrl+J')
                dispatch(settings.dialog.FindWindow(wx.ID_OK))
                assert settings.dialog.GetReturnCode() == wx.ID_OK
            except BaseException as exc:
                errors.append(exc)
            finally:
                if settings.dialog.IsShown():
                    settings.dialog.EndModal(wx.ID_CANCEL)

        wx.CallAfter(ordinary_save)
        assert settings.show()
        assert not errors, errors
        assert KeymapStore(manager.store.path).load() == {identity: 'Ctrl+J'}
        assert manager.shortcut(identity) == 'Ctrl+J'
        assert item.GetItemLabel().endswith('\tCtrl+J')
    finally:
        frame.Destroy()
        app.Yield()
