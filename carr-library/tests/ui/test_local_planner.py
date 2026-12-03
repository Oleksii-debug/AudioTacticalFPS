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


def _native_window(tmp_path, monkeypatch, language):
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
        def GetParent(self): return self.parent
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
    return SimpleNamespace(window=window, frame=frame, wx=wx, created=created,
                           deferred=deferred, TextCtrl=TextCtrl, StaticText=StaticText)


@pytest.mark.parametrize("language", ["en", "uk"])
def test_native_fields_have_preceding_visible_labels_and_explicit_names(tmp_path, monkeypatch, language):
    native = _native_window(tmp_path, monkeypatch, language)
    window, frame, created = native.window, native.frame, native.created
    TextCtrl, StaticText = native.TextCtrl, native.StaticText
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
        assert not window.buttons["translation"].enabled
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


@pytest.mark.parametrize("language", ["en", "uk"])
@pytest.mark.parametrize("failure", ["dispatch", "presentation"])
def test_native_progress_failure_cannot_replace_the_verified_worker_result(tmp_path, monkeypatch, language, failure):
    from carr_library.progress import ProgressHub, finish_result
    native = _native_window(tmp_path, monkeypatch, language)
    window, wx = native.window, native.wx
    wx.YES, wx.NO, wx.YES_NO, wx.NO_DEFAULT, wx.ICON_QUESTION = 1, 0, 2, 4, 8
    wx.DD_DEFAULT_STYLE, wx.DD_DIR_MUST_EXIST = 8, 16
    wx.MessageBox = lambda *args, **kwargs: wx.YES
    wx.DirDialog = lambda *args, **kwargs: SimpleNamespace(
        ShowModal=lambda: wx.ID_OK, GetPath=lambda: str(tmp_path), Destroy=lambda: None)
    monkeypatch.setattr(ui.runtime, "QUALIFIED_MANIFESTS", frozenset(("a" * 64,)))
    original_report = window.report
    def unavailable(*args, **kwargs):
        raise RuntimeError("synthetic native observer failure")
    if failure == "dispatch":
        wx.CallAfter = unavailable
    else:
        wx.CallAfter = lambda callback, *args: callback(*args)
        window.report = unavailable
    committed = []
    def prepare(destination, **kwargs):
        kwargs["progress"]({"phase": "download", "filename": "original.gguf",
            "received_bytes": 3, "total_bytes": 10})
        kwargs["on_status"]("setup_started")
        committed.append(destination)  # already-verified worker outcome, not a real model build
        return {"root": str(destination), "status": "VERIFIED", "outcome": "PREPARED"}
    monkeypatch.setattr(ui.runtime, "prepare_companion", prepare)
    native.frame.run_job.return_value = Future()
    try:
        window.prepare()
        assert committed == []  # setup remains on the frame's worker
        _title, work = native.frame.run_job.call_args.args
        parent = ProgressHub().start("Preparing the local planner")
        with parent.bind():
            result = work()
        assert len(committed) == 1 and result["root"] == str(committed[0])
        assert result["status"] == "VERIFIED" and result["outcome"] == "PREPARED"
        assert result["progress_observation"] == "UNAVAILABLE"
        assert finish_result(parent, result).state == "complete"
        window.report = original_report
        native.frame.run_job.call_args.kwargs["done"](result)
        fallback = ui.UK["Progress reporting is unavailable."] if language == "uk" else "Progress reporting is unavailable."
        assert str(committed[0]) in window.status.value and fallback in window.status.value
        assert not window.session.busy
    finally:
        window.report = original_report
        window.session.active = None
        window.close()


@pytest.mark.parametrize("change", ["settled", "new-operation", "closing"])
def test_queued_native_progress_cannot_overwrite_a_settled_or_different_operation(tmp_path, monkeypatch, change):
    native = _native_window(tmp_path, monkeypatch, "en")
    window = native.window
    try:
        window.session.active = object()
        window.report("retained final result")
        window.setup_status("setup_started")
        window.progress({"phase": "verified", "filename": "original.gguf"})
        if change == "settled":
            window.session.active = None
        elif change == "new-operation":
            window.session.active = object()
        else:
            window.session.closing = True
        while native.deferred:
            callback, args = native.deferred.pop(0)
            callback(*args)
        assert window.status.value == "retained final result"
    finally:
        window.session.active = None
        window.close()


def test_selected_result_remains_visible_when_the_optional_refresh_observer_fails(tmp_path, monkeypatch):
    native = _native_window(tmp_path, monkeypatch, "en")
    window = native.window
    try:
        window.refresh = Mock(side_effect=RuntimeError("native folder display unavailable"))
        window.selected({"root": "/qualified/planner", "status": "VERIFIED", "outcome": "PREPARED"})
        assert "/qualified/planner" in window.status.value
        assert "Progress reporting is unavailable." in window.status.value
    finally:
        window.close()


@pytest.mark.parametrize("language", ["en", "uk"])
def test_translation_handoff_waits_for_frame_settlement_and_keeps_existing_owner(
        tmp_path, monkeypatch, language):
    from carr_library.ui import translation_dialog
    native = _native_window(tmp_path, monkeypatch, language)
    window, frame, jobs = native.window, native.frame, Jobs()
    controller = object()
    owner = SimpleNamespace(process=controller)
    owner.running = lambda: owner.process is not None
    owner.translation_profile = Mock(return_value=SimpleNamespace(id="owned-translation"))
    owner.stop = Mock(side_effect=lambda **kwargs: setattr(owner, "process", None))
    window.session.owner = owner
    def submit(title, operation, done, failed):
        frame.working = True
        def complete(result):
            frame.working = False
            done(result)
        def failure(error):
            frame.working = False
            failed(error)
        return jobs.submit(title, operation, complete, failure)
    frame.run_job.side_effect = submit
    opened = []
    def modal(selected_frame, *, initial_profile_id, dialog_parent):
        assert selected_frame is frame and not frame.working and not window.session.busy
        assert dialog_parent is window and window.GetParent() is frame
        assert window.session.owner is owner and owner.process is controller
        opened.append(initial_profile_id)
        # Returning from this unrelated modal has no planner stop authority.
    monkeypatch.setattr(translation_dialog, "show_translation", modal)
    try:
        window.controls()
        assert window.buttons["translation"].enabled
        expected = ui.UK["Translate with this model..."] if language == "uk" else "Translate with this model..."
        assert window.buttons["translation"].name == expected
        window.translation()
        assert frame.working and window.session.busy and not opened
        owner.translation_profile.assert_not_called()
        result = jobs.operations[0]()
        assert result == {"status": "VERIFIED", "outcome": "PROFILE_READY",
                          "profile_id": "owned-translation"}
        jobs.futures[0].set_result(result)
        jobs.pump()
        assert opened == ["owned-translation"] and not window.session.busy and not frame.working
        owner.translation_profile.assert_called_once()
        owner.stop.assert_not_called()
        assert window.session.owner is owner and owner.process is controller
        assert not (tmp_path / "api-operations.sqlite").exists()
        window.stop()
        jobs.futures[1].set_result(jobs.operations[1]())
        jobs.pump()
        owner.stop.assert_called_once_with(force=False)
        assert window.session.owner is None
    finally:
        window.session.owner = None
        window.session.active = None
        window.close()


@pytest.mark.parametrize("blocked", ["another-job", "closing", "not-running", "no-owner"])
def test_translation_action_cannot_bypass_the_current_owner_or_frame_guard(tmp_path, monkeypatch, blocked):
    native = _native_window(tmp_path, monkeypatch, "en")
    window, frame = native.window, native.frame
    owner = SimpleNamespace(process=object(), running=lambda: blocked != "not-running",
                            translation_profile=Mock())
    if blocked != "no-owner":
        window.session.owner = owner
    frame.working = blocked == "another-job"
    window.session.closing = blocked == "closing"
    try:
        window.controls()
        assert not window.buttons["translation"].enabled
        window.translation()
        frame.run_job.assert_not_called()
        owner.translation_profile.assert_not_called()
    finally:
        frame.working = False
        window.session.closing = False
        window.session.owner = None
        window.close()


def test_cancelled_translation_handoff_does_not_close_or_stop_the_existing_owner(tmp_path, monkeypatch):
    from carr_library.ui import translation_dialog
    native = _native_window(tmp_path, monkeypatch, "en")
    window, frame, jobs = native.window, native.frame, Jobs()
    owner = SimpleNamespace(process=object(), running=lambda: True, stop=Mock(),
        translation_profile=Mock(side_effect=InterruptedError("cancelled handoff")))
    window.session.owner = owner
    def submit(title, operation, done, failed):
        frame.working = True
        def complete(result):
            frame.working = False
            done(result)
        def failure(error):
            frame.working = False
            failed(error)
        return jobs.submit(title, operation, complete, failure)
    frame.run_job.side_effect = submit
    opened = Mock()
    monkeypatch.setattr(translation_dialog, "show_translation", opened)
    try:
        window.translation()
        with pytest.raises(InterruptedError) as error:
            jobs.operations[0]()
        jobs.futures[0].set_exception(error.value)
        jobs.pump()
        assert not window.session.busy and not frame.working
        assert not window.session.closing and window.session.owner is owner
        assert owner.process is not None
        owner.stop.assert_not_called()
        opened.assert_not_called()
    finally:
        window.session.owner = None
        window.session.active = None
        window.close()


@pytest.mark.parametrize("cancel_source", ["panel", "frame"])
def test_cancel_after_profile_work_prevents_late_modal_and_keeps_same_owner(
        tmp_path, monkeypatch, cancel_source):
    from carr_library.ui import translation_dialog
    native = _native_window(tmp_path, monkeypatch, "en")
    window, frame, jobs = native.window, native.frame, Jobs()
    pin = "a" * 64
    monkeypatch.setattr(ui.runtime, "QUALIFIED_MANIFESTS", frozenset((pin,)))
    ready = {"status": "READY", "origin": ui.runtime.ORIGIN, "model_id": ui.runtime.MODEL,
             "manifest_sha256": pin}
    process = object()
    owner = SimpleNamespace(process=process, running=lambda: True, stop=Mock(),
        translation_profile=lambda store, **kwargs: ui.runtime.ensure_translation_profile(store, ready))
    window.session.owner = owner
    def submit(title, operation, done, failed):
        frame.working = True
        def complete(result):
            frame.working = False
            done(result)
        def failure(error):
            frame.working = False
            failed(error)
        return jobs.submit(title, operation, complete, failure)
    frame.run_job.side_effect = submit
    opened = Mock()
    monkeypatch.setattr(translation_dialog, "show_translation", opened)
    try:
        window.translation()
        result = jobs.operations[0]()  # real inert profile publication has completed
        profile, = ui.ProfileStore(tmp_path / "api-connections.json").profiles()
        assert profile.id == result["profile_id"] and profile.local
        assert profile.provider == "qwen-local-translation"
        if cancel_source == "panel":
            window.cancel()
        else:
            frame.cancel_event.set()
        jobs.futures[0].set_result(result)
        jobs.pump()
        assert not frame.working and not window.session.busy
        assert window.session.owner is owner and owner.process is process
        assert ui.ProfileStore(tmp_path / "api-connections.json").profiles() == (profile,)
        assert not (tmp_path / "api-operations.sqlite").exists()
        assert "cancelled" in window.status.value.lower()
        owner.stop.assert_not_called()
        opened.assert_not_called()
    finally:
        window.session.owner = None
        window.session.active = None
        window.close()
