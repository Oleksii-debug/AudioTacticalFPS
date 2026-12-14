"""Native picker policy: explicit selection/cancellation and owned destruction."""
from types import SimpleNamespace
import sys
from unittest.mock import Mock

import pytest

from carr_library.ui.backup_capacity import choose_backup_capacity


@pytest.mark.parametrize('accepted,selection,expected', [
    (True, 0, (True, None)),
    (True, 1, (True, 'large-source-v1')),
    (False, 1, (False, None)),
], ids=['ordinary', 'large', 'cancel'])
def test_selected_contract_or_cancel_is_explicit(monkeypatch, accepted, selection, expected):
    class Dialog:
        destroyed = False
        def SetName(self, value):
            assert value == 'Complete-backup capacity'
        def SetSelection(self, value):
            assert value == 0
        def ShowModal(self):
            return 1 if accepted else 2
        def GetSelection(self):
            assert accepted
            return selection
        def Destroy(self):
            self.destroyed = True
    dialog = Dialog()
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(ID_OK=1,
        SingleChoiceDialog=lambda *args: dialog))
    assert choose_backup_capacity(object()) == expected
    assert dialog.destroyed


@pytest.mark.parametrize('selection', [-1, 2, True], ids=['none', 'outside', 'boolean'])
def test_invalid_selection_cannot_invent_backup_admission(monkeypatch, selection):
    dialog = SimpleNamespace(SetName=lambda value: None, SetSelection=lambda value: None, ShowModal=lambda: 1,
        GetSelection=lambda: selection, destroyed=False)
    dialog.Destroy = lambda: setattr(dialog, 'destroyed', True)
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(ID_OK=1,
        SingleChoiceDialog=lambda *args: dialog))
    with pytest.raises(ValueError):
        choose_backup_capacity(object())
    assert dialog.destroyed



@pytest.fixture
def capacity_dialog(monkeypatch):
    dialog = Mock()
    dialog.FindWindow.return_value = None
    dialog.ShowModal.return_value = 1
    dialog.GetSelection.return_value = 1
    dialog.Destroy.return_value = True
    wx = SimpleNamespace(ID_OK=1, ID_CANCEL=2, SingleChoiceDialog=Mock(return_value=dialog))
    monkeypatch.setitem(sys.modules, 'wx', wx)
    return dialog


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('answer,selection', [(1, 0), (1, 1), (2, 1)],
                         ids=['ordinary', 'large', 'cancel'])
def test_unacknowledged_capacity_closure_never_returns_authority(capacity_dialog, language, answer, selection):
    dialog = capacity_dialog
    dialog.ShowModal.return_value = answer
    dialog.GetSelection.return_value = selection
    dialog.Destroy.return_value = False
    expected = ('Закриття діалогу місткості резервної копії не підтверджено.' if language == 'uk'
                else 'The backup capacity dialog did not confirm closure.')
    with pytest.raises(RuntimeError) as raised:
        choose_backup_capacity(SimpleNamespace(ui_language=language))
    assert str(raised.value) == expected
    dialog.Destroy.assert_called_once()
    if answer != 1:
        dialog.GetSelection.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('cleanup_mode', ['refusal', 'exception'])
@pytest.mark.parametrize('phase', ['display', 'selection'])
def test_capacity_cleanup_preserves_primary_error(capacity_dialog, language, cleanup_mode, phase):
    dialog = capacity_dialog
    primary = ValueError('Original capacity failure')
    (dialog.ShowModal if phase == 'display' else dialog.GetSelection).side_effect = primary
    if cleanup_mode == 'refusal':
        dialog.Destroy.return_value = False
    else:
        dialog.Destroy.side_effect = RuntimeError('Secondary capacity failure')
    with pytest.raises(ValueError) as raised:
        choose_backup_capacity(SimpleNamespace(ui_language=language))
    assert raised.value is primary
    prefix = ('Також не вдалося закрити діалог місткості резервної копії: ' if language == 'uk'
              else 'Backup capacity dialog cleanup also failed: ')
    assert len(primary.__notes__) == 1 and primary.__notes__[0].startswith(prefix)
    dialog.Destroy.assert_called_once()


def test_successful_profile_requires_cleanup_before_retry(capacity_dialog):
    dialog = capacity_dialog
    dialog.Destroy.side_effect = [RuntimeError('Native cleanup failed'), True]
    with pytest.raises(RuntimeError, match='Native cleanup failed'):
        choose_backup_capacity(object())
    assert choose_backup_capacity(object()) == (True, 'large-source-v1')
    assert dialog.Destroy.call_count == 2
