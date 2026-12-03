"""Truthful MSAA contracts for the Windows native library checklist.

The fake wx boundary exercises the real adapter and dialog event handler.
Actual Windows/NVDA speech acceptance is a separate native gate.
"""
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from carr_library.ui.checklist_accessibility import attach_checklist_accessibility
from carr_library.ui.federated_search import NativeSearchCenter


class Checklist:
    def __init__(self, choices):
        self.choices = list(choices)
        self.checked = [False] * len(choices)
        self.selection = -1
        self.focused = False
        self.enabled = self.visible = True
        self.name = 'Бібліотеки для пошуку'
        self.accessible = None
        self.handlers = {}
        self.commands = []

    def GetCount(self):
        return len(self.choices)

    def GetName(self):
        return self.name

    def SetName(self, name):
        self.name = name

    def GetString(self, index):
        return self.choices[index]

    def IsChecked(self, index):
        return self.checked[index]

    def Check(self, index, checked=True):
        self.checked[index] = checked

    def IsSelected(self, index):
        return self.selection == index

    def GetSelection(self):
        return self.selection

    def HasFocus(self):
        return self.focused

    def SetFocus(self):
        self.focused = True

    def IsEnabled(self):
        return self.enabled

    def Enable(self, enabled=True):
        self.enabled = enabled

    def IsShownOnScreen(self):
        return self.visible

    def SetAccessible(self, accessible):
        assert self.accessible is None
        self.accessible = accessible

    def GetId(self):
        return 52

    def Bind(self, binder, handler):
        assert binder.typeId not in self.handlers
        self.handlers[binder.typeId] = handler

    def GetEventHandler(self):
        return self

    def ProcessEvent(self, event):
        self.commands.append(event)
        self.handlers[event.event_type](event)
        return True


class CommandEvent:
    def __init__(self, event_type, control_id):
        self.event_type, self.control_id = event_type, control_id

    def SetInt(self, index):
        self.index = index

    def GetInt(self):
        return self.index

    def SetEventObject(self, control):
        self.control = control

    def GetEventObject(self):
        return self.control


@pytest.fixture
def boundary(monkeypatch):
    notifications = []

    class Accessible:
        def __init__(self, control):
            self.window = control

        @staticmethod
        def NotifyEvent(event_type, control, object_type, child_id):
            notifications.append((event_type, control, object_type, child_id,
                                  control.IsChecked(child_id - 1)))

    wx = MagicMock()
    wx.Platform = '__WXMSW__'
    wx.Accessible = Accessible
    wx.CommandEvent = CommandEvent
    wx.EVT_CHECKLISTBOX = SimpleNamespace(typeId=101)
    for index, name in enumerate((
            'ACC_OK', 'ACC_INVALID_ARG', 'ACC_NOT_IMPLEMENTED',
            'ACC_NOT_SUPPORTED', 'ACC_FAIL', 'ROLE_NONE',
            'ROLE_SYSTEM_LIST', 'ROLE_SYSTEM_CHECKBUTTON')):
        setattr(wx, name, index)
    for index, name in enumerate((
            'CHECKED', 'FOCUSABLE', 'FOCUSED', 'INVISIBLE',
            'SELECTABLE', 'SELECTED', 'UNAVAILABLE')):
        setattr(wx, 'ACC_STATE_SYSTEM_' + name, 1 << index)
    wx.ACC_EVENT_OBJECT_STATECHANGE = 0x800A
    wx.OBJID_CLIENT = -4
    monkeypatch.setitem(sys.modules, 'wx', wx)
    control = Checklist(('Café (library first)', 'Café (library second)'))
    accessible = attach_checklist_accessibility(control, 'uk')
    return SimpleNamespace(wx=wx, control=control, accessible=accessible,
                           notifications=notifications)


def test_simple_children_keep_localized_names_and_original_row_order(boundary):
    wx, control, accessible = boundary.wx, boundary.control, boundary.accessible
    assert control.accessible is accessible
    assert accessible.window is control
    assert accessible.GetChild(0) == (wx.ACC_OK, accessible)
    assert accessible.GetChildCount() == (wx.ACC_OK, 2)
    assert accessible.GetName(0) == (wx.ACC_OK, control.name)
    assert accessible.GetRole(0) == (wx.ACC_OK, wx.ROLE_SYSTEM_LIST)
    assert accessible.GetState(0) == (wx.ACC_NOT_IMPLEMENTED, 0)
    for child_id, label in enumerate(control.choices, 1):
        assert accessible.GetChild(child_id) == (wx.ACC_OK, None)
        assert accessible.GetName(child_id) == (wx.ACC_OK, label)
        assert accessible.GetRole(child_id) == (wx.ACC_OK, wx.ROLE_SYSTEM_CHECKBUTTON)
    # Native focus, hit testing, geometry and navigation remain delegated.
    for name in ('GetFocus', 'Navigate', 'GetLocation', 'HitTest', 'Select'):
        assert name not in type(accessible).__dict__
    assert control.handlers == {}
    assert boundary.notifications == []


@pytest.mark.parametrize('child_id', [-1, 3])
def test_invalid_child_ids_are_not_mapped_to_another_library(boundary, child_id):
    wx, accessible = boundary.wx, boundary.accessible
    assert accessible.GetChild(child_id) == (wx.ACC_INVALID_ARG, None)
    assert accessible.GetName(child_id) == (wx.ACC_INVALID_ARG, '')
    assert accessible.GetRole(child_id) == (wx.ACC_INVALID_ARG, wx.ROLE_NONE)
    assert accessible.GetState(child_id) == (wx.ACC_INVALID_ARG, 0)
    assert accessible.GetDefaultAction(child_id) == (wx.ACC_INVALID_ARG, '')
    assert accessible.DoDefaultAction(child_id) == wx.ACC_INVALID_ARG
    assert boundary.control.checked == [False, False]
    assert boundary.notifications == []


@pytest.mark.parametrize('checked', [False, True])
@pytest.mark.parametrize('selected', [False, True])
def test_check_mark_and_row_highlight_are_independent(boundary, checked, selected):
    wx, control, accessible = boundary.wx, boundary.control, boundary.accessible
    control.checked[:] = [checked, not checked]
    control.selection = 0 if selected else 1
    control.focused = True
    status, state = accessible.GetState(1)
    assert status == wx.ACC_OK
    assert bool(state & wx.ACC_STATE_SYSTEM_CHECKED) is checked
    assert bool(state & wx.ACC_STATE_SYSTEM_SELECTED) is selected
    assert bool(state & wx.ACC_STATE_SYSTEM_FOCUSED) is selected
    assert state & wx.ACC_STATE_SYSTEM_FOCUSABLE
    assert state & wx.ACC_STATE_SYSTEM_SELECTABLE
    # Read again after a programmatic change: there is no cached speech state.
    control.Check(0, not checked)
    assert bool(accessible.GetState(1)[1] & wx.ACC_STATE_SYSTEM_CHECKED) is not checked
    assert boundary.notifications == []


def test_focus_disabled_and_hidden_states_follow_the_control(boundary):
    wx, control, accessible = boundary.wx, boundary.control, boundary.accessible
    control.selection = 0
    control.Check(0)
    assert not accessible.GetState(1)[1] & wx.ACC_STATE_SYSTEM_FOCUSED
    control.focused = True
    assert accessible.GetState(1)[1] & wx.ACC_STATE_SYSTEM_FOCUSED
    control.Enable(False)
    control.visible = False
    state = accessible.GetState(1)[1]
    assert state & wx.ACC_STATE_SYSTEM_UNAVAILABLE
    assert state & wx.ACC_STATE_SYSTEM_INVISIBLE
    assert state & wx.ACC_STATE_SYSTEM_CHECKED
    assert not state & wx.ACC_STATE_SYSTEM_FOCUSABLE
    assert not state & wx.ACC_STATE_SYSTEM_FOCUSED
    assert accessible.DoDefaultAction(1) == wx.ACC_FAIL
    assert control.checked == [True, False]
    assert control.commands == []


def test_live_child_count_and_name_do_not_hold_stale_library_rows(boundary):
    wx, control, accessible = boundary.wx, boundary.control, boundary.accessible
    control.choices.pop()
    control.checked.pop()
    control.choices[0] = 'Перейменована бібліотека'
    assert accessible.GetChildCount() == (wx.ACC_OK, 1)
    assert accessible.GetName(1) == (wx.ACC_OK, 'Перейменована бібліотека')
    assert accessible.GetState(2) == (wx.ACC_INVALID_ARG, 0)
    accessible.notify_checked(1)
    assert boundary.notifications == []


@pytest.mark.parametrize('language,actions', [
    ('en', ('Check', 'Uncheck')), ('uk', ('Позначити', 'Зняти позначку')),
])
def test_default_action_toggles_only_target_and_reuses_dialog_change_event(boundary, language, actions):
    wx = boundary.wx
    control = Checklist(('First library', 'Second library'))
    accessible = attach_checklist_accessibility(control, language)
    view = NativeSearchCenter.__new__(NativeSearchCenter)
    view._libraries_accessible = accessible
    view.controller = SimpleNamespace(options_changed=Mock())
    control.Bind(wx.EVT_CHECKLISTBOX, view._libraries_changed)
    control.selection, control.focused = 1, True
    control.Check(1)
    assert accessible.GetDefaultAction(0) == (wx.ACC_OK, '')
    assert accessible.DoDefaultAction(0) == wx.ACC_NOT_SUPPORTED
    for expected_checked, expected_action in ((True, actions[0]), (False, actions[1])):
        assert accessible.GetDefaultAction(1) == (wx.ACC_OK, expected_action)
        assert accessible.DoDefaultAction(1) == wx.ACC_OK
        assert control.checked == [expected_checked, True]
        assert control.selection == 1 and control.focused
        event = control.commands[-1]
        assert event.event_type == wx.EVT_CHECKLISTBOX.typeId
        assert event.control_id == control.GetId()
        assert event.GetInt() == 0 and event.GetEventObject() is control
        assert boundary.notifications[-1] == (
            wx.ACC_EVENT_OBJECT_STATECHANGE, control, wx.OBJID_CLIENT, 1, expected_checked)
    assert view.controller.options_changed.call_count == 2


@pytest.mark.parametrize('checked', [False, True])
def test_native_toggle_reports_actual_state_and_invalidates_scope_once(boundary, checked):
    wx, control, accessible = boundary.wx, boundary.control, boundary.accessible
    control.Check(1, checked)
    control.selection, control.focused = 1, True
    view = NativeSearchCenter.__new__(NativeSearchCenter)
    view._libraries_accessible = accessible
    view.controller = SimpleNamespace(options_changed=Mock())
    # Native wx changes the check mark first, then emits this zero-based index.
    event = CommandEvent(wx.EVT_CHECKLISTBOX.typeId, control.GetId())
    event.SetInt(1)
    event.SetEventObject(control)
    view._libraries_changed(event)
    view.controller.options_changed.assert_called_once_with()
    assert boundary.notifications == [
        (wx.ACC_EVENT_OBJECT_STATECHANGE, control, wx.OBJID_CLIENT, 2, checked)]
    assert control.checked == [False, checked]
    assert control.selection == 1 and control.focused


def test_native_dialog_attaches_after_defaults_and_binds_single_change_route(boundary, monkeypatch):
    import carr_library.ui.federated_search as module

    wx = boundary.wx
    wx.CheckListBox.side_effect = lambda *args, **kwargs: Checklist(kwargs['choices'])
    controller = Mock()
    controller.next_cursor = None
    monkeypatch.setattr(module, 'SearchCenter', Mock(return_value=controller))
    rows = (SimpleNamespace(id='a', name='Same'), SimpleNamespace(id='b', name='Same'))
    view = NativeSearchCenter(SimpleNamespace(active=('b', None), ui_language='uk'), rows)
    control = view.libraries_control
    assert view.libraries == rows
    assert control.checked == [False, True]
    assert len(set(control.choices)) == 2
    assert view._libraries_accessible is control.accessible
    assert view._libraries_accessible.GetName(0) == (wx.ACC_OK, control.GetName())
    assert list(control.handlers) == [wx.EVT_CHECKLISTBOX.typeId]
    assert control.handlers[wx.EVT_CHECKLISTBOX.typeId] == view._libraries_changed
    assert boundary.notifications == []
    control.Check(1, False)
    event = CommandEvent(wx.EVT_CHECKLISTBOX.typeId, control.GetId())
    event.SetInt(1)
    event.SetEventObject(control)
    control.ProcessEvent(event)
    controller.options_changed.assert_called_once_with()
    assert boundary.notifications[-1][3:] == (2, False)


@pytest.mark.parametrize('platform', ['__WXGTK__', '__WXMAC__', None])
def test_other_ports_keep_native_accessibility_and_existing_option_invalidation(boundary, platform):
    boundary.wx.Platform = platform
    control = Checklist(('Only library',))
    assert attach_checklist_accessibility(control) is None
    assert control.accessible is None
    view = NativeSearchCenter.__new__(NativeSearchCenter)
    view._libraries_accessible = None
    view.controller = SimpleNamespace(options_changed=Mock())
    view._libraries_changed(SimpleNamespace())
    view.controller.options_changed.assert_called_once_with()
    assert boundary.notifications == []
