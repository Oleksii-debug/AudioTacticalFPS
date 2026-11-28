"""Native picker policy: explicit selection/cancellation and owned destruction."""
from types import SimpleNamespace
import sys

import pytest

from carr_library.ui.backup_capacity import choose_backup_capacity


@pytest.mark.parametrize('accepted,selection,expected', [
    (True, 0, (True, None)),
    (True, 1, (True, 'large-source-v1')),
    (True, 2, (True, 'research-library-v1')),
    (False, 1, (False, None)),
], ids=['ordinary', 'large', 'research', 'cancel'])
def test_selected_contract_or_cancel_is_explicit(monkeypatch, accepted, selection, expected):
    class Dialog:
        destroyed = False
        def GetId(self):
            return 51
        def Bind(self, event_type, handler):
            self.handler = handler
        def IsBeingDeleted(self):
            return False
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
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(
        GetApp=lambda: SimpleNamespace(IsScheduledForDestruction=lambda peer: False), ID_OK=1, EVT_WINDOW_DESTROY=object(),
        SingleChoiceDialog=lambda *args: dialog))
    assert choose_backup_capacity(object()) == expected
    assert dialog.destroyed


@pytest.mark.parametrize('selection', [-1, 3, True], ids=['none', 'outside', 'boolean'])
def test_invalid_selection_cannot_invent_backup_admission(monkeypatch, selection):
    dialog = SimpleNamespace(GetId=lambda: 51, Bind=lambda *args: None,
        IsBeingDeleted=lambda: False, SetSelection=lambda value: None, ShowModal=lambda: 1,
        GetSelection=lambda: selection, destroyed=False)
    dialog.Destroy = lambda: setattr(dialog, 'destroyed', True)
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(
        GetApp=lambda: SimpleNamespace(IsScheduledForDestruction=lambda peer: False), ID_OK=1, EVT_WINDOW_DESTROY=object(),
        SingleChoiceDialog=lambda *args: dialog))
    with pytest.raises(ValueError):
        choose_backup_capacity(object())
    assert dialog.destroyed


@pytest.mark.parametrize('own_event', [True, False], ids=['exact-native-death', 'foreign-child'])
def test_destroyed_modal_cannot_return_selection_or_destroy_the_peer_again(monkeypatch, own_event):
    class Dialog:
        alive, reads, destroys = True, 0, 0
        def GetId(self):
            assert self.alive
            return 51
        def Bind(self, event_type, handler):
            self.handler = handler
        def SetSelection(self, value):
            assert self.alive and value == 0
        def __bool__(self):
            return self.alive
        def IsBeingDeleted(self):
            assert self.alive
            return False
        def ShowModal(self):
            if own_event:
                self.alive = False
            self.handler(SimpleNamespace(GetId=lambda: 51 if own_event else 52,
                                         Skip=lambda: None))
            return 1
        def GetSelection(self):
            assert self.alive, 'A dead native chooser was read.'
            self.reads += 1
            return 2
        def Destroy(self):
            assert self.alive, 'A dead native chooser was destroyed again.'
            self.destroys += 1
            self.alive = False
    dialog = Dialog()
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(
        GetApp=lambda: SimpleNamespace(IsScheduledForDestruction=lambda peer: False), ID_OK=1,
        EVT_WINDOW_DESTROY=object(), SingleChoiceDialog=lambda *args: dialog))
    assert choose_backup_capacity(object()) == (
        (False, None) if own_event else (True, 'research-library-v1'))
    assert dialog.reads == dialog.destroys == (0 if own_event else 1)


def test_deferred_native_destruction_refuses_before_selection_and_does_not_repeat_destroy(monkeypatch):
    class Dialog:
        deleting = False
        def GetId(self):
            return 51
        def Bind(self, event_type, handler):
            self.handler = handler
        def SetSelection(self, value):
            assert value == 0
        def ShowModal(self):
            # wx top-level destruction may be deferred until idle: the native
            # death event has not arrived, and bool(peer) can still be True.
            self.deleting = True
            return 1
        def __bool__(self):
            return True
        def IsBeingDeleted(self):
            return self.deleting
        def GetSelection(self):
            pytest.fail('Read a native chooser already pending destruction.')
        def Destroy(self):
            pytest.fail('Repeated destruction of a deferred native chooser.')
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(
        GetApp=lambda: SimpleNamespace(IsScheduledForDestruction=lambda peer: False), ID_OK=1,
        EVT_WINDOW_DESTROY=object(), SingleChoiceDialog=lambda *args: Dialog()))
    assert choose_backup_capacity(object()) == (False, None)


def test_native_pending_delete_refuses_before_destroy_event_or_deleting_flag(monkeypatch):
    scheduled = set()
    class Dialog:
        def GetId(self):
            return 81
        def Bind(self, event_type, handler):
            self.handler = handler
        def SetSelection(self, value):
            assert value == 0
        def ShowModal(self):
            scheduled.add(self)
            return 1
        def __bool__(self):
            return True
        def IsBeingDeleted(self):
            return False
        def GetSelection(self):
            pytest.fail('Read the selection of a peer reported in the app pending-delete state.')
        def Destroy(self):
            pytest.fail('Repeated a native destruction that is already scheduled.')
    dialog = Dialog()
    application = SimpleNamespace(IsScheduledForDestruction=lambda peer: peer in scheduled)
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(
        GetApp=lambda: application, ID_OK=1, EVT_WINDOW_DESTROY=object(),
        SingleChoiceDialog=lambda *args: dialog))
    assert choose_backup_capacity(object()) == (False, None)
    assert scheduled == {dialog}
