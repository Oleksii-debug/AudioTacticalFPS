"""Real signed-update actions with controlled native widgets; no Windows/NVDA claim."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import importlib.util
from pathlib import Path
import sys
import threading
from types import SimpleNamespace

import pytest

from carr_library.progress import ProgressHub, finish_result
from carr_library.security.controller import TrustController, release_text
from carr_library.security._files import TrustError
from carr_library.security import installed_updates
from carr_library.ui import signed_update_flow as flow
from carr_library.ui.trust_labels import translator
from tests.security.conftest import repository
from tests.security.test_installed_updates import installed, downloaded


@pytest.fixture
def native(monkeypatch):
    made, answers, launched, after = [], [], [], []
    wx = SimpleNamespace(ID_OK=1, ID_CANCEL=2, ID_ANY=-1, LEFT=4, RIGHT=8, TOP=16,
                         ALL=32, EXPAND=64, ALIGN_RIGHT=128, VERTICAL=1, HORIZONTAL=2,
                         TE_MULTILINE=256, TE_READONLY=512, DEFAULT_DIALOG_STYLE=1024,
                         RESIZE_BORDER=2048, EVT_BUTTON=object())
    class Widget:
        def __init__(self, parent=None, *args, label="", value="", style=0, title="", **kwargs):
            self.parent, self.children, self.label = parent, [], label
            self.value, self.style, self.title = value, style, title
            self.name, self.default, self.destroyed = "", False, False
            self.events = {}
            if hasattr(parent, "children"):
                parent.children.append(self)
            made.append(self)
        def GetParent(self):
            return self.parent
        def SetName(self, name):
            self.name = name
        def GetName(self):
            return self.name
        def GetLabelText(self):
            return self.label
        def SetDefault(self):
            self.default = True
        def SetSizer(self, layout):
            self.layout = layout
        def SetEscapeId(self, value):
            self.escape = value
        def SetFocus(self):
            wx.focus = self
        def IsShown(self):
            return not self.destroyed
        def IsEnabled(self):
            return True
        def Bind(self, event, callback):
            self.events[event] = callback
        def Destroy(self):
            self.destroyed = True
        def EndModal(self, value):
            self.ended = value
        def ShowModal(self):
            return answers.pop(0) if answers else wx.ID_CANCEL
        def __enter__(self):
            return self
        def __exit__(self, *unused):
            self.Destroy()
    class Sizer:
        def __init__(self, *args):
            self.items = []
        def Add(self, *args):
            self.items.append(args)
    for name in ("Dialog", "Button", "StaticText", "TextCtrl", "CheckBox"):
        setattr(wx, name, type(name, (Widget,), {}))
    class DirDialog(Widget):
        def GetPath(self):
            return wx.chosen_parent
    class TextEntryDialog(Widget):
        def GetValue(self):
            return wx.chosen_name
    wx.DirDialog, wx.TextEntryDialog, wx.BoxSizer = DirDialog, TextEntryDialog, Sizer
    wx.Window = SimpleNamespace(FindFocus=lambda: getattr(wx, "focus", None))
    wx.CallAfter = lambda function, *args: after.append(lambda: function(*args))
    wx.LaunchDefaultApplication = lambda path: launched.append(path) or True
    wx.made, wx.answers, wx.launched, wx.after = made, answers, launched, after
    monkeypatch.setitem(sys.modules, "wx", wx)
    return wx


@pytest.fixture
def status_module(native):
    source = Path(flow.__file__).with_name("trust_status.py")
    spec = importlib.util.spec_from_file_location("carr_library.ui._trust_status_contract", source)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


class WorkerFrame:
    def __init__(self, root, language="en"):
        self.ui_language = language
        self.cancel_event = threading.Event()
        self.library = SimpleNamespace(root=root)
        self.jobs, self.messages = [], []
        self.progress = ProgressHub()
    def report(self, message):
        self.messages.append(message)
    def run_job(self, title, operation, done=None, failed=None):
        self.cancel_event.clear()
        self.jobs.append((title, operation, done, failed))
    def finish(self):
        title, operation, done, failed = self.jobs.pop(0)
        reporter = self.progress.start(title, total=None)
        main_thread = threading.get_ident()
        def work():
            assert threading.get_ident() != main_thread
            with reporter.bind():
                return operation()
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(work)
            try:
                result = future.result(timeout=10)
            except Exception as error:
                if isinstance(error, InterruptedError):
                    reporter.cancel(str(error))
                else:
                    reporter.fail(error)
                self.last_progress = reporter.event
                if failed is not None:
                    failed(error)
                return None
        finish_result(reporter, result, cancelled=self.cancel_event.is_set())
        self.last_progress = reporter.event
        if done is not None:
            done(result)
        return result


@pytest.mark.parametrize("language", ["en", "uk"])
def test_configured_status_has_real_preceding_label_and_keeps_both_routes(native, status_module, installed, language):
    frame = WorkerFrame(installed[0], language)
    controller = installed[3]
    dialog = status_module.TrustStatusDialog(frame, controller)
    before = dialog.children[dialog.children.index(dialog.text) - 1]
    assert isinstance(before, native.StaticText)
    assert before.label == dialog.text.name == translator(frame)("License and update status")
    assert dialog.text.style & native.TE_READONLY and dialog.text.style & native.TE_MULTILINE
    captions = [button.label for button in dialog.buttons]
    assert captions == [translator(frame)(name) for name in
                        ("Check configured online source", "Check offline update repository",
                         "Update setup information")]
    assert controller.online_endpoint in dialog.text.value
    assert not frame.jobs


@pytest.mark.parametrize("language", ["en", "uk"])
def test_missing_profile_explains_setup_without_an_update_authority(native, status_module, tmp_path, language):
    controller = TrustController()
    controller._notice = installed_updates.NOT_CONFIGURED
    frame = WorkerFrame(tmp_path, language)
    dialog = status_module.TrustStatusDialog(frame, controller)
    assert [button.label for button in dialog.buttons] == [translator(frame)("Update setup information")]
    assert translator(frame)(installed_updates.NOT_CONFIGURED) in dialog.text.value
    assert controller.updates is None and not frame.jobs


@pytest.mark.parametrize("language", ["en", "uk"])
def test_native_review_is_labelled_default_cancel_and_keeps_literal_source(native, tmp_path, language):
    frame = WorkerFrame(tmp_path, language)
    body = "Owner notes & exact {source}: Ω, Київ."
    assert not flow._review(frame, "Review signed update", "Verified update details", body,
                            "Download verified package")
    dialog = next(item for item in native.made if isinstance(item, native.Dialog))
    reader = next(item for item in dialog.children if isinstance(item, native.TextCtrl))
    label = dialog.children[dialog.children.index(reader) - 1]
    assert isinstance(label, native.StaticText) and label.label == reader.name
    assert reader.value == body and reader.style & native.TE_READONLY
    buttons = [item for item in dialog.children if isinstance(item, native.Button)]
    assert [item.label for item in buttons if item.default] == [translator(frame)("Cancel")]
    assert dialog.escape == native.ID_CANCEL and dialog.destroyed and not native.launched


def test_online_action_is_queued_after_modal_close_and_does_not_connect_itself(native, status_module, installed):
    frame = WorkerFrame(installed[0])
    dialog = status_module.TrustStatusDialog(frame, installed[3])
    dialog.on_online_update()
    assert dialog.ended == native.ID_OK and not frame.jobs
    assert len(native.after) == 1
    native.after.pop()()
    assert len(frame.jobs) == 1 and not native.launched


def test_explicit_menu_lazily_loads_owner_setup_on_worker(native, status_module, installed, monkeypatch):
    frame = WorkerFrame(installed[0])
    calls, displayed = [], []
    main_thread = threading.get_ident()
    def load(*, cancelled):
        calls.append(threading.get_ident())
        assert not cancelled()
        return installed[3]
    monkeypatch.setattr(installed_updates, "load_installed_update_controller", load)
    monkeypatch.setattr(status_module, "_display_status", lambda *args: displayed.append(args))
    status_module.show_trust_status(frame)
    assert not calls and not displayed and len(frame.jobs) == 1
    frame.finish()
    assert calls and calls[0] != main_thread and frame.trust_controller is installed[3]
    assert displayed[0][0:2] == (frame, installed[3])


def test_real_signed_check_and_download_require_separate_explicit_review(native, installed, repository):
    from tests.security.test_installed_updates import complete_bundle
    controller = installed[3]
    frame = WorkerFrame(installed[0])
    raw = complete_bundle()
    repository.publish(raw)
    flow.check_update(frame, controller, repository.root)
    assert not list(controller.updates.downloads.glob("*.zip"))
    reviewed = frame.finish()["value"]  # Default Cancel in the real review constructor.
    assert not frame.jobs and not list(controller.updates.downloads.glob("*.zip"))
    native.answers.append(native.ID_OK)
    flow.show_release(frame, controller, repository.root, reviewed)
    assert len(frame.jobs) == 1 and not list(controller.updates.downloads.glob("*.zip"))
    package = frame.finish()["value"]
    assert package.release is not None and package.release == reviewed
    assert package.path.read_bytes() == raw and not frame.jobs and not native.launched


def test_actual_cancellation_never_opens_a_downloaded_or_prepared_result(native, installed, repository):
    from tests.security.test_installed_updates import complete_bundle
    controller = installed[3]
    frame = WorkerFrame(installed[0])
    repository.publish(complete_bundle())
    flow.check_update(frame, controller, repository.root)
    frame.cancel_event.set()
    frame.finish()
    assert frame.messages and not native.made and not native.launched
    assert frame.last_progress.state == 'cancelled'
    assert not list(controller.updates.downloads.glob("*.zip"))


@pytest.mark.parametrize("name", ["..", "C:\\\\outside", "nested/folder", "CON"])
def test_native_new_folder_name_cannot_reinterpret_picker_path(native, installed, repository, tmp_path, name):
    controller, package = downloaded(installed, repository)
    frame = WorkerFrame(installed[0])
    native.chosen_parent, native.chosen_name = str(tmp_path), name
    native.answers.extend((native.ID_OK, native.ID_OK, native.ID_OK))
    flow.show_package(frame, controller, package)
    assert not frame.jobs and frame.messages and not native.launched


def test_open_prepared_folder_is_separate_explicit_action_and_checks_receipt(native, installed, repository, tmp_path):
    controller, package = downloaded(installed, repository)
    prepared = controller.prepare_new_folder(package, tmp_path / "new application")
    frame = WorkerFrame(installed[0])
    flow.show_prepared_folder(frame, prepared)
    assert not native.launched  # Default Close has no external side effect.
    native.answers.append(native.ID_OK)
    flow.show_prepared_folder(frame, prepared)
    assert native.launched == [str(prepared.path)]
    assert not (prepared.path / ".venv").exists()


def test_changed_prepared_manifest_is_refused_before_opening(native, installed, repository, tmp_path):
    controller, package = downloaded(installed, repository)
    prepared = controller.prepare_new_folder(package, tmp_path / "new application")
    (prepared.path / "bundle-manifest.json").write_bytes(b"changed after preparation")
    native.answers.append(native.ID_OK)
    with pytest.raises(TrustError, match="changed before"):
        flow.show_prepared_folder(WorkerFrame(installed[0]), prepared)
    assert not native.launched


def test_real_new_folder_worker_preserves_research_and_waits_for_explicit_open(native, installed, repository, tmp_path):
    controller, package = downloaded(installed, repository)
    library = tmp_path / "research"
    library.mkdir()
    note = library / "original Ω.txt"
    note.write_bytes("Незмінний оригінал & unsaved note".encode())
    original = note.read_bytes()
    frame = WorkerFrame(library)
    native.chosen_parent, native.chosen_name = str(tmp_path), "new application Ω"
    native.answers.extend((native.ID_OK, native.ID_OK, native.ID_OK))
    flow.show_package(frame, controller, package)
    destination = tmp_path / native.chosen_name
    assert len(frame.jobs) == 1 and not destination.exists()
    prepared = frame.finish()
    assert prepared.path == destination and prepared.status == "VERIFIED"
    assert frame.last_progress.state == "complete" and frame.last_progress.verified
    assert note.read_bytes() == original and not native.launched
    assert not (destination / ".venv").exists()


def test_late_stop_keeps_real_verified_download_and_terminal_success(native, installed, repository, monkeypatch):
    from tests.security.test_installed_updates import complete_bundle
    controller = installed[3]
    frame = WorkerFrame(installed[0])
    repository.publish(complete_bundle())
    release = controller.check_repository(repository.root)
    original = controller.download_review
    def committed(*args, **kwargs):
        package = original(*args, **kwargs)
        frame.cancel_event.set()
        return package
    monkeypatch.setattr(controller, "download_review", committed)
    native.answers.append(native.ID_OK)
    flow.show_release(frame, controller, repository.root, release)
    package = frame.finish()["value"]
    assert frame.cancel_event.is_set() and package.path.is_file()
    assert frame.last_progress.state == "complete" and frame.last_progress.verified
    assert not native.launched and not frame.jobs
