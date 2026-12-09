"""Real MSW dialog loop: no physical input, NVDA or provider claim."""
from threading import Event
from unittest.mock import Mock

import pytest

from carr_library.application import LibraryApp


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('early_close', [False, True])
def test_native_task_modal_close_and_deferred_start(tmp_path, monkeypatch, language, early_close):
    import sys
    if sys.platform != 'win32':
        pytest.skip('Native Windows wx test')
    wx = pytest.importorskip('wx')
    from carr_library.ui import operations_dialog as module

    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None)
    frame.library = LibraryApp(tmp_path / 'library')
    frame.ui_language = language
    frame.cancel_event = Event()
    frame.working = False
    frame.run_job = Mock(return_value=False)
    created, errors, observed = [], [], []
    original = module.create_operations_dialog
    ready = Mock()

    def create(owner):
        dialog = original(owner)
        created.append(dialog)
        if early_close:
            wx.CallAfter(dialog.close)
        return dialog

    monkeypatch.setattr(module, 'create_operations_dialog', create)

    def deadline():
        errors.append('Native task modal did not settle.')
        if created and created[0].IsModal() and created[0].IsShown():
            created[0].EndModal(wx.ID_CLOSE)

    def on_ready(dialog):
        ready(dialog)
        try:
            assert dialog.IsModal() and dialog.IsShown()
            close = Mock(wraps=dialog.controller.close)
            dialog.controller.close = close
            dialog.close()
            assert not dialog.IsShown()
            dialog.close()  # A second queued close cannot settle a hidden HWND.
            close.assert_called_once_with()
            observed.append('single-close')
        except Exception as exc:
            errors.append(repr(exc))
        finally:
            if dialog.IsModal() and dialog.IsShown():
                dialog.EndModal(wx.ID_CLOSE)

    timer = wx.CallLater(5000, deadline)
    try:
        assert module.show_operations(frame, on_ready=on_ready) == wx.ID_CLOSE
        timer.Stop()
        wx.YieldIfNeeded()
        assert not errors, errors
        if early_close:
            frame.run_job.assert_not_called()
            ready.assert_not_called()
            assert not observed
        else:
            frame.run_job.assert_called_once()
            ready.assert_called_once()
            assert observed == ['single-close']
    finally:
        timer.Stop()
        frame.Destroy()
        wx.YieldIfNeeded()
