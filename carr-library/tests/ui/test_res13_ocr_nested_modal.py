"""Synthetic child-modal callbacks; no physical keyboard or NVDA verdict."""
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui import ocr_language_dialog as ui


@pytest.fixture
def case(monkeypatch, tmp_path):
    view = ui.OcrOptionsActions()
    view.closed = view.busy = False
    view.result = None
    view.preset_root = tmp_path
    view.catalog = SimpleNamespace(integrity='system_installation')
    view.current_config = Mock(return_value=object())
    view.presets = Mock()
    view.presets.GetSelection.return_value = 0
    view.preset_items = (('Saved: test', {}, 'test'),)
    view._presets = Mock()
    view.report = Mock()
    view.EndModal = Mock()
    view.rescan = Mock()
    view.pack_installed = Mock()
    entry, picker = Mock(), Mock()
    entry.ShowModal.return_value = picker.ShowModal.return_value = 1
    entry.GetValue.return_value = 'test'
    picker.GetPath.return_value = str(tmp_path)
    wx = SimpleNamespace(ID_OK=1, YES=2, YES_NO=4, NO_DEFAULT=8, ICON_QUESTION=16,
                         DD_DEFAULT_STYLE=32, DD_DIR_MUST_EXIST=64,
                         TextEntryDialog=Mock(return_value=entry),
                         DirDialog=Mock(return_value=picker), MessageBox=Mock(return_value=2))
    monkeypatch.setitem(sys.modules, 'wx', wx)
    store, delete, manager = Mock(), Mock(), Mock()
    monkeypatch.setattr(ui, 'store_preset', store)
    monkeypatch.setattr(ui, 'delete_preset', delete)
    monkeypatch.setitem(sys.modules, 'carr_library.ui.ocr_model_manager',
                        SimpleNamespace(show_ocr_model_manager=manager))
    return SimpleNamespace(v=view, wx=wx, entry=entry, picker=picker,
                           store=store, delete=delete, manager=manager, root=tmp_path)


def invalidate(view, state):
    setattr(view, state, object() if state == 'result' else True)


@pytest.mark.parametrize('state', ['closed', 'busy', 'result'])
@pytest.mark.parametrize('stage', ['save-name', 'save-replace', 'delete', 'choose-parent',
                                   'choose-name', 'manager'])
def test_child_completion_cannot_publish_into_inactive_parent(case, state, stage):
    def late(answer):
        invalidate(case.v, state)
        return answer

    if stage == 'save-name':
        case.entry.ShowModal.side_effect = lambda: late(1)
        case.v.save_preset()
        case.store.assert_not_called()
        case.entry.Destroy.assert_called_once()
    elif stage == 'save-replace':
        case.store.side_effect = [FileExistsError('duplicate'), None]
        case.wx.MessageBox.side_effect = lambda *a: late(2)
        case.v.save_preset()
        assert case.store.call_count == 1
    elif stage == 'delete':
        case.wx.MessageBox.side_effect = lambda *a: late(2)
        case.v.remove_preset()
        case.delete.assert_not_called()
    elif stage == 'choose-parent':
        case.picker.ShowModal.side_effect = lambda: late(1)
        case.v.choose_pack_directory('pack_installed', new=True)
        case.wx.TextEntryDialog.assert_not_called()
        case.v.pack_installed.SetValue.assert_not_called()
        case.picker.Destroy.assert_called_once()
    elif stage == 'choose-name':
        case.entry.ShowModal.side_effect = lambda: late(1)
        case.v.choose_pack_directory('pack_installed', new=True)
        case.v.pack_installed.SetValue.assert_not_called()
        case.entry.Destroy.assert_called_once()
    else:
        case.manager.side_effect = lambda *a: late(None)
        case.v.manage_models()
        case.v.rescan.assert_not_called()
    case.v._presets.assert_not_called()
    assert not getattr(case.v, '_nested_action_active', False)


@pytest.mark.parametrize('state', ['closed', 'busy', 'result'])
def test_inactive_parent_cannot_open_another_child(case, state):
    invalidate(case.v, state)
    case.v.save_preset()
    case.v.remove_preset()
    case.v.choose_pack_directory('pack_installed')
    case.v.manage_models()
    case.wx.TextEntryDialog.assert_not_called()
    case.wx.MessageBox.assert_not_called()
    case.wx.DirDialog.assert_not_called()
    case.manager.assert_not_called()
    case.store.assert_not_called()
    case.delete.assert_not_called()


def test_reentrant_preset_delete_and_accept_are_inert(case):
    def nested():
        case.v.remove_preset()
        case.v.accept()
        return 1
    case.entry.ShowModal.side_effect = nested
    case.v.save_preset()
    case.delete.assert_not_called()
    case.v.EndModal.assert_not_called()
    case.store.assert_called_once_with(case.root, 'test', case.v.current_config.return_value)
    case.v.remove_preset()
    case.delete.assert_called_once_with(case.root, 'test')


def test_successful_directory_choice_and_manager_remain_available(case):
    case.v.choose_pack_directory('pack_installed', new=True)
    case.v.pack_installed.SetValue.assert_called_once_with(str(case.root / 'test'))
    case.v.pack_installed.SetFocus.assert_called_once()
    case.v.manage_models()
    case.manager.assert_called_once_with(case.v)
    case.v.rescan.assert_called_once_with()


def test_exception_releases_nested_command_guard(case):
    case.entry.ShowModal.side_effect = RuntimeError('synthetic child failure')
    case.v.save_preset()
    case.entry.Destroy.assert_called_once()
    case.v.report.assert_called_once_with('synthetic child failure')
    case.entry.ShowModal.side_effect = None
    case.v.save_preset()
    case.store.assert_called_once()
