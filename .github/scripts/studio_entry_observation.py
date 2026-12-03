"""Observe real Studio entry and normal close without an owner voice package.

This is a source/wx diagnostic on the exact hosted control Python. It is not
installed-package, model-inference, NVDA or whole-product qualification.
"""
from __future__ import annotations

import argparse
from hashlib import sha1, sha256
import importlib
import json
import os
from pathlib import Path
import stat
import struct
import sys
import threading
import time
import traceback
import unittest

PRODUCT_SHA = "7c61dc7f2cb20c1d89b816a57cd7427ea6633bf6"
PRODUCT_TREE = "9876c1e935cbf3e73c760da64a07b7027de41523"
UTILITY_BLOB = "2791de9b993ce9ac3f583e5312af509939dabfb9"
PINS = {
    "src/carr_library/ui/audio_studio.py": "dff85420242127731832836c0691b46caad0e2b9",
    "src/carr_library/ui/desktop_app.py": "ce541d2f05021d1f8ebc2a61a9a9ef8719822216",
    "src/carr_library/ui/workspace_shell.py": "08c5d4f238a9e0e8d8eded774db7ea8d945a6cdb",
    "src/carr_library/ui/studio_labels.py": "adb0f3f0a6dafbaf1a4cb7e526e841436e5f1400",
    "src/carr_library/application.py": "d45c03453663d96cfb15b0749292c7c04dcf7449",
    "src/carr_library/runtime_settings.py": "220220e164e82637839f3c3bad155f2ba0f887eb",
}
ENTRY_SECONDS = 120
HARD_SECONDS = 150
WAIT_MESSAGE = "Wait for the library operation or cancel it before opening Audio Studio."


def held_source(path, expected):
    path = Path(path)
    before = path.lstat()
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or getattr(before, "st_file_attributes", 0) & 1024
            or before.st_size > 2 * 1024**2):
        raise ValueError("Use the exact ordinary immutable diagnostic source.")
    with path.open("rb") as stream:
        held = os.fstat(stream.fileno())
        raw = stream.read(2 * 1024**2 + 1)
        after = os.fstat(stream.fileno())
    current = path.lstat()
    identity = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns)
    if (identity(before) != identity(held) or identity(held) != identity(after)
            or identity(after) != identity(current) or len(raw) != before.st_size
            or sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() != expected):
        raise ValueError("The pinned diagnostic source changed.")
    return raw


def construct_observed(constructor, parent, controller, state, row):
    """Delegate once, retain the real partial self on failure, preserve profilers."""
    previous = sys.getprofile()
    code = constructor.__init__.__code__
    row["factory_entered"] = True
    def observer(frame, event, argument):
        if previous is not None:
            previous(frame, event, argument)
        if event == "call" and frame.f_code is code:
            state["constructing"] = frame.f_locals.get("self")
    sys.setprofile(observer)
    try:
        view = constructor(parent, controller)
        state["view"] = view
        row["constructor"] = "RETURNED"
        return view
    except BaseException as error:
        row["constructor"] = "RAISED"
        row["constructor_error"] = type(error).__name__ + ": " + str(error)[:4096]
        row["constructor_traceback"] = traceback.format_exc()[-16384:]
        raise
    finally:
        if sys.getprofile() is observer:
            sys.setprofile(previous)
        else:
            row["profile_replaced_during_constructor"] = True


def refused_for_busy(row):
    """Only a witnessed production guard can authorize a second normal entry."""
    before, after = row["before"], row.get("after", {})
    return (row.get("returned") is True and not row.get("factory_entered")
            and not before.get("closing")
            and (before.get("working") is True or before.get("busy") is True)
            and after.get("status") == WAIT_MESSAGE)


def observe_submit(original, futures):
    def submitted(function, *args, **kwargs):
        future = original(function, *args, **kwargs)
        futures.append(future)
        return future
    return submitted


def workers_settled(frame, view, futures, parents):
    return (not frame.working and (view is None or not getattr(view, "busy", False))
            and all(future.done() for future in futures)
            and not any(parent == os.getpid() for parent in parents.values()))


def run(args, report, persist):
    if (sys.platform != "win32" or sys.version_info[:3] != (3, 11, 9)
            or struct.calcsize("P") != 8 or not sys.flags.isolated
            or not sys.dont_write_bytecode or not sys.flags.utf8_mode):
        raise RuntimeError("Use the exact isolated UTF-8 x64 hosted Python 3.11.9.")
    product = args.product.resolve(strict=True)
    sources = {name: held_source(product / name, pin) for name, pin in PINS.items()}
    support = {"__name__": "studio_entry_native_support", "__file__": str(args.utility)}
    utility_raw = held_source(args.utility, UTILITY_BLOB)
    exec(compile(utility_raw, str(args.utility), "exec"), support)
    sys.path[:0] = [str(product / "src"), str(product)]
    application = importlib.import_module("carr_library.application")
    desktop = importlib.import_module("carr_library.ui.desktop_app")
    studio = importlib.import_module("carr_library.ui.audio_studio")
    for module, relative in ((application, "src/carr_library/application.py"),
                             (desktop, "src/carr_library/ui/desktop_app.py"),
                             (studio, "src/carr_library/ui/audio_studio.py")):
        if Path(module.__file__).resolve(strict=True) != (product / relative).resolve(strict=True):
            raise AssertionError("A native entry module escaped the exact product checkout.")
    import wx
    if tuple(wx.VERSION[:3]) != (4, 2, 4):
        raise AssertionError("The actual native wxPython version differs.")
    from carr_library.runtime_settings import EngineProfileStore
    native, app = support["NativeWindows"](), wx.App(False)
    app.SetExitOnFrameDelete(False)
    work = args.work.resolve(strict=True)
    library = application.LibraryApp(work / "Бібліотека 🧪")
    workspace = library.create_workspace("Original source remains unchanged")
    topic = library.create_topic(workspace, "Synthetic voice setup")
    row = library.add_text(workspace, "Оригінал — Ω",
        "Original retained research. Початковий текст залишається незмінним.",
        authors=("Synthetic qualifier",), language="uk")
    source = library.assets.resolve(row["asset"])
    original = source.read_bytes()
    store = EngineProfileStore(library.root)
    if store.snapshot().profiles:
        raise AssertionError("Use a fresh local profile registry.")
    frame = desktop.DesktopFrame(library, ui_language=args.language)
    frame._open_workspace(workspace, topic)
    frame.SetSize((1180, 1020))
    app.SetTopWindow(frame)
    frame.Show()
    frame.Raise()
    state = {"view": None, "constructing": None, "returned": True, "futures": [],
             "phase": "historical-entry", "attempt": None, "close_requested": False,
             "frame_close_requested": False, "finishing": False, "finished": False,
             "scheduled": False}
    timer, done = [None], threading.Event()
    entry_deadline = time.monotonic() + ENTRY_SECONDS
    report.update(source_commit=PRODUCT_SHA, source_tree=PRODUCT_TREE,
        source_pins=PINS, utility_git_blob=UTILITY_BLOB, language=args.language,
        python=sys.version, wx=wx.version(), attempts=[], snapshots=[],
        scope="MODEL_FREE_SOURCE_NATIVE_STUDIO_ENTRY_OBSERVATION",
        historical_product="6ad9ede678a25e7a7c4f1ca7095c63a9053dd805",
        shared_entry_source="IDENTICAL_PINNED_STUDIO_DESKTOP_AND_WORKSPACE",
        installed_package="NOT_QUALIFIED", model_acquisition="NOT_PERFORMED",
        synthesis="NOT_REQUESTED", nvda="NOT_RUN", physical_keyboard="NOT_RUN")
    def live(window):
        return window is not None and bool(window) and not window.IsBeingDeleted()
    def view_value():
        return state["view"] if state["view"] is not None else state["constructing"]
    def snapshot(label):
        view = view_value()
        window = getattr(view, "dialog", None)
        observed = {"phase": label, "working": bool(frame.working),
                    "busy": bool(frame.busy), "closing": bool(frame._closing),
                    "active_scope": list(frame.active) if frame.active is not None else None,
                    "status": frame.status.GetValue()[:8192] if live(frame) else "<closed>",
                    "factory_entered": bool(state["attempt"] and state["attempt"].get("factory_entered")),
                    "view_created": state["view"] is not None,
                    "studio_busy": bool(getattr(view, "busy", False)),
                    "studio_closed": bool(getattr(view, "closed", False)),
                    "futures": [{"done": future.done(), "cancelled": future.cancelled()}
                                for future in state["futures"]]}
        foreground = int(native.user.GetForegroundWindow() or 0)
        observed["foreground"] = foreground
        if foreground and native.process_id(foreground) == os.getpid():
            observed["foreground_class"] = native.text(foreground, class_name=True)
            observed["foreground_title"] = native.text(foreground)[:4096]
        if live(window):
            observed["studio_hwnd"] = int(window.GetHandle())
            observed["studio_visible"] = bool(window.IsShown())
            observed["studio_modal"] = bool(window.IsModal())
            observed["studio_status"] = view.status.GetValue()[:8192] if hasattr(view, "status") else None
        if len(report["snapshots"]) < 64:
            report["snapshots"].append(observed)
        return observed
    def safely_observe(label):
        try:
            return snapshot(label)
        except BaseException as error:
            if len(report["observation_errors"]) < 4:
                report["observation_errors"].append(type(error).__name__ + ": " + str(error)[:1024])
            return {"observation_error": type(error).__name__}
    def persist_observation():
        try:
            persist()
        except BaseException as error:
            if len(report["observation_errors"]) < 4:
                report["observation_errors"].append("receipt: " + type(error).__name__)
    def factory(parent, controller):
        attempt = state["attempt"]
        view = construct_observed(studio.AudioStudioDialog, parent, controller, state, attempt)
        view.dialog.SetSize((1100, 900))
        view.executor.submit = observe_submit(view.executor.submit, state["futures"])
        safely_observe("factory-returned")
        persist_observation()
        return view
    def invoke(label):
        state["scheduled"] = False
        if state["finished"]:
            return
        if len(report["attempts"]) >= 2 or not state["returned"]:
            raise AssertionError("Only one historical entry and one witnessed ready retry are permitted.")
        state.update(view=None, constructing=None, returned=False, close_requested=False)
        attempt = {"label": label, "factory_entered": False, "returned": False}
        state["attempt"] = attempt
        attempt["before"] = safely_observe(label + ":before")
        report["attempts"].append(attempt)
        try:
            studio.AudioStudioActions(frame, studio_factory=factory).open()
        except BaseException:
            attempt["uncaught_error"] = traceback.format_exc()[-16384:]
            raise
        finally:
            state["returned"] = attempt["returned"] = True
            attempt["after"] = safely_observe(label + ":returned")
            persist_observation()
    def schedule_entry(label):
        if not state["scheduled"]:
            state["scheduled"] = True
            wx.CallAfter(invoke, label)
    def fail(error):
        if not report["errors"]:
            report["errors"].append(error[-16384:])
            report["first_failure"] = safely_observe("first-failure")
        state["finishing"] = True
        persist_observation()
    def request_close():
        view = view_value()
        window = getattr(view, "dialog", None)
        if live(window) and not state["close_requested"]:
            state["close_requested"] = True
            safely_observe("normal-studio-close-request")
            window.Close()
        if state["returned"] and workers_settled(frame, view, state["futures"], native.parents()):
            if not state["frame_close_requested"]:
                state["frame_close_requested"] = True
                frame.Close()
            if not live(frame) or frame._closing:
                active = [int(window.GetHandle()) for window in wx.GetTopLevelWindows()
                          if live(window) and window.IsShown()]
                executors = [getattr(owner, "executor", None) for owner in (frame, view)]
                threads = [thread for executor in executors if executor is not None
                           for thread in tuple(getattr(executor, "_threads", ()))]
                if not active and not any(thread.is_alive() for thread in threads):
                    state["finished"] = True
                    report["owned_cleanup"] = "PASS"
                    app.ExitMainLoop()
                    return True
        return False
    def tick():
        try:
            if state["finishing"]:
                if request_close():
                    return
            elif time.monotonic() >= entry_deadline:
                fail("The actual Studio entry/discovery observation reached its original 120-second bound.")
            elif state["attempt"] is None:
                schedule_entry("historical-immediate-entry")
            else:
                attempt = state["attempt"]
                view = state["view"]
                window = getattr(view, "dialog", None)
                if state["returned"]:
                    if refused_for_busy(attempt) and len(report["attempts"]) == 1:
                        if not frame.working and not frame.busy and not frame._closing:
                            state["attempt"]["ready_before_retry"] = safely_observe("actual-desktop-ready")
                            schedule_entry("after-observed-desktop-ready")
                    else:
                        report["entry_observation"] = ("CONSTRUCTOR_RAISED" if attempt.get("constructor") == "RAISED"
                            else "RETURNED_WITHOUT_READY_STUDIO")
                        state["finishing"] = True
                elif (live(window) and window.IsShown() and window.IsModal()
                      and int(native.user.GetForegroundWindow()) == int(window.GetHandle())
                      and workers_settled(frame, view, state["futures"], native.parents())):
                    report["entry_observation"] = "STUDIO_READY"
                    attempt["ready"] = safely_observe("actual-studio-ready-after-discovery")
                    state["finishing"] = True
                    persist_observation()
        except BaseException:
            fail(traceback.format_exc())
        if not state["finished"]:
            timer[0] = wx.CallLater(25, tick)
    def watchdog():
        if not done.wait(HARD_SECONDS):
            report["status"] = "FAIL"
            report["errors"].append("Independent 150-second diagnostic watchdog; cleanup is not confirmed.")
            persist_observation()
            os._exit(1)
    threading.Thread(target=watchdog, daemon=True, name="studio-entry-watchdog").start()
    safely_observe("before-event-loop")
    persist_observation()
    wx.CallAfter(tick)
    try:
        app.MainLoop()
    finally:
        if timer[0] is not None:
            timer[0].Stop()
    if not state["finished"] or report["owned_cleanup"] != "PASS":
        raise AssertionError("The real Studio and desktop did not finish through normal owned close.")
    report["original_source_unchanged"] = source.read_bytes() == original
    report["registry_profiles"] = len(store.snapshot().profiles)
    report["remaining_owned_children"] = [pid for pid, parent in native.parents().items()
                                           if parent == os.getpid()]
    if (not report["original_source_unchanged"] or report["registry_profiles"]
            or report["remaining_owned_children"] or report["errors"] or report["observation_errors"]):
        raise AssertionError("A diagnostic observation, original source or normal owned cleanup failed.")
    for name, expected in PINS.items():
        if held_source(product / name, expected) != sources[name]:
            raise AssertionError("A product source changed during native observation.")
    if held_source(args.utility, UTILITY_BLOB) != utility_raw:
        raise AssertionError("The native input utility changed.")
    report["status"] = "OBSERVED"
    done.set()


class EntryObserverContracts(unittest.TestCase):
    def test_real_constructor_is_delegated_once_and_returned_unchanged(self):
        calls, state, row = [], {}, {}
        class Actual:
            def __init__(self, parent, controller):
                calls.append((parent, controller))
        value = construct_observed(Actual, "parent", "controller", state, row)
        self.assertEqual(calls, [("parent", "controller")])
        self.assertIs(state["view"], value)
        self.assertIs(state["constructing"], value)
        self.assertEqual(row, {"factory_entered": True, "constructor": "RETURNED"})

    def test_original_constructor_error_and_partial_instance_are_retained(self):
        failure = ValueError("actual constructor failure")
        calls, state, row = [], {}, {}
        class Actual:
            def __init__(self, parent, controller):
                self.parent = parent
                calls.append(self)
                raise failure
        with self.assertRaises(ValueError) as raised:
            construct_observed(Actual, "parent", "controller", state, row)
        self.assertIs(raised.exception, failure)
        self.assertIs(state["constructing"], calls[0])
        self.assertNotIn("view", state)
        self.assertEqual(row["constructor"], "RAISED")
        self.assertIn("actual constructor failure", row["constructor_traceback"])

    def test_existing_profile_observer_is_preserved_and_restored(self):
        previous, seen = sys.getprofile(), []
        class Actual:
            def __init__(self, parent, controller):
                self.parent = parent
        def observer(frame, event, argument):
            if frame.f_code is Actual.__init__.__code__:
                seen.append(event)
        try:
            sys.setprofile(observer)
            construct_observed(Actual, None, None, {}, {})
            self.assertIs(sys.getprofile(), observer)
            self.assertEqual(seen, ["call", "return"])
        finally:
            sys.setprofile(previous)

    def test_later_profile_owner_is_not_overwritten(self):
        previous, row = sys.getprofile(), {}
        def later(frame, event, argument):
            pass
        class Actual:
            def __init__(self, parent, controller):
                sys.setprofile(later)
        try:
            construct_observed(Actual, None, None, {}, row)
            self.assertIs(sys.getprofile(), later)
            self.assertTrue(row["profile_replaced_during_constructor"])
        finally:
            sys.setprofile(previous)

    def test_retry_requires_actual_guard_state_and_exact_status(self):
        from copy import deepcopy
        original = {"before": {"working": True, "busy": False, "closing": False},
                    "returned": True, "factory_entered": False,
                    "after": {"status": WAIT_MESSAGE}}
        before = deepcopy(original)
        self.assertTrue(refused_for_busy(original))
        self.assertEqual(original, before)
        original["before"].update(working=False, busy=True)
        self.assertTrue(refused_for_busy(original))

    def test_constructor_error_or_idle_return_never_authorizes_retry(self):
        from copy import deepcopy
        base = {"before": {"working": True, "busy": False, "closing": False},
                "returned": True, "factory_entered": False,
                "after": {"status": WAIT_MESSAGE}}
        changes = (("returned", False), ("factory_entered", True),
                   ("after", {"status": "Audio Studio could not open: actual failure"}),
                   ("before", {"working": False, "busy": False, "closing": False}),
                   ("before", {"working": True, "busy": False, "closing": True}))
        for name, value in changes:
            with self.subTest(field=name, value=value):
                row = deepcopy(base)
                row[name] = value
                self.assertFalse(refused_for_busy(row))

    def test_real_executor_future_and_arguments_are_observed_without_replacement(self):
        from concurrent.futures import ThreadPoolExecutor
        calls, futures = [], []
        def actual(value, *, suffix):
            calls.append((value, suffix))
            return value + suffix
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = observe_submit(executor.submit, futures)(actual, "original", suffix="-result")
            self.assertIs(futures[0], future)
            self.assertEqual(future.result(timeout=2), "original-result")
        self.assertEqual(calls, [("original", "-result")])

    def test_submit_failure_remains_the_original_exception(self):
        failure, futures = RuntimeError("actual submit failure"), []
        def original(*args, **kwargs):
            raise failure
        with self.assertRaises(RuntimeError) as raised:
            observe_submit(original, futures)(lambda: None)
        self.assertIs(raised.exception, failure)
        self.assertEqual(futures, [])

    def test_settlement_requires_actual_future_and_no_owned_child(self):
        from concurrent.futures import Future
        from types import SimpleNamespace
        frame, view, future = SimpleNamespace(working=False), SimpleNamespace(busy=False), Future()
        self.assertFalse(workers_settled(frame, view, [future], {}))
        future.set_result(None)
        self.assertTrue(workers_settled(frame, view, [future], {91: os.getpid() + 1}))
        self.assertFalse(workers_settled(frame, view, [future], {91: os.getpid()}))
        view.busy = True
        self.assertFalse(workers_settled(frame, view, [future], {}))
        view.busy, frame.working = False, True
        self.assertFalse(workers_settled(frame, view, [future], {}))

    def test_actual_source_bytes_cannot_change_under_a_pinned_identity(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.py"
            original = b"original = True\n"
            path.write_bytes(original)
            pin = sha1(b"blob " + str(len(original)).encode("ascii") + b"\0" + original).hexdigest()
            self.assertEqual(held_source(path, pin), original)
            path.write_bytes(b"original = None\n")
            with self.assertRaises(ValueError):
                held_source(path, pin)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--product", type=Path)
    parser.add_argument("--utility", type=Path)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--language", choices=("en", "uk"))
    args = parser.parse_args(argv)
    if args.selftest:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(EntryObserverContracts)
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        return 0 if result.wasSuccessful() and result.testsRun == 10 and not result.skipped else 1
    if any(getattr(args, name) is None for name in ("product", "utility", "work", "output", "language")):
        parser.error("The actual product, utility, new work, evidence path and locale are required.")
    if args.output.exists():
        raise FileExistsError("Use a fresh diagnostic receipt path.")
    args.work.mkdir()
    report = {"schema": "resonance-studio-entry-observation/1", "status": "STARTED",
              "errors": [], "observation_errors": [], "owned_cleanup": "NOT_CONFIRMED"}
    lock = threading.RLock()
    def persist():
        with lock:
            raw = (json.dumps(report, sort_keys=True, ensure_ascii=True, indent=2) + "\n").encode("ascii")
            if len(raw) > 256 * 1024:
                raise ValueError("The bounded native entry observation is too large.")
            temporary = args.output.with_suffix(".writing")
            with temporary.open("wb") as stream:
                stream.write(raw)
            os.replace(temporary, args.output)
    persist()
    try:
        run(args, report, persist)
    except BaseException:
        report["status"] = "FAIL"
        report["errors"].append(traceback.format_exc()[-16384:])
        return 1
    finally:
        persist()
        print(json.dumps(report, sort_keys=True, ensure_ascii=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
