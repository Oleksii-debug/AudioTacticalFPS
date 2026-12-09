"""Portable admission for real-keyboard NVDA selection, not speech simulation."""
import ast
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


_SPEC = importlib.util.spec_from_file_location(
    "research_nvda_keyboard_probe", Path(__file__).resolve().parents[1] / "nvda/native_nvda_research_smoke.py")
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



def chord(f, edges):
    for edge in edges:
        before = len(f.simulator.calls)
        assert f.reader() is False
        assert f.simulator.calls[before:] == [edge]


def start(f):
    chord(f, [("down", 1), ("down", 2), ("up", 2), ("up", 1)])


def report_selection(f):
    chord(f, [("down", 5), ("down", 3), ("down", 4),
              ("up", 4), ("up", 3), ("up", 5)])
    assert not f.reader.reported
    assert f.reader() is True
    assert not f.reader.held and not f.reader.pending


def nested_function(name, namespace):
    tree = ast.parse(Path(probe.__file__).read_text(encoding="utf-8"))
    node, = [n for n in ast.walk(tree)
             if isinstance(n, ast.FunctionDef) and n.name == name]
    module = ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[]))
    exec(compile(module, probe.__file__, "exec"), namespace)
    return namespace[name]


@pytest.mark.parametrize("target", [probe.QUOTE, probe.RAW_SOURCE])
def test_each_tick_yields_before_observing_native_selection_and_reports_exact_text(target):
    f = fixture(target)
    start(f)
    assert f.control.reads == 0
    chord(f, [("down", 3), ("down", 4), ("up", 4), ("up", 3)])
    assert f.control.reads == 1 and f.reader.extensions == 1
    # Native state is supplied after an event-loop turn; no speech is fabricated.
    f.control.selection = "Source: " + target + "\r\nCitation."
    report_selection(f)
    assert f.reader.selection == f.control.selection
    assert len(f.actions) == len(f.simulator.calls)
    assert len({row["tick"] for row in f.actions}) == len(f.actions)
    assert all(row["wx_accepted"] is True and row["hwnd"] == 0x100000001
               and row["cleanup"] is False for row in f.actions)


def test_modifier_release_cannot_share_navigation_reinjection_turn():
    f = fixture()
    turn = [0]
    held_control = [False]
    navigation_turn = [-1]
    ignored_releases = []
    down, up = f.simulator.KeyDown, f.simulator.KeyUp

    def inject_down(key):
        if key == 1:
            held_control[0] = True
        if key == 2:
            navigation_turn[0] = turn[0]
        return down(key)

    def inject_up(key):
        if key == 1:
            if navigation_turn[0] == turn[0]:
                # Models the actual pinned ignoreInjection early-return window.
                ignored_releases.append(key)
            else:
                held_control[0] = False
        return up(key)

    f.simulator.KeyDown, f.simulator.KeyUp = inject_down, inject_up
    for number in range(4):
        turn[0] = number
        assert f.reader() is False
    assert not held_control[0] and not ignored_releases
    assert f.simulator.calls == [("down", 1), ("down", 2), ("up", 2), ("up", 1)]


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
    assert f.reader() is False
    with pytest.raises(RuntimeError, match="foreground owner"):
        f.reader()
    assert f.simulator.calls == [("down", 1), ("up", 1)]
    assert f.actions[-1]["cleanup"] is True


@pytest.mark.parametrize("key", [5, 3, 4])
@pytest.mark.parametrize("failure", ["false", "raise"])
def test_report_gesture_keydown_failure_releases_insert_and_all_attempted_keys(key, failure):
    f = fixture()
    start(f)
    f.control.selection = probe.QUOTE
    f.simulator.calls.clear()
    f.actions.clear()
    f.simulator.down_fault = key, failure
    with pytest.raises(OSError if failure == "raise" else RuntimeError):
        for _ in range(3):
            f.reader()
    attempted = [5, 3, 4][: [5, 3, 4].index(key) + 1]
    assert f.simulator.calls == (
        [("down", value) for value in attempted] + [("up", value) for value in reversed(attempted)])
    assert f.reader.reported is False and not f.reader.held
    failed_row = next(row for row in f.actions if row["event"] == "key_down" and row["key"] == key)
    assert failed_row.get("error") == "OSError" if failure == "raise" else failed_row["wx_accepted"] is False


@pytest.mark.parametrize("key", [4, 3, 5])
@pytest.mark.parametrize("failure", ["false", "raise"])
def test_release_failure_still_releases_every_other_owned_key_and_fails(key, failure):
    f = fixture()
    start(f)
    f.control.selection = probe.QUOTE
    chord(f, [("down", 5), ("down", 3), ("down", 4)])
    f.simulator.calls.clear()
    f.simulator.up_fault = key, failure
    with pytest.raises(OSError if failure == "raise" else RuntimeError):
        for _ in range(3):
            f.reader()
    failed_index = [4, 3, 5].index(key)
    expected = ([("up", value) for value in [4, 3, 5][:failed_index + 1]]
                + [("up", value) for value in [4, 3, 5][failed_index:]])
    assert f.simulator.calls == expected
    assert not f.reader.reported and not f.reader.held and not f.reader.pending


def test_input_error_is_preserved_when_cleanup_also_fails():
    f = fixture()
    start(f)
    f.control.selection = probe.QUOTE
    f.simulator.down_fault = 4, "raise"
    f.simulator.up_fault = 4, "raise"
    with pytest.raises(OSError, match="key-down failed"):
        for _ in range(3):
            f.reader()
    assert f.simulator.calls[-3:] == [("up", 4), ("up", 3), ("up", 5)]


@pytest.mark.parametrize("length", [635, 655])
def test_original_full_selection_sizes_never_report_quote_success(length):
    f = fixture()
    start(f)
    f.control.selection = probe.QUOTE + "x" * (length - len(probe.QUOTE))
    before = list(f.simulator.calls)
    with pytest.raises(AssertionError, match="text-reporting limit"):
        f.reader()
    assert f.simulator.calls == before and not f.reader.reported


@pytest.mark.parametrize("line_ending", ["\n", "\r\n"])
def test_crlf_expansion_must_remain_strictly_below_pinned_512_limit(line_ending):
    f = fixture("X")
    start(f)
    f.control.selection = "q" * 509 + line_ending + "X"
    with pytest.raises(AssertionError, match="text-reporting limit"):
        f.reader()
    g = fixture("X")
    start(g)
    g.control.selection = "q" * 508 + line_ending + "X"
    report_selection(g)


def test_selection_extension_is_finite_and_never_injects_expected_text():
    f = fixture()
    start(f)
    for _ in range(64):
        chord(f, [("down", 3), ("down", 4), ("up", 4), ("up", 3)])
    before = list(f.simulator.calls)
    with pytest.raises(TimeoutError, match="did not reach the exact source text"):
        f.reader()
    assert f.simulator.calls == before
    assert f.control.selection == "" and not f.reader.reported
    assert not any(key == 5 for _direction, key in f.simulator.calls)


def test_reported_selection_does_not_repeat_the_nvda_gesture():
    f = fixture()
    start(f)
    f.control.selection = probe.QUOTE
    report_selection(f)
    before = list(f.simulator.calls)
    assert f.reader() is True
    assert f.simulator.calls == before


def test_changed_selection_after_report_gesture_is_not_accepted():
    f = fixture()
    start(f)
    f.control.selection = probe.QUOTE
    chord(f, [("down", 5), ("down", 3), ("down", 4),
              ("up", 4), ("up", 3), ("up", 5)])
    f.control.selection = "different source"
    with pytest.raises(AssertionError, match="changed during its report gesture"):
        f.reader()
    assert not f.reader.reported and not f.reader.held


@pytest.mark.parametrize("held_count", [1, 2, 3])
def test_abort_releases_only_attempted_keys_and_cannot_resume_input(held_count):
    f = fixture()
    start(f)
    f.control.selection = probe.QUOTE
    for _ in range(held_count):
        assert f.reader() is False
    f.simulator.calls.clear()
    f.reader.close()
    assert f.simulator.calls == [("up", key) for key in reversed([5, 3, 4][:held_count])]
    before = list(f.simulator.calls)
    with pytest.raises(RuntimeError, match="already been closed"):
        f.reader()
    assert f.simulator.calls == before


@pytest.mark.parametrize("reason", ["local 12 second timeout", "global 180 second abort"])
def test_real_fail_callback_releases_pending_keys_and_preserves_primary_reason(reason):
    f = fixture()
    assert f.reader() is False
    failures, exits = [], []
    namespace = {
        "failures": failures, "state": {"native_reader": f.reader},
        "wx": SimpleNamespace(GetTopLevelWindows=lambda: []),
        "gui": SimpleNamespace(ExitMainLoop=lambda: exits.append(True)),
        "traceback": probe.traceback,
    }
    fail = nested_function("fail", namespace)
    fail(reason)
    assert failures == [reason] and exits == [True]
    assert f.simulator.calls == [("down", 1), ("up", 1)]


def test_real_generator_close_releases_pending_keys_and_clears_owner():
    f = fixture()
    state = {}
    namespace = {
        "monotonic": lambda: 0.0,
        "NativeSelectionReader": lambda *args: f.reader,
        "wx": f.wx, "simulator": f.simulator, "foreground": lambda: f.state.foreground,
        "actions": f.actions, "state": state, "report": {},
        "wait": lambda predicate, label: iter([(predicate, label, 12)]),
        "sys": sys,
    }
    read = nested_function("read_selected_text", namespace)
    sequence = read(f.control, probe.QUOTE, "excerpt", [probe.QUOTE], "quotation")
    predicate, _label, timeout = next(sequence)
    assert predicate is f.reader and timeout == 12
    assert predicate() is False
    sequence.close()
    assert state == {}
    assert f.simulator.calls == [("down", 1), ("up", 1)]


def test_real_generator_preserves_primary_failure_when_cleanup_release_fails():
    f = fixture()
    state = {}
    namespace = {
        "monotonic": lambda: 0.0,
        "NativeSelectionReader": lambda *args: f.reader,
        "wx": f.wx, "simulator": f.simulator, "foreground": lambda: f.state.foreground,
        "actions": f.actions, "state": state, "report": {},
        "wait": lambda predicate, label: iter([(predicate, label, 12)]),
        "sys": sys,
    }
    read = nested_function("read_selected_text", namespace)
    sequence = read(f.control, probe.QUOTE, "excerpt", [probe.QUOTE], "quotation")
    predicate, _label, _timeout = next(sequence)
    assert predicate() is False
    f.simulator.up_fault = 1, "raise"
    with pytest.raises(ValueError, match="original predicate failure"):
        sequence.throw(ValueError("original predicate failure"))
    assert state == {} and not f.reader.held
    assert f.actions[-1]["error"] == "OSError"
