"""Real native MusicGen ZIP setup and saved-profile generation on an installed app.

Run setup and generate in separate installed Python processes. The caller binds
the final application source to its workflow commit, preserves the qualified
runtime builder source/run independently, and blocks outbound native programs
between phases. No product dialog, download, registry, renderer or worker is
replaced. UI Automation is confined to this process and a windowless MTA thread.
"""
from __future__ import annotations

import argparse
from array import array
import ctypes
from ctypes import wintypes
from dataclasses import asdict
import faulthandler
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import wave

CHECKOUT = Path(__file__).resolve().parents[1]
PROFILE_NAME = "Music"
SCHEMA = "res05-installed-musicgen-setup-generation/1"


def require(value, message):
    if not value:
        raise AssertionError(message)


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load_script(relative):
    spec = importlib.util.spec_from_file_location("_res05_" + Path(relative).stem, CHECKOUT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


def admit_native_runtime(bundle, report):
    # Reuse the shipped admission before wx/ONNX or other native extensions.
    # A transferable CORE deliberately has no private supplement; None is the
    # correct result in that supported System32-runtime configuration.
    from carr_library.native_runtime import activate_bundled_runtime
    verifier = load_script("packaging/install_windows.py")
    raw = verifier._read_metadata(bundle, bundle / "bundle-manifest.json", verifier.MAX_MANIFEST)
    require(hashlib.sha256(raw).hexdigest() == report["bundle_manifest_sha256"],
            "The installed native admission belongs to another CORE manifest.")
    declared = json.loads(raw).get("bundled_native_runtime", False)
    require(type(declared) is bool, "Invalid private native-runtime declaration.")
    handle = activate_bundled_runtime(bundle)
    try:
        require((handle is not None) == declared,
                "Native activation disagrees with the sealed private-runtime declaration.")
        if declared:
            require(Path(handle.path).resolve(strict=True) == (bundle / "native-runtime/bin").resolve(strict=True),
                    "The active private DLL directory belongs to another installation.")
        report["native_runtime_admission"] = "bundled-private" if declared else "system32"
        report["private_native_directory"] = str(bundle / "native-runtime/bin") if declared else None
        return handle
    except BaseException:
        if handle is not None:
            handle.close()
        raise


def trace_native_ui(event, **values):
    """Flush owned acceptance progress before a native call can block."""
    print("RES05_NATIVE_UI_TRACE " + json.dumps({
        "event": event, "monotonic_seconds": round(time.monotonic(), 3),
        "thread": threading.current_thread().name, **values},
        ensure_ascii=False, sort_keys=True), flush=True)


class MusicGenLaunchObserver:
    """Observe the engine's actual native-owned factory without taking ownership."""
    def __init__(self, engines, expected_worker):
        self.engines, self.expected_worker = engines, expected_worker
        self.delegate = engines.start_owned_process
        self.launches, self.errors = [], []
        self.closed = False
        self.wrapper = self._start
        engines.start_owned_process = self.wrapper

    def _start(self, command, *args, **kwargs):
        expected, worker = self.expected_worker()
        expected = Path(expected)
        selected = (isinstance(command, (tuple, list)) and bool(command)
                    and (str(command[0]) == str(expected) or worker in command))
        if not selected:
            return self.delegate(command, *args, **kwargs)
        try:
            require(list(command) == [str(expected), "-I", "-B", "-u", "-c", worker],
                    "Neural generation changed its exact isolated MusicGen argument vector.")
            require(Path(command[0]).resolve(strict=True) == expected.resolve(strict=True),
                    "Neural generation launched outside the relocated component.")
            cwd, environment = kwargs.get("cwd"), kwargs.get("env")
            require(Path(cwd).resolve(strict=True) == expected.parent.parent.resolve(strict=True),
                    "Neural generation used the original builder working directory.")
            require(environment is not None and environment.get("HF_HUB_OFFLINE") == "1"
                    and not environment.get("PYTHONPATH"),
                    "The MusicGen child lost its offline isolated environment.")
            entry = {"executable": str(expected), "cwd": str(cwd),
                     "worker_sha256": hashlib.sha256(worker.encode()).hexdigest(), "pid": None}
        except BaseException:
            self.errors.append(traceback.format_exc())
            raise
        process = self.delegate(command, *args, **kwargs)
        # _run receives this owner before entering its try/finally. Never raise
        # after a successful launch: defer observation errors until it settles.
        try:
            self.launches.append(entry)
            pid = process.pid
            require(type(pid) is int and pid > 0, "The actual MusicGen owner has no positive process ID.")
            entry["pid"] = pid
        except BaseException:
            self.errors.append(traceback.format_exc())
        return process

    def record(self, report):
        report["worker_launches"] = [dict(entry) for entry in self.launches]
        report["worker_launch_count"] = len(self.launches)
        report["worker_launch_errors"] = list(self.errors)
        report["worker_launch_route"] = "carr_library.audio.engines.start_owned_process"

    def verify(self, report):
        self.record(report)
        trace_native_ui("musicgen-worker-launches-observed", count=len(self.launches), errors=len(self.errors))
        require(not self.errors, "The actual MusicGen launch observation failed: " + "\n".join(self.errors))
        require(len(self.launches) == 1, "Expected exactly one actual relocated MusicGen worker launch.")

    def close(self):
        if not self.closed:
            require(self.engines.start_owned_process is self.wrapper,
                    "The observed native launch alias changed before restoration.")
            self.engines.start_owned_process = self.delegate
            self.closed = True


class PeriodicTraceback:
    """Dump from a Python thread holding the GIL, not the native timer walker.

    The external process deadline still handles a GIL deadlock. The ordinary
    Python call avoids walking concurrently changing frames without the GIL.
    """
    def __init__(self, *, interval=120, dump_limit=20, file=None):
        require(math.isfinite(interval) and interval > 0, "Use a positive traceback interval.")
        require(type(dump_limit) is int and 0 < dump_limit <= 20,
                "Keep periodic tracebacks within the original twenty-dump allowance.")
        self.interval, self.dump_limit = interval, dump_limit
        self.file = sys.stderr if file is None else file
        self.stop_event, self.errors = threading.Event(), []
        self.thread = threading.Thread(target=self._run, name="musicgen-traceback-watchdog", daemon=True)
        self.thread.start()

    def _run(self):
        for number in range(1, self.dump_limit + 1):
            if self.stop_event.wait(self.interval):
                return
            try:
                trace_native_ui("traceback-watchdog-dump-begin", dump=number)
                faulthandler.dump_traceback(file=self.file, all_threads=True)
                trace_native_ui("traceback-watchdog-dump-complete", dump=number)
            except BaseException:
                self.errors.append(traceback.format_exc())
                trace_native_ui("traceback-watchdog-error", traceback=self.errors[-1])
                return

    def close(self):
        self.stop_event.set()
        self.thread.join(timeout=10)
        require(not self.thread.is_alive(), "The owned traceback watcher did not stop.")
        require(not self.errors, "The owned traceback watcher failed: " + "\n".join(self.errors))
        trace_native_ui("traceback-watchdog-cancelled")


class CleanupOwnedModals:
    """Unwind one owned modal only after the inner ShowModal has returned."""
    def __init__(self, wx, frame, finish, failed, *, native_picker=lambda: None):
        self.wx, self.frame, self.finish, self.failed = wx, frame, finish, failed
        self.pending, self.finished = None, False
        self.native_picker = native_picker
        self.native_pending = self.native_completed = self.native_user = None
        self.native_deadline = None
        self.native_posted = self.native_poll_pending = self.native_failed = False

    def _native_api(self):
        if self.native_user is None:
            user = ctypes.WinDLL("user32", use_last_error=True)
            for name in ("IsWindow", "IsWindowVisible", "IsWindowEnabled"):
                function = getattr(user, name)
                function.argtypes, function.restype = (wintypes.HWND,), wintypes.BOOL
            user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
            user.GetWindowThreadProcessId.restype = wintypes.DWORD
            user.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
            user.GetWindowTextW.restype = ctypes.c_int
            user.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
            user.GetWindow.restype = wintypes.HWND
            user.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
            user.PostMessageW.restype = wintypes.BOOL
            self.native_user = user
        return self.native_user

    def _native_poll(self):
        self.native_poll_pending = False
        self.request()

    def _native_picker_ready(self):
        if self.native_pending is None:
            captured = self.native_picker()
            if captured is None or captured == self.native_completed:
                return True
            require(type(captured) is dict and set(captured) == {
                "window", "process_id", "title", "owner_window"},
                "Native picker cleanup requires the exact captured window identity.")
            require(all(type(captured[key]) is int and captured[key] > 0
                        for key in ("window", "process_id", "owner_window"))
                    and captured["process_id"] == os.getpid()
                    and type(captured["title"]) is str and 0 < len(captured["title"]) <= 512,
                    "Refusing native picker cleanup without an owned captured identity.")
            self.native_pending = dict(captured)
            self.native_deadline = time.monotonic() + 45
        captured, user = self.native_pending, self._native_api()
        handle, owner = captured["window"], captured["owner_window"]
        visible = False
        if user.IsWindow(handle):
            pid, caption = wintypes.DWORD(), ctypes.create_unicode_buffer(513)
            require(user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
                    and pid.value == captured["process_id"],
                    "The captured native picker belongs to another process.")
            copied = user.GetWindowTextW(handle, caption, len(caption))
            require(0 < copied <= 512 and caption.value == captured["title"]
                    and int(user.GetWindow(handle, 4) or 0) == owner,
                    "The captured native picker title or owner changed.")
            visible = bool(user.IsWindowVisible(handle))
        owner_exists = bool(user.IsWindow(owner))
        if owner_exists:
            owner_pid = wintypes.DWORD()
            require(user.GetWindowThreadProcessId(owner, ctypes.byref(owner_pid))
                    and owner_pid.value == captured["process_id"],
                    "The captured native picker owner belongs to another process.")
        if not visible and (not owner_exists or user.IsWindowEnabled(owner)):
            self.native_completed, self.native_pending = captured, None
            self.native_posted = False
            trace_native_ui("cleanup-native-picker-settled", **captured)
            # Defer wx.Close until the native ShowModal's event turn has unwound.
            self.wx.CallAfter(self.request)
            return False
        require(time.monotonic() < self.native_deadline,
                "The captured native picker did not settle within its existing 45-second allowance.")
        if visible and not self.native_posted:
            require(owner_exists and user.IsWindowEnabled(handle),
                    "Refusing to close a suspended native picker or one without its owned parent.")
            # Asynchronous WM_CLOSE follows the native dialog's own Cancel path.
            # Never call EndDialog/DestroyWindow on a suspended outer wx modal.
            require(user.PostMessageW(handle, 0x0010, 0, 0),
                    "The owned native picker refused its close request.")
            self.native_posted = True
            trace_native_ui("cleanup-native-picker-close-enqueued", **captured)
        if not self.native_poll_pending:
            self.native_poll_pending = True
            self.wx.CallLater(50, self._native_poll)
        return False

    def modals(self):
        found = []
        for order, window in enumerate(self.wx.GetTopLevelWindows()):
            if not isinstance(window, self.wx.Dialog):
                continue
            try:
                if window.IsBeingDeleted() or not window.IsModal():
                    continue
                parent, depth = window.GetParent(), 1
                while parent is not None and parent is not self.frame:
                    parent, depth = parent.GetParent(), depth + 1
                if parent is self.frame:
                    found.append((depth, order, window))
            except RuntimeError:
                # A native window already destroyed by its own show() finally.
                continue
        return found

    def request(self):
        if self.finished or self.pending is not None or self.native_failed:
            return
        try:
            try:
                if not self._native_picker_ready():
                    return
            except BaseException:
                self.native_failed = True
                raise
            modals = self.modals()
            if not modals:
                self.finished = True
                trace_native_ui("cleanup-main-frame")
                self.finish()
                return
            depth, _order, window = max(modals, key=lambda row: row[:2])
            self.pending = window
            user, handle = self._native_api(), int(window.GetHandle())
            owner = int(user.GetWindow(handle, 4) or 0)
            try:
                parent_visible = bool(window.GetParent().IsShown())
            except (AttributeError, RuntimeError):
                parent_visible = None
            trace_native_ui("cleanup-modal-native-admission", depth=depth,
                window=handle, owner_window=owner,
                window_exists=bool(user.IsWindow(handle)), owner_exists=bool(user.IsWindow(owner)),
                window_enabled=bool(user.IsWindowEnabled(handle)), owner_enabled=bool(user.IsWindowEnabled(owner)),
                parent_visible=parent_visible)
            require(handle and owner and handle != owner and user.IsWindow(handle)
                    and user.IsWindow(owner) and user.IsWindowEnabled(handle),
                    "The pending wx modal has no exact interactive native window and owner.")
            for target in (handle, owner):
                pid = wintypes.DWORD()
                require(user.GetWindowThreadProcessId(target, ctypes.byref(pid))
                        and pid.value == os.getpid(),
                        "Refusing wx modal cleanup outside the owned native process.")

            def poll_settlement():
                if self.pending is not window:
                    return  # A late inner timer must not clear a newer outer modal.
                try:
                    try:
                        scheduled = bool(self.wx.GetApp().IsScheduledForDestruction(window))
                        modal = bool(window.IsModal())
                        completed = False
                    except RuntimeError:
                        # A deleted SIP wrapper is useful only with independent
                        # proof that its captured native window is also gone.
                        if user.IsWindow(handle):
                            raise
                        scheduled, modal, completed = False, False, True
                    owner_pid = wintypes.DWORD()
                    require(user.IsWindow(owner)
                            and user.GetWindowThreadProcessId(owner, ctypes.byref(owner_pid))
                            and owner_pid.value == os.getpid(),
                            "The pending wx modal's captured native owner changed.")
                    if (not modal and (scheduled or completed)
                            and user.IsWindowEnabled(owner)):
                        if self.pending is not window:
                            return
                        self.pending = None
                        trace_native_ui("cleanup-modal-settled", depth=depth,
                            destruction="completed" if completed else "scheduled",
                            window=handle, owner_window=owner)
                        self.wx.CallAfter(self.request)
                        return
                    # Destroy() can defer the actual event until idle. Poll only
                    # the existing phase/parent budget; busy-worker time is unchanged.
                    self.wx.CallLater(50, poll_settlement)
                except BaseException:
                    failure = traceback.format_exc()
                    self.failed(failure)
                    trace_native_ui("cleanup-error", traceback=failure)

            def destroyed(event):
                if event.GetWindow() is window and self.pending is window:
                    trace_native_ui("cleanup-modal-destroy-event", depth=depth)
                    # The destructor/event must return before checking settlement.
                    self.wx.CallAfter(poll_settlement)
                event.Skip()

            window.Bind(self.wx.EVT_WINDOW_DESTROY, destroyed)
            trace_native_ui("cleanup-modal-close-requested", depth=depth, title=window.GetTitle())
            accepted = window.Close()
            trace_native_ui("cleanup-modal-close-returned", depth=depth, accepted=bool(accepted))
            # A veto keeps the owned worker and this exact pending modal alive.
            # Scheduled Destroy + nonmodal + enabled owner proves finally ran.
            self.wx.CallLater(50, poll_settlement)
        except BaseException:
            failure = traceback.format_exc()
            self.failed(failure)
            trace_native_ui("cleanup-error", traceback=failure)


class NativeControls:
    """All automation objects remain on one non-UI MTA thread."""
    def __init__(self, stop, actions):
        import comtypes
        import comtypes.client
        self.comtypes, self.stop, self.actions = comtypes, stop, actions
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        comtypes.client.gen_dir = None
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetSystemDirectoryW.argtypes = (wintypes.LPWSTR, wintypes.UINT)
        kernel.GetSystemDirectoryW.restype = wintypes.UINT
        directory = ctypes.create_unicode_buffer(32768)
        count = kernel.GetSystemDirectoryW(directory, len(directory))
        require(0 < count < len(directory), "The actual System32 directory is unavailable.")
        self.types = comtypes.client.GetModule(str(Path(directory.value) / "UIAutomationCore.dll"))
        self.api = comtypes.client.CreateObject(self.types.CUIAutomation, interface=self.types.IUIAutomation)
        self.desktop = self.api.GetRootElement()
        self.owner = self.api.CreatePropertyCondition(self.types.UIA_ProcessIdPropertyId, os.getpid())
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.user.GetForegroundWindow.restype = wintypes.HWND
        self.user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        self.user.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.user.SetForegroundWindow.argtypes = (wintypes.HWND,)
        self.user.SetForegroundWindow.restype = wintypes.BOOL
        self._window_callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        self.user.EnumWindows.argtypes = (self._window_callback, wintypes.LPARAM)
        self.user.EnumWindows.restype = wintypes.BOOL
        self.user.IsWindowVisible.argtypes = (wintypes.HWND,)
        self.user.IsWindowVisible.restype = wintypes.BOOL
        self.user.IsWindowEnabled.argtypes = (wintypes.HWND,)
        self.user.IsWindowEnabled.restype = wintypes.BOOL
        self.user.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
        self.user.GetWindowTextLengthW.restype = ctypes.c_int
        self.user.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
        self.user.GetWindowTextW.restype = ctypes.c_int
        self.user.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
        self.user.GetWindow.restype = wintypes.HWND

    def close(self):
        self.api = self.desktop = None
        self.comtypes.CoUninitialize()

    def all(self, parent, scope, condition):
        values = parent.FindAll(scope, condition)
        require(0 <= values.Length <= 2048, "The bounded owned control inventory overflowed.")
        return [values.GetElement(index) for index in range(values.Length)]

    def owned(self, element):
        require(element.CurrentProcessId == os.getpid(), "Refusing automation outside the owned application.")
        require(not element.CurrentIsOffscreen, "The owned native control is not visible.")
        return element

    def until(self, function, label, timeout=45):
        deadline = time.monotonic() + timeout
        while not self.stop.is_set():
            value = function()
            if value is not None:
                return value
            if time.monotonic() >= deadline:
                raise TimeoutError("The native UI did not reach " + label)
            self.stop.wait(.1)
        raise InterruptedError("The native acceptance was stopped.")

    def visible_windows(self):
        # UIA may reparent owned modal windows beneath another window.
        # Enumerate HWNDs, then use UIA only for the exact owned native target.
        rows, failures, visited = [], [], 0

        @self._window_callback
        def visit(handle, _parameter):
            nonlocal visited
            try:
                visited += 1
                require(visited <= 2048, "The bounded native window enumeration overflowed.")
                pid = wintypes.DWORD()
                if (not self.user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
                        or pid.value != os.getpid() or not self.user.IsWindowVisible(handle)):
                    return True
                require(len(rows) < 64, "The owned visible window inventory overflowed.")
                length = self.user.GetWindowTextLengthW(handle)
                require(0 <= length <= 512, "An owned native window title exceeds its allowance.")
                caption = ctypes.create_unicode_buffer(513)
                copied = self.user.GetWindowTextW(handle, caption, len(caption))
                require(0 <= copied <= 512, "The owned native window title could not be read.")
                rows.append({"window": int(handle), "process_id": pid.value,
                             "title": caption.value, "enabled": bool(self.user.IsWindowEnabled(handle)),
                             "owner_window": int(self.user.GetWindow(handle, 4) or 0)})
                return True
            except BaseException as error:
                failures.append(error)
                return False

        completed = self.user.EnumWindows(visit, 0)
        if failures:
            raise failures[0]
        require(completed, "Native window enumeration failed.")
        return rows

    def window(self, title):
        observed = []

        def find():
            nonlocal observed
            observed = self.visible_windows()
            rows = [row for row in observed if row["title"] == title]
            require(len(rows) <= 1, "Ambiguous owned native window: " + title)
            if not rows:
                return None
            target = rows[0]
            if not self.user.IsWindowEnabled(target["window"]):
                return None
            element = self.owned(self.api.ElementFromHandle(target["window"]))
            require(element.CurrentNativeWindowHandle == target["window"]
                    and element.CurrentName == title
                    and self.user.IsWindowVisible(target["window"]),
                    "The native window and UIA target identities differ.")
            if not element.CurrentIsEnabled:
                return None
            self.actions.append({"action": "native-window", "title": title,
                                 "window": target["window"], "owner_window": target["owner_window"],
                                 "process_id": target["process_id"]})
            return element

        try:
            return self.until(find, title)
        except BaseException as error:
            print(json.dumps({"native_window_lookup_failure": {
                "requested_title": title, "last_complete_owned_visible_windows": observed,
                "error": type(error).__name__ + ": " + str(error)}},
                ensure_ascii=False), flush=True)
            raise

    def controls(self, window, kind, names=None):
        self.owned(window)
        condition = self.api.CreatePropertyCondition(self.types.UIA_ControlTypePropertyId, kind)
        rows = [row for row in self.all(window, self.types.TreeScope_Descendants, condition)
                if row.CurrentProcessId == os.getpid() and not row.CurrentIsOffscreen]
        if names is not None:
            rows = [row for row in rows if row.CurrentName in names]
        return rows

    def one(self, window, kind, names, label):
        rows = self.controls(window, kind, names)
        require(len(rows) == 1, "Expected exactly one " + label + "; observed " + repr(
            [(row.CurrentName, row.CurrentAutomationId) for row in rows]))
        return self.owned(rows[0])

    def pattern(self, element, name):
        self.owned(element)
        return element.GetCurrentPattern(getattr(self.types, "UIA_" + name + "PatternId")).QueryInterface(
            getattr(self.types, "IUIAutomation" + name + "Pattern"))

    def value(self, element, value):
        trace_native_ui("native-value-begin", value=value)
        require(element.CurrentIsEnabled, "The native text control is disabled.")
        pattern = self.pattern(element, "Value")
        require(not pattern.CurrentIsReadOnly, "The native text control is read-only.")
        pattern.SetValue(value)
        require(pattern.CurrentValue == value, "The native text field did not retain its entered value.")
        self.actions.append({"action": "native-value", "name": element.CurrentName, "value": value,
                             "process_id": element.CurrentProcessId})
        trace_native_ui("native-value-complete", action=self.actions[-1])

    def matching_buttons(self, window, names):
        def caption(value):
            # Owned native button captions may expose the displayed mnemonic;
            # user profile names are never normalized by this routine.
            return re.sub(r" \([A-Za-zА-Яа-яІіЇїЄєҐґ]\)$", "", value.replace("&", ""))
        return [row for row in self.controls(window, self.types.UIA_ButtonControlTypeId)
                if any(caption(row.CurrentName) == caption(name) for name in names)]

    def ready_button(self, window, names, label):
        rows = self.matching_buttons(window, names)
        require(len(rows) == 1, "Expected exactly one " + label + "; observed " + repr(
            [(row.CurrentName, row.CurrentAutomationId) for row in rows]))
        control = self.owned(rows[0])
        return control if control.CurrentIsEnabled else None

    def button(self, window, names):
        trace_native_ui("native-button-begin", requested_names=list(names))
        rows = self.matching_buttons(window, names)
        require(len(rows) == 1, "Expected one owned native button for " + repr(names))
        control = self.owned(rows[0])
        require(control.CurrentIsEnabled, "The native button is disabled.")
        trace_native_ui("native-button-focus-begin")
        self.user.SetForegroundWindow(window.CurrentNativeWindowHandle)
        control.SetFocus()
        trace_native_ui("native-button-focus-returned")
        require(control.CurrentHasKeyboardFocus, "The native button did not receive keyboard focus.")
        handle, pid = self.user.GetForegroundWindow(), wintypes.DWORD()
        require(handle and self.user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
                and pid.value == os.getpid(), "Refusing acceptance input outside the owned foreground process.")
        # Real asynchronous keyboard messages avoid blocking this observer in
        # a nested FileDialog or MessageBox opened by the button handler.
        class Keyboard(ctypes.Structure):
            _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]
        class Mouse(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
                        ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]
        class Hardware(ctypes.Structure):
            _fields_ = [("message", wintypes.DWORD), ("low", wintypes.WORD), ("high", wintypes.WORD)]
        class Payload(ctypes.Union):
            _fields_ = [("keyboard", Keyboard), ("mouse", Mouse), ("hardware", Hardware)]
        class Input(ctypes.Structure):
            _fields_ = [("kind", wintypes.DWORD), ("payload", Payload)]
        require(ctypes.sizeof(Input) == 40, "This probe requires native Windows x64 INPUT layout.")
        self.user.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int)
        self.user.SendInput.restype = wintypes.UINT
        captured_name = control.CurrentName
        events = (Input * 2)(Input(1, Payload(keyboard=Keyboard(0x20, 0, 0, 0, 0))),
                             Input(1, Payload(keyboard=Keyboard(0x20, 0, 2, 0, 0))))
        trace_native_ui("native-button-input-begin")
        require(self.user.SendInput(2, events, ctypes.sizeof(Input)) == 2,
                "Native button activation did not enqueue both keyboard events.")
        trace_native_ui("native-button-input-enqueued")
        self.actions.append({"action": "native-space-button", "name": captured_name,
                             "process_id": pid.value, "window": int(handle)})
        trace_native_ui("native-button-complete", action=self.actions[-1])

    def choose(self, title, item, ok):
        trace_native_ui("native-choice-begin", title=title, item=item)
        window = self.window(title)
        control = self.one(window, self.types.UIA_ListItemControlTypeId, (item,), "literal choice item")
        pattern = self.pattern(control, "SelectionItem")
        pattern.Select()
        require(pattern.CurrentIsSelected, "The actual native choice did not become selected.")
        self.actions.append({"action": "native-selection", "dialog": title, "literal_item": control.CurrentName})
        self.button(window, (ok,))
        trace_native_ui("native-choice-enqueued", title=title)


    def track_picker(self, window, title):
        """Capture native identity for later cleanup without retaining UIA objects."""
        self.owned(window)
        handle = int(window.CurrentNativeWindowHandle)
        require(handle and window.CurrentName == title and window.CurrentIsEnabled,
                "The native picker UIA identity is not the requested interactive dialog.")
        require(getattr(self, "active_picker", None) is None,
                "A previously tracked native picker is still active.")
        rows = self.visible_windows()
        matches = [row for row in rows if row["window"] == handle]
        require(len(matches) == 1 and matches[0]["title"] == title
                and matches[0]["process_id"] == os.getpid() and matches[0]["enabled"],
                "The native picker identity changed before registration.")
        owner = matches[0]["owner_window"]
        owners = [row for row in rows if row["window"] == owner]
        require(owner and owner != handle and len(owners) == 1
                and owners[0]["process_id"] == os.getpid()
                and self.user.GetWindow(handle, 4) == owner
                and self.user.IsWindowVisible(handle) and self.user.IsWindowVisible(owner),
                "The native picker has no exact visible owned parent.")
        metadata = {"window": handle, "process_id": os.getpid(),
                    "title": title, "owner_window": owner}
        self.active_picker = metadata
        trace_native_ui("native-picker-tracked", **metadata)
        return metadata

    def accept_file_picker(self, window, field, expected_path, *, commit_text=False):
        """Use the real filename edit and the dialog's native default action."""
        expected_path = str(expected_path)
        self.owned(window)
        self.owned(field)
        require(window.CurrentIsEnabled and field.CurrentIsEnabled,
                "The native file picker or filename field is disabled.")
        pattern = self.pattern(field, "Value")
        require(not pattern.CurrentIsReadOnly and pattern.CurrentValue == expected_path,
                "The native file picker no longer contains the exact selected path.")
        handle = int(window.CurrentNativeWindowHandle)
        require(handle and self.user.IsWindowVisible(handle) and self.user.IsWindowEnabled(handle),
                "The native file picker is not visible and interactive.")
        captured_name = field.CurrentName
        trace_native_ui("native-file-picker-return-focus-begin", window=handle)
        self.user.SetForegroundWindow(handle)
        field.SetFocus()
        require(field.CurrentHasKeyboardFocus,
                "The native filename edit did not receive keyboard focus.")
        foreground, pid = self.user.GetForegroundWindow(), wintypes.DWORD()
        require(foreground == handle and self.user.GetWindowThreadProcessId(foreground, ctypes.byref(pid))
                and pid.value == os.getpid(),
                "Refusing file-picker input outside the exact owned foreground window.")
        require(pattern.CurrentValue == expected_path and field.CurrentHasKeyboardFocus,
                "The native filename edit changed before acceptance.")
        # ENTER from the filename edit invokes the native default dialog action.
        # Do not assume a provider exposes Open/Save as exactly one UIA Button.
        class Keyboard(ctypes.Structure):
            _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]
        class Mouse(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
                        ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]
        class Hardware(ctypes.Structure):
            _fields_ = [("message", wintypes.DWORD), ("low", wintypes.WORD), ("high", wintypes.WORD)]
        class Payload(ctypes.Union):
            _fields_ = [("keyboard", Keyboard), ("mouse", Mouse), ("hardware", Hardware)]
        class Input(ctypes.Structure):
            _fields_ = [("kind", wintypes.DWORD), ("payload", Payload)]
        require(ctypes.sizeof(Input) == 40, "This probe requires native Windows x64 INPUT layout.")
        self.user.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int)
        self.user.SendInput.restype = wintypes.UINT
        if commit_text:
            # A prefilled Save filename must reach the native dialog through
            # keyboard processing; a retained UIA Value alone is insufficient.
            encoded = expected_path.encode("utf-16-le")
            units = [int.from_bytes(encoded[index:index + 2], "little")
                     for index in range(0, len(encoded), 2)]
            require(units and 0 not in units, "The native Save filename is empty or contains NUL.")

            def owned_filename():
                self.owned(window)
                self.owned(field)
                require(window.CurrentNativeWindowHandle == handle
                        and window.CurrentIsEnabled and field.CurrentIsEnabled
                        and self.user.IsWindowVisible(handle) and self.user.IsWindowEnabled(handle)
                        and not pattern.CurrentIsReadOnly,
                        "The native Save filename target is no longer interactive.")
                foreground, current_pid = self.user.GetForegroundWindow(), wintypes.DWORD()
                require(foreground == handle
                        and self.user.GetWindowThreadProcessId(foreground, ctypes.byref(current_pid))
                        and current_pid.value == os.getpid() and field.CurrentHasKeyboardFocus,
                        "Refusing Save filename input outside the exact owned focused field.")
                return pattern.CurrentValue

            owned_filename()
            self.value(field, "")
            require(owned_filename() == "", "The native Save filename did not remain empty.")
            text_events = (Input * (2 * len(units)))(*(
                Input(1, Payload(keyboard=Keyboard(0, unit, flags, 0, 0)))
                for unit in units for flags in (0x0004, 0x0006)))
            trace_native_ui("native-save-filename-input-begin", window=handle,
                            utf16_units=len(units), input_events=len(text_events))
            require(self.user.SendInput(len(text_events), text_events, ctypes.sizeof(Input)) == len(text_events),
                    "Native Save filename entry did not enqueue every Unicode keyboard event.")
            self.until(lambda: True if owned_filename() == expected_path else None,
                       "exact native Save filename after keyboard entry")
            self.actions.append({"action": "native-unicode-save-filename", "name": captured_name,
                                 "value": expected_path, "process_id": pid.value, "window": handle,
                                 "utf16_units": len(units), "input_events": len(text_events)})
            trace_native_ui("native-save-filename-input-complete", action=self.actions[-1])
        events = (Input * 2)(Input(1, Payload(keyboard=Keyboard(0x0D, 0, 0, 0, 0))),
                             Input(1, Payload(keyboard=Keyboard(0x0D, 0, 2, 0, 0))))
        trace_native_ui("native-file-picker-return-input-begin", window=handle)
        require(self.user.SendInput(2, events, ctypes.sizeof(Input)) == 2,
                "Native file-picker acceptance did not enqueue both keyboard events.")
        self.actions.append({"action": "native-return-file-picker", "name": captured_name,
                             "value": expected_path, "process_id": pid.value, "window": handle})
        trace_native_ui("native-file-picker-return-enqueued", action=self.actions[-1])


    def ready_path_field(self, window, names, metadata):
        """Admit one interactive path edit within the captured owned picker."""
        self.owned(window)
        handle, owner = metadata["window"], metadata["owner_window"]
        require(getattr(self, "active_picker", None) is metadata
                and metadata["process_id"] == os.getpid()
                and window.CurrentNativeWindowHandle == handle
                and window.CurrentName == metadata["title"],
                "The tracked native picker identity changed before path readiness.")
        rows = self.visible_windows()
        targets = [row for row in rows if row["window"] == handle]
        owners = [row for row in rows if row["window"] == owner]
        require(len(targets) == 1 and len(owners) == 1 and owner != handle
                and targets[0]["title"] == metadata["title"]
                and targets[0]["process_id"] == metadata["process_id"]
                and targets[0]["owner_window"] == owner
                and owners[0]["process_id"] == metadata["process_id"],
                "The captured native picker or its owned parent changed during path readiness.")
        fields = self.controls(window, self.types.UIA_EditControlTypeId, names)
        require(len(fields) <= 1, "Ambiguous native Windows path field.")
        if not fields:
            return None
        field = self.owned(fields[0])
        if (not targets[0]["enabled"] or not window.CurrentIsEnabled
                or not field.CurrentIsEnabled):
            return None
        require(not self.pattern(field, "Value").CurrentIsReadOnly,
                "The native Windows path field is read-only.")
        return field

    def picker(self, title, path, *, folder=False, save=False):
        trace_native_ui("native-picker-begin", title=title, folder=folder, save=save)
        window = self.window(title)
        metadata = self.track_picker(window, title)
        handle = metadata["window"]
        # Stock qualification runners use the ordinary English Windows shell;
        # product captions are independently selected Ukrainian strings.
        names = ("Folder:", "Folder") if folder else ("File name:", "File name")
        try:
            field = self.until(lambda: self.ready_path_field(window, names, metadata),
                               "native Windows path field")
        except BaseException as error:
            observed, observed_total, inventory_error = [], None, None
            try:
                self.owned(window)
                require(window.CurrentNativeWindowHandle == handle
                        and window.CurrentName == title,
                        "The failed native picker no longer has its captured identity.")
                rows = self.controls(window, self.types.UIA_EditControlTypeId)
                observed_total = len(rows)
                for row in rows[:64]:
                    self.owned(row)
                    observed.append({"name": str(row.CurrentName)[:256],
                                     "automation_id": str(row.CurrentAutomationId)[:256],
                                     "control_type": int(row.CurrentControlType),
                                     "enabled": bool(row.CurrentIsEnabled)})
            except BaseException as inventory_failure:
                inventory_error = type(inventory_failure).__name__
            try:
                trace_native_ui("native-path-field-lookup-failed", window=handle,
                    requested_names=list(names), error=type(error).__name__,
                    observed=observed, observed_total=observed_total,
                    truncated=observed_total is not None and observed_total > len(observed),
                    inventory_error=inventory_error)
            except BaseException:
                pass  # Diagnostics must not replace the original readiness failure.
            raise
        self.value(field, str(path))
        if folder:
            self.button(window, ("Select Folder", "Select folder"))
        else:
            self.accept_file_picker(window, field, path, commit_text=save)
        trace_native_ui("native-picker-accept-enqueued", title=title)
        self.until(lambda: not self.user.IsWindowVisible(handle) or None,
                   "closed actual native picker: " + title)
        self.active_picker = None


def owned_origins(report):
    import carr_library
    verifier = load_script("scripts/windows_automatic_ocr_smoke.py")
    root = verifier._installed_package_root(importlib.metadata.distributions(), carr_library.__file__, CHECKOUT)
    expected = CHECKOUT / "src/carr_library"
    hashes = {}
    for name, module in tuple(sys.modules.items()):
        if name != "carr_library" and not name.startswith("carr_library."):
            continue
        filename = getattr(module, "__file__", None)
        if filename is None:
            continue
        relative = Path(*name.split(".")[1:])
        relative = relative / "__init__.py" if hasattr(module, "__path__") else relative.with_suffix(".py")
        actual = Path(filename).resolve(strict=True)
        require(actual == root / relative and digest(actual) == digest(expected / relative),
                "Product source was shadowed or differs from the installed candidate: " + name)
        hashes[name] = digest(actual)
    required = ("carr_library.ui.desktop_app", "carr_library.audio.musicgen_assets",
                "carr_library.audio.musicgen_setup", "carr_library.runtime_settings")
    require(all(name in hashes for name in required), "Required installed setup modules were not used.")
    report["installed_module_sha256"] = hashes


def absence(args):
    paths = [Path(value).absolute() for value in args.retired_path]
    require(paths, "Provide the retired builder/component/acquisition paths explicitly.")
    require(all(not os.path.lexists(path) for path in paths), "An original build or asset path is still reachable.")
    return [str(path) for path in paths]


def collect_generation(args, profile, report):
    from carr_library.audio.model_manifest import LocalModelManifest
    from carr_library.audio.ffmpeg import measure_loudness
    output = args.work / "outputs/relocated-musicgen.wav"
    require(output.is_file(), "The actual saved-profile UI did not publish a WAV.")
    with wave.open(str(output), "rb") as audio:
        geometry = (audio.getnframes(), audio.getframerate(), audio.getnchannels(), audio.getsampwidth())
        require(geometry == (96000, 48000, 1, 2), "The actual generated PCM geometry differs from the request.")
        samples = array("h", audio.readframes(96000))
    if sys.byteorder != "little":
        samples.byteswap()
    peak = max(map(abs, samples))
    require(0 < peak < 32768, "The saved-profile MusicGen output is silent or sample-clipped.")
    metadata = output.with_suffix(".music.json")
    require(metadata.is_file(), "The renderer did not publish its real music provenance.")
    receipt = json.loads(metadata.read_bytes())
    require(receipt["engine"] == "musicgen" and receipt["sha256"] == digest(output)
            and receipt["frames"] == 96000 and receipt["sample_rate"] == 48000
            and receipt["seed"] == 107 and receipt["tempo"] == 100 and receipt["mood"] == "bright"
            and receipt["chunks"] == 1 and receipt["reused_chunks"] == 0
            and receipt["description"] == "Original instrumental music, no vocals.",
            "The generated WAV does not match the actual saved-profile UI settings and neural provenance.")
    require(not output.with_suffix(".mid").exists(), "A procedural MIDI result cannot qualify MusicGen.")
    measurement = measure_loudness(output, ffmpeg=args.ffmpeg)
    require(all(type(measurement[key]) in (int, float) and math.isfinite(measurement[key])
                for key in ("integrated_lufs", "true_peak_dbfs", "loudness_range_lu"))
            and measurement["true_peak_dbfs"] < 0, "Neural output loudness measurement is invalid.")
    manifest = LocalModelManifest.load(profile.manifest_path, engine="musicgen", expected_sha256=profile.manifest_sha256)
    require(receipt["model"] == manifest.cache_identity(), "Neural provenance belongs to another registered model.")
    require(digest(output) == receipt["sha256"], "The actual WAV changed during production measurement.")
    report.update(audio={"path": str(output), "sha256": digest(output), "frames": geometry[0],
                         "sample_rate": geometry[1], "peak_pcm16": peak, **measurement},
                  music_provenance=receipt,
                  current_model_inventory=manifest.verify(require_complete=True, require_unlinked=True))


def run_ui(args, report):
    import comtypes.client
    comtypes.client.gen_dir = None
    import wx
    from carr_library.application import LibraryApp
    from carr_library.runtime_settings import EngineProfileStore
    from carr_library.audio import musicgen_setup as setup, music, engines as audio_engines
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.engine_settings_labels import engine_translator
    from carr_library.ui.musicgen_setup import UK
    from carr_library.ui.studio_dialog_language import accessible_caption, dialog_translator
    from carr_library.ui.studio_labels import studio_text
    from carr_library.ui.audio_studio import AudioStudioDialog, StudioController
    require(wx.Platform == "__WXMSW__", "A real wxMSW application is required.")
    library_root = args.work / "library"
    model_parent = args.work / "relocated-components"
    output_parent = args.work / "outputs"
    app = wx.App(False)
    library = LibraryApp(library_root)
    frame = DesktopFrame(library, ui_language="uk")
    app.SetTopWindow(frame)
    frame.Show()
    store = EngineProfileStore(library_root)
    captured_plan = setup.plan()
    report["runtime_builder_binding"] = captured_plan["runtime"]
    report["original_paths_absent"] = absence(args)
    require(not any(Path(path).is_relative_to(args.work) or args.work.is_relative_to(Path(path))
                    for path in report["original_paths_absent"]),
            "Retired builder paths must not overlap the active qualification workspace.")
    en, mt = engine_translator(frame), dialog_translator(frame, UK)
    st = lambda message: studio_text("uk", message)
    # Use the product's own fixed confirmation translation, not OS locale.
    from carr_library.ui.research_actions import _DIALOG_UK
    app_ok = accessible_caption(_DIALOG_UK["&OK"])
    stop, errors = threading.Event(), []
    objects = {}
    audit_errors, launch_observer = [], None
    phase_deadline = time.monotonic() + (2400 if args.phase == "setup" else 900)

    def audit(event, values):
        if event == "subprocess.Popen" and args.phase == "setup":
            audit_errors.append("MusicGen user setup attempted to launch an executable.")
            raise AssertionError(audit_errors[-1])
    sys.addaudithook(audit)

    def expected_worker():
        profiles = store.snapshot().profiles
        require(len(profiles) == 1, "The generation registry must retain one exact selected profile.")
        return Path(profiles[0].manifest_path).parent / "runtime/python.exe", music._MUSICGEN_WORKER

    def close_main_frame():
        if frame and not frame.IsBeingDeleted():
            frame.Close()

    cleanup = CleanupOwnedModals(wx, frame, close_main_frame, errors.append,
        native_picker=lambda: getattr(objects.get("native_controls"), "active_picker", None))
    cleanup_fallback_scheduled = False

    def cleanup_fallback():
        if (cleanup.native_pending is not None or cleanup.native_failed
                or cleanup.pending is not None or cleanup.modals()):
            trace_native_ui("cleanup-fallback-awaits-owned-modal")
            return
        trace_native_ui("cleanup-fallback-exit-main-loop")
        app.ExitMainLoop()

    def close_frame():
        nonlocal cleanup_fallback_scheduled
        trace_native_ui("close-frame-requested", failure=bool(errors))
        if errors:
            frame.cancel_event.set()
            if "studio" in objects:
                objects["studio"].cancel()
            cleanup.request()
            if not cleanup_fallback_scheduled:
                cleanup_fallback_scheduled = True
                wx.CallLater(10000, cleanup_fallback)
        else:
            close_main_frame()

    def dispatch(function):
        wx.CallAfter(function)

    def observe():
        controls = None
        try:
            trace_native_ui("observer-begin", phase=args.phase)
            controls = NativeControls(stop, report["native_actions"])
            objects["native_controls"] = controls
            trace_native_ui("observer-uia-ready")
            if args.phase == "setup":
                require(not store.snapshot().profiles, "Setup acceptance requires a fresh private registry.")
                model_parent.mkdir()
                output_parent.mkdir()
                trace_native_ui("open-engine-settings-requested")
                dispatch(frame.engine_settings_actions)
                engines = controls.window(en("Local engine profiles"))
                trace_native_ui("engine-settings-observed")
                controls.button(engines, (accessible_caption(en("Install &MusicGen...")).replace("...", ""),))
                setup_window = controls.window(mt("Install MusicGen"))
                trace_native_ui("musicgen-setup-observed")
                edits = [row for row in controls.controls(setup_window, controls.types.UIA_EditControlTypeId)
                         if not controls.pattern(row, "Value").CurrentIsReadOnly]
                require(len(edits) == 1, "The actual setup must have exactly one editable profile name.")
                controls.value(edits[0], PROFILE_NAME)
                controls.button(setup_window, (accessible_caption(mt("Choose ZIP and &install...")),))
                controls.picker(mt("Choose the reviewed MusicGen runtime ZIP"), args.archive)
                controls.picker(mt("Choose the parent folder for a new MusicGen installation"), model_parent, folder=True)
                consent = controls.window(mt("Approve local MusicGen setup"))
                trace_native_ui("setup-approval-observed")
                words = [row.CurrentName for row in controls.controls(consent, controls.types.UIA_TextControlTypeId)]
                require(any("CC-BY-NC-4.0" in value and PROFILE_NAME in value for value in words),
                        "The actual personal-use approval did not display the selected profile and license.")
                controls.button(consent, ("Yes",))
                trace_native_ui("setup-approval-enqueued")
                def registered():
                    require(not audit_errors, "\n".join(audit_errors))
                    values = store.snapshot().profiles
                    require(len(values) <= 1, "Setup published an unexpected extra profile.")
                    if values:
                        return values[0]
                    starts = controls.matching_buttons(setup_window,
                        (accessible_caption(mt("Choose ZIP and &install...")),))
                    if len(starts) == 1 and starts[0].CurrentIsEnabled:
                        status = controls.pattern(controls.one(setup_window, controls.types.UIA_EditControlTypeId,
                            (mt("MusicGen setup status"),), "actual setup status"), "Value").CurrentValue
                        initial = mt("No files are changed until you approve the selected ZIP and model downloads.")
                        require(status == initial, "The actual setup settled without a profile: " + status)
                    return None
                trace_native_ui("awaiting-completed-registry-profile")
                profile = controls.until(registered, "actual completed MusicGen profile", timeout=2200)
                trace_native_ui("completed-registry-profile-observed", profile_id=profile.id)
                require(profile.name == PROFILE_NAME and profile.engine == "musicgen" and profile.enabled,
                        "The actual setup registered a different profile.")
                root = Path(profile.manifest_path).parent
                require(root.parent == model_parent and root.name.startswith("MusicGen-"),
                        "Setup did not use a new relocated model directory.")
                controls.until(lambda: controls.ready_button(setup_window,
                    (accessible_caption(mt("Choose ZIP and &install...")),), "settled setup button"),
                    "settled actual setup worker", timeout=45)
                report["profile"] = asdict(profile)
                report["completed_setup_status"] = controls.pattern(controls.one(
                    setup_window, controls.types.UIA_EditControlTypeId, (mt("MusicGen setup status"),),
                    "actual setup status"), "Value").CurrentValue
                require(PROFILE_NAME in report["completed_setup_status"]
                        and str(profile.manifest_path) in report["completed_setup_status"],
                        "The actual setup UI did not acknowledge the retained profile and manifest.")
                controls.button(setup_window, (accessible_caption(mt("C&lose")),))
                engines = controls.window(en("Local engine profiles"))
                controls.button(engines, (accessible_caption(en("&Close")),))
                controls.until(lambda: not any(row["title"] == en("Local engine profiles")
                    for row in controls.visible_windows()) or None, "closed actual engine settings")
                report["setup"] = "PASS"
                report["setup_executable_launches"] = 0
            else:
                previous = json.loads(args.setup_report.read_bytes())
                require(previous["status"] == "PASS" and previous["phase"] == "setup"
                        and previous["application_source_commit"] == args.source_commit
                        and previous["bundle_manifest_sha256"] == report["bundle_manifest_sha256"]
                        and previous["schema"] == SCHEMA and previous["work"] == str(args.work),
                        "Generation requires the exact installed application's completed setup receipt.")
                profile = store.snapshot().profile(previous["profile"]["id"])
                require(asdict(profile) == previous["profile"] and profile.name == PROFILE_NAME,
                        "The saved profile did not survive the separate application process.")
                require(captured_plan["runtime"] == previous["runtime_builder_binding"],
                        "Runtime builder identity changed between setup and generation.")
                require(not os.path.lexists(args.archive), "Remove the owned acquisition ZIP before generation.")
                def open_studio():
                    controller = StudioController(private_root=library_root)
                    studio = objects["studio"] = AudioStudioDialog(frame, controller)
                    studio.show()
                dispatch(open_studio)
                studio_window = controls.window(st("Audio Studio — Local only"))
                tab = controls.one(studio_window, controls.types.UIA_TabItemControlTypeId,
                                   (st("Production"),), "Audio Studio Production page")
                controls.pattern(tab, "SelectionItem").Select()
                controls.until(lambda: controls.pattern(tab, "SelectionItem").CurrentIsSelected or None,
                               "selected actual Production page")
                trace_native_ui("awaiting-initial-studio-controls")
                controls.until(lambda: controls.ready_button(studio_window,
                    (st("Choose FFmpeg executable"),), "ready FFmpeg selection"),
                    "completed initial Studio discovery", timeout=45)
                trace_native_ui("initial-studio-controls-ready")
                controls.button(studio_window, (st("Choose FFmpeg executable"),))
                controls.picker(st("Choose reviewed local FFmpeg executable"), args.ffmpeg)
                def selected_ffmpeg():
                    studio = objects.get("studio")
                    value = studio.controller.ffmpeg if studio is not None else None
                    return (str(value) if value is not None
                            and Path(value).resolve(strict=True) == args.ffmpeg.resolve(strict=True)
                            else None)
                selected = controls.until(selected_ffmpeg, "actual selected local FFmpeg executable")
                report["native_ffmpeg_selection"] = {"status": "PASS", "path": selected,
                    "entrypoint": "Audio Studio Production / Choose FFmpeg executable / native FileDialog"}
                progress = controls.one(studio_window, controls.types.UIA_EditControlTypeId,
                                        (st("Audio Studio status and render progress"),), "actual Studio status")
                previous_status = controls.pattern(progress, "Value").CurrentValue
                controls.button(studio_window, (st("Generate local audio..."),))
                controls.choose(st("Generate local audio"), st("Music"), app_ok)
                controls.choose(st("Local music engine"), "MusicGen", app_ok)
                controls.choose(st("Music mood"), st("bright"), app_ok)
                controls.choose(st("Saved MusicGen profile"), PROFILE_NAME, app_ok)
                settings = controls.window(st("Local music settings"))
                for label, value in (("Duration in seconds", "2"), ("Seed for reproducible generation", "107"),
                                     ("Tempo in beats per minute", "100"), ("Source level from 0 to 1", "0.18"),
                                     ("Description of the instrumental music", "Original instrumental music, no vocals.")):
                    controls.value(controls.one(settings, controls.types.UIA_EditControlTypeId,
                                                (st(label),), "actual music setting"), value)
                controls.button(settings, (app_ok,))
                output = output_parent / "relocated-musicgen.wav"
                controls.picker(st("Save generated audio to a new WAV"), output, save=True)
                def published():
                    if output.is_file():
                        return output
                    studio = objects.get("studio")
                    if studio is not None and not studio.busy:
                        status = controls.pattern(progress, "Value").CurrentValue
                        require(status == previous_status, "The actual generation settled without a WAV: " + status)
                    return None
                controls.until(published, "actual neural WAV publication", timeout=780)
                def settled():
                    value = objects.get("studio")
                    return value if value is not None and not value.busy else None
                studio = controls.until(settled, "settled native generation worker", timeout=30)
                launch_observer.verify(report)
                report["profile"] = asdict(profile)
                report["generation"] = "PASS"
                controls.button(studio_window, (st("Close Audio Studio"),))
                controls.until(lambda: not any(row["title"] == st("Audio Studio — Local only")
                    for row in controls.visible_windows()) or None, "closed actual Audio Studio")
            report["ui_path"] = "PASS"
            trace_native_ui("observer-complete", phase=args.phase)
        except BaseException:
            trace_native_ui("observer-failed", phase=args.phase)
            errors.append(traceback.format_exc())
            print(json.dumps({"native_ui_error": errors[-1]}, ensure_ascii=False), flush=True)
        finally:
            trace_native_ui("observer-uia-close-begin")
            if controls is not None:
                controls.close()
            trace_native_ui("observer-frame-close-queued")
            dispatch(close_frame)

    watcher = threading.Thread(target=observe, name="musicgen-native-uia", daemon=True)
    def deadline():
        if time.monotonic() >= phase_deadline:
            trace_native_ui("phase-deadline-reached", phase=args.phase)
            errors.append("The owned native acceptance exceeded its phase deadline.")
            stop.set()
            if "studio" in objects:
                objects["studio"].cancel()
            frame.cancel_event.set()
            close_frame()
            return
        wx.CallLater(500, deadline)
    wx.CallLater(500, deadline)
    try:
        if args.phase == "generate":
            launch_observer = MusicGenLaunchObserver(audio_engines, expected_worker)
        watcher.start()
        trace_native_ui("main-loop-begin", phase=args.phase)
        app.MainLoop()
        trace_native_ui("main-loop-returned", phase=args.phase)
    finally:
        stop.set()
        try:
            trace_native_ui("observer-join-begin")
            watcher.join(timeout=10)
            trace_native_ui("observer-join-returned", alive=watcher.is_alive())
        finally:
            if launch_observer is not None:
                launch_observer.record(report)
                launch_observer.close()
    require(not watcher.is_alive(), "The owned native observer did not settle.")
    require(not errors, "\n".join(errors))
    require(report.get("ui_path") == "PASS", "The actual UI sequence did not complete.")
    require(not wx.GetTopLevelWindows(), "The actual application retained a native window.")
    owned_origins(report)
    require(not library_root.joinpath(".restore-incomplete").exists(), "The private library is incomplete.")
    with sqlite3.connect(library_root / "library.sqlite") as database:
        require(database.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
                "The private setup/generation library failed SQLite integrity.")
    if args.phase == "generate":
        launch_observer.verify(report)
        collect_generation(args, store.snapshot().profile(report["profile"]["id"]), report)
    report["status"] = "PASS"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("setup", "generate"))
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--ffmpeg", type=Path, required=True)
    parser.add_argument("--retired-path", action="append", required=True)
    parser.add_argument("--setup-report", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = {"schema": SCHEMA, "status": "FAIL", "phase": args.phase, "application_source_commit": args.source_commit,
              "native_actions": [], "execution_platform": sys.platform, "native_file_picker": "PENDING",
              "physical_keyboard": "NOT_RUN", "nvda": "NOT_RUN", "listening": "NOT_RUN",
              "multi_hour_neural_generation": "NOT_RUN", "native_egress_measurement": "NOT_MEASURED"}
    native_handle = None
    traceback_watchdog = None
    try:
        # The parent owns this stderr log and the existing hard process deadline.
        # At most 20 periodic dumps fit inside the 2460-second setup allowance.
        traceback_watchdog = PeriodicTraceback()
        trace_native_ui("probe-begin", phase=args.phase)
        require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
                "Use native Windows installed Python with -I -B -X utf8.")
        require(os.environ.get("GITHUB_SHA") == args.source_commit,
                "Bind the installed consumer to this workflow's exact final application source.")
        require(re.fullmatch("[0-9a-f]{40}", args.source_commit), "Use an immutable final application source.")
        for name in ("bundle", "work", "archive", "ffmpeg", "report"):
            setattr(args, name, getattr(args, name).absolute())
        require(not args.report.exists(), "Use a new result path.")
        report["work"] = str(args.work)
        if args.phase == "setup":
            args.work.mkdir(exist_ok=True)
            require(not any((args.work / name).exists() for name in ("library", "relocated-components", "outputs")),
                    "Setup requires an unused owned library/component/output workspace.")
            require(args.archive.is_file(), "The qualified runtime ZIP is missing.")
        else:
            require(args.work.is_dir() and args.setup_report is not None and args.setup_report.is_file(),
                    "Generation requires the completed owned setup workspace and receipt.")
        require(args.ffmpeg.is_file(), "The exact installed FFmpeg executable is missing.")
        desktop = load_script("scripts/windows_installed_desktop_smoke.py")
        args.bundle, manifest_sha = desktop.admit(args)
        report["bundle_manifest_sha256"] = manifest_sha
        native_handle = admit_native_runtime(args.bundle, report)
        report["interpreter"] = str(Path(sys.executable).resolve(strict=True))
        # The caller uses the existing isolated native-launcher environment for
        # the same workspace in both processes. No user library is opened.
        from platformdirs import user_data_path
        from carr_library import preferences
        require(user_data_path("Universal Research Library", appauthor=False, roaming=False).resolve().is_relative_to(args.work)
                and preferences.preference_file().resolve().is_relative_to(args.work),
                "The native acceptance environment must isolate its real preferences and data.")
        if args.phase == "setup":
            require(not preferences.preference_file().exists(), "Setup requires fresh private application preferences.")
        report["ffmpeg"] = {"path": str(args.ffmpeg), "sha256": digest(args.ffmpeg)}
        run_ui(args, report)
        report["native_file_picker"] = "PASS"
        report["native_runtime_retained_through_ui"] = True
    except BaseException as error:
        report.update(status="FAIL", error=type(error).__name__ + ": " + str(error), traceback=traceback.format_exc())
    finally:
        if traceback_watchdog is not None:
            try:
                traceback_watchdog.close()
            except BaseException as error:
                report.update(status="FAIL", traceback_watchdog_error=type(error).__name__ + ": " + str(error))
        if native_handle is not None:
            try:
                native_handle.close()
                report["private_native_handle_closed"] = True
            except BaseException as error:
                report.update(status="FAIL", native_cleanup_error=type(error).__name__ + ": " + str(error))
    trace_native_ui("probe-finish", phase=args.phase, status=report["status"])
    write(args.report, report)
    print(json.dumps(report, ensure_ascii=False, allow_nan=False), flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
