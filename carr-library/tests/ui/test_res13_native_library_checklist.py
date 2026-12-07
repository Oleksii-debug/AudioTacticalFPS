"""State/notification contract for the Windows native library checklist."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui.federated_search import _make_library_checklist


class FakeEvent:
    def __init__(self, *, index=0, key=32, modifiers=0):
        self.index, self.key, self.modifiers = index, key, modifiers
        self.skipped = False

    def GetIndex(self):
        return self.index

    def GetKeyCode(self):
        return self.key

    def GetModifiers(self):
        return self.modifiers

    def Skip(self):
        self.skipped = True


class FakeList:
    synchronous = True

    def __init__(self, parent, **kwargs):
        self.rows, self.checked, self.events = [], set(), {}
        self.focused = -1
        self.selected = None
        self.enabled = False
        self.calls = []

    def InsertColumn(self, index, label):
        pass

    def EnableCheckBoxes(self, enabled):
        self.enabled = enabled

    def HasCheckBoxes(self):
        return self.enabled

    def InsertItem(self, index, label):
        self.rows.insert(index, label)

    def GetItemCount(self):
        return len(self.rows)

    def SetColumnWidth(self, index, width):
        pass

    def Focus(self, index):
        self.focused = index

    def Select(self, index):
        self.selected = index

    def GetFocusedItem(self):
        return self.focused

    def Bind(self, kind, callback):
        self.events[kind] = callback

    def IsItemChecked(self, index):
        return index in self.checked

    def CheckItem(self, index, checked):
        self.calls.append((index, checked))
        if checked:
            self.checked.add(index)
        else:
            self.checked.discard(index)
        if self.synchronous:
            self.events["checked" if checked else "unchecked"](FakeEvent(index=index))


def wx_stub():
    return SimpleNamespace(Platform="__WXMSW__", ListCtrl=FakeList,
        LC_REPORT=1, LC_SINGLE_SEL=2, LC_NO_HEADER=4, LIST_AUTOSIZE=-1,
        EVT_LIST_ITEM_CHECKED="checked", EVT_LIST_ITEM_UNCHECKED="unchecked",
        EVT_KEY_DOWN="key", WXK_SPACE=32, MOD_NONE=0, CheckListBox=Mock())


@pytest.mark.parametrize("synchronous", [True, False])
def test_check_state_changes_once_even_with_delayed_native_notification(synchronous):
    wx = wx_stub()
    view = _make_library_checklist(wx, object(), ["First & raw", "Друга"])
    view.synchronous = synchronous
    assert view.rows == ["First & raw", "Друга"]
    assert view.selected == view.focused == 0
    assert view.GetCheckedItems() == ()
    view.Check(1)
    assert view.GetCheckedItems() == (1,)
    change = Mock()
    view.bind_check_change(change)
    view.Check(0)
    view.events["checked"](FakeEvent(index=0))
    view.Check(0)
    assert view.GetCheckedItems() == (0, 1)
    assert change.call_count == 1
    view.Check(1, False)
    view.events["unchecked"](FakeEvent(index=1))
    assert view.GetCheckedItems() == (0,)
    assert change.call_count == 2


def test_native_mouse_notification_is_distinct_from_selection():
    view = _make_library_checklist(wx_stub(), None, ["A", "B"])
    change = Mock()
    view.bind_check_change(change)
    view.Select(1)
    assert view.GetCheckedItems() == ()
    change.assert_not_called()
    view.checked.add(1)
    event = FakeEvent(index=1)
    view.events["checked"](event)
    assert event.skipped and view.GetCheckedItems() == (1,)
    change.assert_called_once_with()


@pytest.mark.parametrize("synchronous", [True, False])
def test_space_toggles_the_focused_item_only_without_default_double_toggle(synchronous):
    view = _make_library_checklist(wx_stub(), None, ["A", "B"])
    view.synchronous = synchronous
    view.Focus(1)
    change = Mock()
    view.bind_check_change(change)
    for expected in (True, False):
        event = FakeEvent()
        view.events["key"](event)
        assert not event.skipped and view.IsChecked(1) == expected
        assert not view.IsChecked(0)
    assert change.call_count == 2
    assert view.calls == [(1, True), (1, False)]


@pytest.mark.parametrize("key,modifiers", [(32, 2), (36, 0), (9, 0)])
def test_other_keys_keep_native_navigation(key, modifiers):
    view = _make_library_checklist(wx_stub(), None, ["A"])
    event = FakeEvent(key=key, modifiers=modifiers)
    view.events["key"](event)
    assert event.skipped and not view.calls


def test_empty_control_does_not_toggle_a_missing_row():
    view = _make_library_checklist(wx_stub(), None, [])
    event = FakeEvent()
    view.events["key"](event)
    assert not view.calls and view.GetCheckedItems() == ()


def test_other_platform_retains_original_control():
    wx = wx_stub()
    wx.Platform = "__WXGTK__"
    parent = object()
    assert _make_library_checklist(wx, parent, ["A"]) is wx.CheckListBox.return_value
    wx.CheckListBox.assert_called_once_with(parent, choices=["A"], size=(-1, 95))


@pytest.mark.parametrize("focused_index,expected_home", [(0, False), (1, True), (-1, True), (None, True)])
def test_nvda_initial_library_focus_does_not_interrupt_pending_speech(focused_index, expected_home):
    # Exercise the actual native acceptance helper without an OS or NVDA.
    from importlib.util import module_from_spec, spec_from_file_location
    from pathlib import Path
    spec = spec_from_file_location("res13_native_research_probe",
                                   Path(__file__).with_name("native_nvda_research_smoke.py"))
    probe = module_from_spec(spec)
    spec.loader.exec_module(probe)
    libraries = SimpleNamespace()
    if focused_index is not None:
        libraries.GetFocusedItem = lambda: focused_index
    wx = SimpleNamespace(WXK_TAB=9, MOD_SHIFT=4, WXK_HOME=36,
                         Window=SimpleNamespace(FindFocus=lambda: libraries))
    events = []
    def mark(name):
        events.append(("mark", name))
    def press(key, modifiers=0):
        events.append(("key", key, modifiers))
    def wait(predicate, label):
        assert predicate()
        events.append(("wait", label))
        yield "native focus"
    def speech(mark_name, required, label):
        events.append(("speech", mark_name, required, label))
        yield "actual selected-library speech"
    flow = probe.focus_initial_library(wx, libraries, mark, press, wait, speech)
    assert next(flow) == "native focus"
    assert events == [("mark", "libraries"), ("key", 9, 4), ("wait", "Shift+Tab to libraries")]
    assert next(flow) == "actual selected-library speech"
    assert events[3:] == ([("key", 36, 0)] if expected_home else []) + [
        ("speech", "libraries", ["NVDA synthetic library"], "selected source library")]
    with pytest.raises(StopIteration):
        next(flow)
