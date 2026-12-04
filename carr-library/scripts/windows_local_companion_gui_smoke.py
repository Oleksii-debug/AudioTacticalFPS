"""Actual installed Windows model-panel selection, ownership and close acceptance.

Run with the full standalone-f317 installation's .venv/Scripts/python.exe
-I -B -X utf8. This does not replace admission, profile stores, workers,
native dialogs or model services. A package must already be admitted by the
running application's production QUALIFIED_MANIFESTS.

The existing owner qualifiers prove inference and native model loading.
This probe adds the real EN/UK user flow and preserves their qualification
limits. The planner flow explicitly approves only the synthetic translation
fixtures through the actual native controls. It does not claim independent
linguistic quality or NVDA/physical audio. Inputs and diagnostics stay private.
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


# These bounded observers preserve the actually observed native TaskDialog body/buttons.
# No handler, provider, endpoint or native input is replaced.
MAX_DESCENDANTS = 128
MAX_UNITS = 32768

def taskdialog_button_pair(rows, handle, expected_pid):
    """Accept the actual observed zero-ID native Yes/No shape, never positions."""
    buttons = [row for row in rows
               if row.get("class_name") == "Button" and row.get("pid") == expected_pid
               and row.get("root") == handle and row.get("visible") is True
               and row.get("enabled") is True]
    if len(buttons) != 2 or any(row.get("control_id") != 0 for row in buttons):
        return None
    yes = [row for row in buttons if row.get("title") in ("&Yes", "Yes")]
    no = [row for row in buttons if row.get("title") in ("&No", "No")]
    if (len(yes) != 1 or len(no) != 1 or yes[0]["hwnd"] == no[0]["hwnd"]
            or type(yes[0].get("style")) is not int or type(no[0].get("style")) is not int
            or yes[0]["style"] & 0xF != 0 or no[0]["style"] & 0xF != 1):
        return None  # The native No must remain BS_DEFPUSHBUTTON.
    return yes[0]["hwnd"], no[0]["hwnd"]


def native_taskdialog_buttons(native, handle):
    """Read bounded same-process descendants; no focus or input is changed."""
    c, w, user = native.c, native.w, native.user
    callback_type = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    user.EnumChildWindows.argtypes, user.EnumChildWindows.restype = [w.HWND, callback_type, w.LPARAM], w.BOOL
    user.GetDlgCtrlID.argtypes, user.GetDlgCtrlID.restype = [w.HWND], c.c_int
    user.GetWindowLongPtrW.argtypes, user.GetWindowLongPtrW.restype = [w.HWND, c.c_int], c.c_ssize_t
    rows, errors, seen = [], [], set()

    @callback_type
    def observe(window, _):
        try:
            window = int(window)
            if window in seen or len(seen) >= 128:
                errors.append("ambiguous_or_excess_descendants")
                return False
            seen.add(window)
            pid = native.process_id(window)
            if pid != os.getpid():
                errors.append("foreign_descendant")
                return False  # Do not read another process's title or controls.
            kind = native.text(window, class_name=True)
            if kind == "Button":
                rows.append({"hwnd": window, "pid": pid, "class_name": kind,
                    "title": native.text(window), "control_id": int(user.GetDlgCtrlID(window)),
                    "root": int(user.GetAncestor(window, 2) or 0),
                    "visible": bool(user.IsWindowVisible(window)),
                    "enabled": bool(user.IsWindowEnabled(window)),
                    "style": int(user.GetWindowLongPtrW(window, -16))})
            return True
        except BaseException as error:
            errors.append(type(error).__name__)
            return False

    user.EnumChildWindows(handle, observe, 0)
    if errors:
        return None
    return taskdialog_button_pair(rows, handle, os.getpid())


def native_consent_buttons(native, handle):
    """Readiness only: invisible or incomplete native choices remain unready."""
    if (not handle or native.process_id(handle) != os.getpid()
            or not native.user.IsWindowVisible(handle)
            or not native.user.IsWindowEnabled(handle)):
        return None
    buttons = tuple(native.user.GetDlgItem(handle, identifier) for identifier in (6, 7))
    if not any(buttons):
        # Actual Windows2022 wx TaskDialog keeps both nested Button IDs at zero.
        # The separate production-consent probe observed this in EN and UK,
        # including the real default No, False return and owned-window cleanup.
        return native_taskdialog_buttons(native, handle)
    for button in buttons:
        if (not button or native.process_id(button) != os.getpid()
                or native.text(button, class_name=True).casefold() != "button"
                or not native.user.IsWindowVisible(button)
                or not native.user.IsWindowEnabled(button)
                or native.user.GetAncestor(button, 2) != handle):
            return None
    return buttons


def uia_scope(rows, root, pid):
    if type(rows) is not list or not 1 <= len(rows) <= MAX_DESCENDANTS:
        raise ValueError("The owned UIA subtree is empty or exceeds its bound.")
    total = 0
    texts = []
    for index, row in enumerate(rows):
        if (type(row) is not dict or row.get("pid") != pid
                or type(row.get("hwnd")) is not int or type(row.get("role")) is not int
                or type(row.get("name")) is not str):
            raise ValueError("A UIA row escaped its fixed native process or shape.")
        if index == 0 and row["hwnd"] != root:
            raise ValueError("The UIA root is not the exact owned approval HWND.")
        units = len(row["name"].encode("utf-16-le", errors="surrogatepass")) // 2
        total += units
        if units > 16384 or total > MAX_UNITS:
            raise ValueError("Actual native provider text exceeded its observation bound.")
        if row["role"] == 50020:  # Actual UIA Text; never substitute the window title.
            texts.append(row["name"])
    return "\n".join(texts)


def observe_uia(native, handle, pid, result, done):
    """Read only this exact subtree; no COM object crosses the MTA boundary.

    https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-threading
    """
    import comtypes
    import comtypes.client
    automation = walker = root = element = child = None
    stack, children = [], []
    initialized = False
    try:
        comtypes.CoInitializeEx(0)  # COINIT_MULTITHREADED; not the wx window thread.
        initialized = True
        library = comtypes.client.GetModule("UIAutomationCore.dll")
        automation = comtypes.client.CreateObject(
            comtypes.GUID("{ff48dba4-60ef-4201-aa87-54103eef594e}"), interface=library.IUIAutomation)
        root = automation.ElementFromHandle(handle)
        walker = automation.RawViewWalker
        stack = [(root, 0)]
        rows, seen = [], set()
        deadline = time.monotonic() + 10
        while stack:
            if time.monotonic() >= deadline:
                raise TimeoutError("Owned UIA observation exceeded ten seconds.")
            element, depth = stack.pop()
            identity = tuple(element.GetRuntimeId())
            if identity in seen or len(seen) >= MAX_DESCENDANTS or depth > 8:
                raise ValueError("Owned UIA subtree is repeated or exceeds its bounds.")
            seen.add(identity)
            observed_pid = int(element.CurrentProcessId)
            if observed_pid != pid:
                raise ValueError("Do not read provider text from a foreign process.")
            hwnd = int(element.CurrentNativeWindowHandle or 0)
            if hwnd and (native.process_id(hwnd) != pid
                         or int(native.user.GetAncestor(hwnd, 2) or 0) != handle):
                raise ValueError("A provider HWND escaped the owned approval root.")
            row = {"pid": observed_pid, "hwnd": hwnd, "role": int(element.CurrentControlType),
                   "name": str(element.CurrentName), "class_name": str(element.CurrentClassName),
                   "enabled": bool(element.CurrentIsEnabled), "offscreen": bool(element.CurrentIsOffscreen),
                   "has_focus": bool(element.CurrentHasKeyboardFocus), "depth": depth}
            rows.append(row)
            uia_scope(rows, handle, pid)
            children = []
            child = walker.GetFirstChildElement(element)
            while child:
                if len(children) + len(seen) > MAX_DESCENDANTS:
                    raise ValueError("Owned UIA sibling list exceeded its bound.")
                children.append(child)
                child = walker.GetNextSiblingElement(child)
            stack.extend((item, depth + 1) for item in reversed(children))
        result.update(status="OBSERVED", rows=rows, text=uia_scope(rows, handle, pid),
                      thread=threading.get_ident(), window_thread=False)
    except BaseException:
        result.update(status="ERROR", error=traceback.format_exc()[-8192:])
    finally:
        stack.clear()
        children.clear()
        automation = walker = root = element = child = None
        if initialized:
            comtypes.CoUninitialize()
        done.set()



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
        "translation": "Translate with this model...",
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


def record_panel_observation(report, label, readers):
    """Bounded read-only synthetic panel state; never an input or verdict."""
    rows = report.setdefault("panel_observations", [])
    if len(rows) >= 10:
        return
    row = {"label": str(label)[:160]}
    errors = {}
    for name, read in readers.items():
        try:
            value = read()
            if type(value) is str:
                value = value[:4096]
            elif type(value) not in (type(None), bool, int):
                raise TypeError("Unexpected diagnostic value type.")
            row[name] = value
        except Exception as error:
            row[name] = None
            errors[name] = type(error).__name__
    if errors:
        row["observation_errors"] = errors
    rows.append(row)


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



def require_qwen_translation_profile(profiles, untouched, planner):
    """Admit exactly one inert translation profile while retaining its owner profile."""
    previous = {profile.id: asdict(profile) for profile in (*untouched, planner)}
    current = {profile.id: asdict(profile) for profile in profiles}
    if (len(current) != len(profiles)
            or any(current.get(key) != value for key, value in previous.items())):
        raise AssertionError("Translation handoff changed a pre-existing or planner connection.")
    added = [profile for profile in profiles if profile.id not in previous]
    if len(added) != 1:
        raise AssertionError("The explicit handoff must create exactly one translation connection.")
    profile, = added
    if (profile.provider != "qwen-local-translation" or profile.local is not True
            or profile.endpoint != "http://127.0.0.1:18089"
            or profile.model != MODES["planner"]["model"]
            or profile.capabilities != ("translation",) or profile.credential_ref is not None):
        raise AssertionError("Translation handoff selected another provider, model or authority.")
    return profile


def require_qwen_translation_result(job, operations, profile, source, first, last, displayed):
    """Bind one actual accepted model response to its exact saved input and ledger."""
    checksum = sha256(source.encode("utf-8")).hexdigest()
    if (type(job) is not dict or job.get("status") != "complete"
            or job.get("schema") != "carr-translation-job/5"
            or job.get("source_text") != source or job.get("source_sha256") != checksum
            or (job.get("source_language"), job.get("target_language")) != (first, last)
            or (first, last) not in (("en", "uk"), ("uk", "en"))
            or job.get("profile") != json.loads(json.dumps(asdict(profile)))
            or job.get("pending") is not None or job.get("allocations") != [0]
            or type(job.get("receipts")) is not list or len(job["receipts"]) != 1):
        raise AssertionError("The GUI did not complete the exact one-call local translation.")
    approval = job.get("approval", {})
    if (approval.get("job_id") != job["id"] or approval.get("max_calls") != 1
            or approval.get("budget_micros") != 0 or approval.get("currency") != "USD"
            or approval.get("mode") != "LOCAL_ONLY" or approval.get("allow_loopback") is not True
            or approval.get("profile_fingerprint") != profile.fingerprint):
        raise AssertionError("The saved translation does not have the exact native approval.")
    receipt, = job["receipts"]
    result = receipt.get("text")
    if (type(result) is not str or not result.strip() or result == source
            or displayed != result or receipt.get("index") != 0
            or receipt.get("source_sha256") != checksum
            or receipt.get("translation_sha256") != sha256(result.encode("utf-8")).hexdigest()
            or receipt.get("operation_id") != job["id"] + "_0"
            or any(not isinstance(receipt.get(key), str)
                   or re.fullmatch("[0-9a-f]{64}", receipt[key]) is None
                   for key in ("request_hash", "response_sha256"))):
        raise AssertionError("The native accepted result differs from its immutable model receipt.")
    if (approval.get("request_hashes") != [receipt["request_hash"]]
            or operations != [{
                "id": receipt["operation_id"], "job": job["id"], "state": "complete",
                "request_hash": receipt["request_hash"], "estimate_micros": 0,
                "output_sha256": receipt["response_sha256"]}]):
        raise AssertionError("The exact model request did not settle once in the real ledger.")
    return {"status": "PASS", "source": first, "target": last, "job_id": job["id"],
            "operation_count": 1, "source_sha256": checksum,
            "result_sha256": receipt["translation_sha256"],
            "request_sha256": receipt["request_hash"],
            "response_sha256": receipt["response_sha256"]}


def require_qwen_translation_export(folder, job):
    """Read the actual structured derivative; never reconstruct or repair its output."""
    from carr_library.audio.jobs import regular_file
    from carr_library.reader.narration_text import NarrationDraft
    names = {"translation.narration.json", "translated.txt", "original.txt",
             "bilingual.txt", "translation-provenance.json",
             "structured-translation.json", "structured-bilingual.html"}
    if {path.name for path in folder.iterdir()} != names:
        raise AssertionError("The real export has a missing or unexpected member.")
    raw = {}
    for name in names:
        path = folder / name
        if regular_file(path).st_size > 1024 * 1024:
            raise AssertionError("The synthetic translation export exceeded its byte allowance.")
        raw[name] = path.read_bytes()
    report = json.loads(raw["translation-provenance.json"].decode("utf-8"))
    result = job["receipts"][0]["text"]
    draft = NarrationDraft.from_dict(json.loads(raw["translation.narration.json"].decode("utf-8")),
        source_text=job["source_text"], source_id="translation-source:" + job["source_sha256"])
    if draft.text != result:
        raise AssertionError("The exported narration draft differs from the accepted translation.")
    structured = json.loads(raw["structured-translation.json"].decode("utf-8"))
    documents = structured.get("documents")
    if (structured.get("schema") != "carr-structured-translation-export/1"
            or structured.get("source_is_immutable") is not True
            or structured.get("quotation_authority") is not False
            or type(documents) is not list or len(documents) != 1
            or documents[0] != {**job["structure"]["documents"][0],
                "sections": [{**job["structure"]["documents"][0]["sections"][0], "translated": result}]}):
        raise AssertionError("The structured export differs from its original section or accepted derivative.")
    import html
    rendered = raw["structured-bilingual.html"].decode("utf-8")
    if ("<p>" + html.escape(result) + "</p>" not in rendered
            or "<pre>" + html.escape(job["source_text"]) + "</pre>" not in rendered):
        raise AssertionError("The HTML derivative omitted its accepted translation or original.")
    expected_files = {name: sha256(value).hexdigest() for name, value in raw.items()
                      if name != "translation-provenance.json"}
    if (report.get("schema") != "carr-translation-export/4"
            or report.get("job_id") != job["id"] or report.get("files") != expected_files
            or report.get("source_sha256") != job["source_sha256"]
            or report.get("source_language") != job["source_language"]
            or report.get("target_language") != job["target_language"]
            or report.get("provider") != "qwen-local-translation"
            or report.get("endpoint") != job["profile"]["endpoint"]
            or report.get("model") != job["profile"]["model"]
            or report.get("source_is_immutable") is not True
            or report.get("quotation_authority") is not False
            or report.get("automated_translation_quality") != "not independently qualified"
            or report.get("local_runtime_identity") != "not attested by the local API"
            or raw["original.txt"].decode("utf-8") != job["source_text"]
            or raw["translated.txt"].decode("utf-8") != result
            or raw["bilingual.txt"].decode("utf-8") !=
               "MACHINE TRANSLATION DERIVATIVE; NOT SOURCE QUOTATION AUTHORITY\n\n"
               + "ORIGINAL\n" + job["source_text"] + "\nTRANSLATION\n" + result):
        raise AssertionError("The real exported derivative changed source, result or provenance.")
    return {"export_count": 1, "export_sha256": sha256(raw["translation-provenance.json"]).hexdigest(),
            "export_files": {name: sha256(value).hexdigest()
            for name, value in raw.items()}, "export_bytes": sum(map(len, raw.values()))}


def ledger_snapshot(path):
    """Observe all completed approvals and operations without opening a writer."""
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        return {table: connection.execute("SELECT * FROM " + table + " ORDER BY id").fetchall()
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
            (self.user, "IsWindow", [w.HWND], w.BOOL),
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
                if not self.user.IsWindowVisible(window) or not self.user.IsWindowEnabled(window):
                    return None  # The exact owned dialog must be ready before native keyboard input.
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

    def directory_ready(self, chooser, address, expected_path):
        """Observe the exact owned path after its address edit becomes hidden.

        Windows can retain focus on that hidden edit when the same directory is
        chosen again. Native confirmation and the caller's selected-path and
        package/export verification still follow.
        """
        if self.process_id(chooser) != os.getpid() or self.process_id(address) != os.getpid():
            return False  # Do not inspect another process's text.
        return bool(
            self.user.GetForegroundWindow() == chooser
            and self.user.IsWindowVisible(chooser) and self.user.IsWindowEnabled(chooser)
            and self.text(chooser, class_name=True) == "#32770"
            and self.user.GetAncestor(address, 2) == chooser
            and self.text(address, class_name=True) == "Edit"
            and self.text(address) == str(expected_path)
            and not self.user.IsWindowVisible(address)
        )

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
    if arguments.mode == "planner":
        import comtypes  # Initialize GUI COM before the cached module is used on the read-only MTA.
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
    owned_sessions, retained_handles, timers, approval_threads = [], [], [], []
    gui_done = threading.Event()
    state = {"panel": None, "translation": None, "returned": False, "phase": "creating-desktop",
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

    def failure_close_step():
        # A live observer must settle before its owned native provider is closed.
        if any(thread.is_alive() for thread in approval_threads):
            return
        prompt = state.get("failure_prompt")
        if prompt:
            if native.user.IsWindow(prompt):
                return
            state["failure_prompt"] = None
        translation = state.get("translation")
        window = state["panel"]
        if translation and not translation.IsBeingDeleted():
            foreground = native.user.GetForegroundWindow()
            if foreground != translation.GetHandle():
                from carr_library.ui.translation_labels import UK as translation_uk
                prompt_t = dialog_translator(frame, translation_uk)
                approvals = {prompt_t(label) for label in (
                    "Approve supported-language discovery", "Approve exact text transfer")}
                folder = prompt_t("Choose a parent folder outside the library for a NEW translation export")
                if native.process_id(foreground) != os.getpid():
                    raise AssertionError("Failure cleanup refused a foreign native prompt.")
                title = native.text(foreground)
                if title not in approvals | {folder}:
                    raise AssertionError("Failure cleanup refused an unrelated native prompt.")
                chooser = native.chooser(translation.GetHandle(), title)
                if not chooser:
                    return
                native.require_foreground(chooser)
                if title in approvals:
                    pair = native_consent_buttons(native, chooser)
                    if pair is None:
                        return
                    no = pair[1]
                    focus_native(no, chooser)
                    if native.focus() != no:
                        return
                    key(wx.WXK_SPACE, chooser)  # Actual No; a YES_NO dialog need not accept Escape.
                else:
                    key(wx.WXK_ESCAPE, chooser)
                state["failure_prompt"] = chooser
                return
            if not state.get("failure_translation_close_requested"):
                state["failure_translation_close_requested"] = True
                wx.CallAfter(translation.Close)
            return  # Its actual modal return/destruction precedes the owner panel's Close.
        if window and not window.IsBeingDeleted():
            chooser = native.chooser(window.GetHandle(), translate(specification["chooser"]))
            if chooser:
                native.require_foreground(chooser)
                key(wx.WXK_ESCAPE, chooser)
                state["failure_prompt"] = chooser
                return
            if not state.get("failure_panel_close_requested"):
                state["failure_panel_close_requested"] = True
                wx.CallAfter(window.Close)

    def fail(error):
        if state["failure_cleanup"]:
            value = str(error)[:4096]
            if len(report["errors"]) < 8 and value not in report["errors"]:
                report["errors"].append(value)
            return
        report["errors"].append(str(error)[:16384])
        report["status"] = "FAIL"
        try:
            capture_panel_state("first-failure-before-normal-close")
        except Exception as observation_error:
            report["panel_observation_error"] = type(observation_error).__name__
        state["failure_cleanup"] = True
        state["failure_deadline"] = time.monotonic() + 60
        phase("waiting-for-normal-failure-cleanup")
        try:
            failure_close_step()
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

    def capture_panel_state(label):
        """Only this fixture's frame/panel/selection, before any cleanup mutates it."""
        window = state.get("panel")
        chosen = []
        def selection():
            if not chosen:
                chosen.append(selected_companion(mode))
            return chosen[0] or {}
        record_panel_observation(report, label, {
            "phase": lambda: state["phase"],
            "foreground_hwnd": lambda: int(native.user.GetForegroundWindow() or 0),
            "foreground_pid": lambda: native.process_id(native.user.GetForegroundWindow()),
            "focus_hwnd": lambda: int(native.focus() or 0),
            "frame_hwnd": lambda: int(frame.GetHandle()),
            "frame_active": lambda: frame.IsActive(),
            "frame_working": lambda: bool(frame.working),
            "frame_status": lambda: frame.status.GetValue(),
            "panel_hwnd": lambda: int(window.GetHandle()) if window else None,
            "panel_alive": panel_alive,
            "panel_active": lambda: window.IsActive() if window else None,
            "panel_busy": lambda: bool(window.session.busy) if mode == "planner" and window else None,
            "selected_root": lambda: selection().get("root"),
            "selected_manifest_sha256": lambda: selection().get("manifest_sha256"),
            "displayed_folder": lambda: control(specification["folder"], wx.TextCtrl).GetValue(),
            "panel_status": lambda: control(specification["status"], wx.TextCtrl).GetValue(),
            "selection_matches": selected_root,
        })
        try:
            persist()
        except Exception as error:
            # Retain the original functional failure even if its observation
            # cannot be written; no focus/action/payload/authority is changed.
            report["panel_observation_write_error"] = type(error).__name__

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
        selected_identity = companion.stat()
        capture_panel_state("before-native-package-chooser")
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
        yield from wait(lambda: native.directory_ready(chooser, address, companion),
                        "native folder navigation completed before confirmation")
        checked("the selected package directory identity is unchanged before native confirmation",
                os.path.samestat(selected_identity, companion.stat()))
        confirmation = native.confirmation(chooser)
        focus_native(confirmation, chooser)
        yield from wait(lambda: native.focus() == confirmation, "native folder confirmation focus")
        key(wx.WXK_SPACE, chooser)
        capture_panel_state("native-package-confirmation-sent")
        yield from wait(lambda: (native.user.GetForegroundWindow() == state["panel"].GetHandle()
                                and idle() and selected_root()),
                        "real verified package selection returned to the model panel", timeout=180)
        capture_panel_state("verified-selection-returned")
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


    def qwen_translation_handoff(planner, child, controller, normal_handles):
        """Operate the real modal translation workflow while the planner retains its owner."""
        from carr_library.assistant.translation_state import TranslationStore
        from carr_library.ui.translation_labels import UK as translation_uk
        translation_t = dialog_translator(frame, translation_uk)
        owner = state["panel"].session.owner
        expected_ledger = {"approval": 0, "operation": 0}
        result = {"status": "FAIL", "owned_pid": child, "controller_pid": controller,
                  "cases": [], "professional_linguistic_acceptance": "NOT_ATTESTED",
                  "translation_close_preserved_owner": False}
        report["qwen_translation"] = result

        def same_owner():
            return (state["panel"].session.owner is owner and owner.running()
                    and owner.ready["pid"] == child
                    and listeners(specification["port"]) == {("127.0.0.1", child)}
                    and all(not native.exited(handle) for handle in normal_handles))

        def translation_control(label, kind):
            matches = [item for item in children(state["translation"])
                       if isinstance(item, kind)
                       and item.GetName() == accessible_caption(translation_t(label))]
            if len(matches) != 1:
                raise AssertionError("Expected one real translation control: " + label)
            return matches[0]

        def translation_action(label):
            target = translation_control(label, wx.Button)
            window = state["translation"].GetHandle()
            expected = focus_native(target, window)
            yield from wait(lambda: native.focus() == expected, "translation button focus: " + label)
            key(wx.WXK_SPACE, window)
            yield from wait(lambda: True, "translation native button dispatched: " + label)

        def modal_present():
            matches = [window for window in wx.GetTopLevelWindows()
                       if isinstance(window, wx.Dialog) and window.GetParent() is frame
                       and window.GetTitle() == translation_t("Translation — selected text derivatives")
                       and window.IsModal()]
            if len(matches) > 1:
                raise AssertionError("The explicit planner handoff opened more than one translation workspace.")
            if not matches:
                return False
            state["translation"] = matches[0]
            return native.user.GetForegroundWindow() == matches[0].GetHandle()

        def native_message_text(window):
            pending, seen, text = [window], set(), []
            while pending:
                parent = pending.pop()
                child_window = native.user.GetWindow(parent, 5)  # GW_CHILD
                while child_window:
                    if child_window in seen or len(seen) >= 128:
                        raise AssertionError("The native approval dialog child tree is not bounded.")
                    seen.add(child_window)
                    if native.process_id(child_window) != os.getpid():
                        raise AssertionError("A native approval child belongs to another process.")
                    if native.text(child_window, class_name=True).casefold() == "static":
                        text.append(native.text(child_window))
                    pending.append(child_window)
                    child_window = native.user.GetWindow(child_window, 2)  # GW_HWNDNEXT
            value = "\n".join(text)
            if len(value) > 16384:
                raise AssertionError("The native approval text exceeded the synthetic bound.")
            return value

        def confirm(title, expected, accepted):
            observed = {}
            deadline = min(global_deadline, time.monotonic() + 15)
            def bounded_wait(predicate, label):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("The native approval exceeded its original fifteen-second bound.")
                yield from wait(predicate, label, timeout=remaining)
            def present():
                window = native.chooser(state["translation"].GetHandle(), translation_t(title))
                pair = native_consent_buttons(native, window) if window else None
                if window and pair:
                    observed.update(window=window, buttons=pair)
                    return True
                return False
            yield from bounded_wait(present, "actual native approval: " + title)
            window = observed["window"]
            yes, no = observed["buttons"]
            checked("native approval initially focuses No", native.focus() == no)
            body, done = {}, threading.Event()
            thread = threading.Thread(target=observe_uia, args=(native, window, os.getpid(), body, done),
                                      daemon=True, name="owned-qwen-approval-uia")
            approval_threads.append(thread)
            rows = report.setdefault("native_approval_observations", [])
            if len(rows) >= 6:
                raise AssertionError("Only the six explicit synthetic approvals belong to this flow.")
            observation = {"title": title, "window": int(window), "pid": os.getpid(),
                           "accepted": accepted, "body": body}
            rows.append(observation)
            thread.start()
            yield from bounded_wait(lambda: done.is_set() and not thread.is_alive(),
                                    "same-process read-only native approval body")
            if body.get("status") != "OBSERVED" or body.get("window_thread") is not False:
                raise AssertionError("The owned native approval body was not read: " + str(body.get("error", "")))
            checked("the native approval displays its exact selected scope",
                    all(fragment in body["text"] for fragment in expected))
            pair = native_consent_buttons(native, window)
            checked("the exact native approval and default No remain unchanged",
                    pair == (yes, no) and native.focus() == no)
            button_handle = yes if accepted else no
            checked("the chosen native consent button is visible and enabled",
                    bool(button_handle) and native.user.IsWindowVisible(button_handle)
                    and native.user.IsWindowEnabled(button_handle)
                    and native.user.GetAncestor(button_handle, 2) == window
                    and native.text(button_handle, class_name=True).casefold() == "button")
            focus_native(button_handle, window)
            yield from bounded_wait(lambda: native.focus() == button_handle, "exact native consent focus")
            key(wx.WXK_SPACE, window)
            yield from bounded_wait(lambda: (not native.user.IsWindow(window)
                                    and native.user.GetForegroundWindow() == state["translation"].GetHandle()),
                                    "native approval returned to the same translation workspace")
            checked("consent did not replace or stop the same owned model", same_owner())

        def set_text(label, value):
            target = translation_control(label, wx.TextCtrl)
            window = state["translation"].GetHandle()
            expected = focus_native(target, window)
            yield from wait(lambda: native.focus() == expected, "native translation edit focus")
            if not wx.TheClipboard.Open():
                raise RuntimeError("The native clipboard could not receive the synthetic translation input.")
            try:
                if not wx.TheClipboard.SetData(wx.TextDataObject(value)):
                    raise RuntimeError("The exact synthetic translation input was not placed on the clipboard.")
            finally:
                wx.TheClipboard.Close()
            key(ord("A"), window, wx.MOD_CONTROL)
            key(ord("V"), window, wx.MOD_CONTROL)
            yield from wait(lambda: target.GetValue() == value, "exact native translation input")

        def choose_language(label, code):
            target = translation_control(label, wx.Choice)
            items = list(target.GetStrings())
            matches = [index for index, value in enumerate(items) if value.startswith(code + " — ")]
            checked("native Qwen language choice contains only the two explicit directions",
                    len(items) == 2 and len(matches) == 1
                    and {value.split(" — ", 1)[0] for value in items} == {"en", "uk"})
            window = state["translation"].GetHandle()
            expected = focus_native(target, window)
            yield from wait(lambda: native.focus() == expected, "native language choice focus")
            key(wx.WXK_HOME, window)
            for index in range(matches[0]):
                key(wx.WXK_DOWN, window)
            yield from wait(lambda: target.GetSelection() == matches[0], "exact native language selection")

        def choose_export(parent):
            parent = parent.resolve(strict=True)
            selected_identity = parent.stat()
            yield from translation_action("&Export derivative")
            observed = {}
            title = "Choose a parent folder outside the library for a NEW translation export"
            def present():
                window = native.chooser(state["translation"].GetHandle(), translation_t(title))
                if window:
                    observed["window"] = window
                    return True
                return False
            yield from wait(present, "real new-derivative export folder chooser")
            chooser = observed["window"]
            key(ord("D"), chooser, wx.MOD_ALT)
            yield from wait(lambda: native.address(chooser) is not None, "native export folder address")
            address = native.address(chooser)
            if not wx.TheClipboard.Open():
                raise RuntimeError("The native export chooser could not receive its synthetic path.")
            try:
                if not wx.TheClipboard.SetData(wx.TextDataObject(str(parent))):
                    raise RuntimeError("The exact synthetic export path was not placed on the clipboard.")
            finally:
                wx.TheClipboard.Close()
            key(ord("A"), chooser, wx.MOD_CONTROL)
            key(ord("V"), chooser, wx.MOD_CONTROL)
            yield from wait(lambda: native.text(address) == str(parent), "exact native export path")
            key(wx.WXK_RETURN, chooser)
            yield from wait(lambda: native.directory_ready(chooser, address, parent),
                            "native export folder navigation")
            checked("the export parent directory identity is unchanged before native confirmation",
                    os.path.samestat(selected_identity, parent.stat()))
            confirmation = native.confirmation(chooser)
            focus_native(confirmation, chooser)
            yield from wait(lambda: native.focus() == confirmation, "native export confirmation focus")
            key(wx.WXK_SPACE, chooser)
            yield from wait(lambda: native.user.GetForegroundWindow() == state["translation"].GetHandle(),
                            "native export choice returned to translation")

        checked("translation handoff is available only with the existing owned planner",
                button("translation").IsEnabled() and same_owner())
        yield from activate("translation")
        yield from wait(modal_present, "actual translation modal from the planner button")
        profile = require_qwen_translation_profile(store.profiles(), untouched, planner)
        result["profile"] = asdict(profile)
        choice = translation_control("Translation &connection; Google Basic, Advanced or local", wx.Choice)
        checked("the handoff preselects the exact same-owner translation profile",
                choice.GetStringSelection() == profile.name + " — " + profile.provider and same_owner())
        checked("opening translation does not approve or send any task",
                read_ledger(ledger.path) == expected_ledger)
        jobs = TranslationStore(library.root)
        checked("the fresh handoff has no saved translation", jobs.identities() == ())
        status = translation_control("Preview, language inventory and charge status", wx.TextCtrl)
        derivative = translation_control("Accepted translation derivative; not a source quotation", wx.TextCtrl)
        checked("translation status and accepted derivative remain native read-only controls",
                not status.IsEditable() and not derivative.IsEditable())

        yield from translation_action("&Fetch languages")
        yield from confirm("Approve supported-language discovery", (profile.endpoint,), False)
        checked("declined language discovery leaves approvals and jobs unchanged",
                read_ledger(ledger.path) == expected_ledger and jobs.identities() == ())
        yield from translation_action("&Fetch languages")
        yield from confirm("Approve supported-language discovery", (profile.endpoint,), True)
        yield from wait(lambda: not frame.working
                        and translation_control("&Source language", wx.Choice).GetCount() == 2
                        and translation_control("Target &language", wx.Choice).GetCount() == 2,
                        "actual owned Qwen model declaration and language cache", timeout=60)
        expected_ledger = {"approval": 1, "operation": 1}
        cache = plain_record(jobs.cache_path(profile))
        cache_operation = ledger.report(cache["operation_id"])
        checked("one approved live discovery is bound to this exact local profile",
                read_ledger(ledger.path) == expected_ledger
                and cache["profile_fingerprint"] == profile.fingerprint
                and cache["endpoint"] == profile.endpoint and cache["model"] == profile.model
                and cache_operation == [{"id": cache["operation_id"], "job": cache["operation_id"],
                    "state": "complete", "request_hash": cache["request_hash"],
                    "estimate_micros": 0, "output_sha256": cache["response_sha256"]}]
                and cache["languages"] == [
                    {"language": "en", "name": "English", "targets": ["uk"]},
                    {"language": "uk", "name": "Українська", "targets": ["en"]}]
                and same_owner())
        result["language_discovery"] = {"completed_operations": 1,
            "request_sha256": cache["request_hash"], "response_sha256": cache["response_sha256"]}
        export_parent = output / "Похідні переклади — Ω"
        export_parent.mkdir(exist_ok=False)
        for first, last, source in (
                ("en", "uk", "The library stores report QX-17."),
                ("uk", "en", "Бібліотека зберігає звіт QX-17.")):
            if result["cases"]:
                yield from translation_action("&New translation")
                yield from wait(lambda: not frame.working and choice.IsEnabled(),
                                "new explicit translation without model restart")
            title = "Native Qwen " + first + " to " + last
            yield from set_text("Translation &title", title)
            yield from set_text("Selected te&xt; originals remain unchanged", source)
            yield from choose_language("&Source language", first)
            yield from choose_language("Target &language", last)
            checked("the local native account uses zero reservation without a remote price",
                    not translation_control("Maximum approved reservation in USD; no default price", wx.TextCtrl).IsEnabled()
                    and translation_control("Maximum approved reservation in USD; no default price", wx.TextCtrl).GetValue() == "0"
                    and not translation_control("Optional current contract price per million characters in USD", wx.TextCtrl).IsEnabled()
                    and translation_control("Optional current contract price per million characters in USD", wx.TextCtrl).GetValue() == "")
            yield from translation_action("&Preview")
            yield from wait(lambda: status.GetValue().startswith("{"), "native exact translation preview")
            preview, _ = json.JSONDecoder().raw_decode(status.GetValue())
            checked("preview binds source, pair, model and the single call without sending text",
                    preview["source_sha256"] == sha256(source.encode("utf-8")).hexdigest()
                    and preview["source"] == first and preview["target"] == last
                    and preview["provider"] == profile.provider and preview["endpoint"] == profile.endpoint
                    and preview["model"] == profile.model and preview["calls"] == 1
                    and read_ledger(ledger.path) == expected_ledger and same_owner())
            previous_jobs = set(jobs.identities())
            consent = (profile.name, profile.endpoint, profile.model, first + " → " + last, str(len(source)))
            yield from translation_action("T&ranslate / resume")
            yield from confirm("Approve exact text transfer", consent, False)
            checked("declined exact text leaves source, jobs and ledger unchanged",
                    set(jobs.identities()) == previous_jobs
                    and read_ledger(ledger.path) == expected_ledger
                    and translation_control("Selected te&xt; originals remain unchanged", wx.TextCtrl).GetValue() == source)
            yield from translation_action("T&ranslate / resume")
            yield from confirm("Approve exact text transfer", consent, True)
            completed = {}
            def result_ready():
                if frame.working:
                    return False
                current = set(jobs.identities()) - previous_jobs
                if not current:
                    return False
                if len(current) != 1:
                    raise AssertionError("One native approval created more than one translation job.")
                job = jobs.load(current.pop())
                if job["status"] != "complete":
                    raise AssertionError("The real model translation did not finish: " + job["status"])
                completed["job"] = job
                return bool(derivative.GetValue()) and translation_control("&Export derivative", wx.Button).IsEnabled()
            yield from wait(result_ready, "actual approved Qwen translation " + first + " to " + last, timeout=120)
            job = completed["job"]
            checked("the completed native task retains its explicitly entered title", job["title"] == title)
            case = require_qwen_translation_result(job, ledger.report(job["id"]), profile,
                source, first, last, derivative.GetValue())
            case["status"] = "TRANSLATED_NOT_EXPORTED"
            result["cases"].append(case)
            report["task_inference"] = "PARTIAL_SYNTHETIC_QWEN_TRANSLATION"
            checked("one real accepted native translation keeps the same model owner",
                    same_owner() and source_path.read_bytes() == original)
            expected_ledger = {name: count + 1 for name, count in expected_ledger.items()}
            checked("the request settled exactly once without extra approval or retries",
                    read_ledger(ledger.path) == expected_ledger)
            prior_exports = set(export_parent.iterdir())
            yield from choose_export(export_parent)
            exported = {}
            def export_ready():
                if frame.working:
                    return False
                new = set(export_parent.iterdir()) - prior_exports
                if not new:
                    return False
                if len(new) != 1:
                    raise AssertionError("One native export created multiple destinations.")
                destination = new.pop()
                if not (destination / "translation-provenance.json").is_file():
                    return False
                exported["path"] = destination
                return translation_control("&Export derivative", wx.Button).IsEnabled()
            yield from wait(export_ready, "actual new translation derivative export", timeout=60)
            case.update(require_qwen_translation_export(exported["path"], job))
            case["source_text"], case["result_text"] = source, derivative.GetValue()
            case["status"] = "PASS"
            checked("export preserves the exact source, accepted result, owner and ledger",
                    source_path.read_bytes() == original and same_owner()
                    and translation_control("Selected te&xt; originals remain unchanged", wx.TextCtrl).GetValue() == source
                    and read_ledger(ledger.path) == expected_ledger)
            persist()
        task_snapshot = ledger_snapshot(ledger.path)
        yield from translation_action("Cl&ose")
        yield from wait(lambda: (not state["translation"] or state["translation"].IsBeingDeleted())
                        and idle(), "normal translation close settles without stopping its planner")
        yield from wait(lambda: native.user.GetForegroundWindow() == state["panel"].GetHandle(),
                        "the planner regains native foreground after translation")
        checked("translation normal close preserves the same live owner and every accepted task",
                same_owner() and ledger_snapshot(ledger.path) == task_snapshot
                and require_qwen_translation_profile(store.profiles(), untouched, planner) == profile)
        result["translation_close_preserved_owner"] = True
        result["status"] = "PASS"
        report["task_inference"] = "PASS_SYNTHETIC_QWEN_TRANSLATION"
        state["expected_profiles"] = store.profiles()
        state["expected_ledger"] = task_snapshot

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
        state["expected_profiles"] = store.profiles()
        state["expected_ledger"] = ledger_snapshot(ledger.path)
        if mode == "translation":
            provider = control("Translation &connection; Google Basic, Advanced or local", wx.Choice)
            checked("the real translation account choice selects the new local profile",
                    provider.GetSelection() != wx.NOT_FOUND
                    and provider.GetStringSelection() == profile.name + " — " + profile.provider)
        else:
            checked("assistant review becomes available without approving an assistant task",
                    state["panel"].buttons["assistant"].IsEnabled()
                    and state["panel"].session.owner.running())
            yield from qwen_translation_handoff(profile, child, controller, normal_handles)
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
        checked("cancelled startup preserves every existing profile and approved task",
                store.profiles() == state["expected_profiles"]
                and ledger_snapshot(ledger.path) == state["expected_ledger"])
        checked("all original research bytes remain exact", source_path.read_bytes() == original)
        checked("the desktop scope survived both model-panel lifecycles",
                frame.library is library and frame.active == (workspace, topic) and not frame._closing)
        state["complete"] = True
        gui.ExitMainLoop()

    pending = {"wait": None, "deadline": None}
    script = iter(sequence())

    def tick():
        try:
            if state["failure_cleanup"]:
                failure_close_step()
                if (not frame.working and panel_closed()
                        and all(native.exited(handle) for handle in retained_handles)
                        and not any(thread.is_alive() for thread in approval_threads)):
                    gui.ExitMainLoop()
                    return
                if time.monotonic() >= state["failure_deadline"]:
                    report["owned_cleanup"] = "NOT_CONFIRMED"
                    persist()
                    # Keep the failed process and its owning Job handles alive
                    # until the independent hard watchdog closes this boundary.
                    return
            else:
                if time.monotonic() >= global_deadline:
                    raise TimeoutError("The native model GUI exceeded its aggregate deadline.")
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
        capture_panel_state("before-final-owned-cleanup")
        capture_diagnostics()
        for timer in timers:
            timer.Stop()
        # Never destroy a busy dialog, clear its worker flags, adopt a server,
        # scan by process name or kill a PID to manufacture successful cleanup.
        live = [handle for handle in retained_handles if not native.exited(handle)]
        if (live or frame.working or (panel_alive() and not state["complete"])
                or any(thread.is_alive() for thread in approval_threads)):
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
            report["owned_cleanup"] = "PASS"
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
              "task_inference": "NOT_COMPLETED" if arguments.mode == "planner" else "NOT_RUN",
              "owner_qualification": "REQUIRED_SEPARATELY",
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
