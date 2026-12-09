"""Owned Windows source/native provider approval and restored offline journey.

Uses real pinned Qwen weights, the unmodified provider transport and real native
dialogs. Only public synthetic text is sent to the explicitly owned loopback
service. Remote/paid providers and linguistic or human listening acceptance are
outside this probe. Every keyboard input is guarded by the foreground PID.
"""
from argparse import ArgumentParser
from contextlib import ExitStack, closing
import ctypes
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import traceback


SCHEMA = 'resonance-native-api-connections/1'
PUBLIC_TEXT = 'Reply with a short sentence about railway libraries.'
ORIGINAL = 'Railway libraries preserve public research sources. Український оригінал.'
PROFILE_NAME = 'Owned local Qwen synthetic account'


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def record(path, value):
    raw = (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    require(len(raw) <= 8 * 1024**2, 'Probe record exceeds its bound.')
    pending = path.with_name(path.name + '.pending')
    require(not path.exists(), 'Probe record already exists.')
    with pending.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.link(pending, path)
    pending.unlink()


def read_record(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 8 * 1024**2,
            'Probe record is missing, linked or oversized.')
    value = json.loads(path.read_bytes())
    require(type(value) is dict, 'Probe record must be an object.')
    return value


def inventory(root):
    return {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in sorted(root.rglob('*')) if path.is_file()}


def support_modules(args):
    research = module(Path(__file__).with_name('native_nvda_research_smoke.py'), 'api_nvda_research')
    support = research.owned_source_support()
    receipt, runner_temp, executable = support.admit_owned_runtime(args.owned_source_receipt,
                                                                   args.source_commit)
    research.bind_owned_imports(support, 'source')
    setup = module(support.CHECKOUT / 'packaging/setup_local_model.py', 'api_owned_qwen_setup')
    return research, support, receipt, runner_temp, executable, setup


def owned_member(process, pid):
    """Retain and independently verify a live member of this exact private job."""
    from ctypes import wintypes
    require(sys.platform == 'win32' and type(pid) is int and pid > 0 and process.poll() is None,
            'Owned Windows worker is not live.')
    process._capture_members(monotonic() + 5)
    handle = process._members.get(pid)
    require(handle, 'Challenged worker is absent from the exact owned job.')
    belongs = wintypes.BOOL()
    require(process._api.IsProcessInJob(handle, process._job, ctypes.byref(belongs)) and belongs.value,
            'Retained worker handle is outside the exact owned job.')
    require(process._api.WaitForSingleObject(handle, 0) == 0x102, 'Owned worker has already exited.')
    process._verified_members.add(pid)
    return dict(pid=pid, launcher_pid=process.pid, ownership='LIVE_VERIFIED_PRIVATE_JOB_MEMBER')


def consent_button(rows, *, affirmative):
    """Use the exact native caption/owner; observed TaskDialog IDs can be zero."""
    captions = {'Yes', '&Yes', 'Так', '&Так'} if affirmative else {'No', '&No', 'Ні', '&Ні'}
    identifiers = {0, 6, 5103} if affirmative else {0, 7, 5104}
    matches = [row for row in rows if row['caption'] in captions and row['class'].lower() == 'button'
               and row['owned'] and row['visible'] and row['enabled']]
    require(len(matches) == 1 and matches[0]['id'] in identifiers,
            'Native consent button is ambiguous, disabled, unowned or contradictory.')
    return matches[0]['hwnd']


class NativeKeys:
    """Foreground ownership helper shared in design with native desktop recovery."""
    def __init__(self, wx, actions):
        from ctypes import wintypes
        self.wx, self.actions, self.simulator = wx, actions, wx.UIActionSimulator()
        self.native = ctypes.WinDLL('user32', use_last_error=True)
        self.native.GetForegroundWindow.restype = wintypes.HWND
        self.native.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.native.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.native.GetDlgCtrlID.argtypes = [wintypes.HWND]
        self.native.GetDlgCtrlID.restype = ctypes.c_int
        for name in ('IsWindowVisible', 'IsWindowEnabled'):
            fn = getattr(self.native, name)
            fn.argtypes = [wintypes.HWND]
            fn.restype = wintypes.BOOL
        self.native.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.native.GetWindowTextW.restype = ctypes.c_int
        self.native.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.native.GetClassNameW.restype = ctypes.c_int
        class GUIThreadInfo(ctypes.Structure):
            _fields_ = [('cbSize', wintypes.DWORD), ('flags', wintypes.DWORD),
                        *[(key, wintypes.HWND) for key in ('active', 'focus', 'capture', 'menu', 'move', 'caret')],
                        ('rcCaret', wintypes.RECT)]
        self.GUIThreadInfo = GUIThreadInfo
        self.native.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUIThreadInfo)]
        self.native.GetGUIThreadInfo.restype = wintypes.BOOL

    def foreground(self):
        from ctypes import wintypes
        hwnd = self.native.GetForegroundWindow()
        pid = wintypes.DWORD()
        thread = self.native.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        require(hwnd and pid.value == os.getpid(), 'Foreign window owns input; no key sent.')
        return hwnd, thread

    def focus(self):
        _, thread = self.foreground()
        info = self.GUIThreadInfo()
        info.cbSize = ctypes.sizeof(info)
        require(self.native.GetGUIThreadInfo(thread, ctypes.byref(info)), 'Native focus observation failed.')
        return info.focus

    def text(self, hwnd, kind=False):
        buffer = ctypes.create_unicode_buffer(4096)
        reader = self.native.GetClassNameW if kind else self.native.GetWindowTextW
        reader(hwnd, buffer, len(buffer))
        return buffer.value

    def press(self, code, modifiers=0):
        hwnd, _ = self.foreground()
        require(self.simulator.Char(code, modifiers), 'Windows refused the keyboard event.')
        self.actions.append(dict(key=code, modifiers=modifiers, foreground=int(hwnd), pid=os.getpid()))

    def type(self, value):
        self.foreground()
        require(type(value) is str and value and value.isascii() and len(value) <= 2048
                and not any(c in value for c in '\r\n\x00'), 'Only bounded synthetic ASCII is typed.')
        require(self.simulator.Text(value.encode('ascii')), 'Windows refused the synthetic text.')
        self.actions.append(dict(typed_ascii=value, pid=os.getpid()))

    def buttons(self, parent):
        from ctypes import wintypes
        require(self.foreground()[0] == parent, 'The observed consent no longer owns foreground input.')
        rows, errors = [], []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def observe(hwnd, unused):
            try:
                require(len(rows) < 128, 'Native consent controls exceed the observation bound.')
                pid = wintypes.DWORD()
                self.native.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                rows.append(dict(hwnd=int(hwnd), id=self.native.GetDlgCtrlID(hwnd),
                    caption=self.text(hwnd), **{'class': self.text(hwnd, kind=True)},
                    owned=pid.value == os.getpid(), visible=bool(self.native.IsWindowVisible(hwnd)),
                    enabled=bool(self.native.IsWindowEnabled(hwnd))))
                return True
            except BaseException as error:
                errors.append(str(error))
                return False
        callback = callback_type(observe)
        self.native.EnumChildWindows.argtypes = [wintypes.HWND, callback_type, wintypes.LPARAM]
        self.native.EnumChildWindows.restype = wintypes.BOOL
        self.native.EnumChildWindows(parent, callback, 0)
        require(not errors and self.foreground()[0] == parent,
                'Owned consent observation failed or lost its native foreground.')
        return rows


def native_worker(args):
    research, support, receipt, runner_temp, executable, setup = support_modules(args)
    import wx
    from carr_library import providers
    from carr_library.application import LibraryApp
    from carr_library.audio.capture_process import stop_owned_process
    from carr_library.ui.api_connection_labels import UK
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.studio_dialog_language import accessible_caption
    prepared = read_record(args.fixture)
    require(prepared['schema'] == SCHEMA and prepared['source_commit'] == args.source_commit,
            'Fixture source identity differs.')
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    online = args.native_worker == 'online'
    root = Path(prepared['original_root'] if online else prepared['restored_root'])
    report = dict(schema=SCHEMA, status='FAIL', phase=args.native_worker, ui_language=args.ui_language,
                  source_commit=args.source_commit, product_pid=os.getpid(), worker_parent_pid=os.getppid(), checks=[], failures=[],
                  keyboard_events=[], speech_assertions=[], provider_calls=[],
                  application_build='NOT_RUN', application_install='NOT_RUN',
                  manual_listening='NOT_RUN', linguistic_quality='NOT_REVIEWED',
                  paid_remote_requests='NOT_RUN', mode='source', speech_output='espeak')
    record(output / 'worker-ready.json', dict(schema=SCHEMA, pid=os.getpid(), parent_pid=os.getppid(),
           source_commit=args.source_commit, challenge=args.challenge))
    process = frame = gui = keys = capture = sampler = events_path = shutdown_future = None
    capture_started = False
    timers, pending = [], [None]
    endpoint = support.selected_render_endpoint(receipt)
    original_post, original_get = providers.DirectTransport.post, providers.DirectTransport.get
    resources = ExitStack()
    try:
        private = Path(resources.enter_context(TemporaryDirectory(prefix='res14-native-', dir=runner_temp)))
        resources.enter_context(support.isolated_product_locations(private))
        report.update(support.application_identity('source', require_uninstalled=True),
                      owned_source_contract=True, selected_render_endpoint=endpoint,
                      owned_source_runtime=receipt, probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest())
        native = support.native_functions()
        support.require_no_nvda(native)
        # A passive observer delegates every admitted request to the original
        # implementation. It cannot provide a model response or approve a task.
        def observed_post(transport, profile, route, payload, headers, **options):
            row = dict(method='POST', endpoint=profile.endpoint, route=route,
                       request_sha256=sha256(payload).hexdigest(), local=profile.local)
            report['provider_calls'].append(row)
            require(online and profile.local and profile.provider == 'openai-compatible'
                    and profile.endpoint == setup.ENDPOINT + '/v1' and route == '/chat/completions'
                    and not headers, 'Native journey attempted a non-owned provider request.')
            body = json.loads(payload)
            require(body['messages'] == [{'role': 'user', 'content': PUBLIC_TEXT}],
                    'Approved payload differs from the native synthetic input.')
            raw = original_post(transport, profile, route, payload, headers, **options)
            row['response_sha256'] = sha256(raw).hexdigest()
            (output / 'actual-local-llm-response.json').write_bytes(raw)
            return raw
        def observed_get(*unused, **options):
            report['provider_calls'].append(dict(method='GET', unexpected=True))
            raise AssertionError('Opening/reopening connection settings sent an unapproved GET.')
        providers.DirectTransport.post, providers.DirectTransport.get = observed_post, observed_get
        def fail(reason):
            if report['failures']:
                return
            report['failures'].append(reason)
            print('NATIVE_FAILURE: ' + reason, flush=True)
            for timer in timers:
                timer.Stop()
            # A native TaskDialog has its own modal loop and need not be a wx
            # top-level object. Escape only our exact foreground process before
            # asking the outer wx loop to exit; never type into a foreign app.
            try:
                hwnd = native.GetForegroundWindow()
                if keys is not None and hwnd and support.window_pid(native, hwnd) == os.getpid():
                    keys.press(wx.WXK_ESCAPE)
            except BaseException:
                report['failures'].append('Owned modal keyboard cleanup: ' + traceback.format_exc())
            for window in list(wx.GetTopLevelWindows()):
                try:
                    if isinstance(window, wx.Dialog) and window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
                except BaseException:
                    report['failures'].append('Owned wx modal cleanup: ' + traceback.format_exc())
            outer = gui.GetMainLoop()
            if outer:
                outer.ScheduleExit()
        class ProbeApp(wx.App):
            def OnExceptionInMainLoop(self):
                fail(traceback.format_exc())
                return False
        gui = ProbeApp(False)
        keys = NativeKeys(wx, report['keyboard_events'])
        t = lambda english: UK.get(english, english) if args.ui_language == 'uk' else english
        def wait(predicate, label, seconds=15):
            yield predicate, label, seconds
        def tick():
            yield from wait(lambda: True, 'native keyboard delivery', 2)
        def check(label, condition):
            require(condition, label)
            report['checks'].append(label)
        def descendants(window):
            for child in window.GetChildren():
                yield child
                yield from descendants(child)
        def modal(title):
            return next((w for w in wx.GetTopLevelWindows() if isinstance(w, wx.Dialog)
                         and w.IsShown() and w.IsModal() and w.GetTitle() == t(title)), None)
        def focus(target):
            for _ in range(35):
                if wx.Window.FindFocus() is target:
                    return
                keys.press(wx.WXK_TAB)
                yield from tick()
            raise AssertionError('Native Tab did not reach the observed control: ' + target.GetName())
        def button(dialog, caption):
            found = [w for w in descendants(dialog) if isinstance(w, wx.Button)
                     and w.GetName() == accessible_caption(t(caption))]
            require(len(found) == 1, 'Expected exactly one observed button: ' + caption)
            yield from focus(found[0])
            keys.press(wx.WXK_SPACE)
            yield from tick()
        def speak(control, target, label):
            yield from focus(control)
            start = len(support.read_events(events_path))
            reader = support.NativeReadAll(wx, keys.simulator, keys.native.GetForegroundWindow,
                                           report['keyboard_events'], control, target, True)
            state = {}
            def heard():
                rows = [r for r in support.read_events(events_path)[start:]
                        if r['kind'] == 'synth_speech' and r.get('pid') == process.pid
                        and r.get('focus', {}).get('process_id') == os.getpid()]
                if target.casefold() in ' '.join(r['text'] for r in rows).casefold():
                    state['rows'] = rows
                    return True
                return False
            done = False
            try:
                yield from wait(lambda: reader() and heard(), 'actual NVDA: ' + label, 12)
                report['speech_assertions'].append(dict(name=label, required_text=target,
                    sequences=[r['sequence'] for r in state['rows']], actual_text=[r['text'] for r in state['rows']]))
                done = True
            finally:
                reader.close(suppress_errors=not done)
        def open_connections():
            bar = frame.GetMenuBar()
            matches = []
            for menu_index in range(bar.GetMenuCount()):
                rows = [i for i in bar.GetMenu(menu_index).GetMenuItems() if not i.IsSeparator() and i.IsEnabled()]
                for item_index, item in enumerate(rows):
                    if 'API' in item.GetItemLabelText():
                        matches.append((menu_index, item_index))
            require(len(matches) == 1, 'Ordinary settings menu has no unique API Connections command.')
            menu_index, item_index = matches[0]
            keys.press(wx.WXK_F10)
            yield from tick()
            keys.press(wx.WXK_HOME)
            yield from tick()
            for _ in range(menu_index):
                keys.press(wx.WXK_RIGHT)
                yield from tick()
            keys.press(wx.WXK_DOWN)
            yield from tick()
            keys.press(wx.WXK_HOME)
            yield from tick()
            for _ in range(item_index):
                keys.press(wx.WXK_DOWN)
                yield from tick()
            keys.press(wx.WXK_RETURN)
            yield from wait(lambda: modal('AI and API connections'), 'ordinary API Connections menu')
        def choice(title):
            yield from wait(lambda: modal(title), 'native choice: ' + title)
            dialog = modal(title)
            rows = [w for w in descendants(dialog) if isinstance(w, wx.ListBox)]
            require(len(rows) == 1, 'Expected one native choice list.')
            yield from focus(rows[0])
            keys.press(wx.WXK_HOME)
            yield from tick()
            yield from focus(dialog.FindWindow(wx.ID_OK))
            keys.press(wx.WXK_SPACE)
            yield from tick()
        def prompt(title, value):
            yield from wait(lambda: modal(title), 'native prompt: ' + title)
            dialog = modal(title)
            controls = [w for w in descendants(dialog) if isinstance(w, wx.TextCtrl)]
            require(len(controls) == 1, 'Expected one native text entry.')
            yield from focus(controls[0])
            keys.press(ord('A'), wx.MOD_CONTROL)
            if value:
                keys.type(value)
            else:
                keys.press(wx.WXK_BACK)
            yield from wait(lambda: controls[0].GetValue() == value, 'exact native typed value')
            yield from focus(dialog.FindWindow(wx.ID_OK))
            keys.press(wx.WXK_SPACE)
            yield from tick()
        def save_dialog(title, destination):
            yield from wait(lambda: keys.text(keys.foreground()[0]) == t(title), 'native save dialog: ' + title)
            hwnd, _ = keys.foreground()
            keys.press(ord('N'), wx.MOD_ALT)
            yield from tick()
            require(keys.text(keys.focus(), kind=True).casefold() == 'edit', 'Native filename edit is not focused.')
            keys.press(ord('A'), wx.MOD_CONTROL)
            keys.type(str(destination))
            yield from tick()
            require(keys.text(keys.focus()) == str(destination), 'Native filename differs.')
            keys.press(wx.WXK_RETURN)
            yield from wait(lambda: keys.native.GetForegroundWindow() != hwnd, 'native save dialog closes')
        def reviewed_task(destination, approve):
            speech_start = len(support.read_events(events_path))
            yield from button(modal('AI and API connections'), 'Run a re&viewed task')
            yield from choice('Task')
            yield from prompt('Task data', PUBLIC_TEXT)
            yield from prompt('Approved estimated cost', '0')
            yield from save_dialog('Choose a new result file', destination)
            title = t('Approve task data and estimated cost')
            yield from wait(lambda: keys.text(keys.foreground()[0]) == title, 'real native task consent')
            hwnd, _ = keys.foreground()
            observed_buttons = keys.buttons(hwnd)
            no_button = consent_button(observed_buttons, affirmative=False)
            yes_button = consent_button(observed_buttons, affirmative=True)
            require(keys.focus() == no_button,
                    'Native task consent must initially focus No.')
            report.setdefault('native_consent_observations', []).append(observed_buttons)
            heard = {}
            def announced():
                rows = [r for r in support.read_events(events_path)[speech_start:]
                        if r['kind'] == 'synth_speech' and r.get('pid') == process.pid
                        and r.get('focus', {}).get('process_id') == os.getpid()]
                if title.casefold() in ' '.join(r['text'] for r in rows).casefold():
                    heard['rows'] = rows
                    return True
                return False
            yield from wait(announced, 'actual NVDA announces native per-task consent', 12)
            report['speech_assertions'].append(dict(name='native exact-task consent', required_text=title,
                sequences=[r['sequence'] for r in heard['rows']], actual_text=[r['text'] for r in heard['rows']]))
            report.setdefault('native_consents', []).append(dict(title=title, default='No', approved=approve))
            if approve:
                for _ in range(4):
                    if keys.focus() == yes_button:
                        break
                    keys.press(wx.WXK_TAB)
                    yield from tick()
                yield from wait(lambda: keys.focus() == yes_button, 'native consent explicitly selects Yes')
            keys.press(wx.WXK_RETURN)
            yield from wait(lambda: keys.native.GetForegroundWindow() != hwnd, 'native consent closes')

        library = LibraryApp(root)
        process, events_path, identity = research.start_nvda(executable.parent, output / 'profile',
            output / 'nvda.log', 'espeak', event_reader=support.read_events,
            output_device=endpoint['endpoint_id'], ui_language=args.ui_language)
        report['nvda'] = identity
        report['audio_session_diagnostics'] = {'after_ready': support.observe_owned_audio(endpoint['endpoint_id'], process)}
        capture = support.create_render_capture(receipt, output / 'synthetic-provider-output.wav')
        capture.__enter__()
        capture_started = True
        support.record_capture_boundary(report, 'start')
        sampler = support.start_audio_sampler(process, endpoint['endpoint_id'], private, output, report)
        frame = DesktopFrame(library, ui_language=args.ui_language)
        frame._open_workspace(prepared['workspace'], prepared['topic'])
        gui.SetTopWindow(frame)
        frame.SetSize((1180, 980))
        frame.Show()
        frame.Raise()
        def sequence():
            nonlocal frame, shutdown_future
            yield from wait(lambda: not frame.working and frame.evidence is not None
                            and frame.evidence.displayed is not None, 'initial saved source load')
            frame.evidence.note.SetFocus()  # One initial anchor; later actions are native keys.
            yield from wait(lambda: wx.Window.FindFocus() is frame.evidence.note, 'initial native focus')
            yield from open_connections()
            dialog = modal('AI and API connections')
            check('opening API Connections sends no request', not report['provider_calls'])
            if online:
                yield from button(dialog, '&Add profile')
                yield from choice('Provider adapter')
                yield from prompt('Connection profile', PROFILE_NAME)
                yield from prompt('Connection profile', setup.ENDPOINT + '/v1')
                yield from prompt('Connection profile', setup.MODEL)
                yield from choice('Network location')
                yield from prompt('API key', '')
                yield from wait(lambda: modal('AI and API connections'), 'saved native connection')
                dialog = modal('AI and API connections')
                saved = t('Profile saved. No credential test or generation request was sent.')
                check('saving the profile is inert and visibly confirmed', dialog.status.GetValue().startswith(saved)
                      and not report['provider_calls'])
                yield from speak(dialog.status, saved, 'localized profile save status')
                yield from button(dialog, 'E&xport profiles')
                exported = Path(prepared['profile_export'])
                yield from save_dialog('Export profiles without API keys', exported)
                yield from wait(exported.is_file, 'native profile export published')
                profiles = read_record(exported)
                check('export contains one inert local profile without a credential reference',
                      len(profiles['profiles']) == 1 and profiles['profiles'][0]['credential_ref'] is None
                      and profiles['profiles'][0]['name'] == PROFILE_NAME and not report['provider_calls'])
                denied = Path(prepared['denied_output'])
                ledger_before = inventory(root)
                yield from reviewed_task(denied, False)
                yield from wait(lambda: modal('AI and API connections'), 'default No returns to connections')
                check('default No publishes nothing and changes no library permission or ledger',
                      not denied.exists() and not report['provider_calls'] and inventory(root) == ledger_before)
                accepted = Path(prepared['approved_output'])
                yield from reviewed_task(accepted, True)
                yield from wait(lambda: not frame.working and accepted.is_file(), 'actual approved local Qwen result', 95)
                check('one explicit approval sends exactly one real local request', len(report['provider_calls']) == 1)
                raw = (output / 'actual-local-llm-response.json').read_bytes()
                expected = json.loads(raw)['choices'][0]['message']['content'].encode('utf-8')
                check('native result exactly matches the actual decoded model response', accepted.read_bytes() == expected and bool(expected))
                with closing(sqlite3.connect(root / 'api-operations.sqlite')) as db:
                    rows = db.execute('SELECT estimate_micros,state,output_sha256 FROM operation WHERE output_sha256=?',
                                      (sha256(raw).hexdigest(),)).fetchall()
                check('approved local result has one durable zero-estimate completion', rows == [(0, 'complete', sha256(raw).hexdigest())])
                report['accepted_output_sha256'] = sha256(expected).hexdigest()
                saved_prefix = 'Provider output saved:' if args.ui_language == 'en' else 'Результат постачальника збережено:'
                yield from speak(frame.status, saved_prefix, 'localized real result status')
            else:
                check('restored native settings carry no profiles or inherited credentials', not dialog.rows
                      and not (root / 'api-connections.json').exists())
                no_profiles = t('No profiles. Local voices and local music do not require API keys.')
                check('restored native settings explicitly explain offline availability', dialog.status.GetValue() == no_profiles)
                yield from speak(dialog.status, no_profiles, 'localized restored offline settings')
                yield from button(dialog, 'Cl&ose')
                yield from wait(lambda: not modal('AI and API connections'), 'native restored settings closes')
                check('restored native note retains its exact saved text', frame.evidence.note.GetValue() == prepared['note'])
                # The workspace opens on Search. Tab stays in that selected
                # page; reach the actual evidence page using the documented
                # Ctrl+Tab route before reading its original quotation.
                book = frame.book
                pages = book.GetPageCount()
                require(1 <= pages <= 16, 'Unexpected native workspace page inventory.')
                target_hwnd = int(frame.evidence.GetHandle())
                for _ in range(pages):
                    current = book.GetCurrentPage()
                    if int(current.GetHandle()) == target_hwnd:
                        break
                    before = int(current.GetHandle())
                    keys.press(wx.WXK_TAB, wx.MOD_CONTROL)
                    yield from wait(lambda: int(book.GetCurrentPage().GetHandle()) != before,
                                    'ordinary native workspace page changes')
                    report.setdefault('native_workspace_pages', []).append(dict(
                        before=before, after=int(book.GetCurrentPage().GetHandle()),
                        caption=book.GetPageText(book.GetSelection())))
                check('ordinary native Ctrl+Tab opens restored evidence',
                      int(book.GetCurrentPage().GetHandle()) == target_hwnd
                      and frame.evidence.IsShownOnScreen())
                yield from speak(frame.evidence.quote, prepared['quote'], 'restored original quotation remains readable offline')
                check('restored native session made no provider request', not report['provider_calls'])
            check('NVDA saw actual native product focus', any(row['kind'] == 'focus'
                and row.get('process_id') == os.getpid() for row in support.read_events(events_path)))
            # NVDA can call this accessibility provider while shutting down.
            # Keep the original wx dispatcher alive for those COM/UIA calls;
            # the shared shutdown helper retains its unchanged 15s bound.
            require(gui.IsMainLoopRunning(), 'Owned NVDA shutdown needs the live native dispatcher.')
            if sampler is not None:
                # Settle its original absolute 16s diagnostic window first;
                # keep the distinct 15s reader-exit budget unchanged.
                sampling_future = frame.executor.submit(sampler.collect)
                yield from wait(sampling_future.done, 'owned read-only audio sampler settlement', 17)
                sampling_future.result()
            report['audio_session_diagnostics']['before_shutdown'] = support.observe_owned_audio(endpoint['endpoint_id'], process)
            report['nvda_shutdown'] = {}
            shutdown_future = frame.executor.submit(support.shutdown_owned_nvda,
                process, native, report['nvda_shutdown'])
            yield from wait(shutdown_future.done, 'owned NVDA shutdown with native GUI dispatch', 27)
            shutdown_future.result()
            check('NVDA exits normally while the original native dispatcher remains active',
                  gui.IsMainLoopRunning() and report['nvda_shutdown']['status'] == 'PASS'
                  and not report['nvda_shutdown']['forced_termination'] and process.returncode == 0)
            report['nvda_shutdown_dispatch'] = 'native_main_loop'
            # Retire production presenters/timers through EVT_CLOSE. Raw
            # Destroy after a completed provider task bypasses that lifecycle.
            gui.SetExitOnFrameDelete(False)
            closing_frame, retired = frame, [False]
            closing_progress = closing_frame.operation_progress
            closing_hwnd = int(closing_frame.GetHandle())
            require(native.IsWindow(closing_hwnd) and support.window_pid(native, closing_hwnd) == os.getpid(),
                    'The exact owned native desktop must be live before close.')
            def observed_destroy(event):
                if event.GetEventObject() is closing_frame:
                    retired[0] = True
                event.Skip()
            closing_frame.Bind(wx.EVT_WINDOW_DESTROY, observed_destroy)
            gui.SetTopWindow(None)
            yield from wait(lambda: native.GetForegroundWindow() == closing_hwnd, 'desktop foreground after NVDA shutdown')
            keys.press(wx.WXK_F4, wx.MOD_ALT)
            yield from wait(lambda: not native.IsWindow(closing_hwnd), 'ordinary exact native desktop close')
            check('ordinary native close retired the production progress presenter', closing_progress.closed)
            report['desktop_retirement'] = dict(hwnd=closing_hwnd, native_destroyed=True,
                wx_identity_observed=retired[0], production_progress_closed=True)
            frame = None
            report['desktop_close'] = 'ORDINARY_NATIVE_ALT_F4'
            report['status'] = 'PASS'
            gui.ExitMainLoop()
            yield from ()
        driver = sequence()
        def step():
            if report['failures'] or report['status'] == 'PASS':
                return
            try:
                if pending[0] is not None:
                    predicate, label, deadline = pending[0]
                    if predicate():
                        pending[0] = None
                    elif monotonic() >= deadline:
                        raise TimeoutError(label)
                if pending[0] is None:
                    predicate, label, seconds = next(driver)
                    pending[0] = predicate, label, monotonic() + seconds
                timers.append(wx.CallLater(120, step))
            except StopIteration:
                if report['status'] != 'PASS':
                    fail('Native sequence ended without its acceptance verdict.')
            except BaseException:
                fail(traceback.format_exc())
        timers.extend([wx.CallLater(300, step), wx.CallLater(175000, fail, 'Native provider journey exceeded 175 seconds.')])
        try:
            gui.MainLoop()
        finally:
            driver.close()
            for timer in timers:
                timer.Stop()
        report['product_module_sha256'] = support.module_origins('source', required_modules=(
            'bootstrap', 'carr_library.application', 'carr_library.providers',
            'carr_library.ui.desktop_app', 'carr_library.ui.api_connections'))
    except BaseException:
        report['failures'].append(traceback.format_exc())
    finally:
        providers.DirectTransport.post, providers.DirectTransport.get = original_post, original_get
        if frame is not None:
            try:
                frame.cancel_event.set()
                frame.operation_progress.close()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                frame.Destroy()
                gui.Yield()
            except BaseException:
                report['failures'].append(traceback.format_exc())
        if capture is not None:
            try:
                if capture_started:
                    support.record_capture_boundary(report, 'end')
                    capture.__exit__(None, None, None)
                report['loopback_render_audio'] = capture.evidence()
                require(capture_started and capture.error is None and capture.packet_count >= 10
                        and capture.nonzero_packets >= 10 and capture.path.is_file(), 'No genuine non-silent bound WASAPI output.')
            except BaseException:
                report['failures'].append(traceback.format_exc())
        if sampler is not None:
            try:
                sampler.collect()
            except BaseException:
                report['failures'].append(traceback.format_exc())
        if process is not None:
            try:
                if shutdown_future is None:
                    report['audio_session_diagnostics']['before_shutdown'] = support.observe_owned_audio(endpoint['endpoint_id'], process)
                    report['nvda_shutdown'] = {}
                    support.shutdown_owned_nvda(process, native, report['nvda_shutdown'])
                else:
                    shutdown_future.result()
            except BaseException:
                report['failures'].append(traceback.format_exc())
            finally:
                try:
                    stop_owned_process(process)
                except BaseException:
                    report['failures'].append(traceback.format_exc())
        if events_path is not None:
            try:
                rows = support.read_events(events_path, complete=True)
                require(rows and rows[-1].get('kind') == 'observer_stopped'
                        and all(r.get('pid') == process.pid for r in rows)
                        and rows[-1].get('configured_output_device') == endpoint['endpoint_id'],
                        'Owned NVDA transcript did not finish with its exact identity and endpoint.')
                support.validate_voice(rows[-1], args.ui_language)
                report.update(transcript_sha256=sha256(events_path.read_bytes()).hexdigest(), transcript_records=len(rows))
            except BaseException:
                report['failures'].append(traceback.format_exc())
        try:
            resources.close()
        except BaseException:
            report['failures'].append(traceback.format_exc())
        if report['failures']:
            report['status'] = 'FAIL'
        record(output / 'result.json', report)
        print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


def model_worker(args):
    _, _, _, _, _, setup = support_modules(args)
    control = args.output.resolve(strict=True)
    result = setup.run(args.manifest, cancelled=lambda: (control / 'stop').exists(),
        on_ready=lambda value: record(control / 'ready.json', dict(value, worker_pid=os.getpid(),
            worker_parent_pid=os.getppid(), challenge=args.challenge, source_commit=args.source_commit,
            manifest_sha256=sha256(args.manifest.read_bytes()).hexdigest())),
        diagnostics=lambda raw: (control / 'owned-server.log').write_bytes(raw))
    record(control / 'stopped.json', result)
    return 0


def translation_fixture(library, output, setup):
    """Execute real local translation, preserving current raw and decoded receipts."""
    from carr_library import providers
    from carr_library.assistant.translation import TranslationService, language_approval, translation_approval
    from carr_library.assistant.translation_structure import capture_text
    scripts = Path(__file__).resolve().parents[2] / 'scripts'
    sys.path.insert(0, str(scripts))
    try:
        probe = module(scripts / 'res09_qwen_runtime_probe.py', 'api_actual_qwen_translation')
    finally:
        sys.path.remove(str(scripts))
    store = providers.ProfileStore(library.root / 'api-connections.json', probe.NoCredentials())
    profile = store.save(providers.ProviderProfile('owned-qwen-translation', 'Owned public translation',
        'qwen-local-translation', setup.ENDPOINT, setup.MODEL, ('translation',), local=True))
    output.mkdir()
    observed = probe.ObservedTransport(providers.DirectTransport(), output)
    ledger = providers.BudgetLedger(library.root / 'api-operations.sqlite')
    service = TranslationService(library.root, profiles=store,
        gateway=providers.ProviderGateway(ledger, vault=probe.NoCredentials(), transport=observed))
    service.refresh_languages(profile, approval=language_approval(profile))
    jobs = []
    for source, target, text in [('en', 'uk', 'Railway libraries preserve public research sources.'),
                                 ('uk', 'en', 'Залізничні бібліотеки зберігають відкриті наукові джерела.')]:
        structure = capture_text(text)
        approval = translation_approval(profile, text, source, target, 0, structure=structure)
        identity = service.submit(profile, text, source, target, approval=approval, structure=structure)
        require(service.resume(identity)['status'] == 'complete', 'Actual local Qwen translation did not finish.')
        job = service.jobs.load(identity)
        calls = len(observed.calls)
        require(service.resume(identity)['status'] == 'complete' and len(observed.calls) == calls,
                'Completed real local translation repeated a request.')
        receipt_rows = [r for r in job['receipts'] if r['operation_id']]
        decoded = ledger.translation_receipts(identity)
        require(receipt_rows and decoded == {r['operation_id']: r['decoded_sha256'] for r in receipt_rows},
                'Current gateway did not atomically retain each actual decoded translation digest.')
        real_responses = {sha256(raw).hexdigest(): raw for raw in observed.raw}
        for receipt in receipt_rows:
            raw = real_responses[receipt['response_sha256']]
            actual = json.loads(json.loads(raw)['content'])['translation']
            require(receipt['text'] == actual and receipt['translation_sha256'] == sha256(actual.encode('utf-8')).hexdigest(),
                    'Stored translation differs from the actual local model response.')
        exported = output / (source + '-' + target)
        service.export(identity, exported)
        require((exported / 'original.txt').read_bytes() == text.encode('utf-8'), 'Translation changed its original.')
        provenance = read_record(exported / 'translation-provenance.json')
        require(provenance['decoded_receipt_evidence'] == [
            'literal' if row['operation_id'] is None else 'ledger-bound' for row in job['receipts']],
            'Live local export does not declare its exact current ledger evidence.')
        jobs.append(dict(id=identity, source=source, target=target, decoded_receipts=decoded,
                         export=inventory(exported), provenance=provenance, operations=ledger.report(identity)))
    text = 'This queued public task requires a new review after restoration.'
    structure = capture_text(text)
    queued = service.submit(profile, text, 'en', 'uk',
        approval=translation_approval(profile, text, 'en', 'uk', 0, structure=structure), structure=structure)
    # This fixture profile is explicitly removed before the native account
    # journey. The real completed/queued jobs and their original receipts stay.
    store.remove(profile.id)
    require(not store.profiles(), 'Fixture translator account was not removed.')
    record(output / 'translation.json', dict(status='PASS', jobs=jobs, queued=queued,
           actual_transport=observed.calls, linguistic_quality='NOT_REVIEWED', model_identity='SEALED_RUNTIME_NOT_API'))
    return dict(jobs=jobs, queued=queued)


def parent(args):
    research, support, receipt, runner_temp, executable, setup = support_modules(args)
    from carr_library.application import LibraryApp
    from carr_library.assistant.translation import TranslationService
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    from carr_library.library_backup import restore_backup, verify_backup
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = dict(schema=SCHEMA, status='FAIL', source_commit=args.source_commit,
        ui_language=args.ui_language, failures=[], application_build='NOT_RUN', application_install='NOT_RUN',
        paid_remote_requests='NOT_RUN', linguistic_quality='NOT_REVIEWED', manual_listening='NOT_RUN')
    server = None
    try:
        require(sys.platform == 'win32', 'Actual Windows is required.')
        manifest = args.manifest.resolve(strict=True)
        with setup.verified_runtime(manifest) as (lock, streams):
            report['runtime'] = dict(manifest_sha256=sha256(manifest.read_bytes()).hexdigest(),
                                    source_lock_sha256=setup.LOCK_SHA256, endpoint=setup.ENDPOINT,
                                    sealed_files=len(streams), api_weight_attestation=False)
        with TemporaryDirectory(prefix='res14-provider-', dir=runner_temp) as temporary:
            private = Path(temporary)
            require(str(private).isascii(), 'Native fixture requires an ASCII runner-owned path.')
            library = LibraryApp(private / 'library')
            workspace = library.create_workspace('Owned provider synthetic library')
            topic = library.create_topic(workspace, 'Offline source recovery')
            imported = library.add_text(workspace, 'Owned provider public source', ORIGINAL, language='en')
            hit, = library.search(workspace, 'Railway')
            note = 'Saved public source note remains available without any provider.'
            library.save_hit(workspace, topic, hit.ref, hit.revision, note)
            source_bytes = library.assets.resolve(imported['asset']).read_bytes()
            control = output / 'model'
            control.mkdir()
            common = ['--source-commit', args.source_commit, '--owned-source-receipt', str(args.owned_source_receipt.resolve())]
            with (control / 'console.txt').open('wb') as log:
                challenge = os.urandom(32).hex()
                server = start_owned_process([sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
                    '--model-worker', '--manifest', str(manifest), '--output', str(control), '--challenge', challenge, *common],
                    stdout=log, stderr=log)
                deadline = monotonic() + 360
                while not (control / 'ready.json').is_file():
                    require(server.poll() is None, 'Owned model worker exited before readiness.')
                    require(monotonic() < deadline, 'Owned Qwen model startup exceeded its bound.')
                    sleep(0.1)
                ready = read_record(control / 'ready.json')
                require((ready['worker_pid'] == server.pid or ready['worker_parent_pid'] == server.pid)
                        and ready['challenge'] == challenge and ready['source_commit'] == args.source_commit
                        and ready['manifest_sha256'] == report['runtime']['manifest_sha256']
                        and ready['endpoint'] == setup.ENDPOINT, 'Owned model worker readiness identity differs.')
                report['model_ready'] = ready
                report['model_worker_ownership'] = owned_member(server, ready['worker_pid'])
                report['model_native_ownership'] = owned_member(server, ready['pid'])
                translations = translation_fixture(library, output / 'real-translations', setup)
                prepared = dict(schema=SCHEMA, source_commit=args.source_commit, workspace=workspace, topic=topic, note=note, quote=hit.quote,
                    original_root=str(library.root), restored_root=str(private / 'restored-library'),
                    profile_export=str(private / 'inert-profiles.json'), denied_output=str(private / 'denied.txt'),
                    approved_output=str(private / 'approved.txt'))
                fixture = private / 'fixture.json'
                record(fixture, prepared)
                def native_phase(phase):
                    destination = output / phase
                    with (output / (phase + '-console.txt')).open('wb') as native_log:
                        child_challenge = os.urandom(32).hex()
                        child = start_owned_process([sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
                            '--native-worker', phase, '--fixture', str(fixture), '--output', str(destination),
                            '--ui-language', args.ui_language, '--challenge', child_challenge, *common],
                            stdout=native_log, stderr=native_log)
                        try:
                            ready_path = destination / 'worker-ready.json'
                            deadline = monotonic() + 60
                            while not ready_path.is_file():
                                require(child.poll() is None and monotonic() < deadline,
                                        'Native worker exited or timed out before its owned handshake.')
                                sleep(.1)
                            actual = read_record(ready_path)
                            require(actual['schema'] == SCHEMA and actual['challenge'] == child_challenge
                                    and actual['source_commit'] == args.source_commit
                                    and (actual['pid'] == child.pid or actual['parent_pid'] == child.pid),
                                    'Native worker challenge or launcher relationship differs.')
                            report.setdefault('native_worker_ownership', {})[phase] = owned_member(child, actual['pid'])
                            code = child.wait(timeout=260)
                        finally:
                            stop_owned_process(child)
                    phase_report = read_record(destination / 'result.json')
                    require(code == 0 and phase_report['status'] == 'PASS' and not phase_report['failures']
                            and phase_report['product_pid'] == actual['pid']
                            and phase_report['worker_parent_pid'] == actual['parent_pid'],
                            'Native provider phase failed: ' + phase)
                    return phase_report
                online = native_phase('online')
                report['native_online'] = dict(status='PASS', checks=online['checks'], calls=len(online['provider_calls']))
                shutil.copyfile(prepared['profile_export'], output / 'inert-profiles.json')
                shutil.copyfile(prepared['approved_output'], output / 'actual-local-output.txt')
                (control / 'stop').write_text('stop owned model\n', encoding='ascii')
                require(server.wait(timeout=45) == 0, 'Owned model did not stop cleanly.')
                stopped = read_record(control / 'stopped.json')
                require(stopped['status'] == 'STOPPED' and stopped['owned_family_stopped'] is True,
                        'Owned model process family was not closed.')
                stop_owned_process(server)
                server = None
                with setup._reserve_endpoint():
                    report['model_stopped_before_offline'] = True
                archive = private / 'backup'
                digest = library.backup(archive)
                verify_backup(archive, digest)
                before = inventory(archive)
                original_jobs = {job['id']: sha256((library.root / 'state/translation' / (job['id'] + '.json')).read_bytes()).hexdigest()
                                 for job in translations['jobs']}
                original_ledger = sha256((library.root / 'api-operations.sqlite').read_bytes()).hexdigest()
                restored = Path(restore_backup(archive, Path(prepared['restored_root']), digest))
                require(not (restored / 'api-connections.json').exists() and not (restored / 'api-operations.sqlite').exists(),
                        'Backup restored account/ledger authority.')
                recovered = LibraryApp(restored)
                require(recovered.assets.resolve(imported['asset']).read_bytes() == source_bytes,
                        'Restored original bytes differ.')
                moved = TranslationService(restored)
                for job in translations['jobs']:
                    require(sha256(moved.jobs.path(job['id']).read_bytes()).hexdigest() == original_jobs[job['id']],
                            'Restoration changed completed translation receipts.')
                    destination = output / ('restored-' + job['source'] + '-' + job['target'])
                    require(moved.export(job['id'], destination)['status'] == 'complete', 'Completed local result did not export offline.')
                    marker = 'translation-provenance.json'
                    after = inventory(destination)
                    require(set(after) == set(job['export']) and
                            {name: value for name, value in after.items() if name != marker} ==
                            {name: value for name, value in job['export'].items() if name != marker},
                            'Completed local payload changed after relocation.')
                    expected = dict(job['provenance'], decoded_receipt_evidence=[
                        'literal' if row['operation_id'] is None else 'checkpoint-only'
                        for row in moved.jobs.load(job['id'])['receipts']])
                    require(read_record(destination / marker) == expected,
                            'Restored provenance changed beyond its required loss of live-ledger authority.')
                try:
                    moved.resume(translations['queued'])
                except PermissionError as error:
                    require('moved/restored' in str(error), 'Restored pending task failed for an unrelated reason.')
                else:
                    raise AssertionError('Relocated task reused its former-root execution approval.')
                with closing(sqlite3.connect(restored / 'api-operations.sqlite')) as db:
                    require(db.execute('SELECT count(*) FROM operation').fetchone() == (0,)
                            and db.execute('SELECT count(*) FROM approval').fetchone() == (0,),
                            'Restored offline handling created provider authority.')
                offline = native_phase('restored')
                require(not offline['provider_calls'] and inventory(archive) == before
                        and sha256((library.root / 'api-operations.sqlite').read_bytes()).hexdigest() == original_ledger,
                        'Restored route sent a request or changed original/archive authority.')
                report['restore'] = dict(status='PASS', original_bytes_equal=True, completed_local_results_equal=True,
                    pending_execution='REFUSED_PENDING_FRESH_REVIEW', profiles_restored=False, original_ledger_unchanged=True,
                    restored_ledger_empty=True, archive_unchanged=True, native_offline='PASS', provider_calls=0,
                    restored_provenance='ledger-bound to checkpoint-only; every other field unchanged',
                    manifest_sha256=digest, restored_at_new_root=True)
                report['status'] = 'PASS'
    except BaseException:
        report['failures'].append(traceback.format_exc())
    finally:
        if server is not None:
            try:
                stop_owned_process(server)
            except BaseException:
                report['failures'].append(traceback.format_exc())
        if report['failures']:
            report['status'] = 'FAIL'
        record(output / 'result.json', report)
        print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--owned-source-receipt', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--ui-language', choices=('en', 'uk'), default='en')
    parser.add_argument('--model-worker', action='store_true')
    parser.add_argument('--native-worker', choices=('online', 'restored'))
    parser.add_argument('--fixture', type=Path)
    parser.add_argument('--challenge')
    args = parser.parse_args(argv)
    if args.model_worker and args.native_worker:
        parser.error('Choose one owned worker role.')
    if (args.model_worker or args.native_worker) and (not args.challenge or len(args.challenge) != 64
            or any(c not in '0123456789abcdef' for c in args.challenge)):
        parser.error('Owned worker requires its parent challenge.')
    if args.native_worker:
        if args.fixture is None:
            parser.error('Native worker requires its parent fixture.')
        return native_worker(args)
    if args.manifest is None:
        parser.error('Actual local model manifest is required.')
    return model_worker(args) if args.model_worker else parent(args)


if __name__ == '__main__':
    raise SystemExit(main())
