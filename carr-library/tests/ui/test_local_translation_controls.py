"""Exercise real close-state and native-constructor code with explicit GUI doubles."""
from pathlib import Path
from queue import Queue
from threading import Event, get_ident
from types import SimpleNamespace
from unittest.mock import Mock
import ast

import pytest

from carr_library.ui.local_translation import (
    LocalTranslationControls, TranslationCloseGuard, SetupProgressObserver,
)
from carr_library.ui.studio_dialog_language import dialog_translator, accessible_caption
from carr_library.ui.translation_labels import UK


def test_close_waits_for_current_worker_then_for_owned_stop_acknowledgment():
    active, owned = [True], [True]
    entered, release, cancel = Event(), Event(), Event()
    queued, ended, errors, worker_ids = Queue(), [], [], []
    main_thread = get_ident()
    def cleanup():
        worker_ids.append(get_ident())
        entered.set()
        assert release.wait(3)
        owned[0] = False
    guard = TranslationCloseGuard(cancel=cancel, dispatch=lambda fn, *args: queued.put((fn, args)),
        busy=lambda: active[0], has_owner=lambda: owned[0], cleanup=cleanup,
        changed=Mock(), report=errors.append, end=lambda: ended.append("closed"))
    assert guard.request() is False and cancel.is_set()
    assert guard.thread is None and ended == []
    active[0] = False
    guard.settled()
    try:
        assert entered.wait(2)
        assert guard.stopping and ended == []
        assert guard.request() is False  # no second stop worker
    finally:
        release.set()
        guard.thread.join(3)
    assert not guard.thread.is_alive() and worker_ids != [main_thread]
    assert ended == []  # actual GUI acknowledgment is still queued
    callback, args = queued.get(timeout=1)
    callback(*args)
    assert ended == ["closed"] and guard.closed and not errors
    assert guard.request() is True and ended == ["closed"]


def test_failed_cleanup_keeps_window_and_owner_for_explicit_retry():
    owned, entered, ended, errors, queued = [True], [], [], [], Queue()
    def cleanup():
        entered.append("stop")
        if len(entered) == 1:
            raise RuntimeError("synthetic retained cleanup failure")
        owned[0] = False
    guard = TranslationCloseGuard(cancel=Event(), dispatch=lambda fn, *args: queued.put((fn, args)),
        busy=lambda: False, has_owner=lambda: owned[0], cleanup=cleanup,
        changed=Mock(), report=errors.append, end=lambda: ended.append("closed"))
    for attempt in range(2):
        assert guard.request() is False
        guard.thread.join(2)
        assert not guard.thread.is_alive()
        callback, args = queued.get(timeout=1)
        callback(*args)
        if attempt == 0:
            assert owned[0] and not guard.closed and not ended
    assert len(errors) == 1 and str(errors[0]) == "synthetic retained cleanup failure"
    assert ended == ["closed"] and entered == ["stop", "stop"]


def test_cleanup_return_without_owner_acknowledgment_is_not_close_success():
    queued, ended, errors = Queue(), [], []
    guard = TranslationCloseGuard(cancel=Event(), dispatch=lambda fn, *args: queued.put((fn, args)),
        busy=lambda: False, has_owner=lambda: True, cleanup=lambda: None,
        changed=Mock(), report=errors.append, end=lambda: ended.append("closed"))
    guard.request()
    guard.thread.join(2)
    callback, args = queued.get(timeout=1)
    callback(*args)
    assert not guard.closed and not guard.stopping and not ended
    assert len(errors) == 1 and "has not stopped" in str(errors[0])


def test_no_owner_closes_once_without_starting_cleanup():
    ended, cleanup, cancel = [], Mock(), Event()
    guard = TranslationCloseGuard(cancel=cancel, dispatch=Mock(),
        busy=lambda: False, has_owner=lambda: False, cleanup=cleanup,
        changed=Mock(), report=Mock(), end=lambda: ended.append("closed"))
    assert guard.request() and guard.request()
    assert ended == ["closed"] and cancel.is_set() and guard.thread is None
    cleanup.assert_not_called()


@pytest.mark.parametrize("language", ["en", "uk"])
def test_local_package_field_has_a_real_preceding_native_label(language):
    children = []
    class Control:
        def __init__(self, parent, *, label="", value="", **kwargs):
            self.label, self.value, self.name, self.enabled = label, value, "", True
            children.append(self)
        def SetName(self, value): self.name = value
        def Bind(self, *args): pass
        def Enable(self, value): self.enabled = value
        def ChangeValue(self, value): self.value = value
    class Static(Control): pass
    class Sizer:
        def __init__(self, *args): pass
        def Add(self, *args): pass
    wx = SimpleNamespace(TextCtrl=Control, StaticText=Static, Button=Control, WrapSizer=Sizer,
        HORIZONTAL=1, TE_READONLY=2, EXPAND=4, ALL=8, EVT_BUTTON=object())
    frame = SimpleNamespace(ui_language=language)
    # Existing language helper takes explicit current workspace preferences.
    t = (lambda label, **values: (UK.get(label, label) if language == "uk" else label).format(**values))
    source = Path(__file__).resolve().parents[2] / "src/carr_library/ui/translation_dialog.py"
    show = next(node for node in ast.parse(source.read_text(encoding="utf-8")).body
                if isinstance(node, ast.FunctionDef) and node.name == "show_translation")
    field = next(node for node in show.body if isinstance(node, ast.FunctionDef) and node.name == "field")
    layout, dialog = Sizer(), object()
    namespace = {"wx": wx, "t": t, "dialog": dialog, "layout": layout,
                 "accessible_caption": accessible_caption}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[field], type_ignores=[])), str(source), "exec"), namespace)
    controls = LocalTranslationControls(wx, frame, dialog, layout, namespace["field"],
        translate=t, begin=Mock(), busy=lambda: False, closing=lambda: False,
        cancelled=lambda: False, report=Mock(), profile_ready=Mock(), profile_store=Mock())
    assert type(children[0]) is Static and children[1] is controls.folder
    assert children[0].label == controls.folder.name == t("Installed local translation package")
    assert list(controls.buttons) == ["install", "import_package", "choose", "start", "stop"]
    assert [button.name for button in controls.buttons.values()] == [
        t("Install local translator..."), t("Import downloaded translation package..."),
        t("Choose installed local translator..."),
        t("Start local translator"), t("Stop local translator")]
    controls.controls()
    assert all(controls.buttons[name].enabled for name in ("install", "import_package", "choose", "start"))
    assert not controls.buttons["stop"].enabled


def _action_controls(*, accepted=True):
    controls = object.__new__(LocalTranslationControls)
    choices, queued = [], []
    class Consent:
        def __init__(self, parent, message, caption, style):
            choices.append(("consent", message, caption, style))
        def ShowModal(self): return 1 if accepted else 0
        def Destroy(self): choices.append(("destroy-consent",))
    controls.wx = SimpleNamespace(MessageDialog=Consent, ID_YES=1,
        YES_NO=2, NO_DEFAULT=4, ICON_QUESTION=8,
        CallAfter=lambda fn, *args: queued.append((fn, args)))
    controls.dialog = object()
    controls.t = lambda value, **values: value.format(**values)
    controls.busy = lambda: False
    controls.closing = lambda: False
    controls.owner = None
    controls.cancelled = lambda: False
    controls.report = Mock()
    controls.begin = Mock(return_value=True)
    controls._selected = Mock()
    controls._destination = Mock(return_value=Path("/chosen/new-translator"))
    return controls, choices, queued


def test_primary_setup_requires_real_confirmation_before_any_worker(monkeypatch):
    controls, choices, queued = _action_controls(accepted=False)
    from carr_library.ui import local_translation
    acquisition = Mock()
    monkeypatch.setattr(local_translation.runtime, "acquire_companion", acquisition)
    controls.install()
    assert len(choices) == 2 and choices[0][0] == "consent"
    assert choices[0][-1] & controls.wx.NO_DEFAULT
    assert "3 GB" in choices[0][1] and "7 GiB" in choices[0][1]
    controls._destination.assert_not_called()
    controls.begin.assert_not_called()
    acquisition.assert_not_called()
    assert queued == []


def test_primary_setup_runs_first_party_recipe_on_existing_worker(monkeypatch):
    controls, choices, queued = _action_controls()
    from carr_library.ui import local_translation
    receipt = {"root": "/chosen/new-translator", "status": "VERIFIED",
               "outcome": "INSTALLED", "runtime_started": False}
    acquisition = Mock(return_value=receipt)
    monkeypatch.setattr(local_translation.runtime, "acquire_companion", acquisition)
    controls.install()
    acquisition.assert_not_called()  # event handler schedules; no model I/O on GUI thread
    label, work, complete = controls.begin.call_args.args
    assert label == "Preparing the local translator from verified original inputs"
    result = work()
    acquisition.assert_called_once()
    args, kwargs = acquisition.call_args
    assert args == (Path("/chosen/new-translator"),)
    assert kwargs["approved"] is True and kwargs["cancelled"] is controls.cancelled
    assert isinstance(kwargs["progress"], SetupProgressObserver)
    assert kwargs["progress"].callback == controls._progress
    complete(result)
    controls._selected.assert_called_once_with(receipt)
    assert controls.owner is None and queued == []
    assert choices[-1] == ("destroy-consent",)


def test_cancelled_destination_does_not_schedule_acquisition():
    controls, choices, _ = _action_controls()
    controls._destination.return_value = None
    controls.install()
    controls.begin.assert_not_called()
    assert choices[-1] == ("destroy-consent",)


def test_progress_is_gui_dispatched_and_cannot_overwrite_closed_window():
    controls, _, queued = _action_controls()
    active, closing = [True], [False]
    controls.busy = lambda: active[0]
    controls.closing = lambda: closing[0]
    row = {"phase": "download", "received_bytes": 1572864, "file_index": 2, "file_count": 14}
    controls._progress(row)
    controls.report.assert_not_called()
    row["received_bytes"] = 0  # callback holds its independent actual observation
    fn, args = queued.pop()
    fn(*args)
    assert controls.report.call_args.args == (
        "Downloading local translator: file 2 of 14; 1.5 MiB received.",)
    controls.report.reset_mock()
    controls._progress({"phase": "assembling"})
    closing[0] = True
    fn, args = queued.pop()
    fn(*args)
    controls.report.assert_not_called()
    closing[0], active[0] = False, False
    controls._display_progress({"phase": "installed"})
    controls.report.assert_not_called()


@pytest.mark.parametrize("language", ["en", "uk"])
def test_setup_progress_uses_measured_bytes_then_indeterminate_preparation(language):
    from carr_library.progress import ProgressHub, finish_result
    hub = ProgressHub()
    parent = hub.start("Local translator setup")
    received = []
    translate = lambda text, **values: (UK.get(text, text) if language == "uk" else text).format(**values)
    def row(index, phase, received, total):
        return {"phase": phase, "file_index": index, "file_count": 2,
                "filename": "original.bin", "received_bytes": received,
                "total_bytes": total, "maximum_bytes": 100}
    with parent.bind():
        observer = SetupProgressObserver(received.append, translate)
        observer(row(1, "download", 0, 10))
        observer(row(1, "download", 4, 10))
        assert observer.child.event.percent == 40 and observer.child.event.completed == 4
        assert parent.event.completed == 0 and parent.event.total is None
        observer(row(1, "verified", 10, 10))
        assert observer.child.event.state == "complete" and observer.child.event.verified
        assert parent.event.completed == 1 and parent.event.total is None
        observer(row(2, "download", 0, None))
        observer(row(2, "download", 7, None))
        assert observer.child.event.percent is None and observer.child.event.completed == 7
        observer(row(2, "verified", 7, None))
        assert observer.child.event.total == 7 and observer.child.event.state == "complete"
        assert parent.event.completed == 2 and parent.event.total is None
        for phase in ("setup-tools", "native-runtime", "assembling", "verifying", "installed"):
            observer({"phase": phase})
            assert parent.event.percent is None and parent.event.total is None
            assert parent.event.state == "running"
        result = finish_result(parent, {"status": "VERIFIED", "outcome": "INSTALLED"})
    assert result.state == "complete" and result.verified and result.percent == 100
    children = [event for event in hub.snapshot() if event.parent_id == parent.operation_id]
    assert len(children) == 2 and all(event.state == "complete" for event in children)
    assert received[-1] == {"phase": "installed"}
    assert translate("Local translator input {index} of {count}", index=2, count=2) == children[1].title


@pytest.mark.parametrize("error,state", [(InterruptedError("stop"), "cancelled"),
                                         (RuntimeError("input failure"), "failed")])
def test_setup_progress_does_not_leave_an_interrupted_download_running(error, state):
    from carr_library.progress import ProgressHub
    parent = ProgressHub().start("Local translator setup")
    with parent.bind():
        observer = SetupProgressObserver(lambda row: None, lambda text, **values: text.format(**values))
        observer({"phase": "download", "file_index": 1, "file_count": 14,
                  "filename": "original.bin", "received_bytes": 3,
                  "total_bytes": 100, "maximum_bytes": 100})
        observer.failed(error)
    assert observer.child.event.state == state and observer.child.event.completed == 3
    assert not observer.child.event.verified
    assert parent.event.state == "running"  # the existing frame owns final operation classification


def test_setup_progress_without_bound_hub_keeps_the_actual_callback():
    rows = []
    observer = SetupProgressObserver(rows.append, lambda text, **values: text.format(**values))
    row = {"phase": "assembling"}
    observer(row)
    observer.failed(RuntimeError("no bound observer"))
    assert rows == [row] and observer.parent is None


@pytest.mark.parametrize("failure", ["hub", "dispatch"])
def test_progress_observer_failure_cannot_hide_verified_installation(monkeypatch, failure):
    from carr_library import progress
    from carr_library.ui import local_translation
    controls, _choices, queued = _action_controls()
    controls._selected = LocalTranslationControls._selected.__get__(controls)
    controls.refresh = Mock()
    parent = progress.ProgressHub().start("Local translator setup")
    original_update = progress.report_progress
    error = RuntimeError("synthetic observer failure")
    if failure == "hub":
        monkeypatch.setattr(progress, "report_progress", Mock(side_effect=error))
    else:
        controls.wx.CallAfter = Mock(side_effect=error)
    committed = {"root": "/chosen/new-translator", "status": "VERIFIED", "outcome": "INSTALLED"}
    writes = []
    def acquire(destination, **kwargs):
        callback = kwargs["progress"]
        callback({"phase": "download", "file_index": 1, "file_count": 1,
                  "filename": "original.bin", "received_bytes": 0,
                  "total_bytes": 10, "maximum_bytes": 10})
        callback({"phase": "verified", "file_index": 1, "file_count": 1,
                  "filename": "original.bin", "received_bytes": 10,
                  "total_bytes": 10, "maximum_bytes": 10})
        writes.append(destination)  # this unit seam represents the already verified commit
        callback({"phase": "installed"})
        return committed
    monkeypatch.setattr(local_translation.runtime, "acquire_companion", acquire)
    controls.install()
    _title, work, complete = controls.begin.call_args.args
    with parent.bind():
        result = work()
    assert writes == [Path(committed["root"])]
    assert result["status"] == "VERIFIED" and result["outcome"] == "INSTALLED"
    assert result["progress_observation"] == "UNAVAILABLE"
    monkeypatch.setattr(progress, "report_progress", original_update)
    assert progress.finish_result(parent, result).state == "complete"
    complete(result)
    assert "Selected local translation package:" in controls.report.call_args.args[0]
    assert "Progress reporting is unavailable." in controls.report.call_args.args[0]


def test_progress_cleanup_failure_never_replaces_the_original_worker_error(monkeypatch):
    from carr_library import progress
    from carr_library.ui import local_translation
    controls, _choices, _queued = _action_controls()
    parent = progress.ProgressHub().start("Local translator setup")
    original = InterruptedError("actual operation cancelled")
    def acquire(destination, **kwargs):
        callback = kwargs["progress"]
        callback({"phase": "download", "file_index": 1, "file_count": 1,
                  "filename": "original.bin", "received_bytes": 0,
                  "total_bytes": 10, "maximum_bytes": 10})
        monkeypatch.setattr(callback.child, "cancel", Mock(side_effect=RuntimeError("observer cleanup")))
        raise original
    monkeypatch.setattr(local_translation.runtime, "acquire_companion", acquire)
    controls.install()
    _title, work, complete = controls.begin.call_args.args
    with parent.bind(), pytest.raises(InterruptedError) as caught:
        work()
    assert caught.value is original
    controls._selected.assert_not_called()


def test_queued_progress_presentation_failure_stays_an_observer():
    controls, _choices, queued = _action_controls()
    controls.busy = lambda: True
    controls.report = Mock(side_effect=RuntimeError("native status unavailable"))
    controls._progress({"phase": "assembling"})
    callback, args = queued.pop()
    callback(*args)
    assert controls._progress_unavailable is True
