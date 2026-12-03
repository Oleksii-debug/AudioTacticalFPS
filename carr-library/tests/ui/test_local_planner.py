"""Real Future settlement and native constructor order for the local planner."""
from concurrent.futures import Future
from pathlib import Path
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui import local_planner as ui


class Jobs:
    def __init__(self):
        self.queued, self.futures, self.operations = [], [], []
        self.callbacks = []
        self.busy = False
        self.valid = True
        self.drop = False

    def dispatch(self, callback, *args):
        self.queued.append((callback, args))

    def submit(self, title, operation, done, failed):
        future = Future()
        self.busy = True
        self.operations.append(operation)
        self.callbacks.append((done, failed))
        self.futures.append(future)
        def frame_finish(completed):
            if self.drop:
                return
            def apply():
                self.busy = False
                try:
                    result = completed.result()
                except Exception as error:
                    failed(error)
                else:
                    done(result)
            self.dispatch(apply)
        future.add_done_callback(frame_finish)
        return future

    def pump(self):
        while self.queued:
            callback, args = self.queued.pop(0)
            callback(*args)


@pytest.fixture
def session():
    jobs, events = Jobs(), []
    value = ui.PlannerPanelSession(submit=jobs.submit, dispatch=jobs.dispatch,
        available=lambda: not jobs.busy, valid=lambda: jobs.valid,
        changed=lambda: events.append("changed"), report=lambda value: events.append(("report", str(value))),
        end=lambda: events.append("closed"))
    return SimpleNamespace(jobs=jobs, events=events, value=value)


def test_dropped_result_before_later_close_cannot_leave_the_panel_busy(session):
    jobs, owner = session.jobs, session.value
    completed = Mock()
    assert owner.begin("Prepare", lambda: "prepared", completed)
    jobs.drop = True
    jobs.futures[0].set_result("not admitted by the changed frame")
    jobs.pump()
    assert not owner.busy
    completed.assert_not_called()
    assert owner.request_close()
    assert owner.closed and session.events[-1] == "closed"


def test_future_cancelled_before_worker_entry_settles_close_without_running_operation(session):
    jobs, owner = session.jobs, session.value
    operation = Mock()
    assert owner.begin("Prepare", operation)
    assert not owner.request_close()
    assert jobs.futures[0].cancel()
    jobs.pump()
    operation.assert_not_called()
    assert owner.closed and not owner.busy


@pytest.mark.parametrize("failed", [False, True])
def test_frame_callback_keeps_first_refusal_and_old_fallback_cannot_clear_new_work(session, failed):
    jobs, owner = session.jobs, session.value
    completed = Mock()
    assert owner.begin("First", Mock(), completed)
    if failed:
        jobs.futures[0].set_exception(RuntimeError("original failure"))
    else:
        jobs.futures[0].set_result("original outcome")
    assert len(jobs.queued) == 2
    callback, args = jobs.queued.pop(0)
    callback(*args)
    if not failed:
        completed.assert_called_once_with("original outcome")
    else:
        completed.assert_not_called()
        assert ("report", "original failure") in session.events
    assert owner.begin("Second", Mock())
    callback, args = jobs.queued.pop(0)
    callback(*args)
    assert owner.busy


def test_start_is_refused_while_another_frame_job_is_running(session):
    session.jobs.busy = True
    operation = Mock()
    assert not session.value.begin("Start", operation)
    assert not session.jobs.futures
    operation.assert_not_called()


def test_close_waits_for_real_cleanup_and_does_not_touch_a_foreign_job(session):
    jobs, panel = session.jobs, session.value
    entered, release = threading.Event(), threading.Event()
    owned = SimpleNamespace(process=object())
    def stop(*, force=False):
        entered.set()
        assert release.wait(3)
        owned.process = None
    owned.stop = stop
    panel.owner = owned
    jobs.busy = True
    assert not panel.request_close()
    assert not entered.is_set()
    jobs.busy = False
    assert not panel.request_close()
    assert entered.wait(1)
    assert not panel.closed and panel.stopping
    release.set()
    panel.stop_thread.join(3)
    assert not panel.stop_thread.is_alive()
    jobs.pump()
    assert panel.closed and panel.owner is None


def test_cleanup_failure_is_not_hidden_by_a_timer_retry_or_early_close(session):
    jobs, panel = session.jobs, session.value
    owned = SimpleNamespace(process=object(), stop=Mock(side_effect=RuntimeError("stop boundary failed")))
    panel.owner = owned
    assert not panel.request_close()
    panel.stop_thread.join(3)
    jobs.pump()
    assert not panel.closed and panel.stop_failure
    for _ in range(3):
        assert not panel.request_close()
    assert owned.stop.call_count == 1
    assert ("report", "stop boundary failed") in session.events
    owned.stop.side_effect = lambda **kwargs: setattr(owned, "process", None)
    assert not panel.request_close(retry=True)
    panel.stop_thread.join(3)
    jobs.pump()
    assert panel.closed and owned.stop.call_count == 2


@pytest.mark.parametrize("language", ["en", "uk"])
def test_native_fields_have_preceding_visible_labels_and_explicit_names(tmp_path, monkeypatch, language):
    import sys
    created, deferred = [], []
    class Control:
        def __init__(self, parent=None, *, label="", **kwargs):
            self.parent, self.label, self.name, self.value = parent, label, "", ""
            self.enabled, self.destroyed = True, False
            created.append(self)
        def Bind(self, *args, **kwargs): pass
        def Unbind(self, *args, **kwargs): return True
        def SetName(self, name): self.name = name
        def ChangeValue(self, value): self.value = value
        def Enable(self, value): self.enabled = value
        def SetSizer(self, value): pass
        def SetEscapeId(self, value): pass
        def Show(self): pass
        def Raise(self): pass
        def Destroy(self): self.destroyed = True
        def IsBeingDeleted(self): return self.destroyed
    class StaticText(Control): pass
    class TextCtrl(Control): pass
    class Dialog(Control): pass
    class Button(Control): pass
    class Sizer:
        def __init__(self, *args): pass
        def Add(self, *args, **kwargs): pass
    class Timer:
        def __init__(self, parent): pass
        def Start(self, interval): pass
        def Stop(self): pass
    wx = SimpleNamespace(Dialog=Dialog, StaticText=StaticText, TextCtrl=TextCtrl, Button=Button,
        BoxSizer=Sizer, WrapSizer=Sizer, Timer=Timer, VERTICAL=1, HORIZONTAL=2, ALL=4, EXPAND=8,
        TE_READONLY=16, TE_MULTILINE=32, DEFAULT_DIALOG_STYLE=64, RESIZE_BORDER=128,
        ID_CLOSE=100, ID_ANY=101, ID_OK=102, EVT_BUTTON=object(), EVT_CLOSE=object(), EVT_TIMER=object(),
        CallAfter=lambda callback, *args: deferred.append((callback, args)))
    monkeypatch.setitem(sys.modules, "wx", wx)
    monkeypatch.setattr(ui, "selected_companion", lambda kind: None)
    frame = SimpleNamespace(library=SimpleNamespace(root=tmp_path), ui_language=language,
        run_job=Mock(), working=False, _closing=False, cancel_event=threading.Event(),
        Bind=Mock(), Unbind=Mock(), Close=Mock())
    window = ui.show_local_planner(frame)
    try:
        fields = [control for control in created if isinstance(control, TextCtrl)]
        assert len(fields) == 2
        labels = [ui.UK.get(label, label) if language == "uk" else label
                  for label in ("Installed local planner", "Planner status")]
        for control, expected in zip(fields, labels):
            previous = created[created.index(control) - 1]
            assert isinstance(previous, StaticText) and previous.label == expected
            assert control.name == expected
        assert not window.buttons["stop"].enabled
        assert not window.buttons["assistant"].enabled
        assert window.buttons["prepare"].enabled
        frame.run_job.assert_not_called()
        assert ui.show_local_planner(frame) is window
    finally:
        window.close()
    assert window.destroyed and frame._local_planner_window is None


def test_api_connections_opens_the_native_planner_after_ending_its_modal():
    import ast
    source = Path(ui.__file__).with_name("api_connections.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    handler = next(node for node in ast.walk(tree)
                   if isinstance(node, ast.FunctionDef) and node.name == "local_planner")
    calls = [node for node in handler.body if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)]
    assert [ast.unparse(node.value.func) for node in calls] == ["self.EndModal", "wx.CallAfter"]
    assert ast.unparse(calls[1].value.args[0]) == "show_local_planner"
