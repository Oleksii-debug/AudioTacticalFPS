"""Portable boundaries for the current-product NVDA controller.

These are finite source fixtures, including real private Git repositories,
real current ReadingState parsing, actual helper focus/gesture functions and
actual owned stdlib child processes. Windows audio/NVDA/device queries NOT_RUN.
"""
from contextlib import contextmanager, ExitStack
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import importlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
HELPERS = Path(os.environ["CURRENT_PRODUCT_HELPERS"]).resolve(strict=True)
PRODUCT = Path(os.environ["CURRENT_PRODUCT_ROOT"]).resolve(strict=True)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


route = load("_current_product_route_contract_driver", ROOT / "scripts/windows_current_product_nvda_reader.py")
diagnostic = load("_current_product_route_contract_diagnostic", ROOT / "scripts/observe_owned_endpoint_cleanup.py")
caller = route.load_exact(HELPERS / "carr-library/scripts/windows_nvda_process_loopback_smoke.py",
                          "_current_product_route_contract_caller", route.CALLER_BLOB)
reader_helper = caller.load_source("windows_nvda_reader_smoke")
capture = caller.load_source("windows_process_loopback")
observer = caller.load_source("nvda_process_loopback_observer")
family = capture.owned_job_support()
cable_fixture = load("_current_product_route_cable_fixture",
                     HELPERS / "carr-library/tests/ui/test_nvda_vbcable_receipt.py")


def git_command(root, *args):
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    return subprocess.run(["git", "-C", str(root), *args], env=env, check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10).stdout


def new_repository(root, value):
    root.mkdir()
    files = {
        "carr-library/src/carr_library/__init__.py": "VALUE = " + repr(value) + "\n",
        "carr-library/src/carr_library/module.py": "VALUE = " + repr(value) + "\n",
        "carr-library/src/carr_library/ns/part.py": "VALUE = " + repr(value) + "\n",
        "carr-library/bootstrap/__init__.py": "VALUE = " + repr(value) + "\n",
    }
    for path, content in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")
    git_command(root, "init", "--quiet")
    git_command(root, "add", ".")
    git_command(root, "-c", "user.name=Source contract", "-c", "user.email=source-contract@example.invalid",
                "commit", "--quiet", "-m", "Finite current-source contract")
    return root


def new_empty_package_repository(root):
    new_repository(root, 57)
    for name in route.REQUIRED_MODULES:
        if name in ("carr_library", "bootstrap"):
            continue
        path = root / "carr-library/src" / Path(*name.split(".")).with_suffix(".py")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("VALUE = 57\n", encoding="utf-8", newline="\n")
    (root / "carr-library/src/carr_library/ui/__init__.py").write_bytes(b"")
    git_command(root, "add", ".")
    git_command(root, "-c", "user.name=Source contract", "-c", "user.email=source-contract@example.invalid",
                "commit", "--quiet", "-m", "Actual empty tracked package fixture")
    return root


def passive_focus_fixture(target_pid, hwnd, source, label, *, focus_pid=None):
    """Execute the unchanged passive producer with only its external NVDA APIs inert."""
    names = ("api", "config", "controlTypes", "core", "globalCommands", "globalPluginHandler",
             "globalVars", "keyboardHandler", "scriptHandler", "speech", "speech.extensions",
             "synthDriverHandler", "textInfos", "versionInfo")
    modules = {name: ModuleType(name) for name in names}
    role = SimpleNamespace(name="EDITABLETEXT")
    modules["controlTypes"].Role = SimpleNamespace(EDITABLETEXT=role)
    modules["textInfos"].POSITION_ALL = object()
    def make_text_info(position):
        if position is not modules["textInfos"].POSITION_ALL:
            raise AssertionError("The real passive producer must request the complete text.")
        return SimpleNamespace(text=source)
    focused = SimpleNamespace(processID=target_pid if focus_pid is None else focus_pid,
        windowHandle=hwnd, role=role, name=label, makeTextInfo=make_text_info,
        states=[SimpleNamespace(name=value) for value in ("FOCUSED", "FOCUSABLE", "MULTILINE", "READONLY")])
    modules["api"].getFocusObject = lambda: focused
    modules["globalPluginHandler"].GlobalPlugin = object
    modules["speech"].__path__ = []
    modules["speech"].commands = modules["speech"].manager = modules["speech"].sayAll = SimpleNamespace()
    modules["speech"].extensions = modules["speech.extensions"]
    modules["speech.extensions"].pre_speechQueued = modules["speech.extensions"].pre_speechCanceled = object()
    with patch.dict(sys.modules, modules):
        plugin_type = observer.plugin_class(None)
        plugin = plugin_type.__new__(plugin_type)
        plugin.recorder = SimpleNamespace(target_pid=target_pid)
        return plugin.focus()


@contextmanager
def imported_product(root, *names):
    previous = {name: module for name, module in sys.modules.items()
                if name.split(".", 1)[0] in {"carr_library", "bootstrap"}}
    if previous:
        raise AssertionError("The source fixture must start without ambient product modules.")
    try:
        with route.product_import_scope(root):
            yield tuple(importlib.import_module(name) for name in names)
    finally:
        for name in tuple(sys.modules):
            if name.split(".", 1)[0] in {"carr_library", "bootstrap"}:
                del sys.modules[name]


class ExactSourceBoundaries(unittest.TestCase):
    def test_two_real_git_roots_ignore_inherited_repository_and_config_overrides(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            first = new_repository(base / "first", 1)
            other = new_repository(base / "other", 2)
            expected = route.git(first, "rev-parse", "HEAD")
            overrides = dict(GIT_DIR=str(other / ".git"), GIT_WORK_TREE=str(other),
                GIT_INDEX_FILE=str(other / ".git/index"), GIT_CONFIG_COUNT="1",
                GIT_CONFIG_KEY_0="core.worktree", GIT_CONFIG_VALUE_0=str(other),
                GIT_OBJECT_DIRECTORY=str(other / ".git/objects"))
            with patch.dict(os.environ, overrides):
                saved = dict(os.environ)
                self.assertEqual(route.git(first, "rev-parse", "HEAD"), expected)
                self.assertEqual(route.git(first, "show", "HEAD:carr-library/src/carr_library/module.py"), "VALUE = 1\n")
                self.assertEqual(dict(os.environ), saved)
            self.assertNotEqual(expected, route.git(other, "rev-parse", "HEAD"))

    def test_independent_roots_refuse_aliases_and_nested_sources(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            roots = [base / name for name in ("product", "helpers", "control")]
            for root in roots:
                root.mkdir()
            self.assertEqual(route.independent_roots(*roots), tuple(path.resolve() for path in roots))
            with self.assertRaises(ValueError):
                route.independent_roots(roots[0], roots[0], roots[2])
            nested = roots[0] / "helpers"
            nested.mkdir()
            with self.assertRaises(ValueError):
                route.independent_roots(roots[0], nested, roots[2])

    def test_actual_module_paths_and_bytes_are_bound_to_the_selected_tree(self):
        with TemporaryDirectory() as tmp:
            root = new_repository(Path(tmp) / "product", 11)
            catalog = route.source_catalog(root)
            with imported_product(root, "carr_library.module", "bootstrap") as (module, bootstrap):
                before = route.product_origins(root, catalog, required=("carr_library.module", "bootstrap"))
                self.assertEqual(before["carr_library.module"]["git_blob_sha1"],
                                 catalog["carr-library/src/carr_library/module.py"]["git_blob_sha1"])
                self.assertEqual(route.product_origins(root, catalog,
                    required=("carr_library.module", "bootstrap"), previous=before), before)
                Path(module.__file__).write_text("VALUE = 12\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "exact tree"):
                    route.product_origins(root, catalog, required=("carr_library.module", "bootstrap"))

    def test_foreign_module_or_package_search_path_cannot_reuse_current_identity(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = new_repository(base / "product", 21)
            other = new_repository(base / "foreign", 22)
            catalog = route.source_catalog(root)
            with imported_product(root, "carr_library.module") as (module,):
                original = module.__file__
                module.__file__ = str(other / "carr-library/src/carr_library/module.py")
                with self.assertRaisesRegex(ValueError, "another checkout"):
                    route.product_origins(root, catalog, required=("carr_library.module",))
                module.__file__ = original
                package = sys.modules["carr_library"]
                package.__path__.append(str(other / "carr-library/src/carr_library"))
                with self.assertRaisesRegex(ValueError, "another source directory"):
                    route.product_origins(root, catalog, required=("carr_library.module",))

    def test_actual_namespace_package_keeps_only_its_current_tracked_directory(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = new_repository(base / "product", 25)
            other = new_repository(base / "foreign", 26)
            catalog = route.source_catalog(root)
            with imported_product(root, "carr_library.ns.part"):
                observed = route.product_origins(root, catalog, required=("carr_library.ns.part",))
                self.assertIn("carr_library.ns.part", observed)
                namespace = sys.modules["carr_library.ns"]
                namespace.__path__.append(str(other / "carr-library/src/carr_library/ns"))
                with self.assertRaisesRegex(ValueError, "namespace package"):
                    route.product_origins(root, catalog, required=("carr_library.ns.part",))

    def test_import_scope_refuses_preloaded_product_and_restores_real_search_path(self):
        before = list(sys.path)
        with TemporaryDirectory() as tmp:
            root = new_repository(Path(tmp) / "product", 31)
            with imported_product(root, "carr_library") as _:
                with self.assertRaisesRegex(ValueError, "ambient product"):
                    with route.product_import_scope(root):
                        self.fail("A preloaded product must not enter a second current-source scope.")
            self.assertEqual(sys.path, before)

    def test_oversized_source_is_refused_before_opening_and_complete_blob_controls_execution(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.py"
            path.write_bytes(b"x" * 33)
            with patch.object(Path, "open", side_effect=AssertionError("The oversized file must not open")):
                with self.assertRaisesRegex(ValueError, "oversized"):
                    route.source_bytes(path, 32)
            raw = b"VALUE = 47\n"
            path.write_bytes(raw)
            module = route.load_exact(path, "_finite_current_source_loader", route.blob(raw))
            try:
                self.assertEqual(module.VALUE, 47)
                with self.assertRaisesRegex(ValueError, "namespace"):
                    route.load_exact(path, "_finite_current_source_loader", route.blob(raw))
                with self.assertRaisesRegex(ValueError, "Git blob"):
                    route.load_exact(path, "_finite_current_source_wrong_blob", "0" * 40)
            finally:
                sys.modules.pop("_finite_current_source_loader", None)

    def test_private_helper_graph_keeps_its_actual_helper_origin(self):
        self.assertEqual(len(family.records), 4)
        for name, module in family.modules.items():
            if getattr(module, "__file__", None) is not None:
                self.assertTrue(Path(module.__file__).resolve().is_relative_to(HELPERS))
                self.assertFalse(Path(module.__file__).resolve().is_relative_to(PRODUCT))
            self.assertFalse(name == "carr_library" or name.startswith("carr_library."))
        helper = route.source_catalog(HELPERS)
        current = route.source_catalog(PRODUCT)
        for record in family.records:
            path = "carr-library/" + record["path"]
            raw = route.source_bytes(HELPERS / path)
            self.assertEqual(helper[path]["mode"], "100644")
            self.assertEqual(record, dict(path=record["path"], bytes=len(raw),
                sha256=sha256(raw).hexdigest(), git_blob_sha1=route.blob(raw)))
            self.assertEqual(helper[path]["git_blob_sha1"], record["git_blob_sha1"])
            self.assertEqual(current[path]["git_blob_sha1"],
                             route.blob(route.source_bytes(PRODUCT / path)))
        for name in ("cleanup", "capture_process"):
            path = "carr-library/src/carr_library/audio/" + name + ".py"
            self.assertNotEqual(current[path]["git_blob_sha1"], helper[path]["git_blob_sha1"])


    def test_actual_empty_tracked_package_is_imported_and_retained_through_the_owner_scope(self):
        with imported_product(PRODUCT, "carr_library.ui"):
            actual = route.product_origins(PRODUCT, route.source_catalog(PRODUCT),
                                           required=("carr_library.ui",))
            self.assertEqual(actual["carr_library.ui"], dict(
                path="carr-library/src/carr_library/ui/__init__.py", bytes=0,
                sha256=sha256(b"").hexdigest(), git_blob_sha1=route.blob(b"")))
        with TemporaryDirectory() as tmp:
            root = new_empty_package_repository(Path(tmp) / "product")
            catalog = route.source_catalog(root)
            path = root / "carr-library/src/carr_library/ui/__init__.py"
            streams, original_open = [], Path.open
            def opened(selected, *args, **kwargs):
                stream = original_open(selected, *args, **kwargs)
                if selected == path and args and args[0] == "rb":
                    streams.append(stream)
                return stream
            with imported_product(root, *route.REQUIRED_MODULES):
                with patch.object(Path, "open", opened):
                    with ExitStack() as held:
                        retained = set()
                        records = route.retain_product_origins(root, catalog, held, caller, retained)
                        self.assertIn("carr_library.ui", records)
                        self.assertEqual(records["carr_library.ui"]["bytes"], 0)
                        self.assertEqual(records["carr_library.ui"]["git_blob_sha1"], route.blob(b""))
                        self.assertEqual(retained, {row["path"] for row in records.values()})
                        self.assertTrue(any(not stream.closed for stream in streams))
                        self.assertEqual(route.product_origins(root, catalog, previous=records), records)
                    self.assertTrue(streams)
                    self.assertTrue(all(stream.closed for stream in streams))

    def test_empty_package_cannot_hide_changed_missing_untracked_or_wrong_catalog_source(self):
        with TemporaryDirectory() as tmp:
            root = new_empty_package_repository(Path(tmp) / "product")
            catalog = route.source_catalog(root)
            relative = "carr-library/src/carr_library/ui/__init__.py"
            path = root / relative
            with imported_product(root, *route.REQUIRED_MODULES):
                for mutation in (
                    lambda value: value.pop(relative),
                    lambda value: value[relative].update(git_blob_sha1="0" * 40),
                    lambda value: value[relative].update(mode="120000"),
                ):
                    changed = deepcopy(catalog)
                    mutation(changed)
                    with self.assertRaises(ValueError):
                        route.product_origins(root, changed)
                path.write_bytes(b"# changed formerly empty source\n")
                with self.assertRaisesRegex(ValueError, "empty product source"):
                    route.product_origins(root, catalog)
                path.unlink()
                with self.assertRaises(OSError):
                    route.product_origins(root, catalog)

    def test_empty_original_reader_closes_and_preserves_first_error_after_real_source_change(self):
        with TemporaryDirectory() as tmp:
            root = new_empty_package_repository(Path(tmp) / "product")
            relative = "carr-library/src/carr_library/ui/__init__.py"
            path, admitted = root / relative, route.source_catalog(root)[relative]
            streams, original_open = [], Path.open
            def opened(selected, *args, **kwargs):
                stream = original_open(selected, *args, **kwargs)
                if selected == path and args and args[0] == "rb":
                    streams.append(stream)
                return stream
            with patch.object(Path, "open", opened):
                with self.assertRaisesRegex(ValueError, "empty product source"):
                    with route.held_empty_product_source(path, admitted):
                        path.write_bytes(b"# changed during held lifetime\n")
                self.assertTrue(streams)
                self.assertTrue(all(stream.closed for stream in streams))
                path.write_bytes(b"")
                original = ValueError("original selected Reader failure")
                with self.assertRaises(ValueError) as caught:
                    with route.held_empty_product_source(path, admitted):
                        path.write_bytes(b"# changed during failure cleanup\n")
                        raise original
                self.assertIs(caught.exception, original)
                self.assertTrue(all(stream.closed for stream in streams))
                self.assertTrue(any("retained empty product source" in note for note in original.__notes__))

    def test_empty_product_catalog_does_not_enable_empty_explicit_code_loaders(self):
        with TemporaryDirectory() as tmp:
            root = new_empty_package_repository(Path(tmp) / "product")
            relative = "carr-library/src/carr_library/ui/__init__.py"
            path, admitted = root / relative, route.source_catalog(root)[relative]
            self.assertEqual(route.catalog_source_bytes(path, admitted), b"")
            with patch.object(Path, "open", side_effect=AssertionError("An empty explicit loader must not open")):
                with self.assertRaisesRegex(ValueError, "empty"):
                    route.source_bytes(path)
                with self.assertRaisesRegex(ValueError, "empty"):
                    route.load_exact(path, "_empty_explicit_source_refused", route.blob(b""))
            self.assertNotIn("_empty_explicit_source_refused", sys.modules)
            for changed in (
                dict(admitted, git_blob_sha1=route.blob(b"x")),
                dict(admitted, mode="120000"),
                dict(admitted, extra=True),
            ):
                with self.assertRaises(ValueError):
                    with route.held_empty_product_source(path, changed):
                        self.fail("Only the exact regular tracked empty Git blob may open.")


    def test_empty_reader_final_failures_are_not_hidden_by_an_outer_exception_handler(self):
        with TemporaryDirectory() as tmp:
            root = new_empty_package_repository(Path(tmp) / "product")
            relative = "carr-library/src/carr_library/ui/__init__.py"
            path, admitted = root / relative, route.source_catalog(root)[relative]
            try:
                raise LookupError("unrelated active outer exception")
            except LookupError:
                with self.assertRaisesRegex(ValueError, "empty product source"):
                    with route.held_empty_product_source(path, admitted):
                        path.write_bytes(b"# changed during otherwise normal scope\n")
            path.write_bytes(b"")
            streams, original_open = [], Path.open
            class FailingClose:
                def __init__(self, stream):
                    self.stream = stream
                def __getattr__(self, name):
                    return getattr(self.stream, name)
                def close(self):
                    self.stream.close()
                    raise OSError("finite empty-source close failure")
            def opened(selected, *args, **kwargs):
                stream = original_open(selected, *args, **kwargs)
                if selected == path and args and args[0] == "rb":
                    streams.append(stream)
                    return FailingClose(stream)
                return stream
            with patch.object(Path, "open", opened):
                try:
                    raise LookupError("unrelated active outer exception")
                except LookupError:
                    with self.assertRaisesRegex(OSError, "finite empty-source close failure"):
                        with route.held_empty_product_source(path, admitted):
                            pass
                original = ValueError("original body failure before close")
                with self.assertRaises(ValueError) as caught:
                    with route.held_empty_product_source(path, admitted):
                        raise original
                self.assertIs(caught.exception, original)
                self.assertTrue(any("finite empty-source close failure" in note for note in original.__notes__))
            self.assertEqual(len(streams), 2)
            self.assertTrue(all(stream.closed for stream in streams))



class ActualStateAndExecutorBoundaries(unittest.TestCase):
    def state_fixture(self, directory):
        module = importlib.import_module("carr_library.reader.reading_state")
        text = "Current source state fixture."
        digest = sha256(text.encode()).hexdigest()
        location = module.ReadingLocation("workspace-fixture", "edition-fixture", "revision-fixture",
                                         "logical_segment", 1, digest, digest)
        state = module.ReadingState(directory)
        raw = module._encode({(location.workspace, location.edition):
                              (location, "2026-12-04T00:00:00.000001Z")}, {}).encode("utf-8")
        state.path.write_bytes(raw)
        control = SimpleNamespace(value=text, editable=False)
        control.GetValue = lambda: control.value
        control.IsEditable = lambda: control.editable
        page = SimpleNamespace(ordinal=1, total=1, raw_text=text, location=location)
        reader = SimpleNamespace(busy=False, text=control,
                                 controller=SimpleNamespace(current=page, save_warning=None))
        return state, reader, text, location, raw

    def test_actual_current_state_reader_matches_exact_seeded_sidecar_and_source(self):
        with TemporaryDirectory() as tmp, imported_product(PRODUCT, "carr_library.reader.reading_state"):
            state, reader, text, location, raw = self.state_fixture(Path(tmp))
            snapshot, original = route.product_page_snapshot(
                reader, state, location.workspace, location.edition, text)
            self.assertEqual(original, raw)
            self.assertEqual(snapshot["page"], snapshot["persisted"])
            self.assertEqual(snapshot["state"]["sha256"], sha256(raw).hexdigest())
            reader.text.value = text + " changed"
            with self.assertRaisesRegex(ValueError, "readonly product page"):
                route.product_page_snapshot(reader, state, location.workspace, location.edition, text)

    def test_changed_actual_sidecar_or_unsaved_page_cannot_supply_a_persisted_witness(self):
        with TemporaryDirectory() as tmp, imported_product(PRODUCT, "carr_library.reader.reading_state"):
            state, reader, text, location, raw = self.state_fixture(Path(tmp))
            value = json.loads(raw)
            value["positions"][0]["location"]["index"] = 2
            state.path.write_text(json.dumps(value), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "persist"):
                route.product_page_snapshot(reader, state, location.workspace, location.edition, text)
            state.path.write_bytes(raw)
            reader.controller.save_warning = "The source position could not be saved."
            with self.assertRaisesRegex(ValueError, "persistence"):
                route.product_page_snapshot(reader, state, location.workspace, location.edition, text)

    def test_real_executor_is_not_released_until_its_actual_thread_stops(self):
        executor = ThreadPoolExecutor(max_workers=1)
        self.assertEqual(executor.submit(lambda: 7).result(timeout=2), 7)
        executor.shutdown(wait=False, cancel_futures=True)
        observed = {}
        first = route.settle_executor(executor, "reader", observed, None, deadline=time.monotonic() + 2)
        self.assertIsNone(first)
        self.assertEqual(observed["owned_threads"], 1)
        self.assertEqual(observed["status"], "SETTLED")
        self.assertTrue(observed["requested_by_production_close"])
        self.assertEqual(observed["live_threads"], 0)

    def test_real_late_executor_settlement_preserves_the_earlier_failure(self):
        started, release = threading.Event(), threading.Event()
        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(lambda: (started.set(), release.wait(2)))
        self.assertTrue(started.wait(2))
        executor.shutdown(wait=False, cancel_futures=True)
        original = ValueError("original selected-action refusal")
        def clock():
            release.set()
            return 2.0
        observed = {}
        try:
            first = route.settle_executor(executor, "reader", observed, original, deadline=1.0, clock=clock)
        finally:
            release.set()
            executor.shutdown(wait=True)
        self.assertIs(first, original)
        self.assertTrue(future.done())
        self.assertEqual(observed["status"], "SETTLED_AFTER_DEADLINE")
        self.assertTrue(observed["retained_until_stopped"])
        self.assertIn("deadline", " ".join(first.__notes__))

    def test_failure_cleanup_of_the_exact_executor_does_not_claim_production_close(self):
        executor = ThreadPoolExecutor(max_workers=1)
        executor.submit(lambda: None).result(timeout=2)
        observed = {}
        first = route.settle_executor(executor, "desktop", observed, None, deadline=time.monotonic() + 2)
        self.assertIsInstance(first, ValueError)
        self.assertFalse(observed["requested_by_production_close"])
        self.assertEqual(observed["live_threads"], 0)



class ReaderActionWiring(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.events = Path(self.temporary.name) / "events.ndjson"
        self.pid, self.nvda_pid = os.getpid(), os.getpid() + 100000
        self.marker = reader_helper.spoken_source_marker("0" * 32)
        self.source = "Current product reader source " + self.marker + "."
        self.rows, self.keys = [], []
        self.observer_stream = io.BytesIO()
        self.recorder = observer.Recorder(self.observer_stream,
            lambda: dict(ticks=str((len(self.rows) + 1) * 10), frequency="1000"), self.nvda_pid, self.pid)
        self.on_modifier = self.before_focus = None
        self.append_focus = True
        self.focus = None
        self.text = SimpleNamespace(value=self.source, caret=0)
        self.text.GetValue = lambda: self.text.value
        self.text.GetInsertionPoint = lambda: self.text.caret
        self.text.SetInsertionPoint = lambda value: setattr(self.text, "caret", value)
        self.text.IsEditable = lambda: False
        self.text.GetHandle = lambda: 200
        def focus_text():
            self.focus = self.text
            if self.before_focus is not None:
                self.before_focus()
            if self.append_focus:
                self.append("focus", focus=self.focus_record(200, self.source, "Full source page or text segment"))
        self.text.SetFocus = focus_text
        self.dialog = SimpleNamespace(Raise=lambda: None, GetHandle=lambda: 100, IsModal=lambda: True)
        self.simulator = SimpleNamespace(KeyDown=self.key_down, Char=self.command, KeyUp=self.key_up)
        wx = SimpleNamespace(Window=SimpleNamespace(FindFocus=lambda: self.focus),
            UIActionSimulator=lambda: self.simulator, WXK_DOWN=40, WXK_INSERT=45, MilliSleep=lambda _: None)
        def owner(hwnd, output):
            output._obj.value = self.pid
            return 1
        native = SimpleNamespace(GetForegroundWindow=lambda: 100, GetWindowThreadProcessId=owner)
        session = route.ProductReader.__new__(route.ProductReader)
        session.wx, session.native, session.reader_helper, session.caller = wx, native, reader_helper, caller
        session.reader = SimpleNamespace(text=self.text, dialog=self.dialog)
        session.nvda = SimpleNamespace(pid=self.nvda_pid, poll=lambda: None)
        session.source, session.marker, session.events, session.focus_after = self.source, self.marker, self.events, 2
        session.deadline = time.monotonic() + 120
        session.gui = SimpleNamespace(Yield=lambda: None)
        # The fixture has no asynchronous OS delivery or wall-clock waiting.
        # Actual selected_action still calls both original focus/gesture helpers.
        session.pump = lambda predicate, seconds, deadline=None: predicate()
        session.report = dict(owned_nvda_pid=self.nvda_pid, target_pid=self.pid, edit_hwnd=200,
            source_text=self.source, source_sha256=sha256(self.source.encode()).hexdigest(),
            current_product_reader=dict(keyboard_gestures=0),
            focus_admission=dict(schema="resonance-owned-edit-focus-admission/1", status="WAITING",
                maximum_focus_wait_seconds=4, maximum_action_seconds=16, after_sequence=2, checks=[]))
        self.session = session
        self.append("ready")
        self.append("focus", focus=self.focus_record(201, "Current position fixture.",
                                                     "Current source location and verification status"))
        self.ticks = 1000

    def tearDown(self):
        self.recorder.close(lambda: {})
        self.temporary.cleanup()

    def focus_record(self, hwnd, source, name):
        owned, value = passive_focus_fixture(self.pid, hwnd, source, name)
        self.assertTrue(owned)
        return value

    def append(self, kind, **fields):
        self.rows.append(self.recorder.emit(kind, **fields))
        self.events.write_bytes(self.observer_stream.getvalue())

    def qpc(self):
        self.ticks += 10
        return dict(ticks=str(self.ticks), frequency="1000")

    def key_down(self, key):
        self.keys.append(("down", key))
        if self.on_modifier is not None:
            self.on_modifier()
        return True

    def key_up(self, key):
        self.keys.append(("up", key))
        return True

    def command(self, key):
        self.keys.append(("command", key))
        self.append("queued", execution=dict(status="OBSERVED_EXECUTING_SELECTED_SAY_ALL"),
                    text=[self.source])
        self.append("synth", text=[self.source], synth_token="fixture-synth", indices=[1])
        self.append("index", synth_token="fixture-synth", index=1)
        self.append("done", synth_token="fixture-synth")
        return True

    def act(self):
        return self.session.selected_action(
            dict(target=dict(pid=self.nvda_pid), capture_started=True), self.qpc)

    def test_actual_new_action_uses_original_focus_consumer_and_one_owned_gesture(self):
        self.act()
        report = self.session.report
        self.assertEqual(self.keys, [("down", 45), ("command", 40), ("up", 45)])
        self.assertEqual(report["current_product_reader"]["keyboard_gestures"], 1)
        self.assertEqual(len(report["focus_admission"]["checks"]), 3)
        self.assertEqual(report["observed_done"]["kind"], "done")
        self.assertIs(caller.require_focus_admission(report, caller.read_events(self.events)),
                      report["focus_admission"])
        self.assertTrue(all(row["focus_event"]["focus"]["hwnd"] == 200
                            for row in report["focus_admission"]["checks"]))

    def test_stale_focus_before_the_real_departure_baseline_never_sends_a_key(self):
        self.rows[1]["focus"] = self.focus_record(200, self.source, "Full source page or text segment")
        self.events.write_text("".join(json.dumps(row) + "\n" for row in self.rows), encoding="ascii")
        self.append_focus = False
        with self.assertRaisesRegex(ValueError, "fresh"):
            self.act()
        self.assertEqual(self.keys, [])

    def test_foreign_focus_between_modifier_and_command_releases_only_owned_insert(self):
        self.on_modifier = lambda: self.append("focus", focus=self.focus_record(299, "foreign", "Foreign"))
        with self.assertRaisesRegex(ValueError, "lost native or observed"):
            self.act()
        self.assertEqual(self.keys, [("down", 45), ("up", 45)])
        self.assertFalse(self.session.report["keyboard"]["sent"])

    def test_changed_real_control_caret_or_text_never_sends_the_command(self):
        self.on_modifier = lambda: setattr(self.text, "caret", 1)
        with self.assertRaisesRegex(ValueError, "caret"):
            self.act()
        self.assertEqual(self.keys, [("down", 45), ("up", 45)])

    def test_unknown_observer_kind_before_fresh_focus_cannot_supply_admission(self):
        self.before_focus = lambda: self.append("unknown_kind")
        with self.assertRaisesRegex(ValueError, "fresh"):
            self.act()
        self.assertEqual(self.keys, [])

    def test_observer_error_before_fresh_focus_cannot_supply_admission(self):
        self.before_focus = lambda: self.append("observer_error")
        with self.assertRaisesRegex(ValueError, "fresh"):
            self.act()
        self.assertEqual(self.keys, [])

    def test_wrong_capture_owner_is_refused_before_any_native_key(self):
        with self.assertRaisesRegex(ValueError, "another process owner"):
            self.session.selected_action(dict(target=dict(pid=self.nvda_pid + 1),
                                              capture_started=True), self.qpc)
        self.assertEqual(self.keys, [])


    def test_actual_passive_focus_producer_and_recorder_emit_no_unobserved_control_name(self):
        self.act()
        rows = caller.read_events(self.events)
        emitted = [row for row in rows if row["kind"] == "focus"]
        self.assertEqual(len(emitted), 2)
        for row in emitted:
            self.assertEqual(set(row["focus"]),
                             {"owned", "process_id", "hwnd", "role", "text_info", "states"})
            self.assertNotIn("name", row["focus"])
            self.assertEqual(row["focus"]["process_id"], self.pid)
            self.assertEqual(row["focus"]["states"], ["FOCUSABLE", "FOCUSED", "MULTILINE", "READONLY"])
        self.assertEqual(rows, self.rows)
        self.assertIs(caller.require_focus_admission(self.session.report, rows),
                      self.session.report["focus_admission"])
        owned, foreign = passive_focus_fixture(self.pid, 200, self.source,
            "Full source page or text segment", focus_pid=self.pid + 1)
        self.assertFalse(owned)
        self.assertEqual(foreign, {"owned": False})


def prepared_fixture():
    runtime = cable_fixture.receipt()
    def pin(value):
        if type(value) is dict:
            for name, item in value.items():
                if name == "source_commit" and item == "1" * 40:
                    value[name] = route.HELPERS["commit"]
                else:
                    pin(item)
        elif type(value) is list:
            for item in value:
                pin(item)
    pin(runtime)
    reader_helper.validate_runtime_receipt(runtime)
    return runtime


class ReadOnlyCleanupBoundaries(unittest.TestCase):
    def spec(self, mode, audio, prepared):
        return diagnostic.query_spec(mode, audio, prepared, reader_helper, route.HELPERS,
                                     prepared["run_id"], prepared["run_attempt"])

    def test_exact_owned_relations_query_has_no_descendant_removal_or_mutation_verb(self):
        runtime = prepared_fixture()
        audio = deepcopy(runtime["audio_endpoint"])
        before = deepcopy(audio)
        spec = self.spec("device-relations", audio, runtime)
        self.assertEqual(spec["executable"], "pnputil.exe")
        self.assertEqual(spec["arguments"], ["/enum-devices", "/instanceid",
                         audio["ownership"]["device_id"], "/relations"])
        self.assertEqual(spec["maximum_attempts"], 1)
        self.assertEqual(spec["timeout_seconds"], 5.0)
        self.assertEqual(spec["max_stdout_bytes"], 65536)
        self.assertEqual(spec["max_stderr_bytes"], 65536)
        self.assertEqual(audio, before)

    def test_scm_query_requires_and_preserves_original_cleanup_refusal(self):
        runtime = prepared_fixture()
        audio = deepcopy(runtime["audio_endpoint"])
        with self.assertRaisesRegex(ValueError, "preserved original"):
            self.spec("service-after-refusal", audio, runtime)
        audio.update(cleanup="FAIL", cleanup_error="Exact original service/software-key absence refusal.")
        before = deepcopy(audio)
        spec = self.spec("service-after-refusal", audio, runtime)
        self.assertEqual(spec["executable"], "sc.exe")
        self.assertEqual(spec["arguments"], ["queryex", "VBAudioVACMME"])
        self.assertEqual(spec["original_cleanup_status"], "FAIL")
        self.assertEqual(spec["original_cleanup_error"], before["cleanup_error"])
        self.assertEqual(audio, before)

    def test_stale_foreign_partial_or_already_removed_ownership_cannot_supply_a_query(self):
        runtime = prepared_fixture()
        for mutation in (
            lambda value: value.update(run_id="different-run"),
            lambda value: value["ownership"].update(device_id=r"ROOT\MEDIA\0002"),
            lambda value: value["ownership"].update(service="AudioSrv"),
            lambda value: value.update(initial_state="PRESENT"),
            lambda value: value.update(install_started=False),
            lambda value: value.update(device_removal={"exit_code": 0}),
            lambda value: value.update(cleanup="PASS"),
        ):
            audio = deepcopy(runtime["audio_endpoint"])
            mutation(audio)
            with self.subTest(audio=audio.get("cleanup", "prepared")):
                with self.assertRaises((AssertionError, KeyError, TypeError, ValueError)):
                    self.spec("device-relations", audio, runtime)
        with self.assertRaises(ValueError):
            self.spec("remove-subtree", deepcopy(runtime["audio_endpoint"]), runtime)

    def test_actual_owned_fixture_child_retains_complete_nonzero_query_output(self):
        with TemporaryDirectory() as tmp:
            record = {}
            streams = diagnostic.execute([sys.executable, "-I", "-B", "-c",
                "import os,sys;os.write(1,b'original output');os.write(2,b'original error');sys.exit(17)"],
                Path(tmp) / "command", family, record)
            self.assertEqual(record["status"], "COMPLETE_READ_ONLY_OBSERVATION")
            self.assertEqual(record["exit_code"], 17)
            self.assertEqual(record["family_settlement"], "SETTLED")
            self.assertEqual(streams, dict(stdout=b"original output", stderr=b"original error"))
            self.assertTrue(record["stdout_complete"] and record["stderr_complete"])

    def test_actual_owned_fixture_overflow_retains_only_labelled_original_prefix_and_fails(self):
        with TemporaryDirectory() as tmp:
            record = {}
            streams = diagnostic.execute([sys.executable, "-I", "-B", "-c",
                "import os;os.write(1,b'x'*65537)"], Path(tmp) / "overflow", family, record)
            self.assertEqual(record["status"], "INCOMPLETE_READ_ONLY_OBSERVATION")
            self.assertEqual(record["family_settlement"], "SETTLED")
            self.assertFalse(record["stdout_complete"])
            self.assertEqual(record["stdout"]["observed_total_bytes"], 65537)
            self.assertEqual(streams["stdout"], b"x" * 65536)
            self.assertIn("budget", record["error"])

    def test_actual_owned_fixture_deadline_still_retains_positive_family_settlement(self):
        with TemporaryDirectory() as tmp:
            record = {}
            diagnostic.execute([sys.executable, "-I", "-B", "-c", "import time;time.sleep(2)"],
                               Path(tmp) / "deadline", family, record, seconds=.1)
            self.assertEqual(record["status"], "INCOMPLETE_READ_ONLY_OBSERVATION")
            self.assertEqual(record["family_settlement"], "SETTLED")
            self.assertIn("execution budget", record["error"])
            self.assertTrue(record["stdout_complete"] and record["stderr_complete"])
