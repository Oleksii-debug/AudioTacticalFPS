"""Real Windows modal-owner enablement; no NVDA or physical-keyboard claim."""
import json
import sys
import traceback

import pytest


@pytest.mark.parametrize('initial_book_enabled', [True, False])
def test_native_modal_job_restores_intrinsic_controls(initial_book_enabled):
    assert sys.platform == 'win32', 'Native Windows required'
    import wx
    from carr_library.ui.job_control_state import JobControlState

    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None, title='Synthetic RES-13 modal owner')
    panel = wx.Panel(frame)
    frame.choice = wx.Choice(panel, choices=['Synthetic scope'])
    frame.book = wx.Notebook(panel)
    page = wx.Panel(frame.book)
    note = wx.TextCtrl(page, value='Unsaved synthetic note')
    frame.book.AddPage(page, 'Synthetic page')
    frame.cancel_button = wx.Button(panel, label='Cancel operation')
    frame.menu_bar = wx.MenuBar()
    menu = wx.Menu()
    menu.Append(wx.ID_ANY, 'Synthetic action')
    frame.menu_bar.Append(menu, 'Research')
    frame.SetMenuBar(frame.menu_bar)
    frame.book.Enable(initial_book_enabled)
    frame.cancel_button.Disable()
    keys = ('choice', 'book', 'cancel_button')

    def own():
        return tuple(getattr(frame, key).IsThisEnabled() for key in keys)

    def effective():
        return tuple(getattr(frame, key).IsEnabled() for key in keys)

    expected = (True, initial_book_enabled, False)
    records, errors = [], []
    frame.Show()
    app.Yield()
    dialog = wx.Dialog(frame, title='Synthetic modal job')
    try:
        assert own() == effective() == expected

        def inspect():
            try:
                records.append(dict(stage='modal-open', own=own(), effective=effective(),
                                    owner_enabled=frame.IsEnabled()))
                assert not frame.IsEnabled()
                assert own() == expected
                assert effective() == (False, False, False)
                for _ in range(2):
                    snapshot = JobControlState(frame)
                    snapshot.lock(frame, keep_help=False)
                    assert own() == (False, False, True)
                    snapshot.restore(frame)
                    records.append(dict(stage='job-restored', own=own(), effective=effective()))
                    assert own() == expected
                    assert effective() == (False, False, False)
            except BaseException:
                errors.append(traceback.format_exc())
            finally:
                if dialog.IsModal():
                    dialog.EndModal(wx.ID_CANCEL)

        wx.CallAfter(inspect)
        watchdog = wx.CallLater(10000, lambda: dialog.EndModal(wx.ID_CANCEL) if dialog.IsModal() else None)
        try:
            assert dialog.ShowModal() == wx.ID_CANCEL
        finally:
            watchdog.Stop()
        app.Yield()
        records.append(dict(stage='modal-closed', own=own(), effective=effective(),
                            owner_enabled=frame.IsEnabled(), draft=note.GetValue()))
        print(json.dumps(dict(records=records, errors=errors,
                              physical_keyboard='NOT_RUN', nvda='NOT_RUN'), ensure_ascii=True))
        assert not errors, errors
        assert len(records) == 4, records
        assert frame.IsEnabled() and own() == effective() == expected
        assert note.GetValue() == 'Unsaved synthetic note'
        assert note.IsEnabled() == initial_book_enabled
    finally:
        dialog.Destroy()
        frame.Destroy()
        app.Yield()
