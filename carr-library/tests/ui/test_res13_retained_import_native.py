"""Real Windows wx retained-import chooser admission; not physical input/NVDA.

Synthetic request identities, no actual OCR or approval is performed here. The
complete source handler suite separately exercises the exact approval checksum
and worker cancellation authority. Native buttons, modal lifetime, menu
dispatch and the exact selected request are checked in this isolated test.
"""
import sys
from unittest.mock import Mock, patch

import pytest


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('method,command_id,en_title,uk_title', [
    ('resume_import', 'library.resume_import', 'Resume interrupted import', 'Продовжити перерваний імпорт'),
    ('review_pending_import', 'library.review_import', 'Review imported page', 'Перевірити імпортовану сторінку'),
])
def test_native_retained_import_menu_chooser(tmp_path, language, method, command_id, en_title, uk_title):
    assert sys.platform == 'win32', 'This required native gate runs on Windows.'
    import wx
    from carr_library.application import LibraryApp
    from carr_library.ui.desktop_app import DesktopFrame

    app = wx.GetApp() or wx.App(False)
    library = LibraryApp(tmp_path / 'isolated')
    workspace = library.create_workspace('Synthetic retained import')
    frame = DesktopFrame(library, ui_language=language)
    app.SetTopWindow(frame)
    frame.Show()
    frame.Raise()
    wx.YieldIfNeeded()
    frame._open_workspace(workspace)
    wx.YieldIfNeeded()

    title = uk_title if language == 'uk' else en_title
    state_caption = 'потребує незалежної перевірки сторінки' if language == 'uk' else 'quarantined'
    rows = [
        dict(request_id='finished', file='Never offered.pdf', state='complete'),
        dict(request_id='exact-one', file='Synthetic & {first}.pdf', state='quarantined'),
        dict(request_id='exact-two', file='Synthetic & {second}.pdf', state='quarantined'),
    ]
    separator = ': '
    if method == 'resume_import':
        separator = ' — '
        state_caption = 'очікує перевірки' if language == 'uk' else 'quarantined'
    expected_rows = [
        '1. Synthetic & {first}.pdf' + separator + state_caption,
        '2. Synthetic & {second}.pdf' + separator + state_caption,
    ]
    real_choice = wx.SingleChoiceDialog
    errors, observed = [], []
    job = Mock()

    def factory(result):
        def construct(*args, **kwargs):
            dialog = real_choice(*args, **kwargs)

            def answer():
                try:
                    assert dialog.IsModal()
                    assert dialog.GetParent() is frame
                    assert dialog.GetTitle() == dialog.GetName() == title
                    assert list(args[3]) == expected_rows
                    ok = dialog.FindWindow(wx.ID_OK)
                    cancel = dialog.FindWindow(wx.ID_CANCEL)
                    assert ok is not None and cancel is not None
                    assert ok.GetName() == ('Гаразд' if language == 'uk' else 'OK')
                    assert cancel.GetName() == ('Скасувати' if language == 'uk' else 'Cancel')
                    dialog.SetSelection(1)
                    assert dialog.GetSelection() == 1
                    observed.append(result)
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    if dialog.IsModal():
                        dialog.EndModal(result if not errors else wx.ID_CANCEL)

            wx.CallAfter(answer)
            return dialog
        return construct

    try:
        assert frame.active[0] == workspace
        binding = frame.keyboard_commands.bindings[command_id]
        menu_id = binding.item.GetId()
        with patch.object(library, 'import_requests', return_value=rows), \
                patch.object(frame, 'run_job', job):
            for result in (wx.ID_CANCEL, wx.ID_OK):
                with patch.object(wx, 'SingleChoiceDialog', factory(result)):
                    event = wx.CommandEvent(wx.EVT_MENU.typeId, menu_id)
                    assert frame.GetEventHandler().ProcessEvent(event)
                assert not errors, errors
                if result == wx.ID_CANCEL:
                    job.assert_not_called()
                else:
                    job.assert_called_once()
            assert observed == [wx.ID_CANCEL, wx.ID_OK]
            operation = job.call_args.args[1]
            service = 'resume_import' if method == 'resume_import' else 'pending_review'
            with patch.object(library, service, return_value=None) as execute:
                operation()
                execute.assert_called_once_with(workspace, 'exact-two', cancelled=frame.cancel_event.is_set)
    finally:
        frame.Close()
        wx.YieldIfNeeded()
