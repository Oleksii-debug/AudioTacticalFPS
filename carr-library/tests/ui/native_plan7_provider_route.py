"""Owned Windows Plan 7 provider journey, using real UI, Vault and loopback HTTP.

This is a qualification helper, not a provider or a replacement for the product.
The server returns explicitly synthetic text. It never simulates model quality,
remote accounts, NVDA speech, native dialogs, the transport or product services.
Only a native Save dialog's initial synthetic destination is anchored; actual
keyboard acceptance, approval, cancellation, publication and speech are observed.
"""
from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sqlite3
import threading
import uuid


PROFILE_NAME = "Plan 7 controlled local provider"
MODEL = "plan7-controlled-synthetic-model"
TASK = "Exactly this public synthetic Plan 7 task."
RESULT = "Controlled local provider result. No language model quality claim."


class ControlledLocalService:
    """One actual numeric-loopback HTTP service with observable admission."""

    def __init__(self):
        self.requests = []
        self.errors = []
        self.release_first = threading.Event()
        self.received_first = threading.Event()
        self.hold_first = True
        owner = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_):
                # Never print task/header material into public CI logs.
                pass

            def do_POST(self):
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if (self.client_address[0] != "127.0.0.1"
                            or self.path != "/v1/chat/completions"
                            or not 0 < length < 4096
                            or self.headers.get("Authorization") is not None
                            or self.headers.get("X-API-Key") is not None):
                        raise ValueError("Unapproved local request envelope")
                    raw = self.rfile.read(length)
                    payload = json.loads(raw)
                    expected = {"model": MODEL, "stream": False,
                                "messages": [{"role": "user", "content": TASK}]}
                    if payload != expected:
                        raise ValueError("Unapproved local request body")
                    number = len(owner.requests) + 1
                    owner.requests.append({"number": number, "path": self.path,
                                           "body_sha256": sha256(raw).hexdigest(),
                                           "authorization_header_present": False})
                    if number == 1:
                        owner.received_first.set()
                        if owner.hold_first and not owner.release_first.wait(35):
                            raise TimeoutError("The controlled cancelled request was not released")
                    body = json.dumps({"choices": [{"message": {"content": RESULT},
                                                   "finish_reason": "stop"}]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    # The first client deliberately closes its cancelled request.
                    if not owner.release_first.is_set():
                        owner.errors.append("Unexpected client disconnection")
                except Exception as error:
                    owner.errors.append(type(error).__name__ + ": " + str(error))
                    self.send_error(400)
                finally:
                    self.close_connection = True

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.endpoint = "http://127.0.0.1:" + str(self.server.server_address[1]) + "/v1"
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": 0.05}, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.release_first.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(3)
        if self.thread.is_alive():
            raise RuntimeError("The controlled local service failed to stop")


def prepare_source_fixture(library, root):
    """Create disposable source permission state; no requests are dispatched.

    The returned cleanup identity stays private to the coordinator. A normal
    library restore must exclude both profile activation and its ledger, even
    though this synthetic record remains in the same Windows account's vault.
    """
    if os.name != "nt":
        raise RuntimeError("The provider permission fixture requires actual Windows Vault")
    from carr_library.providers import (BudgetLedger, JobApproval, ProfileStore,
                                        ProviderProfile, ProviderRequest, WindowsCredentialVault)

    vault = WindowsCredentialVault()
    token = "plan7-synthetic-" + uuid.uuid4().hex
    store = ProfileStore(library.root / "api-connections.json", vault)
    if store.profiles():
        raise AssertionError("A provider fixture may only use its empty disposable profile store")
    profile = store.save(ProviderProfile(
        "plan7-original-" + uuid.uuid4().hex, "Synthetic disconnected account",
        "openai-compatible", "https://example.com/v1", "synthetic-not-contacted", ("llm",)),
        secret=token)
    try:
        if vault.get(profile.credential_ref, profile.credential_binding) != token:
            raise AssertionError("Native Windows credential bytes differ")
        request = ProviderRequest("llm", "Synthetic request recorded without transmission.")
        approval = JobApproval("plan7-original-review", profile.fingerprint,
                               (request.fingerprint(profile),), mode="APPROVED_REMOTE")
        ledger = BudgetLedger(library.root / "api-operations.sqlite")
        ledger.reserve("plan7-original-unsent", approval, request.fingerprint(profile), 0)
        ledger.cancel_before_send("plan7-original-unsent")
        exported = store.export_profiles()
        if (exported["profiles"][0]["credential_ref"] is not None
                or token in json.dumps(exported)):
            raise AssertionError("Portable provider settings contain an active credential")
        return {"source_root": str(library.root), "profile_id": profile.id,
                "credential_ref": profile.credential_ref,
                "credential_binding": profile.credential_binding,
                "secret_sha256": sha256(token.encode()).hexdigest(),
                "exported_profiles": exported,
                "native_vault_roundtrip": "PASS", "source_request_count": 0,
                "source_operation_state": ledger.report(approval.job_id)[0]["state"]}
    except BaseException:
        vault.delete(profile.credential_ref, profile.credential_binding)
        raise


def cleanup_source_fixture(fixture):
    if fixture:
        from carr_library.providers import WindowsCredentialVault
        WindowsCredentialVault().delete(fixture["credential_ref"], fixture["credential_binding"])


def restored_permission_state(library, fixture):
    """Observe an ordinary restored root before creating fresh local settings."""
    from carr_library.providers import ProfileStore
    if Path(library.root).resolve() == Path(fixture["source_root"]).resolve():
        raise AssertionError("Provider acceptance did not open a different restored root")
    profiles_path, ledger_path = (library.root / "api-connections.json",
                                  library.root / "api-operations.sqlite")
    if profiles_path.exists() or ledger_path.exists() or ProfileStore(profiles_path).profiles():
        raise AssertionError("Ordinary restore activated provider profiles or task permissions")
    if (fixture["source_request_count"] != 0
            or fixture["source_operation_state"] != "cancelled_before_send"):
        raise AssertionError("The source permission fixture is not the admitted unsent operation")
    return {"restored_profiles": 0, "restored_active_permissions": 0,
            "source_credential_not_reconnected": True,
            "source_ledger_not_reactivated": True}


def _descendants(window):
    pending = list(window.GetChildren())
    while pending:
        child = pending.pop(0)
        yield child
        pending.extend(child.GetChildren())


def _named(window, name):
    matches = [child for child in _descendants(window) if child.GetName() == name]
    if len(matches) != 1:
        raise AssertionError("Expected one native provider control named " + repr(name))
    return matches[0]


def _menu_command(frame, label):
    def items(menu):
        for item in menu.GetMenuItems():
            if item.GetSubMenu() is not None:
                yield from items(item.GetSubMenu())
            else:
                yield item
    found = [item.GetId() for index in range(frame.menu_bar.GetMenuCount())
             for item in items(frame.menu_bar.GetMenu(index))
             if item.GetItemLabelText().split("\t")[0].replace("&", "") == label]
    if len(found) != 1:
        raise AssertionError("Expected one ordinary API menu action: " + repr(label))
    return found[0]


def _native_button_observation():
    import ctypes
    from ctypes import wintypes
    class GUIThreadInfo(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD),
                    ("hwndActive", wintypes.HWND), ("hwndFocus", wintypes.HWND),
                    ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                    ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND),
                    ("rcCaret", wintypes.RECT)]
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.c_void_p]
    user32.GetGUIThreadInfo.restype = wintypes.BOOL
    user32.GetDlgCtrlID.argtypes = [wintypes.HWND]
    user32.GetDlgCtrlID.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    for name in ("IsWindowVisible", "IsWindowEnabled"):
        getattr(user32, name).argtypes = [wintypes.HWND]
        getattr(user32, name).restype = wintypes.BOOL

    def owner(hwnd):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    foreground = user32.GetForegroundWindow()
    value = GUIThreadInfo(cbSize=ctypes.sizeof(GUIThreadInfo))
    observed_focus = bool(user32.GetGUIThreadInfo(0, ctypes.byref(value)))
    rows = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback_type
    def visit(hwnd, unused):
        caption, kind = ctypes.create_unicode_buffer(2048), ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, caption, len(caption))
        user32.GetClassNameW(hwnd, kind, len(kind))
        if kind.value.lower() == "button":
            rows.append({"hwnd": int(hwnd), "id": user32.GetDlgCtrlID(hwnd),
                "caption": caption.value, "class": kind.value,
                "owned": owner(hwnd) == os.getpid() and user32.GetAncestor(hwnd, 2) == foreground,
                "visible": bool(user32.IsWindowVisible(hwnd)),
                "enabled": bool(user32.IsWindowEnabled(hwnd))})
        return True

    user32.EnumChildWindows.argtypes = [wintypes.HWND, callback_type, wintypes.LPARAM]
    user32.EnumChildWindows.restype = wintypes.BOOL
    if foreground and owner(foreground) == os.getpid():
        user32.EnumChildWindows(foreground, visit, 0)
    return {"dialog_hwnd": int(foreground or 0), "dialog_pid": owner(foreground) if foreground else 0,
            "focus_hwnd": int(value.hwndFocus or 0) if observed_focus else 0,
            "buttons": rows}


def _admit_focused_native_button(observation, label, expected_id):
    if expected_id not in (6, 7):
        raise ValueError("A native confirmation requires an explicit Yes or No decision")
    labels = (label,) if isinstance(label, str) else tuple(label)
    captions = set(labels) | {"&" + value for value in labels}
    identifiers = {0, expected_id, 5103 if expected_id == 6 else 5104}
    rows = [row for row in observation["buttons"]
            if row["caption"] in captions and row["class"].lower() == "button"
            and row["owned"] and row["visible"] and row["enabled"]]
    if (observation["dialog_pid"] != os.getpid() or not observation["dialog_hwnd"]
            or len(rows) != 1 or rows[0]["id"] not in identifiers
            or rows[0]["hwnd"] != observation["focus_hwnd"]):
        return None
    return {**rows[0], "dialog_hwnd": observation["dialog_hwnd"],
            "dialog_pid": observation["dialog_pid"], "focus_hwnd": observation["focus_hwnd"]}


def focused_native_button(label, expected_id):
    """Observe exact owned native focus, including real TaskDialog zero IDs.

    The current wx/Windows API consent exposes id=0 for both Yes and No.
    As in the independently qualified RES-14 observer, the unique exact label,
    owned visible enabled Button HWND and actual focus remain mandatory.
    """
    return _admit_focused_native_button(_native_button_observation(), label, expected_id)


def _focused_native_button_id():
    observation = _native_button_observation()
    return next((row["id"] for row in observation["buttons"]
                 if row["hwnd"] == observation["focus_hwnd"]), None)


@contextmanager
def _initial_save_destination(wx, translated_title, path, observations):
    original = wx.FileDialog
    def native(parent, message, *args, **kwargs):
        dialog = original(parent, message, *args, **kwargs)
        if message != translated_title:
            dialog.Destroy()
            raise AssertionError("Unexpected picker in the provider qualification")
        dialog.SetPath(str(path))
        observations.append({"kind": "native-save-initial-path", "name": path.name,
                             "native_show_modal_unchanged": True})
        return dialog
    wx.FileDialog = native
    try:
        yield
    finally:
        wx.FileDialog = original


def _ledger_rows(root):
    path = root / "api-operations.sqlite"
    if not path.exists():
        return []
    with sqlite3.connect(path) as db:
        return db.execute("SELECT id,job,state,estimate_micros,output_sha256 "
                          "FROM operation ORDER BY rowid").fetchall()


def exercise_provider_route(ctx):
    """Yield the owned driver's conditions while real Windows dispatches keys."""
    if os.name != "nt":
        raise RuntimeError("Native provider acceptance requires actual Windows")
    from carr_library.providers import ProfileStore, WindowsCredentialVault
    from carr_library.ui.api_connection_labels import UK
    from carr_library.ui.studio_dialog_language import accessible_caption

    wx, frame, library = ctx["wx"], ctx["frame"], ctx["library"]
    press, mark, speech = (ctx[k] for k in ("press", "mark", "speech"))
    def wait(predicate, label, timeout=12):
        condition = ctx["wait"](predicate, label, timeout)
        if isinstance(condition, tuple) and len(condition) == 3:
            yield condition
        else:
            yield from condition
    tr = lambda value: UK.get(value, value) if ctx["language"] == "uk" else value
    record = {"status": "FAIL", "network": "real numeric loopback only",
              "service": "controlled synthetic HTTP; not model inference",
              "native_dialog_initial_paths": [], "remote_request_count": 0,
              "manual_listening": "NOT_RUN"}
    ctx["report"]["optional_provider_route"] = record
    fixture = ctx["provider_fixture"]
    record["restored_permissions"] = restored_permission_state(library, fixture)
    vault = WindowsCredentialVault()
    retained = vault.get(fixture["credential_ref"], fixture["credential_binding"])
    ctx["check"]("restored profile cannot select the still-isolated native Vault credential",
        sha256(retained.encode()).hexdigest() == fixture["secret_sha256"]
        and not ProfileStore(library.root / "api-connections.json").profiles())
    del retained
    title = tr("AI and API connections")
    menu_label = ("Підключення ШІ та API..." if ctx["language"] == "uk"
                  else "AI and API connections...")
    # Menu captions are independent of dialog captions; require the live command.
    command = _menu_command(frame, menu_label)

    def focus(control, label):
        for _ in range(35):
            if wx.Window.FindFocus() == control:
                return
            press(wx.WXK_TAB)
            yield from wait(lambda: True, "native Tab to " + label, 2)
        raise AssertionError("Keyboard did not reach " + label)

    def click(dialog, caption):
        control = _named(dialog, accessible_caption(tr(caption)))
        yield from focus(control, caption)
        if not control.IsEnabled():
            raise AssertionError("Provider action is disabled: " + caption)
        press(wx.WXK_SPACE)
        yield from wait(lambda: True, "activate provider button " + caption, 2)

    def open_connections():
        mark("provider-open")
        yield from ctx["activate_menu"](command)
        yield from wait(lambda: ctx["modal"](title) is not None, "ordinary API settings menu")
        yield from speech("provider-open", [title], "native API settings title")

    def choice(caption, selected=0):
        yield from wait(lambda: ctx["modal"](tr(caption)) is not None, "native " + caption)
        dialog = ctx["modal"](tr(caption))
        lists = [c for c in _descendants(dialog) if isinstance(c, wx.ListBox)]
        if len(lists) != 1:
            raise AssertionError("The native choice has no unique list")
        yield from focus(lists[0], caption)
        press(wx.WXK_HOME)
        for _ in range(selected):
            press(wx.WXK_DOWN)
        yield from wait(lambda: lists[0].GetSelection() == selected, "native selected " + caption)
        press(wx.WXK_RETURN)
        yield from wait(lambda: all(window is not dialog or not window.IsShown()
                                    for window in wx.GetTopLevelWindows()),
                        "native choice closes " + caption)

    def text(caption, value):
        yield from wait(lambda: ctx["modal"](tr(caption)) is not None, "native " + caption)
        dialog = ctx["modal"](tr(caption))
        edits = [c for c in _descendants(dialog) if isinstance(c, wx.TextCtrl)]
        if len(edits) != 1:
            raise AssertionError("The native prompt has no unique editor")
        yield from focus(edits[0], caption)
        press(ord("A"), wx.MOD_CONTROL)
        if value:
            ctx["type_ascii"](value)
        else:
            press(wx.WXK_BACK)
        yield from wait(lambda: edits[0].GetValue() == value, "exact typed " + caption)
        ok = dialog.FindWindow(wx.ID_OK)
        if ok is None:
            raise AssertionError("The native prompt has no OK button")
        yield from focus(ok, "OK for " + caption)
        press(wx.WXK_SPACE)
        # A following native file picker can defer Destroy after EndModal hid
        # this prompt. Observe dismissal, without touching a retired wrapper.
        yield from wait(lambda: all(window is not dialog or not window.IsShown()
                                    for window in wx.GetTopLevelWindows()),
                        "native prompt closes " + caption)

    def reviewed_task(output, approved):
        dialog = ctx["modal"](title)
        with _initial_save_destination(wx, tr("Choose a new result file"), output,
                                       record["native_dialog_initial_paths"]):
            yield from click(dialog, "Run a re&viewed task")
            yield from choice("Task")
            yield from text("Task data", TASK)
            yield from text("Approved estimated cost", "0")
            save_title = tr("Choose a new result file")
            yield from wait(lambda: ctx["native_dialog"](save_title), "native provider Save picker")
            mark("provider-approval")
            press(wx.WXK_RETURN)
            approval_title = tr("Approve task data and estimated cost")
            yield from wait(lambda: ctx["native_dialog"](approval_title), "explicit native task approval")
            yield from speech("provider-approval", [approval_title, PROFILE_NAME],
                              "actual reviewed provider consent")
            default_no = focused_native_button(("No", "Ні"), 7)
            record.setdefault("native_consent_focus", []).append(default_no)
            ctx["check"]("native provider approval defaults to No", default_no is not None)
            if approved:
                press(wx.WXK_LEFT)
                yield from wait(lambda: focused_native_button(("Yes", "Так"), 6) is not None,
                                "explicit keyboard Yes")
                record["native_consent_focus"].append(focused_native_button(("Yes", "Так"), 6))
            press(wx.WXK_RETURN)
            yield from wait(lambda: not ctx["native_dialog"](approval_title), "native consent dismissed")

    output_root = Path(ctx["root"]) / ("provider-native-" + ctx["language"])
    output_root.mkdir(exist_ok=False)
    with ControlledLocalService() as service:
        yield from open_connections()
        dialog = ctx["modal"](title)
        ctx["check"]("opening restored API settings sends no request", not service.requests)
        yield from click(dialog, "&Add profile")
        yield from choice("Provider adapter")
        for value in (PROFILE_NAME, service.endpoint, MODEL):
            yield from text("Connection profile", value)
        yield from choice("Network location")
        yield from text("API key", "")
        yield from wait(lambda: len(ProfileStore(library.root / "api-connections.json").profiles()) == 1,
                        "new local profile saved by native UI")
        selected, = ProfileStore(library.root / "api-connections.json").profiles()
        ctx["check"]("new local profile has exact endpoint and no credential or ambient consent",
            selected.local and selected.provider == "openai-compatible"
            and selected.endpoint == service.endpoint and selected.model == MODEL
            and selected.credential_ref is None and not _ledger_rows(library.root)
            and not service.requests)
        dialog = ctx["modal"](title)
        status = _named(dialog, tr("Connection status"))
        yield from focus(status, "saved provider connection status")
        yield from ctx["read_control"](status, status.GetValue(), "provider-saved",
                                        "native no-request profile status")
        declined = output_root / "declined.txt"
        yield from reviewed_task(declined, False)
        ctx["check"]("default-No review sends no HTTP request or reservation",
            not service.requests and not _ledger_rows(library.root) and not declined.exists())

        cancelled = output_root / "cancelled.txt"
        yield from reviewed_task(cancelled, True)
        yield from wait(lambda: service.received_first.is_set() and frame.working,
                        "actual local request reaches controlled server", 20)
        mark("provider-cancel")
        yield from focus(frame.cancel_button, "Cancel current operation")
        yield from speech("provider-cancel", [frame.cancel_button.GetName()],
                          "ordinary provider cancellation button")
        press(wx.WXK_SPACE)
        yield from wait(lambda: not frame.working, "cancelled local request settles", 20)
        service.release_first.set()
        rows = _ledger_rows(library.root)
        ctx["check"]("cancelled sent request remains uncertain with no automatic retry",
            len(service.requests) == 1 and len(rows) == 1 and rows[0][2:] == ("uncertain", 0, None)
            and not cancelled.exists() and "uncertain charge status" in frame.status.GetValue())
        yield from focus(frame.status, "cancelled provider operation status")
        yield from ctx["read_control"](frame.status, frame.status.GetValue(),
                                        "provider-uncertain", "actual uncertain request status")
        completed = output_root / "accepted.txt"
        yield from open_connections()
        yield from reviewed_task(completed, True)
        yield from wait(lambda: not frame.working and completed.is_file(),
                        "new explicit reviewed request publishes result", 20)
        rows = _ledger_rows(library.root)
        ctx["check"]("exact output requires only the separately approved retry",
            len(service.requests) == 2 and len(rows) == 2
            and rows[0][2] == "uncertain" and rows[1][2] == "complete"
            and rows[0][0] != rows[1][0] and rows[0][1] != rows[1][1]
            and completed.read_text(encoding="utf-8") == RESULT
            and not service.errors)
        completion_template = tr("Provider output saved: {output}. Recorded cost is an estimate; "
                                 "actual billing was not supplied by the provider.")
        completion_status = completion_template.format(output=str(completed))
        ctx["check"]("saved provider status preserves the exact output path and billing qualification",
                     frame.status.GetValue() == completion_status)
        publication, _, billing = completion_template.partition("{output}")
        yield from focus(frame.status, "completed provider operation status")
        # NVDA speaks Windows paths with its own punctuation and line wrapping.
        # Read the unchanged complete control, prove the path above, and require
        # the actual localized publication and billing clauses in captured speech.
        yield from ctx["read_control"](frame.status, completion_status,
            "provider-completed", "actual saved provider result status",
            required_parts=[publication.rstrip(": "), billing.lstrip(". ")])
        record.update(requests=list(service.requests), exact_output_sha256=sha256(completed.read_bytes()).hexdigest(),
                      default_no="PASS", cancellation="PASS", explicit_new_review="PASS",
                      no_automatic_retry="PASS", task_rows=[list(row[2:]) for row in rows])

    # The optional endpoint is now absent. The ordinary local research path
    # must continue without dispatching a provider request or touching its key.
    before_rows = _ledger_rows(library.root)
    mark("provider-offline-search")
    press(ord("F"), wx.MOD_CONTROL | wx.MOD_ALT)
    center_title = "Research Search Center" if ctx["language"] == "en" else "Центр наукового пошуку"
    yield from wait(lambda: ctx["modal"](center_title), "offline alternative Search Center")
    center = ctx["modal"](center_title)
    query = _named(center, "Search query (Enter starts search)" if ctx["language"] == "en"
                   else "Пошуковий запит (Enter запускає пошук)")
    yield from focus(query, "offline source query")
    press(ord("A"), wx.MOD_CONTROL)
    ctx["type_ascii"]("Railway")
    mark("provider-offline-result")
    press(wx.WXK_RETURN)
    result_name = ("Search results with library and verification status" if ctx["language"] == "en"
                   else "Результати пошуку з бібліотекою та станом перевірки")
    results = _named(center, result_name)
    yield from wait(lambda: not frame.working and results.GetCount() > 0
                    and wx.Window.FindFocus() == results,
                    "local source search while optional provider is offline", 20)
    yield from speech("provider-offline-result", ["NVDA source title"],
                      "unchanged local source with optional provider stopped")
    press(wx.WXK_ESCAPE)
    yield from wait(lambda: ctx["modal"](center_title) is None, "offline alternative returns to desktop")
    ctx["check"]("offline alternative preserves provider permissions and does not retry",
        _ledger_rows(library.root) == before_rows and len(service.requests) == 2 and not service.errors)
    record.update(status="PASS", offline_alternative="PASS", restored_permissions_status="PASS")
