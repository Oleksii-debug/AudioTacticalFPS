"""Owned Windows API settings, consent, cancellation, restore and NVDA journey.

This opt-in source probe uses the ordinary DesktopFrame and connection dialog,
real Windows Credential Manager, native keyboard input and an owned HTTP fixture.
The fixture is a protocol peer, NOT a model or an external provider. System file
picker paths, the initial library selection and focus are test anchors. All
buttons and confirmations are activated by actual keyboard events. The original
library, task text, credentials, outputs and screen-reader profile are synthetic.
"""
from __future__ import annotations

from argparse import ArgumentParser
from contextlib import ExitStack, closing
import ctypes
from ctypes import wintypes
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
import traceback
import uuid


CHECKOUT = Path(__file__).resolve().parents[2]
MODEL = "synthetic-protocol-fixture"
TASK = "Use only this synthetic task."
STOP_TASK = "Stop this synthetic task before response."
RESULT = "Synthetic local result — український текст."
SOURCE = "Railway libraries retain an exact original. Український оригінал."


def load_helper(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def speech_rows(rows, after, *, nvda_pid, product_pid):
    """Only fresh actual speech from the owned NVDA/application pair counts."""
    return [row for row in rows
            if row.get("sequence", 0) > after and row.get("kind") == "synth_speech"
            and row.get("pid") == nvda_pid and row.get("synth") == "espeak"
            and row.get("focus", {}).get("process_id") == product_pid
            and type(row.get("text")) is str]


def native_confirmation_button(rows, *, affirmative):
    """Use the reviewed native-caption contract, including TaskDialog ID zero."""
    captions = {"Yes", "&Yes", "Так", "&Так"} if affirmative else {"No", "&No", "Ні", "&Ні"}
    ids = {0, 6, 5103} if affirmative else {0, 7, 5104}
    matches = [row for row in rows if row["caption"] in captions and row["class"].lower() == "button"
               and row["owned"] and row["visible"] and row["enabled"]]
    if len(matches) != 1 or matches[0]["id"] not in ids:
        raise AssertionError("Native confirmation button is ambiguous, disabled, unowned or contradictory.")
    return matches[0]


class ProtocolFixture:
    """One loopback-only peer with observable requests and a cancellable hold."""
    def __init__(self, secret):
        self.secret = secret
        self.rows = []
        self.failures = []
        self.held = Event()
        self.release = Event()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_):
                pass

            def do_POST(self):
                try:
                    count = int(self.headers.get("Content-Length", "0"))
                    if not 0 < count <= 16384 or self.path != "/v1/chat/completions":
                        raise AssertionError("Unexpected fixture route or request budget.")
                    raw = self.rfile.read(count)
                    body = json.loads(raw)
                    text = body["messages"][0]["content"]
                    if body != {"model": MODEL, "messages": [{"role": "user", "content": text}], "stream": False}:
                        raise AssertionError("The production request envelope changed.")
                    from carr_library.ui.api_connections import TEST_TEXT
                    if text not in (TASK, STOP_TASK, TEST_TEXT):
                        raise AssertionError("The fixture received unapproved task text.")
                    authorization = self.headers.get("Authorization")
                    if authorization not in (None, "Bearer " + owner.secret):
                        raise AssertionError("The fixture received an unexpected credential.")
                    row = {"route": self.path, "request_sha256": sha256(raw).hexdigest(),
                           "task": "cancel" if text == STOP_TASK else "test" if text == TEST_TEXT else "complete",
                           "credential_present": authorization is not None,
                           "credential_matches": authorization == "Bearer " + owner.secret,
                           "response_written": False}
                    owner.rows.append(row)
                    if text == STOP_TASK:
                        owner.held.set()
                        if not owner.release.wait(25):
                            raise TimeoutError("Synthetic response hold was not released.")
                    response = json.dumps({"choices": [{"message": {"content": RESULT}}]},
                                          ensure_ascii=False).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(response)))
                    self.end_headers()
                    self.wfile.write(response)
                    self.wfile.flush()
                    row["response_written"] = True
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    # The accepted native cancellation deliberately closes its socket.
                    if not owner.held.is_set() or not owner.release.is_set():
                        owner.failures.append("Unexpected fixture connection loss.")
                except BaseException as error:
                    owner.failures.append(type(error).__name__ + ": " + str(error))
                    self.close_connection = True

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": .1}, daemon=True)
        self.thread.start()
        self.closed = False

    def close(self):
        if self.closed:
            return
        self.release.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)
        if self.thread.is_alive():
            raise RuntimeError("The owned protocol fixture did not stop.")
        self.closed = True


def run(args, report, *, configure=None, scenario_factory=None):
    resources = ExitStack()
    gui = frame = process = capture = fixture = None
    support = events_path = native = None
    vault_entries = set()
    timers = []
    scenario = None
    picker_class = None
    library_root = None
    pending = [None]
    try:
        if sys.platform != "win32":
            raise RuntimeError("This native acceptance requires Windows.")
        if not sys.flags.isolated or not sys.dont_write_bytecode or not sys.flags.utf8_mode:
            raise AssertionError("Run the exact source probe with -I -B -X utf8.")
        admission = load_helper("api_source_admission", CHECKOUT / "scripts/windows_incremental_backup_smoke.py")
        context = admission.source_checkout(CHECKOUT / "src", args.source_commit)
        relative = Path(__file__).resolve().relative_to(context["repository"]).as_posix()
        if admission._blob(Path(__file__).read_bytes()) != context["inventory"].get(relative):
            raise AssertionError("The native API probe differs from its committed bytes.")
        research = load_helper("api_owned_research_support", Path(__file__).with_name("native_nvda_research_smoke.py"))
        support = research.owned_source_support()
        receipt, runner_temp, executable = support.admit_owned_runtime(args.owned_source_receipt, args.source_commit)
        if args.nvda_root.resolve(strict=True) != executable.parent:
            raise AssertionError("Use the exact admitted portable NVDA directory.")
        report.update(support.application_identity("source", require_uninstalled=True))
        research.bind_owned_imports(support, "source")
        helpers = ("scripts/windows_incremental_backup_smoke.py", "scripts/windows_nvda_reader_smoke.py",
                   "tests/ui/native_nvda_research_smoke.py", "tests/ui/nvda_capture_plugin.py",
                   "tests/ui/probe_literature_matrix_providers.py", "tests/ui/probe_catalog_quality_providers.py")
        report["source_helpers"] = {}
        for name in helpers:
            path = CHECKOUT / name
            raw = path.read_bytes()
            if admission._blob(raw) != context["inventory"].get(path.relative_to(context["repository"]).as_posix()):
                raise AssertionError("A reused native helper differs from the exact committed source.")
            report["source_helpers"][name] = sha256(raw).hexdigest()
        private = Path(resources.enter_context(TemporaryDirectory(prefix="res14-api-native-", dir=runner_temp)))
        resources.enter_context(support.isolated_product_locations(private))
        report["profile_isolation"] = {key: os.environ[key] for key in ("APPDATA", "LOCALAPPDATA")}
        endpoint = support.selected_render_endpoint(receipt)
        if endpoint is None:
            raise AssertionError("The API journey requires the existing bound WASAPI capture contract.")
        native = support.native_functions()
        support.require_no_nvda(native)
        report.update(source_commit=args.source_commit, source_tree=context["tree"],
                      owned_source_runtime=receipt, selected_render_endpoint=endpoint,
                      mode="source", source_override=str(CHECKOUT), speech_output="espeak",
                      product_pid=os.getpid(), probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest())
        import wx
        from carr_library.application import LibraryApp
        from carr_library.library_backup import create_backup, restore_backup, verify_backup
        from carr_library.providers import (BudgetLedger, JobApproval, ProfileStore, ProviderError,
                                            ProviderGateway, ProviderRequest, WindowsCredentialVault)
        from carr_library.ui.desktop_app import DesktopFrame
        from carr_library.ui.api_connection_labels import UK
        from carr_library.provider_preferences import ProviderPreferences, CAPABILITIES
        from carr_library.ui.provider_preferences import UK as PREFERENCE_UK, CAPABILITY_LABELS
        UK = {**UK, **PREFERENCE_UK}
        STALE_DEFAULT = ('The default provider account changed or was removed. Select an account explicitly; '
                         'no fallback was chosen.')
        from carr_library.ui.api_connections import TEST_TEXT
        from carr_library.ui.studio_dialog_language import accessible_caption

        observer = load_helper("api_accessibility_observer", Path(__file__).with_name("probe_literature_matrix_providers.py"))
        report["observer_sha256"] = {name: sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                                    for name in ("probe_literature_matrix_providers.py", "probe_catalog_quality_providers.py")}
        en = args.ui_language == "en"
        tr = lambda value: value if en else UK.get(value, value)
        deadline = monotonic() + args.timeout
        failed = [False]
        finished = [False]
        state = {}

        def check(label, condition):
            if not condition:
                raise AssertionError(label)
            report["checks"].append(label)
            print("PASS: " + label, flush=True)

        def alive(window):
            return window is not None and bool(window) and not window.IsBeingDeleted()

        def fail(reason):
            if failed[0]:
                return
            failed[0] = True
            report["failures"].append(reason)
            print("FAIL: " + reason, flush=True)
            try:
                (args.output / "failure-checkpoint.json").write_text(
                    json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            except BaseException:
                report["failures"].append("Failure checkpoint could not be preserved: " + traceback.format_exc())
            if fixture is not None:
                fixture.release.set()
            if frame is not None and alive(frame):
                frame.cancel_event.set()
            for timer in timers:
                try:
                    timer.Stop()
                except BaseException:
                    report["failures"].append("Scenario timer cleanup failed: " + traceback.format_exc())
            # Windows MessageBox is not necessarily a wx top-level object.
            # Only dismiss the exact owned confirmation observed by this route.
            try:
                confirmation = state.get("native_confirmation")
                if (confirmation and owns_foreground()
                        and user32.GetForegroundWindow() == confirmation["hwnd"]
                        and native_title() == confirmation["title"]):
                    if not simulator.Char(wx.WXK_ESCAPE):
                        raise RuntimeError("The owned native confirmation did not accept Escape.")
            except BaseException:
                report["failures"].append("Owned native confirmation cleanup failed: " + traceback.format_exc())
            # Match the accepted research probe: schedule the actual outer
            # loop before unwinding nested native dialogs. A cleanup error
            # must not leave the stopped scenario waiting in a modal loop.
            try:
                loop = gui.GetMainLoop() if gui is not None else None
                if loop is not None:
                    loop.ScheduleExit()
            except BaseException:
                report["failures"].append("Outer event-loop cleanup failed: " + traceback.format_exc())
            for window in reversed(list(wx.GetTopLevelWindows())):
                try:
                    if alive(window) and isinstance(window, wx.Dialog) and window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
                except BaseException:
                    report["failures"].append("Native modal cleanup failed: " + traceback.format_exc())

        class ProbeApp(wx.App):
            def OnExceptionInMainLoop(self):
                fail(traceback.format_exc())
                return False

        gui = ProbeApp(False)
        # Each phase owns one real frame and one outer event loop. Restore
        # qualification is a separate source process, as a normal reopening is.
        gui.SetExitOnFrameDelete(False)
        simulator = wx.UIActionSimulator()
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowTextW.restype = ctypes.c_int
        user32.GetDlgCtrlID.argtypes = [wintypes.HWND]
        user32.GetDlgCtrlID.restype = ctypes.c_int
        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetClassNameW.restype = ctypes.c_int
        for name in ("IsWindowVisible", "IsWindowEnabled"):
            function = getattr(user32, name)
            function.argtypes = [wintypes.HWND]
            function.restype = wintypes.BOOL
        user32.IsChild.argtypes = [wintypes.HWND, wintypes.HWND]
        user32.IsChild.restype = wintypes.BOOL

        class GuiThreadInfo(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD),
                        ("hwndActive", wintypes.HWND), ("hwndFocus", wintypes.HWND),
                        ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                        ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND),
                        ("rcCaret", wintypes.RECT)]

        user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GuiThreadInfo)]
        user32.GetGUIThreadInfo.restype = wintypes.BOOL

        def native_title():
            handle = user32.GetForegroundWindow()
            buf = ctypes.create_unicode_buffer(4096)
            user32.GetWindowTextW(handle, buf, len(buf))
            return buf.value

        def native_focus():
            info = GuiThreadInfo(cbSize=ctypes.sizeof(GuiThreadInfo))
            if not user32.GetGUIThreadInfo(0, ctypes.byref(info)):
                raise OSError("Native foreground focus could not be observed.")
            return info.hwndFocus

        def native_confirmation_controls(handle):
            rows = []
            callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            def observed(child, unused):
                caption = ctypes.create_unicode_buffer(256)
                class_name = ctypes.create_unicode_buffer(128)
                user32.GetClassNameW(child, class_name, len(class_name))
                # Never collect native text-entry contents, including passwords.
                if class_name.value.lower() == "button":
                    user32.GetWindowTextW(child, caption, len(caption))
                    pid = wintypes.DWORD()
                    thread = user32.GetWindowThreadProcessId(child, ctypes.byref(pid))
                    rows.append({"hwnd": int(child), "caption": caption.value, "class": class_name.value,
                        "id": user32.GetDlgCtrlID(child),
                        "owned": bool(thread and user32.IsChild(handle, child) and pid.value == os.getpid()),
                        "visible": bool(user32.IsWindowVisible(child)),
                        "enabled": bool(user32.IsWindowEnabled(child))})
                return True
            callback = callback_type(observed)
            user32.EnumChildWindows.argtypes = [wintypes.HWND, callback_type, wintypes.LPARAM]
            user32.EnumChildWindows.restype = wintypes.BOOL
            user32.EnumChildWindows(handle, callback, 0)
            return rows

        def owns_foreground():
            handle = user32.GetForegroundWindow()
            pid = wintypes.DWORD()
            thread = user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
            return bool(handle) and bool(thread) and pid.value == os.getpid()

        def press(code, modifiers=wx.MOD_NONE):
            if failed[0] or monotonic() >= deadline or not owns_foreground():
                raise AssertionError("Native key target is not the live owned foreground application.")
            if not simulator.Char(code, modifiers):
                raise RuntimeError("Windows did not accept the requested key event.")
            report["keyboard_events"].append({"key": code, "modifiers": modifiers, "owned_foreground": True})

        def type_ascii(value):
            if not owns_foreground() or not simulator.Text(value.encode("ascii")):
                raise RuntimeError("Windows did not accept the synthetic ASCII input.")
            report["keyboard_events"].append({"text_characters": len(value), "owned_foreground": True})

        def modal(title):
            return next((w for w in wx.GetTopLevelWindows()
                         if alive(w) and isinstance(w, wx.Dialog) and w.IsShown()
                         and w.GetTitle() == title), None)

        def descendants(window):
            for child in window.GetChildren():
                yield child
                yield from descendants(child)

        def wait(predicate, label, timeout=12):
            yield predicate, label, timeout

        def mark():
            rows = support.read_events(events_path)
            return rows[-1]["sequence"] if rows else 0

        def spoken(after, parts):
            rows = speech_rows(support.read_events(events_path), after,
                               nvda_pid=process.pid, product_pid=os.getpid())
            text = " ".join(row["text"] for row in rows).casefold()
            return rows if all(part.casefold() in text for part in parts) else []

        def speech(after, parts, label):
            yield from wait(lambda: bool(spoken(after, parts)), "Actual NVDA speech: " + label, 15)
            rows = spoken(after, parts)
            report["speech_assertions"].append({"name": label, "after_sequence": after,
                "required_text": parts, "sequences": [r["sequence"] for r in rows],
                "actual_text": [r["text"] for r in rows]})

        def focus(control):
            control.SetFocus()
            yield from wait(lambda: wx.Window.FindFocus() == control, "Native focus: " + control.GetName())

        def activate(dialog, english):
            caption = accessible_caption(tr(english))
            buttons = [w for w in dialog.GetChildren() if isinstance(w, wx.Button)
                       and w.GetName() == caption]
            check("one enabled native button: " + caption, len(buttons) == 1 and buttons[0].IsEnabled())
            yield from focus(buttons[0])
            press(wx.WXK_SPACE)

        def choice(english, index=0):
            title = tr(english)
            yield from wait(lambda: modal(title) is not None, "Actual choice dialog: " + title)
            dialog = modal(title)
            choices = [w for w in descendants(dialog) if isinstance(w, wx.ListBox)]
            check("native choice list exists", len(choices) == 1)
            yield from focus(choices[0])
            press(wx.WXK_HOME)
            for _ in range(index):
                press(wx.WXK_DOWN)
            yield from wait(lambda: choices[0].GetSelection() == index, "Native selection matches reviewed choice")
            press(wx.WXK_RETURN)
            yield from wait(lambda: not alive(dialog) or not dialog.IsShown(), "Choice dialog closed")

        def text_entry(english, value, *, password=False):
            title = tr(english)
            yield from wait(lambda: modal(title) is not None, "Actual text dialog: " + title)
            dialog = modal(title)
            controls = [w for w in descendants(dialog) if isinstance(w, wx.TextCtrl)]
            check("one actual native text-entry control exists", len(controls) == 1)
            control = controls[0]
            check("native password masking matches field purpose", bool(control.GetWindowStyleFlag() & wx.TE_PASSWORD) == password)
            yield from focus(control)
            press(ord("A"), wx.MOD_CONTROL)
            if value:
                type_ascii(value)
            else:
                press(wx.WXK_BACK)
            yield from wait(lambda: control.GetValue() == value, "Exact synthetic field input retained")
            # Multiline task data uses the actual OK button; Return inserts a newline.
            ok = dialog.FindWindow(wx.ID_OK)
            yield from focus(ok)
            press(wx.WXK_SPACE)
            yield from wait(lambda: not alive(dialog) or not dialog.IsShown(), "Text dialog closed")

        # A real common file dialog still runs and accepts a native Return.
        # Only its selected synthetic path is anchored before ShowModal.
        picker_class = wx.FileDialog
        picker_paths = []

        def file_picker(*values, **options):
            if not picker_paths:
                raise AssertionError("An unexpected native file picker opened.")
            title, selected = picker_paths.pop(0)
            actual = options.get("message", values[1] if len(values) > 1 else None)
            if actual != title:
                raise AssertionError("The file picker title differs from the planned route.")
            dialog = picker_class(*values, **options)
            dialog.SetPath(str(selected))
            state["picker"] = dialog
            state["picker_path"] = selected
            return dialog

        wx.FileDialog = file_picker

        def accept_file(english, path):
            title = tr(english)
            yield from wait(lambda: native_title() == title and "picker" in state,
                            "Actual system file picker: " + title)
            check("file picker retains the synthetic path anchor", Path(state["picker"].GetPath()) == path)
            press(wx.WXK_RETURN)
            yield from wait(lambda: native_title() != title, "Native file selection accepted")

        def remember_native_confirmation(english):
            # Register the exact owned foreground before checking its spoken
            # disclosure, so a failed assertion can dismiss only this modal.
            title = tr(english)
            handle = int(user32.GetForegroundWindow())
            check("native confirmation belongs to the application", owns_foreground()
                  and native_title() == title and user32.GetForegroundWindow() == handle)
            state["native_confirmation"] = {"hwnd": handle, "title": title}
            return handle

        def confirmation(english, approved):
            title = tr(english)
            yield from wait(lambda: native_title() == title, "Actual native confirmation: " + title)
            handle = remember_native_confirmation(english)
            controls = native_confirmation_controls(handle)
            report.setdefault("native_confirmation_controls", []).append({"title": title, "hwnd": handle,
                                                                          "buttons": controls})
            yes = native_confirmation_button(controls, affirmative=True)
            no = native_confirmation_button(controls, affirmative=False)
            check("native confirmation has separate Yes and No buttons", yes["hwnd"] != no["hwnd"])
            yield from wait(lambda: native_focus() == no["hwnd"], "Native confirmation defaults to No")
            before = len(fixture.rows)
            start = mark()
            # Native focus changes cause NVDA to announce the actual buttons.
            press(wx.WXK_TAB)
            yield from wait(lambda: native_focus() == yes["hwnd"], "Keyboard moves from default No to Yes")
            if not approved:
                press(wx.WXK_TAB)
                yield from wait(lambda: native_focus() == no["hwnd"], "Keyboard returns to explicit No")
            wanted = yes if approved else no
            yield from speech(start, [wanted["caption"].replace("&", "")], "native confirmation decision")
            check("no request before native consent", len(fixture.rows) == before)
            press(wx.WXK_RETURN)
            yield from wait(lambda: native_title() != title, "Native decision completed")
            report["consent_decisions"].append({"title": title, "approved": approved,
                "requests_before": before, "default_no": True, "button_hwnd": wanted["hwnd"],
                "button_caption": wanted["caption"], "button_id": wanted["id"], "owned_handle": handle})
            state.pop("native_confirmation", None)

        def inspect_connections(dialog, phase):
            expected = [("profiles", dialog.profiles, tr("Saved provider accounts"), "list"),
                        ("task_mode", dialog.task_mode, tr("Task mode"), "choice"),
                        ("status", dialog.status, tr("Connection status"), "text")]
            # Windows UIA/MSAA preserve the visible localized shortcut suffix
            # (A/E/...), while wx's separate GetName metadata omits that suffix.
            labels = ["&Add profile", "&Edit profile", "&Remove profile and key", "E&xport profiles",
                      "Test co&nnection", "Capability &defaults", "Capability de&tails", "Run a default ta&sk",
                      "Provider &plans", "&History and costs", "Run a re&viewed task", "Cl&ose"]
            # The separately qualified import surface is composed by its owner.
            # When present, it must also expose its actual native name and role.
            if any(isinstance(button, wx.Button) and button.GetName() == accessible_caption(tr("&Import profiles"))
                   for button in dialog.GetChildren()):
                labels.append("&Import profiles")
            expected.extend(("button_" + str(index), button, tr(label).replace("&", ""), "button")
                for index, label in enumerate(labels)
                for button in dialog.GetChildren() if isinstance(button, wx.Button)
                and button.GetName() == accessible_caption(tr(label)))
            check("all native API controls are present", len(expected) == len(labels) + 3
                  and len([button for button in dialog.GetChildren() if isinstance(button, wx.Button)]) == len(labels))
            inspect_native_controls(expected, phase)

        def inspect_native_controls(expected, phase, collection="provider_stages"):
            targets = []
            for name, control, label, kind in expected:
                record = {"control": name, "hwnd": int(control.GetHandle()), "expected_name": label,
                          "expected_uia_role": observer.ROLES[kind][0],
                          "expected_msaa_role": observer.ROLES[kind][1], "wx_enabled": control.IsEnabled()}
                if kind == "text":
                    record.update(value_pattern="multiline", expected_value=control.GetValue())
                targets.append(record)
            observed = observer.observe(gui, targets, min(15, max(.1, deadline - monotonic())))
            stage = {"phase": phase, "targets": targets, "rows": observed, "status": "FAIL"}
            report.setdefault(collection, []).append(stage)
            for target, row in zip(targets, observed, strict=True):
                for layer in ("uia", "msaa"):
                    result = row[layer]
                    check(phase + " " + target["control"] + " " + layer + " name/role",
                          result.get("result") == "OBSERVED" and result.get("name") == target["expected_name"]
                          and result.get("role") == target["expected_" + layer + "_role"])
                    if "expected_value" in target:
                        value = result.get("value_observation", {})
                        check(phase + " status " + layer + " full value",
                              value.get("result") == "OBSERVED" and value.get("complete") is True
                              and value.get("value", "").replace("\r\n", "\n") == target["expected_value"])
            stage["status"] = "PASS"

        def mnemonic(label):
            letters = [label[index + 1] for index, char in enumerate(label[:-1])
                       if char == "&" and label[index + 1] != "&" and (index == 0 or label[index - 1] != "&")]
            if len(letters) != 1 or not letters[0].isascii():
                raise AssertionError("The actual native menu route has no unique ASCII mnemonic.")
            return ord(letters[0].upper())

        def open_connections():
            frame.Raise()
            yield from wait(lambda: owns_foreground() and user32.GetForegroundWindow() == frame.GetHandle(),
                            "Main frame owns foreground")
            bar = frame.GetMenuBar()
            found = [(bar.GetMenuLabel(index), item) for index in range(bar.GetMenuCount())
                     for item in bar.GetMenu(index).GetMenuItems()
                     if not item.IsSeparator() and item.GetSubMenu() is None
                     and "API" in item.GetItemLabelText()]
            check("one ordinary API menu entry", len(found) == 1 and found[0][1].IsEnabled())
            top, item = found[0]
            report["menu_routes"].append({"top": top, "item": item.GetItemLabel(), "native_id": item.GetId()})
            press(mnemonic(top), wx.MOD_ALT)
            yield from wait(lambda: owns_foreground(), "Native Settings menu remains owned")
            press(mnemonic(item.GetItemLabel()))
            yield from wait(lambda: modal(tr("AI and API connections")) is not None,
                            "Ordinary native API dialog opened")
            dialog = modal(tr("AI and API connections"))
            yield from focus(dialog.profiles)
            return dialog

        def add_local(dialog, secret_value, *, name="Synthetic local account", adapter=0):
            yield from activate(dialog, "&Add profile")
            yield from choice("Provider adapter", adapter)
            yield from text_entry("Connection profile", name)
            yield from text_entry("Connection profile", endpoint_url)
            yield from text_entry("Connection profile", MODEL)
            yield from choice("Network location")
            start = mark()
            yield from text_entry("API key", secret_value, password=True)
            # Register only this isolated fixture's opaque key, before waiting
            # for later UI/speech assertions that can fail independently.
            for profile in ProfileStore(library.root / "api-connections.json").profiles():
                if profile.credential_ref is not None:
                    vault_entries.add((profile.credential_ref, profile.credential_binding))
            yield from wait(lambda: dialog.status.GetValue().startswith(tr("Profile saved. No credential test or generation request was sent.")),
                            "Profile saved through ordinary native form")
            yield from speech(start, [tr("Profile saved. No credential test or generation request was sent.")], "profile-save status")

        def task(dialog, target, *, text=TASK, approve, testing=False):
            yield from select_task_mode(dialog, 0)
            picker_paths.append((tr("Choose a new result file"), target))
            start = mark()
            yield from activate(dialog, "Test co&nnection" if testing else "Run a re&viewed task")
            yield from choice("Task")
            if not testing:
                yield from text_entry("Task data", text)
            yield from text_entry("Approved estimated cost", "0")
            yield from accept_file("Choose a new result file", target)
            if testing:
                yield from wait(lambda: native_title() == tr("Approve task data and estimated cost"), "Dedicated Test approval is visible")
                remember_native_confirmation("Approve task data and estimated cost")
                yield from speech(start, ["Please return a short confirmation", "may incur a charge" if en else "може бути платною"],
                                  "connection test disclosure")
            yield from confirmation("Approve task data and estimated cost", approve)

        secret = "synthetic-api-" + uuid.uuid4().hex
        fixture = ProtocolFixture(secret)
        endpoint_url = "http://127.0.0.1:" + str(fixture.port) + "/v1"
        report["protocol_fixture"] = {"model_inference": "NOT_RUN", "endpoint": endpoint_url,
                                      "private_or_remote_data": False}
        def network_audit(event, values):
            if event == "socket.connect":
                address = values[1]
                if not isinstance(address, tuple) or address[:2] != ("127.0.0.1", fixture.port):
                    raise PermissionError("The native API proof permits only its owned numeric loopback peer.")
                report["network_connections"].append({"host": "127.0.0.1", "port": fixture.port})
            elif event == "socket.getaddrinfo":
                if values[0] != "127.0.0.1" or values[1] != fixture.port:
                    raise PermissionError("DNS and other endpoints are excluded from the native API proof.")
        sys.addaudithook(network_audit)

        prior = None
        if args.restore_proof is None:
            library = LibraryApp(private / "library")
            workspace = library.create_workspace("API native synthetic library")
            topic = library.create_topic(workspace, "Synthetic research")
            imported = library.add_text(workspace, "Synthetic original", SOURCE)
            hit, = library.search(workspace, "Railway")
            library.save_hit(workspace, topic, hit.ref, hit.revision, "Saved offline note.")
        else:
            proof = args.restore_proof.resolve(strict=True)
            raw = proof.read_bytes()
            prior = json.loads(raw)
            check("restore consumes a completed exact-source initial process",
                  prior.get("schema") == "resonance-native-api-journey/1"
                  and prior.get("phase") == "initial" and prior.get("status") == "PASS"
                  and not prior.get("failures") and prior.get("source_commit") == args.source_commit
                  and prior.get("ui_language") == args.ui_language
                  and prior.get("owned_credential_cleanup") == "PASS"
                  and prior.get("private_library_removed") is True
                  and prior.get("product_pid") != os.getpid())
            prior_root = Path(prior["synthetic_library"]["root"])
            check("original library root remains unavailable", not prior_root.exists())
            backup = proof.parent / "library-backup"
            digest = prior["backup"]["manifest_sha256"]
            verify_backup(backup, digest)
            library = LibraryApp(restore_backup(backup, private / "restored-library", digest))
            workspace = prior["synthetic_library"]["workspace"]
            topic = prior["synthetic_library"]["topic"]
            imported = {"asset": prior["synthetic_library"]["asset"]}
            hit, = library.search(workspace, "Railway")
            check("restored source and saved research remain exact",
                  sha256(library.assets.resolve(imported["asset"]).read_bytes()).hexdigest()
                  == prior["synthetic_library"]["original_sha256"]
                  and hit.quote == prior["synthetic_library"]["quote"]
                  and library.evidence(workspace, topic)[0].note == "Saved offline note.")
            check("restore has no provider profiles or operation authority",
                  not (library.root / "api-connections.json").exists()
                  and not (library.root / "api-operations.sqlite").exists())
            report["prior_proof_sha256"] = sha256(raw).hexdigest()
            report["prior_product_pid"] = prior["product_pid"]
        library_root = library.root
        original_bytes = library.assets.resolve(imported["asset"]).read_bytes()
        report["synthetic_library"] = {"root": str(library_root), "workspace": workspace,
            "topic": topic, "asset": imported["asset"], "quote": hit.quote,
            "original_sha256": sha256(original_bytes).hexdigest()}
        process, events_path, startup = research.start_nvda(executable.parent, args.output / "profile",
            args.output / "nvda.log", "espeak", event_reader=support.read_events,
            output_device=endpoint["endpoint_id"], ui_language=args.ui_language)
        report["nvda"] = startup
        capture = support.create_render_capture(receipt, args.output / "synthetic-api-output.wav")
        capture.__enter__()
        report["nvda_profile_sha256"] = sha256((args.output / "profile/nvda.ini").read_bytes()).hexdigest()
        frame = DesktopFrame(library, ui_language=args.ui_language)
        frame._open_workspace(workspace, topic)
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        report["wx"] = wx.version()
        profiles_path = library.root / "api-connections.json"
        export_path = private / "profiles-export.json"
        output_path = private / "result.txt"
        cancelled_path = private / "cancelled.txt"
        restored_output = private / "restored-result.txt"

        def operations(root):
            path = root / "api-operations.sqlite"
            if not path.exists():
                return []
            with closing(sqlite3.connect(path)) as db:
                return [dict(zip(("id", "job", "request_hash", "estimate_micros", "state", "output_sha256"), row))
                        for row in db.execute("SELECT id,job,request_hash,estimate_micros,state,output_sha256 FROM operation ORDER BY rowid")]

        def no_replay(root, profile, row, text):
            request = ProviderRequest("llm", text)
            approval = JobApproval(row["job"], profile.fingerprint, (request.fingerprint(profile),),
                                   budget_micros=0, mode="LOCAL_ONLY", allow_loopback=True)
            before = len(fixture.rows)
            try:
                ProviderGateway(BudgetLedger(root / "api-operations.sqlite")).perform(
                    profile, request, approval=approval, operation_id=row["id"], estimated_micros=0)
            except ProviderError as error:
                check("durable operation refuses repeat before transport", "already recorded" in str(error))
            else:
                raise AssertionError("A completed or uncertain operation was repeated.")
            check("refused repeat creates no network request", len(fixture.rows) == before)

        def select_account(dialog, identity):
            index = next(i for i, profile in enumerate(dialog.rows) if profile.id == identity)
            yield from focus(dialog.profiles)
            press(wx.WXK_HOME)
            for _ in range(index):
                press(wx.WXK_DOWN)
            yield from wait(lambda: dialog.profiles.GetSelection() == index
                            and dialog.task_override is not None and dialog.task_override.id == identity,
                            "Native list selection binds an explicit task override")

        def close_connections(dialog):
            yield from activate(dialog, "Cl&ose")
            yield from wait(lambda: modal(tr("AI and API connections")) is None, "API dialog closed")

        def settings_span(name, start):
            end = len(report["keyboard_events"])
            check("settings native gesture span completed: " + name, end > start)
            report.setdefault("settings_gesture_spans", []).append({"name": name, "start": start, "end": end})

        def native_choice(control, index, label):
            yield from focus(control)
            press(wx.WXK_HOME)
            for _ in range(index):
                press(wx.WXK_DOWN)
            yield from wait(lambda: control.GetSelection() == index, label)

        def select_task_mode(dialog, index):
            start = len(report["keyboard_events"])
            yield from native_choice(dialog.task_mode, index, "Exact explicit task mode is selected natively")
            report.setdefault("task_mode_selections", []).append({
                "mode": ("LOCAL_ONLY", "APPROVED_REMOTE", "HYBRID")[index],
                "start": start, "end": len(report["keyboard_events"]), "index": index})

        def edit_saved_defaults(dialog, index, phase):
            yield from activate(dialog, "Capability &defaults")
            title = tr("Provider defaults and task modes")
            yield from wait(lambda: modal(title) is not None, "Elected provider preferences dialog opens")
            preferences_dialog = modal(title)
            controls = [w for w in preferences_dialog.GetChildren() if isinstance(w, wx.Choice)]
            mode = next(w for w in controls if w.GetName() == tr("Default mode for new tasks"))
            expected = [("mode", mode, tr("Default mode for new tasks"), "choice")]
            for capability in CAPABILITIES:
                caption = tr("Default account: {capability}").format(capability=tr(CAPABILITY_LABELS[capability]))
                control = next(w for w in controls if w.GetName() == caption)
                expected.append((capability, control, caption, "choice"))
            status = next(w for w in preferences_dialog.GetChildren() if isinstance(w, wx.TextCtrl))
            expected.append(("status", status, tr("Provider defaults"), "text"))
            for caption in ("Save defaults", "Cancel"):
                button = next(w for w in preferences_dialog.GetChildren()
                              if isinstance(w, wx.Button) and w.GetName() == tr(caption))
                expected.append((caption, button, tr(caption), "button"))
            check("all elected native preference controls are present", len(controls) == len(CAPABILITIES) + 1)
            inspect_native_controls(expected, phase, "preferences_stages")
            yield from native_choice(mode, 0, "Default mode remains explicitly LOCAL ONLY")
            account = next(control for name, control, *_ in expected if name == "llm")
            yield from native_choice(account, index, "Exact default account is selected in native preferences")
            yield from activate(preferences_dialog, "Save defaults")
            yield from wait(lambda: not alive(preferences_dialog) or not preferences_dialog.IsShown(),
                            "Native preference publication dialog closes")

        def selected_file_refusal(dialog, capability, source, target):
            yield from select_task_mode(dialog, 0)
            transcription = capability == "transcription"
            title = "Select permitted PCM WAV recordings" if transcription else "Choose the exact image for text extraction"
            picker_paths.extend(((tr(title), source), (tr("Choose a new result file"), target)))
            start = mark()
            yield from activate(dialog, "Test co&nnection")
            yield from choice("Task")
            if transcription:
                yield from wait(lambda: native_title() == tr("Test connection"), "Audio Test charge disclosure opens")
                remember_native_confirmation("Test connection")
                yield from speech(start, ["may incur a charge" if en else "може бути платною"],
                                  "audio connection test disclosure")
                permission = mark()
                yield from confirmation("Test connection", True)
                yield from wait(lambda: native_title() == tr("Permission for selected recordings"),
                                "Canonical transcription permission opens")
                remember_native_confirmation("Permission for selected recordings")
                yield from speech(permission, ["allowed to send" if en else "право надіслати"],
                                  "transcription upload permission")
                yield from confirmation("Permission for selected recordings", True)
            yield from accept_file(title, source)
            if transcription:
                yield from text_entry("Recording language", "")
            yield from text_entry("Approved estimated cost", "0")
            yield from accept_file("Choose a new result file", target)
            yield from wait(lambda: native_title() == tr("Approve task data and estimated cost"), "Selected-file approval is visible")
            remember_native_confirmation("Approve task data and estimated cost")
            if transcription:
                parts = ["Selected immutable audio snapshots" if en else "Вибрані незмінні копії аудіо", source.name]
            else:
                parts = ["Image upload" if en else "Надсилання зображення", "may incur a charge" if en else "може бути платною"]
            yield from speech(start, parts, capability + " selected data disclosure")
            before = len(fixture.rows)
            yield from confirmation("Approve task data and estimated cost", False)
            check(capability + " exact selected file remains unsent after native refusal",
                  len(fixture.rows) == before and not target.exists())
            report.setdefault("selected_file_refusals", []).append({"capability": capability,
                "sha256": sha256(source.read_bytes()).hexdigest(), "size_bytes": source.stat().st_size,
                "requests_before": before, "requests_after": len(fixture.rows), "output_exists": target.exists()})

        def settings_sequence():
            import wave
            from PIL import Image
            start = len(report["keyboard_events"])
            dialog = yield from open_connections()
            inspect_connections(dialog, "settings-empty")
            yield from add_local(dialog, secret, name="Synthetic default account")
            first, = ProfileStore(profiles_path).profiles()
            mark_default = mark()
            yield from edit_saved_defaults(dialog, 1, "preferences-set")
            defaults = ProviderPreferences(library.root)
            yield from wait(lambda: defaults.path.exists() and defaults.get_default("llm") == first,
                            "Explicit default persists the exact account fingerprint")
            yield from speech(mark_default, [tr("Provider defaults saved. No task or data transfer was approved.")], "saved task default")
            default_bytes = defaults.path.read_bytes()
            yield from close_connections(dialog)
            dialog = yield from open_connections()
            check("reopened settings preselect the saved exact default", dialog.selected() == first and dialog.task_override is None)
            yield from add_local(dialog, "", name="Synthetic task override")
            second = next(profile for profile in ProfileStore(profiles_path).profiles() if profile.id != first.id)
            check("adding a task alternative does not replace the default", defaults.path.read_bytes() == default_bytes)
            yield from select_account(dialog, first.id)
            settings_span("preferences", start)

            start = len(report["keyboard_events"])
            test_output = private / "connection-test.txt"
            yield from task(dialog, test_output, approve=False, testing=True)
            check("dedicated Test refusal creates no request or authority", not fixture.rows
                  and not operations(library.root) and not test_output.exists())
            settings_span("test-refused", start)

            start = len(report["keyboard_events"])
            yield from task(dialog, test_output, approve=True, testing=True)
            yield from wait(lambda: test_output.exists() and not frame.working, "Approved dedicated connection Test completed")
            check("dedicated Test sends its disclosed synthetic task exactly once", len(fixture.rows) == 1
                  and fixture.rows[0]["task"] == "test" and fixture.rows[0]["credential_matches"]
                  and test_output.read_text(encoding="utf-8") == RESULT)
            rows = operations(library.root)
            check("connection Test uses the durable budget and settlement path", len(rows) == 1
                  and rows[0]["state"] == "complete" and rows[0]["estimate_micros"] == 0)
            no_replay(library.root, first, rows[0], TEST_TEXT)
            settings_span("test-accepted", start)

            start = len(report["keyboard_events"])
            dialog = yield from open_connections()
            check("default is still selected after a separately approved Test", dialog.selected() == first)
            yield from select_account(dialog, second.id)
            override_output = private / "task-override.txt"
            yield from task(dialog, override_output, approve=True)
            yield from wait(lambda: override_output.exists() and not frame.working, "Explicit account override completed")
            check("task override uses only the explicitly selected credential-free account", len(fixture.rows) == 2
                  and fixture.rows[-1]["task"] == "complete" and not fixture.rows[-1]["credential_present"]
                  and override_output.read_text(encoding="utf-8") == RESULT
                  and defaults.path.read_bytes() == default_bytes)
            settings_span("task-override", start)

            start = len(report["keyboard_events"])
            dialog = yield from open_connections()
            check("reopening after an override returns to the persisted default", dialog.selected() == first and dialog.task_override is None)
            yield from activate(dialog, "&Remove profile and key")
            yield from confirmation("Remove connection", True)
            yield from wait(lambda: len(ProfileStore(profiles_path).profiles()) == 1, "Default account removal persisted")
            check("removed default refuses without selecting the surviving account", dialog.profiles.GetSelection() == -1
                  and dialog.default_problem == STALE_DEFAULT and defaults.path.read_bytes() == default_bytes)
            inspect_connections(dialog, "settings-stale")
            mark_stale = mark()
            yield from activate(dialog, "Run a default ta&sk")
            yield from choice("Task")
            yield from wait(lambda: dialog.profiles.GetSelection() == -1 and dialog.status.GetValue() == tr(STALE_DEFAULT),
                            "Using the stale default still refuses an account fallback")
            yield from speech(mark_stale, [tr(STALE_DEFAULT).split(".")[0]], "stale saved default")
            check("stale default use creates no network operation", len(fixture.rows) == 2 and len(operations(library.root)) == 2)
            settings_span("stale-default", start)

            start = len(report["keyboard_events"])
            mark_clear = mark()
            yield from edit_saved_defaults(dialog, 0, "preferences-clear")
            yield from wait(lambda: defaults.effective()["defaults"] == {} and dialog.selected() == second,
                            "Clearing a default removes only the preference and creates no task authority")
            yield from speech(mark_clear, [tr("Provider defaults saved. No task or data transfer was approved.")], "cleared saved default")
            yield from activate(dialog, "&Remove profile and key")
            yield from confirmation("Remove connection", True)
            yield from wait(lambda: not ProfileStore(profiles_path).profiles(), "Task alternative removed through native settings")
            settings_span("clear-default", start)

            audio_path = private / "synthetic-selected-voice.wav"
            with wave.open(str(audio_path), "wb") as stream:
                stream.setnchannels(1)
                stream.setsampwidth(2)
                stream.setframerate(16000)
                stream.writeframes(b"\0\0" * 1600)
            image_path = private / "synthetic-selected-image.png"
            Image.new("RGB", (2, 2), "white").save(image_path)
            for adapter, capability, selected in ((7, "transcription", audio_path), (9, "ocr", image_path)):
                start = len(report["keyboard_events"])
                yield from add_local(dialog, "", name="Synthetic " + capability + " account", adapter=adapter)
                check(capability + " native form saves the exact typed capability", dialog.selected().capabilities == (capability,))
                yield from selected_file_refusal(dialog, capability, selected, private / (capability + ("-refused.json" if capability == "transcription" else "-refused.txt")))
                settings_span(capability + "-selected", start)

            start = len(report["keyboard_events"])
            yield from activate(dialog, "&Add profile")
            yield from choice("Provider adapter", 8)
            yield from text_entry("Connection profile", "Synthetic consenting voice account")
            yield from text_entry("API key", secret, password=True)
            yield from wait(lambda: any(profile.capabilities == ("voice_cloning",) for profile in ProfileStore(profiles_path).profiles()),
                            "Native voice cloning profile persisted")
            for profile in ProfileStore(profiles_path).profiles():
                if profile.credential_ref is not None:
                    vault_entries.add((profile.credential_ref, profile.credential_binding))
            check("native voice profile saves the exact cloning capability", dialog.selected().capabilities == ("voice_cloning",))
            mode_start = mark()
            yield from select_task_mode(dialog, 1)
            yield from speech(mode_start, ["APPROVED REMOTE" if en else "ДОЗВОЛЕНИЙ ЗОВНІШНІЙ"], "explicit remote task mode")
            mark_rights = mark()
            yield from activate(dialog, "Test co&nnection")
            yield from choice("Task")
            yield from wait(lambda: native_title() == tr("Test connection"), "Voice Test creation disclosure opens")
            remember_native_confirmation("Test connection")
            yield from speech(mark_rights, ["creates a voice" if en else "створює голос", "may incur a charge" if en else "може бути платною"],
                              "voice test creation disclosure")
            rights_start = mark()
            yield from confirmation("Test connection", True)
            yield from wait(lambda: native_title() == tr("Permission for selected recordings"), "Native voice rights confirmation opens")
            remember_native_confirmation("Permission for selected recordings")
            yield from speech(rights_start, ["speaker's permission" if en else "дозвіл мовця"], "voice cloning rights disclosure")
            yield from confirmation("Permission for selected recordings", False)
            check("voice cloning rights refusal has no external request or new authority", len(fixture.rows) == 2
                  and len(operations(library.root)) == 2 and all(row["state"] == "complete" for row in operations(library.root)))
            explicit_remote_mode = dialog.task_mode.GetSelection() == 1
            yield from close_connections(dialog)
            settings_span("clone-rights", start)
            report["settings_acceptance"] = {"status": "PASS", "default_sha256": sha256(default_bytes).hexdigest(),
                "default_profile": first.id, "task_override_profile": second.id,
                "default_restored_on_reopen": True, "stale_default_fallback": False,
                "test_requires_new_approval": True, "no_external_requests": True,
                "operation_states": [row["state"] for row in operations(library.root)],
                "default_cleared": defaults.effective()["defaults"] == {},
                "canonical_preference_file": defaults.path.name,
                "explicit_remote_task_mode": explicit_remote_mode}

        def initial_sequence():
            dialog = yield from open_connections()
            check("opening native settings is offline", not fixture.rows and not profiles_path.exists())
            inspect_connections(dialog, "empty")
            yield from add_local(dialog, secret)
            saved, = ProfileStore(profiles_path).profiles()
            report["original_profiles"] = {saved.id: saved.fingerprint}
            check("native key is stored only in Windows vault", WindowsCredentialVault().get(saved.credential_ref, saved.credential_binding) == secret
                  and secret.encode() not in profiles_path.read_bytes())
            check("saving a profile never tests or bills its endpoint", not fixture.rows and not operations(library.root))
            inspect_connections(dialog, "connected")
            start = mark()
            yield from focus(dialog.profiles)
            yield from speech(start, ["Synthetic local account"], "saved account list")
            picker_paths.append((tr("Export profiles without API keys"), export_path))
            yield from activate(dialog, "E&xport profiles")
            yield from accept_file("Export profiles without API keys", export_path)
            yield from wait(export_path.exists, "Native profile export published")
            export = json.loads(export_path.read_text(encoding="utf-8"))
            expected_export = json.loads(json.dumps(ProfileStore(profiles_path).export_profiles()))
            check("export excludes API keys and opaque references", export == expected_export
                  and export["profiles"][0]["credential_ref"] is None
                  and secret.encode() not in export_path.read_bytes()
                  and saved.credential_ref.encode() not in export_path.read_bytes())
            yield from task(dialog, output_path, approve=False)
            check("explicit refusal has no output, ledger or request", not output_path.exists()
                  and not operations(library.root) and not fixture.rows)
            start = mark()
            yield from task(dialog, output_path, approve=True)
            yield from wait(lambda: output_path.exists() and not frame.working, "Approved native task completed")
            yield from speech(start, [tr("Provider output saved: {output}. Recorded cost is an estimate; actual billing was not supplied by the provider.").split("{output}")[0].strip()],
                              "saved provider result")
            check("one exact complete local result", output_path.read_text(encoding="utf-8") == RESULT
                  and len(fixture.rows) == 1 and fixture.rows[0]["credential_matches"])
            rows = operations(library.root)
            check("one durable zero-cost completed operation", len(rows) == 1 and rows[0]["state"] == "complete"
                  and rows[0]["estimate_micros"] == 0)
            no_replay(library.root, saved, rows[0], TASK)
            dialog = yield from open_connections()
            check("reopening existing profile sends nothing", len(fixture.rows) == 1)
            yield from task(dialog, cancelled_path, text=STOP_TASK, approve=True)
            yield from wait(lambda: fixture.held.is_set() and frame.working, "Actual local request waits for response")
            start = mark()
            yield from focus(frame.cancel_button)
            press(wx.WXK_SPACE)
            yield from wait(lambda: not frame.working, "Native Cancel settles the actual request", 15)
            fixture.release.set()
            check("cancellation exposes the uncertain outcome in the native status",
                  "uncertain charge status" in frame.status.GetValue())
            yield from focus(frame.status)
            press(wx.WXK_TAB)
            # Native input is queued. Observe Tab before returning focus, or
            # that later Tab can move focus away after the synchronous anchor.
            yield from wait(lambda: wx.Window.FindFocus() != frame.status,
                            "Native Tab leaves the cancellation status")
            yield from focus(frame.status)
            yield from speech(start, ["uncertain charge status"], "cancellation outcome")
            rows = operations(library.root)
            check("native Stop preserves an uncertain receipt without a result", len(rows) == 2
                  and rows[1]["state"] == "uncertain" and not cancelled_path.exists()
                  and not tuple(private.glob(".provider-result-*")) and len(fixture.rows) == 2)
            no_replay(library.root, saved, rows[1], STOP_TASK)
            report["original_operations"] = rows
            backup = args.output / "library-backup"
            digest = create_backup(library, backup)
            verify_backup(backup, digest)
            check("backup excludes connection keys and live API authority",
                  not (backup / "api-connections.json").exists()
                  and not (backup / "api-operations.sqlite").exists())
            dialog = yield from open_connections()
            yield from activate(dialog, "&Remove profile and key")
            yield from confirmation("Remove connection", True)
            yield from wait(lambda: not ProfileStore(profiles_path).profiles(), "Native profile removal persisted")
            try:
                WindowsCredentialVault().get(saved.credential_ref, saved.credential_binding)
            except ProviderError:
                check("native removal deletes only the owned synthetic key", True)
            else:
                raise AssertionError("The native removal retained its credential.")
            yield from activate(dialog, "Cl&ose")
            yield from wait(lambda: modal(tr("AI and API connections")) is None, "API dialog closed")
            report["backup"] = {"status": "PASS", "manifest_sha256": digest,
                                "api_authority_exported": False, "restore": "NOT_RUN"}

        def restored_sequence():
            restored_root = library.root
            before = len(fixture.rows)
            dialog = yield from open_connections()
            check("restored application has no transferred API authority", not ProfileStore(restored_root / "api-connections.json").profiles()
                  and not operations(restored_root) and len(fixture.rows) == before)
            inspect_connections(dialog, "restored-offline")
            yield from add_local(dialog, "")
            rebound, = ProfileStore(restored_root / "api-connections.json").profiles()
            check("reconnected local profile has no inherited key", rebound.credential_ref is None
                  and rebound.id not in prior["original_profiles"]
                  and rebound.fingerprint not in prior["original_profiles"].values())
            yield from task(dialog, restored_output, approve=False)
            check("restored route still requires fresh consent", not restored_output.exists()
                  and not operations(restored_root) and len(fixture.rows) == before)
            yield from task(dialog, restored_output, approve=True)
            yield from wait(lambda: restored_output.exists() and not frame.working, "Freshly approved restored task completed")
            check("restored task uses only explicit local authority", len(fixture.rows) == before + 1
                  and not fixture.rows[-1]["credential_present"]
                  and restored_output.read_text(encoding="utf-8") == RESULT)
            report["restored_operations"] = operations(restored_root)
            check("restored operation gets distinct receipt identity", len(report["restored_operations"]) == 1
                  and report["restored_operations"][0]["state"] == "complete"
                  and report["restored_operations"][0]["id"] not in
                  {row["id"] for row in prior["original_operations"]})
            fixture.close()
            start = mark()
            yield from focus(frame.evidence.note)
            yield from speech(start, ["Saved offline note"], "restored offline note without provider")
            check("offline research remains usable with the service stopped", fixture.closed
                  and library.search(workspace, "Railway")[0].quote == hit.quote
                  and library.assets.resolve(imported["asset"]).read_bytes() == original_bytes)
            proof = args.restore_proof.resolve(strict=True)
            digest = prior["backup"]["manifest_sha256"]
            check("backup and prior acceptance remain byte-identical after restore",
                  sha256((proof.parent / "library-backup/manifest.json").read_bytes()).hexdigest() == digest
                  and sha256(proof.read_bytes()).hexdigest() == report["prior_proof_sha256"])
            report["backup_restore"] = {"status": "PASS", "manifest_sha256": digest,
                "old_root_removed": True, "fresh_process": True, "original_bytes_equal": True,
                "api_authority_restored": False, "fresh_approval_required": True, "secret_exported": False}

        scenario_context = {
            "wx": wx, "frame": frame, "library": library, "fixture": fixture, "private": private,
            "secret": secret, "vault_entries": vault_entries, "resources": resources, "report": report,
            "prior": prior, "profiles_path": profiles_path, "endpoint_url": endpoint_url,
            "output_path": output_path, "cancelled_path": cancelled_path, "restored_output": restored_output,
            "picker_paths": picker_paths, "check": check, "wait": wait, "press": press, "focus": focus,
            "choice": choice, "text_entry": text_entry, "confirmation": confirmation, "accept_file": accept_file,
            "activate": activate, "open_connections": open_connections, "inspect_native_controls": inspect_native_controls,
            "inspect_connections": inspect_connections, "mark": mark, "speech": speech, "tr": tr,
            "modal": modal, "native_title": native_title, "alive": alive, "operations": operations,
            "no_replay": no_replay, "close_connections": close_connections, "select_account": select_account,
            "native_choice": native_choice, "select_task_mode": select_task_mode, "add_local": add_local, "TASK": TASK, "STOP_TASK": STOP_TASK,
            "TEST_TEXT": TEST_TEXT, "RESULT": RESULT, "args": args,
        }
        if configure is not None:
            configure(scenario_context)

        def sequence():
            yield from wait(lambda: not frame.working and frame.evidence is not None
                            and frame.evidence.displayed is not None, "Actual offline research opens")
            frame._restore_note_focus()
            yield from focus(frame.evidence.note)
            if scenario_factory is not None:
                yield from scenario_factory(scenario_context)
            elif args.settings:
                yield from settings_sequence()
            elif prior is None:
                yield from initial_sequence()
            else:
                yield from restored_sequence()
            check("synthetic fixture completed without unrecorded errors", not fixture.failures)
            report["protocol_fixture"]["requests"] = fixture.rows
            report["source_modules"] = admission.source_module_proof(context, [name for name in sys.modules
                if name == "carr_library" or name.startswith("carr_library.")])
            check("clean exact source is preserved", admission.source_checkout(CHECKOUT / "src", args.source_commit)["tree"] == context["tree"])
            finished[0] = True
            frame.Close()
            gui.ExitMainLoop()
            yield from ()

        scenario = sequence()

        def step():
            if failed[0] or finished[0]:
                return
            try:
                if monotonic() >= deadline:
                    raise TimeoutError("The complete native provider journey exceeded its deadline.")
                if pending[0] is not None:
                    predicate, label, end = pending[0]
                    if predicate():
                        report["checks"].append(label)
                        pending[0] = None
                    elif monotonic() >= end:
                        raise TimeoutError(label)
                if pending[0] is None:
                    predicate, label, seconds = next(scenario)
                    pending[0] = predicate, label, monotonic() + seconds
                timers.append(wx.CallLater(120, step))
            except StopIteration:
                if not finished[0]:
                    fail("Native provider sequence ended without acceptance.")
            except BaseException:
                fail(traceback.format_exc())

        timers.append(wx.CallLater(350, step))
        timers.append(wx.CallLater(int(args.timeout * 1000), fail, "Native provider journey exceeded timeout."))
        gui.MainLoop()
        check("complete native provider journey terminated", finished[0] and not failed[0])
        report["status"] = "PASS"
    except BaseException:
        report["failures"].append(traceback.format_exc())
    finally:
        if scenario is not None:
            scenario.close()
        for timer in timers:
            try:
                timer.Stop()
            except BaseException:
                report["failures"].append("Scenario timer cleanup failed: " + traceback.format_exc())
        if picker_class is not None:
            wx.FileDialog = picker_class
        if fixture is not None:
            try:
                fixture.close()
            except BaseException:
                report["failures"].append(traceback.format_exc())
            report["protocol_fixture"]["requests"] = fixture.rows
            report["protocol_fixture"]["failures"] = fixture.failures
        if frame is not None and bool(frame):
            try:
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                frame.Destroy()
                if gui is not None:
                    gui.Yield()
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if capture is not None:
            try:
                capture.__exit__(None, None, None)
                report["loopback_render_audio"] = capture.evidence()
                support.require(capture.error is None and capture.packet_count >= 10
                                and capture.nonzero_packets >= 10 and capture.path.is_file(),
                                "The native API/NVDA route did not capture non-silent bound audio.")
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if process is not None:
            try:
                report["nvda_shutdown"] = {}
                support.shutdown_owned_nvda(process, native, report["nvda_shutdown"])
            except BaseException:
                report["failures"].append(traceback.format_exc())
            finally:
                try:
                    from carr_library.audio.capture_process import stop_owned_process
                    stop_owned_process(process)
                except BaseException:
                    report["failures"].append(traceback.format_exc())
        if events_path is not None:
            try:
                rows = support.read_events(events_path, complete=True)
                support.require(rows and rows[-1].get("kind") == "observer_stopped"
                                and all(row.get("pid") == process.pid for row in rows),
                                "Owned NVDA did not complete its exact speech transcript.")
                support.validate_voice(rows[-1], args.ui_language)
                report["transcript_sha256"] = sha256(events_path.read_bytes()).hexdigest()
                report["transcript_records"] = len(rows)
            except BaseException:
                report["failures"].append(traceback.format_exc())
        for reference, binding in vault_entries:
            try:
                from carr_library.providers import WindowsCredentialVault
                WindowsCredentialVault().delete(reference, binding)
            except BaseException:
                report["failures"].append(traceback.format_exc())
        report["owned_credential_cleanup"] = "PASS" if not report["failures"] else "CHECK_FAILURES"
        try:
            resources.close()
            if library_root is not None:
                report["private_library_removed"] = not library_root.exists()
                if not report["private_library_removed"]:
                    raise AssertionError("Owned synthetic library cleanup did not remove the root.")
        except BaseException:
            report["failures"].append(traceback.format_exc())
        if report["failures"]:
            report["status"] = "FAIL"


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--owned-source-receipt", type=Path, required=True)
    parser.add_argument("--nvda-root", type=Path, required=True)
    parser.add_argument("--ui-language", choices=("en", "uk"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--restore-proof", type=Path,
                        help="Completed initial-phase result.json; restore in this fresh source process.")
    parser.add_argument("--settings", action="store_true", help="Run the separate defaults, Test and typed-file UI scenario.")
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args(argv)
    if args.settings and args.restore_proof:
        parser.error("The independent settings phase cannot reuse an initial restore proof.")
    if not 60 <= args.timeout <= 600:
        parser.error("The native scenario must remain bounded to 60–600 seconds.")
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    report = {"schema": "resonance-native-api-journey/1", "status": "FAIL",
              "ui_language": args.ui_language, "phase": "settings" if args.settings else "restored" if args.restore_proof else "initial",
              "checks": [], "failures": [],
              "keyboard_events": [], "provider_stages": [], "speech_assertions": [],
              "consent_decisions": [], "network_connections": [], "menu_routes": [],
              "application_build": "NOT_RUN", "application_install": "NOT_RUN",
              "model_inference": "NOT_RUN", "live_remote_providers": "NOT_RUN",
              "paid_requests": "NOT_RUN", "manual_listening": "NOT_RUN",
              "physical_keyboard": "NOT_RUN", "braille": "NOT_RUN",
              "fixture_anchors": ["initial library and focus", "system file-picker paths"],
              "network_boundary": "Python sockets restricted to the owned numeric loopback fixture"}
    run(args, report)
    (args.output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "checks": len(report["checks"]),
                      "failures": report["failures"], "report": str(args.output / "result.json")},
                     ensure_ascii=False), flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
