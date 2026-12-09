"""Actual provider-settings keyboard journey using an owned loopback fixture.

This verifies the production GUI, transport, Windows vault and durable results.
The fixture returns explicitly synthetic text; it is not model-quality evidence.
No real credentials, remote provider or paid service participate in this probe.
"""
from contextlib import closing, contextmanager
import ctypes
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sqlite3
from threading import Thread


PROFILE = "Owned native provider fixture"
MODEL = "synthetic-controlled-local-fixture"
TASK = "Only this public synthetic sentence may be submitted."
RESULT = "Controlled local response; no real model or remote service was used."
SECRET = "synthetic-native-vault-fixture-not-a-real-credential"


@contextmanager
def controlled_endpoint():
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length < 65536:
                self.send_error(400)
                return
            body = json.loads(self.rfile.read(length))
            accepted = (self.path == "/v1/chat/completions"
                        and body == {"model": MODEL, "messages": [
                            {"role": "user", "content": TASK}], "stream": False}
                        and self.headers.get("Authorization") == "Bearer " + SECRET)
            calls.append({"path": self.path, "body": body,
                          "synthetic_credential_matched": accepted})
            raw = json.dumps({"choices": [{"message": {"role": "assistant",
                                "content": RESULT}}]}).encode("utf-8")
            self.send_response(200 if accepted else 400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", calls
    finally:
        server.shutdown()
        thread.join(timeout=3)
        server.server_close()
        if thread.is_alive():
            raise RuntimeError("The owned synthetic endpoint did not stop.")


def native_api():
    api = ctypes.WinDLL("user32", use_last_error=True)
    api.GetForegroundWindow.restype = ctypes.c_void_p
    api.GetFocus.restype = ctypes.c_void_p
    api.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    api.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    api.GetDlgCtrlID.argtypes = [ctypes.c_void_p]
    return api


def run(context):
    """Yield bounded conditions to the existing owned NVDA event-loop driver."""
    from carr_library.providers import ProfileStore, WindowsCredentialVault, ProviderError
    from carr_library.library_backup import restore_backup, verify_backup
    from carr_library.application import LibraryApp

    wx, frame, library = context.wx, context.frame, context.library
    wait, check, mark, speech = context.wait, context.check, context.mark, context.speech
    named, modal = context.named, context.modal
    en = context.language == "en"
    api = native_api()
    store = ProfileStore(library.root / "api-connections.json")
    credentials = []
    labels = {
        "settings": "AI and API connections" if en else "Підключення ШІ та API",
        "accounts": "Saved provider accounts" if en else "Збережені підключення до постачальників",
        "status": "Connection status" if en else "Стан підключення",
        "adapter": "Provider adapter" if en else "Адаптер постачальника",
        "profile": "Connection profile" if en else "Профіль підключення",
        "location": "Network location" if en else "Розташування сервісу",
        "key": "API key" if en else "Ключ API",
        "task": "Task" if en else "Завдання",
        "data": "Task data" if en else "Дані завдання",
        "budget": "Approved estimated cost" if en else "Погоджена оцінка вартості",
        "output": "Choose a new result file" if en else "Виберіть новий файл результату",
        "approval": "Approve task data and estimated cost" if en else "Погодити дані завдання й оцінку вартості",
        "export": "Export profiles without API keys" if en else "Експорт профілів без ключів API",
        "remove": "Remove connection" if en else "Видалення підключення",
    }

    def foreground_title():
        buffer = ctypes.create_unicode_buffer(1024)
        api.GetWindowTextW(api.GetForegroundWindow(), buffer, len(buffer))
        return buffer.value

    def key(code, modifiers=0):
        handle = api.GetForegroundWindow()
        owner = ctypes.c_ulong()
        api.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if owner.value != os.getpid():
            raise RuntimeError("Provider journey lost its own native foreground window.")
        if not context.simulator.Char(code, modifiers):
            raise RuntimeError("Windows refused a provider-journey keyboard event.")
        context.actions.append({"key": code, "modifiers": modifiers,
                                "provider_journey": True})

    def type_text(text):
        if not context.simulator.Text(text.encode("ascii")):
            raise RuntimeError("Windows refused the synthetic provider text.")
        # Do not log even the synthetic key as a habit of the evidence format.
        context.actions.append({"provider_typed_length": len(text)})

    def focus_by_tab(control):
        for _ in range(35):
            if wx.Window.FindFocus() == control:
                return
            key(wx.WXK_TAB)
            yield from wait(lambda: True, "native provider Tab delivery", 2)
        raise AssertionError("Provider control is not reachable with Tab.")

    def enter_text(title, text, *, password=False):
        yield from wait(lambda: modal(title), "native text dialog: " + title)
        dialog = modal(title)
        children = list(dialog.GetChildren())
        editors = []
        while children:
            child = children.pop()
            if isinstance(child, wx.TextCtrl):
                editors.append(child)
            children.extend(child.GetChildren())
        if len(editors) != 1:
            raise AssertionError("Expected exactly one native provider text-entry control.")
        editor, = editors
        yield from wait(lambda: wx.Window.FindFocus() == editor, "native text entry focus")
        if password:
            check("provider credential entry is a native password control",
                  bool(editor.GetWindowStyleFlag() & wx.TE_PASSWORD))
        key(ord("A"), wx.MOD_CONTROL)
        type_text(text)
        yield from wait(lambda: editor.GetValue() == text, "exact provider form input")
        yield from focus_by_tab(dialog.FindWindow(wx.ID_OK))
        key(wx.WXK_SPACE)
        yield from wait(lambda: modal(title) is not dialog, "provider text dialog accepted")

    def choose(title, index):
        yield from wait(lambda: modal(title), "native choice dialog: " + title)
        dialog = modal(title)
        lists = [child for child in dialog.GetChildren() if isinstance(child, wx.ListBox)]
        if len(lists) != 1:
            raise AssertionError("Expected exactly one native provider choice list.")
        choices, = lists
        yield from wait(lambda: wx.Window.FindFocus() == choices, "native provider choice focus")
        key(wx.WXK_HOME)
        for _ in range(index):
            key(wx.WXK_DOWN)
            yield from wait(lambda: True, "native choice cursor delivery", 2)
        yield from wait(lambda: choices.GetSelection() == index, "exact live provider choice")
        key(wx.WXK_RETURN)
        yield from wait(lambda: modal(title) is not dialog, "provider choice accepted")

    def file_dialog(title, target):
        yield from wait(lambda: foreground_title() == title, "native file dialog: " + title)
        key(ord("N"), wx.MOD_ALT)
        key(ord("A"), wx.MOD_CONTROL)
        type_text(str(target))
        key(wx.WXK_RETURN)
        yield from wait(lambda: foreground_title() != title, "native file selection accepted")

    def confirmation(title, approved):
        yield from wait(lambda: foreground_title() == title, "native explicit confirmation")
        # MessageBox uses Win32 IDNO/IDYES (7/6), not wx's public ID_NO/ID_YES.
        check("provider confirmation defaults to refusal", api.GetDlgCtrlID(api.GetFocus()) == 7)
        if approved:
            key(wx.WXK_LEFT)
            yield from wait(lambda: api.GetDlgCtrlID(api.GetFocus()) == 6,
                            "explicit native Yes selection")
        key(wx.WXK_RETURN)
        yield from wait(lambda: foreground_title() != title, "native confirmation settled")

    def open_settings():
        target = labels["settings"] + "..."
        routes = [(i, j) for i in range(frame.menu_bar.GetMenuCount())
                  for j, item in enumerate(frame.menu_bar.GetMenu(i).GetMenuItems())
                  if item.GetItemLabelText().replace("…", "...") == target]
        check("one ordinary localized provider menu route", len(routes) == 1)
        menu_index, item_index = routes[0]
        mark("provider_open")
        key(wx.WXK_F10)
        yield from wait(lambda: True, "native menu activation", 2)
        key(wx.WXK_HOME)
        for _ in range(menu_index):
            key(wx.WXK_RIGHT)
            yield from wait(lambda: True, "native top menu navigation", 2)
        key(wx.WXK_DOWN)
        for _ in range(item_index):
            key(wx.WXK_DOWN)
            yield from wait(lambda: True, "native menu item navigation", 2)
        key(wx.WXK_RETURN)
        yield from wait(lambda: modal(labels["settings"]), "ordinary provider menu opens")
        yield from speech("provider_open", [labels["settings"]], "provider settings title")

    def reviewed_task(output, approved):
        dialog = modal(labels["settings"])
        key(ord("V"), wx.MOD_ALT)
        yield from choose(labels["task"], 0)
        yield from enter_text(labels["data"], TASK)
        yield from enter_text(labels["budget"], "0")
        yield from file_dialog(labels["output"], output)
        yield from confirmation(labels["approval"], approved)
        if not approved:
            yield from wait(lambda: dialog.IsShown(), "refused provider task returns to settings")

    result = context.root / "provider-result.txt"
    exported = context.root / "provider-profiles.json"
    with controlled_endpoint() as (endpoint, calls):
        try:
            check("fresh fixture begins offline without profiles or provider ledger",
                  store.profiles() == () and not (library.root / "api-operations.sqlite").exists())
            yield from open_settings()
            dialog = modal(labels["settings"])
            check("opening native settings sent no request", not calls)
            key(ord("A"), wx.MOD_ALT)
            yield from choose(labels["adapter"], 0)
            yield from enter_text(labels["profile"], PROFILE)
            yield from enter_text(labels["profile"], endpoint)
            yield from enter_text(labels["profile"], MODEL)
            yield from choose(labels["location"], 0)
            yield from enter_text(labels["key"], SECRET, password=True)
            yield from wait(lambda: len(store.profiles()) == 1, "native profile persisted")
            profile, = store.profiles()
            credentials.append(profile)
            check("native profile keeps exact selected local endpoint and model",
                  profile.name == PROFILE and profile.endpoint == endpoint
                  and profile.model == MODEL and profile.local and bool(profile.credential_ref))
            vault = WindowsCredentialVault()
            check("native Windows vault returns only this profile's synthetic key",
                  vault.get(profile.credential_ref, profile.credential_binding) == SECRET)
            check("profile JSON contains no key bytes", SECRET not in store.path.read_text(encoding="utf-8"))
            check("native create did not send a credential test or generation request", not calls)
            status = named(dialog, labels["status"])
            mark("provider_status")
            yield from focus_by_tab(named(dialog, labels["accounts"]))
            yield from speech("provider_status", [PROFILE], "saved native provider account")
            key(wx.WXK_ESCAPE)
            yield from wait(lambda: modal(labels["settings"]) is None, "provider settings close")
            yield from open_settings()
            check("ordinary reopen retains profile without implicit request",
                  store.profiles() == (profile,) and not calls)
            yield from reviewed_task(result, False)
            check("refusal has no output, ledger or transport effect",
                  not calls and not result.exists()
                  and not (library.root / "api-operations.sqlite").exists())
            yield from reviewed_task(result, True)
            yield from wait(lambda: not frame.working and result.is_file(),
                            "one approved local provider task settles", 20)
            check("approved output is the exact controlled local response",
                  result.read_text(encoding="utf-8") == RESULT)
            check("only one exact approved request crossed actual numeric loopback",
                  len(calls) == 1 and calls[0]["synthetic_credential_matched"])
            with closing(sqlite3.connect(library.root / "api-operations.sqlite")) as db:
                ledger_rows = db.execute("SELECT state, estimate_micros FROM operation").fetchall()
            check("approved provider result has one completed zero-cost accounting record",
                  ledger_rows == [("complete", 0)])
            before_output = sha256(result.read_bytes()).hexdigest()
            yield from open_settings()
            key(ord("X"), wx.MOD_ALT)
            yield from file_dialog(labels["export"], exported)
            yield from wait(exported.is_file, "native sanitized profile export exists")
            portable = json.loads(exported.read_text(encoding="utf-8"))
            check("native portable profile export omits credentials and references",
                  len(portable["profiles"]) == 1 and portable["profiles"][0]["credential_ref"] is None
                  and SECRET not in exported.read_text(encoding="utf-8")
                  and profile.credential_ref not in exported.read_text(encoding="utf-8"))
            archive = context.root / "provider-offline-backup"
            digest = library.backup(archive)
            verify_backup(archive, digest)
            restored_root = restore_backup(archive, context.root / "provider-offline-restored", digest)
            restored = LibraryApp(restored_root)
            check("offline backup restores the original library without live provider authority",
                  not (restored.root / "api-connections.json").exists()
                  and not (restored.root / "api-operations.sqlite").exists()
                  and bool(restored.search(context.workspace, "Railway")))
            check("backup does not revoke the source profile or vault credential",
                  store.profiles() == (profile,)
                  and vault.get(profile.credential_ref, profile.credential_binding) == SECRET)
            key(ord("R"), wx.MOD_ALT)
            yield from confirmation(labels["remove"], False)
            check("refusing removal retains exact profile and vault entry",
                  store.profiles() == (profile,)
                  and vault.get(profile.credential_ref, profile.credential_binding) == SECRET)
            key(ord("R"), wx.MOD_ALT)
            yield from confirmation(labels["remove"], True)
            yield from wait(lambda: not store.profiles(), "native profile removal persists")
            try:
                vault.get(profile.credential_ref, profile.credential_binding)
            except ProviderError:
                pass
            else:
                raise AssertionError("Native removal left its vault credential readable.")
            check("confirmed native removal deletes only its saved credential", not store.profiles())
            key(wx.WXK_ESCAPE)
            yield from wait(lambda: modal(labels["settings"]) is None, "removed settings close")
            check("provider removal and offline restore retain the accepted output without resend",
                  sha256(result.read_bytes()).hexdigest() == before_output and len(calls) == 1)
            context.report["provider_connections"] = {
                "status": "PASS", "transport": "actual numeric loopback controlled fixture",
                "real_model_inference": "NOT_RUN", "remote_calls": 0, "local_calls": len(calls),
                "native_vault": "PASS", "native_keyboard": "PASS",
                "refusal_before_transmission": "PASS", "profile_reopen": "PASS",
                "sanitized_export": "PASS", "credential_removal": "PASS",
                "offline_restoration": "PASS", "result_sha256": before_output,
                "restored_manifest_sha256": digest,
                "helper_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
            }
        finally:
            # Only credentials created by this disposable probe are eligible.
            for profile in credentials:
                WindowsCredentialVault().delete(profile.credential_ref, profile.credential_binding)
