"""Current search handlers through the real shared executor and LibraryApp.

Only wx widgets/event delivery are inert. SQLite, retained originals, indexing,
the operation-progress binding, Futures and the shared run_job body are real.
These controls do not qualify native wx, keyboard input, MiniLM, or NVDA.
"""
import ast
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
from importlib.util import find_spec
from pathlib import Path
from queue import Empty, Queue
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.application import LibraryApp
from carr_library.ui.operation_progress import OperationProgress
from carr_library.ui.search_model import Hit, SearchModel


class Control:
    def __init__(self, value="", selection=0):
        self.value, self.selection = value, selection
        self.thread = threading.get_ident()
        self.history, self.reads = [], []
        self.enabled, self.focused = True, False

    def _ui(self):
        assert threading.get_ident() == self.thread, "Worker touched a native-control boundary"

    def GetValue(self):
        self._ui()
        self.reads.append("value")
        return self.value

    def GetSelection(self):
        self._ui()
        self.reads.append("selection")
        return self.selection

    def ChangeValue(self, value):
        self._ui()
        self.value = value
        self.history.append(value)

    SetValue = ChangeValue

    def SetInsertionPoint(self, value):
        self._ui()

    def SetFocus(self):
        self._ui()
        self.focused = True

    def Enable(self, enabled=True):
        self._ui()
        self.enabled = bool(enabled)

    def Disable(self):
        self.Enable(False)


class ObservedExecutor(ThreadPoolExecutor):
    def __init__(self):
        super().__init__(max_workers=1)
        self.submitted = []

    def submit(self, *args, **kwargs):
        future = super().submit(*args, **kwargs)
        self.submitted.append(future)
        return future


class Harness:
    def __init__(self, root):
        self.main_thread = threading.get_ident()
        self.events, self.releases = Queue(), []
        self.wx = SimpleNamespace(CallAfter=self.events.put, YES=1, YES_NO=2,
            NO_DEFAULT=4, ICON_QUESTION=8, MessageBox=Mock(return_value=0))
        origin = Path(find_spec("carr_library.ui.desktop_app").origin)
        tree = ast.parse(origin.read_text(encoding="utf-8"))
        nodes = [node for node in tree.body if isinstance(node, ast.ClassDef)
                 and node.name in ("DesktopFrame", "DesktopSearchPanel")]
        assert len(nodes) == 2
        environment = dict(wx=self.wx, WorkspaceFrame=object, PagedSearchPanel=object,
                           Hit=Hit, __name__="carr_library.ui._indexed_test",
                           __package__="carr_library.ui")
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(origin), "exec"), environment)
        self.app = LibraryApp(root)
        self.workspace = self.app.create_workspace("Real indexed interface scope")
        self.texts = tuple("Railway original segment " + str(i) for i in range(35))
        assert self.app.add_text(self.workspace, "Selected source",
                                 "\f".join(self.texts))["state"] == "complete"
        self.executor = ObservedExecutor()
        frame = object.__new__(environment["DesktopFrame"])
        frame.working = frame.busy = frame._closing = False
        frame.library, frame.executor = self.app, self.executor
        frame.cancel_event = threading.Event()
        frame.cancel_button, frame.choice, frame.status = Control(), Control(), Control()
        frame.book, frame.report = None, Mock()
        frame.menu_bar = Mock()
        frame.menu_bar.GetMenuCount.return_value = 2
        frame.menu_bar.FindMenu.return_value = 1
        notifications = SimpleNamespace(configure=Mock(), clear=Mock(), set_registry=Mock(),
            environment=Mock(), offer=Mock(), error="", close=Mock(), quiescent=True)
        frame.operation_progress = OperationProgress(frame, Mock(), Mock(),
            wx_module=SimpleNamespace(GetActiveWindow=lambda: frame),
            notifications=notifications, start_timer=False)
        panel = object.__new__(environment["DesktopSearchPanel"])
        panel.frame = frame
        panel.bound_library, panel.bound_workspace, panel.bound_topic = self.app, self.workspace, None
        panel.model = SearchModel()
        panel.model.set_workspace(self.workspace)
        panel.query, panel.retrieval = Control("Railway"), Control(selection=6)
        panel.result_mode, panel.collection = Control(selection=0), Control(selection=0)
        panel.collection_ids = [None]
        panel.filters = {name: Control() for name in ("title", "author", "language", "edition")}
        panel.results, panel._context_epoch = {}, 0
        panel.grid, panel._refresh_details = Mock(), Mock()
        panel.details, panel.status = Control(), Control()
        panel.previous_search_page, panel.next_search_page = Control(), Control()
        self.frame, self.panel = frame, panel

    def hold_worker(self):
        entered, release = threading.Event(), threading.Event()
        self.releases.append(release)
        def held():
            entered.set()
            assert release.wait(20), "The test did not release its actual worker"
        self.executor.submit(held)
        assert entered.wait(10)
        return release

    def start(self, handler, *args, **kwargs):
        before = len(self.executor.submitted)
        handler(*args, **kwargs)
        assert len(self.executor.submitted) == before + 1
        return self.executor.submitted[-1]

    def await_worker(self, future, error=None):
        if error is None:
            result = future.result(timeout=30)
        else:
            with pytest.raises(error) as caught:
                future.result(timeout=30)
            result = caught.value
        # The same single worker runs done callbacks before taking this barrier.
        self.executor.submit(lambda: None).result(timeout=10)
        return result

    def drain(self):
        while True:
            try:
                callback = self.events.get_nowait()
            except Empty:
                return
            callback()

    def finish(self, future, error=None):
        result = self.await_worker(future, error)
        self.drain()
        return result

    def close(self):
        self.frame._closing = True
        for event in self.releases:
            event.set()
        self.executor.shutdown(wait=True, cancel_futures=True)
        self.frame.operation_progress.close()


@pytest.fixture
def ui(tmp_path):
    value = Harness(tmp_path / "actual selected library")
    try:
        yield value
    finally:
        value.close()


def retained(app):
    return {path.name: sha256(path.read_bytes()).hexdigest()
            for path in app.assets_dir.glob("*.txt")}


def prepare_direct(ui):
    for _ in range(20):
        status = ui.app.index_search_scope(ui.workspace, page_budget=17)
        if status.complete:
            return status
    raise AssertionError("Real finite source preparation did not complete")


def test_prepare_uses_shared_worker_captured_filters_and_bound_real_checkpoints(ui, monkeypatch):
    original = ui.app.index_search_scope
    calls, committed, threads = [], [], []
    def observed(workspace, **options):
        calls.append(dict(options))
        threads.append(threading.get_ident())
        progress = options["on_progress"]
        def delivered(status):
            progress(status)
            committed.append(status)
            event = ui.frame.operation_progress.event
            assert event.completed == status.indexed_pages and event.total == 35
        options["on_progress"] = delivered
        return original(workspace, **options)
    monkeypatch.setattr(ui.app, "index_search_scope", observed)
    before = retained(ui.app)
    release = ui.hold_worker()
    future = ui.start(ui.panel.on_prepare_index)
    assert ui.frame.working and ui.frame.busy and not ui.frame.choice.enabled
    ui.panel.filters["title"].value = "A later control value must not enter the worker"
    release.set()
    result = ui.finish(future)
    assert result.complete and result.indexed_pages == result.total_pages == 35
    assert [row.indexed_pages for row in committed] == [32, 35]
    assert [row["expected_generation"] for row in calls] == [None, result.generation]
    assert all(0 < row["timeout"] <= 60 and row["title"] is None
               and row["semantic"] is False for row in calls)
    assert all(thread != ui.main_thread for thread in threads)
    assert len(set(row.generation for row in committed)) == 1
    assert not ui.frame.working and not ui.frame.busy and ui.frame.choice.enabled
    assert ui.frame.operation_progress.event.state == "complete"
    assert ui.frame.operation_progress.event.percent == 100
    assert "35 of 35" in ui.panel.status.value and "complete" in ui.panel.status.value
    assert retained(ui.app) == before


@pytest.mark.parametrize("change", ["epoch", "workspace", "library", "closing", "cancel"])
def test_queued_prepare_revokes_before_any_real_index_admission(ui, tmp_path, change):
    before = retained(ui.app)
    release = ui.hold_worker()
    future = ui.start(ui.panel.on_prepare_index)
    if change == "epoch":
        ui.panel.on_options_changed()
    elif change == "workspace":
        ui.panel.model.set_workspace("not-the-reviewed-workspace")
    elif change == "library":
        ui.frame.library = LibraryApp(tmp_path / "replacement library")
    elif change == "closing":
        ui.frame._closing = True
    else:
        ui.frame.cancel_event.set()
    status_before = tuple(ui.panel.status.history)
    release.set()
    ui.finish(future, InterruptedError)
    assert not (ui.app.root / "search-index").exists() and retained(ui.app) == before
    if change != "cancel":
        assert tuple(ui.panel.status.history) == status_before
    else:
        assert "cancelled" in ui.panel.status.value.lower()


@pytest.mark.parametrize("failure", ["cancel", "observer"])
def test_real_committed_checkpoint_survives_stop_and_displays_its_count(ui, monkeypatch, failure):
    original = ui.app.index_search_scope
    stop = RuntimeError("Original checkpoint observer failure")
    seen = []
    def observed(workspace, **options):
        progress = options["on_progress"]
        def delivered(status):
            progress(status)
            seen.append(status)
            if failure == "cancel":
                ui.frame.cancel_event.set()
            else:
                raise stop
        options["on_progress"] = delivered
        return original(workspace, **options)
    monkeypatch.setattr(ui.app, "index_search_scope", observed)
    future = ui.start(ui.panel.on_prepare_index)
    error = ui.finish(future, TimeoutError if failure == "cancel" else RuntimeError)
    if failure == "observer":
        assert error is stop
    assert len(seen) == 1 and seen[0].indexed_pages == 32 and not seen[0].complete
    assert "32 of 35" in ui.panel.status.value and "committed checkpoint" in ui.panel.status.value
    assert not ui.frame.working and ui.frame.choice.enabled
    reopened = LibraryApp(ui.app.root)
    resumed = reopened.index_search_scope(ui.workspace, expected_generation=seen[0].generation)
    assert resumed.complete and resumed.indexed_pages == 35
    assert resumed.generation == seen[0].generation


@pytest.mark.parametrize("change", ["epoch", "library", "closing"])
def test_completed_worker_cannot_deliver_to_revoked_presentation(ui, tmp_path, change):
    future = ui.start(ui.panel.on_prepare_index)
    result = ui.await_worker(future)
    assert result.complete and not ui.events.empty()
    if change == "epoch":
        ui.panel.on_options_changed()
    elif change == "library":
        ui.frame.library = LibraryApp(tmp_path / "new presentation library")
    else:
        ui.frame._closing = True
    before = tuple(ui.panel.status.history)
    ui.drain()
    assert tuple(ui.panel.status.history) == before
    actual = LibraryApp(ui.app.root).search_indexed_page(ui.workspace, "Railway")
    assert actual.complete and len(actual.results) == 35


@pytest.mark.parametrize("reason", ["busy", "workspace", "mode", "collection"])
def test_prepare_admission_refusals_submit_no_work(ui, reason):
    if reason == "busy":
        ui.frame.working = True
    elif reason == "workspace":
        ui.panel.model.set_workspace("unreviewed")
    elif reason == "mode":
        ui.panel.retrieval.selection = 0
    else:
        ui.panel.collection.selection = -1
    ui.panel.on_prepare_index()
    assert not ui.executor.submitted and not (ui.app.root / "search-index").exists()


def test_real_indexed_search_pages_and_back_navigation_keep_exact_quotes(ui):
    extra = tuple("Railway extra retained segment " + str(i) for i in range(185))
    assert ui.app.add_text(ui.workspace, "Other selected source", "\f".join(extra))["state"] == "complete"
    prepare_direct(ui)
    pages = []
    for direction in ("first", "next", "next"):
        future = ui.start(ui.panel.on_search, None, direction=direction)
        page = ui.finish(future)
        pages.append(page)
    assert [len(page.results) for page in pages] == [100, 100, 20]
    assert len({row.quote for page in pages for row in page.results}) == 220
    assert all(row.verified for page in pages for row in page.results)
    assert "All matching sources" in ui.panel.status.value
    assert not ui.panel.next_search_page.enabled and ui.panel.previous_search_page.enabled
    previous = ui.finish(ui.start(ui.panel.on_search, None, direction="previous"))
    assert [row.quote for row in previous.results] == [row.quote for row in pages[1].results]
    row = previous.results[0]
    assert ui.app.copy(ui.workspace, row.ref, row.revision, "quote") == row.quote


@pytest.mark.parametrize("position", range(6))
def test_all_six_existing_modes_keep_the_original_current_search_owner(ui, monkeypatch, position):
    calls = []
    actual = ui.app.search_page
    def existing(*args, **kwargs):
        calls.append(kwargs["mode"])
        return actual(*args, **kwargs)
    monkeypatch.setattr(ui.app, "search_page", existing)
    monkeypatch.setattr(ui.app, "search_indexed_page",
                        Mock(side_effect=AssertionError("Legacy mode entered the derived index")))
    ui.panel.retrieval.selection = position
    page = ui.finish(ui.start(ui.panel.on_search, None))
    assert calls == [("phrase", "word", "terms", "thematic", "semantic", "advanced")[position]]
    assert page.results and all("Railway" in row.quote for row in page.results)


def test_indexed_semantic_without_model_reports_refusal_without_lexical_fallback(ui, monkeypatch):
    prepare_direct(ui)
    ui.panel.retrieval.selection = 7
    legacy = Mock(side_effect=AssertionError("Implicit fallback was attempted"))
    monkeypatch.setattr(ui.app, "search_page", legacy)
    ui.finish(ui.start(ui.panel.on_search, None), ValueError)
    legacy.assert_not_called()
    assert not ui.panel.results and "failed" in ui.panel.status.value.lower()


@pytest.mark.parametrize("with_results", [False, True])
def test_typed_candidate_pool_completion_is_not_presented_as_exhaustive_semantic_matching(ui, monkeypatch, with_results):
    # Presentation-only typed receipt: the actual rows still come from current
    # lexical/raw authorization; no synthetic embedding is claimed as native.
    prepare_direct(ui)
    actual = ui.app.search_indexed_page
    def bounded_receipt(workspace, query, **options):
        options["mode"] = "thematic"
        page = actual(workspace, query if with_results else "absenttoken", **options)
        return replace(page, exhaustion="candidate_pool", candidate_limit=2048)
    monkeypatch.setattr(ui.app, "search_indexed_page", bounded_receipt)
    ui.panel.retrieval.selection = 7
    page = ui.finish(ui.start(ui.panel.on_search, None))
    assert bool(page.results) is with_results and page.complete
    assert "bounded semantic candidate union is exhausted" in ui.panel.status.value
    assert "not every possible semantic match" in ui.panel.status.value
    assert "All matching sources" not in ui.panel.status.value


def test_reset_defaults_to_no_and_preserves_every_real_index_file(ui):
    prepare_direct(ui)
    before = {str(path.relative_to(ui.app.root)): path.read_bytes()
              for path in (ui.app.root / "search-index").rglob("*") if path.is_file()}
    ui.panel.on_reset_index()
    assert not ui.executor.submitted
    args = ui.wx.MessageBox.call_args.args
    assert args[2] & ui.wx.NO_DEFAULT and args[2] & ui.wx.YES_NO
    assert str(ui.app.root) in args[0] and "all libraries" in args[0]
    assert before == {str(path.relative_to(ui.app.root)): path.read_bytes()
                      for path in (ui.app.root / "search-index").rglob("*") if path.is_file()}


@pytest.mark.parametrize("change", ["epoch", "workspace", "library", "root", "closing"])
def test_reset_rechecks_the_actual_reviewed_scope_after_the_modal(ui, tmp_path, change):
    prepare_direct(ui)
    original_root = ui.app.root
    before = retained(ui.app)
    def answer(*args):
        if change == "epoch":
            ui.panel.on_options_changed()
        elif change == "workspace":
            ui.panel.model.set_workspace("changed workspace")
        elif change == "library":
            ui.frame.library = LibraryApp(tmp_path / "other library")
        elif change == "root":
            ui.app.root = LibraryApp(tmp_path / "other root").root
        else:
            ui.frame._closing = True
        return ui.wx.YES
    ui.wx.MessageBox.side_effect = answer
    try:
        ui.panel.on_reset_index()
    finally:
        ui.app.root = original_root
    assert not ui.executor.submitted
    assert tuple((original_root / "search-index").glob("*/index.sqlite3"))
    assert retained(ui.app) == before


def test_confirmed_reset_uses_real_worker_and_preserves_sources_catalog_and_cache(ui, monkeypatch):
    prepare_direct(ui)
    # A sentinel in the real cache namespace; this does not simulate embeddings.
    cache = ui.app.root / "semantic-cache"
    cache.mkdir()
    marker = cache / "independent-cache.bin"
    marker.write_bytes(b"cache namespace sentinel is not a reset target")
    before, catalog = retained(ui.app), ui.app.database.read_bytes()
    actual, calls = ui.app.reset_search_indexes, []
    def observed(**options):
        calls.append((threading.get_ident(), dict(options)))
        return actual(**options)
    monkeypatch.setattr(ui.app, "reset_search_indexes", observed)
    ui.wx.MessageBox.return_value = ui.wx.YES
    result = ui.finish(ui.start(ui.panel.on_reset_index))
    assert result.deleted_generations == 1 and result.deleted_files == 2
    assert calls[0][0] != ui.main_thread and calls[0][1]["timeout"] == 60
    info = ui.app.root.stat()
    assert calls[0][1]["expected_root"] == (str(ui.app.root), info.st_dev, info.st_ino)
    assert not tuple((ui.app.root / "search-index").glob("*/index.sqlite3"))
    assert retained(ui.app) == before and ui.app.database.read_bytes() == catalog
    assert marker.read_bytes() == b"cache namespace sentinel is not a reset target"
    assert "Cleared 1" in ui.panel.status.value
    ui.finish(ui.start(ui.panel.on_prepare_index))
    assert ui.app.search_indexed_page(ui.workspace, "Railway").complete


def test_reset_unknown_content_is_preserved_and_not_reported_as_cleared(ui):
    status = prepare_direct(ui)
    directory = ui.app.root / "search-index" / status.generation
    unknown = directory / "must-remain.txt"
    unknown.write_bytes(b"unreviewed retained bytes")
    original = (directory / "index.sqlite3").read_bytes()
    ui.wx.MessageBox.return_value = ui.wx.YES
    ui.finish(ui.start(ui.panel.on_reset_index), ValueError)
    assert unknown.read_bytes() == b"unreviewed retained bytes"
    assert (directory / "index.sqlite3").read_bytes() == original
    assert "reset stopped" in ui.panel.status.value and "not declared cleared" in ui.panel.status.value


def test_reset_cancel_after_confirmation_before_worker_preserves_real_generation(ui):
    status = prepare_direct(ui)
    path = ui.app.root / "search-index" / status.generation / "index.sqlite3"
    before = path.read_bytes()
    release = ui.hold_worker()
    ui.wx.MessageBox.return_value = ui.wx.YES
    future = ui.start(ui.panel.on_reset_index)
    ui.frame.cancel_event.set()
    release.set()
    ui.finish(future, TimeoutError)
    assert path.read_bytes() == before and "reset stopped" in ui.panel.status.value
