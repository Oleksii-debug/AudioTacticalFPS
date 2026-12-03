"""Native task-window contracts required by the Windows strict source gate."""
from threading import Event

import pytest

from carr_library.application import LibraryApp


@pytest.mark.parametrize('language,title,job_name,status_name', [
    ('en', 'Tasks and resources', 'Saved jobs', 'Tasks and resources status'),
    ('uk', 'Завдання й ресурси', 'Збережені завдання', 'Стан завдань і ресурсів'),
])
def test_native_task_window_language(tmp_path, language, title, job_name, status_name):
    """Programmatic wx evidence only; physical keys and NVDA are independent."""
    import sys
    if sys.platform != 'win32':
        pytest.skip('Native Windows wx test')
    wx = pytest.importorskip('wx')
    from carr_library.ui.operations_dialog import create_operations_dialog
    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None)
    frame.library = LibraryApp(tmp_path / 'library')
    frame.ui_language = language
    frame.cancel_event = Event()
    dialog = None
    try:
        dialog = create_operations_dialog(frame)
        assert dialog.GetTitle() == title
        assert dialog.listing.GetName() == job_name
        assert dialog.status.GetName() == status_name
        assert dialog.pages.GetPageCount() == 2
        assert dialog.pages.GetPageText(0) == ('Збережені операції' if language == 'uk' else 'Saved operations')
        assert dialog.pages.GetPageText(1) == ('Ліміти ресурсів' if language == 'uk' else 'Resource allowances')
        assert dialog.GetEscapeId() == wx.ID_CLOSE
        assert dialog.buttons['cancel'].GetName() == ('Скасувати вибране' if language == 'uk' else 'Cancel selected')
        assert dialog.buttons['close'].IsEnabled()
        assert not dialog.buttons['cancel'].IsEnabled()
        dialog.controller.report('The task-view request did not start.')
        assert dialog.controller.status == 'The task-view request did not start.'
        assert dialog.status.GetValue() == ('Запит вікна завдань не запустився.' if language == 'uk'
                                            else 'The task-view request did not start.')
        dialog.controller.report('opaque diagnostic 123')
        assert dialog.status.GetValue() == 'opaque diagnostic 123'
    finally:
        if dialog is not None:
            dialog.Destroy()
        frame.Destroy()
        wx.YieldIfNeeded()
