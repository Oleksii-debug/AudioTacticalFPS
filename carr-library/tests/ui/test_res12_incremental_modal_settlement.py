"""Real incremental repository UI: explicit native dismissal before admission."""
from hashlib import sha256
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest
from carr_library.application import LibraryApp
from carr_library import incremental_backup
from carr_library.ui import incremental_backup_dialog as ui


def _modal_inventory(root):
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


def _native_restore_route(monkeypatch, app, language, repository, token, parent):
    frame = SimpleNamespace(library=app, ui_language=language, _closing=False, working=False,
                            cancel_event=Event(), queued=[], messages=[], outputs=[])
    frame.run_job = lambda *args: frame.queued.append(args)
    frame.report = frame.messages.append
    monkeypatch.setitem(sys.modules, 'carr_library.ui.desktop_app',
        SimpleNamespace(show_text=lambda _, title, value: frame.outputs.append((title, value))))
    action, selected, checksum, folder, name = (Mock() for _ in range(5))
    controls = dict(action=action, repository=selected, checksum=checksum,
                    output_parent=folder, output_name=name)
    for control in controls.values():
        control.ShowModal.return_value = 1
        control.Destroy.return_value = True
    action.GetSelection.return_value = 5
    selected.GetPath.return_value = str(repository)
    checksum.GetValue.return_value = token
    folder.GetPath.return_value = str(parent)
    name.GetValue.return_value = 'restored'
    wx = SimpleNamespace(ID_OK=1, OK=1, CANCEL=2, DD_DIR_MUST_EXIST=4,
                         SingleChoiceDialog=Mock(return_value=action),
                         DirDialog=Mock(side_effect=[selected, folder]),
                         TextEntryDialog=Mock(side_effect=[checksum, name]))
    monkeypatch.setitem(sys.modules, 'wx', wx)
    def retry():
        for control in controls.values():
            control.Destroy.side_effect = None
            control.Destroy.return_value = True
            control.ShowModal.return_value = 1
        checksum.GetValue.side_effect = None
        wx.DirDialog.side_effect = [selected, folder]
        wx.TextEntryDialog.side_effect = [checksum, name]
    return frame, controls, retry


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('point', ['action', 'repository', 'checksum', 'output_parent', 'output_name',
                                   'cancel', 'primary-exception', 'primary-refusal', 'invalid-selection'])
def test_incremental_native_dismissal_refusal_and_fresh_verified_restore(tmp_path, monkeypatch, language, point):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Immutable original Ω')
    app.add_text(workspace, 'Original', 'Railway exact original. Україна.')
    repo = tmp_path / 'repository'
    incremental_backup.initialize_repository(repo)
    saved = incremental_backup.create_snapshot(app, repo)
    token = saved['snapshot_sha256']
    before = _modal_inventory(repo)
    parent = tmp_path / 'output'
    parent.mkdir()
    destination = parent / 'restored'
    frame, controls, retry = _native_restore_route(monkeypatch, app, language, repo, token, parent)
    failed = controls['checksum' if point.startswith('primary') else 'action' if point in ('cancel', 'invalid-selection') else point]
    if point.startswith('primary'):
        failed.GetValue.side_effect = ValueError('Primary checksum failure')
    if point == 'primary-exception':
        failed.Destroy.side_effect = OSError('Secondary dismissal failure')
    else:
        failed.Destroy.return_value = False
    if point == 'cancel':
        failed.ShowModal.return_value = 2
    if point == 'invalid-selection':
        failed.GetSelection.return_value = -1
    ui.show_incremental_backup(frame)
    failed.Destroy.assert_called_once()
    assert frame.queued == [] and frame.outputs == [] and not destination.exists()
    assert _modal_inventory(repo) == before
    assert len(frame.messages) == 1 and not frame._incremental_backup_prompt_active
    if point.startswith('primary'):
        assert 'Primary checksum failure' in frame.messages[0]
        note = ('Також не вдалося закрити діалог резервного копіювання' if language == 'uk'
                else 'Backup dialog cleanup also failed')
        assert note in frame.messages[0]
        if point == 'primary-exception':
            assert 'Secondary dismissal failure' in frame.messages[0]
    elif point == 'invalid-selection':
        expected = ('Виберіть конкретну дію інкрементного резервного копіювання.' if language == 'uk'
                    else 'Choose an explicit incremental backup action.')
        assert frame.messages[0].startswith(expected + '\n')
    else:
        assert frame.messages[0] == ('Закриття діалогу резервного копіювання не підтверджено.' if language == 'uk'
                                     else 'The backup dialog did not confirm closure.')
    if point == 'cancel':
        failed.GetSelection.assert_not_called()
    retry()
    controls['action'].GetSelection.return_value = 5
    ui.show_incremental_backup(frame)
    assert len(frame.queued) == 1
    _, work, done = frame.queued[0]
    receipt = work()
    done(receipt)
    assert receipt['restored'] and Path(receipt['path']) == destination
    recovered = LibraryApp(destination)
    assert recovered.search(workspace, 'Railway')[0].quote == 'Railway'
    assert str(destination) in frame.outputs[0][1]
    assert incremental_backup.verify_snapshot(repo, token)['payloads_verified']
    assert _modal_inventory(repo) == before


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_incremental_predecessor_refusal_does_not_publish_successor_until_retry(tmp_path, monkeypatch, language):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Retained snapshots')
    app.add_text(workspace, 'First', 'Railway original.')
    repo = tmp_path / 'repository'
    incremental_backup.initialize_repository(repo)
    first = incremental_backup.create_snapshot(app, repo)
    app.add_text(workspace, 'Second', 'Railway successor.')
    before = _modal_inventory(repo)
    frame, controls, retry = _native_restore_route(monkeypatch, app, language, repo,
        first['snapshot_sha256'], tmp_path)
    controls['action'].GetSelection.return_value = 1  # create
    controls['checksum'].Destroy.return_value = False
    ui.show_incremental_backup(frame)
    assert not frame.queued and not frame.outputs and frame.messages
    assert _modal_inventory(repo) == before
    retry()
    ui.show_incremental_backup(frame)
    assert len(frame.queued) == 1
    _, work, done = frame.queued[0]
    second = work()
    done(second)
    assert second['published'] and second['parent'] == first['snapshot_sha256']
    assert incremental_backup.verify_snapshot(repo, first['snapshot_sha256'])['payloads_verified']
    assert incremental_backup.verify_snapshot(repo, second['snapshot_sha256'])['payloads_verified']
    for saved, count in ((first, 1), (second, 2)):
        target = tmp_path / ('reopened-' + str(count))
        receipt = incremental_backup.restore_snapshot(repo, saved['snapshot_sha256'], target)
        assert receipt['restored'] and len(LibraryApp(target).search(workspace, 'Railway')) == count
