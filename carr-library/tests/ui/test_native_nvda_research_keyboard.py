"""Portable admission for real-keyboard NVDA selection, not speech simulation."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest


_SPEC = importlib.util.spec_from_file_location(
    "research_nvda_keyboard_probe", Path(__file__).with_name("native_nvda_research_smoke.py"))
probe = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(probe)


class NativeText:
    def __init__(self):
        self.handle = 0x100000001
        self.selection = ""
        self.reads = 0
        self.editable = False

    def GetHandle(self):
        return self.handle

    def IsEditable(self):
        return self.editable

    def GetStringSelection(self):
        self.reads += 1
        return self.selection


class Simulator:
    def __init__(self):
        self.calls = []
        self.down_fault = self.up_fault = None
        self.on_down = None

    def KeyDown(self, key):
        self.calls.append(("down", key))
        if self.on_down is not None:
            self.on_down(key)
        if self.down_fault and key == self.down_fault[0]:
            if self.down_fault[1] == "raise":
                raise OSError("key-down failed")
            return False
        return True

    def KeyUp(self, key):
        self.calls.append(("up", key))
        if self.up_fault and key == self.up_fault[0]:
            if self.up_fault[1] == "raise":
                raise OSError("key-up failed")
            return False
        return True


def fixture(target=probe.QUOTE):
    control = NativeText()
    owner = SimpleNamespace(GetHandle=lambda: 0x200000001)
    state = SimpleNamespace(focus=control, foreground=owner.GetHandle())
    wx = SimpleNamespace(
        TextCtrl=NativeText, Window=SimpleNamespace(FindFocus=lambda: state.focus),
        GetTopLevelParent=lambda _focus: owner,
        WXK_CONTROL=1, WXK_END=2, WXK_SHIFT=3, WXK_UP=4, WXK_INSERT=5)
    simulator, actions = Simulator(), []
    reader = probe.NativeSelectionReader(
        wx, simulator, lambda: state.foreground, actions, control, target)
    return SimpleNamespace(reader=reader, control=control, wx=wx,
                           state=state, simulator=simulator, actions=actions)


@pytest.mark.parametrize("target", [probe.QUOTE, probe.RAW_SOURCE])
def test_each_tick_yields_before_observing_native_selection_and_reports_exact_text(target):
    f = fixture(target)
    assert f.reader() is False
    assert f.control.reads == 0
    assert f.simulator.calls == [("down", 1), ("down", 2), ("up", 2), ("up", 1)]
    assert f.reader() is False
    assert f.control.reads == 1 and f.reader.extensions == 1
    assert f.simulator.calls[-4:] == [("down", 3), ("down", 4), ("up", 4), ("up", 3)]
    # Native state is provided by this double only after the event-loop turn.
    # No speech, wx application, executable or live NVDA is started by this test.
    f.control.selection = "Source: " + target + "\r\nCitation."
    assert f.reader() is True
    assert f.reader.selection == f.control.selection
    assert f.simulator.calls[-6:] == [
        ("down", 5), ("down", 3), ("down", 4), ("up", 4), ("up", 3), ("up", 5)]
    assert len(f.actions) == len(f.simulator.calls)
    assert all(row["wx_accepted"] is True and row["hwnd"] == 0x100000001 for row in f.actions)


@pytest.mark.parametrize("reason", ["focus", "foreground", "editable", "replaced_hwnd"])
def test_wrong_control_or_owner_fails_before_input(reason):
    f = fixture()
    if reason == "focus":
        f.state.focus = NativeText()
    elif reason == "foreground":
        f.state.foreground = 999
    elif reason == "editable":
        f.control.editable = True
    else:
        f.control.handle += 1
    with pytest.raises(RuntimeError, match="exact read-only control"):
        f.reader()
    assert f.simulator.calls == [] and f.actions == []


def test_focus_change_between_key_downs_releases_only_our_held_key():
    f = fixture()
    f.simulator.on_down = lambda _key: setattr(f.state, "focus", NativeText())
    with pytest.raises(RuntimeError, match="foreground owner"):
        f.reader()
    assert f.simulator.calls == [("down", 1), ("up", 1)]


@pytest.mark.parametrize("key", [5, 3, 4])
@pytest.mark.parametrize("failure", ["false", "raise"])
def test_report_gesture_keydown_failure_releases_insert_and_all_attempted_keys(key, failure):
    f = fixture()
    assert f.reader() is False
    f.control.selection = probe.QUOTE
    f.simulator.calls.clear()
    f.actions.clear()
    f.simulator.down_fault = key, failure
    with pytest.raises(OSError if failure == "raise" else RuntimeError):
        f.reader()
    attempted = [5, 3, 4][: [5, 3, 4].index(key) + 1]
    assert f.simulator.calls == (
        [("down", value) for value in attempted] + [("up", value) for value in reversed(attempted)])
    assert f.reader.reported is False
    failed_row = next(row for row in f.actions if row["event"] == "key_down" and row["key"] == key)
    assert failed_row.get("error") == "OSError" if failure == "raise" else failed_row["wx_accepted"] is False


@pytest.mark.parametrize("key", [4, 3, 5])
@pytest.mark.parametrize("failure", ["false", "raise"])
def test_release_failure_still_releases_every_other_owned_key_and_fails(key, failure):
    f = fixture()
    assert f.reader() is False
    f.control.selection = probe.QUOTE
    f.simulator.calls.clear()
    f.simulator.up_fault = key, failure
    with pytest.raises(RuntimeError, match="could not all be released"):
        f.reader()
    assert f.simulator.calls[-3:] == [("up", 4), ("up", 3), ("up", 5)]
    assert f.reader.reported is False


def test_input_error_is_preserved_when_cleanup_also_fails():
    f = fixture()
    assert f.reader() is False
    f.control.selection = probe.QUOTE
    f.simulator.down_fault = 4, "raise"
    f.simulator.up_fault = 4, "raise"
    with pytest.raises(OSError, match="key-down failed"):
        f.reader()
    assert f.simulator.calls[-3:] == [("up", 4), ("up", 3), ("up", 5)]


@pytest.mark.parametrize("length", [635, 655])
def test_original_full_selection_sizes_never_report_quote_success(length):
    f = fixture()
    assert f.reader() is False
    f.control.selection = probe.QUOTE + "x" * (length - len(probe.QUOTE))
    before = list(f.simulator.calls)
    with pytest.raises(AssertionError, match="text-reporting limit"):
        f.reader()
    assert f.simulator.calls == before and not f.reader.reported


@pytest.mark.parametrize("line_ending", ["\n", "\r\n"])
def test_crlf_expansion_must_remain_strictly_below_pinned_512_limit(line_ending):
    f = fixture("X")
    assert f.reader() is False
    f.control.selection = "q" * 509 + line_ending + "X"
    with pytest.raises(AssertionError, match="text-reporting limit"):
        f.reader()
    f.control.selection = "q" * 508 + line_ending + "X"
    assert f.reader() is True


def test_selection_extension_is_finite_and_never_injects_expected_text():
    f = fixture()
    assert f.reader() is False
    for _ in range(64):
        assert f.reader() is False
    before = list(f.simulator.calls)
    with pytest.raises(TimeoutError, match="did not reach the exact source text"):
        f.reader()
    assert f.simulator.calls == before
    assert f.control.selection == "" and not f.reader.reported
    assert not any(key == 5 for _direction, key in f.simulator.calls)


def test_reported_selection_does_not_repeat_the_nvda_gesture():
    f = fixture()
    assert f.reader() is False
    f.control.selection = probe.QUOTE
    assert f.reader() is True
    before = list(f.simulator.calls)
    assert f.reader() is True
    assert f.simulator.calls == before
