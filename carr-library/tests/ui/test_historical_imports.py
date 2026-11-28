"""Actual Import Center handlers, held threads and current historical services.

The minimal peer/chooser objects model only the native boundary; these are
common source/installed contract tests, not an assertion of native wx behavior.
The first case also uses real restored archives, the current adoption service,
request writer and isolated importer. Remaining cases isolate UI ownership.
"""
import ast
from contextlib import nullcontext
from copy import deepcopy
import inspect
from pathlib import Path
import sys
from threading import Event, Thread, get_ident
from types import SimpleNamespace

import pytest

from carr_library.extract.page_ocr import Config
from carr_library.ingest.historical_adoption import (
    HistoricalAdoption, HistoricalImportItem, HistoricalImportReview,
)
from carr_library.ingest.source_profiles import OriginalTextProfile, LargeTextProfile, PdfProfile
from carr_library.ingest.worker import load_request
from carr_library.ui import historical_imports as ui
from carr_library.ui.import_center import ImportCenterActions, show_import_center


class Control:
    def __init__(self, center, value=""):
        self.center, self.value, self.enabled, self.calls = center, value, True, []

    def check(self):
        assert get_ident() == self.center.main_thread, "A worker touched a native peer."
        assert self.center.peer and not self.center.deleting, "A dead control was accessed."

    def GetValue(self):
        self.check()
        return self.value

    def SetValue(self, value):
        self.check()
        self.calls.append(("value", value))
        self.value = value

    def Enable(self):
        self.check()
        self.calls.append(("enable",))
        self.enabled = True

    def Disable(self):
        self.check()
        self.calls.append(("disable",))
        self.enabled = False

    def SetFocus(self):
        self.check()
        self.calls.append(("focus",))


class Frame:
    """The actual None-admission shape with a real retained worker and delivery."""
    def __init__(self, library):
        self.library, self.working, self._closing = library, False, False
        self.cancel_event = Event()
        self.jobs = []
        self.next_start = None

    def run_job(self, title, operation, done, *, failed):
        assert not self.working
        self.working = True
        self.cancel_event.clear()
        started = self.next_start or Event()
        if self.next_start is None:
            started.set()
        self.next_start = None
        job = SimpleNamespace(title=title, operation=operation, done=done, failed=failed,
            start=started, returned=Event(), release=Event(), value=None, error=None)
        def execute():
            try:
                assert job.start.wait(90), "Test did not release the admitted worker."
                job.value = operation()
            except BaseException as exc:
                job.error = exc
            finally:
                job.returned.set()
                assert job.release.wait(90), "Test did not settle its returned worker."
        job.thread = Thread(target=execute, name="historical-import-contract-worker")
        self.jobs.append(job)
        job.thread.start()
        return None

    def ready(self, index=-1):
        job = self.jobs[index]
        assert job.returned.wait(90), "The genuine operation did not return."
        return job

    def deliver(self, index=-1):
        job = self.ready(index)
        job.release.set()
        job.thread.join(5)
        assert not job.thread.is_alive()
        self.working = False
        if job.error is None:
            job.done(job.value)
        else:
            job.failed(job.error)
        return job

    def settle_all(self):
        for job in self.jobs:
            job.start.set()
            job.release.set()
        for job in self.jobs:
            job.thread.join(90)
            assert not job.thread.is_alive(), "A test retained an actual worker."


class Center(ImportCenterActions):
    def __init__(self, library, workspace):
        self.main_thread = get_ident()
        self.peer, self.deleting = True, False
        self._native_id = 7081
        self._destroy_requested = self._destroy_observed = False
        self.native_destroy_calls = 0
        self.frame = Frame(library)
        self.library, self.workspace = library, workspace
        self.closed = self.busy = False
        self.batch = None
        self.status, self.cancel = Control(self), Control(self)
        self.large_mib, self.large_timeout = Control(self, 2), Control(self, 60)
        self.ocr_config = Config(languages="eng")
        self.mutable = [self.large_mib, self.large_timeout]
        self.continue_folder = None

    def __bool__(self):
        assert get_ident() == self.main_thread, "A worker queried a native peer."
        return self.peer

    def IsBeingDeleted(self):
        assert get_ident() == self.main_thread, "A worker queried a native peer."
        return self.deleting

    def Destroy(self):
        # Boundary double models wx's permitted deferred native deletion.
        self.native_destroy_calls += 1
        self.deleting = True
        return True


def native_center_class():
    """Execute the exact current native owner's two lifetime methods."""
    module = ast.parse(inspect.getsource(show_import_center))
    definition = next(node for node in ast.walk(module)
                      if isinstance(node, ast.ClassDef) and node.name == "ImportCenter")
    methods = [deepcopy(node) for node in definition.body
               if isinstance(node, ast.FunctionDef) and node.name in ("Destroy", "_native_destroyed")]
    assert len(methods) == 2
    wrapper = ast.Module(body=[ast.ClassDef(name="NativeCenter", bases=[ast.Name(id="Center", ctx=ast.Load())],
        keywords=[], body=methods, decorator_list=[])], type_ignores=[])
    namespace = {"Center": Center}
    exec(compile(ast.fix_missing_locations(wrapper), inspect.getsourcefile(show_import_center), "exec"),
         namespace)
    return namespace["NativeCenter"]


class Owner:
    """Typed protocol boundary, never a substitute for real archive validation."""
    def __init__(self, workspace):
        self.item = HistoricalImportItem("a"*64, "import-requests/"+"b"*32+".json", None,
            "b"*32, workspace, "Retained title", "pending", "text/plain", 80)
        self.review_value = HistoricalImportReview('{"action":"prepare-separate-current-request"}', "c"*64)
        self.adoption = HistoricalAdoption("d"*32, "pending", "{}")
        self.calls, self.callbacks = [], []

    def stop(self, cancelled):
        self.callbacks.append(cancelled)
        if cancelled():
            raise InterruptedError("The held historical operation was cancelled.")

    def list_saved(self, *, cancelled):
        self.stop(cancelled)
        self.calls.append(("list",))
        return (self.item,)

    def review(self, item, *, source_profile, config, cancelled):
        self.stop(cancelled)
        assert item is self.item
        self.calls.append(("review", source_profile, config))
        return self.review_value

    def adopt(self, review, *, acknowledge_new_request, cancelled):
        self.stop(cancelled)
        assert review is self.review_value and acknowledge_new_request is True
        self.calls.append(("adopt",))
        return self.adoption


@pytest.fixture
def view(tmp_path, monkeypatch):
    workspace = "selected-workspace"
    owner = Owner(workspace)
    reads, resumes = [], []
    library = SimpleNamespace(root=tmp_path / "library")
    def read(scope):
        assert scope == workspace
        reads.append(library.root)
        return nullcontext(None)
    def resume(scope, request, *, timeout, cancelled):
        assert scope == workspace
        if cancelled():
            raise InterruptedError("Cancelled before current resume.")
        resumes.append((scope, request, timeout, cancelled))
        return {"state": "complete", "message": "Actual owner protocol returned."}
    library.read = read
    library.historical_imports = lambda scope: owner if scope == workspace else None
    library.resume_import = resume
    value = native_center_class()(library, workspace)
    value.owner, value.reads, value.resumes = owner, reads, resumes
    value.choices, value.acknowledgements = [], []
    def choose(center, caption, message, options):
        assert center is value and not center.closed
        value.choices.append((caption, tuple(options)))
        return 0
    def acknowledge(center, review):
        assert center is value and review is owner.review_value
        value.acknowledgements.append(review)
        return True
    monkeypatch.setattr(ui, "_choice", choose)
    monkeypatch.setattr(ui, "_acknowledge", acknowledge)
    yield value
    value.frame.settle_all()


def prepare(view):
    ui.review_archived_imports(view)
    assert len(view.frame.jobs) == 1
    view.frame.deliver(0)
    assert len(view.frame.jobs) == 2
    view.frame.deliver(1)
    assert len(view.frame.jobs) == 3
    view.frame.deliver(2)
    assert view._historical_request == (
        view.library, view.workspace, view.library.root, view.owner.adoption.request_id)
    assert view.resumes == []


def test_real_restored_archive_requires_separate_prepare_and_run_actions(tmp_path, monkeypatch):
    from tests.ingest.test_historical_adoption import restored_fixture, bytes_map, quote
    value = restored_fixture(tmp_path)
    center = native_center_class()(value.app, value.workspace)
    old = bytes_map(value.archive)
    choices, reviews = [], []
    def choose(owner, caption, message, options):
        assert owner is center
        choices.append(caption)
        return 0
    def acknowledge(owner, review):
        assert owner is center
        reviews.append(review)
        return True
    monkeypatch.setattr(ui, "_choice", choose)
    monkeypatch.setattr(ui, "_acknowledge", acknowledge)
    try:
        ui.review_archived_imports(center)
        assert len(center.frame.jobs) == 1
        center.frame.deliver(0)
        center.frame.deliver(1)
        prepared_job = center.frame.ready(2)
        assert prepared_job.error is None and prepared_job.value.prepared
        # Cancel only after actual preparation returned; it must not erase the
        # durable acknowledgement, start a worker, or mutate archived evidence.
        center.cancel_operation()
        center.frame.deliver(2)
        request = center._historical_request[3]
        assert request == prepared_job.value.request_id and request != value.request_id
        assert load_request(value.app.root, request)["state"] == "pending"
        assert not (value.app.root / "imports.sqlite").exists()
        assert len(reviews) == 1 and len(choices) == 2
        assert bytes_map(value.archive) == old
        ui.run_prepared_request(center)
        assert len(center.frame.jobs) == 4
        result = center.frame.deliver(3)
        assert result.error is None and result.value["state"] == "complete"
        assert load_request(value.app.root, request)["state"] == "complete"
        quote(value.app, value.workspace)
        assert bytes_map(value.archive) == old
        assert "historical journal remains unchanged" in center.status.value
    finally:
        center.frame.settle_all()
        assert value.app.close_search()


def test_exact_current_choices_are_captured_and_run_is_separate(view):
    ui.review_archived_imports(view)
    view.frame.deliver(0)
    view.frame.ready(1)
    view.large_mib.value = 4096
    view.ocr_config = Config(languages="ukr")
    view.frame.deliver(1)
    view.frame.deliver(2)
    call = next(call for call in view.owner.calls if call[0] == "review")
    assert call[1] == OriginalTextProfile(2*1024**2)
    assert call[2] == Config(languages="eng")
    assert view.resumes == []
    ui.run_prepared_request(view)
    view.large_timeout.value = 7200
    view.frame.deliver()
    assert view.resumes[0][:3] == (view.workspace, "d"*32, 60)
    assert len(view.frame.jobs) == 4


@pytest.mark.parametrize("phase", ["list", "review"])
def test_private_cancel_after_return_blocks_next_modal_even_if_shared_event_is_cleared(view, phase):
    ui.review_archived_imports(view)
    if phase == "review":
        view.frame.deliver(0)
    job = view.frame.ready()
    before = (len(view.choices), len(view.acknowledgements), len(view.frame.jobs))
    view.cancel_operation()
    assert view._historical_cancel.is_set()
    view.frame.cancel_event.clear()
    view.frame.deliver()
    assert (len(view.choices), len(view.acknowledgements), len(view.frame.jobs)) == before
    assert not any(call[0] == "adopt" for call in view.owner.calls)
    assert not hasattr(view, "_historical_request")
    assert not view.busy and "cancelled" in view.status.value.lower()
    job.done(job.value)
    assert (len(view.choices), len(view.acknowledgements), len(view.frame.jobs)) == before


@pytest.mark.parametrize("phase", ["list", "review", "prepare"])
def test_real_returned_worker_is_retained_until_direct_native_destruction_settles(view, phase):
    ui.review_archived_imports(view)
    if phase in ("review", "prepare"):
        view.frame.deliver(0)
    if phase == "prepare":
        view.frame.deliver(1)
    job = view.frame.ready()
    assert job.thread.is_alive()
    before = tuple(tuple(control.calls) for control in (*view.mutable, view.cancel, view.status))
    assert view.Destroy() is True
    assert view.closed and view.deleting and view._historical_cancel.is_set()
    assert job.thread.is_alive() and view.native_destroy_calls == 1
    assert view.Destroy() is False and view.native_destroy_calls == 1
    view.frame.deliver()
    job.done(job.value)
    job.failed(ValueError("late result"))
    assert not job.thread.is_alive()
    assert tuple(tuple(control.calls) for control in (*view.mutable, view.cancel, view.status)) == before


def test_cached_native_destroy_event_ignores_child_then_withdraws_exact_owner(view):
    ui.review_archived_imports(view)
    job = view.frame.ready()
    skipped = []
    view._native_destroyed(SimpleNamespace(GetId=lambda: view._native_id+1,
                                          Skip=lambda: skipped.append("child")))
    assert not view.closed and not view._historical_cancel.is_set()
    before = tuple(view.status.calls)
    view.peer = False
    view._native_destroyed(SimpleNamespace(GetId=lambda: view._native_id,
                                          Skip=lambda: skipped.append("owner")))
    assert view.closed and view._destroy_observed and view._historical_cancel.is_set()
    view.frame.deliver()
    job.done(job.value)
    assert tuple(view.status.calls) == before and skipped == ["child", "owner"]
    assert view.Destroy() is False and view.native_destroy_calls == 0


@pytest.mark.parametrize("change", ["library", "root", "workspace", "controller"])
def test_genuine_returned_list_cannot_open_a_modal_after_owner_changes(view, change, tmp_path):
    ui.review_archived_imports(view)
    view.frame.ready()
    prior_reads = len(view.reads)
    if change == "library":
        view.frame.library = object()
    elif change == "root":
        view.library.root = tmp_path / "other-library"
    elif change == "workspace":
        view.workspace = "different-workspace"
    else:
        view._historical_owner = object()
    view.frame.deliver()
    assert view.choices == [] and view.acknowledgements == []
    assert len(view.frame.jobs) == 1 and not hasattr(view, "_historical_request")
    assert len(view.reads) == prior_reads + (change == "controller")


@pytest.mark.parametrize("change", ["root", "workspace", "library"])
def test_prepared_handle_cannot_resume_after_scope_rebind(view, change, tmp_path):
    prepare(view)
    if change == "root":
        view.library.root = tmp_path / "rebound-library"
    elif change == "workspace":
        view.workspace = "different-workspace"
    else:
        view.frame.library = object()
    ui.run_prepared_request(view)
    assert len(view.frame.jobs) == 3 and view.resumes == []


def test_same_object_root_rebind_after_admission_refuses_before_current_resume(view, tmp_path):
    prepare(view)
    release = Event()
    view.frame.next_start = release
    ui.run_prepared_request(view)
    job = view.frame.jobs[-1]
    assert not job.returned.is_set()
    view.library.root = tmp_path / "replacement-root"
    release.set()
    view.frame.deliver()
    assert isinstance(job.error, InterruptedError)
    assert view.resumes == []
    assert "library folder changed" in view.status.value


def test_completed_prepare_after_cancel_is_acknowledged_without_automatic_run(view):
    ui.review_archived_imports(view)
    view.frame.deliver(0)
    view.frame.deliver(1)
    view.frame.ready(2)
    view.cancel_operation()
    view.frame.deliver(2)
    assert view._historical_request[3] == view.owner.adoption.request_id
    assert len(view.frame.jobs) == 3 and view.resumes == []
    assert "Run prepared request" in view.status.value


def test_explicit_review_refusal_never_prepares_or_starts_a_request(view, monkeypatch):
    monkeypatch.setattr(ui, "_acknowledge", lambda *args: False)
    ui.review_archived_imports(view)
    view.frame.deliver(0)
    view.frame.deliver(1)
    assert len(view.frame.jobs) == 2
    assert not any(call[0] == "adopt" for call in view.owner.calls)
    assert view.resumes == [] and not hasattr(view, "_historical_request")


@pytest.mark.parametrize("value", [0, 4097, True])
def test_invalid_current_profile_is_not_reinterpreted_as_a_historical_budget(view, value):
    view.large_mib.value = value
    ui.review_archived_imports(view)
    view.frame.deliver()
    assert len(view.frame.jobs) == 1
    assert not any(call[0] in ("review", "adopt") for call in view.owner.calls)


@pytest.mark.parametrize("value", [0, 29, 7201, True])
def test_invalid_current_worker_deadline_never_admits_run(view, value):
    prepare(view)
    view.large_timeout.value = value
    ui.run_prepared_request(view)
    assert len(view.frame.jobs) == 3 and view.resumes == []


@pytest.mark.parametrize("mime,selection,expected", [
    ("text/plain", 1, LargeTextProfile), ("application/pdf", 0, PdfProfile)])
def test_explicit_profile_chooser_uses_current_typed_contract(view, monkeypatch, mime, selection, expected):
    item = SimpleNamespace(mime=mime)
    monkeypatch.setattr(ui, "_choice", lambda *args: selection)
    assert ui._profile(view, item) == expected(2*1024**2)


def test_genuine_choice_handler_never_reads_result_after_parent_withdrawal(view, monkeypatch):
    reads = []
    class Dialog:
        def ShowModal(self):
            view.Destroy()
            return 1
        def IsBeingDeleted(self):
            return False
        def GetSelection(self):
            reads.append("selection")
            return 0
        def Destroy(self):
            reads.append("cleanup")
    monkeypatch.setitem(sys.modules, "wx", SimpleNamespace(
        ID_OK=1, SingleChoiceDialog=lambda *args: Dialog()))
    # The fixture replaces this native boundary elsewhere; invoke the exact
    # committed function through its source module's saved original below.
    with pytest.raises(ValueError, match="library folder changed"):
        ACTUAL_CHOICE(view, "Retained imports", "Choose one", ["one"])
    assert reads == ["cleanup"]


ACTUAL_CHOICE = ui._choice
