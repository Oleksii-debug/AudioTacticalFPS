"""Observe the exact current product Reader with separately pinned NVDA helpers.

The source Reader, its readonly native text control, source validation, worker,
and persisted page position remain production objects. A separate helper owns
NVDA and the selected script/synth/process-PCM witness. No installed-product,
manual-listening or acoustic-text identity claim is made by this controller.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
from hashlib import sha1, sha256
import importlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import threading
import time
import traceback
from uuid import uuid4

PRODUCT = {
    "commit": "75ffb29717a42551e1d248a17be595ac572446fc",
    "tree": "91200dafa2634699c4347e22eeb56348857ebe52",
    "source_tree": "832bfac916a5b0eb40007cdb0031b9f9670eab10",
    "bootstrap_tree": "f0122ae5349f55ccf39137ca85961e230bfc2212",
}
HELPERS = {
    "commit": "023ae371d42e5ea43ffcec931ff1a79437132387",
    "tree": "e2dda9a10a95d67e5042f36e1e1aab3a6214bd26",
    "source_tree": "9207fb96499aad93f979c244e86d41a4e3c56dd0",
    "bootstrap_tree": "f0122ae5349f55ccf39137ca85961e230bfc2212",
}
CALLER_BLOB = "e051c893cb296a67b3c3e1f762043f6522969db1"
CONTROL = Path(__file__).resolve().parents[2]
MAX_SOURCE, MAX_REPORT = 512 * 1024, 8 * 1024 * 1024
CAPTURE_SECONDS = 20.0
MAX_MODULES, MAX_MODULE_BYTES = 512, 64 * 1024 * 1024
REQUIRED_MODULES = (
    "bootstrap", "carr_library", "carr_library.application", "carr_library.ui.desktop_app",
    "carr_library.ui.reading_desk", "carr_library.ui.reading_shortcuts",
    "carr_library.reader.reading_desk", "carr_library.reader.reading_state",
)


def require(value, message):
    if not value:
        raise ValueError(message)


def keep(first, later, label):
    if first is None:
        return later
    if later is not first:
        try:
            if len(getattr(first, "__notes__", ())) < 16:
                first.add_note(label + ": " + repr(later))
        except BaseException:
            pass
    return first


def git(root, *arguments):
    root = Path(root).resolve(strict=True)
    require((root / ".git").is_dir() and not (root / ".git").is_symlink(),
            "Use an independent actual Git checkout.")
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith("GIT_")}
    environment.update(GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    result = subprocess.run(
        ["git", "--no-replace-objects", "--git-dir", str(root / ".git"),
         "--work-tree", str(root), "-c", "core.fsmonitor=false", "-C", str(root), *arguments],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=30, env=environment)
    require(len(result.stdout) <= 1024 * 1024 and len(result.stderr) <= 1024 * 1024,
            "The read-only Git observation exceeded its bound.")
    return result.stdout.decode("utf-8")


def identity(root, expected):
    result = {key: git(root, "rev-parse", "--verify", suffix).strip()
              for key, suffix in (
                  ("commit", "HEAD"), ("tree", "HEAD^{tree}"),
                  ("source_tree", "HEAD:carr-library/src"),
                  ("bootstrap_tree", "HEAD:carr-library/bootstrap"))}
    require(all(result.get(key) == value for key, value in expected.items()),
            "An exact product/helper/controller identity differs.")
    require(not git(root, "status", "--porcelain=v1", "--untracked-files=all",
                    "--ignored=matching", "--", "."),
            "An observed checkout contains changed, untracked or ignored files.")
    return result


def independent_roots(product, helpers, control=CONTROL):
    roots = tuple(Path(path).resolve(strict=True) for path in (product, helpers, control))
    require(all(not left.is_relative_to(right) and not right.is_relative_to(left)
                for number, left in enumerate(roots) for right in roots[number + 1:]),
            "Use separate exact product, helper and controller checkouts.")
    return roots


def blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def signature(value):
    return value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns


def source_bytes(path, maximum=MAX_SOURCE):
    path = Path(path)
    before = path.lstat()
    require(not path.is_symlink() and not getattr(before, "st_file_attributes", 0) & 0x400
            and stat.S_ISREG(before.st_mode) and 0 < before.st_size <= maximum,
            "An exact source is absent, indirect, empty or oversized.")
    with path.open("rb") as stream:
        require(signature(os.fstat(stream.fileno())) == signature(before),
                "An exact source identity changed before reading.")
        raw = stream.read(before.st_size + 1)
        require(signature(os.fstat(stream.fileno())) == signature(before),
                "An exact source identity changed while reading.")
    require(signature(path.lstat()) == signature(before) and len(raw) == before.st_size,
            "An exact source changed during admission.")
    return raw


@contextmanager
def held_empty_product_source(path, admitted):
    """Retain only a regular zero-byte source pinned by the actual Git catalogue."""
    require(type(admitted) is dict and set(admitted) == {"mode", "git_blob_sha1"}
            and admitted["mode"] in ("100644", "100755")
            and admitted["git_blob_sha1"] == "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391",
            "Only an exact tracked empty product source may use the empty reader.")
    path = Path(path)
    before = path.lstat()
    require(not path.is_symlink() and not getattr(before, "st_file_attributes", 0) & 0x400
            and stat.S_ISREG(before.st_mode) and before.st_size == 0,
            "The exact empty product source is indirect, nonregular or nonempty: " + str(path))
    stream, first = path.open("rb"), None
    def observe():
        current = path.lstat()
        require(not path.is_symlink() and not getattr(current, "st_file_attributes", 0) & 0x400
                and stat.S_ISREG(current.st_mode)
                and signature(current) == signature(before) == signature(os.fstat(stream.fileno())),
                "The retained empty product source identity changed.")
        stream.seek(0)
        require(stream.read(1) == b"" and signature(path.lstat()) == signature(before)
                == signature(os.fstat(stream.fileno())),
                "The retained empty product source changed while reading.")
        return dict(bytes=0, sha256=sha256(b"").hexdigest())
    try:
        record = observe()
        yield record
    except BaseException as error:
        first = error
    finally:
        try:
            if "record" in locals():
                require(observe() == record, "The retained empty product source changed during its owner.")
        except BaseException as error:
            first = keep(first, error, "Final retained empty product source")
        try:
            stream.close()
        except BaseException as error:
            first = keep(first, error, "Empty product source reader close")
    if first is not None:
        raise first.with_traceback(first.__traceback__)


def catalog_source_bytes(path, admitted):
    require(type(admitted) is dict and set(admitted) == {"mode", "git_blob_sha1"}
            and admitted["mode"] in ("100644", "100755")
            and type(admitted["git_blob_sha1"]) is str
            and re.fullmatch(r"[0-9a-f]{40}", admitted["git_blob_sha1"]) is not None,
            "A current product source has no exact regular Git catalogue entry.")
    if admitted["git_blob_sha1"] == "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391":
        with held_empty_product_source(path, admitted):
            return b""
    return source_bytes(path)


def load_exact(path, name, expected):
    require(name not in sys.modules, "The explicit controller namespace is occupied.")
    raw = source_bytes(path)
    require(blob(raw) == expected, "The complete explicit helper differs from its reviewed Git blob.")
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, "The exact helper cannot be identified.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        exec(compile(raw, str(path), "exec", dont_inherit=True), module.__dict__)
        require(Path(module.__file__).resolve(strict=True) == Path(path).resolve(strict=True),
                "An exact helper substituted its own origin.")
        return module
    except BaseException:
        if sys.modules.get(name) is module:
            del sys.modules[name]
        raise


def source_catalog(product):
    result = {}
    for row in git(product, "ls-tree", "-r", "-z", "HEAD", "--",
                   "carr-library/src", "carr-library/bootstrap").split("\0"):
        if not row:
            continue
        description, path = row.split("\t", 1)
        mode, kind, digest = description.split(" ")
        require(kind == "blob" and re.fullmatch(r"[0-9a-f]{40}", digest) is not None
                and path not in result and len(result) < 4096,
                "The exact product source catalogue is invalid.")
        result[path] = {"mode": mode, "git_blob_sha1": digest}
    require(result, "The exact product has no source catalogue.")
    return result


@contextmanager
def product_import_scope(product):
    require(not list(importlib.metadata.distributions(name="universal-research-library")),
            "Current-source qualification must not adopt an installed application.")
    require(not any(name.split(".", 1)[0] in {"carr_library", "bootstrap"} for name in sys.modules),
            "An ambient product module was already imported before current-source admission.")
    previous = list(sys.path)
    root = Path(product) / "carr-library"
    sys.path[:0] = [str(root / "src"), str(root)]
    try:
        yield
    finally:
        sys.path[:] = previous


def product_origins(product, catalog, *, required=REQUIRED_MODULES, previous=None):
    product = Path(product).resolve(strict=True)
    base = product / "carr-library"
    roots = {"carr_library": base / "src/carr_library", "bootstrap": base / "bootstrap"}
    result, total = {}, 0
    for name, module in tuple(sys.modules.items()):
        prefix = name.split(".", 1)[0]
        if prefix not in roots:
            continue
        require(len(result) < MAX_MODULES, "The actual current-product module inventory exceeds its bound.")
        relative = Path(*name.split(".")[1:])
        package = hasattr(module, "__path__")
        origin = roots[prefix] / (relative / "__init__.py" if package else relative.with_suffix(".py"))
        filename = getattr(module, "__file__", None)
        if filename is None:
            directory = roots[prefix] / relative
            expected = [directory]
            spec = getattr(module, "__spec__", None)
            require(package and getattr(spec, "origin", None) is None
                    and [Path(path).resolve(strict=True) for path in module.__path__] == expected
                    and [Path(path).resolve(strict=True)
                         for path in getattr(spec, "submodule_search_locations", ())] == expected
                    and any(path.startswith(directory.relative_to(product).as_posix() + "/")
                            for path in catalog),
                    "A current-product namespace package searches a foreign or untracked directory: " + name)
            continue
        require(Path(filename).resolve(strict=True) == origin
                and getattr(getattr(module, "__spec__", None), "origin", None) is not None
                and Path(module.__spec__.origin).resolve(strict=True) == origin,
                "A loaded product module belongs to another checkout: " + name)
        if package:
            require([Path(path).resolve(strict=True) for path in module.__path__] == [origin.parent],
                    "A product package searches another source directory: " + name)
        path = origin.relative_to(product).as_posix()
        admitted = catalog.get(path)
        require(type(admitted) is dict and admitted.get("mode") in ("100644", "100755"),
                "A product module has no regular tracked source: " + name)
        raw = catalog_source_bytes(origin, admitted)
        total += len(raw)
        require(total <= MAX_MODULE_BYTES and blob(raw) == admitted["git_blob_sha1"],
                "A loaded product source differs from its exact tree: " + name)
        result[name] = dict(path=path, bytes=len(raw), sha256=sha256(raw).hexdigest(),
                            git_blob_sha1=admitted["git_blob_sha1"])
    require(all(name in result for name in required),
            "A required current product Reader module was not actually loaded.")
    if previous is not None:
        require(all(result.get(name) == value for name, value in previous.items()),
                "A previously executed current-product module disappeared or changed.")
    return result


def retain_product_origins(product, catalog, held, caller, retained, *, previous=None):
    records = product_origins(product, catalog, previous=previous)
    for row in records.values():
        if row["path"] not in retained:
            expected = {key: row[key] for key in ("bytes", "sha256")}
            path = Path(product) / row["path"]
            if row["bytes"] == 0:
                observed = held.enter_context(held_empty_product_source(path, catalog[row["path"]]))
                require(observed == expected, "A retained empty product source differs from its admitted bytes.")
            else:
                held.enter_context(caller.held_file(path, MAX_SOURCE, expected))
            retained.add(row["path"])
    return records


def executor_threads(executor):
    require(type(executor) is ThreadPoolExecutor, "The Reader must retain its actual executor.")
    with executor._shutdown_lock:
        require(executor._shutdown is True, "The production executor has not received its own shutdown.")
        threads = tuple(executor._threads)
    require(len(threads) <= 1 and all(type(thread) is threading.Thread for thread in threads),
            "The one-worker production executor has an unexpected owned thread set.")
    return threads


def settle_executor(executor, label, observation, first, *, deadline, clock=time.monotonic):
    """Retain actual worker objects after production close, including timeout."""
    require(type(executor) is ThreadPoolExecutor, "Retain only the actual product executor.")
    production_requested = executor._shutdown is True
    if not production_requested:
        first = keep(first, ValueError(label + " production close did not request executor shutdown."),
                     "Current product cleanup")
        # Failure cleanup may stop only this concrete executor created by our
        # own product window. It cannot make failed production close a PASS.
        while executor._shutdown is not True:
            try:
                executor.shutdown(wait=False, cancel_futures=True)
            except BaseException as error:
                first = keep(first, error, "Retained exact executor stop request")
                time.sleep(.05)
    threads = executor_threads(executor)
    observation.update(owner=label, status="WAITING", owned_threads=len(threads),
                       requested_by_production_close=production_requested, retained_until_stopped=False)
    timed_out = False
    while any(thread.is_alive() for thread in threads):
        try:
            if not timed_out and clock() >= deadline:
                timed_out = True
                first = keep(first, TimeoutError(label + " exceeded its existing native scenario deadline."),
                             "Retained product executor settlement")
            for thread in threads:
                thread.join(.05)
        except BaseException as error:
            first = keep(first, error, "Retained product executor observation")
    observation.update(status="SETTLED_AFTER_DEADLINE" if timed_out else "SETTLED",
                       retained_until_stopped=True, live_threads=0)
    return first


def product_page_snapshot(reader, state, workspace, edition, source):
    """Read the real controller and persisted state; never synthesize either."""
    from dataclasses import asdict
    page = reader.controller.current
    require(not reader.busy and page is not None and page.ordinal == 1 and page.total == 1
            and page.raw_text == source and reader.text.GetValue() == source
            and reader.text.IsEditable() is False and reader.controller.save_warning is None,
            "The actual readonly product page or its successful persistence differs.")
    persisted = state.resume(workspace, edition)
    require(persisted is not None and persisted == page.location
            and persisted.workspace == workspace and persisted.edition == edition
            and persisted.index == 1 and persisted.text_sha256 == sha256(source.encode("utf-8")).hexdigest(),
            "The real Reader did not persist this exact authenticated source position.")
    raw = state.snapshot_bytes()
    require(type(raw) is bytes and 0 < len(raw) <= 65536,
            "The actual synthetic Reader state exceeds its fixed observation bound.")
    return dict(page=asdict(page.location), persisted=asdict(persisted),
                state=dict(bytes=len(raw), sha256=sha256(raw).hexdigest())), raw


class ProductReader:
    """One real modal Reader; the NVDA owner closes while its widgets still exist."""

    def __init__(self, product, private, report, caller, reader_helper, native, nvda, events, held):
        self.product, self.private, self.report = Path(product), Path(private), report
        self.caller, self.reader_helper, self.native, self.nvda = caller, reader_helper, native, nvda
        self.events, self.held = events, held
        self.gui = self.activation = self.frame = self.reader = self.timer = None
        self.first = None
        self.lifetime = report["product_owner_lifetime"]
        self.executors = {}
        self.deadline = time.monotonic() + reader_helper.TIMEOUT
        self.nonce = uuid4().hex
        self.marker = reader_helper.spoken_source_marker(self.nonce)
        self.source = "Current product reader source " + self.marker + "."
        require(len(self.source) <= 1024, "The selected actual source exceeds the existing binder bound.")
        report["current_product_reader"] = dict(
            schema="resonance-current-product-reader/1", status="FAIL", product=PRODUCT,
            helpers=HELPERS, entry="CURRENT_PRODUCTION_CONSTRUCTORS_AND_MODAL_SHOW",
            installed_product_acceptance="NOT_RUN", complete_reader_acceptance="NOT_RUN",
            source_mutation="NONE", keyboard_gestures=0, executors={})

    def healthy(self):
        require(self.nvda.poll() is None and time.monotonic() < self.deadline,
                "The owned NVDA or existing product scenario budget stopped.")

    def pump(self, predicate, seconds, *, deadline=None):
        limit = min(self.deadline, time.monotonic() + seconds,
                    self.deadline if deadline is None else deadline)
        while time.monotonic() < limit:
            self.gui.Yield()
            self.healthy()
            if time.monotonic() >= limit:
                break
            if predicate():
                return True
            self.wx.MilliSleep(20)
        return False

    def before_capture(self):
        reader, report = self.reader, self.report
        require(self.pump(lambda: not reader.busy and reader.controller.current is not None
                          and self.wx.Window.FindFocus() is reader.text, 10),
                "The actual current Reader did not present its source.")
        require(reader.dialog.IsModal(), "The current Reader did not enter its production modal.")
        snapshot, state_raw = product_page_snapshot(
            reader, self.state, self.workspace, self.book["edition"], self.source)
        self.before_state = snapshot
        self.caller.write_new(self.private.parent / "reader-state-before.json", state_raw)
        self.report["current_product_reader"].update(
            before=snapshot, library_root=str(self.library.root),
            source_asset=str(self.source_path.relative_to(self.library.root)),
            source_file=self.source_record, modal_before=True,
            source_widget_readonly=True, actual_reader_type=type(reader).__module__ + "." + type(reader).__qualname__,
            actual_desk_type=type(reader.controller.desk).__module__ + "." + type(reader.controller.desk).__qualname__,
            actual_state_type=type(self.state).__module__ + "." + type(self.state).__qualname__)
        # The production page loader already focused text. Observe a real focus
        # departure before taking the baseline, so SetFocus cannot reuse a stale row.
        rows = self.caller.read_events(self.events)
        departure_after = rows[-1]["sequence"] if rows else 0
        location, location_hwnd = reader.location.GetValue(), int(reader.location.GetHandle())
        reader.location.SetFocus()
        selected, observed = None, []
        def departed():
            nonlocal selected, observed
            if (self.wx.Window.FindFocus() is not reader.location
                    or self.native.GetForegroundWindow() != reader.dialog.GetHandle()
                    or self.reader_helper.window_pid(self.native, reader.dialog.GetHandle()) != os.getpid()):
                return False
            observed = self.caller.read_events(self.events)
            selected = self.caller.observed_owned_edit(observed, nvda_pid=self.nvda.pid,
                target_pid=os.getpid(), hwnd=location_hwnd, source=location,
                after_sequence=departure_after)
            return selected is not None
        require(self.pump(departed, 4), "The actual Reader did not expose a fresh owned focus departure.")
        self.focus_after = observed[-1]["sequence"]
        report["current_product_reader"]["focus_departure"] = dict(
            after_sequence=departure_after, through_sequence=self.focus_after,
            hwnd=location_hwnd, source=location, event=selected)
        report.update(nonce=self.nonce, spoken_marker=self.marker, source_text=self.source,
            source_sha256=sha256(self.source.encode("utf-8")).hexdigest(), target_pid=os.getpid(),
            edit_hwnd=int(reader.text.GetHandle()), focus_admission=dict(
                schema="resonance-owned-edit-focus-admission/1", status="WAITING",
                maximum_focus_wait_seconds=4, maximum_action_seconds=16,
                after_sequence=self.focus_after, checks=[]))

    def selected_action(self, ready, qpc):
        require(ready["target"]["pid"] == self.nvda.pid and ready["capture_started"] is True,
                "The current Reader capture started with another process owner.")
        deadline = min(self.deadline, time.monotonic() + 16)
        reader, text, report = self.reader, self.reader.text, self.report
        admission = report["focus_admission"]
        reader.dialog.Raise()
        text.SetInsertionPoint(0)
        text.SetFocus()
        simulator = self.wx.UIActionSimulator()
        focus_rows, focus_event = [], None
        def observed_foreground():
            nonlocal focus_rows, focus_event
            if (self.wx.Window.FindFocus() is not text
                    or self.native.GetForegroundWindow() != reader.dialog.GetHandle()
                    or self.reader_helper.window_pid(self.native, reader.dialog.GetHandle()) != os.getpid()):
                focus_event = None
                return False
            focus_rows = self.caller.read_events(self.events)
            focus_event = self.caller.observed_owned_edit(focus_rows, nvda_pid=self.nvda.pid,
                target_pid=os.getpid(), hwnd=int(text.GetHandle()), source=self.source,
                after_sequence=self.focus_after)
            return focus_event is not None
        def record_focus(phase):
            admission["checks"].append(dict(phase=phase,
                through_sequence=focus_rows[-1]["sequence"], focus_event=focus_event, checked_qpc=qpc()))
        def verify_foreground():
            self.healthy()
            require(time.monotonic() < deadline and observed_foreground(),
                    "The actual current Reader lost native or observed NVDA focus before its key.")
            require(text.GetInsertionPoint() == 0 and text.GetValue() == self.source
                    and reader.dialog.IsModal() and not text.IsEditable(),
                    "The current Reader source, caret or production modal changed before its key.")
            require(len(admission["checks"]) in (1, 2), "The single selected Reader action repeated.")
            record_focus("before_modifier" if len(admission["checks"]) == 1 else "before_command")
        require(self.pump(observed_foreground, 4, deadline=deadline),
                "The actual product source did not acquire fresh native and observed NVDA focus.")
        record_focus("focus_ready")
        after = focus_rows[-1]["sequence"]
        report.update(after_sequence=after, keyboard=dict(
            modifier="extended_insert", key="down", command="say_all", requested=True,
            sent=False, before_qpc=qpc()))
        self.reader_helper.press_nvda_key(simulator, self.wx.WXK_DOWN,
            insert_key=self.wx.WXK_INSERT, verify_foreground=verify_foreground)
        report["keyboard"].update(sent=True, after_qpc=qpc())
        report["current_product_reader"]["keyboard_gestures"] += 1
        admission["status"] = "OBSERVED_BEFORE_SINGLE_GESTURE"
        require(self.pump(lambda: self.caller.final_observed_index(
            self.caller.read_events(self.events), self.marker, after) is not None, 10, deadline=deadline),
            "The actual product Reader say-all did not complete its selected synth/index/done sequence.")
        report["observed_done"] = self.caller.final_observed_index(
            self.caller.read_events(self.events), self.marker, after)
        require(text.GetValue() == self.source, "Native reading changed the current product source.")

    def run(self, capture_action, stop_nvda):
        import wx
        from carr_library.application import LibraryApp
        from carr_library.reader.reading_desk import ReadingDesk
        from carr_library.reader.reading_state import ReadingState
        from carr_library.ui.desktop_app import DesktopFrame
        from carr_library.ui.reading_desk import ReadingActions, ReadingDialog
        require(wx.Platform == "__WXMSW__", "Use the real Windows wx current product.")
        self.wx = wx
        self.lifetime["gui"] = "CREATING"
        self.gui = wx.App(False)
        self.lifetime["gui"] = "OWNED"
        self.loop = wx.GUIEventLoop()
        self.activation = wx.EventLoopActivator(self.loop)
        self.library = LibraryApp(self.private / "library")
        self.workspace = self.library.create_workspace("Current product NVDA source qualification")
        self.book = self.library.add_text(self.workspace, "Synthetic current Reader source", self.source)
        self.source_path = self.library.assets.resolve(self.book["asset"])
        raw = self.caller.read_bytes(self.source_path, 16384)
        require(raw == self.source.encode("utf-8"), "The genuine import changed the selected synthetic source.")
        self.source_record = self.held.enter_context(self.caller.held_file(
            self.source_path, 16384, dict(bytes=len(raw), sha256=sha256(raw).hexdigest())))
        self.caller.write_new(self.private.parent / "reader-source.txt", raw)
        self.state = ReadingState(self.library.root)
        self.lifetime["desktop"] = "CREATING"
        self.frame = DesktopFrame(self.library, ui_language="en")
        self.lifetime["desktop"] = "OWNED"
        require(type(self.frame) is DesktopFrame, "A supplied desktop substitute is not current product.")
        self.executors["desktop"] = self.frame.executor
        self.gui.SetTopWindow(self.frame)
        self.frame.Show()
        self.frame.Raise()
        require(self.pump(lambda: self.frame.active == (self.workspace, None)
                          and not self.frame.working, 10),
                "The actual current desktop did not open the private synthetic library.")
        actions = ReadingActions(self.frame)
        scope = actions._scope()
        self.lifetime["reader"] = "CREATING"
        self.reader = ReadingDialog(self.frame,
            ReadingDesk(self.library, self.workspace, self.book["edition"]),
            self.state, lambda: actions._guard(scope))
        self.lifetime["reader"] = "OWNED"
        self.reader_hwnd = int(self.reader.dialog.GetHandle())
        require(type(self.reader) is ReadingDialog
                and type(self.reader.controller.desk) is ReadingDesk and type(self.state) is ReadingState,
                "Only the actual current Reader, desk and persistence types are admitted.")
        self.executors["reader"] = self.reader.executor
        captured = {}
        def scenario():
            try:
                self.before_capture()
                captured["result"] = capture_action(self)
                after, raw_state = product_page_snapshot(
                    self.reader, self.state, self.workspace, self.book["edition"], self.source)
                require(after == self.before_state, "Selected say-all changed the persisted current source position.")
                self.caller.write_new(self.private.parent / "reader-state-after.json", raw_state)
                require(self.caller.read_bytes(self.source_path, 16384) == self.source.encode("utf-8"),
                        "Current product reading changed the imported source asset.")
                self.report["current_product_reader"].update(
                    after=after, source_bytes_unchanged=True, state_bytes_unchanged=True)
            except BaseException as error:
                self.first = keep(self.first, error, "Current product modal scenario")
            finally:
                # Capture has returned only after its worker/COM/WAV owners
                # settle. Stop the complete NVDA family before production show()
                # destroys the actual text control on leaving its modal.
                try:
                    stop_nvda(self.first)
                except BaseException as error:
                    self.first = keep(self.first, error, "Current product retained NVDA shutdown")
                try:
                    self.reader.close()
                except BaseException as error:
                    self.first = keep(self.first, error, "Production Reader close")
        self.timer = wx.CallLater(200, scenario)
        self.reader.show()
        require(self.reader.closed and self.frame.IsEnabled(),
                "The actual production Reader did not release its modal owner.")
        self.report["current_product_reader"]["reader_modal_closed"] = True
        if self.first is not None:
            raise self.first.with_traceback(self.first.__traceback__)
        require("result" in captured, "The current product modal never completed its capture scenario.")
        return captured["result"]

    def close(self, first):
        if self.timer is not None:
            try:
                self.timer.Stop()
            except BaseException as error:
                first = keep(first, error, "Current Reader timer close")
        if self.reader is not None:
            try:
                self.reader.close()
                if self.native.IsWindow(self.reader_hwnd):
                    self.reader.dialog.Destroy()
                overdue = False
                while self.native.IsWindow(self.reader_hwnd):
                    if not overdue and time.monotonic() >= self.deadline:
                        overdue = True
                        first = keep(first, TimeoutError("The actual Reader window remains pending."),
                                     "Retained current Reader window")
                    self.gui.Yield()
                    self.wx.MilliSleep(20)
                self.report["current_product_reader"]["reader_window_closed"] = True
            except BaseException as error:
                first = keep(first, error, "Current Reader close")
        if self.frame is not None:
            try:
                hwnd = self.frame.GetHandle()
                self.frame.Close()
                overdue = False
                while self.native.IsWindow(hwnd):
                    if not overdue and time.monotonic() >= self.deadline:
                        overdue = True
                        first = keep(first, TimeoutError("The actual desktop did not close within its existing scenario budget."),
                                     "Retained current desktop window")
                    self.gui.Yield()
                    self.wx.MilliSleep(20)
                self.report["current_product_reader"]["desktop_window_closed"] = True
            except BaseException as error:
                first = keep(first, error, "Production desktop close")
        for label, executor in self.executors.items():
            observed = self.report["current_product_reader"]["executors"].setdefault(label, {})
            try:
                first = settle_executor(executor, label, observed, first, deadline=self.deadline)
                if self.report["current_product_reader"].get(label + "_window_closed") is True:
                    self.lifetime[label] = "SETTLED"
            except BaseException as error:
                first = keep(first, error, "Current product executor closure")
        if self.gui is not None:
            try:
                self.gui.ProcessPendingEvents()
                self.activation = None
                self.gui.Destroy()
                self.report["current_product_reader"]["gui_closed"] = True
                self.lifetime["gui"] = "SETTLED"
            except BaseException as error:
                first = keep(first, error, "Current product wx owner close")
        return first


def admit_runtime(args, reader, caller):
    require(sys.platform == "win32" and os.name == "nt"
            and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.environ.get("RUNNER_OS") == "Windows",
            "Use the disposable Windows host for this actual product/NVDA observation.")
    receipt = json.loads(caller.read_bytes(args.nvda_receipt, MAX_REPORT).decode("utf-8-sig"),
                         object_pairs_hook=caller.unique_object)
    reader.validate_runtime_receipt(receipt)
    require(receipt.get("run_id") == os.environ.get("GITHUB_RUN_ID")
            and receipt.get("run_attempt") == os.environ.get("GITHUB_RUN_ATTEMPT"),
            "The official runtime must belong to this exact hosted run and attempt.")
    executable = Path(receipt["executable"]).resolve(strict=True)
    runner_temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    require(executable.is_relative_to(runner_temp) and executable.name.lower() == "nvda.exe"
            and executable.parent.name == "portable"
            and sha256(caller.read_bytes(executable, 16 * 1024 * 1024)).hexdigest()
                == receipt["executable_sha256"],
            "The exact current-run portable NVDA executable changed or escaped its ownership.")
    reader.validate_devcon_files(receipt, runner_temp, os.environ["ProgramFiles(x86)"])
    audio = receipt["audio_endpoint"]
    require(audio.get("preparation") == "ordinary_signed_vbcable_pack46_x64_driver"
            and audio.get("source_commit") == HELPERS["commit"],
            "Only the separately pinned unchanged ordinary endpoint preparation is admitted.")
    windows = sys.getwindowsversion()
    reader.vbcable_support().validate_files(audio, runner_temp,
        Path(os.environ["SystemRoot"]).resolve(strict=True), os.environ["ProgramFiles(x86)"],
        f"2:{windows.major}.{windows.minor}.{windows.build}")
    return receipt, runner_temp, executable


def run(args, report):
    product, helpers, control = independent_roots(args.product, args.helpers)
    before = dict(product=identity(product, PRODUCT), helpers=identity(helpers, HELPERS),
                  control=identity(control, {"commit": args.control_commit}))
    report["checkout_identity_before"] = before
    report["product_owner_lifetime"] = dict(schema=1, gui="NOT_ENTERED", desktop="NOT_ENTERED", reader="NOT_ENTERED")
    catalog = source_catalog(product)
    caller = load_exact(helpers / "carr-library/scripts/windows_nvda_process_loopback_smoke.py",
                        "_current_product_nvda_exact_caller", CALLER_BLOB)
    reader, capture, contracts, observer = (caller.load_source(name) for name in (
        "windows_nvda_reader_smoke", "windows_process_loopback",
        "nvda_process_loopback_evidence", "nvda_process_loopback_observer"))
    family = capture.owned_job_support()
    receipt, runner_temp, executable = admit_runtime(args, reader, caller)
    native = reader.native_functions()
    reader.require_no_nvda(native)
    endpoint = reader.selected_render_endpoint(receipt)
    require(type(endpoint) is dict and type(endpoint.get("endpoint_id")) is str,
            "Admit the same prepared existing render route before starting owned NVDA.")
    output_device = endpoint["endpoint_id"]
    report.update(nvda_runtime=receipt, selected_existing_render_endpoint=endpoint,
                  product=PRODUCT, helpers=HELPERS,
                  product_identity=reader.application_identity(
                      "source", checkout=product / "carr-library", require_uninstalled=True))
    private = args.report.parent / "private"
    private.mkdir()
    first, nvda, profile, session, shutdown_called = None, None, None, None, False
    rows, capture_result, origins, completion = None, None, None, None
    with ExitStack() as held:
        report["helper_origins_before"] = {
            name: held.enter_context(caller.held_file(
                helpers / "carr-library/scripts" / name, MAX_SOURCE))
            for name in caller.SOURCE_FILES
        }
        report["process_family_source_files"] = []
        for record in family.records:
            observed = held.enter_context(caller.held_file(
                helpers / "carr-library" / record["path"], 256 * 1024,
                {key: record[key] for key in ("bytes", "sha256")}))
            report["process_family_source_files"].append(dict(
                record, observed=observed, source_checkout="HELPERS", source_commit=HELPERS["commit"]))
        held.enter_context(caller.held_file(executable, 16 * 1024 * 1024,
            dict(bytes=executable.stat().st_size, sha256=receipt["executable_sha256"])))
        archive = executable.parent.parent / "nvda_2026.3.2.exe"
        report["official_archive"] = held.enter_context(caller.held_file(
            archive, reader.ASSET_BYTES, dict(bytes=reader.ASSET_BYTES, sha256=reader.ASSET_SHA256)))
        retained = set()
        def stop_nvda(primary=None):
            nonlocal first, shutdown_called
            if primary is not None:
                first = keep(primary, first, "Other current native failure") if first is not None else primary
            if nvda is not None and not shutdown_called:
                report["nvda_shutdown"] = {}
                first = caller.stop_job_and_retain(nvda, family, reader, native,
                                                  report["nvda_shutdown"], first)
                shutdown_called = True
        try:
            profile = caller.prepare_profile(private, executable, output_device, reader)
            for name, record in profile["plugin"].items():
                held.enter_context(caller.held_file(profile["package"] / name, 128 * 1024, record))
            report["profile_before"] = profile["before"]
            settings = private / "product-settings"
            settings.mkdir()
            held.enter_context(reader.isolated_product_locations(settings))
            held.enter_context(product_import_scope(product))
            importlib.import_module("bootstrap")
            reader.require_no_nvda(native)
            nvda = family.process.start_owned_process([str(executable), "--minimal", "--no-sr-flag",
                "--config-path", str(profile["profile"]),
                "--log-file", str(args.report.parent / "nvda.log"), "--log-level", "20", "--lang", "en"],
                env=profile["environment"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            require(type(nvda) is family.jobs.JobProcess,
                    "Actual NVDA startup did not return its exact creation-time private family.")
            report["process_family_owner"] = "FIRST_PARTY_JOB_LIST_AT_CREATE_PROCESS"
            report["owned_nvda_pid"] = nvda.pid
            startup, ready = time.monotonic() + 30, None
            while time.monotonic() < startup and nvda.poll() is None:
                ready = next((row for row in caller.read_events(profile["events"])
                              if row.get("kind") == "ready"), None)
                if ready is not None:
                    break
                time.sleep(.05)
            require(ready is not None and ready.get("nvda_pid") == nvda.pid
                    and ready.get("target_pid") == os.getpid(),
                    "The actual owned observer did not become ready for this current product process.")
            report["configuration_before"] = caller.check_configuration(ready,
                profile=profile["profile"], observer=profile["package"] / "observer.py",
                output_device=output_device)
            origins = contracts.code_origins(ready.get("code_origins"))
            members = {}
            for row in origins.values():
                record = row["origin_file"]
                relative = contracts.relative_name(record["relative_path"])
                if relative in members:
                    require(members[relative] == record, "One runtime origin has conflicting identities.")
                    continue
                member = executable.parent / relative
                require(member.resolve(strict=True).is_relative_to(executable.parent),
                        "An actual runtime code origin escaped the admitted portable directory.")
                held.enter_context(caller.held_file(member, 128 * 1024 * 1024,
                    {key: record[key] for key in ("bytes", "sha256")}))
                members[relative] = record
            report["selected_code_origins"] = origins
            report["retained_runtime_members"] = members
            session = ProductReader(product, private, report, caller, reader, native,
                                    nvda, profile["events"], held)
            def capture_action(current):
                report["product_module_origins_before"] = retain_product_origins(
                    product, catalog, held, caller, retained)
                action_error = None
                def action(native_ready):
                    nonlocal action_error
                    try:
                        current.selected_action(native_ready, observer.Qpc())
                    except BaseException as error:
                        action_error = error
                        report["native_action_error"] = "".join(traceback.format_exception(error))
                try:
                    result = capture.capture_owned_job_process(nvda, executable,
                        args.report.parent / "owned-process.wav", seconds=CAPTURE_SECONDS, on_ready=action)
                    report["process_capture"] = result
                except BaseException as error:
                    if type(getattr(error, "evidence", None)) is dict:
                        report["process_capture"] = error.evidence
                    if action_error is not None:
                        keep(action_error, error, "Original native capture also failed")
                        raise action_error.with_traceback(action_error.__traceback__)
                    raise
                if action_error is not None:
                    raise action_error.with_traceback(action_error.__traceback__)
                return result
            capture_result = session.run(capture_action, stop_nvda)
        except BaseException as error:
            first = keep(first, error, "Current product owned native observation")
        finally:
            stop_nvda(first)
            if session is not None:
                first = session.close(first)
            if profile is not None:
                try:
                    raw = caller.read_bytes(profile["profile"] / "nvda.ini", 65536)
                    report["profile_after"] = caller.write_new(args.report.parent / "profile-after.ini", raw)
                    report["profile_bytes_unchanged"] = report["profile_before"] == report["profile_after"]
                    rows = caller.read_events(profile["events"], complete=True)
                    raw = caller.read_bytes(profile["events"], MAX_REPORT)
                    report["original_transcript"] = caller.write_new(args.report.parent / "nvda-events.ndjson", raw)
                    completion_raw = caller.read_bytes(profile["completion_path"], 65536)
                    completion_row = json.loads(completion_raw.decode("ascii"),
                                                object_pairs_hook=caller.unique_object)
                    completion = dict(record=completion_row, transcript=raw,
                        session_nonce=profile["session_nonce"], observer_path=str(profile["package"] / "observer.py"))
                    report["closed_observer"] = contracts.observer_completion(
                        completion, rows, nvda.pid, os.getpid())
                    report["original_observer_completion"] = caller.write_new(
                        args.report.parent / "observer-complete.json", completion_raw)
                    require(rows and rows[-1].get("kind") == "stopped",
                            "The actual current-product observer did not close completely.")
                    report["configuration_after"] = caller.check_configuration(rows[-1],
                        profile=profile["profile"], observer=profile["package"] / "observer.py",
                        output_device=output_device)
                    require(report["configuration_before"] == report["configuration_after"],
                            "The actual selected private speech, keyboard or render route changed.")
                except BaseException as error:
                    first = keep(first, error, "Closed original profile/transcript readmission")
            if "product_module_origins_before" in report:
                try:
                    report["product_module_origins_after"] = retain_product_origins(
                        product, catalog, held, caller, retained,
                        previous=report["product_module_origins_before"])
                except BaseException as error:
                    first = keep(first, error, "Final current-product module origins")
            try:
                report["checkout_identity_after"] = dict(
                    product=identity(product, PRODUCT), helpers=identity(helpers, HELPERS),
                    control=identity(control, {"commit": args.control_commit}))
                require(report["checkout_identity_after"] == before,
                        "A current product, helper or controller checkout changed during execution.")
            except BaseException as error:
                first = keep(first, error, "Final independent checkout identities")
        if first is not None:
            raise first.with_traceback(first.__traceback__)
        require(capture_result is not None and rows is not None and report["keyboard"]["sent"] is True,
                "The current product script/capture observation is incomplete.")
        wav = caller.read_bytes(args.report.parent / "owned-process.wav", contracts.MAX_PCM + 1024)
        caller.require_focus_admission(report, rows)
        report["binding"] = contracts.bind_interval(capture_result, rows, wav,
            nvda_pid=nvda.pid, target_pid=os.getpid(), hwnd=report["edit_hwnd"],
            source=report["source_text"], marker=report["spoken_marker"],
            after_sequence=report["after_sequence"], expected_origins=origins,
            gesture_window={key: report["keyboard"][key] for key in ("before_qpc", "after_qpc")},
            completion=completion)
        report["current_product_reader"]["status"] = "CURRENT_SOURCE_READER_EXERCISED"
    report["status"] = "SCRIPT_SYNTH_PROCESS_PCM_OBSERVED"



def validate_product_observation(report, product, catalog, caller, rows, originals, control_commit):
    """Re-admit current product claims alongside the unchanged helper binder."""
    require(report.get("status") == "SCRIPT_SYNTH_PROCESS_PCM_OBSERVED"
            and report.get("binding", {}).get("status") == "SCRIPT_SYNTH_PCM_INTERVAL_OBSERVED"
            and report.get("product") == PRODUCT and report.get("helpers") == HELPERS
            and report.get("control") == control_commit
            and report.get("source_commit") == HELPERS["commit"],
            "The native report conflates current product, helper or controller identity.")
    identities = report.get("checkout_identity_before")
    require(type(identities) is dict and set(identities) == {"product", "helpers", "control"}
            and identities["product"] == PRODUCT and identities["helpers"] == HELPERS
            and type(identities["control"]) is dict and identities["control"].get("commit") == control_commit
            and report.get("checkout_identity_after") == identities,
            "The original current product/helper identities are incomplete or changed.")
    application = report.get("product_identity")
    require(type(application) is dict and application.get("application_installed") is False
            and application.get("source_uninstalled_required") is True,
            "Current-source evidence cannot adopt installed application code.")
    route = report.get("current_product_reader")
    require(type(route) is dict and route.get("schema") == "resonance-current-product-reader/1"
            and route.get("status") == "CURRENT_SOURCE_READER_EXERCISED"
            and route.get("product") == PRODUCT and route.get("helpers") == HELPERS
            and route.get("entry") == "CURRENT_PRODUCTION_CONSTRUCTORS_AND_MODAL_SHOW"
            and route.get("installed_product_acceptance") == route.get("complete_reader_acceptance") == "NOT_RUN"
            and route.get("source_mutation") == "NONE"
            and type(route.get("keyboard_gestures")) is int and route["keyboard_gestures"] == 1
            and all(route.get(key) is True for key in (
                "modal_before", "source_widget_readonly", "reader_modal_closed", "reader_window_closed",
                "desktop_window_closed", "gui_closed", "source_bytes_unchanged", "state_bytes_unchanged"))
            and route.get("actual_reader_type") == "carr_library.ui.reading_desk.ReadingDialog"
            and route.get("actual_desk_type") == "carr_library.reader.reading_desk.ReadingDesk"
            and route.get("actual_state_type") == "carr_library.reader.reading_state.ReadingState",
            "The actual current Reader lifecycle or source claims are incomplete.")
    require(report.get("product_owner_lifetime") == dict(schema=1, gui="SETTLED", desktop="SETTLED", reader="SETTLED"),
            "A created current-product window or worker owner remains pending.")
    executors = route.get("executors")
    require(type(executors) is dict and set(executors) == {"reader", "desktop"},
            "Both original product executors need positive settlement.")
    for name, observed in executors.items():
        require(type(observed) is dict and set(observed) == {
                "owner", "status", "owned_threads", "requested_by_production_close",
                "retained_until_stopped", "live_threads"}
                and observed["owner"] == name and observed["status"] == "SETTLED"
                and type(observed["owned_threads"]) is int and 0 <= observed["owned_threads"] <= 1
                and (name != "reader" or observed["owned_threads"] == 1)
                and observed["requested_by_production_close"] is True
                and observed["retained_until_stopped"] is True
                and type(observed["live_threads"]) is int and observed["live_threads"] == 0,
                "A current product executor is unclosed, late, foreign or stopped outside production close.")
    before, after = report.get("product_module_origins_before"), report.get("product_module_origins_after")
    require(type(before) is dict and type(after) is dict and 1 <= len(before) <= len(after) <= MAX_MODULES
            and all(name in before for name in REQUIRED_MODULES)
            and all(after.get(name) == row for name, row in before.items()),
            "The actual current-product origin inventory is absent, partial or changed.")
    total = 0
    for name, row in after.items():
        require(type(name) is str and name.split(".", 1)[0] in {"carr_library", "bootstrap"}
                and type(row) is dict and set(row) == {"path", "bytes", "sha256", "git_blob_sha1"},
                "An original current-product module record is malformed.")
        relative = Path(*name.split(".")[1:])
        base = Path("carr-library/src/carr_library" if name.startswith("carr_library") else "carr-library/bootstrap")
        possibilities = {str((base / relative / "__init__.py").as_posix())}
        if relative != Path("."):
            possibilities.add((base / relative.with_suffix(".py")).as_posix())
        require(row["path"] in possibilities and row["path"] in catalog
                and catalog[row["path"]]["mode"] in ("100644", "100755"),
                "An actual product module record points outside its exact source origin.")
        raw = catalog_source_bytes(Path(product) / row["path"], catalog[row["path"]])
        total += len(raw)
        require(total <= MAX_MODULE_BYTES and type(row["bytes"]) is int and row["bytes"] == len(raw)
                and row["sha256"] == sha256(raw).hexdigest()
                and row["git_blob_sha1"] == blob(raw) == catalog[row["path"]]["git_blob_sha1"],
                "A complete current-product module differs from the exact product tree.")
    source = originals["reader-source.txt"]
    state_before, state_after = originals["reader-state-before.json"], originals["reader-state-after.json"]
    require(type(source) is bytes and 0 < len(source) <= 16384
            and type(report.get("source_text")) is str and 0 < len(report["source_text"]) <= 1024
            and source == report["source_text"].encode("utf-8")
            and report["source_sha256"] == sha256(source).hexdigest()
            and route.get("source_file") == dict(bytes=len(source), sha256=sha256(source).hexdigest())
            and state_before == state_after and 0 < len(state_before) <= 65536,
            "The original current source or persisted state differs from the closed originals.")
    snapshots = route.get("before")
    require(type(snapshots) is dict and snapshots == route.get("after")
            and set(snapshots) == {"page", "persisted", "state"}
            and snapshots["page"] == snapshots["persisted"]
            and snapshots["state"] == dict(bytes=len(state_before), sha256=sha256(state_before).hexdigest()),
            "The actual displayed and persisted current source positions differ.")
    state = json.loads(state_before.decode("utf-8"), object_pairs_hook=caller.unique_object,
                       parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
    require(type(state) is dict and set(state) == {"kind", "version", "positions", "bookmarks"}
            and state["kind"] == "carr-reading-state" and type(state["version"]) is int
            and state["version"] == 1 and type(state["positions"]) is list and len(state["positions"]) == 1
            and state["bookmarks"] == [] and type(state["bookmarks"]) is list,
            "The complete actual Reader sidecar does not describe one synthetic current source.")
    position = state["positions"][0]
    require(type(position) is dict and set(position) == {"location", "updated_at"}
            and position["location"] == snapshots["persisted"]
            and type(position["updated_at"]) is str
            and re.fullmatch(r"[0-9]{4}(-[0-9]{2}){2}T[0-9]{2}(:[0-9]{2}){2}\.[0-9]{6}Z",
                             position["updated_at"]) is not None,
            "The original complete Reader state does not contain the claimed persisted position.")
    location = position["location"]
    require(type(location) is dict and set(location) == {
                "workspace", "edition", "revision", "kind", "index", "text_sha256", "asset_sha256"}
            and all(type(location[key]) is str and 0 < len(location[key]) <= 512
                    for key in ("workspace", "edition", "revision"))
            and location["kind"] == "logical_segment"
            and type(location["index"]) is int and location["index"] == 1
            and location["text_sha256"] == location["asset_sha256"] == sha256(source).hexdigest(),
            "The actual resume location is not this exact original text asset.")
    departure = route.get("focus_departure")
    require(type(departure) is dict and set(departure) == {
                "after_sequence", "through_sequence", "hwnd", "source", "event"}
            and type(departure["after_sequence"]) is int
            and type(departure["through_sequence"]) is int
            and 0 <= departure["after_sequence"] < departure["through_sequence"] < len(rows)
            and departure["through_sequence"] == report["focus_admission"]["after_sequence"]
            and departure["hwnd"] != report["edit_hwnd"],
            "The genuine current Reader focus departure is missing or stale.")
    actual = caller.observed_owned_edit(rows[:departure["through_sequence"]],
        nvda_pid=report["owned_nvda_pid"], target_pid=report["target_pid"],
        hwnd=departure["hwnd"], source=departure["source"], after_sequence=departure["after_sequence"])
    require(actual is not None and actual == departure["event"],
            "The original fresh focus event does not identify the owned current Reader departure control.")
    caller.require_focus_admission(report, rows)
    return dict(status="CURRENT_PRODUCT_READER_SCRIPT_SYNTH_PCM_OBSERVED",
                product=PRODUCT, helpers=HELPERS, control=control_commit,
                product_module_count_before=len(before), product_module_count_after=len(after),
                source_file=route["source_file"], persisted_source=location,
                native_edit_hwnd=report["edit_hwnd"], source_focus_departure=departure,
                executor_settlement=executors, binding_status=report.get("binding", {}).get("status"),
                installed_product_acceptance="NOT_RUN", complete_reader_acceptance="NOT_RUN",
                semantic_listening="NOT_RUN", acoustic_text_identity="NOT_ESTABLISHED",
                physical_hearing="NOT_RUN", owned_endpoint_cleanup="SEPARATE_REQUIRED_GATE")

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", required=True, type=Path)
    parser.add_argument("--helpers", required=True, type=Path)
    parser.add_argument("--control-commit", required=True)
    parser.add_argument("--nvda-receipt", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args(argv)
    require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode
            and sys.flags.utf8_mode == 1, "Use Windows Python -I -B -X utf8.")
    require(re.fullmatch("[0-9a-f]{40}", args.control_commit) is not None,
            "Use the exact immutable verification controller.")
    runner_temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    args.report = args.report.resolve()
    require(args.report.name == "report.json" and args.report.parent.is_relative_to(runner_temp)
            and args.report.parent != runner_temp, "Use a fresh report directory inside this owned run.")
    args.report.parent.mkdir(parents=True, exist_ok=False)
    report = dict(status="FAIL", source_commit=HELPERS["commit"], product=PRODUCT, helpers=HELPERS,
        control=args.control_commit, observation="SELECTED_NVDA_SCRIPT_SYNTH_PROCESS_PCM",
        semantic_listening="NOT_RUN", acoustic_text_identity="NOT_ESTABLISHED",
        physical_hearing="NOT_RUN", product_reader_acceptance="NOT_RUN",
        device_driver_actions="NONE", privacy_trust_default_route_changes="NONE",
        prior_render_and_capture_failures="UNCHANGED")
    first = None
    try:
        run(args, report)
    except BaseException as error:
        first = error
        report["error"] = "".join(traceback.format_exception(error))
    try:
        raw = (json.dumps(report, ensure_ascii=True, allow_nan=False, indent=2) + "\n").encode("ascii")
        require(len(raw) <= MAX_REPORT, "The complete current-product native report exceeds its bound.")
        with args.report.open("xb") as stream:
            require(stream.write(raw) == len(raw), "The complete current-product native report write was short.")
        print("CURRENT_PRODUCT_READER_OBSERVATION " + json.dumps(dict(
            status=report["status"], product=PRODUCT, helpers=HELPERS,
            report=dict(bytes=len(raw), sha256=sha256(raw).hexdigest())),
            ensure_ascii=True, allow_nan=False), flush=True)
    except BaseException as error:
        first = keep(first, error, "Original current-product report retention")
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
