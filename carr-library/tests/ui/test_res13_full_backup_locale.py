"""Full backup UI contract: exact payload, separately supplied checksum and refusal."""
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest

from carr_library.ui.progress_labels import caption
from tests.ui.test_desktop_handlers import classes, frame


@pytest.fixture
def prepared(classes, monkeypatch, tmp_path):
    env, _ = classes
    f = frame(classes)
    f.library = Mock()
    f.library.backup.return_value = 'a' * 64
    f.run_job = Mock()
    f._open_data_root = Mock()
    from carr_library.ui import backup_capacity
    monkeypatch.setattr(backup_capacity, 'choose_backup_capacity', Mock(return_value=(True, 'large-source-v1')))
    from carr_library import library_backup
    restored = tmp_path / 'Відновлене & {literal}'
    restore = Mock(return_value=restored)
    monkeypatch.setattr(library_backup, 'restore_backup', restore)
    wx = env['wx']
    wx.ID_YES, wx.ID_NO = 5, 6
    dirs = [Mock(), Mock()]
    for d, path in zip(dirs, (tmp_path / 'Копія & {literal}', tmp_path / 'Destination')):
        d.ShowModal.return_value = wx.ID_OK
        d.GetPath.return_value = str(path)
    wx.DirDialog = Mock(side_effect=dirs)
    checksum = Mock()
    checksum.ShowModal.return_value = wx.ID_OK
    checksum.GetValue.return_value = '  ' + 'b' * 64 + '\n'
    checksum.FindWindow.return_value = None
    wx.TextEntryDialog = Mock(return_value=checksum)
    confirmation = Mock()
    confirmation.ShowModal.return_value = wx.ID_NO
    wx.MessageDialog = Mock(return_value=confirmation)
    return f, env, dirs, checksum, confirmation, restore, restored


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_full_backup_names_capacity_checksum_and_literal_path(prepared, language):
    f, env, dirs, *_ = prepared
    f.ui_language = language
    f.backup(None)
    wx = env['wx']
    title = ('Виберіть батьківську папку для резервної копії бібліотек і збережених завдань імпорту'
             if language == 'uk' else 'Choose a parent folder for a backup of libraries and retained import jobs')
    wx.DirDialog.assert_called_once_with(f, title)
    dirs[0].SetName.assert_called_once_with(title)
    dirs[0].Destroy.assert_called_once()
    job, operation, done = f.run_job.call_args.args
    assert job == 'Backing up all libraries'
    assert caption(language, job) == ('Резервне копіювання всіх бібліотек' if language == 'uk' else job)
    done(operation())
    dest = f.library.backup.call_args.args[0]
    assert dest.parent == Path(dirs[0].GetPath.return_value)
    assert dest.name.startswith('ResearchLibrary-backup-')
    f.library.backup.assert_called_once_with(dest, capacity_profile='large-source-v1', cancelled=f.cancel_event.is_set)
    _, title, result = env['show_text'].call_args.args
    assert title == ('Резервне копіювання завершено' if language == 'uk' else 'Backup complete')
    assert str(dest) in result and result.endswith('a' * 64)
    assert ('Зовнішні пакети моделей і облікові дані' if language == 'uk' else 'External model packs and credentials') in result


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('open_now', [False, True])
def test_restore_exact_manifest_checksum_and_explicit_open(prepared, language, open_now):
    f, env, dirs, checksum, confirm, restore, restored = prepared
    f.ui_language = language
    wx = env['wx']
    confirm.ShowModal.return_value = wx.ID_YES if open_now else wx.ID_NO
    f.restore_backup(None)
    title = 'Перевірити резервну копію' if language == 'uk' else 'Verify backup'
    prompt = ('Вставте контрольну суму маніфесту, збережену під час створення цієї копії.'
              if language == 'uk' else 'Paste the manifest checksum saved when this backup was created.')
    wx.TextEntryDialog.assert_called_once_with(f, prompt, title)
    checksum.SetName.assert_called_once_with(title)
    checksum.Destroy.assert_called_once()
    for d in dirs:
        d.Destroy.assert_called_once()
    job, operation, done = f.run_job.call_args.args
    assert job == 'Restoring backup'
    done(operation())
    src, dest = restore.call_args.args
    assert src == Path(dirs[0].GetPath.return_value)
    assert dest.parent == Path(dirs[1].GetPath.return_value)
    assert dest.name.startswith('ResearchLibrary-restored-')
    restore.assert_called_once_with(src, dest, expected_manifest_sha256='b' * 64,
                                    cancelled=f.cancel_event.is_set)
    assert wx.MessageDialog.call_args.args[3] & wx.NO_DEFAULT
    confirm.SetYesNoLabels.assert_called_once_with(
        'Відкрити відновлені бібліотеки' if language == 'uk' else 'Open restored libraries',
        'Відкрити пізніше' if language == 'uk' else 'Open later')
    confirm.Destroy.assert_called_once()
    if open_now:
        f._open_data_root.assert_called_once_with(restored)
        env['show_text'].assert_not_called()
    else:
        f._open_data_root.assert_not_called()
        assert str(restored) in env['show_text'].call_args.args[2]


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('stop_at', ['source', 'checksum', 'destination'])
def test_restore_cancellation_never_schedules_or_reads_checksum_after_cancel(prepared, language, stop_at):
    f, env, dirs, checksum, confirm, restore, _ = prepared
    f.ui_language = language
    cancelled = {'source': dirs[0], 'checksum': checksum, 'destination': dirs[1]}[stop_at]
    cancelled.ShowModal.return_value = env['wx'].ID_CANCEL
    f.restore_backup(None)
    cancelled.Destroy.assert_called_once()
    if stop_at == 'checksum':
        checksum.GetValue.assert_not_called()
    f.run_job.assert_not_called()
    restore.assert_not_called()
    confirm.ShowModal.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_backup_directory_cancel_and_stale_library_refusal(prepared, language):
    f, env, dirs, *_ = prepared
    f.ui_language = language
    dirs[0].ShowModal.return_value = env['wx'].ID_CANCEL
    f.backup(None)
    f.run_job.assert_not_called()
    dirs[1].ShowModal.side_effect = lambda: (setattr(f, 'library', Mock()), env['wx'].ID_OK)[1]
    with pytest.raises(ValueError) as error:
        f.backup(None)
    assert str(error.value) == ('Папка бібліотеки змінилася. Виберіть резервне копіювання знову.'
                                if language == 'uk' else 'The library folder changed. Choose the backup again.')
    f.run_job.assert_not_called()



@pytest.mark.parametrize('language', ['en', 'uk'])
def test_desktop_backup_never_dispatches_before_capacity_dialog_cleanup(classes, monkeypatch, tmp_path, language):
    # Exercise the actual DesktopFrame.backup handler with the real capacity
    # picker adapter. Native controls are deliberate doubles, not NVDA evidence.
    env, _ = classes
    f = frame(classes)
    f.ui_language = language
    f.library = Mock()
    f.library.backup.return_value = 'a' * 64
    f.run_job = Mock()
    wx = env['wx']
    monkeypatch.setitem(sys.modules, 'wx', wx)
    refused, retry = Mock(), Mock()
    for picker in (refused, retry):
        picker.ShowModal.return_value = wx.ID_OK
        picker.GetSelection.return_value = 1
        picker.FindWindow.return_value = None
    refused.Destroy.return_value = False
    retry.Destroy.return_value = True
    wx.SingleChoiceDialog = Mock(side_effect=[refused, retry])
    f._backup_directory = Mock(return_value=tmp_path)
    f.backup(None)
    refused.Destroy.assert_called_once()
    expected = ('Вибір параметрів резервної копії не завершено: Закриття діалогу місткості резервної копії не підтверджено.'
                if language == 'uk' else
                'Backup selection not completed: The backup capacity dialog did not confirm closure.')
    f.report.assert_called_once_with(expected)
    f._backup_directory.assert_not_called()
    f.run_job.assert_not_called()
    f.library.backup.assert_not_called()

    # Fresh affirmative selection, successfully closed, retains the exact profile.
    f.backup(None)
    retry.Destroy.assert_called_once()
    f._backup_directory.assert_called_once()
    f.run_job.assert_called_once()
    f.run_job.call_args.args[1]()
    destination = f.library.backup.call_args.args[0]
    assert destination.parent == tmp_path
    f.library.backup.assert_called_once_with(destination, capacity_profile='large-source-v1',
                                             cancelled=f.cancel_event.is_set)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_backup_parent_refused_dismissal_prevents_worker(prepared, language):
    f, env, dirs, *_ = prepared
    f.ui_language = language
    dirs[0].Destroy.return_value = False
    f.backup(None)
    dirs[0].Destroy.assert_called_once()
    f.run_job.assert_not_called()
    f.library.backup.assert_not_called()
    expected = ('Вибір параметрів резервної копії не завершено: Закриття діалогу резервного копіювання не підтверджено.'
                if language == 'uk' else
                'Backup selection not completed: The backup dialog did not confirm closure.')
    f.report.assert_called_once_with(expected)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('stage', ['source', 'checksum', 'destination'])
def test_restore_refused_dismissal_prevents_worker(prepared, language, stage):
    f, env, dirs, checksum, confirmation, restore, _ = prepared
    f.ui_language = language
    rejected = {'source': dirs[0], 'checksum': checksum, 'destination': dirs[1]}[stage]
    rejected.Destroy.return_value = False
    f.restore_backup(None)
    rejected.Destroy.assert_called_once()
    f.run_job.assert_not_called()
    restore.assert_not_called()
    confirmation.ShowModal.assert_not_called()
    if stage == 'source':
        env['wx'].TextEntryDialog.assert_not_called()
    if stage in ('source', 'checksum'):
        assert env['wx'].DirDialog.call_count == 1
    expected = ('Вибір параметрів відновлення не завершено: Закриття діалогу резервного копіювання не підтверджено.'
                if language == 'uk' else
                'Restore selection not completed: The backup dialog did not confirm closure.')
    f.report.assert_called_once_with(expected)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('cleanup_mode', ['refusal', 'exception'])
def test_committed_restore_keeps_path_without_auto_open_when_confirmation_fails(prepared, language, cleanup_mode):
    f, env, _, _, confirmation, restore, restored = prepared
    f.ui_language = language
    confirmation.ShowModal.return_value = env['wx'].ID_YES
    if cleanup_mode == 'refusal':
        confirmation.Destroy.return_value = False
    else:
        confirmation.Destroy.side_effect = RuntimeError('Native cleanup failed')
    f.restore_backup(None)
    f.run_job.assert_called_once()
    _, operation, done = f.run_job.call_args.args
    done(operation())
    confirmation.Destroy.assert_called_once()
    restore.assert_called_once()
    f._open_data_root.assert_not_called()
    env['show_text'].assert_not_called()
    prefix = (f'Резервну копію відновлено до {restored}; підтвердження відкриття не завершено: '
              if language == 'uk' else
              f'Backup restored to {restored}; opening confirmation did not complete: ')
    assert f.report.call_args.args[0].startswith(prefix)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('stage', ['source', 'checksum'])
def test_restore_reports_primary_and_secondary_modal_failures(prepared, language, stage):
    f, env, dirs, checksum, _, restore, _ = prepared
    f.ui_language = language
    rejected = dirs[0] if stage == 'source' else checksum
    (rejected.GetPath if stage == 'source' else rejected.GetValue).side_effect = ValueError('Primary modal failure')
    rejected.Destroy.side_effect = RuntimeError('Secondary modal failure')
    f.restore_backup(None)
    rejected.Destroy.assert_called_once()
    f.run_job.assert_not_called()
    restore.assert_not_called()
    report = f.report.call_args.args[0]
    assert 'Primary modal failure' in report and 'Secondary modal failure' in report
    assert ('Також не вдалося закрити діалог резервного копіювання' if language == 'uk'
            else 'Backup dialog cleanup also failed') in report
