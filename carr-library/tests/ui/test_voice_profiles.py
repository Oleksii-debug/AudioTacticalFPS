"""Current voice-manager handlers with real stores, Futures and package APIs.

Only native controls, modal delivery, recorder selection and the final output
device are inert. Consent, retained files, package subprocesses, CAS, current
library checks, TranscriptionSession and DesktopFrame.run_job remain real.
Synthetic PCM/NPY and the explicitly labelled supplied-API fixture do not
qualify an acoustic engine, microphone, physical playback, speaker identity,
native keyboard interaction or NVDA.
"""
import ast
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from functools import partial
from hashlib import sha256
from importlib.util import find_spec
import json
import os
from pathlib import Path
from queue import Empty, Queue
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import jobs
from carr_library.audio.capture_types import AudioCleanupPending
from carr_library.audio.recording import RecordingOptions, RecordingService
from carr_library.audio.voice_profiles import VoiceProfileStore, managed_engines
from carr_library.sync.crypto import decrypt_file
from carr_library.ui import voice_profiles as ui
from carr_library.ui.operation_progress import OperationProgress
from carr_library.ui.transcription_dialog import TranscriptionSession
from tests.audio.voice_profile_fixture import (
    CONSENT, TRANSCRIPT, environment, tree_bytes, write_pcm,
)


class Widget:
    """One deliberately inert control; every access must remain on the UI thread."""
    def __init__(self, wx, kind, parent=None, identifier=-1, label="", **options):
        self.wx, self.kind, self.parent, self.id = wx, kind, parent, identifier
        self.label, self.value = label, options.get("value", "")
        self.title, self.name = options.get("title", ""), ""
        self.style = options.get("style", 0)
        self.items = list(options.get("choices", ()))
        self.selection, self.enabled = -1, True
        self.default = self.destroyed = self.modal = False
        self.escape, self.ended = None, []
        self.children, self.bindings, self.history = [], [], []
        if isinstance(parent, Widget):
            parent.children.append(self)
        wx.widgets.append(self)

    def _ui(self):
        assert threading.get_ident() == self.wx.thread, "Worker accessed a native control"
        if self.destroyed:
            raise RuntimeError("The inert native control has been destroyed")

    def SetName(self, value):
        self._ui()
        self.name = value

    def GetName(self):
        self._ui()
        return self.name

    def GetValue(self):
        self._ui()
        return self.value

    def SetValue(self, value):
        self._ui()
        self.value = value
        self.history.append(value)

    ChangeValue = SetValue

    def SetLabel(self, value):
        self._ui()
        self.label = value

    def GetSelection(self):
        self._ui()
        return self.selection

    def SetSelection(self, value):
        self._ui()
        self.selection = value

    def SetItems(self, values):
        self._ui()
        self.items, self.selection = list(values), -1

    def Enable(self, value=True):
        self._ui()
        self.enabled = bool(value)

    def Disable(self):
        self.Enable(False)

    def SetDefault(self):
        self._ui()
        self.default = True

    def SetEscapeId(self, value):
        self._ui()
        self.escape = value

    def Bind(self, *args):
        self._ui()
        self.bindings.append(args)

    def Add(self, *args):
        self._ui()

    def SetSizer(self, *args):
        self._ui()

    def SetScrollRate(self, *args):
        self._ui()

    def SetInsertionPoint(self, *args):
        self._ui()

    def SetMaxLength(self, *args):
        self._ui()

    def SetRange(self, *args):
        self._ui()

    def SetFocus(self):
        self._ui()

    def Wrap(self, *args):
        self._ui()

    def Pulse(self):
        self._ui()

    def GetPath(self):
        self._ui()
        return self.value

    def IsModal(self):
        self._ui()
        return self.modal

    def EndModal(self, result):
        self._ui()
        self.modal = False
        self.ended.append(result)

    def ShowModal(self):
        self._ui()
        self.modal = True
        assert self.wx.plans, "An unexpected native modal was opened: " + self.title
        title, result, change = self.wx.plans.popleft()
        assert self.title == title
        if change is not None:
            change(self)
        self.modal = False
        return result

    def Destroy(self):
        self._ui()
        def destroy(node):
            node.destroyed = True
            for child in node.children:
                destroy(child)
        destroy(self)


class NativeControls:
    ID_ANY, ID_CLOSE, ID_CANCEL, ID_OK, ID_YES, ID_NO = -1, 10, 11, 12, 13, 14
    DEFAULT_DIALOG_STYLE, RESIZE_BORDER, VSCROLL, TAB_TRAVERSAL = 1, 2, 4, 8
    TE_MULTILINE, TE_READONLY, TE_PASSWORD = 16, 32, 64
    LB_SINGLE, VERTICAL, HORIZONTAL, EXPAND, ALL = 128, 256, 512, 1024, 2048
    YES_NO, NO_DEFAULT, ICON_WARNING = 4096, 8192, 16384
    FD_SAVE, FD_OVERWRITE_PROMPT, FD_OPEN, FD_FILE_MUST_EXIST = 32768, 65536, 131072, 262144
    EVT_BUTTON, EVT_LISTBOX, EVT_CLOSE, EVT_MENU = object(), object(), object(), object()

    def __init__(self, events):
        self.thread = threading.get_ident()
        self.events, self.widgets, self.plans, self.timers = events, [], deque(), []

    def __getattr__(self, name):
        if name in {"Dialog", "ScrolledWindow", "TextCtrl", "ListBox", "CheckBox",
                    "Choice", "Button", "StaticText", "BoxSizer", "WrapSizer"}:
            def build(parent=None, identifier=-1, label="", **options):
                if name in {"BoxSizer", "WrapSizer"}:
                    parent = None
                identifier = options.pop("id", identifier)
                label = options.pop("label", label)
                return Widget(self, name, parent, identifier, label, **options)
            return build
        raise AttributeError(name)

    def MessageDialog(self, parent, message, caption, style):
        result = Widget(self, "MessageDialog", parent, title=caption, style=style)
        result.message = message
        return result

    def FileDialog(self, parent, message, **options):
        return Widget(self, "FileDialog", parent, title=message, **options)

    def CallAfter(self, callback, *args, **kwargs):
        self.events.put(partial(callback, *args, **kwargs))

    def IsMainThread(self):
        return threading.get_ident() == self.thread

    def GetActiveWindow(self):
        return self.frame

    def CallLater(self, delay, callback):
        timer = SimpleNamespace(stopped=False, callback=callback, delay=delay)
        timer.Stop = lambda: setattr(timer, "stopped", True)
        self.timers.append(timer)
        return timer


class ObservedExecutor(ThreadPoolExecutor):
    def __init__(self):
        super().__init__(max_workers=1)
        self.submitted = []

    def submit(self, *args, **kwargs):
        result = super().submit(*args, **kwargs)
        self.submitted.append(result)
        return result


class Harness:
    def __init__(self, root, monkeypatch):
        self.fixture = environment(root, monkeypatch)
        self.events, self.releases, self.seen = Queue(), [], 0
        self.wx = NativeControls(self.events)
        monkeypatch.setitem(sys.modules, "wx", self.wx)
        source = Path(find_spec("carr_library.ui.desktop_app").origin)
        tree = ast.parse(source.read_text(encoding="utf-8"))
        classes = [node for node in tree.body
                   if isinstance(node, ast.ClassDef) and node.name == "DesktopFrame"]
        assert len(classes) == 1
        namespace = dict(wx=self.wx, WorkspaceFrame=object,
                         __name__="carr_library.ui._voice_fixture", __package__="carr_library.ui")
        exec(compile(ast.Module(body=classes, type_ignores=[]), str(source), "exec"), namespace)
        self.executor = ObservedExecutor()
        frame = object.__new__(namespace["DesktopFrame"])
        frame.library = LibraryApp(self.fixture.library)
        frame.working = frame.busy = frame._closing = False
        frame.executor, frame.cancel_event = self.executor, threading.Event()
        frame.cancel_button = Widget(self.wx, "Button")
        frame.choice, frame.status = Widget(self.wx, "Choice"), Widget(self.wx, "TextCtrl")
        frame.book, frame.report = None, Mock()
        frame.menu_bar = Mock()
        frame.menu_bar.GetMenuCount.return_value = 2
        frame.menu_bar.FindMenu.return_value = 1
        self.wx.frame = frame
        notifications = SimpleNamespace(configure=Mock(), clear=Mock(), set_registry=Mock(),
            environment=Mock(), offer=Mock(), error="", close=Mock(), quiescent=True)
        frame.operation_progress = OperationProgress(frame, Widget(self.wx, "Gauge"),
            Widget(self.wx, "StaticText"), wx_module=self.wx, notifications=notifications,
            start_timer=False)
        self.frame = frame
        self.view = ui.VoiceProfilesDialog(frame, store=self.fixture.store)

    def plan(self, title, *, result=None, values=None, change=None):
        def apply(dialog):
            if values is not None:
                if dialog.kind == "FileDialog":
                    dialog.value = str(values)
                else:
                    descendants = []
                    def visit(node):
                        descendants.extend(node.children)
                        for child in node.children:
                            visit(child)
                    visit(dialog)
                    for label, value in values.items():
                        found = [node for node in descendants if node.name == label]
                        assert len(found) == 1, label
                        control = found[0]
                        if control.kind == "Choice":
                            control.SetSelection(control.items.index(value))
                        else:
                            control.SetValue(value)
            if change is not None:
                change(dialog)
        self.wx.plans.append((title, self.wx.ID_OK if result is None else result, apply))

    def confirm(self, title, accepted=True, change=None):
        def check(dialog):
            assert dialog.style & self.wx.NO_DEFAULT
            assert dialog.style & self.wx.YES_NO
            if change is not None:
                change(dialog)
        self.plan(title, result=self.wx.ID_YES if accepted else self.wx.ID_NO, change=check)

    def permission(self, *, name="Captured synthetic reference", consent=None, transcript=True):
        values = {**(CONSENT if consent is None else consent), "name": name, "transcript": TRANSCRIPT}
        return {label: values[key] for key, label, _, _ in ui.VoiceProfilesDialog._permission_fields(
            transcript=transcript)}

    def hold_worker(self):
        entered, release = threading.Event(), threading.Event()
        self.releases.append(release)
        def hold():
            entered.set()
            assert release.wait(30), "The fixture did not release its actual shared worker"
        ThreadPoolExecutor.submit(self.executor, hold)
        assert entered.wait(10)
        return release

    def await_worker(self, future):
        result = future.result(timeout=120)
        ThreadPoolExecutor.submit(self.executor, lambda: None).result(timeout=10)
        return result

    def drain(self):
        while True:
            try:
                callback = self.events.get_nowait()
            except Empty:
                return
            callback()

    def settle(self, *, errors=()):
        results = []
        for _ in range(30):
            if self.seen < len(self.executor.submitted):
                future = self.executor.submitted[self.seen]
                self.seen += 1
                try:
                    result = future.result(timeout=120)
                except errors as error:
                    result = error
                ThreadPoolExecutor.submit(self.executor, lambda: None).result(timeout=10)
                results.append(result)
            self.drain()
            if self.seen == len(self.executor.submitted) and self.events.empty():
                return results
        raise AssertionError("The bounded interface operation did not settle")

    def select_reference(self, identity):
        self.view.refresh()
        index = next(i for i, row in enumerate(self.view.references) if row["id"] == identity)
        self.view.reference_list.SetSelection(index)
        self.view.controls()

    def select_profile(self, row):
        self.view.refresh()
        index = next(i for i, value in enumerate(self.view.profiles)
                     if (value["id"], value["version"]) == (row["id"], row["version"]))
        self.view.profile_list.SetSelection(index)
        self.view.controls()

    def close(self):
        self.frame._closing = True
        self.view.session.cancel.set()
        for release in self.releases:
            release.set()
        self.executor.shutdown(wait=True, cancel_futures=True)
        self.view.session.closed = True
        self.frame.operation_progress.close()
        if not self.view.dialog.destroyed:
            self.view.dialog.Destroy()


@pytest.fixture
def managers(tmp_path, monkeypatch):
    opened = []
    def create(name="selected"):
        value = Harness(tmp_path / name, monkeypatch)
        opened.append(value)
        return value
    try:
        yield create
    finally:
        for value in reversed(opened):
            value.close()


@pytest.fixture
def manager(managers):
    return managers()


def test_constructor_uses_current_store_named_controls_and_close_default(manager):
    h, view = manager, manager.view
    assert isinstance(view.session, TranscriptionSession)
    assert view.store is h.fixture.store and view.session.library is h.frame.library
    assert tuple(view.buttons) == tuple(key for key, _ in ui.BUTTONS)
    keys = [label[label.index("&") + 1].casefold() for _, label in ui.BUTTONS]
    assert len(keys) == len(set(keys)) == 17
    assert ui.COMMAND_ID == "engines.voice_profiles"
    assert view.buttons["close"].default and view.dialog.escape == h.wx.ID_CLOSE
    assert all(button.name and button.bindings for button in view.buttons.values())
    assert not view.buttons["stop"].enabled and not view.buttons["activate"].enabled
    assert view.store.snapshot().references == () and view.store.snapshot().profiles == ()
    assert not h.fixture.runs and not h.executor.submitted


@pytest.mark.parametrize("outcome", ["cancel", "accept", "scope-changed"])
def test_actual_form_defaults_cancel_and_clears_passphrase(manager, outcome):
    h, view = manager, manager.view
    expected = view._capture()
    def inspect(dialog):
        children = [node for node in h.wx.widgets if node.parent is not None and node.name]
        assert any(node.default and node.id == h.wx.ID_CANCEL for node in children)
        assert dialog.escape == h.wx.ID_CANCEL
        if outcome == "scope-changed":
            h.frame.library = LibraryApp(h.fixture.root / "Other selected library")
    h.plan("Exact inert form", result=h.wx.ID_CANCEL if outcome == "cancel" else h.wx.ID_OK,
        values={"Private passphrase": "Synthetic form secret"}, change=inspect)
    call = lambda: view._form("Exact inert form", [
        ("password", "Private passphrase", "password", ""),
        ("permission", "Explicit local permission", "check", True),
        ("engine", "Exact selected backend", "choice", ("openvoice", "holos")),
    ], expected)
    if outcome == "scope-changed":
        with pytest.raises(InterruptedError, match="selected library"):
            call()
    else:
        result = call()
        assert result == (None if outcome == "cancel" else {
            "password": "Synthetic form secret", "permission": False, "engine": "openvoice"})
    password = next(node for node in h.wx.widgets if node.name == "Private passphrase")
    assert password.value == "" and password.destroyed
    assert not h.executor.submitted and not h.fixture.store.snapshot().references


@pytest.mark.parametrize("kind", ["file", "form", "confirmation"])
@pytest.mark.parametrize("change", ["selected-library", "index"])
def test_actual_modal_rechecks_current_library_and_index_before_return(manager, kind, change):
    h, view = manager, manager.view
    expected = view._capture()
    mutated = {}
    def replace_scope(dialog):
        if change == "selected-library":
            h.frame.library = LibraryApp(h.fixture.root / "Other selected library")
        else:
            mutated["row"] = h.fixture.reference(approved=False)
            mutated["snapshot"] = h.fixture.store.snapshot()
    if kind == "file":
        h.plan("Current file", values=h.fixture.source, change=replace_scope)
        action = lambda: view._file("Current file", expected)
    elif kind == "form":
        h.plan("Current form", values={"Captured name": "original"}, change=replace_scope)
        action = lambda: view._form("Current form", [("name", "Captured name", "text", "")], expected)
    else:
        h.confirm("Current confirmation", change=replace_scope)
        action = lambda: view._confirm("Current confirmation", "Current scope only", expected)
    expected_error = InterruptedError if change == "selected-library" else ValueError
    with pytest.raises(expected_error, match="selected library|Voice records changed"):
        action()
    assert h.wx.widgets[-1].destroyed or any(
        node.destroyed and node.title.startswith("Current") for node in h.wx.widgets)
    assert not h.executor.submitted and not h.fixture.runs
    if change == "index":
        assert h.fixture.store.snapshot() == mutated["snapshot"]


def test_actual_same_path_library_replacement_is_refused_after_modal(manager):
    h, view = manager, manager.view
    expected, original = view._capture(), h.fixture.library
    identity = (original.stat().st_dev, original.stat().st_ino)
    moved = original.with_name("Moved original library")
    outcome = {}
    def replace_root(dialog):
        try:
            original.rename(moved)
        except PermissionError as error:
            assert os.name == "nt" and error.winerror == 5
            outcome["denied"] = error
            raise
        original.mkdir()
        outcome["replaced"] = True
    h.confirm("Exact selected root", change=replace_root)
    try:
        view._confirm("Exact selected root", "Original selected library only", expected)
    except PermissionError as error:
        assert error is outcome["denied"]
        assert (original.stat().st_dev, original.stat().st_ino) == identity and not moved.exists()
    except ValueError as error:
        assert outcome.get("replaced") and "selected voice library changed" in str(error)
        assert (moved.stat().st_dev, moved.stat().st_ino) == identity
        assert not list(original.iterdir())
    else:
        pytest.fail("A changed or natively locked root was accepted")
    assert not h.executor.submitted and not h.fixture.runs


def test_import_captures_real_consent_and_pcm_before_shared_worker(manager):
    h, f, view = manager, manager.fixture, manager.view
    original = f.source.read_bytes()
    h.plan("Choose a permitted 16-bit PCM reference, at most 120 seconds", values=f.source)
    h.plan("Record reference permission and transcript", values=h.permission())
    h.confirm("Retain this reference?")
    release = h.hold_worker()
    view.import_reference()
    assert len(h.executor.submitted) == 1 and view.session.busy
    assert view.buttons["stop"].enabled and not view.buttons["import_reference"].enabled
    assert not f.store.snapshot().references
    for control in h.wx.widgets:
        if control.destroyed and control.name == "Exact reference transcript":
            control.value = "A later inert-control change must not enter the worker"
    release.set()
    result = h.settle()
    assert len(result) == 1
    row = f.store.snapshot().references[0]
    details = f.store.reference_details(row["id"])
    assert not row["reviewed"] and details["record"]["consent"] == CONSENT
    assert details["record"]["transcript"] == TRANSCRIPT
    assert Path(details["path"]).read_bytes() == original == f.source.read_bytes()
    assert not view.session.busy and not h.frame.working and not f.runs


def test_declined_reference_import_preserves_source_and_never_submits(manager):
    h, f = manager, manager.fixture
    before = f.source.read_bytes()
    h.plan("Choose a permitted 16-bit PCM reference, at most 120 seconds", values=f.source)
    h.plan("Record reference permission and transcript", values=h.permission())
    h.confirm("Retain this reference?", accepted=False)
    h.view.import_reference()
    assert not h.executor.submitted and not f.store.snapshot().references
    assert f.source.read_bytes() == before and not f.runs


@pytest.mark.parametrize("accepted", [False, True])
def test_reference_review_requires_the_second_explicit_action(manager, accepted):
    h, f = manager, manager.fixture
    row = f.reference(approved=False)
    h.select_reference(row["id"])
    h.confirm("Approve this exact reference?", accepted=accepted)
    h.view.review_reference()
    assert not f.store.snapshot().references[0]["reviewed"]
    results = h.settle()
    assert len(results) == (2 if accepted else 1)
    assert f.store.snapshot().references[0]["reviewed"] is accepted
    if not accepted:
        assert json.loads(h.view.details.value) == f.store.reference_details(row["id"])["record"]
    assert not f.runs


@pytest.mark.parametrize("engine", ["holos", "openvoice", "omnivoice"])
def test_real_profile_handlers_separate_pending_prepare_review_and_activation(manager, engine):
    h, f, view = manager, manager.fixture, manager.view
    reference = f.reference()
    h.select_reference(reference["id"])
    runtime = view._runtimes()[0]
    h.plan("Name a new prepared voice version", values={
        "Reviewed installed runtime": runtime.id + " — " + runtime.name,
        "Stable voice identifier (lowercase letters, digits, hyphen)": "manager-voice",
        "Voice display name": "Synthetic managed voice", "Voice version": "1.0.0",
        "Actual prepared reference backend": engine, "Exact language IDs, comma separated": "uk,en",
        "Prepared asset license": CONSENT["license"],
        "Prepared voice permitted uses and limitations": CONSENT["permitted_use"],
        "The recorded permission allows protected custom-profile export": True,
    })
    h.confirm("Create a pending voice version?")
    view.new_profile()
    h.settle()
    row = f.store.snapshot().profiles[0]
    assert row["state"] == "waiting-input" and not row["reviewed"] and not f.runs
    h.select_profile(row)
    h.plan("Choose genuine preparation input", values={
        "Input type": "Prepared assets", "Include an optional second prepared embedding": False})
    if engine != "omnivoice":
        role = "holos_profile" if engine == "holos" else "target_embedding"
        h.plan("Choose genuine prepared " + role, values=f.asset(role))
    h.confirm("Prepare this exact voice version?")
    view.prepare()
    h.settle()
    row = f.row(row)
    assert row["state"] == "candidate" and row["reviewed"] is False
    assert managed_engines(f.library) == ()
    assert [entry["operation"] for entry in f.runs] == ["prepare", "install", "activate"]
    h.select_profile(row)
    h.confirm("Approve this exact prepared version?")
    view.review_profile()
    assert not f.row(row)["reviewed"]
    assert len(h.settle()) == 2
    row = f.row(row)
    assert row["reviewed"] and row["state"] == "candidate" and managed_engines(f.library) == ()
    h.select_profile(row)
    h.confirm("Enable this reviewed voice version?")
    view.activate()
    h.settle()
    assert f.row(row)["state"] == "active" and len(managed_engines(f.library)) == 1
    assert all(entry["completed"] and not entry["path"].exists() for entry in f.runs)
    assert len(f.runs) == 3


def test_enable_cannot_bypass_real_prepared_version_review(manager):
    h, f = manager, manager.fixture
    row = f.prepared()
    h.select_profile(row)
    before = f.store.snapshot()
    h.confirm("Enable this reviewed voice version?")
    h.view.activate()
    result = h.settle(errors=(ValueError,))
    assert len(result) == 1 and "Review the exact prepared version" in str(result[0])
    assert f.store.snapshot() == before and managed_engines(f.library) == ()
    assert "Review the exact prepared version" in h.view.status.value


@pytest.mark.parametrize("reference", [True, False])
def test_revoke_and_exact_deletion_handlers_preserve_original_and_tombstones(manager, reference):
    h, f, view = manager, manager.fixture, manager.view
    original = f.source.read_bytes()
    runtime = tree_bytes(f.runtime)
    if reference:
        row = f.reference()
        h.select_reference(row["id"])
    else:
        row = f.prepared(active=True)
        h.select_profile(row)
    h.plan("Record revocation reason", values={"Reason and current permission decision": "Explicit fixture withdrawal"})
    h.confirm("Revoke this exact permission?")
    (view.revoke_reference if reference else view.revoke_profile)()
    h.settle()
    if reference:
        assert f.store.snapshot().references[0]["revoked"]
        h.select_reference(row["id"])
    else:
        assert f.row(row)["state"] == "revoked" and managed_engines(f.library) == ()
        h.select_profile(row)
    h.confirm("Delete the reviewed private data?")
    (view.delete_reference if reference else view.delete_profile)()
    assert len(h.settle()) == 2
    directory = (f.store.root / "references" / row["id"]) if reference else f.version_dir(row)
    assert not directory.exists() and f.source.read_bytes() == original and tree_bytes(f.runtime) == runtime
    if reference:
        assert f.store.snapshot().references[0]["revoked"]
    else:
        assert f.row(row)["state"] == "deleted"


@pytest.mark.parametrize("reference", [True, False])
def test_protected_transfer_handlers_keep_new_recipient_permission_inactive(managers, tmp_path, reference):
    sender, recipient = managers("sender"), managers("recipient")
    f, h = sender.fixture, sender
    row = f.reference() if reference else f.prepared(active=True)
    if reference:
        h.select_reference(row["id"])
    else:
        h.select_profile(row)
    output = tmp_path / "protected-transfer.voice"
    phrase = "Synthetic manager transfer passphrase"
    h.plan("Select protected export", values={
        "Selected data": "Reference" if reference else "Custom profile package",
        "Strong protected export passphrase": phrase, "Repeat protected export passphrase": phrase})
    h.plan("Choose a new protected export filename", values=output)
    h.confirm("Export this permitted private data?")
    h.view.export()
    h.settle()
    assert output.is_file()
    plain = tmp_path / "reviewed-plaintext.zip"
    decrypt_file(output, plain, phrase)
    digest = sha256(plain.read_bytes()).hexdigest()
    other = recipient.fixture
    if reference:
        consent = {**CONSENT, "authority": "New receiving-machine fixture permission", "export_allowed": False}
        values = recipient.permission(consent=consent, transcript=False)
        values.update({"Independently saved plaintext reference archive SHA-256": digest,
                       "Protected reference passphrase": phrase})
        recipient.plan("Choose a protected reference transfer", values=output)
        recipient.plan("Import protected reference with new local permission", values=values)
        recipient.confirm("Retain this protected reference?")
        recipient.view.protected_import()
        recipient.settle()
        imported = other.store.snapshot().references[0]
        details = other.store.reference_details(imported["id"])
        assert not imported["reviewed"] and imported["id"] != row["id"]
        assert details["record"]["consent"] == consent and details["record"]["transcript"] == TRANSCRIPT
        assert Path(details["path"]).read_bytes() == f.source.read_bytes()
    else:
        pending = other.pending(export_allowed=False)
        recipient.select_profile(pending)
        recipient.plan("Choose genuine preparation input", values={"Input type": "Protected custom package"})
        recipient.plan("Select exact custom voice package", values=output)
        recipient.plan("Review selected package identity", values={
            "Independently reviewed plaintext package SHA-256": digest,
            "Protected package passphrase": phrase})
        recipient.confirm("Prepare this exact voice version?")
        recipient.view.prepare()
        recipient.settle()
        imported = other.row(pending)
        assert imported["state"] == "candidate" and not imported["reviewed"]
        assert imported["export_allowed"] is False and imported["reference_id"] == pending["reference_id"]
        assert managed_engines(other.library) == ()
    assert output.exists()
    assert all(not node.value for manager in (sender, recipient) for node in manager.wx.widgets
               if node.kind == "TextCtrl" and node.style & manager.wx.TE_PASSWORD)


@pytest.mark.parametrize("password,repeat", [("", ""), ("One synthetic phrase", "Different phrase")])
def test_export_passphrase_failure_never_submits_or_opens_destination(manager, password, repeat):
    h, f = manager, manager.fixture
    reference = f.reference()
    h.select_reference(reference["id"])
    before = f.store.snapshot()
    h.plan("Select protected export", values={"Selected data": "Reference",
        "Strong protected export passphrase": password, "Repeat protected export passphrase": repeat})
    h.view.export()
    assert not h.executor.submitted and f.store.snapshot() == before
    assert "same strong passphrase" in h.view.status.value
    assert not any(node.kind == "FileDialog" for node in h.wx.widgets)


@pytest.mark.parametrize("selected", [False, True])
def test_record_handler_uses_only_the_explicit_current_saved_recording(manager, monkeypatch, selected):
    from carr_library.ui import recording_dialog
    h, f = manager, manager.fixture
    service = RecordingService(f.library)
    identity = "a" * 32
    path = write_pcm(service.root / (identity + ".wav"))
    options = RecordingOptions(max_seconds=1, sample_rate=24000, max_bytes=65536)
    value = {"schema": "carr-recording/1", "id": identity, "filename": path.name,
        "title": "Synthetic retained microphone-selection fixture",
        "created": "2026-11-28T00:00:00+00:00", "source": {"kind": "microphone", "backend": "dshow",
            "device_id": "b" * 64, "name": "Synthetic saved-device declaration; no capture"},
        "ffmpeg_sha256": "c" * 64, "audio": service._audio(path, options, lambda: False),
        "limits": asdict(options), "completion": "device-ended"}
    (service.root / (identity + ".json")).write_text(json.dumps(value), encoding="utf-8")
    actual = service.get(identity)
    original = path.read_bytes()
    show = Mock(return_value=actual if selected else None)
    monkeypatch.setattr(recording_dialog, "show_recording", show)
    if selected:
        h.plan("Record permission for the selected microphone take", values=h.permission())
        h.confirm("Retain selected microphone reference?")
    h.view.record()
    h.settle()
    show.assert_called_once_with(h.frame)
    assert path.read_bytes() == original and service.get(identity) == actual
    assert len(f.store.snapshot().references) == int(selected)
    if selected:
        row = f.store.snapshot().references[0]
        assert not row["reviewed"]
        assert Path(f.store.reference_details(row["id"])["path"]).read_bytes() == original
    assert not f.runs


@pytest.mark.parametrize("fault", ["index", "selection", "stop", "close"])
def test_queued_operation_rechecks_plain_current_authority_before_store_call(manager, fault):
    h, f, view = manager, manager.fixture, manager.view
    expected = view._capture()
    release = h.hold_worker()
    reached = []
    def operation(stop):
        reached.append(True)
        return f.store.import_reference(f.source, name="Never retained", transcript=TRANSCRIPT,
            consent=CONSENT, cancelled=stop)
    assert view._run("Queued real import", operation, expected=expected)
    if fault == "index":
        f.reference(approved=False)
    elif fault == "selection":
        h.frame.library = LibraryApp(f.root / "Other selected library")
    elif fault == "stop":
        view.stop()
    else:
        view.dialog.modal = True
        event = SimpleNamespace(CanVeto=lambda: True, Veto=Mock())
        view.close(event)
        event.Veto.assert_called_once()
        assert not view.session.closed and not view.dialog.ended
    before = f.store.snapshot()
    release.set()
    result = h.settle(errors=(ValueError, InterruptedError))
    assert len(result) == 1 and isinstance(result[0], (ValueError, InterruptedError))
    assert f.store.snapshot() == before and not f.runs
    assert reached == ([True] if fault in {"stop", "close"} else [])
    if fault in {"selection", "close"}:
        assert view.session.closed
    if fault == "close":
        assert view.dialog.ended == [h.wx.ID_CLOSE]


@pytest.mark.parametrize("arrival", ["ordinary", "close", "changed-library"])
def test_actual_finished_worker_waits_for_ui_delivery_and_discards_stale_result(manager, arrival):
    h, view = manager, manager.view
    done = Mock()
    release = h.hold_worker()
    assert view._run("Actual shared result", lambda stop: {"status": "complete"},
        expected=view._capture(), done=done)
    future = h.executor.submitted[-1]
    release.set()
    assert h.await_worker(future) == {"status": "complete"}
    assert not done.called and view.session.busy
    if arrival == "close":
        view.dialog.modal = True
        event = SimpleNamespace(CanVeto=lambda: True, Veto=Mock())
        view.close(event)
        assert not view.session.closed
        event.Veto.assert_called_once()
    elif arrival == "changed-library":
        h.frame.library = LibraryApp(h.fixture.root / "Other selected library")
    h.settle()
    assert done.call_count == int(arrival == "ordinary")
    assert view.session.closed is (arrival != "ordinary")
    assert not view.session.busy
    if arrival == "ordinary":
        assert not h.frame.working
    elif arrival == "close":
        assert view.dialog.ended == [h.wx.ID_CLOSE]


def test_original_store_error_survives_actual_worker_and_keeps_the_manager_open(manager):
    h, view = manager, manager.view
    original = RuntimeError("Original controlled store refusal")
    def operation(stop):
        assert threading.get_ident() != h.wx.thread
        raise original
    assert view._run("Real failed operation", operation, expected=view._capture())
    result = h.settle(errors=(RuntimeError,))
    assert result == [original] and result[0] is original
    assert not view.session.busy and not view.session.closed and not h.frame.working
    assert "Original controlled store refusal" in view.status.value
    assert not h.fixture.store.snapshot().references


@pytest.mark.parametrize("outcome", ["complete", "stop", "output-error"])
def test_preview_holds_exact_reference_and_releases_real_lease_after_output(manager, monkeypatch, outcome):
    h, f = manager, manager.fixture
    row = f.reference()
    path = Path(f.store.reference_details(row["id"])["path"])
    original = path.read_bytes()
    released, closed, readers = [], [], []
    real_reader = jobs.verified_reader
    from contextlib import contextmanager
    @contextmanager
    def observed(*args, **kwargs):
        with real_reader(*args, **kwargs) as stream:
            readers.append(stream)
            yield stream
    monkeypatch.setattr(jobs, "verified_reader", observed)
    class Player:
        def play(self, selected):
            assert selected == path
            assert any(not stream.closed for stream in readers)
            with pytest.raises(RuntimeError, match="active preview owner"):
                with f.store.reference_lock(row["id"]):
                    pass
        def status(self):
            return SimpleNamespace(state="error" if outcome == "output-error" else "completed",
                                   error="Controlled output failure")
        def close(self):
            assert any(not stream.closed for stream in readers)
            closed.append(True)
    monkeypatch.setattr(ui, "WavePlayer", Player)
    stopped = {"value": False}
    if outcome == "stop":
        original_play = Player.play
        def play(self, selected):
            original_play(self, selected)
            stopped["value"] = True
        monkeypatch.setattr(Player, "play", play)
    quiet = SimpleNamespace(close=lambda: released.append(True))
    if outcome == "complete":
        result = ui.preview_reference(f.store, row["id"], cancelled=lambda: stopped["value"], quiet=quiet)
        assert result["reference_id"] == row["id"] and result["preview"] == "completed"
    else:
        error_type = InterruptedError if outcome == "stop" else RuntimeError
        with pytest.raises(error_type, match="cancelled|Controlled output failure"):
            ui.preview_reference(f.store, row["id"], cancelled=lambda: stopped["value"], quiet=quiet)
    assert closed == [True] and released == [True] and all(stream.closed for stream in readers)
    assert path.read_bytes() == original
    with f.store.reference_lock(row["id"]):
        pass


def test_preview_pending_output_retains_reader_quiet_and_lease_until_real_cleanup(manager, monkeypatch):
    from carr_library.audio import cleanup
    h, f = manager, manager.fixture
    row = f.reference()
    ready, released, callbacks_done = threading.Event(), [], threading.Event()
    class Player:
        def play(self, path):
            pass
        def status(self):
            return SimpleNamespace(state="completed", error="")
        def close(self):
            if not ready.is_set():
                raise RuntimeError("Controlled output remains owned")
    monkeypatch.setattr(ui, "WavePlayer", Player)
    quiet = SimpleNamespace(close=lambda: released.append(True))
    pending = None
    try:
        with pytest.raises(AudioCleanupPending) as caught:
            ui.preview_reference(f.store, row["id"], cancelled=lambda: False, quiet=quiet)
        pending = caught.value
        assert not pending.cleanup_owner.quiescent_event.is_set() and not released
        with pytest.raises(RuntimeError, match="active preview owner"):
            with f.store.reference_lock(row["id"]):
                pass
        pending.cleanup_owner.add_quiescent_callback(callbacks_done.set)
    finally:
        ready.set()
        if pending is not None:
            assert callbacks_done.wait(10), "The actual cleanup owner did not release its callbacks"
    assert released == [True]
    with f.store.reference_lock(row["id"]):
        pass
    assert pending.cleanup_owner not in cleanup._RETAINED


@pytest.mark.parametrize("quiet", [True, False])
def test_listen_uses_existing_progress_quiet_request_and_stop_revokes_wait(manager, monkeypatch, quiet):
    h, f = manager, manager.fixture
    row = f.reference()
    h.select_reference(row["id"])
    h.frame.operation_progress.notifications.quiescent = quiet
    played = []
    class Player:
        def play(self, path):
            played.append(path)
        def status(self):
            return SimpleNamespace(state="completed", error="")
        def close(self):
            pass
    monkeypatch.setattr(ui, "WavePlayer", Player)
    h.view.listen()
    if quiet:
        h.settle()
        assert len(played) == 1 and len(h.executor.submitted) == 1
        assert not h.frame.operation_progress._holds
    else:
        assert not played and not h.executor.submitted
        assert h.view.media_request is not None and h.frame.operation_progress._holds
        h.view.stop()
        assert h.view.media_request is None and not h.frame.operation_progress._holds
        assert all(timer.stopped for timer in h.wx.timers)
        assert not h.frame.operation_progress._requests


@pytest.mark.parametrize("state", ["working", "closing"])
def test_registered_manager_command_refuses_busy_or_closed_host(manager, monkeypatch, state):
    from carr_library.ui import engine_settings, keyboard_settings
    h, frame = manager, manager.frame
    menu = SimpleNamespace(items=[])
    def append(identifier, label):
        item = SimpleNamespace(identifier=100 + len(menu.items), label=label)
        menu.items.append(item)
        return item
    menu.Append = append
    frame.menu_bar = SimpleNamespace(GetMenuCount=lambda: 1,
        GetMenuLabel=lambda index: "&Tools", GetMenu=lambda index: menu)
    frame.Bind = Mock()
    registered = Mock()
    shown = Mock()
    monkeypatch.setattr(keyboard_settings, "register_menu_command", registered)
    monkeypatch.setattr(ui, "show_voice_profiles", shown)
    engine_settings.install_engine_settings_actions(frame)
    assert [call.args[1].command_id for call in registered.call_args_list] == [
        "engines.local", "engines.voice_profiles"]
    setattr(frame, "working" if state == "working" else "_closing", True)
    frame.voice_profile_actions()
    shown.assert_not_called()
    assert len(menu.items) == 2
    if state == "working":
        assert "Finish or stop" in frame.report.call_args.args[0]


def test_constructor_failure_destroys_its_owned_dialog(manager, monkeypatch):
    h = manager
    original = RuntimeError("Controlled native construction failure")
    def build(self):
        raise original
    monkeypatch.setattr(ui.VoiceProfilesDialog, "_build", build)
    with pytest.raises(RuntimeError) as caught:
        ui.VoiceProfilesDialog(h.frame, store=h.fixture.store)
    assert caught.value is original and h.wx.widgets[-1].destroyed
