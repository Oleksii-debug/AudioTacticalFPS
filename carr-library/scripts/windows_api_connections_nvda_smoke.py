"""Ordinary API settings with actual Windows keys/NVDA and a local protocol peer.

The peer returns a fixed public synthetic response. This is native UI/provider
protocol acceptance, not model inference or a remote paid service qualification.
Only the owned disposable profile, local endpoint and temporary vault entry are
used. Shared research/NVDA probes and the application remain unchanged.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
import ctypes
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
import traceback
import uuid


REQUEST = 'Synthetic local API acceptance task.'
RESPONSE = 'Synthetic local result. No model inference was performed.'


def load_helper():
    path = Path(__file__).resolve().parents[1] / 'tests/ui/native_nvda_research_smoke.py'
    spec = importlib.util.spec_from_file_location('api_nvda_owned_helpers', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--nvda-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--ui-language', choices=('en', 'uk'), required=True)
    parser.add_argument('--owned-source-receipt', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = dict(status='FAIL', source_commit=args.source_commit, ui_language=args.ui_language,
                  provider_protocol='PUBLIC_SYNTHETIC_NUMERIC_LOOPBACK', real_model_inference='NOT_RUN',
                  paid_remote_requests='NOT_RUN', physical_keyboard='NOT_RUN', manual_listening='NOT_RUN',
                  application_build='NOT_RUN', application_install='NOT_RUN', checks=[], failures=[])
    stack = ExitStack()
    frame = gui = process = capture = events = native = support = server = None
    capture_started = False
    timers, calls, keys, speech_rows = [], [], [], []
    driver = None
    try:
        if sys.platform != 'win32':
            raise RuntimeError('Actual Windows is required.')
        helper = load_helper()
        support = helper.owned_source_support()
        receipt, runner_temp, executable = support.admit_owned_runtime(args.owned_source_receipt, args.source_commit)
        support.require(executable.parent == args.nvda_root.resolve(strict=True), 'Unexpected portable NVDA.')
        private = Path(stack.enter_context(TemporaryDirectory(prefix='api-native-', dir=runner_temp))).resolve()
        stack.enter_context(support.isolated_product_locations(private))
        report['application_identity'] = support.application_identity('source', require_uninstalled=True)
        report['initial_modules'] = helper.bind_owned_imports(support, 'source')
        native = support.native_functions()
        support.require_no_nvda(native)
        endpoint = support.selected_render_endpoint(receipt)
        report['selected_render_endpoint'] = endpoint
        report['owned_source_runtime'] = receipt
        import wx
        from carr_library.application import LibraryApp
        from carr_library.providers import ProviderProfile, ProfileStore, WindowsCredentialVault
        from carr_library.ui.api_connection_labels import UK
        from carr_library.ui.desktop_app import DesktopFrame

        def check(name, value):
            if not value:
                raise AssertionError(name)
            report['checks'].append(name)
            print('PASS: ' + name, flush=True)

        # A real native vault roundtrip with an owned, random target; never a
        # user's credential or an external provider token.
        vault = WindowsCredentialVault()
        reference = 'url-api-' + uuid.uuid4().hex
        binding = sha256(uuid.uuid4().bytes).hexdigest()
        secret = 'public-synthetic-vault-value'
        try:
            vault.put(reference, binding, secret)
            check('actual native vault roundtrip survives a fresh vault instance',
                  WindowsCredentialVault().get(reference, binding) == secret)
        finally:
            vault.delete(reference, binding)

        raw_response = json.dumps({'choices': [{'message': {'content': RESPONSE}}]}).encode()
        class Peer(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass
            def do_POST(self):
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length < 65536:
                    self.send_error(400)
                    return
                body = self.rfile.read(length)
                calls.append(dict(path=self.path, body=json.loads(body),
                                  authorization=self.headers.get('Authorization')))
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw_response)))
                self.end_headers()
                self.wfile.write(raw_response)

        server = ThreadingHTTPServer(('127.0.0.1', 0), Peer)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        library = LibraryApp(private / 'library')
        workspace = library.create_workspace('API native synthetic library')
        topic = library.create_topic(workspace, 'Offline topic')
        original = library.add_text(workspace, 'Offline original', 'Local original remains readable without providers.')
        source_before = library.assets.resolve(original['asset']).read_bytes()
        store = ProfileStore(library.root / 'api-connections.json')
        profile = ProviderProfile('native-local', 'Synthetic local peer', 'openai-compatible',
            f'http://127.0.0.1:{server.server_port}/v1', 'synthetic-no-inference', ('llm',), local=True)
        store.save(profile)
        profile_before = store.path.read_bytes()
        result_path = private / 'result.txt'
        check('opening and saving a local profile sends no request', calls == [])
        process, events, nvda_identity = helper.start_nvda(
            args.nvda_root.resolve(), output / 'profile', output / 'nvda.log', 'espeak',
            event_reader=support.read_events, output_device=endpoint['endpoint_id'] if endpoint else None,
            ui_language=args.ui_language)
        report['nvda'] = nvda_identity
        capture = support.create_render_capture(receipt, output / 'api-nvda-output.wav')
        capture.__enter__()
        capture_started = True
        support.record_capture_boundary(report, 'start')
        gui = wx.App(False)
        frame = DesktopFrame(library, ui_language=args.ui_language)
        frame._open_workspace(workspace, topic)
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        simulator = wx.UIActionSimulator()
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
        user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
        marks = {}
        language = args.ui_language
        def tr(message):
            return UK.get(message, message) if language == 'uk' else message
        def window_title():
            handle = user32.GetForegroundWindow()
            text = ctypes.create_unicode_buffer(2048)
            user32.GetWindowTextW(handle, text, len(text))
            return text.value
        def press(code, modifier=wx.MOD_NONE):
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
            if pid.value != os.getpid():
                raise RuntimeError('Refusing keyboard input outside the owned application process.')
            if not simulator.Char(code, modifier):
                raise RuntimeError('Windows refused the keyboard event.')
            keys.append(dict(key=code, modifier=modifier))
        def type_text(text):
            text.encode('ascii')
            press(ord('A'), wx.MOD_CONTROL)
            if not simulator.Text(text.encode('ascii')):
                raise RuntimeError('Windows refused typed fixture input.')
            keys.append(dict(typed_ascii=text))
        def modal(title):
            return next((w for w in wx.GetTopLevelWindows() if isinstance(w, wx.Dialog)
                         and w.IsShown() and w.GetTitle() == title), None)
        def named(window, name):
            pending, found = [window], []
            while pending:
                child = pending.pop()
                if child.GetName() == name:
                    found.append(child)
                pending.extend(child.GetChildren())
            if len(found) != 1:
                raise AssertionError((name, len(found)))
            return found[0]
        def wait(predicate, label, timeout=15):
            yield predicate, label, timeout
        def mark(name):
            marks[name] = len(support.read_events(events))
        def spoken(name, parts):
            rows = [r for r in support.read_events(events)[marks[name]:]
                    if r.get('kind') == 'synth_speech' and r.get('focus', {}).get('process_id') == os.getpid()]
            text = ' '.join(r['text'] for r in rows).casefold()
            if not all(p.casefold() in text for p in parts):
                return False
            speech_rows.append(dict(name=name, required=parts, sequences=[r['sequence'] for r in rows],
                                    actual_text=[r['text'] for r in rows]))
            return True
        def speak(name, parts):
            yield from wait(lambda: spoken(name, parts), 'actual NVDA eSpeak: ' + name)
        def open_settings():
            mark('settings menu')
            item_label = 'Підключення ШІ та API...' if language == 'uk' else 'AI and API connections...'
            indices = [i for i in range(frame.menu_bar.GetMenuCount())
                       if any(item.GetItemLabelText() == item_label for item in frame.menu_bar.GetMenu(i).GetMenuItems())]
            check('ordinary menu has one API connection command', len(indices) == 1)
            check('ordinary settings menu retains its E mnemonic',
                  '&e' in frame.menu_bar.GetMenuLabel(indices[0]).casefold())
            # Activate the menu bar first: Alt+E in the document panel belongs
            # to its Search mnemonic. F10 then E is the ordinary native route
            # to Settings and avoids both that collision and rapid arrow keys.
            press(wx.WXK_F10)
            yield from wait(lambda: any(r.get('kind') == 'focus' and r.get('process_id') == os.getpid()
                and r.get('role') == 'MENUITEM' and 'HASPOPUP' in r.get('states', [])
                for r in support.read_events(events)[marks['settings menu']:]),
                'native F10 gives the menu bar focus')
            mark('settings menu')
            press(ord('E'))
            yield from wait(lambda: any(r.get('kind') == 'focus' and r.get('process_id') == os.getpid()
                and r.get('name') == item_label for r in support.read_events(events)[marks['settings menu']:]),
                'native Settings menu exposes the exact API command')
            yield from speak('settings menu', ['Підключення' if language == 'uk' else 'connections'])
            mark('settings')
            press(wx.WXK_RETURN)
            yield from wait(lambda: modal(tr('AI and API connections')) is not None, 'ordinary keyboard opens API settings')
            dialog = modal(tr('AI and API connections'))
            saved = named(dialog, tr('Saved provider accounts'))
            check('saved provider label and scope stay literal', saved.GetCount() == 1 and profile.name in saved.GetString(0)
                  and profile.provider in saved.GetString(0) and tr('local service') in saved.GetString(0))
            saved.SetFocus()
            yield from speak('settings', ['Підключення' if language == 'uk' else 'connections', profile.name])
            check('opening and describing settings did not dispatch', calls == [])
        def enter_prompt(title, value):
            yield from wait(lambda: modal(tr(title)) is not None, 'native prompt: ' + title)
            dialog = modal(tr(title))
            yield from wait(lambda: isinstance(wx.Window.FindFocus(), wx.TextCtrl)
                and wx.GetTopLevelParent(wx.Window.FindFocus()) is dialog,
                'native prompt starts in its editable field: ' + title)
            text = wx.Window.FindFocus()
            type_text(value)
            yield from wait(lambda: text.GetValue() == value, 'native keyboard input delivered: ' + title)
            check('keyboard typed exact ' + title, text.GetValue() == value)
            press(wx.WXK_TAB)
            yield from wait(lambda: wx.Window.FindFocus() is dialog.FindWindow(wx.ID_OK),
                'native Tab reaches OK: ' + title)
            press(wx.WXK_SPACE)
            yield from wait(lambda: modal(tr(title)) is None, 'native prompt committed: ' + title)
        def reviewed_task(approve):
            dialog = modal(tr('AI and API connections'))
            mark('run')
            press(ord('V'), wx.MOD_ALT)
            yield from wait(lambda: modal(tr('Task')) is not None, 'reviewed task chooser opens')
            yield from speak('run', [tr('Task'), 'llm'])
            press(wx.WXK_RETURN)
            yield from enter_prompt('Task data', REQUEST)
            yield from enter_prompt('Approved estimated cost', '0')
            yield from wait(lambda: window_title() == tr('Choose a new result file'), 'native save chooser opens')
            # The pinned hosted Windows shell is English. Alt+N targets its
            # standard File name field; path input and Save use real keys.
            press(ord('N'), wx.MOD_ALT)
            type_text(str(result_path))
            press(wx.WXK_RETURN)
            yield from wait(lambda: window_title() == tr('Approve task data and estimated cost'), 'exact review prompt opens')
            mark('approval')
            if approve:
                press(wx.WXK_LEFT)
            else:
                press(wx.WXK_TAB)
                press(wx.WXK_TAB, wx.MOD_SHIFT)
            yield from speak('approval', ['Yes' if approve else 'No'])
            check('review still has no provider dispatch', calls == [] and not result_path.exists())
            if approve:
                press(ord('Y'), wx.MOD_ALT)
            else:
                press(wx.WXK_ESCAPE)
                yield from wait(lambda: modal(tr('AI and API connections')) is dialog and dialog.IsEnabled(),
                                'refused task returns to API settings')
                check('native task refusal sends no request or output', calls == [] and not result_path.exists())

        def sequence():
            yield from wait(lambda: not frame.working and frame.evidence is not None
                and user32.GetForegroundWindow() == frame.GetHandle(),
                'owned desktop finishes initial loading and has foreground')
            yield from open_settings()
            dialog = modal(tr('AI and API connections'))
            status = named(dialog, tr('Connection status'))
            check('native connection status is read only', not status.IsEditable())
            check('native status states that opening sends no request',
                  ('Відкриття цього вікна не надсилає запитів.' if language == 'uk' else
                   'No requests have been sent by opening this dialog.') in status.GetValue())
            mark('add')
            press(ord('A'), wx.MOD_ALT)
            yield from wait(lambda: modal(tr('Provider adapter')) is not None, 'native provider selector opens')
            yield from speak('add', [tr('Provider adapter')])
            press(wx.WXK_ESCAPE)
            yield from wait(lambda: modal(tr('Provider adapter')) is None, 'provider selector cancels')
            check('cancelling profile creation preserves exact stored bytes', store.path.read_bytes() == profile_before)
            yield from reviewed_task(False)
            yield from reviewed_task(True)
            yield from wait(lambda: result_path.is_file() and len(calls) == 1, 'approved local result is published', 30)
            yield from wait(lambda: 'result.txt' in frame.status.GetValue(), 'native completion appears in application status')
            check('normal UI saved exact synthetic response', result_path.read_bytes() == RESPONSE.encode())
            check('one exact local request and no authorization header', calls == [dict(path='/v1/chat/completions',
                body={'model': profile.model, 'messages': [{'role': 'user', 'content': REQUEST}], 'stream': False},
                authorization=None)])
            with sqlite3.connect(library.root / 'api-operations.sqlite') as db:
                rows = db.execute('SELECT estimate_micros,state,output_sha256 FROM operation').fetchall()
            check('single settled zero-cost ledger row binds actual wire response',
                  rows == [(0, 'complete', sha256(raw_response).hexdigest())])
            check('provider UI preserves original source and saved profiles',
                  library.assets.resolve(original['asset']).read_bytes() == source_before and store.path.read_bytes() == profile_before)
            check('offline alternative reads original without another provider call',
                  len(library.search(workspace, 'readable')) == 1 and len(calls) == 1)
            report.update(local_calls=calls, ledger=rows, result_sha256=sha256(result_path.read_bytes()).hexdigest(),
                          source_sha256=sha256(source_before).hexdigest(), profiles_sha256=sha256(profile_before).hexdigest())
            report['status'] = 'PASS'
            gui.ExitMainLoop()
            yield from ()

        def fail(reason):
            report['failures'].append(reason)
            report.update(keyboard_events=keys, speech_assertions=speech_rows)
            (output / 'incomplete-result.json').write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            print('FAIL: ' + reason, flush=True)
            for timer in timers:
                timer.Stop()
            try:
                # End the owned native menu loop as well as wx modal loops.
                # A menu is not a wx.Dialog and cannot be unwound by EndModal.
                pid = ctypes.c_ulong()
                user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
                if pid.value == os.getpid():
                    user32.EndMenu()
                press(wx.WXK_ESCAPE)
            except BaseException:
                report['failures'].append(traceback.format_exc())
            outer = gui.GetMainLoop()
            if outer is not None:
                outer.ScheduleExit()
            for dialog in wx.GetTopLevelWindows():
                if isinstance(dialog, wx.Dialog) and dialog.IsModal():
                    dialog.EndModal(wx.ID_CANCEL)
            gui.ExitMainLoop()

        driver, pending = sequence(), [None]
        def step():
            if report['failures'] or report['status'] == 'PASS':
                return
            try:
                if pending[0] is not None:
                    predicate, label, deadline = pending[0]
                    if predicate():
                        report['checks'].append(label)
                        pending[0] = None
                    elif monotonic() >= deadline:
                        raise TimeoutError(label)
                if pending[0] is None:
                    predicate, label, seconds = next(driver)
                    pending[0] = predicate, label, monotonic() + seconds
                timers.append(wx.CallLater(120, step))
            except StopIteration:
                if report['status'] != 'PASS':
                    fail('Native sequence ended without verdict.')
            except BaseException:
                fail(traceback.format_exc())
        timers.append(wx.CallLater(500, step))
        timers.append(wx.CallLater(180000, fail, 'API native route exceeded 180 seconds.'))
        gui.MainLoop()
        report['product_modules'] = support.module_origins('source', required_modules=(
            'bootstrap', 'carr_library.application', 'carr_library.ui.desktop_app',
            'carr_library.ui.api_connections', 'carr_library.providers'))
    except BaseException:
        report['failures'].append(traceback.format_exc())
    finally:
        report['keyboard_events'], report['speech_assertions'] = keys, speech_rows
        for timer in timers:
            timer.Stop()
        if driver is not None:
            driver.close()
        if frame is not None:
            try:
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                frame.Destroy()
                gui.Yield()
            except BaseException:
                report['failures'].append(traceback.format_exc())
        if capture is not None and capture_started:
            try:
                support.record_capture_boundary(report, 'end')
                capture.__exit__(None, None, None)
                report['loopback_render_audio'] = capture.evidence()
                support.require(capture.error is None and capture.packet_count >= 10 and capture.nonzero_packets >= 10,
                                'No actual non-silent NVDA render audio.')
            except BaseException:
                report['failures'].append(traceback.format_exc())
        if process is not None:
            try:
                support.finish_owned_reader(process, native, events, report, output, {})
                captured = support.read_events(events, complete=True)
                support.require(captured[-1]['kind'] == 'observer_stopped' and
                    all(row.get('pid') == process.pid for row in captured), 'Owned NVDA transcript incomplete.')
                support.validate_voice(captured[-1], args.ui_language)
                report['transcript_sha256'] = sha256(events.read_bytes()).hexdigest()
            except BaseException:
                report['failures'].append(traceback.format_exc())
        if server is not None:
            server.shutdown()
            server.server_close()
        try:
            stack.close()
        except BaseException:
            report['failures'].append(traceback.format_exc())
        if report['failures']:
            report['status'] = 'FAIL'
        (output / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(dict(status=report['status'], checks=len(report['checks']), failures=report['failures']),
                         ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
