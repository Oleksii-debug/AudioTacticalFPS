"""Actual Windows keyboard/NVDA qualification for reviewed audio uploads.

Only authored synthetic PCM and fixture JSON are used. ASR follows the existing
numeric-loopback DirectTransport. The exact official ElevenLabs profile is kept;
its one reviewed voice-registration request uses an explicit profile-bound test
transport to the same owned peer. No vendor, ASR model or voice synthesis runs.
Portable admission, native consent semantics, speech/capture and bounded owned
shutdown reuse the current connections and research acceptance helpers.
"""
from argparse import ArgumentParser
from contextlib import ExitStack, closing
import ctypes
from email import policy
from email.parser import BytesParser
from hashlib import sha256
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
from io import BytesIO
import json
import math
import os
from pathlib import Path
import platform
import re
import sqlite3
import struct
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
import traceback
from uuid import uuid4
import wave


MODEL = 'native-synthetic-asr'
VOICE_NAME = 'Authorized synthetic voice'
ASR_NAME = 'Native ASR account'
CLONE_NAME = 'Native voice account'
OFFICIAL_VOICE_ENDPOINT = 'https://api.elevenlabs.io/v1'
ASR_RESULT = {'text': 'Synthetic native transcription result.'}
CLONE_RESULT = {'voice_id': 'native-fixture-voice', 'requires_verification': True}
ASR_RESPONSE = json.dumps(ASR_RESULT, separators=(',', ':')).encode('utf-8')
CLONE_RESPONSE = json.dumps(CLONE_RESULT, separators=(',', ':')).encode('utf-8')
RIGHTS = {
    'transcription': 'I am allowed to send the selected recordings to this provider for transcription. Continue to select recordings?',
    'voice_cloning': "I own this voice or have the speaker's permission to create a voice profile. I am allowed to send the selected recordings to this provider. Continue to select recordings?",
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def load_connections_support():
    path = Path(__file__).with_name('native_res14_connections_smoke.py')
    spec = importlib.util.spec_from_file_location('res14_audio_connections_support', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def synthetic_pcm():
    """An authored half-second tone, with no voice, recording or private metadata."""
    output = BytesIO()
    with wave.open(output, 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(16000)
        stream.writeframes(b''.join(struct.pack('<h', int(1800 * math.sin(2 * math.pi * 440 * i / 16000)))
                                   for i in range(8000)))
    return output.getvalue()


def validate_audio_request(path, headers, raw, sample, secret):
    """Independently parse the actual multipart bytes; no production wire helper."""
    require(path in ('/v1/audio/transcriptions', '/v1/voices/add'), 'Unexpected audio fixture route.')
    cloning = path == '/v1/voices/add'
    values = {key.lower(): value for key, value in headers.items()}
    credential_names = {'authorization', 'x-api-key', 'xi-api-key', 'x-goog-api-key', 'cookie'}
    credentials = {key: value for key, value in values.items() if key in credential_names}
    require(credentials == ({'xi-api-key': secret} if cloning else {}),
            'Unexpected audio fixture credentials.')
    content_type = values.get('content-type', '')
    require(type(content_type) is str and re.fullmatch(
        r'multipart/form-data; boundary=carr-audio-[0-9a-f]{48}', content_type),
        'Unexpected multipart content type.')
    require(type(raw) is bytes and 0 < len(raw) < 100000, 'Unexpected audio request size.')
    message = BytesParser(policy=policy.default).parsebytes(
        ('Content-Type: ' + content_type + '\r\nMIME-Version: 1.0\r\n\r\n').encode('ascii') + raw)
    require(message.is_multipart() and not message.defects, 'Malformed multipart audio request.')
    parts = list(message.iter_parts())
    expected = ([('name', VOICE_NAME), ('remove_background_noise', 'false')]
                if cloning else [('model', MODEL), ('response_format', 'json'), ('language', 'uk')])
    require(len(parts) == len(expected) + 1, 'Unexpected multipart field inventory.')
    for part, (name, value) in zip(parts[:-1], expected, strict=True):
        require(part.get_content_disposition() == 'form-data'
                and part.get_param('name', header='content-disposition') == name
                and part.get_filename() is None and not part.defects
                and part.get_payload(decode=True) == value.encode('utf-8'),
                'Multipart audio task metadata differs from the reviewed fixture.')
    audio = parts[-1]
    require(audio.get_content_disposition() == 'form-data'
            and audio.get_param('name', header='content-disposition') == ('files' if cloning else 'file')
            and audio.get_filename() == 'sample-001.wav' and audio.get_content_type() == 'audio/wav'
            and not audio.defects and audio.get_payload(decode=True) == sample,
            'Multipart audio bytes, generic upload name or field differ from the selected snapshot.')
    return 'voice_cloning' if cloning else 'transcription'


def require_voice_fixture_binding(profile, route, payload, headers, content_type, fingerprint,
                                  sample, secret, cancelled):
    require(profile.fingerprint == fingerprint and profile.provider == 'elevenlabs'
            and profile.endpoint == OFFICIAL_VOICE_ENDPOINT and profile.local is False
            and profile.model == 'instant-voice-cloning'
            and profile.capabilities == ('voice_cloning',),
            'Voice fixture refused an unbound profile or nonofficial endpoint.')
    require(route == '/voices/add' and not cancelled(), 'Voice fixture refused an unapproved or cancelled dispatch.')
    require(validate_audio_request('/v1' + route, {**headers, 'Content-Type': content_type},
                                   payload, sample, secret) == 'voice_cloning',
            'Voice fixture requires the exact reviewed voice request.')


class LocalAudioPeer:
    def __init__(self, sample, secret):
        self.sample, self.secret = sample, secret
        self.requests, self.errors, self.connections = [], [], []
        self.asr_fingerprint = self.voice_fingerprint = None
        peer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *_args):
                pass

            def do_POST(self):
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                    require(0 < length < 100000, 'Unexpected peer request length.')
                    raw = self.rfile.read(length)
                    capability = validate_audio_request(self.path, self.headers, raw, peer.sample, peer.secret)
                    require(not any(row['capability'] == capability for row in peer.requests),
                            'An audio request was dispatched more than once.')
                    response = CLONE_RESPONSE if capability == 'voice_cloning' else ASR_RESPONSE
                    peer.requests.append(dict(capability=capability, path=self.path,
                        request_sha256=sha256(raw).hexdigest(), bytes=len(raw),
                        selected_pcm_sha256=sha256(peer.sample).hexdigest(),
                        response_sha256=sha256(response).hexdigest(),
                        credential_kind='synthetic_owned_vault' if capability == 'voice_cloning' else 'none'))
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(response)))
                    self.send_header('Connection', 'close')
                    self.end_headers()
                    self.wfile.write(response)
                except BaseException:
                    peer.errors.append(traceback.format_exc())
                    self.close_connection = True

            def do_GET(self):
                peer.errors.append('Unapproved GET reached the audio peer.')
                self.send_error(405)

        class Server(ThreadingHTTPServer):
            daemon_threads = False
            block_on_close = True

            def get_request(self):
                connection, address = super().get_request()
                connection.settimeout(3)
                return connection, address

            def handle_error(self, _request, _address):
                peer.errors.append(traceback.format_exc())

        self.server = Server(('127.0.0.1', 0), Handler)
        self.port = self.server.server_address[1]
        self.endpoint = f'http://127.0.0.1:{self.port}/v1'
        self.thread = Thread(target=self.server.serve_forever, daemon=True)

    def start(self):
        self.thread.start()

    def audit(self, event, args):
        if event == 'socket.connect':
            address = args[1]
            allowed = type(address) is tuple and len(address) == 2 and address == ('127.0.0.1', self.port)
            self.connections.append({'allowed': allowed})
            require(allowed, 'Native audio acceptance refused an unowned destination.')
        elif event == 'socket.getaddrinfo':
            require(args[0] == '127.0.0.1' and args[1] == self.port,
                    'Native audio acceptance refused external name resolution.')

    def voice_post(self, profile, route, payload, headers, *, cancelled, content_type,
                   credential_expires_at=None):
        require(credential_expires_at is None, 'The fixture does not admit OAuth authority.')
        require_voice_fixture_binding(profile, route, payload, headers, content_type,
            self.voice_fingerprint, self.sample, self.secret, cancelled)
        # This explicit test-only boundary preserves the official production
        # profile. It never rewrites DNS, transport policy or provider endpoints.
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=3)
        try:
            connection.request('POST', '/v1' + route, body=payload,
                headers={**headers, 'Content-Type': content_type, 'Connection': 'close'})
            response = connection.getresponse()
            require(response.status == 200 and not cancelled(), 'The controlled audio peer did not complete.')
            raw = response.read(4097)
            require(raw == CLONE_RESPONSE, 'The controlled voice response changed.')
            return raw
        finally:
            connection.close()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        require(not self.thread.is_alive(), 'Owned audio HTTP peer did not stop.')


def ledger_rows(root):
    path = Path(root) / 'api-operations.sqlite'
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        return db.execute('SELECT estimate_micros,state,output_sha256 FROM operation ORDER BY rowid').fetchall()


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--nvda-receipt", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--language", choices=("en", "uk"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = {"status": "FAIL", "source_commit": args.source_commit,
              "language": args.language, "mode": "source", "checks": [], "failures": [],
              "application_build": "NOT_RUN", "application_install": "NOT_RUN",
              "physical_keyboard": "NOT_RUN", "manual_listening": "NOT_RUN",
              "external_provider": "NOT_RUN", "real_model_inference": "NOT_RUN",
              "voice_quality": "NOT_RUN", "audio_cases": {},
              "probe_sha256": sha256(Path(__file__).read_bytes()).hexdigest()}
    resources = ExitStack()
    support = native = process = capture = events_path = peer = frame = gui = None
    vault_profile = vault = None
    timers, actions, marks = [], [], {}
    state = {}
    try:
        require(sys.platform == "win32", "Actual Windows is required.")
        require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
                "Run the native probe with -I -B -X utf8.")
        connections = load_connections_support()
        research = connections.load_research_support()
        support = research.owned_source_support()
        receipt, runner_temp, executable = support.admit_owned_runtime(
            args.nvda_receipt, args.source_commit)
        endpoint = support.selected_render_endpoint(receipt)
        private = Path(resources.enter_context(TemporaryDirectory(
            prefix="res14-audio-native-", dir=runner_temp)))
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
        from carr_library.providers import ProfileStore, WindowsCredentialVault, ProviderError
        from carr_library.ui.desktop_app import DesktopFrame
        from carr_library.ui.api_connection_labels import UK
        from carr_library.ui.studio_dialog_language import accessible_caption
        tr = lambda value: UK.get(value, value) if args.language == "uk" else value
        report.update(python=sys.version, windows=platform.platform(), wx=wx.version(),
                      owned_support_sha256=sha256(Path(support.__file__).read_bytes()).hexdigest())
        from carr_library.providers import DirectTransport
        from carr_library.ui import api_connections
        from carr_library.ui.provider_audio_tasks import audio_completion_notice
        secret = 'res14-audio-synthetic-' + uuid4().hex
        sample_bytes = synthetic_pcm()
        sample_path = private / 'authored-synthetic-tone.wav'
        sample_path.write_bytes(sample_bytes)
        peer = LocalAudioPeer(sample_bytes, secret)
        peer.start()
        sys.addaudithook(peer.audit)
        library = LibraryApp(private / 'library')
        library.create_workspace('Synthetic audio task qualification')
        store = ProfileStore(library.root / 'api-connections.json')
        report['input_audio'] = dict(origin='authored_half_second_tone',
            sha256=sha256(sample_bytes).hexdigest(), bytes=len(sample_bytes),
            frames=8000, sample_rate=16000, channels=1, user_media=False)
        report['connections_helper_sha256'] = sha256(Path(connections.__file__).read_bytes()).hexdigest()
        report['voice_transport'] = 'Exact official-profile fixture to owned loopback; vendor network NOT_RUN'

        class FixtureTransport(DirectTransport):
            def post(self, profile, route, payload, headers, **options):
                if profile.capabilities == ('voice_cloning',):
                    return peer.voice_post(profile, route, payload, headers, **options)
                require(profile.fingerprint == peer.asr_fingerprint
                        and profile.endpoint == peer.endpoint and profile.local
                        and profile.capabilities == ('transcription',),
                        'Native ASR transport refused an unbound profile.')
                return super().post(profile, route, payload, headers, **options)

        original_controller = api_connections.ConnectionsController

        class FixtureController(original_controller):
            def __init__(self, root):
                super().__init__(root, transport=FixtureTransport())

        api_connections.ConnectionsController = FixtureController
        resources.callback(setattr, api_connections, 'ConnectionsController', original_controller)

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
            if state.get("failed"):
                return
            state["failed"] = True
            report["failures"].append(reason)
            reader = state.pop("reader", None)
            if reader is not None:
                reader.close(suppress_errors=True)
            for timer in timers:
                timer.Stop()
            # Native common dialogs need an actual owned Escape before the
            # wx outer loop can be asked to exit.
            try:
                hwnd = native.GetForegroundWindow()
                if hwnd and support.window_pid(native, hwnd) == os.getpid():
                    simulator.Char(wx.WXK_ESCAPE)
                for window in list(wx.GetTopLevelWindows()):
                    if isinstance(window, wx.Dialog) and window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
                outer = gui.GetMainLoop()
                if outer is not None:
                    outer.ScheduleExit()
            except BaseException:
                report["failures"].append(traceback.format_exc())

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

        def consent_controls(title):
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

        def type_ascii(value, *, secret=False):
            guard_foreground()
            require(value.isascii(), "Native keyboard fixture must be ASCII.")
            require(simulator.Text(value.encode("ascii")), "Windows rejected fixture typing.")
            actions.append({"typed_secret_sha256": sha256(value.encode()).hexdigest()} if secret else {"typed_ascii": value})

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

        def text_dialog(title, value, *, multiline=False):
            yield from wait(lambda: modal(title), "actual prompt: " + title)
            view = modal(title)
            edits = [w for w in children(view) if isinstance(w, wx.TextCtrl) and w.IsEditable()]
            require(len(edits) == 1, "Expected one actual editable prompt.")
            yield from tab_to(edits[0])
            press(ord("A"), wx.MOD_CONTROL)
            if value:
                type_ascii(value, secret=title == "API key")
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

        def choice(title, index=0, expected=None):
            yield from wait(lambda: modal(title), "actual choice: " + title)
            view = modal(title)
            lists = [w for w in children(view) if isinstance(w, wx.ListBox)]
            require(len(lists) == 1, "Expected one actual native choice list.")
            yield from tab_to(lists[0])
            press(wx.WXK_HOME)
            yield from tick("first native choice")
            for _ in range(index):
                press(wx.WXK_DOWN)
                yield from tick("next actual choice")
            check("exact permitted choice: " + title, lists[0].GetSelection() == index)
            if expected is not None:
                check("exact native audio adapter caption", lists[0].GetStringSelection() == tr(expected))
            press(wx.WXK_RETURN)
            yield from wait(lambda: not shown(view), "accepted choice: " + title)

        def file_dialog(title, path):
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

        def dispatch_snapshot():
            return len(peer.requests), len(peer.connections), ledger_rows(library.root)

        def no_dispatch(before, label, destination=None):
            check(label, dispatch_snapshot() == before and not peer.errors
                  and (destination is None or not destination.exists()))

        def choose_consent(title, affirmative):
            target = connections.consent_button(consent_controls(title), affirmative=affirmative)
            for _ in range(4):
                if native.GetFocus() == target:
                    break
                press(wx.WXK_TAB)
                yield from tick('Tab chooses actual consent')
            check('actual consent focus: ' + title, native.GetFocus() == target)
            press(wx.WXK_RETURN)
            yield from tick('Enter confirms native consent')

        def configure_audio(capability):
            cloning = capability == 'voice_cloning'
            yield from button(state['dialog'], '&Add profile')
            yield from choice('Provider adapter', 8 if cloning else 7,
                'ElevenLabs voice cloning (authorized recordings)' if cloning else
                'OpenAI-compatible speech recognition (reviewed audio upload)')
            yield from text_dialog('Connection profile', CLONE_NAME if cloning else ASR_NAME)
            if not cloning:
                yield from text_dialog('Connection profile', peer.endpoint)
                yield from text_dialog('Connection profile', MODEL)
                yield from choice('Network location')
            yield from text_dialog('API key', secret if cloning else '')
            yield from read_status(state['dialog'],
                'Profile saved. No credential test or generation request was sent.', capability + '-profile')
            selected = next(p for p in store.profiles() if p.name == (CLONE_NAME if cloning else ASR_NAME))
            require(selected.capabilities == (capability,), 'The native audio adapter saved the wrong capability.')
            if cloning:
                require(selected.endpoint == OFFICIAL_VOICE_ENDPOINT and not selected.local
                        and selected.model == 'instant-voice-cloning', 'The native voice profile was not pinned.')
                peer.voice_fingerprint = selected.fingerprint
            else:
                require(selected.local and selected.endpoint == peer.endpoint and not selected.credential_ref,
                        'The native ASR profile changed its reviewed local scope.')
                peer.asr_fingerprint = selected.fingerprint
            state[capability + '-profile'] = selected
            report['audio_cases'][capability] = dict(profile_id=selected.id,
                fingerprint=selected.fingerprint, adapter_choice=8 if cloning else 7)

        def select_profile(capability):
            dialog = state['dialog']
            selected = state[capability + '-profile']
            profiles = named(dialog, 'Saved provider accounts')
            index = next(i for i, p in enumerate(dialog.rows) if p.id == selected.id)
            yield from tab_to(profiles)
            press(wx.WXK_HOME)
            yield from tick('first saved audio profile')
            for _ in range(index):
                press(wx.WXK_DOWN)
                yield from tick('selected audio profile')
            check('exact saved audio profile: ' + capability, dialog.selected().fingerprint == selected.fingerprint)

        def rights_prompt(capability, label):
            mark(label)
            yield from button(state['dialog'], 'Run a re&viewed task')
            yield from choice('Task')
            title = 'Permission for selected recordings'
            yield from wait(lambda: window_text(native.GetForegroundWindow()) == tr(title),
                            'actual recording rights prompt')
            no = connections.consent_button(consent_controls(title), affirmative=False)
            check('recording rights default to No: ' + capability, native.GetFocus() == no)
            yield from wait(lambda: spoken(label, [tr(title), tr(RIGHTS[capability])]),
                            'NVDA announces recording permission: ' + capability, 20)
            report.setdefault('speech_assertions', []).append(dict(name=label,
                required_text=tr(RIGHTS[capability]), events=speech_rows(label)))

        def audio_selection(capability):
            yield from choose_consent('Permission for selected recordings', True)
            yield from file_dialog('Select permitted PCM WAV recordings', sample_path)
            if capability == 'voice_cloning':
                yield from text_dialog('Voice profile name', VOICE_NAME)
            else:
                yield from text_dialog('Recording language', 'uk')
            yield from text_dialog('Approved estimated cost', '0')
            yield from wait(lambda: window_text(native.GetForegroundWindow()) == tr('Choose a new result file'),
                            'actual result destination chooser')

        def final_review(capability, destination):
            yield from file_dialog('Choose a new result file', destination)
            title = 'Approve task data and estimated cost'
            yield from wait(lambda: window_text(native.GetForegroundWindow()) == tr(title),
                            'actual immutable audio task review')
            no = connections.consent_button(consent_controls(title), affirmative=False)
            check('exact audio task default is No: ' + capability, native.GetFocus() == no)

        def read_result(capability, destination):
            decoded = CLONE_RESULT if capability == 'voice_cloning' else ASR_RESULT
            expected = audio_completion_notice(dict(output=str(destination), audio_result=decoded),
                lambda value, **values: tr(value).format(**values))
            control = frame.status
            yield from wait(lambda: not frame.working and control.GetValue() == expected
                            and wx.Window.FindFocus() == control, 'actual audio result status and focus', 20)
            label = capability + '-result'
            mark(label)
            reader = research.NativeReadAll(wx, simulator, native.GetForegroundWindow, actions, control, expected)
            state['reader'] = reader
            phrases = ([tr('Provider verification required before use.'), CLONE_RESULT['voice_id']]
                       if capability == 'voice_cloning' else [ASR_RESULT['text']])
            try:
                yield from wait(lambda: reader() and spoken(label, phrases),
                                'NVDA reads actual audio result: ' + capability, 20)
                report.setdefault('speech_assertions', []).append(dict(name=label,
                    required_text=phrases, events=speech_rows(label)))
            finally:
                state.pop('reader', None)
                reader.close(suppress_errors=state.get('failed', False))
            check('exact localized result notice: ' + capability, control.GetValue() == expected)
            return expected

        def exercise_audio(capability):
            result = report['audio_cases'][capability]
            yield from select_profile(capability)
            before = dispatch_snapshot()
            yield from rights_prompt(capability, capability + '-rights-no')
            press(wx.WXK_RETURN)
            yield from wait(lambda: window_text(native.GetForegroundWindow()) == tr('AI and API connections'),
                            'rights refusal returns without audio selection')
            no_dispatch(before, 'rights No has no dispatch: ' + capability)
            result['rights_no'] = 'PASS'
            yield from rights_prompt(capability, capability + '-no-output-rights')
            yield from audio_selection(capability)
            press(wx.WXK_ESCAPE)
            yield from wait(lambda: window_text(native.GetForegroundWindow()) == tr('AI and API connections'),
                            'cancelled destination returns without dispatch')
            no_dispatch(before, 'missing output choice has no dispatch: ' + capability)
            result['output_cancel'] = 'PASS'
            refused = private / (capability + '-refused.json')
            yield from rights_prompt(capability, capability + '-final-no-rights')
            yield from audio_selection(capability)
            yield from final_review(capability, refused)
            no_dispatch(before, 'reviewing exact audio bytes has no dispatch: ' + capability, refused)
            press(wx.WXK_RETURN)
            yield from wait(lambda: window_text(native.GetForegroundWindow()) == tr('AI and API connections'),
                            'final No returns without dispatch')
            no_dispatch(before, 'final audio No has no dispatch: ' + capability, refused)
            result['final_no'] = 'PASS'
            accepted = private / (capability + '-accepted.json')
            yield from rights_prompt(capability, capability + '-accepted-rights')
            yield from audio_selection(capability)
            yield from final_review(capability, accepted)
            no_dispatch(before, 'approved task still awaits explicit Yes: ' + capability, accepted)
            yield from choose_consent('Approve task data and estimated cost', True)
            yield from wait(lambda: not frame.working and accepted.is_file(), 'actual audio JSON publication', 20)
            expected = CLONE_RESPONSE if capability == 'voice_cloning' else ASR_RESPONSE
            check('one exact audio request and JSON: ' + capability,
                accepted.read_bytes() == expected and len(peer.requests) == before[0] + 1
                and len(ledger_rows(library.root)) == len(before[2]) + 1 and not peer.errors)
            yield from read_result(capability, accepted)
            check('selected input remains exact after native upload', sample_path.read_bytes() == sample_bytes)
            result.update(approved='PASS', output_sha256=sha256(expected).hexdigest(),
                request=peer.requests[-1], no_automatic_retry=True,
                requires_verification=True if capability == 'voice_cloning' else None,
                speech_request_made=False)

        process, events_path, identity = research.start_nvda(executable.parent,
            output / "profile", output / "nvda.log", "espeak", event_reader=support.read_events,
            output_device=endpoint["endpoint_id"], ui_language=args.language)
        report["nvda"] = identity
        report["observer_sha256"] = sha256(Path(identity["observer_path"]).read_bytes()).hexdigest()
        capture = support.create_render_capture(receipt, output / "synthetic-audio-tasks-output.wav")
        capture.__enter__()
        support.record_capture_boundary(report, "start")
        frame = DesktopFrame(library, ui_language=args.language)
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        frame.status.SetFocus()  # One initial anchor; later actions are native keys.

        def sequence():
            nonlocal frame, vault, vault_profile
            yield from wait(lambda: not frame.working and native.GetForegroundWindow() == frame.GetHandle(),
                            'initial owned desktop foreground')
            yield from open_connections()
            check('audio profiles open without network', not peer.requests and not peer.connections)
            yield from configure_audio('transcription')
            check('ASR profile creation stays offline', not peer.requests and not peer.connections)
            yield from exercise_audio('transcription')
            yield from open_connections()
            baseline = dispatch_snapshot()
            yield from configure_audio('voice_cloning')
            no_dispatch(baseline, 'voice profile creation stays offline')
            vault_profile = state['voice_cloning-profile']
            vault = WindowsCredentialVault()
            require(vault.get(vault_profile.credential_ref, vault_profile.credential_binding) == secret,
                    'The native synthetic voice credential is not bound to its profile.')
            report['native_credential_vault'] = dict(roundtrip='PASS', material='synthetic_only')
            yield from exercise_audio('voice_cloning')
            operations = ledger_rows(library.root)
            check('exactly two settled audio operations', len(operations) == 2
                and all(row[:2] == (0, 'complete') for row in operations)
                and {row[2] for row in operations} == {sha256(ASR_RESPONSE).hexdigest(), sha256(CLONE_RESPONSE).hexdigest()})
            with closing(sqlite3.connect(library.root / 'api-operations.sqlite')) as db:
                dump = '\n'.join(db.iterdump())
            check('audio ledger excludes recordings transcripts and credentials', secret not in dump
                  and ASR_RESULT['text'] not in dump and VOICE_NAME not in dump
                  and str(sample_path) not in dump and sample_bytes.hex() not in dump)
            check('native network is confined to the owned peer', bool(peer.connections)
                  and all(row['allowed'] for row in peer.connections))
            report['provider_receipt'] = dict(operations=operations, peer_requests=peer.requests,
                local_connections=peer.connections, ledger_content_absent=True)
            require(gui.IsMainLoopRunning(), 'Reader shutdown requires the live native GUI dispatcher.')
            report['nvda_shutdown'] = {}
            future = frame.executor.submit(support.shutdown_owned_nvda, process, native, report['nvda_shutdown'])
            state['nvda_shutdown_future'] = future
            yield from wait(future.done, 'owned NVDA shutdown with native GUI dispatch', 27)
            future.result()
            check('owned NVDA exits normally under native dispatch', gui.IsMainLoopRunning()
                and report['nvda_shutdown']['status'] == 'PASS'
                and not report['nvda_shutdown']['forced_termination'] and process.returncode == 0)
            report['nvda_shutdown_dispatch'] = 'native_main_loop'
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            report['source_desktop_retirement'] = yield from connections.retire_desktop(wx, gui, frame, native)
            frame = None
            report['final_desktop_cleanup'] = 'PASS'
            report['status'] = 'PASS'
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
        timers.append(wx.CallLater(240000, fail, "Native audio-task acceptance exceeded 240 seconds."))
        try:
            gui.MainLoop()
        finally:
            driver.close()
            for timer in timers:
                timer.Stop()
        report["keyboard_events"] = actions
        report["product_module_sha256"] = support.module_origins("source", required_modules=(
            "bootstrap", "carr_library.application", "carr_library.providers",
            "carr_library.ui.desktop_app", "carr_library.ui.api_connections",
            "carr_library.provider_audio", "carr_library.ui.provider_audio_tasks"))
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
        if capture is not None:
            try:
                support.record_capture_boundary(report, "end")
                capture.__exit__(None, None, None)
                audio = report["loopback_render_audio"] = capture.evidence()
                require(capture.error is None and capture.packet_count >= 10
                        and capture.nonzero_packets >= 10 and capture.path.is_file(),
                        "Actual audio-task/NVDA did not produce bounded non-silent PCM.")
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
        # A spoken-status failure can occur after the native Add action saved
        # its credential but before sequence() captured the returned profile.
        # Recover only this isolated scenario's exact synthetic record.
        if vault_profile is None and 'store' in locals():
            try:
                candidates = [p for p in store.profiles() if p.name == CLONE_NAME
                    and p.endpoint == OFFICIAL_VOICE_ENDPOINT and p.capabilities == ('voice_cloning',)
                    and p.model == 'instant-voice-cloning' and p.credential_ref]
                require(len(candidates) <= 1, 'Owned synthetic voice credential identity is ambiguous.')
                if candidates:
                    vault_profile, vault = candidates[0], WindowsCredentialVault()
                    require(vault.get(vault_profile.credential_ref, vault_profile.credential_binding) == secret,
                            'Refusing cleanup of an unbound voice credential.')
                    report.setdefault('native_credential_vault', {'material': 'synthetic_only'})
            except BaseException:
                report['failures'].append(traceback.format_exc())
                vault_profile = None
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
        if 'secret' in locals() and secret in json.dumps(report, ensure_ascii=False):
            report['failures'].append('Synthetic credential leaked into the public native receipt.')
        if report["failures"]:
            report["status"] = "FAIL"
        (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)
                                            + "\n", encoding="utf-8")
        print(json.dumps({"status": report["status"], "checks": len(report["checks"]),
                          "failures": report["failures"]}, ensure_ascii=False), flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
