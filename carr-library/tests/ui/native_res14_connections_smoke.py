"""Real Windows API-connections keyboard/NVDA acceptance on synthetic data.

This opt-in source-host probe uses the existing signed portable-NVDA admission,
private profile, eSpeak observer and bound WASAPI capture. It does not install
the application or contact an external service. The sole HTTP peer is owned by
this process on an ephemeral numeric loopback address. Physical keyboard,
human listening, inference quality and real remote accounts remain NOT_RUN.
"""
from argparse import ArgumentParser
from contextlib import ExitStack, closing
from copy import deepcopy
import ctypes
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import platform
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Thread, Timer
from time import monotonic, perf_counter_ns
from types import SimpleNamespace
import traceback
from uuid import uuid4


TEXT = "Exact native provider input remains local."
ANSWER = "Native provider output is complete."
MODEL = "native-synthetic-model"
FIRST = "Stored synthetic account"
ADDED = "Native local account"
EDITED = "Edited native local account"
PROVIDER_RESULT = ('Provider output saved: {output}. Recorded cost is an estimate; '
                   'actual billing was not supplied by the provider.')
JOURNEYS = {
    'preferences': ('native_provider_preferences_journey.py', 'run_preferences_journey'),
    'preferences_restore': ('native_provider_preference_recovery_journey.py', 'run_restored_preferences_journey'),
    'ocr': ('native_provider_ocr_journey.py', 'run_ocr_journey'),
    'merge': ('native_res12_merge_journey.py', 'run_merge_journey'),
    'stt': ('native_res14_stt_journey.py', 'run_stt_journey'),
}


def read_completed_result(context, control, expected, label, speech_parts):
    """Read an exact completed value with real keys inside one original wait.

    A status edit can already have focus while its worker finishes. SetFocus
    does not request another NVDA read in that case; use the existing owned
    native ReadAll gesture only after the complete expected value is present.
    """
    o, wx = context.o, context.wx
    reader, completed = None, False
    observed = {}

    def advance():
        nonlocal reader
        if reader is None:
            if control.GetValue() != expected or wx.Window.FindFocus() != control:
                return False
            owner = wx.GetTopLevelParent(control)
            o.require(owner is not None
                      and int(o.native.GetForegroundWindow()) == int(owner.GetHandle())
                      and o.support.window_pid(o.native, control.GetHandle()) == os.getpid(),
                      'The completed result is not the exact owned foreground control.')
            o.mark(label)
            reader = o.research.NativeReadAll(wx, o.simulator, o.native.GetForegroundWindow,
                                             o.actions, control, expected)
            context.state['reader'] = reader
        if not reader():
            return False
        rows = [row for row in o.speech_rows(label)
                if row.get('kind') == 'synth_speech' and row.get('synth') == 'espeak'
                and row.get('pid') == o.nvda_pid
                and row.get('focus', {}).get('process_id') == os.getpid()
                and row.get('focus', {}).get('window_handle') == int(control.GetHandle())]
        spoken = ' '.join(row['text'] for row in rows).casefold()
        if not all(part.casefold() in spoken for part in speech_parts):
            return False
        observed.update(name=label, events=rows, required_parts=list(speech_parts),
                        native_read_all=True, control_hwnd=int(control.GetHandle()),
                        control_value=expected, control_sha256=sha256(expected.encode('utf-8')).hexdigest())
        return True

    try:
        yield from o.wait(advance, 'actual NVDA completed result read: ' + label, 12)
        context.report.setdefault('speech_assertions', []).append(observed)
        completed = True
    finally:
        context.state.pop('reader', None)
        if reader is not None:
            reader.close(suppress_errors=not completed or context.state.get('failed', False))


class JourneyBudget:
    """Pause only the original budget; every added stage has its own hard cap."""
    def __init__(self, clock=monotonic):
        self.clock = clock
        self.remaining = 165.0
        self.started = clock()
        self.active = None
        self.completed = []

    def original_remaining(self):
        return self._original_remaining_at(self.clock())

    def _original_remaining_at(self, now):
        require(self.active is None, 'The original budget is paused during an added journey.')
        elapsed = now - self.started
        require(elapsed >= 0, 'The native journey clock moved backwards.')
        remaining = min(self.remaining, self.remaining - elapsed)
        require(remaining > 0, 'The original 165-second native budget is exhausted.')
        return remaining

    def begin(self, name):
        require(name in JOURNEYS and name not in self.completed and self.active is None,
                'The added native journey is duplicate, unknown or overlapping.')
        now = self.clock()
        self.remaining = self._original_remaining_at(now)
        self.started = now
        self.active = name

    def finish(self, name):
        require(self.active == name, 'The wrong native journey tried to release its budget.')
        now = self.clock()
        elapsed = now - self.started
        require(0 <= elapsed <= 165.0, 'The added native journey exceeded its 165-second budget.')
        self.active = None
        self.completed.append(name)
        self.started = now
        return {'seconds': elapsed, 'limit_seconds': 165,
                'original_remaining_seconds': self.remaining}


def load_journey(name):
    filename, function = JOURNEYS[name]
    path = Path(__file__).with_name(filename)
    spec = importlib.util.spec_from_file_location('res14_added_' + name, path)
    require(spec is not None and spec.loader is not None, 'The added native journey is missing.')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, function), sha256(path.read_bytes()).hexdigest()


def load_research_support():
    path = Path(__file__).with_name("native_nvda_research_smoke.py")
    spec = importlib.util.spec_from_file_location("res14_research_support", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def failed_retirement_exit(report, output):
    """Keep a failed native modal bounded even if observation or wx cleanup fails."""
    report['status'] = 'FAIL'
    try:
        report['failures'].append('Failed native probe could not complete owned retirement.')
        (output / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)
                                          + '\n', encoding='utf-8')
        print(json.dumps({'status': 'FAIL', 'failures': report['failures']}, ensure_ascii=False), flush=True)
    finally:
        os._exit(1)


def validate_request(path, headers, raw):
    """The controlled peer admits exactly the reviewed synthetic operation."""
    require(path == "/v1/chat/completions", "Unexpected native provider route.")
    require(not any(key.lower() in {"authorization", "x-api-key", "xi-api-key",
                                   "x-goog-api-key", "cookie"} for key in headers),
            "The local route transmitted credentials.")
    require(json.loads(raw) == {"model": MODEL, "messages": [
        {"role": "user", "content": TEXT}], "stream": False},
        "Native provider transmitted unapproved task data.")


class LocalPeer:
    def __init__(self):
        self.requests, self.errors, self.connections = [], [], []
        peer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args):
                pass

            def do_POST(self):
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    require(0 < length < 8192, "Unexpected peer request length.")
                    raw = self.rfile.read(length)
                    validate_request(self.path, self.headers, raw)
                    response = json.dumps({"choices": [{"message": {
                        "content": ANSWER}, "finish_reason": "stop"}]}).encode()
                    peer.requests.append({"path": self.path, "request_sha256":
                        sha256(raw).hexdigest(), "response_sha256": sha256(response).hexdigest(),
                        "bytes": len(raw), "credential_headers": False})
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(response)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(response)
                except BaseException:
                    peer.errors.append(traceback.format_exc())
                    self.close_connection = True

            def do_GET(self):
                peer.errors.append("Unapproved GET request reached the local peer.")
                self.send_error(405)

        class Server(ThreadingHTTPServer):
            daemon_threads = False
            block_on_close = True

            def get_request(self):
                connection, address = super().get_request()
                # server_close joins every owned request handler. A partial
                # local request must not keep that cleanup alive indefinitely.
                connection.settimeout(3)
                return connection, address

            def handle_error(self, _request, _address):
                peer.errors.append(traceback.format_exc())

        self.server = Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.endpoint = f"http://127.0.0.1:{self.port}/v1"
        self.thread = Thread(target=self.server.serve_forever, daemon=True)

    def start(self):
        self.thread.start()

    def audit(self, event, args):
        if event == "socket.connect":
            address = args[1]
            allowed = (type(address) is tuple and len(address) == 2
                       and address == ("127.0.0.1", self.port))
            self.connections.append({"allowed": allowed})
            require(allowed, "Native acceptance refused an unowned network destination.")
        elif event == "socket.getaddrinfo":
            require(args[0] == "127.0.0.1" and args[1] == self.port,
                    "Native acceptance refused external name resolution.")

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        require(not self.thread.is_alive(), "Owned local HTTP peer did not stop.")


def verify_export(path, before, secret):
    raw = Path(path).read_bytes()
    exported = json.loads(raw)
    require(exported == {"version": 1, "profiles": [
        {**row, "credential_ref": None} for row in before["profiles"]]},
        "Profile export changed settings or retained credential authority.")
    require(secret.encode() not in raw and all(
        not row.get("credential_ref") for row in exported["profiles"]),
        "Profile export retained a credential or reference.")
    return {"sha256": sha256(raw).hexdigest(), "profiles": len(exported["profiles"]),
            "usable_credentials": False}


def consent_button(rows, *, affirmative):
    """Admit an owned native semantic button, including observed zero IDs.

    Some wx/Windows TaskDialog versions expose ID zero for every native
    button. Its unique exact caption and owned/visible/enabled state remain
    mandatory; a contradictory nonzero ID is never accepted.
    """
    captions = {"Yes", "&Yes", "Так", "&Так"} if affirmative else {"No", "&No", "Ні", "&Ні"}
    identifiers = {0, 6, 5103} if affirmative else {0, 7, 5104}
    matches = [row for row in rows if row["caption"] in captions and row["class"].lower() == "button"
               and row["owned"] and row["visible"] and row["enabled"]]
    require(len(matches) == 1 and matches[0]["id"] in identifiers,
            "Native consent button is ambiguous, disabled, unowned or contradictory.")
    return matches[0]["hwnd"]


def retire_desktop(wx, gui, frame, native):
    """Prove the exact owned HWND is destroyed after the production Close."""
    hwnd = frame.GetHandle()
    require(hwnd and native.IsWindow(hwnd), "The source desktop has no live native HWND.")
    retired = {"destroyed": False}

    def observe_destroy(event):
        if event.GetEventObject() is frame:
            retired["destroyed"] = True
        event.Skip()

    frame.Bind(wx.EVT_WINDOW_DESTROY, observe_destroy)
    gui.SetTopWindow(None)
    require(frame.Close(), "The source desktop refused normal close.")
    progress = frame.operation_progress
    progress_closed = bool(progress.closed)
    progress_timer_stopped = not progress.timer.IsRunning()
    require(frame._closing and progress_closed and progress_timer_stopped,
            "The source desktop did not stop progress callbacks before destruction.")
    # wx can delete the C++ wrapper before dispatching a Python destroy
    # callback with the same object identity. The captured HWND is the
    # independent OS identity; a child callback or hidden window is insufficient.
    yield (lambda: not native.IsWindow(hwnd), "source desktop completed native retirement", 20)
    lifetime = {"source_destroyed": not bool(native.IsWindow(hwnd)),
                "source_hwnd": hwnd,
                "wx_destroy_identity_observed": retired["destroyed"],
                "progress_closed": progress_closed,
                "progress_timer_stopped": progress_timer_stopped,
                "main_loop_running": bool(gui.IsMainLoopRunning()),
                "exit_on_frame_delete": bool(gui.GetExitOnFrameDelete()),
                "initiation": "production_close_handler"}
    require(all(lifetime[key] for key in ("source_destroyed", "progress_closed",
                                         "progress_timer_stopped", "main_loop_running"))
            and not lifetime["exit_on_frame_delete"],
            "The source desktop did not finish bounded native retirement.")
    return lifetime


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--nvda-receipt", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--language", choices=("en", "uk"), required=True)
    parser.add_argument("--journeys", nargs='*', choices=tuple(JOURNEYS), default=[])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(len(args.journeys) == len(set(args.journeys)), 'Native journeys must be distinct.')
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = {"status": "FAIL", "source_commit": args.source_commit,
              "language": args.language, "mode": "source", "checks": [], "failures": [],
              "application_build": "NOT_RUN", "application_install": "NOT_RUN",
              "physical_keyboard": "NOT_RUN", "manual_listening": "NOT_RUN",
              "external_provider": "NOT_RUN", "real_model_inference": "NOT_RUN",
              "probe_sha256": sha256(Path(__file__).read_bytes()).hexdigest()}
    report['requested_journeys'] = args.journeys
    report['native_journeys'] = {}
    report['gui_budget_seconds'] = 165 * (1 + len(args.journeys))
    resources = ExitStack()
    support = native = process = capture = events_path = peer = frame = gui = None
    vault_profile = vault = None
    timers, actions, marks = [], [], {}
    state = {}
    failure_guard = None
    try:
        require(sys.platform == "win32", "Actual Windows is required.")
        require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
                "Run the native probe with -I -B -X utf8.")
        research = load_research_support()
        support = research.owned_source_support()
        receipt, runner_temp, executable = support.admit_owned_runtime(
            args.nvda_receipt, args.source_commit)
        endpoint = support.selected_render_endpoint(receipt)
        private = Path(resources.enter_context(TemporaryDirectory(
            prefix="res14-native-", dir=runner_temp)))
        resources.enter_context(support.isolated_product_locations(private))
        native = support.native_functions()
        native.GetFocus.restype = ctypes.c_void_p
        native.GetDlgCtrlID.argtypes = [ctypes.c_void_p]
        native.GetDlgCtrlID.restype = ctypes.c_int
        native.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
        native.GetWindowTextW.restype = ctypes.c_int
        native.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
        native.GetClassNameW.restype = ctypes.c_int
        native.IsWindow.argtypes = [ctypes.c_void_p]
        native.IsWindow.restype = ctypes.c_int
        native.IsWindowVisible.argtypes = [ctypes.c_void_p]
        native.IsWindowVisible.restype = ctypes.c_int
        native.IsWindowEnabled.argtypes = [ctypes.c_void_p]
        native.IsWindowEnabled.restype = ctypes.c_int
        native.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        native.GetAncestor.restype = ctypes.c_void_p
        native.IsChild.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        native.IsChild.restype = ctypes.c_int
        enum_callback = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t)
        native.EnumChildWindows.argtypes = [ctypes.c_void_p, enum_callback, ctypes.c_ssize_t]
        native.EnumChildWindows.restype = ctypes.c_int
        support.require_no_nvda(native)
        report.update(support.application_identity("source", require_uninstalled=True),
                      owned_source_runtime=receipt, selected_render_endpoint=endpoint,
                      product_pid=os.getpid(), owned_source_contract=True,
                      profile_isolation={key: os.environ[key] for key in ("APPDATA", "LOCALAPPDATA")})
        report["initial_product_module_sha256"] = research.bind_owned_imports(support, "source")
        import wx
        from carr_library.application import LibraryApp
        from carr_library.providers import ProfileStore, ProviderProfile, WindowsCredentialVault, ProviderError
        from carr_library.ui.desktop_app import DesktopFrame
        from carr_library.ui.api_connection_labels import UK
        from carr_library.ui.studio_dialog_language import accessible_caption
        tr = lambda value: UK.get(value, value) if args.language == "uk" else value
        report.update(python=sys.version, windows=platform.platform(), wx=wx.version(),
                      owned_support_sha256=sha256(Path(support.__file__).read_bytes()).hexdigest())
        peer = LocalPeer()
        peer.start()
        sys.addaudithook(peer.audit)
        library = LibraryApp(private / "library")
        workspace = library.create_workspace("Native optional local service")
        library.create_topic(workspace, "Synthetic local work")
        imported = library.add_text(workspace, "Offline synthetic original",
                                    "Offline library work remains available.", language="en")
        original_asset = library.assets.resolve(imported["asset"]).read_bytes()
        store = ProfileStore(library.root / "api-connections.json")
        secret = "res14-synthetic-" + uuid4().hex
        seeded = ProviderProfile(uuid4().hex, FIRST, "openai-compatible",
            "https://native.invalid/v1", MODEL, ("llm",), local=False)
        vault_profile = store.save(seeded, secret=secret)
        vault = WindowsCredentialVault()
        require(vault.get(vault_profile.credential_ref, vault_profile.credential_binding) == secret,
                "Actual Windows credential roundtrip failed.")
        require(WindowsCredentialVault().get(vault_profile.credential_ref,
                    vault_profile.credential_binding) == secret,
                "Reopened Windows credential identity failed.")
        report["native_credential_vault"] = {"roundtrip": "PASS", "reopened": "PASS",
                                             "material": "synthetic_only"}

        def checkpoint(stage):
            # Retain evidence if the native event loop exits before Python's
            # finally. A partial checkpoint never serves as a PASS verdict.
            report["last_stage"] = stage
            (output / "partial-result.json").write_text(json.dumps(
                {**report, "status": "IN_PROGRESS"}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        def check(name, condition):
            require(condition, name)
            report["checks"].append(name)
            checkpoint(name)
            print("PASS: " + name, flush=True)

        def fail(reason):
            nonlocal failure_guard
            if state.get("failed"):
                return
            state["failed"] = True
            report['status'] = 'FAIL'
            report["failures"].append(reason)
            # This independent failure-only timer must survive stopped wx
            # timers and remain armed until the final failed receipt is saved.
            failure_guard = Timer(5.0, failed_retirement_exit, args=(report, output))
            failure_guard.daemon = True
            try:
                failure_guard.start()
            except BaseException:
                report['failures'].append(traceback.format_exc())
                failed_retirement_exit(report, output)
                return
            try:
                reader = state.pop("reader", None)
                if reader is not None:
                    reader.close(suppress_errors=True)
                for timer in timers:
                    timer.Stop()
            except BaseException:
                report['failures'].append(traceback.format_exc())
            # Native common dialogs need an actual owned Escape before the
            # wx outer loop can be asked to exit.
            try:
                hwnd = native.GetForegroundWindow()
                if hwnd and support.window_pid(native, hwnd) == os.getpid():
                    simulator.Char(wx.WXK_ESCAPE)
                for window in list(wx.GetTopLevelWindows()):
                    if isinstance(window, wx.Dialog) and window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
            except BaseException:
                report["failures"].append(traceback.format_exc())
            finally:
                try:
                    outer = gui.GetMainLoop()
                    if outer is not None:
                        outer.ScheduleExit()
                except BaseException:
                    report['failures'].append(traceback.format_exc())

        class ProbeApp(wx.App):
            def OnExceptionInMainLoop(self):
                fail(traceback.format_exc())
                return False

        gui = ProbeApp(False)
        gui.SetExitOnFrameDelete(False)
        simulator = wx.UIActionSimulator()

        def window_text(hwnd):
            buffer = ctypes.create_unicode_buffer(2048)
            native.GetWindowTextW(hwnd, buffer, len(buffer))
            return buffer.value

        def guard_foreground():
            hwnd = native.GetForegroundWindow()
            require(hwnd and support.window_pid(native, hwnd) == os.getpid(),
                    "The application does not own actual foreground input.")
            return hwnd

        def consent_controls(title="Approve task data and estimated cost"):
            owner = guard_foreground()
            require(window_text(owner) == tr(title),
                    "Foreground is not the expected task consent.")
            rows = []

            @enum_callback
            def visit(hwnd, _unused):
                kind = ctypes.create_unicode_buffer(256)
                native.GetClassNameW(hwnd, kind, len(kind))
                if kind.value.lower() == "button":
                    rows.append({"hwnd": int(hwnd), "id": native.GetDlgCtrlID(hwnd),
                        "caption": window_text(hwnd), "class": kind.value,
                        "owned": support.window_pid(native, hwnd) == os.getpid()
                                 and native.GetAncestor(hwnd, 2) == owner,
                        "visible": bool(native.IsWindowVisible(hwnd)),
                        "enabled": bool(native.IsWindowEnabled(hwnd))})
                return True

            native.EnumChildWindows(owner, visit, 0)
            report.setdefault("native_consent_observations", []).append(rows)
            return rows

        def press(key, modifiers=wx.MOD_NONE):
            hwnd = guard_foreground()
            require(simulator.Char(key, modifiers), "Windows rejected a keyboard event.")
            actions.append({"key": key, "modifiers": modifiers, "foreground": int(hwnd)})

        def type_ascii(value):
            guard_foreground()
            require(value.isascii(), "Native keyboard fixture must be ASCII.")
            require(simulator.Text(value.encode("ascii")), "Windows rejected fixture typing.")
            actions.append({"typed_ascii": value})

        def wait(predicate, label, timeout=12):
            yield predicate, label, timeout

        def tick(label="native key dispatch"):
            yield from wait(lambda: True, label)

        def modal(title):
            return next((w for w in wx.GetTopLevelWindows() if isinstance(w, wx.Dialog)
                         and w.IsShown() and w.GetTitle() == tr(title)), None)

        def shown(view):
            try:
                return view.IsShown()
            except RuntimeError:
                # The production finally block destroys each completed modal.
                return False

        def children(window):
            for child in window.GetChildren():
                yield child
                yield from children(child)

        def named(window, name):
            matches = [w for w in children(window) if w.GetName() == tr(name)]
            require(len(matches) == 1, "Missing or ambiguous actual control: " + name)
            return matches[0]

        def tab_to(control):
            for _ in range(24):
                if int(native.GetFocus() or 0) == int(control.GetHandle()):
                    return
                press(wx.WXK_TAB)
                yield from tick("Tab focuses actual control")
            raise AssertionError("Tab could not reach " + control.GetName())

        def button(dialog, label):
            caption = accessible_caption(tr(label))
            matches = [w for w in children(dialog) if isinstance(w, wx.Button)
                       and w.GetName() == caption]
            require(len(matches) == 1, "Ambiguous actual button: " + caption)
            yield from tab_to(matches[0])
            press(wx.WXK_RETURN)
            yield from tick("Enter activates actual " + caption)

        def mark(name):
            marks[name] = len(support.read_events(events_path))

        def speech_rows(name):
            return [r for r in support.read_events(events_path)[marks[name]:]
                    if r["kind"] == "synth_speech"
                    and r.get("focus", {}).get("process_id") == os.getpid()]

        def spoken(name, parts):
            value = " ".join(r["text"] for r in speech_rows(name)).casefold()
            return all(part.casefold() in value for part in parts)

        def read_status(dialog, expected, label):
            control = named(dialog, "Connection status")
            yield from wait(lambda: wx.Window.FindFocus() == control,
                            "production status receives focus: " + label)
            check("exact status: " + label, control.GetValue() == tr(expected))
            mark(label)
            reader = research.NativeReadAll(wx, simulator, native.GetForegroundWindow,
                                            actions, control, tr(expected))
            state["reader"] = reader
            try:
                yield from wait(lambda: reader() and spoken(label, [tr(expected)]),
                                "actual NVDA status speech: " + label)
                report.setdefault("speech_assertions", []).append({"name": label,
                    "required_text": tr(expected), "events": speech_rows(label)})
            finally:
                state.pop("reader", None)
                reader.close(suppress_errors=state.get("failed", False))

        def read_result(output_path, label):
            expected = tr(PROVIDER_RESULT).format(output=str(output_path))
            parts = ['Provider output saved' if args.language == 'en'
                     else 'Результат постачальника збережено']
            context = SimpleNamespace(o=o, wx=wx, state=state, report=report)
            yield from read_completed_result(context, frame.status, expected, label, parts)

        def text_dialog(title, value, *, multiline=False):
            yield from wait(lambda: modal(title), "actual prompt: " + title)
            view = modal(title)
            edits = [w for w in children(view) if isinstance(w, wx.TextCtrl) and w.IsEditable()]
            require(len(edits) == 1, "Expected one actual editable prompt.")
            yield from tab_to(edits[0])
            press(ord("A"), wx.MOD_CONTROL)
            if value:
                type_ascii(value)
            else:
                press(wx.WXK_BACK)
            yield from tick("typed exact prompt")
            check("exact prompt value: " + title, edits[0].GetValue() == value)
            if multiline:
                ok = view.FindWindow(wx.ID_OK)
                require(ok is not None, "Missing native task OK.")
                yield from tab_to(ok)
            press(wx.WXK_RETURN)
            yield from wait(lambda: not shown(view), "accepted prompt: " + title)

        def choice(title):
            yield from wait(lambda: modal(title), "actual choice: " + title)
            view = modal(title)
            lists = [w for w in children(view) if isinstance(w, wx.ListBox)]
            require(len(lists) == 1, "Expected one actual native choice list.")
            yield from tab_to(lists[0])
            press(wx.WXK_HOME)
            yield from tick("first native choice")
            check("first permitted choice: " + title, lists[0].GetSelection() == 0)
            press(wx.WXK_RETURN)
            yield from wait(lambda: not shown(view), "accepted choice: " + title)

        def file_dialog(title, path, *, before_accept=None):
            yield from wait(lambda: window_text(native.GetForegroundWindow()) == tr(title),
                            "actual common file dialog: " + title)
            # Windows' standard File name access key selects the real field;
            # no SetPath, control mutation, dialog substitution or handler call.
            press(ord("N"), wx.MOD_ALT)
            yield from tick("native file-name access key")
            press(ord("A"), wx.MOD_CONTROL)
            type_ascii(str(path))
            yield from tick("actual destination keyboard entry")
            require(window_text(native.GetFocus()) == str(path),
                    "The native file-name field did not receive the exact path.")
            if before_accept is not None:
                before_accept()
            press(wx.WXK_RETURN)
            yield from wait(lambda: window_text(native.GetForegroundWindow()) != tr(title),
                            "accepted actual file destination")

        def open_connections():
            target = "AI and API connections..." if args.language == "en" else "Підключення ШІ та API..."
            matches = []
            for menu_index in range(frame.menu_bar.GetMenuCount()):
                menu = frame.menu_bar.GetMenu(menu_index)
                for item_index, item in enumerate(menu.GetMenuItems()):
                    if item.GetItemLabelText() == target:
                        matches.append((menu_index, item_index))
            require(len(matches) == 1, "Actual connection menu route must be unique.")
            menu_index, item_index = matches[0]
            press(wx.WXK_F10)
            yield from tick("enter actual menu bar")
            press(wx.WXK_HOME)
            for _ in range(menu_index):
                press(wx.WXK_RIGHT)
                yield from tick("navigate actual menu")
            press(wx.WXK_DOWN)
            yield from tick("open actual menu")
            press(wx.WXK_HOME)
            for _ in range(item_index):
                press(wx.WXK_DOWN)
                yield from tick("navigate actual menu item")
            mark("connections-open")
            press(wx.WXK_RETURN)
            yield from wait(lambda: modal("AI and API connections"), "keyboard opens production connections")
            yield from wait(lambda: spoken("connections-open", [tr("AI and API connections")]),
                            "NVDA announces actual connections dialog")
            report.setdefault("speech_assertions", []).append({"name": "connections-open",
                "required_text": tr("AI and API connections"), "events": speech_rows("connections-open")})
            state["dialog"] = modal("AI and API connections")

        def configure(name):
            yield from choice("Provider adapter")
            yield from text_dialog("Connection profile", name)
            yield from text_dialog("Connection profile", peer.endpoint)
            yield from text_dialog("Connection profile", MODEL)
            yield from choice("Network location")
            yield from text_dialog("API key", "")

        def select_local(dialog):
            profiles = named(dialog, "Saved provider accounts")
            yield from tab_to(profiles)
            press(wx.WXK_END)
            yield from tick("select local saved profile with keyboard")
            check("local stable profile selected", dialog.selected().id == state["local_id"])

        def task_dialogs(path):
            yield from button(state["dialog"], "Run a re&viewed task")
            yield from choice("Task")
            yield from text_dialog("Task data", TEXT, multiline=True)
            yield from text_dialog("Approved estimated cost", "0")
            yield from file_dialog("Choose a new result file", path)
            title = tr("Approve task data and estimated cost")
            yield from wait(lambda: window_text(native.GetForegroundWindow()) == title,
                            "actual exact-task consent dialog")
            # Require the actual default focus, not just wx.NO_DEFAULT in
            # source. Zero-ID TaskDialog children still need exact semantics.
            state["consent_no"] = consent_button(consent_controls(), affirmative=False)
            check("native consent defaults to No", native.GetFocus() == state["consent_no"])
            check("consent still has zero HTTP requests", not peer.requests)

        process, events_path, identity = research.start_nvda(executable.parent,
            output / "profile", output / "nvda.log", "espeak", event_reader=support.read_events,
            output_device=endpoint["endpoint_id"], ui_language=args.language)
        report["nvda"] = identity
        report["observer_sha256"] = sha256(Path(identity["observer_path"]).read_bytes()).hexdigest()
        capture = support.create_render_capture(receipt, output / "synthetic-connections-output.wav")
        capture.__enter__()
        support.record_capture_boundary(report, "start")
        frame = DesktopFrame(library, ui_language=args.language)
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        frame.status.SetFocus()  # One initial anchor; later actions are native keys.

        review_boundaries = {}
        consent_observer = None
        if args.journeys:
            path = Path(__file__).with_name('native_res14_provider_translation_smoke.py')
            spec = importlib.util.spec_from_file_location('res14_shared_consent_observer', path)
            consent_observer = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(consent_observer)
            report['consent_observer_sha256'] = sha256(path.read_bytes()).hexdigest()

        def review_mark(name):
            review_boundaries[name] = consent_observer.confirmation_event_mark(
                support.read_events(events_path), perf_counter_ns())

        def review_disclosure(name, title, parts, target):
            hwnd = int(guard_foreground())
            require(window_text(hwnd) == title, 'The exact task consent lost native foreground.')
            if target:
                require(target['owned_hwnd'] == hwnd, 'The task consent HWND changed.')
            rows = support.read_events(events_path)
            evidence = consent_observer.paired_confirmation_speech_evidence(rows, review_boundaries[name],
                native=native, dialog_hwnd=hwnd, observer_pid=process.pid, process_id=os.getpid(),
                required=[title, *parts])
            if evidence is None:
                return False
            accepted = {row['sequence'] for row in evidence['audible_events']}
            target.update(owned_hwnd=hwnd, observation=evidence,
                          events=[row for row in rows if row['sequence'] in accepted])
            return True

        o = SimpleNamespace(require=require, check=check, press=press, type_ascii=type_ascii,
            wait=wait, tick=tick, modal=modal, shown=shown, children=children, named=named,
            tab_to=tab_to, button=button, tr=tr, mark=mark, spoken=spoken, speech_rows=speech_rows,
            native=native, simulator=simulator, guard_foreground=guard_foreground,
            open_connections=open_connections, configure=configure, read_status=read_status,
            read_result=read_result,
            text_dialog=text_dialog, file_dialog=file_dialog, choice=choice,
            consent_controls=consent_controls, consent_button=consent_button,
            research=research, support=support, events_path=events_path, actions=actions,
            window_text=window_text, nvda_pid=process.pid, review_mark=review_mark,
            review_disclosure=review_disclosure)

        def finish_capture(owned_capture, target):
            support.record_capture_boundary(target, 'end')
            owned_capture.__exit__(None, None, None)
            audio = owned_capture.evidence()
            require(owned_capture.error is None and owned_capture.packet_count >= 10
                    and owned_capture.nonzero_packets >= 10 and owned_capture.path.is_file()
                    and audio['status'] == 'PASS', 'A bounded native stage lacks actual non-silent PCM.')
            target['loopback_render_audio'] = audio

        def stop_capture(target):
            nonlocal capture
            require(capture is not None, 'The current native capture is missing.')
            owned_capture, capture = capture, None
            future = frame.executor.submit(finish_capture, owned_capture, target)
            state['capture_stop_future'] = future
            yield from wait(future.done, 'owned bounded native audio capture closes', 20)
            future.result()
            state.pop('capture_stop_future', None)

        def added_journey(name):
            nonlocal capture, original_timer
            original_timer.Stop()
            budget.begin(name)
            limit = wx.CallLater(165000, fail, 'Added native journey exceeded 165 seconds: ' + name)
            timers.append(limit)
            stage = report['native_journeys'][name] = {'status': 'FAIL'}
            before = len(report['checks'])
            source_root, hwnd = frame.library.root, frame.GetHandle()
            try:
                runner, digest = load_journey(name)
                stage['helper_sha256'] = digest
                capture = support.create_render_capture(receipt, output / ('synthetic-' + name + '-output.wav'))
                state['active_capture_report'] = stage
                future = frame.executor.submit(capture.__enter__)
                state['capture_start_future'] = future
                yield from wait(future.done, 'added native stage owns actual audio capture', 20)
                future.result()
                state.pop('capture_start_future', None)
                support.record_capture_boundary(stage, 'start')
                context = SimpleNamespace(wx=wx, o=o, frame=frame, library=frame.library,
                    peer=peer, state=state, report=report, destination=private,
                    text=TEXT, answer=ANSWER)
                result = yield from runner(context)
                require(type(result) is dict and result.get('status') == 'PASS'
                        and result.get('actual_native_keys') is True and result.get('owned_nvda') is True,
                        'The added native journey did not return a complete explicit receipt.')
                require(frame.GetHandle() == hwnd and frame.library.root == source_root
                        and not frame.working and native.IsWindow(hwnd),
                        'The added journey did not return the same live restored desktop and library.')
                yield from stop_capture(stage)
                state.pop('active_capture_report', None)
                stage.update(status='PASS', result=result, checks_added=len(report['checks']) - before,
                             timing=budget.finish(name), same_desktop_hwnd=hwnd,
                             restored_library_returned=True)
            finally:
                limit.Stop()
            original_timer = wx.CallLater(max(0, int(budget.original_remaining() * 1000)),
                fail, 'The original native connections acceptance exhausted its remaining 165-second budget.')
            timers.append(original_timer)

        def sequence():
            nonlocal frame
            yield from wait(lambda: not frame.working and native.GetForegroundWindow() == frame.GetHandle(),
                            "initial owned desktop foreground")
            yield from open_connections()
            dialog = state["dialog"]
            check("opening optional connections sends no request", not peer.requests)
            yield from button(dialog, "&Add profile")
            yield from configure(ADDED)
            yield from read_status(dialog,
                "Profile saved. No credential test or generation request was sent.", "new profile")
            local = next(p for p in store.profiles() if p.name == ADDED)
            state["local_id"] = local.id
            check("new second profile retains native selection", dialog.selected().id == local.id)
            check("adding a profile remains offline", not peer.requests and not peer.connections)
            yield from button(dialog, "&Edit profile")
            yield from configure(EDITED)
            yield from read_status(dialog,
                "Profile saved. No credential test or generation request was sent.", "edited profile")
            check("editing preserves selected stable identity", dialog.selected().id == local.id
                  and dialog.selected().name == EDITED and len(store.profiles()) == 2)
            export_path = private / "profiles-export.json"
            before_raw = store.path.read_bytes()
            before = json.loads(before_raw)
            yield from button(dialog, "E&xport profiles")
            yield from file_dialog("Export profiles without API keys", export_path)
            yield from read_status(dialog,
                "Profiles exported without keys or credential references. Reconnect on the destination computer.",
                "profile export")
            report["profile_export"] = verify_export(export_path, before, secret)
            check("export leaves stored profiles byte-identical", store.path.read_bytes() == before_raw)
            yield from button(dialog, "Cl&ose")
            yield from wait(lambda: modal("AI and API connections") is None, "native connections close")
            check("offline alternative needs no provider request", not peer.requests and not peer.connections)
            # Reopen through the actual menu and production persistence, not a
            # retained Dialog instance or replacement controller.
            yield from open_connections()
            dialog = state["dialog"]
            check("profiles survive close and native reopen", store.path.read_bytes() == before_raw)
            yield from select_local(dialog)
            yield from button(dialog, "Run a re&viewed task")
            yield from wait(lambda: modal("Task"), "actual task cancellation prompt")
            press(wx.WXK_ESCAPE)
            yield from wait(lambda: modal("Task") is None, "Escape cancels actual task")
            check("cancelled task has no transmission or ledger", not peer.requests
                  and not (library.root / "api-operations.sqlite").exists())
            refused = private / "refused.txt"
            yield from task_dialogs(refused)
            press(wx.WXK_RETURN)  # Actual default No.
            yield from wait(lambda: window_text(native.GetForegroundWindow()) == tr("AI and API connections"),
                            "default-No returns to connections")
            check("default refusal publishes no output or ledger", not refused.exists()
                  and not peer.requests and not (library.root / "api-operations.sqlite").exists())
            accepted = private / "accepted.txt"
            yield from task_dialogs(accepted)
            yes = consent_button(consent_controls(), affirmative=True)
            for _ in range(4):
                if native.GetFocus() == yes:
                    break
                press(wx.WXK_TAB)
                yield from tick("keyboard selects native explicit Yes")
            check("explicit Yes owns actual keyboard focus", native.GetFocus() == yes)
            mark("provider-result")
            press(wx.WXK_RETURN)
            yield from wait(lambda: not frame.working and accepted.is_file(), "approved local result publication", 20)
            check("one exact accepted result", accepted.read_bytes() == ANSWER.encode()
                  and len(peer.requests) == 1 and not peer.errors)
            yield from read_result(accepted, 'provider-result')
            ledger = library.root / "api-operations.sqlite"
            with closing(sqlite3.connect(ledger)) as db:
                operations = db.execute("SELECT estimate_micros,state,output_sha256 FROM operation").fetchall()
                dump = "\n".join(db.iterdump())
            check("native zero-budget operation settles exactly once", len(operations) == 1
                  and operations[0] == (0, "complete", peer.requests[0]["response_sha256"]))
            check("ledger does not retain task text or credentials", TEXT not in dump
                  and ANSWER not in dump and secret not in dump)
            check("network is confined to the owned numeric loopback peer",
                  bool(peer.connections) and all(c["allowed"] for c in peer.connections))
            report["provider_receipt"] = {"operations": operations, "peer_requests": deepcopy(peer.requests),
                "local_connections": deepcopy(peer.connections), "task_sha256": sha256(TEXT.encode()).hexdigest(),
                "output_sha256": sha256(accepted.read_bytes()).hexdigest(), "ledger_text_absent": True}
            source_settings = store.path.read_bytes()
            source_ledger = ledger.read_bytes()

            def restore_local_library():
                from carr_library.library_backup import restore_backup, verify_backup
                archive = private / "ordinary-backup"
                manifest = library.backup(archive)
                verify_backup(archive, manifest)
                target = restore_backup(archive, private / "restored-library", manifest)
                recovered = LibraryApp(target)
                require(recovered.assets.resolve(imported["asset"]).read_bytes() == original_asset,
                        "Restored offline original changed.")
                require(not (target / "api-connections.json").exists()
                        and not (target / "api-operations.sqlite").exists(),
                        "Restore copied provider credentials or approval authority.")
                require(store.path.read_bytes() == source_settings and ledger.read_bytes() == source_ledger,
                        "Restore changed the original settings or settled ledger.")
                return recovered, manifest

            report["backup_restore_initiation"] = "application_api"
            future = frame.executor.submit(restore_local_library)
            yield from wait(future.done, "actual independent library backup and restore", 20)
            recovered, manifest = future.result()
            check("restored offline search remains available", len(recovered.search(workspace, "Offline")) == 1)
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            checkpoint("retiring source through the production close handler")
            report["source_desktop_retirement"] = yield from retire_desktop(wx, gui, frame, native)
            frame = None
            check("source native close stopped progress callbacks and completed destruction",
                  report["source_desktop_retirement"]["source_destroyed"])
            frame = DesktopFrame(recovered, ui_language=args.language)
            gui.SetTopWindow(frame)
            frame.Show()
            frame.Raise()
            frame.status.SetFocus()  # Fresh app instance's initial focus anchor.
            yield from wait(lambda: not frame.working and native.GetForegroundWindow() == frame.GetHandle(),
                            "restored desktop owns native foreground")
            yield from open_connections()
            restored_dialog = state["dialog"]
            status = named(restored_dialog, "Connection status")
            yield from tab_to(status)
            yield from read_status(restored_dialog,
                "No profiles. Local voices and local music do not require API keys.", "restored local-only settings")
            check("actual restored connection list contains no usable approvals",
                  not restored_dialog.rows and not (recovered.root / "api-connections.json").exists()
                  and not (recovered.root / "api-operations.sqlite").exists())
            check("restored offline route sends no additional provider request", len(peer.requests) == 1)
            report["restored_offline_route"] = {"status": "PASS", "manifest_sha256": manifest,
                "original_sha256": sha256(original_asset).hexdigest(), "profiles_copied": False,
                "approvals_copied": False, "source_ledger_unchanged": True,
                "actual_reopened_dialog": True, "additional_requests": 0}
            yield from button(restored_dialog, "Cl&ose")
            yield from wait(lambda: modal("AI and API connections") is None, "restored settings close")
            if args.journeys:
                # Preserve the original 180-second capture cap. Each added
                # bounded stage opens its own identical owned-endpoint capture.
                # The original remaining GUI budget is unchanged while paused.
                yield from stop_capture(report)
                for name in args.journeys:
                    yield from added_journey(name)
            # NVDA's UIA/COM shutdown can still call the native application.
            # Keep its GUI dispatcher alive while the unchanged owned-reader
            # helper performs its original bounded wait on our existing worker.
            require(gui.IsMainLoopRunning(), "Reader shutdown requires the live native GUI dispatcher.")
            report["nvda_shutdown"] = {}
            future = frame.executor.submit(support.shutdown_owned_nvda,
                process, native, report["nvda_shutdown"])
            state["nvda_shutdown_future"] = future
            yield from wait(future.done, "owned NVDA shutdown with native GUI dispatch", 27)
            future.result()
            check("owned NVDA exits normally while native GUI dispatch remains active",
                  gui.IsMainLoopRunning() and report["nvda_shutdown"]["status"] == "PASS"
                  and not report["nvda_shutdown"]["forced_termination"] and process.returncode == 0)
            report["nvda_shutdown_dispatch"] = "native_main_loop"
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            # Retire the last accessibility server after the owned reader exits,
            # while wx still dispatches messages. A later one-shot Yield does
            # not prove the restored native window's destruction.
            report["restored_desktop_retirement"] = yield from retire_desktop(wx, gui, frame, native)
            frame = None
            report["final_desktop_cleanup"] = "PASS"
            report['original_budget_remaining_seconds'] = budget.original_remaining()
            report['original_checks'] = len(report['checks']) - sum(
                row['checks_added'] for row in report['native_journeys'].values())
            report["status"] = "PASS"
            gui.ExitMainLoop()

        driver, pending = sequence(), [None]

        def step():
            if state.get("failed") or report["status"] == "PASS":
                return
            try:
                if pending[0] is not None:
                    predicate, label, deadline = pending[0]
                    if predicate():
                        report["checks"].append(label)
                        pending[0] = None
                    elif monotonic() >= deadline:
                        raise TimeoutError(label)
                if pending[0] is None:
                    predicate, label, seconds = next(driver)
                    pending[0] = predicate, label, monotonic() + seconds
                timers.append(wx.CallLater(100, step))
            except StopIteration:
                if report["status"] != "PASS":
                    fail("Native scenario ended without its acceptance verdict.")
            except BaseException:
                fail(traceback.format_exc())

        timers.append(wx.CallLater(300, step))
        budget = JourneyBudget()
        gui_started = monotonic()
        original_timer = wx.CallLater(165000, fail, "Native connections acceptance exceeded 165 seconds.")
        timers.append(original_timer)
        if args.journeys:
            timers.append(wx.CallLater(report['gui_budget_seconds'] * 1000, fail,
                'The aggregate original and added native stage budgets are exhausted.'))
        try:
            gui.MainLoop()
        finally:
            driver.close()
            for timer in timers:
                timer.Stop()
        report['gui_elapsed_seconds'] = monotonic() - gui_started
        require(report['gui_elapsed_seconds'] <= report['gui_budget_seconds'],
                'The aggregate native GUI exceeded its original and explicit added budgets.')
        report["keyboard_events"] = actions
        report["product_module_sha256"] = support.module_origins("source", required_modules=(
            "bootstrap", "carr_library.application", "carr_library.providers",
            "carr_library.ui.desktop_app", "carr_library.ui.api_connections"))
    except BaseException:
        report["failures"].append(traceback.format_exc())
    finally:
        if frame is not None:
            try:
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                # Closing through EVT_CLOSE retires the production progress
                # timer; raw Destroy bypasses that lifetime boundary.
                require(frame.Close(force=True), "The final desktop refused owned cleanup.")
                require(frame.operation_progress.closed
                        and not frame.operation_progress.timer.IsRunning(),
                        "Final desktop progress callbacks remained active.")
                if gui is not None:
                    gui.Yield()
                report["final_desktop_cleanup"] = "PASS"
            except BaseException:
                report["failures"].append(traceback.format_exc())
        for key in ('capture_start_future', 'capture_stop_future'):
            future = state.get(key)
            if future is not None:
                try:
                    future.result(timeout=20)
                except BaseException:
                    report['failures'].append(traceback.format_exc())
        if capture is not None:
            try:
                audio_target = state.get('active_capture_report', report)
                support.record_capture_boundary(audio_target, "end")
                capture.__exit__(None, None, None)
                audio = audio_target["loopback_render_audio"] = capture.evidence()
                require(capture.error is None and capture.packet_count >= 10
                        and capture.nonzero_packets >= 10 and capture.path.is_file(),
                        "Actual connections/NVDA did not produce bounded non-silent PCM.")
                require(audio["status"] == "PASS", "Bound native audio did not pass.")
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if process is not None:
            try:
                future = state.get("nvda_shutdown_future")
                if future is None:
                    report["nvda_shutdown"] = {}
                    support.shutdown_owned_nvda(process, native, report["nvda_shutdown"])
                else:
                    # The normal route already closed the exact owned reader
                    # while the original GUI loop could service its COM calls.
                    future.result()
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
                require(rows and rows[-1]["kind"] == "observer_stopped"
                        and all(row.get("pid") == process.pid for row in rows),
                        "Owned NVDA transcript identity or completion differs.")
                require(rows[-1]["configured_output_device"] == endpoint["endpoint_id"],
                        "NVDA changed its selected output endpoint.")
                support.validate_voice(rows[-1], args.language)
                report["transcript_sha256"] = sha256(events_path.read_bytes()).hexdigest()
                report["transcript_records"] = len(rows)
                require(any(row["kind"] == "focus" and row.get("process_id") == os.getpid()
                            for row in rows), "NVDA observed no actual application focus.")
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if peer is not None:
            try:
                peer.close()
                require(not peer.errors, "Owned HTTP peer recorded a protocol error.")
                report["local_peer_cleanup"] = "PASS"
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if vault is not None and vault_profile is not None:
            try:
                vault.delete(vault_profile.credential_ref, vault_profile.credential_binding)
                try:
                    vault.get(vault_profile.credential_ref, vault_profile.credential_binding)
                except ProviderError:
                    report["native_credential_vault"]["owned_record_cleanup"] = "PASS"
                else:
                    raise AssertionError("Owned synthetic credential was not removed.")
            except BaseException:
                report["failures"].append(traceback.format_exc())
        try:
            if support is not None:
                support.application_identity("source", require_uninstalled=True)
        except BaseException:
            report["failures"].append(traceback.format_exc())
        finally:
            try:
                resources.close()
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if report["failures"]:
            report["status"] = "FAIL"
        (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)
                                            + "\n", encoding="utf-8")
        print(json.dumps({"status": report["status"], "checks": len(report["checks"]),
                          "failures": report["failures"]}, ensure_ascii=False), flush=True)
        if failure_guard is not None:
            failure_guard.cancel()
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
