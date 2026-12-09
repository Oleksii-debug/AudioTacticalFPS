"""Actual Windows wx capacity and checksum controls, not physical input/NVDA.

OS directory selection and final confirmation are controlled fixtures; worker
callbacks are captured so no user library or profile is opened or modified.
"""
import sys
from unittest.mock import Mock, patch

import pytest


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_full_backup_restore_native_capacity_and_checksum(tmp_path, language):
    assert sys.platform == 'win32'
    import wx
    from carr_library.application import LibraryApp
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library import library_backup

    app = wx.GetApp() or wx.App(False)
    library = LibraryApp(tmp_path / 'isolated')
    frame = DesktopFrame(library, ui_language=language)
    app.SetTopWindow(frame)
    frame.Show()
    wx.YieldIfNeeded()
    real_choice, real_text = wx.SingleChoiceDialog, wx.TextEntryDialog
    errors, observed = [], []
    job = Mock()
    value = 'b' * 64
    directory = Mock()
    directory.ShowModal.return_value = wx.ID_OK
    backup_parent = tmp_path / 'backups'
    backup_parent.mkdir()
    backup_source = backup_parent / 'existing-backup'
    backup_source.mkdir()
    restore_parent = tmp_path / 'restore-targets'
    restore_parent.mkdir()
    directory.GetPath.side_effect = [str(backup_parent), str(backup_source), str(restore_parent)]
    confirmation = Mock()
    confirmation.ShowModal.return_value = wx.ID_NO

    def modal(factory, kind, expected_title):
        def construct(*args, **kwargs):
            dialog = factory(*args, **kwargs)
            def answer():
                try:
                    assert dialog.IsModal()
                    assert dialog.GetParent() is frame
                    assert dialog.GetTitle() == dialog.GetName() == expected_title
                    for identity, english, ukrainian in ((wx.ID_OK, 'OK', 'Гаразд'),
                                                          (wx.ID_CANCEL, 'Cancel', 'Скасувати')):
                        button = dialog.FindWindow(identity)
                        assert button is not None
                        assert button.GetName() == (ukrainian if language == 'uk' else english)
                    if kind == 'capacity':
                        dialog.SetSelection(1)
                        assert dialog.GetSelection() == 1
                    else:
                        dialog.SetValue(value)
                        assert dialog.GetValue() == value
                    observed.append(kind)
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    if dialog.IsModal():
                        dialog.EndModal(wx.ID_CANCEL if errors else wx.ID_OK)
            wx.CallAfter(answer)
            return dialog
        return construct

    try:
        with patch.object(frame, 'run_job', job), patch.object(wx, 'DirDialog', return_value=directory):
            with patch.object(wx, 'SingleChoiceDialog', modal(real_choice, 'capacity',
                    'Місткість повної резервної копії' if language == 'uk' else 'Complete-backup capacity')):
                frame.backup(None)
            assert not errors, errors
            job.assert_called_once()
            assert job.call_args.args[0] == 'Backing up all libraries'
            with patch.object(library, 'backup', return_value='a' * 64) as execute:
                job.call_args.args[1]()
                assert execute.call_args.args[0].parent == backup_parent
                assert execute.call_args.kwargs['capacity_profile'] == 'large-source-v1'
                assert execute.call_args.kwargs['cancelled'] == frame.cancel_event.is_set
            job.reset_mock()
            restored = restore_parent / 'restored'
            # The handler imports restore_backup before constructing its closure.
            # Install the service fixture before dispatch, not after capture.
            with patch.object(library_backup, 'restore_backup', return_value=restored) as execute:
                with patch.object(wx, 'TextEntryDialog', modal(real_text, 'checksum',
                        'Перевірити резервну копію' if language == 'uk' else 'Verify backup')):
                    frame.restore_backup(None)
                assert not errors, errors
                job.assert_called_once()
                assert job.call_args.args[0] == 'Restoring backup'
                result = job.call_args.args[1]()
                execute.assert_called_once()
                assert execute.call_args.args[0] == backup_source
                assert execute.call_args.args[1].parent == restore_parent
                assert not execute.call_args.args[1].is_relative_to(backup_source)
                assert execute.call_args.kwargs['expected_manifest_sha256'] == value
                assert execute.call_args.kwargs['cancelled'] == frame.cancel_event.is_set
            with patch.object(wx, 'MessageDialog', return_value=confirmation), \
                    patch('carr_library.ui.desktop_app.show_text') as report, \
                    patch.object(frame, '_open_data_root') as opened:
                job.call_args.args[2](result)
                confirmation.Destroy.assert_called_once()
                opened.assert_not_called()
                assert str(restored) in report.call_args.args[2]
        assert observed == ['capacity', 'checksum']
    finally:
        frame.Close()
        wx.YieldIfNeeded()
