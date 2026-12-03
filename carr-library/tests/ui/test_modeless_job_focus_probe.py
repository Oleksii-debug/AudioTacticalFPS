"""Headless scheduling contracts for the actual native focus probe.

These exercise the probe's original nested callbacks without wx or a model.
Actual window focus and full installed f317 execution are separate required gates.
"""
import ast
from pathlib import Path
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def callbacks():
    path = Path(__file__).resolve().parents[2] / "scripts/windows_modeless_job_focus_smoke.py"
    parsed = ast.parse(path.read_text(encoding="utf-8"))
    names = {"fail", "tick"}
    nodes = [node for node in ast.walk(parsed) if isinstance(node, ast.FunctionDef) and node.name in names]
    assert len(nodes) == len(names)
    state = {"panel": None, "finished": False, "failed": False,
             "closing": False, "pending": None, "deadline": None}
    report = {"errors": [], "observations": []}
    closed, persisted, snapshot = Mock(), Mock(), Mock()
    release = threading.Event()
    scheduled = []
    env = dict(state=state, report=report, release=release, persist=persisted,
               snapshot=snapshot, close_owned=closed, timers=[],
               time=SimpleNamespace(monotonic=lambda: 100), global_deadline=90,
               traceback=__import__("traceback"),
               gui=SimpleNamespace(IsMainLoopRunning=lambda: True),
               wx=SimpleNamespace(CallLater=lambda delay, callback:
                   scheduled.append((delay, callback)) or Mock()))
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), env)
    return env, closed, persisted, snapshot, scheduled


def test_first_deadline_failure_is_retained_then_next_turn_performs_owned_cleanup(callbacks):
    env, closed, _, snapshot, scheduled = callbacks
    env["tick"]()
    assert env["state"]["failed"] and env["release"].is_set()
    assert len(env["report"]["errors"]) == 1
    assert "exceeded 90 seconds" in env["report"]["errors"][0]
    original = env["report"]["errors"][0]
    closed.assert_not_called()
    env["tick"]()
    closed.assert_called_once_with()
    assert env["report"]["errors"] == [original]
    snapshot.assert_called_once_with("before-failure-cleanup")
    assert [delay for delay, _ in scheduled] == [25, 25]


def test_completed_sequence_closes_owned_windows_even_at_the_existing_deadline(callbacks):
    env, closed, _, snapshot, _ = callbacks
    env["state"]["finished"] = True
    env["tick"]()
    closed.assert_called_once_with()
    assert not env["state"]["failed"] and env["report"]["errors"] == []
    snapshot.assert_not_called()


def test_repeated_cleanup_errors_are_bounded_without_replacing_the_first_failure(callbacks):
    env, _, _, snapshot, _ = callbacks
    original = "The actual observed focus failure — Ω"
    env["fail"](original)
    for _ in range(20):
        env["fail"]("same cleanup failure")
    for index in range(20):
        env["fail"]("different cleanup failure " + str(index) + "x" * 5000)
    errors = env["report"]["errors"]
    assert errors[0] == original and len(errors) == 4
    assert errors.count("same cleanup failure") == 1
    assert all(len(error) <= 2048 for error in errors[1:])
    assert env["release"].is_set()
    snapshot.assert_called_once_with("before-failure-cleanup")


def test_failed_readonly_observation_cannot_hide_the_actual_first_error(callbacks):
    env, _, _, snapshot, _ = callbacks
    snapshot.side_effect = OSError("Synthetic destroyed native window")
    env["fail"]("Original native sequence failure")
    assert env["report"]["errors"] == ["Original native sequence failure"]
    assert env["report"]["observation_error"] == "OSError"
    assert env["state"]["failed"] and env["release"].is_set()


@pytest.fixture
def owner_callbacks():
    """Run the real nested owner/close logic with only native window boundaries replaced."""
    import os
    path = Path(__file__).resolve().parents[2] / "scripts/windows_modeless_job_focus_smoke.py"
    parsed = ast.parse(path.read_text(encoding="utf-8"))
    names = {"find_translation", "translation_ready", "open_translation", "translation_cycle",
             "close_owned", "wait", "check", "fail"}
    nodes = [node for node in ast.walk(parsed) if isinstance(node, ast.FunctionDef) and node.name in names]
    assert len(nodes) == len(names)
    observed = {"foreground": 100, "focus": 100, "alive": set(), "pid": {}, "owner": {}}

    class Window:
        def __init__(self, handle, parent=None, title="Other window", name="Other window"):
            self.handle, self.parent, self.title, self.name = handle, parent, title, name
            self.shown = self.enabled = self.modal = self.visible = True
            self.deleting = False
            self.working = False
            self.Close = Mock()
            self.SetFocus = Mock(side_effect=lambda: observed.update(focus=self.handle))
            observed["alive"].add(handle)
            observed["pid"][handle] = os.getpid()
            observed["owner"][handle] = parent.handle if parent else 0
        def GetHandle(self): return self.handle
        def GetParent(self): return self.parent
        def GetTitle(self): return self.title
        def GetName(self): return self.name
        def IsShown(self): return self.shown
        def IsEnabled(self): return self.enabled
        def IsModal(self): return self.modal
        def IsBeingDeleted(self): return self.deleting
        def IsActive(self): return observed["foreground"] == self.handle

    frame, panel = Window(100), Window(200)
    panel.parent = frame
    windows = [frame, panel]
    queued = []
    state = {"panel": panel, "finished": False, "failed": False, "closing": False,
             "pending": None, "deadline": None, "translation": None,
             "translation_handle": None, "translation_pending": False,
             "translation_open": False, "translation_returned": True,
             "translation_close_requested": False, "translation_old_handles": {100, 200}}
    report = {"errors": [], "observations": [], "checks": [], "translation_owner_cycles": []}
    def require_foreground(handle):
        if observed["foreground"] != handle or observed["pid"][handle] != os.getpid():
            raise AssertionError("The expected native foreground changed.")
    native = SimpleNamespace(
        user=SimpleNamespace(
            GetForegroundWindow=lambda: observed["foreground"],
            GetWindow=lambda handle, kind: observed["owner"][handle],
            IsWindow=lambda handle: handle in observed["alive"],
            IsWindowVisible=lambda handle: next(w for w in windows if w.handle == handle).visible,
            IsWindowEnabled=lambda handle: next(w for w in windows if w.handle == handle).enabled,
            GetAncestor=lambda handle, kind: observed["owner"][handle]),
        process_id=lambda handle: observed["pid"][handle], focus=lambda: observed["focus"],
        require_foreground=require_foreground)
    simulator = SimpleNamespace(KeyDown=Mock(return_value=True), KeyUp=Mock(return_value=True))
    wx = SimpleNamespace(Dialog=Window, GetTopLevelWindows=lambda: list(windows),
        CallAfter=lambda callback, *args: queued.append((callback, args)),
        Window=SimpleNamespace(FindWindowById=lambda identifier, dialog: dialog.close_button),
        ID_CLOSE=5100, WXK_SPACE=32)
    env = dict(state=state, report=report, native=native, wx=wx, simulator=simulator,
        frame=frame, frame_handle=frame.handle, os=os, traceback=__import__("traceback"),
        translation_title="Exact translation", translation_name="Exact workspace",
        translator=lambda value: value, accessible_caption=lambda value: value.replace("&", ""),
        show_translation=Mock(), persist=Mock(), snapshot=Mock(),
        release=threading.Event(), gui=SimpleNamespace(ExitMainLoop=Mock()))
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), env)

    def new_dialog(owner, handle=300):
        dialog = Window(handle, owner, "Exact translation", "Exact workspace")
        dialog.close_button = Window(handle + 1, dialog, name="Close")
        windows.append(dialog)
        return dialog
    return SimpleNamespace(env=env, frame=frame, panel=panel, windows=windows,
        observed=observed, queued=queued, new_dialog=new_dialog)


@pytest.mark.parametrize("mode", ["default_frame", "planner_dialog"])
def test_actual_queued_opener_keeps_business_frame_and_only_selects_native_parent(owner_callbacks, mode):
    value = owner_callbacks
    env = value.env
    owner = value.frame if mode == "default_frame" else value.panel
    env["state"]["translation_pending"] = True
    env["show_translation"].side_effect = lambda *args, **kwargs: (
        env["state"]["translation_open"] or pytest.fail("Actual call is not retained"))
    env["open_translation"](mode, owner)
    if mode == "default_frame":
        env["show_translation"].assert_called_once_with(value.frame)
    else:
        env["show_translation"].assert_called_once_with(value.frame, dialog_parent=value.panel)
    assert env["state"]["translation_returned"] and not env["state"]["translation_open"]
    assert not env["state"]["translation_pending"] and env["report"]["errors"] == []


@pytest.mark.parametrize("settled", ["failed", "finished"])
def test_late_queued_translation_cannot_open_after_failure_or_completion(owner_callbacks, settled):
    env = owner_callbacks.env
    env["state"].update(translation_pending=True, **{settled: True})
    env["open_translation"]("planner_dialog", owner_callbacks.panel)
    env["show_translation"].assert_not_called()
    assert not env["state"]["translation_pending"] and not env["state"]["translation_open"]


def test_actual_modal_exception_retains_original_error_and_releases_the_call_boundary(owner_callbacks):
    env = owner_callbacks.env
    env["show_translation"].side_effect = RuntimeError("Original modal construction failure")
    env["open_translation"]("default_frame", owner_callbacks.frame)
    assert env["state"]["failed"] and env["state"]["translation_returned"]
    assert not env["state"]["translation_open"]
    assert len(env["report"]["errors"]) == 1
    assert "Original modal construction failure" in env["report"]["errors"][0]


@pytest.mark.parametrize("change", ["old", "title", "name", "hidden", "disabled",
                                    "not-modal", "not-visible", "not-foreground"])
def test_native_modal_readiness_refuses_incomplete_or_unrelated_windows(owner_callbacks, change):
    value = owner_callbacks
    dialog = value.new_dialog(value.frame)
    value.observed["foreground"] = dialog.handle
    if change == "old":
        value.env["state"]["translation_old_handles"].add(dialog.handle)
    elif change in ("title", "name"):
        setattr(dialog, change, "Unrelated")
    elif change == "hidden":
        dialog.shown = False
    elif change == "disabled":
        dialog.enabled = False
    elif change == "not-modal":
        dialog.modal = False
    elif change == "not-visible":
        dialog.visible = False
    else:
        value.observed["foreground"] = value.frame.handle
    assert value.env["translation_ready"]() is False
    value.env["simulator"].KeyDown.assert_not_called()


def test_native_modal_readiness_refuses_foreign_pid_before_input(owner_callbacks):
    value = owner_callbacks
    dialog = value.new_dialog(value.frame)
    value.observed["pid"][dialog.handle] += 1
    with pytest.raises(AssertionError, match="foreign native PID"):
        value.env["translation_ready"]()
    value.env["simulator"].KeyDown.assert_not_called()


def test_new_native_translation_dialog_must_be_unambiguous(owner_callbacks):
    value = owner_callbacks
    value.new_dialog(value.frame)
    value.new_dialog(value.frame, 400)
    with pytest.raises(AssertionError, match="ambiguous"):
        value.env["find_translation"]()


def start_owner_cycle(value, mode):
    owner = value.frame if mode == "default_frame" else value.panel
    value.observed["foreground"] = owner.handle
    driver = value.env["translation_cycle"](mode, owner)
    assert next(driver)[0]()
    ready = next(driver)
    assert len(value.queued) == 1
    dialog = value.new_dialog(owner)
    value.env["state"].update(translation_pending=False, translation_open=True)
    value.observed["foreground"] = dialog.handle
    assert ready[0]()
    return driver, dialog, owner


@pytest.mark.parametrize("changed", ["wx-parent", "native-owner"])
def test_actual_cycle_refuses_the_wrong_modal_owner_before_any_close_key(owner_callbacks, changed):
    value = owner_callbacks
    driver, dialog, _ = start_owner_cycle(value, "planner_dialog")
    if changed == "wx-parent":
        dialog.parent = value.frame
    else:
        value.observed["owner"][dialog.handle] = value.frame.handle
    with pytest.raises(AssertionError, match="exact wx and native modal owner"):
        next(driver)
    value.env["simulator"].KeyDown.assert_not_called()
    dialog.close_button.SetFocus.assert_not_called()


def test_actual_cycle_refuses_a_foreign_close_target_before_focus_or_input(owner_callbacks):
    value = owner_callbacks
    driver, dialog, _ = start_owner_cycle(value, "planner_dialog")
    value.observed["pid"][dialog.close_button.handle] += 1
    with pytest.raises(AssertionError, match="Close key target escaped"):
        next(driver)
    value.env["simulator"].KeyDown.assert_not_called()
    dialog.close_button.SetFocus.assert_not_called()


@pytest.mark.parametrize("mode", ["default_frame", "planner_dialog"])
def test_actual_cycle_requires_modal_return_destroy_then_foreground_without_repair(owner_callbacks, mode):
    value = owner_callbacks
    driver, dialog, owner = start_owner_cycle(value, mode)
    assert next(driver)[0]()  # Exact Close control is focused for a genuine key.
    pending = next(driver)
    value.env["simulator"].KeyDown.assert_called_once_with(32)
    value.env["simulator"].KeyUp.assert_called_once_with(32)
    assert pending[0]() is False
    value.env["state"].update(translation_open=False, translation_returned=True)
    assert pending[0]() is False  # A returned caller cannot substitute for destruction.
    value.observed["alive"].remove(dialog.handle)
    assert pending[0]()
    pending = next(driver)
    assert pending[0]() is False  # Destruction cannot substitute for real owner activation.
    row = value.env["report"]["translation_owner_cycles"][0]
    assert row["status"] == "FAIL"
    value.observed["foreground"] = owner.handle
    assert pending[0]()
    with pytest.raises(StopIteration):
        next(driver)
    assert row["status"] == "PASS" and row["modal_returned"] and row["dialog_destroyed"]
    assert row["foreground_after"] == row["expected_owner_hwnd"] == owner.handle
    value.frame.SetFocus.assert_not_called()
    value.panel.SetFocus.assert_not_called()
    dialog.close_button.SetFocus.assert_called_once_with()


def test_failure_cleanup_closes_translation_then_waits_for_return_and_destroy_before_owners(owner_callbacks):
    value = owner_callbacks
    dialog = value.new_dialog(value.panel)
    env = value.env
    env["state"].update(failed=True, translation=dialog, translation_handle=dialog.handle,
                        translation_open=True, translation_returned=False)
    env["close_owned"]()
    dialog.Close.assert_called_once_with()
    value.panel.Close.assert_not_called()
    value.frame.Close.assert_not_called()
    env["close_owned"]()
    dialog.Close.assert_called_once_with()
    env["state"].update(translation_open=False, translation_returned=True)
    env["close_owned"]()
    value.panel.Close.assert_not_called()
    value.observed["alive"].remove(dialog.handle)
    env["close_owned"]()
    value.panel.Close.assert_called_once_with()
    value.frame.Close.assert_not_called()
    value.panel.deleting = True
    env["close_owned"]()
    value.frame.Close.assert_called_once_with()
    value.observed["alive"].remove(value.frame.handle)
    env["close_owned"]()
    assert env["report"]["owned_cleanup"] == "PASS"
    env["gui"].ExitMainLoop.assert_called_once_with()


def test_failed_queued_opener_must_settle_before_owner_cleanup(owner_callbacks):
    value = owner_callbacks
    env = value.env
    env["state"].update(failed=True, translation_pending=True)
    env["close_owned"]()
    value.panel.Close.assert_not_called()
    value.frame.Close.assert_not_called()
    env["open_translation"]("planner_dialog", value.panel)
    env["show_translation"].assert_not_called()
    env["close_owned"]()
    value.panel.Close.assert_called_once_with()


def test_foreground_failure_after_key_down_releases_space_and_preserves_the_first_error(owner_callbacks):
    value = owner_callbacks
    driver, dialog, _ = start_owner_cycle(value, "planner_dialog")
    assert next(driver)[0]()
    def move_foreground(key):
        value.observed["foreground"] = 999
        return True
    value.env["simulator"].KeyDown.side_effect = move_foreground
    value.env["simulator"].KeyUp.return_value = False
    with pytest.raises(AssertionError, match="expected native foreground changed") as caught:
        next(driver)
    value.env["simulator"].KeyDown.assert_called_once_with(32)
    value.env["simulator"].KeyUp.assert_called_once_with(32)
    assert any("Owned Space release failed" in note for note in caught.value.__notes__)
    assert value.env["report"]["translation_owner_cycles"][0]["status"] == "FAIL"
    value.frame.SetFocus.assert_not_called()
    value.panel.SetFocus.assert_not_called()
