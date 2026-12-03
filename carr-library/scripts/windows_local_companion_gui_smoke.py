"""Actual installed Windows model-panel selection, ownership and close acceptance.

Run with the full standalone-f317 installation's .venv/Scripts/python.exe
-I -B -X utf8. This does not replace admission, profile stores, workers,
native dialogs or model services. A package must already be admitted by the
running application's production QUALIFIED_MANIFESTS.

The existing owner qualifiers prove inference and native model loading.
This probe adds the real EN/UK user flow and preserves their qualification
limits. It does not approve a research task, claim linguistic quality, or
claim NVDA/physical audio. Input packages and failure diagnostics stay private.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
from hashlib import sha256
import importlib
import json
import os
from pathlib import Path
import re
import runpy
import sqlite3
import sys
import threading
import time
import traceback


MODES = {
    "translation": {
        "port": 5000, "origin": "http://127.0.0.1:5000",
        "provider": "libretranslate-local", "capabilities": ("translation",),
        "model": "Nextcloud-AI/madlad400-3b-mt-ct2-int8"
                 "@aa32bbdeba7880eff2096ec044cb155a340a9400#",
        "session_parent": "TranslationSessions", "prefix": "madlad-",
        "title": "Translation — selected text derivatives",
        "folder": "Installed local translation package",
        "status": "Preview, language inventory and charge status",
        "choose": "Choose installed local translator...",
        "chooser": "Choose the installed local translation folder",
        "start": "Start local translator", "stop": "Stop local translator",
        "close": "Cl&ose", "startup": 420,
        "ready_text": "Local translator is running at {origin}. English ↔ Ukrainian. "
                      "Fetch languages, then preview and approve the selected text before translation.",
        "stopped_text": "Local translator stopped. Other processes were left running.",
    },
    "planner": {
        "port": 18089, "origin": "http://127.0.0.1:18089/v1",
        "provider": "openai-compatible", "capabilities": ("llm",),
        "model": "qwen2.5-7b-instruct-q4_k_m",
        "session_parent": "PlannerSessions", "prefix": "qwen-",
        "title": "Local planner — Qwen", "folder": "Installed local planner",
        "status": "Planner status", "choose": "Choose installed planner...",
        "chooser": "Choose the installed local planner folder",
        "start": "Start planner", "stop": "Stop planner", "close": "Close",
        "startup": 210,
        "ready_text": "Local planner is running. Open the assistant and choose the Local Qwen planner connection; "
                      "review the proposal before approving actions.",
        "stopped_text": "Local planner stopped.",
    },
}
CATALOG = [
    {"code": "en", "name": "English", "targets": ["uk"]},
    {"code": "uk", "name": "Ukrainian", "targets": ["en"]},
]


def require_profile(profiles, untouched, mode, manifest_sha256):
    """Require the exact new local account and preserve every prior account."""
    specification = MODES[mode]
    model = specification["model"] + (manifest_sha256 if mode == "translation" else "")
    previous = {profile.id: asdict(profile) for profile in untouched}
    current = {profile.id: asdict(profile) for profile in profiles}
    if len(current) != len(profiles) or any(current.get(key) != value for key, value in previous.items()):
        raise AssertionError("The model panel changed an existing connection profile.")
    added = [profile for profile in profiles if profile.id not in previous]
    if len(added) != 1:
        raise AssertionError("Starting one model must create exactly one matching local profile.")
    profile, = added
    if (profile.provider != specification["provider"] or profile.local is not True
            or profile.endpoint != specification["origin"] or profile.model != model
            or profile.capabilities != specification["capabilities"]
            or profile.credential_ref is not None):
        raise AssertionError("The model panel saved a different endpoint, model, capability or credential.")
    return profile


def require_ready(row, mode, checksum):
    """Reject another process/model receipt and preserve the owner's limits."""
    specification = MODES[mode]
    if (type(row) is not dict or row.get("status") != "READY"
            or row.get("manifest_sha256") != checksum
            or row.get("origin") != specification["origin"]
            or type(row.get("pid")) is not int or row["pid"] <= 0
            or row.get("api_loaded_weight_attestation") != "NOT_ATTESTED"):
        raise AssertionError("The real owner did not return its exact qualified readiness receipt.")
    if mode == "translation":
        if (row.get("languages") != CATALOG
                or row.get("professional_linguistic_acceptance") != "FAIL"):
            raise AssertionError("Translation readiness must retain its exact catalog and linguistic failure.")
    elif (row.get("model_id") != specification["model"]
          or row.get("semantic_acceptance") != "NOT_ATTESTED"):
        raise AssertionError("The planner receipt changed its model or semantic qualification.")
    return row["pid"]


def require_stopped(row, pid):
    if row != {"status": "STOPPED", "pid": pid, "family_quiescent": True}:
        raise AssertionError("The original owner has no exact normal-stop receipt.")


def require_direct_family(parents, child, controller, current):
    """Bind observed native PIDs to this probe's original two-level owner."""
    if (any(type(value) is not int or value <= 0 for value in (child, controller, current))
            or len({child, controller, current}) != 3
            or parents.get(child) != controller or parents.get(controller) != current):
        raise AssertionError("The native model is not in this process's exact owned family.")


def plain_record(path):
    from carr_library.audio.model_manifest import _read_json_snapshot
    return _read_json_snapshot(path, max_bytes=65536)[0]


def available_record(path):
    if not path.exists():
        return None
    try:
        return plain_record(path)
    except (ValueError, OSError):
        # The original controller closes its bounded record before readiness.
        # Only a complete snapshot is admitted, within the current phase limit.
        return None


def read_ledger(path):
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        return {table: connection.execute("SELECT count(*) FROM " + table).fetchone()[0]
                for table in ("approval", "operation")}
    finally:
        connection.close()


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
        buffer = self.c.create_unicode_buffer(32768)
        method = self.user.GetClassNameW if class_name else self.user.GetWindowTextW
        method(window, buffer, len(buffer))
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


def companion_api(runtime, mode, tools):
    return tools["madlad_companion.py"] if mode == "translation" else tools["modules"]["qwen_companion.py"]


def verify_companion(runtime, mode, root, checksum):
    from carr_library.local_companion_host import admitted_companion_host
    runtime._qualified(checksum)
    with runtime._tools() as tools, admitted_companion_host(
            mode, root, expected_manifest_sha256=checksum) as host:
        result = companion_api(runtime, mode, tools)["verify"](root, expected_sha256=checksum)
        return {"inventory": result, "host": dict(host)}


def run_probe(arguments, report, persist):
    from carr_library.native_runtime import activate_bundled_runtime
    native_runtime_handle = activate_bundled_runtime()
    import wx
    from carr_library.application import LibraryApp
    from carr_library.installation_lease import application_lease
    from carr_library.local_companion_settings import selected_companion, forget_companion
    from carr_library.preferences import preference_file
    from carr_library.providers import ProfileStore, ProviderProfile, BudgetLedger
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.studio_dialog_language import dialog_translator, accessible_caption

    mode, specification = arguments.mode, MODES[arguments.mode]
    runtime = importlib.import_module("carr_library.local_" +
                                     ("translation" if mode == "translation" else "planner") + "_runtime")
    panel_module = importlib.import_module("carr_library.ui." +
                                          ("translation_dialog" if mode == "translation" else "local_planner"))
    labels = importlib.import_module("carr_library.ui.translation_labels").UK if mode == "translation" else panel_module.UK
    identity = installed_identity(arguments.checkout, arguments.source_commit, arguments.source_tree)
    report["installed_identity"] = identity
    # An empty production allowlist is a blocked qualification, never a waiver.
    runtime._qualified(arguments.manifest_sha256)
    if arguments.manifest_sha256 not in runtime.QUALIFIED_MANIFESTS:
        raise AssertionError("This running application has not admitted the actual Windows package.")
    report["production_manifest_admission"] = arguments.manifest_sha256
    for kind in ("translation", "planner"):
        if selected_companion(kind) is not None:
            raise RuntimeError("Use a fresh qualification account without remembered model packages.")
    settings_path = preference_file()
    settings_before = settings_path.read_bytes() if settings_path.exists() else None
    companion = arguments.companion.resolve(strict=True)
    output = arguments.output.resolve(strict=True)
    for retained in (companion, Path(identity["installation_root"]), arguments.checkout):
        if output.is_relative_to(retained) or retained.is_relative_to(output):
            raise ValueError("Qualification output must be separate from the installation, source and model.")
    report["before"] = verify_companion(runtime, mode, companion, arguments.manifest_sha256)
    if report["before"]["host"]["python_archive_sha256"] != (
            "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f"):
        raise AssertionError("The actual installed companion host is not the admitted f317 Python.")
    persist()

    native = NativeWindows()
    with runtime._tools() as tools:
        native_api = (tools["windows_companion_process.py"] if mode == "translation"
                      else tools["modules"]["windows_companion_process.py"])
        listeners = native_api["listener_owners"]
        if listeners(specification["port"]):
            raise RuntimeError("The model port is occupied before this GUI qualification.")
    session_parent = settings_path.parent / specification["session_parent"]

    def session_paths():
        if not session_parent.exists():
            return set()
        return {path for path in session_parent.iterdir()
                if path.name.startswith(specification["prefix"])
                and not path.name.endswith("-controller") and path.is_dir()}

    initial_sessions = session_paths()
    owned_sessions, retained_handles, timers = [], [], []
    gui_done = threading.Event()
    state = {"panel": None, "returned": False, "phase": "creating-desktop",
             "complete": False, "failure_cleanup": False}
    # Two full UI admissions, one actual start, one close during a new start,
    # and bounded native chooser/settlement. Owner deadlines remain unchanged.
    hard_seconds = specification["startup"] + 540
    global_deadline = time.monotonic() + hard_seconds

    def checked(label, condition):
        if not condition:
            raise AssertionError(label)
        report["checks"].append(label)
        print("PASS: " + label, flush=True)

    def capture_diagnostics():
        """Only this probe's two new sessions; bounded tails, never old/user logs."""
        from carr_library.audio.jobs import regular_file
        diagnostics = {}
        try:
            sessions = sorted(session_paths() - initial_sessions)[:2]
        except Exception as error:
            report["session_diagnostics"] = {"collection_error": type(error).__name__}
            return
        for session in sessions:
            for directory in (session, session.with_name(session.name + "-controller")):
                for filename in ("stdout.log", "stderr.log"):
                    path = directory / filename
                    key = session.name + "/" + directory.name + "/" + filename
                    try:
                        info = regular_file(path)
                        with path.open("rb") as stream:
                            stream.seek(max(0, info.st_size - 16384))
                            raw = stream.read(16384)
                        diagnostics[key] = raw.decode("utf-8", errors="replace")
                    except FileNotFoundError:
                        pass
                    except Exception as error:
                        diagnostics[key] = "Diagnostic unavailable: " + type(error).__name__
        report["session_diagnostics"] = diagnostics

    def phase(label):
        state["phase"] = label
        report["phase"] = label
        persist()

    def watchdog():
        if not gui_done.wait(hard_seconds + 30):
            # The main receipt remains FAIL until all stages and cleanup finish.
            # Keep this independently bounded observation outside its writer.
            failure = {"status": "FAIL", "phase": state["phase"],
                       "error": "The actual GUI exceeded its hard native deadline.",
                       "owned_cleanup": "NOT_CONFIRMED"}
            try:
                (output / "watchdog-failure.json").write_text(
                    json.dumps(failure, ensure_ascii=True) + "\n", encoding="utf-8")
                print(json.dumps(failure), flush=True)
            finally:
                # The caller must use the existing owned-process gate.
                # Exit closes this process's native JobProcess handles.
                os._exit(124)

    def fail(error):
        if state["failure_cleanup"]:
            report["errors"].append(str(error)[:4096])
            return
        report["errors"].append(str(error)[:16384])
        report["status"] = "FAIL"
        state["failure_cleanup"] = True
        state["failure_deadline"] = time.monotonic() + 60
        phase("waiting-for-normal-failure-cleanup")
        window = state["panel"]
        try:
            if window and not window.IsBeingDeleted():
                chooser = native.chooser(window.GetHandle(), translate(specification["chooser"]))
                if chooser:
                    native.require_foreground(chooser)
                    simulator.Char(wx.WXK_ESCAPE)
                wx.CallAfter(window.Close)
        except Exception as cleanup_error:
            report["errors"].append("Normal close request: " + str(cleanup_error)[:2048])

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            fail(traceback.format_exc())
            return True

    gui = ProbeApp(False)
    checked("actual wxMSW native controls", wx.Platform == "__WXMSW__")
    report["wx"] = wx.version()
    simulator = wx.UIActionSimulator()
    library = LibraryApp(output / "Бібліотека — native GUI")
    workspace = library.create_workspace("Local model panel source preservation")
    topic = library.create_topic(workspace, "Synthetic retained research")
    book = library.add_text(workspace, "Оригінал — Ω",
        "Synthetic retained source. Український оригінал — unchanged.",
        authors=("Synthetic qualifier",), language="uk")
    source_path = library.assets.resolve(book["asset"])
    original = source_path.read_bytes()
    source_digest = sha256(original).hexdigest()
    frame = DesktopFrame(library, ui_language=arguments.language)
    frame._open_workspace(workspace, topic)
    frame.SetSize((1180, 1020))
    gui.SetTopWindow(frame)
    gui.SetExitOnFrameDelete(False)
    frame.Show()
    frame.Raise()
    translate = dialog_translator(frame, labels)
    store = ProfileStore(library.root / "api-connections.json")
    untouched = (store.save(ProviderProfile("untouched-native-gui",
        "Existing synthetic connection", "openai-compatible",
        "http://127.0.0.1:1/v1", "synthetic-no-request", ("llm",), local=True)),)
    ledger = BudgetLedger(library.root / "api-operations.sqlite")
    checked("no task is approved before opening the panel",
            read_ledger(ledger.path) == {"approval": 0, "operation": 0})
    report["source_sha256"] = source_digest

    def children(window):
        pending, result = [window], []
        while pending:
            current = pending.pop()
            result.append(current)
            pending.extend(current.GetChildren())
        return result

    def control(name, kind):
        matches = [item for item in children(state["panel"])
                   if isinstance(item, kind) and item.GetName() == accessible_caption(translate(name))]
        if len(matches) != 1:
            raise AssertionError("Expected one real named control: " + name)
        return matches[0]

    def panel_alive():
        window = state["panel"]
        return window is not None and bool(window) and not window.IsBeingDeleted()

    def panel_closed():
        return not panel_alive() and state["returned"]

    def button(name):
        return control(specification[name], wx.Button)

    def selected_root():
        row = selected_companion(mode)
        return (row is not None and Path(row["root"]).resolve() == companion
                and row["manifest_sha256"] == arguments.manifest_sha256
                and control(specification["folder"], wx.TextCtrl).GetValue() == str(companion))

    def idle():
        return (not frame.working
                and (mode != "planner" or not state["panel"].session.busy))

    def focus_native(target, window):
        native.require_foreground(window)
        if hasattr(target, "SetFocus"):
            if not target.IsEnabled() or not target.IsShown():
                raise AssertionError("The intended native control is not available.")
            target.SetFocus()
            return target.GetHandle()
        native.user.SetFocus(target)
        return target

    def key(code, window, modifiers=wx.MOD_NONE):
        native.require_foreground(window)
        if not simulator.Char(code, modifiers):
            raise RuntimeError("Windows refused the exact native keyboard event.")
        report["keys"].append({"key": code, "modifiers": modifiers, "window": window})

    def wait(predicate, label, timeout=15):
        yield predicate, label, timeout

    def activate(name):
        target = button(name)
        window = state["panel"].GetHandle()
        expected = focus_native(target, window)
        yield from wait(lambda: native.focus() == expected, "native focus: " + name)
        key(wx.WXK_SPACE, window)
        yield from wait(lambda: True, "native action dispatched: " + name)

    def open_panel():
        state["panel"], state["returned"] = None, False
        if mode == "planner":
            state["panel"] = panel_module.show_local_planner(frame)
            state["returned"] = True
        else:
            def show():
                try:
                    panel_module.show_translation(frame,
                        initial_text="Synthetic text remains unapproved. Український текст.",
                        title="No approved research task")
                except BaseException:
                    fail(traceback.format_exc())
                finally:
                    state["returned"] = True
            wx.CallAfter(show)

    def find_panel():
        if state["panel"] is None:
            matches = [window for window in wx.GetTopLevelWindows()
                       if isinstance(window, wx.Dialog) and window.GetParent() is frame
                       and window.GetTitle() == translate(specification["title"])]
            if len(matches) > 1:
                raise AssertionError("The real action opened more than one model panel.")
            if matches:
                state["panel"] = matches[0]
        if not panel_alive():
            return False
        return (native.user.GetForegroundWindow() == state["panel"].GetHandle()
                and (mode != "translation" or state["panel"].IsModal()))

    def choose_package():
        yield from activate("choose")
        found = {}
        def chooser_present():
            window = native.chooser(state["panel"].GetHandle(), translate(specification["chooser"]))
            if window:
                found["window"] = window
                return True
            return False
        yield from wait(chooser_present, "real native folder chooser")
        chooser = found["window"]
        key(ord("D"), chooser, wx.MOD_ALT)
        yield from wait(lambda: native.address(chooser) is not None, "native folder address edit")
        address = native.address(chooser)
        if not wx.TheClipboard.Open():
            raise RuntimeError("The native clipboard could not accept the synthetic package path.")
        try:
            if not wx.TheClipboard.SetData(wx.TextDataObject(str(companion))):
                raise RuntimeError("The native Unicode package path was not placed on the clipboard.")
        finally:
            wx.TheClipboard.Close()
        key(ord("A"), chooser, wx.MOD_CONTROL)
        key(ord("V"), chooser, wx.MOD_CONTROL)
        yield from wait(lambda: native.text(address) == str(companion),
                        "exact Unicode path in the real native folder address")
        key(wx.WXK_RETURN, chooser)
        yield from wait(lambda: (native.user.GetForegroundWindow() == chooser
                                and native.focus() != address),
                        "native folder navigation completed before confirmation")
        confirmation = native.confirmation(chooser)
        focus_native(confirmation, chooser)
        yield from wait(lambda: native.focus() == confirmation, "native folder confirmation focus")
        key(wx.WXK_SPACE, chooser)
        yield from wait(lambda: (native.user.GetForegroundWindow() == state["panel"].GetHandle()
                                and idle() and selected_root()),
                        "real verified package selection returned to the model panel", timeout=180)
        checked("the real folder chooser selected only the intended qualified package", selected_root())
        checked("selection did not start a model or approve a request",
                not listeners(specification["port"]) and store.profiles() == untouched
                and read_ledger(ledger.path) == {"approval": 0, "operation": 0})

    def current_session():
        candidates = session_paths() - initial_sessions - set(owned_sessions)
        if len(candidates) > 1:
            raise AssertionError("More than one new model session appeared for one native action.")
        return next(iter(candidates), None)

    def hold_family(child, controller, *, stage):
        require_direct_family(native.parents(), child, controller, os.getpid())
        model_executable = (companion / "runtime/python.exe" if mode == "translation"
                            else companion / "server/llama-server.exe")
        handles = []
        try:
            handles.append(native.hold_process(controller, companion / "runtime/python.exe"))
            handles.append(native.hold_process(child, model_executable))
            require_direct_family(native.parents(), child, controller, os.getpid())
        except BaseException:
            for handle in handles:
                native.kernel.CloseHandle(handle)
            raise
        retained_handles.extend(handles)
        report["families"].append({"stage": stage, "controller_pid": controller,
            "model_pid": child, "model_executable": str(model_executable)})
        return handles

    def record_ready():
        session = current_session()
        if session is None:
            return False
        row = available_record(session / "ready.json")
        if row is None:
            return False
        pid = require_ready(row, mode, arguments.manifest_sha256)
        if listeners(specification["port"]) != {("127.0.0.1", pid)}:
            raise AssertionError("The actual ready model does not own its exact native socket.")
        state["ready_session"], state["ready"] = session, row
        return idle() and button("stop").IsEnabled()

    def active_start():
        if not frame.working:
            return False
        session = current_session()
        if session is None:
            return False
        if available_record(session / "ready.json") is not None:
            raise AssertionError("The second startup settled before its actual in-flight close could be observed.")
        if mode == "translation":
            identity = available_record(session / "worker-identity.json")
            if identity is None:
                return False
            if (identity.get("manifest_sha256") != arguments.manifest_sha256
                    or Path(identity.get("python", "")).resolve() != companion / "runtime/python.exe"
                    or identity.get("device") != "cpu" or identity.get("compute_type") != "int8"
                    or type(identity.get("pid")) is not int or identity["pid"] <= 0):
                raise AssertionError("The in-flight translation worker identity is not the admitted CPU runtime.")
            child = identity["pid"]
        else:
            owners = listeners(specification["port"])
            if not owners:
                return False
            if len(owners) != 1 or next(iter(owners))[0] != "127.0.0.1":
                raise AssertionError("The in-flight planner socket is not the original loopback server.")
            child = next(iter(owners))[1]
            owner = state["panel"].session.owner
            if owner is None or owner.process is None or owner.ready is not None:
                raise AssertionError("The planner's real owner is not still starting.")
        parent_ids = native.parents()
        controller = parent_ids.get(child)
        handles = hold_family(child, controller, stage="close-during-actual-start")
        state.update(cancel_session=session, cancel_pid=child, cancel_handles=handles)
        return True

    def sequence():
        yield from wait(lambda: native.user.GetForegroundWindow() == frame.GetHandle(),
                        "actual desktop foreground")
        open_panel()
        yield from wait(find_panel, "actual localized model panel")
        folder = control(specification["folder"], wx.TextCtrl)
        status = control(specification["status"], wx.TextCtrl)
        checked("actual named read-only model folder and status",
                not folder.IsEditable() and not status.IsEditable())
        checked("localized model panel uses the real desktop and scope",
                frame.library is library and frame.active == (workspace, topic))
        yield from choose_package()
        yield from activate("start")
        yield from wait(record_ready, "real native model READY through the production GUI worker",
                        timeout=specification["startup"] + 90)
        session, row = state["ready_session"], state["ready"]
        child = require_ready(row, mode, arguments.manifest_sha256)
        controller = native.parents().get(child)
        normal_handles = hold_family(child, controller, stage="ready")
        owned_sessions.append(session)
        profile = require_profile(store.profiles(), untouched, mode, arguments.manifest_sha256)
        report["profile"] = asdict(profile)
        report["ready"] = row
        checked("the GUI created the exact local profile without changing another account", True)
        checked("the native panel reports success only after its real readiness and profile gates",
                status.GetValue() == translate(specification["ready_text"], origin=specification["origin"]))
        checked("model startup left research source and task approval unchanged",
                source_path.read_bytes() == original
                and read_ledger(ledger.path) == {"approval": 0, "operation": 0})
        if mode == "translation":
            provider = control("Translation &connection; Google Basic, Advanced or local", wx.Choice)
            checked("the real translation account choice selects the new local profile",
                    provider.GetSelection() != wx.NOT_FOUND
                    and provider.GetStringSelection() == profile.name + " — " + profile.provider)
        else:
            checked("assistant review becomes available without approving an assistant task",
                    state["panel"].buttons["assistant"].IsEnabled()
                    and state["panel"].session.owner.running())
        yield from activate("stop")
        yield from wait(lambda: (idle() and button("start").IsEnabled()
                                and not button("stop").IsEnabled()
                                and all(native.exited(handle) for handle in normal_handles)),
                        "normal GUI Stop settles the exact owned native family", timeout=60)
        require_stopped(plain_record(session / "stopped.json"), child)
        checked("normal stop leaves no model listener", not listeners(specification["port"]))
        checked("the native status confirms the completed owned stop",
                status.GetValue() == translate(specification["stopped_text"]))
        yield from activate("close")
        yield from wait(panel_closed, "normal model panel close")
        checked("normal close leaves the real desktop usable", not frame.working and not frame._closing)
        yield from wait(lambda: native.user.GetForegroundWindow() == frame.GetHandle(),
                        "desktop regains native foreground after model close")
        open_panel()
        yield from wait(find_panel, "reopened native model panel")
        checked("reopening remembers the qualified package without restarting it",
                selected_root() and not listeners(specification["port"])
                and button("start").IsEnabled() and not button("stop").IsEnabled())
        yield from activate("start")
        yield from wait(active_start, "second start is actually in the owned native runtime",
                        timeout=specification["startup"] + 90)
        checked("close is requested while the real desktop worker and native child are active",
                frame.working and all(not native.exited(handle) for handle in state["cancel_handles"]))
        # This is the normal window-close event, not EndModal, Destroy or a
        # controller stop call. The production dialog must wait for settlement.
        state["panel"].Close()
        checked("native close does not destroy the model panel before worker settlement", panel_alive())
        yield from wait(lambda: (panel_closed() and not frame.working
                                and all(native.exited(handle) for handle in state["cancel_handles"])),
                        "close during startup settles and closes only the owned family", timeout=60)
        owned_sessions.append(state["cancel_session"])
        checked("cancelled startup leaves no model listener", not listeners(specification["port"]))
        checked("cancelled startup neither duplicates the profile nor approves a task",
                require_profile(store.profiles(), untouched, mode, arguments.manifest_sha256) == profile
                and read_ledger(ledger.path) == {"approval": 0, "operation": 0})
        checked("all original research bytes remain exact", source_path.read_bytes() == original)
        checked("the desktop scope survived both model-panel lifecycles",
                frame.library is library and frame.active == (workspace, topic) and not frame._closing)
        state["complete"] = True
        gui.ExitMainLoop()

    pending = {"wait": None, "deadline": None}
    script = iter(sequence())

    def tick():
        try:
            if time.monotonic() >= global_deadline:
                raise TimeoutError("The native model GUI exceeded its aggregate deadline.")
            if state["failure_cleanup"]:
                if (not frame.working and panel_closed()
                        and all(native.exited(handle) for handle in retained_handles)):
                    gui.ExitMainLoop()
                    return
                if time.monotonic() >= state["failure_deadline"]:
                    report["owned_cleanup"] = "NOT_CONFIRMED"
                    persist()
                    # Keep the failed process and its owning Job handles alive
                    # until the independent hard watchdog closes this boundary.
                    return
            else:
                waiting = pending["wait"]
                if waiting is not None:
                    if waiting[0]():
                        pending["wait"] = None
                    elif time.monotonic() >= pending["deadline"]:
                        raise TimeoutError("Timed out: " + waiting[1])
                if pending["wait"] is None:
                    try:
                        request = next(script)
                    except StopIteration:
                        gui.ExitMainLoop()
                        return
                    pending["wait"], pending["deadline"] = request, time.monotonic() + request[2]
                    phase(request[1])
        except BaseException:
            fail(traceback.format_exc())
        timers.append(wx.CallLater(25, tick))

    threading.Thread(target=watchdog, daemon=True, name="native-model-gui-watchdog").start()
    try:
        with application_lease(prefix=Path(sys.prefix)):
            wx.CallAfter(tick)
            gui.MainLoop()
            checked("no owned native process survives either dialog",
                    all(native.exited(handle) for handle in retained_handles)
                    and not listeners(specification["port"]) and not frame.working)
            if not state["complete"] or report["errors"]:
                raise AssertionError("The complete real GUI sequence did not succeed.")
            frame.Close()
            gui.ProcessPendingEvents()
            checked("the actual desktop accepts its normal close after worker settlement", frame._closing)
            report["after"] = verify_companion(runtime, mode, companion, arguments.manifest_sha256)
            checked("complete model and host inventories are unchanged after the real GUI",
                    report["after"] == report["before"])
            report["installed_after"] = installed_identity(
                arguments.checkout, arguments.source_commit, arguments.source_tree)
            checked("all installed product Python bytes remain the exact candidate",
                    report["installed_after"] == report["installed_identity"])
            report["owned_cleanup"] = "PASS"
    finally:
        capture_diagnostics()
        for timer in timers:
            timer.Stop()
        # Never destroy a busy dialog, clear its worker flags, adopt a server,
        # scan by process name or kill a PID to manufacture successful cleanup.
        live = [handle for handle in retained_handles if not native.exited(handle)]
        if live or frame.working or (panel_alive() and not state["complete"]):
            report["owned_cleanup"] = "NOT_CONFIRMED"
            persist()
            # Keep the watchdog active; the failure is not a GUI PASS.
        else:
            if bool(frame) and not frame.IsBeingDeleted() and not frame._closing:
                frame.Close()
                gui.ProcessPendingEvents()
            for handle in retained_handles:
                native.kernel.CloseHandle(handle)
            selected = selected_companion(mode)
            if selected is not None:
                if (Path(selected["root"]).resolve() != companion
                        or selected["manifest_sha256"] != arguments.manifest_sha256):
                    raise AssertionError("Qualification cleanup refused a different remembered selection.")
                forget_companion(mode)
            checked("selection cleanup leaves both kinds unselected",
                    all(selected_companion(kind) is None for kind in ("translation", "planner")))
            checked("ordinary desktop preferences are unchanged",
                    (settings_path.read_bytes() if settings_path.exists() else None) == settings_before)
            report["session_paths"] = [str(path) for path in owned_sessions]
            gui_done.set()
    # Retain native runtime DLL directory handles through every owned child.
    del native_runtime_handle


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=tuple(MODES), required=True)
    parser.add_argument("--language", choices=("en", "uk"), required=True)
    parser.add_argument("--companion", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--source-tree", required=True)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args(argv)
    for value, length in ((arguments.manifest_sha256, 64), (arguments.source_commit, 40),
                          (arguments.source_tree, 40)):
        if re.fullmatch("[0-9a-f]{" + str(length) + "}", value) is None:
            parser.error("Use the complete exact lowercase source and manifest hashes.")
    arguments.checkout = arguments.checkout.resolve(strict=True)
    arguments.output = arguments.output.absolute()
    arguments.output.mkdir(parents=False, exist_ok=False)
    report = {"status": "FAIL", "mode": arguments.mode, "language": arguments.language,
              "source_commit": arguments.source_commit, "source_tree": arguments.source_tree,
              "manifest_sha256": arguments.manifest_sha256, "checks": [], "errors": [],
              "keys": [], "families": [], "phase": "preflight",
              "nvda": "NOT_RUN", "physical_audio": "NOT_RUN",
              "task_inference": "NOT_RUN", "owner_qualification": "REQUIRED_SEPARATELY",
              "download_installation": "NOT_RUN", "professional_linguistic_acceptance":
              "FAIL" if arguments.mode == "translation" else "NOT_ATTESTED"}
    report_path = arguments.output / "qualification.json"
    writing = threading.RLock()

    def persist():
        with writing:
            raw = json.dumps(report, ensure_ascii=True, indent=2, default=str) + "\n"
            if len(raw.encode("utf-8")) > 512 * 1024:
                raise RuntimeError("The native GUI report exceeded its bound.")
            report_path.write_text(raw, encoding="utf-8")

    persist()
    try:
        run_probe(arguments, report, persist)
        report["status"] = "PASS"
        report["phase"] = "complete"
    except BaseException:
        report["errors"].append(traceback.format_exc()[:32768])
        report["status"] = "FAIL"
    finally:
        persist()
    print(json.dumps(report, ensure_ascii=True, default=str), flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
