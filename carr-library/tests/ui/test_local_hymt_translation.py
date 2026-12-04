"""Exercise actual Hy-MT3 workspace actions with native GUI and owner doubles."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import ast

import pytest

from carr_library.ui import local_hymt_translation as ui
from carr_library.ui.translation_labels import UK


def controls(language="en", *, consent=True, folder=True):
    events, queue, reports, fields = [], [], [], []
    state = {"busy": False, "closing": False, "cancelled": False}
    t = lambda text, **values: (UK.get(text, text) if language == "uk" else text).format(**values)
    class Control:
        def __init__(self, parent, *, label="", **kwargs):
            self.label, self.name, self.enabled, self.value = label, "", True, ""
            self.bound = None
        def SetName(self, value): self.name = value
        def Bind(self, kind, callback): self.bound = callback
        def Enable(self, value): self.enabled = value
        def ChangeValue(self, value): self.value = value
    class Sizer:
        def __init__(self, *args): pass
        def Add(self, *args): pass
    class Consent:
        def __init__(self, parent, message, caption, style):
            events.append(("consent", message, caption, style))
        def ShowModal(self): return 1 if consent else 0
        def Destroy(self): events.append(("destroy-consent",))
    class Folder:
        def __init__(self, parent, message, style):
            events.append(("folder", message, style))
        def ShowModal(self): return 1 if folder else 0
        def GetPath(self): return str(Path.cwd() / "chosen-translator")
        def Destroy(self): events.append(("destroy-folder",))
    wx = SimpleNamespace(Button=Control, WrapSizer=Sizer, MessageDialog=Consent,
        DirDialog=Folder, HORIZONTAL=1, TE_READONLY=2, EXPAND=4, ALL=8,
        EVT_BUTTON=object(), ID_YES=1, ID_OK=1, YES_NO=16, NO_DEFAULT=32,
        ICON_QUESTION=64, DD_DEFAULT_STYLE=128, DD_DIR_MUST_EXIST=256,
        CallAfter=lambda callback: queue.append(callback))
    def field(label, **kwargs):
        value = Control(None)
        value.SetName(t(label))
        fields.append((label, kwargs, value))
        return value
    control = ui.LocalHyMTControls(wx, object(), object(), Sizer(), field, translate=t,
        begin=Mock(return_value=True), busy=lambda: state["busy"],
        closing=lambda: state["closing"], cancelled=lambda: state["cancelled"],
        report=reports.append, profile_ready=Mock(), profile_store=object())
    return SimpleNamespace(control=control, events=events, queue=queue, reports=reports,
                           state=state, fields=fields, t=t)


@pytest.mark.parametrize("language", ["en", "uk"])
def test_native_button_names_and_keyboard_callbacks_are_localized(language):
    value = controls(language)
    c = value.control
    assert value.fields == [("Installed local translation package", {"style": c.wx.TE_READONLY}, c.folder)]
    assert c.folder.name == value.t("Installed local translation package")
    expected = {"install": "Install local translator...", "choose": "Choose installed local translator...",
                "start": "Start local translator", "stop": "Stop local translator"}
    assert list(c.buttons) == list(expected)
    for name, label in expected.items():
        button = c.buttons[name]
        assert button.label == button.name == value.t(label)
        assert button.bound == getattr(c, name)
        if language == "uk":
            assert button.label != label
    c.controls()
    assert all(c.buttons[name].enabled for name in ("install", "choose", "start"))
    assert not c.buttons["stop"].enabled


@pytest.mark.parametrize("state", ["busy", "closing", "owned"])
def test_active_work_or_owner_prevents_a_second_native_action(state):
    value = controls()
    c = value.control
    if state == "owned":
        c.owner = SimpleNamespace(process=object())
    else:
        value.state[state] = True
    c.controls()
    assert not any(c.buttons[name].enabled for name in ("install", "choose", "start"))
    c.install()
    c.choose()
    c.start()
    assert value.events == []
    c.begin.assert_not_called()
    assert c.buttons["stop"].enabled is (state == "owned")


def test_refresh_reads_only_the_separate_inert_locator(monkeypatch):
    value = controls()
    selected = Mock(return_value={"root": "selected-HyMT"})
    owner = Mock()
    monkeypatch.setattr(ui.runtime, "selection", selected)
    monkeypatch.setattr(ui.runtime.HymtOwner, "selected", owner)
    value.control.refresh()
    assert value.control.folder.value == "selected-HyMT"
    selected.assert_called_once_with()
    owner.assert_not_called()
    value.control.begin.assert_not_called()
    assert value.events == []


def test_bad_locator_keeps_controls_and_reports_the_actual_error(monkeypatch):
    value = controls("uk")
    monkeypatch.setattr(ui.runtime, "selection", Mock(side_effect=ValueError("damaged locator")))
    value.control.refresh()
    assert value.control.folder.value == value.t("Local translation selection needs review.")
    assert value.reports == ["damaged locator"]
    assert value.control.buttons["choose"].enabled


def test_unqualified_installation_never_asks_or_schedules_downloads(monkeypatch):
    value = controls("uk")
    monkeypatch.setattr(ui.runtime, "QUALIFIED_MANIFESTS", frozenset())
    value.control.install()
    assert value.events == []
    value.control.begin.assert_not_called()
    assert value.reports == [value.t("Local Hy-MT3 installation is not available in this build.")]


@pytest.mark.parametrize("language", ["en", "uk"])
def test_declined_default_no_consent_leaves_inputs_and_worker_untouched(monkeypatch, language):
    value = controls(language, consent=False)
    monkeypatch.setattr(ui.runtime, "QUALIFIED_MANIFESTS", frozenset({"f" * 64}))
    prepare = Mock()
    monkeypatch.setattr(ui.runtime, "prepare_companion", prepare)
    value.control.install()
    assert len(value.events) == 2
    _, message, _, style = value.events[0]
    assert style & value.control.wx.NO_DEFAULT
    assert message == value.t(ui.INSTALL_NOTICE)
    assert "Hy-MT3" in message and "Apache 2.0" in message and "12" in message
    assert value.events[1] == ("destroy-consent",)
    value.control.begin.assert_not_called()
    prepare.assert_not_called()


def test_cancelled_destination_does_not_acquire_anything(monkeypatch):
    value = controls(folder=False)
    monkeypatch.setattr(ui.runtime, "QUALIFIED_MANIFESTS", frozenset({"f" * 64}))
    value.control.install()
    value.control.begin.assert_not_called()
    assert value.events[-1] == ("destroy-folder",)


def test_approved_installation_prepares_on_worker_then_selects_without_starting(monkeypatch):
    value = controls()
    c = value.control
    monkeypatch.setattr(ui.runtime, "QUALIFIED_MANIFESTS", frozenset({"f" * 64}))
    receipt = {"root": "new-HyMT", "status": "VERIFIED", "outcome": "PREPARED", "runtime_started": False}
    prepare = Mock(return_value=receipt)
    monkeypatch.setattr(ui.runtime, "prepare_companion", prepare)
    monkeypatch.setattr(ui.runtime, "selection", Mock(return_value={"root": receipt["root"]}))
    c.install()
    prepare.assert_not_called()
    label, work, complete = c.begin.call_args.args
    assert label == "Preparing the local translator from verified original inputs"
    result = work()
    args, kwargs = prepare.call_args
    assert args[0].parent == Path.cwd() / "chosen-translator"
    assert args[0].name.startswith("Resonance-HyMT-")
    assert kwargs == {"accept_downloads": True, "accept_model_license": True,
                      "trust_reviewed_runtime": True, "cancelled": c.cancelled,
                      "progress": c._progress, "on_status": c._setup_status}
    complete(result)
    assert result is receipt and c.owner is None
    assert c.folder.value == "new-HyMT"
    c.profile_ready.assert_not_called()


@pytest.mark.parametrize("accepted", [False, True])
def test_choose_verifies_the_selected_complete_folder_on_worker(monkeypatch, accepted):
    value = controls(folder=accepted)
    c = value.control
    choose = Mock(return_value={"root": "chosen-HyMT"})
    monkeypatch.setattr(ui.runtime, "choose_companion", choose)
    c.choose()
    choose.assert_not_called()
    assert value.events[-1] == ("destroy-folder",)
    if not accepted:
        c.begin.assert_not_called()
        return
    label, work, complete = c.begin.call_args.args
    assert label == "Verifying the installed local translator"
    assert work() == {"root": "chosen-HyMT"}
    choose.assert_called_once_with(Path.cwd() / "chosen-translator", cancelled=c.cancelled)


def owner_double(*, start_error=None, profile_error=None, stop_error=None):
    owner = SimpleNamespace(process=None)
    def start(**kwargs):
        owner.process = object()
        if start_error is not None:
            raise start_error
        return {"status": "READY", "origin": ui.runtime.ORIGIN, "model_id": ui.runtime.MODEL}
    def profile(*args, **kwargs):
        if profile_error is not None:
            raise profile_error
        return SimpleNamespace(id="verified-HyMT-profile")
    def stop(**kwargs):
        if stop_error is not None:
            raise stop_error
        owner.process = None
    owner.start, owner.translation_profile, owner.stop = Mock(side_effect=start), Mock(side_effect=profile), Mock(side_effect=stop)
    return owner


def test_start_creates_only_the_owned_translation_profile_before_gui_handoff(monkeypatch):
    value = controls()
    c, owner = value.control, owner_double()
    selected = Mock(return_value=owner)
    monkeypatch.setattr(ui.runtime.HymtOwner, "selected", selected)
    c.start()
    selected.assert_not_called()
    label, work, complete = c.begin.call_args.args
    assert label == "Starting the verified local translator"
    result = work()
    owner.start.assert_called_once_with(cancelled=c.cancelled)
    owner.translation_profile.assert_called_once_with(c.profile_store, cancelled=c.cancelled)
    assert result["profile_id"] == "verified-HyMT-profile" and c.has_owner()
    c.profile_ready.assert_not_called()
    complete(result)
    c.profile_ready.assert_called_once_with(result)
    assert c.buttons["stop"].enabled and not c.buttons["install"].enabled
    owner.stop.assert_not_called()


@pytest.mark.parametrize("stage", ["start", "profile", "cancel"])
@pytest.mark.parametrize("cleanup_fails", [False, True])
def test_failed_start_or_cancel_settles_owner_and_preserves_primary_error(monkeypatch, stage, cleanup_fails):
    value = controls()
    c = value.control
    primary = RuntimeError("original " + stage)
    owner = owner_double(start_error=primary if stage == "start" else None,
        profile_error=primary if stage == "profile" else None,
        stop_error=RuntimeError("stop failed") if cleanup_fails else None)
    monkeypatch.setattr(ui.runtime.HymtOwner, "selected", Mock(return_value=owner))
    c.start()
    _, work, _ = c.begin.call_args.args
    if stage == "cancel":
        value.state["cancelled"] = True
    with pytest.raises(InterruptedError if stage == "cancel" else RuntimeError) as caught:
        work()
    if stage != "cancel":
        assert caught.value is primary
    owner.stop.assert_called_once_with(force=True)
    assert c.has_owner() is cleanup_fails
    assert (c.owner is owner) is cleanup_fails
    if cleanup_fails:
        assert any("stop failed" in item for item in caught.value.__notes__)
    c.profile_ready.assert_not_called()


@pytest.mark.parametrize("failure", [False, True])
def test_stop_keeps_owned_state_until_actual_cleanup_acknowledgment(failure):
    value = controls()
    c = value.control
    owner = owner_double(stop_error=RuntimeError("still running") if failure else None)
    owner.start()
    c.owner = owner
    c.stop()
    owner.stop.assert_not_called()
    label, work, complete = c.begin.call_args.args
    assert label == "Stopping the owned local translator"
    if failure:
        with pytest.raises(RuntimeError, match="still running"):
            work()
        assert c.has_owner() and c.owner is owner
        assert value.reports == []
    else:
        complete(work())
        assert c.owner is None and not c.has_owner()
        assert value.reports == [value.t("Local translator stopped. Other processes were left running.")]


@pytest.mark.parametrize("language", ["en", "uk"])
def test_progress_uses_queued_independent_bytes_and_suppresses_late_status(language):
    value = controls(language)
    c = value.control
    value.state["busy"] = True
    row = {"phase": "download", "filename": "model.gguf", "received_bytes": 1572864, "total_bytes": None}
    c._progress(row)
    assert value.reports == []
    row["received_bytes"] = 0
    value.queue.pop()()
    assert value.reports == [value.t("Downloading {name}: {received} MiB{total}",
                                     name="model.gguf", received=1.5, total="")]
    c._progress({"phase": "verified", "filename": "model.gguf"})
    value.queue.pop()()
    assert value.reports[-1] == value.t("Verified translator input: {name}", name="model.gguf")
    previous = list(value.reports)
    c._setup_status("setup_started")
    value.state["closing"] = True
    value.queue.pop()()
    assert value.reports == previous


@pytest.mark.parametrize("failure", ["dispatch", "display"])
def test_progress_failure_does_not_replace_verified_preparation(monkeypatch, failure):
    value = controls()
    c = value.control
    value.state["busy"] = True
    if failure == "dispatch":
        c.wx.CallAfter = Mock(side_effect=RuntimeError("dispatch unavailable"))
    else:
        c.report = Mock(side_effect=RuntimeError("display unavailable"))
    c._setup_status("setup_started")
    if value.queue:
        value.queue.pop()()
    assert c._progress_unavailable
    value.state["busy"] = False
    c.report = value.reports.append
    c.refresh = Mock()
    c._selected({"root": "verified-HyMT"})
    assert value.t("Progress reporting is unavailable.") in value.reports[-1]


def test_translation_window_uses_hymt_and_the_existing_close_settlement():
    source = Path(__file__).resolve().parents[2] / "src/carr_library/ui/translation_dialog.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    assert any(isinstance(item, ast.ImportFrom) and item.module == "local_hymt_translation"
               and any(alias.name == "LocalHyMTControls" for alias in item.names) for item in tree.body)
    names = [item.func.id for item in ast.walk(tree) if isinstance(item, ast.Call) and isinstance(item.func, ast.Name)]
    assert names.count("LocalHyMTControls") == names.count("TranslationCloseGuard") == 1
