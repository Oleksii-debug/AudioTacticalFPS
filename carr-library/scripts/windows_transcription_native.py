"""Reviewed native-window and modal-unwind support for ASR package acceptance.

These definitions are retained verbatim from donor
3611115cda76b9add2868c964eb334d88a772676:
- NativeWindows and installed_identity:
  scripts/windows_local_companion_gui_smoke.py,
  Git blob 85d81be9a0252d1b973c823b15dc4f828940d822.
- native_window_belongs_to and NativeModalFailureUnwind:
  tests/ui/native_nvda_research_smoke.py,
  Git blob 7f92f69b3b7ededd56c29168ea469f14eeb1f450.

Only those existing definitions and their standard-library dependencies are
included. Importing this module starts no native UI, process, model or probe.
The current independent NVDA qualifier remains unchanged.
"""
from __future__ import annotations

import importlib
import os
from pathlib import Path
import runpy
import sys


class NativeWindows:
    """Read exact native ownership and send keys only to this process's window."""
    def __init__(self):
        import ctypes
        from ctypes import wintypes as w
        self.c, self.w = ctypes, w
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        declarations = (
            (self.user, "GetForegroundWindow", [], w.HWND),
            (self.user, "GetWindowThreadProcessId", [w.HWND, ctypes.POINTER(w.DWORD)], w.DWORD),
            (self.user, "GetWindow", [w.HWND, w.UINT], w.HWND),
            (self.user, "GetAncestor", [w.HWND, w.UINT], w.HWND),
            (self.user, "GetClassNameW", [w.HWND, w.LPWSTR, ctypes.c_int], ctypes.c_int),
            (self.user, "GetWindowTextW", [w.HWND, w.LPWSTR, ctypes.c_int], ctypes.c_int),
            (self.user, "GetDlgItem", [w.HWND, ctypes.c_int], w.HWND),
            (self.user, "IsWindowEnabled", [w.HWND], w.BOOL),
            (self.user, "IsWindowVisible", [w.HWND], w.BOOL),
            (self.user, "SetFocus", [w.HWND], w.HWND),
            (self.kernel, "OpenProcess", [w.DWORD, w.BOOL, w.DWORD], w.HANDLE),
            (self.kernel, "CloseHandle", [w.HANDLE], w.BOOL),
            (self.kernel, "WaitForSingleObject", [w.HANDLE, w.DWORD], w.DWORD),
            (self.kernel, "QueryFullProcessImageNameW",
             [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)], w.BOOL),
            (self.kernel, "CreateToolhelp32Snapshot", [w.DWORD, w.DWORD], w.HANDLE),
        )
        for api, name, arguments, returns in declarations:
            method = getattr(api, name)
            method.argtypes, method.restype = arguments, returns

        class GUIInfo(ctypes.Structure):
            _fields_ = [("cbSize", w.DWORD), ("flags", w.DWORD),
                        *[(name, w.HWND) for name in
                          ("hwndActive", "hwndFocus", "hwndCapture", "hwndMenuOwner",
                           "hwndMoveSize", "hwndCaret")], ("rcCaret", w.RECT)]

        class ProcessEntry(ctypes.Structure):
            _fields_ = [
                ("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", w.DWORD),
                ("cntThreads", w.DWORD), ("th32ParentProcessID", w.DWORD),
                ("pcPriClassBase", w.LONG), ("dwFlags", w.DWORD), ("szExeFile", w.WCHAR * 260)]
        self.GUIInfo, self.ProcessEntry = GUIInfo, ProcessEntry
        self.user.GetGUIThreadInfo.argtypes = [w.DWORD, ctypes.POINTER(GUIInfo)]
        self.user.GetGUIThreadInfo.restype = w.BOOL
        for name in ("Process32FirstW", "Process32NextW"):
            method = getattr(self.kernel, name)
            method.argtypes, method.restype = [w.HANDLE, ctypes.POINTER(ProcessEntry)], w.BOOL

    def text(self, window, *, class_name=False):
        # Windows class names are bounded to 256 characters. Keep their buffer
        # below the 16-bit byte capacity used by the native Unicode class API.
        buffer = self.c.create_unicode_buffer(512 if class_name else 32768)
        method = self.user.GetClassNameW if class_name else self.user.GetWindowTextW
        copied = method(window, buffer, len(buffer))
        if class_name and copied <= 0:
            raise OSError(self.c.get_last_error(), "GetClassNameW did not return the actual window class.")
        if class_name and copied >= len(buffer) - 1:
            raise ValueError("The actual native window class was truncated.")
        return buffer.value

    def process_id(self, window):
        result = self.w.DWORD()
        if not self.user.GetWindowThreadProcessId(window, self.c.byref(result)):
            raise OSError("Native window identity is unavailable.")
        return result.value

    def focus(self):
        info = self.GUIInfo()
        info.cbSize = self.c.sizeof(info)
        if not self.user.GetGUIThreadInfo(0, self.c.byref(info)):
            raise OSError("Native foreground focus is unavailable.")
        return info.hwndFocus

    def require_foreground(self, window):
        if (self.user.GetForegroundWindow() != window
                or self.process_id(window) != os.getpid()):
            raise AssertionError("The tested native window does not own foreground input.")

    def chooser(self, owner, title):
        window = self.user.GetForegroundWindow()
        if not window or window == owner:
            return None
        if self.process_id(window) != os.getpid():
            raise AssertionError("A foreign process owns the folder chooser foreground.")
        if self.text(window, class_name=True) != "#32770":
            return None
        ancestor = self.user.GetWindow(window, 4)  # GW_OWNER; never a title/name scan.
        seen = set()
        while ancestor and ancestor not in seen and len(seen) < 8:
            if self.process_id(ancestor) != os.getpid():
                raise AssertionError("The native chooser owner escaped the tested process.")
            if ancestor == owner:
                if self.text(window) != title:
                    raise AssertionError("A different native dialog received the folder-selection action.")
                return window
            seen.add(ancestor)
            ancestor = self.user.GetWindow(ancestor, 4)
        raise AssertionError("The folder chooser is not owned by the tested model panel.")

    def address(self, chooser):
        self.require_foreground(chooser)
        focused = self.focus()
        if (focused and self.user.GetAncestor(focused, 2) == chooser
                and self.text(focused, class_name=True).casefold() == "edit"):
            return focused
        return None

    def confirmation(self, chooser):
        self.require_foreground(chooser)
        button = self.user.GetDlgItem(chooser, 1)  # Native common-dialog IDOK.
        if (not button or self.text(button, class_name=True).casefold() != "button"
                or not self.user.IsWindowVisible(button) or not self.user.IsWindowEnabled(button)
                or self.user.GetAncestor(button, 2) != chooser or not self.text(button)):
            raise AssertionError("The native folder chooser has no enabled confirmation button.")
        return button

    def parents(self):
        # Inspect IDs only. No process-name search and no terminate permission.
        snapshot = self.kernel.CreateToolhelp32Snapshot(2, 0)
        if snapshot == self.c.c_void_p(-1).value:
            raise OSError("The native process snapshot is unavailable.")
        try:
            entry = self.ProcessEntry()
            entry.dwSize = self.c.sizeof(entry)
            if not self.kernel.Process32FirstW(snapshot, self.c.byref(entry)):
                raise OSError("The native process snapshot is empty.")
            result = {}
            while True:
                result[entry.th32ProcessID] = entry.th32ParentProcessID
                if len(result) > 40960:
                    raise RuntimeError("The process observation exceeds its bound.")
                if not self.kernel.Process32NextW(snapshot, self.c.byref(entry)):
                    if self.c.get_last_error() != 18:  # ERROR_NO_MORE_FILES
                        raise OSError("The native process snapshot was incomplete.")
                    return result
        finally:
            self.kernel.CloseHandle(snapshot)

    def hold_process(self, pid, executable):
        handle = self.kernel.OpenProcess(0x100000 | 0x1000, False, pid)
        if not handle:
            raise OSError("The exact owned process cannot be observed.")
        try:
            size = self.w.DWORD(32768)
            path = self.c.create_unicode_buffer(size.value)
            if not self.kernel.QueryFullProcessImageNameW(handle, 0, path, self.c.byref(size)):
                raise OSError("The owned process image cannot be observed.")
            if Path(path.value).resolve() != Path(executable).resolve():
                raise AssertionError("The exact owned PID runs a different executable.")
            if self.kernel.WaitForSingleObject(handle, 0) != 258:
                raise AssertionError("The observed owned process already exited.")
            return handle
        except BaseException:
            self.kernel.CloseHandle(handle)
            raise

    def exited(self, handle):
        result = self.kernel.WaitForSingleObject(handle, 0)
        if result not in (0, 258):
            raise OSError("The retained owned process handle cannot be observed.")
        return result == 0


def installed_identity(checkout, commit, tree):
    if sys.platform != "win32" or not sys.flags.isolated or sys.version_info[:3] != (3, 11, 18):
        raise RuntimeError("Use the actual installed Windows CPython 3.11.18 with -I.")
    from carr_library.installed_setup import _running_installation
    from carr_library.native_checks import _manifest
    root, environment = _running_installation()
    manifest = _manifest(root)
    if (manifest.get("source_commit") != commit or manifest.get("source_tree") != tree
            or not manifest["bundled_python"] or not manifest.get("bundled_native_runtime")):
        raise AssertionError("The full installed bundle differs from this exact source identity.")
    namespace = {}
    exec(runpy.run_path(str(checkout / "scripts/ci_check.py"))["INSTALLED_IDENTITY"], namespace)
    packages = {name: Path(importlib.import_module(name).__file__).resolve().parent
                for name in ("carr_library", "bootstrap")}
    total = namespace["verify_packaged_python"](checkout, packages)
    if any(not path.is_relative_to(environment / "Lib/site-packages") for path in packages.values()):
        raise AssertionError("The application packages are not in this full installed environment.")
    return {"installation_root": str(root), "environment": str(environment),
            "python": str(Path(sys.executable)), "base_prefix": sys.base_prefix,
            "source_commit": commit, "source_tree": tree, "python_files": total,
            "package_roots": {name: str(path) for name, path in packages.items()}}


def native_window_belongs_to(window, owner):
    """Follow only this probe's native parent chain, without adopting a window."""
    if owner is None:
        return False
    for _ in range(32):
        if window == owner:
            return True
        if window is None:
            return False
        window = window.GetParent()
    return False


class NativeModalFailureUnwind:
    """Return from one active native loop per turn, then stop owned callbacks.

    wxMSW EndModal hides its dialog and calls Exit on that dialog's loop. An
    outer modal loop is inactive while a nested reader is open. SetReturnCode
    does not exit a loop; ScheduleExit is applied only to GetActive(), allowing
    each ShowModal stack frame to return before the next owned timer fires.
    """
    def __init__(self, wx, failures, owns, *, maximum_turns=32):
        if type(maximum_turns) is not int or not 1 <= maximum_turns <= 32:
            raise ValueError("Native cleanup requires a bounded turn allowance.")
        self.wx, self.failures, self.owns = wx, failures, owns
        self.timer = None
        self.closed = False
        self.info = dict(started=False, finished=False, main_loop_returned=False,
                         turns=0, maximum_turns=maximum_turns, scheduled_exits=0,
                         stopped_timers=0, attempt_limit_reached=False, errors=[])

    def _error(self, stage, error):
        if len(self.info["errors"]) < 16:
            self.info["errors"].append({"stage": stage,
                "error": (type(error).__name__ + ": " + str(error))[:4096]})

    def _owned_modals(self):
        found, complete = [], True
        try:
            windows = tuple(self.wx.GetTopLevelWindows())
        except BaseException as error:
            self._error("enumerate owned windows", error)
            return found, False
        for window in windows:
            try:
                if (isinstance(window, self.wx.Dialog) and self.owns(window)
                        and window.IsModal()):
                    found.append(window)
            except BaseException as error:
                self._error("identify owned modal", error)
                complete = False
        return found, complete

    def fail(self, reason):
        if self.closed:
            return
        if self.info["started"]:
            if not self.failures or reason != self.failures[0]:
                self._error("additional failure during unwind", reason)
            return
        self.failures.append(reason)
        self.info["started"] = True
        self._turn()

    def _turn(self):
        if self.closed or self.info["finished"]:
            return
        self.timer = None
        if self.info["turns"] >= self.info["maximum_turns"]:
            return
        self.info["turns"] += 1
        modals, complete = self._owned_modals()
        for window in modals:
            try:
                window.SetReturnCode(self.wx.ID_CANCEL)
            except BaseException as error:
                self._error("set owned modal cancellation", error)
        # A failed return-code setter must never prevent the active loop exit.
        observed_active = True
        try:
            active = self.wx.EventLoopBase.GetActive()
        except BaseException as error:
            self._error("observe active native loop", error)
            active, observed_active = None, False
        if active is None and observed_active and complete and not modals:
            self.info["finished"] = True
            return
        if active is not None:
            try:
                active.ScheduleExit(self.wx.ID_CANCEL)
                self.info["scheduled_exits"] += 1
            except BaseException as error:
                self._error("schedule active native loop exit", error)
        if self.info["turns"] >= self.info["maximum_turns"]:
            self.info["attempt_limit_reached"] = True
            self._error("native unwind bound", RuntimeError(
                "The owned native loop stack did not finish within its turn allowance."))
            return
        try:
            self.timer = self.wx.CallLater(25, self._turn)
        except BaseException as error:
            self._error("schedule next owned unwind turn", error)

    def stop(self, timers):
        """Call after MainLoop returns and before Destroy or Yield."""
        self.closed = True
        pending, self.timer = self.timer, None
        for timer in [*timers, *([pending] if pending is not None else [])]:
            try:
                timer.Stop()
                self.info["stopped_timers"] += 1
            except BaseException as error:
                self._error("stop owned timer", error)
        timers.clear()
        self.info["main_loop_returned"] = True
        if self.info["started"]:
            try:
                modals, complete = self._owned_modals()
                self.info["finished"] = (complete and not modals
                    and self.wx.EventLoopBase.GetActive() is None)
            except BaseException as error:
                self._error("verify native loop unwind", error)
            if not self.info["finished"]:
                self._error("verify native loop unwind", RuntimeError(
                    "The owned modal stack did not fully return before teardown."))

