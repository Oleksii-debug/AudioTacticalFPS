"""Nested native keymap dialogs must not publish stale choices."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui import keyboard_settings as ks


def editor(monkeypatch, tmp_path):
    d = object.__new__(ks.KeyboardSettingsDialog)
    d.original_store = SimpleNamespace(path=tmp_path / 'private' / 'keyboard-shortcuts.json')
    d.original_overrides = {'main.one': 'Ctrl+1'}
    d.draft = {'main.one': 'Ctrl+2'}
    d.manager = SimpleNamespace(store=d.original_store, overrides=dict(d.original_overrides),
                                validate=Mock(side_effect=dict), apply_overrides=Mock())
    d.contexts = ['main']
    d.context = Mock()
    d.context.GetSelection.return_value = 0
    d.rows = [SimpleNamespace(command_id='main.one')]
    d.commands = Mock()
    d.commands.GetSelection.return_value = 0
    d.shortcut = Mock()
    d.shortcut.GetValue.return_value = 'Ctrl+3'
    d.dialog = Mock()
    d.rebuild = Mock()
    d._message = Mock()
    d.tr = lambda message: message
    selected = tmp_path / 'external.json'
    chooser = Mock()
    chooser.ShowModal.return_value = 1
    chooser.GetPath.return_value = str(selected)
    d.wx = SimpleNamespace(ID_OK=1, FD_OPEN=2, FD_FILE_MUST_EXIST=4, FD_SAVE=8,
                           FileDialog=Mock(return_value=chooser))
    reader = Mock()
    reader.return_value.load.return_value = {'main.one': 'Ctrl+4'}
    approval = Mock(return_value=object())
    writer = Mock()
    monkeypatch.setattr(ks, 'KeymapStore', reader)
    monkeypatch.setattr(ks, 'approve_export_destination', approval)
    monkeypatch.setattr(ks, 'write_export', writer)
    return d, chooser, reader, approval, writer


@pytest.mark.parametrize('operation', ['import_map', 'export_map'])
@pytest.mark.parametrize('callback', ['assign', 'reset_selected', 'reset_all', 'save',
                                      'import_map', 'export_map'])
def test_nested_picker_blocks_parent_mutations(monkeypatch, tmp_path, operation, callback):
    d, chooser, reader, approval, writer = editor(monkeypatch, tmp_path)
    def show():
        if chooser.ShowModal.call_count == 1:
            getattr(d, callback)()
            return 1
        return 0
    chooser.ShowModal.side_effect = show
    getattr(d, operation)()
    d.wx.FileDialog.assert_called_once()
    chooser.Destroy.assert_called_once()
    d.manager.apply_overrides.assert_not_called()
    d.dialog.EndModal.assert_not_called()
    if operation == 'import_map':
        assert d.draft == {'main.one': 'Ctrl+4'}
        reader.return_value.load.assert_called_once()
        writer.assert_not_called()
        d.rebuild.assert_called_once()
    else:
        assert d.draft == {'main.one': 'Ctrl+2'}
        reader.assert_not_called()
        writer.assert_called_once()
        assert json.loads(writer.call_args.args[1])['bindings'] == d.draft
        d.rebuild.assert_not_called()


def invalidate(d, kind):
    if kind == 'close':
        d._settled = True
    elif kind == 'root':
        d.manager.store = SimpleNamespace(path=d.original_store.path.parent / 'other.json')
    elif kind == 'overrides':
        d.manager.overrides = {'main.one': 'Ctrl+5'}
    else:
        d.draft = {'main.one': 'Ctrl+6'}


@pytest.mark.parametrize('operation', ['import_map', 'export_map'])
@pytest.mark.parametrize('stage', ['picker', 'destroy'])
@pytest.mark.parametrize('kind', ['close', 'root', 'overrides', 'draft'])
def test_stale_picker_result_does_not_read_or_write(monkeypatch, tmp_path, operation, stage, kind):
    d, chooser, reader, approval, writer = editor(monkeypatch, tmp_path)
    def stale():
        invalidate(d, kind)
        return 1
    if stage == 'picker':
        chooser.ShowModal.side_effect = stale
    else:
        chooser.Destroy.side_effect = stale
    getattr(d, operation)()
    chooser.Destroy.assert_called_once()
    reader.assert_not_called()
    approval.assert_not_called()
    writer.assert_not_called()
    d.rebuild.assert_not_called()
    if kind == 'close':
        d._message.assert_not_called()


@pytest.mark.parametrize('kind', ['close', 'root', 'overrides', 'draft'])
def test_stale_overwrite_confirmation_cannot_publish(monkeypatch, tmp_path, kind):
    d, chooser, reader, approval, writer = editor(monkeypatch, tmp_path)
    def confirm(*args, **kwargs):
        invalidate(d, kind)
        return object()
    approval.side_effect = confirm
    d.export_map()
    approval.assert_called_once()
    writer.assert_not_called()
    if kind == 'close':
        d._message.assert_not_called()


@pytest.mark.parametrize('callback', ['assign', 'reset_selected', 'reset_all', 'save',
                                      'import_map', 'export_map'])
def test_overwrite_confirmation_cannot_reenter_parent(monkeypatch, tmp_path, callback):
    d, chooser, reader, approval, writer = editor(monkeypatch, tmp_path)
    def confirm(*args, **kwargs):
        if approval.call_count == 1:
            getattr(d, callback)()
        return object()
    approval.side_effect = confirm
    d.export_map()
    approval.assert_called_once()
    d.wx.FileDialog.assert_called_once()
    d.manager.apply_overrides.assert_not_called()
    d.dialog.EndModal.assert_not_called()
    writer.assert_called_once()
    assert json.loads(writer.call_args.args[1])['bindings'] == {'main.one': 'Ctrl+2'}
    assert d.draft == {'main.one': 'Ctrl+2'}


@pytest.mark.parametrize('operation', ['import_map', 'export_map'])
def test_picker_failure_is_reported_and_retry_is_possible(monkeypatch, tmp_path, operation):
    d, chooser, reader, approval, writer = editor(monkeypatch, tmp_path)
    chooser.ShowModal.side_effect = [RuntimeError('picker failed'), 1]
    getattr(d, operation)()
    chooser.Destroy.assert_called_once()
    assert 'picker failed' in d._message.call_args.args[0]
    reader.assert_not_called()
    writer.assert_not_called()
    getattr(d, operation)()
    assert chooser.Destroy.call_count == 2
    if operation == 'import_map':
        reader.return_value.load.assert_called_once()
    else:
        writer.assert_called_once()


@pytest.mark.parametrize('operation', ['import_map', 'export_map'])
def test_cancel_releases_nested_lock_without_publication(monkeypatch, tmp_path, operation):
    d, chooser, reader, approval, writer = editor(monkeypatch, tmp_path)
    chooser.ShowModal.side_effect = [0, 1]
    getattr(d, operation)()
    reader.assert_not_called()
    writer.assert_not_called()
    d._message.assert_not_called()
    getattr(d, operation)()
    assert chooser.Destroy.call_count == 2
    assert reader.call_count + writer.call_count == 1
