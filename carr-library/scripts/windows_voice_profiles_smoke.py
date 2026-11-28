"""Real Windows current voice-manager menu, worker and native default-No controls.

The retained PCM and unadmitted waiting-input row are explicitly synthetic.
No acoustic engine, microphone, playback output or private model is invoked.
Default mode imports the installed package; --source is an explicit debug route.
"""
from argparse import ArgumentParser
import ctypes
from ctypes import wintypes
import importlib
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import time
import traceback
import wave

ORIGINS = (
    'carr_library.application', 'carr_library.ui.desktop_app',
    'carr_library.ui.engine_settings', 'carr_library.ui.voice_profiles',
    'carr_library.ui.transcription_dialog', 'carr_library.audio.voice_profiles',
    'carr_library.audio.jobs', 'carr_library.audio.player',
    'carr_library.runtime_settings', 'carr_library.ui.operation_progress',
)
CHECKS = (
    'current installed module origins are exact and outside checkout',
    'current Tools contains one enabled voice manager command',
    'real empty manager belongs to the current host',
    'all seventeen native actions have exact accessible names and unique mnemonics',
    'empty manager defaults to Close and does not create voice state',
    'real keyboard Close destroys the empty owned manager',
    'synthetic reference uses the actual retained PCM and permission store',
    'synthetic pending profile remains unadmitted and has no runtime registration',
    'reopened manager shows actual reference and pending version',
    'real reference list receives keyboard focus and selection',
    'reference verification runs through the current shared worker',
    'reference permission question belongs to the current manager',
    'actual reference question focuses No by default',
    'real default No leaves reference review and all retained bytes unchanged',
    'real profile list receives keyboard focus and selection',
    'voice activation question belongs to the current manager',
    'actual activation question focuses No by default',
    'real default No leaves the pending profile unadmitted',
    'protected export form contains two native masked passphrase controls',
    'protected export form defaults to Cancel without starting a transfer',
    'real Escape destroys the owned export form without writes',
    'real keyboard Close destroys the populated owned manager',
    'source bytes and current research selection remain unchanged',
    'actual shared executor settles before host destruction',
    'actual host destruction and private fixture cleanup complete',
)
QUALIFIERS = {
    'fixtures': 'synthetic PCM, recorded permission and unadmitted waiting-input row',
    'acoustic_engine': 'NOT_RUN', 'microphone': 'NOT_RUN', 'playback_output': 'NOT_RUN',
    'private_model': 'NOT_RUN', 'nvda': 'NOT_RUN', 'speaker_identity': 'NOT_QUALIFIED',
    'native_file_pickers': 'NOT_RUN', 'encrypted_transfer': 'SEPARATE_PORTABLE_TESTS',
}


class Windows:
    """PID/owner-bound observations from the existing native Apply probe."""
    def __init__(self):
        self.user = ctypes.WinDLL('user32', use_last_error=True)
        self.callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        table = {
            'EnumWindows': ([self.callback, wintypes.LPARAM], wintypes.BOOL),
            'EnumChildWindows': ([wintypes.HWND, self.callback, wintypes.LPARAM], wintypes.BOOL),
            'GetWindowThreadProcessId': ([wintypes.HWND, ctypes.POINTER(wintypes.DWORD)], wintypes.DWORD),
            'GetWindowTextW': ([wintypes.HWND, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
            'GetClassNameW': ([wintypes.HWND, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
            'IsWindow': ([wintypes.HWND], wintypes.BOOL),
            'IsWindowVisible': ([wintypes.HWND], wintypes.BOOL),
            'IsWindowEnabled': ([wintypes.HWND], wintypes.BOOL),
            'GetWindow': ([wintypes.HWND, wintypes.UINT], wintypes.HWND),
            'GetForegroundWindow': ([], wintypes.HWND),
            'GetFocus': ([], wintypes.HWND),
            'PostMessageW': ([wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM], wintypes.BOOL),
        }
        for name, (arguments, result) in table.items():
            getattr(self.user, name).argtypes = arguments
            getattr(self.user, name).restype = result

    def windows(self, parent=None):
        found, overflow = [], []
        @self.callback
        def visit(handle, parameter):
            if len(found) >= 256:
                overflow.append(True)
                return False
            found.append(int(handle))
            return True
        if parent is None:
            self.user.EnumWindows(visit, 0)
        else:
            self.user.EnumChildWindows(parent, visit, 0)
        if overflow:
            raise ValueError('Native window inventory exceeds its fixed allowance.')
        return found

    def pid(self, handle):
        value = wintypes.DWORD()
        if not self.user.GetWindowThreadProcessId(handle, ctypes.byref(value)):
            raise ctypes.WinError(ctypes.get_last_error())
        return value.value

    def text(self, handle):
        buffer = ctypes.create_unicode_buffer(513)
        self.user.GetWindowTextW(handle, buffer, len(buffer))
        return buffer.value

    def question(self, title, owner):
        matches = [handle for handle in self.windows()
            if self.pid(handle) == os.getpid() and self.user.IsWindowVisible(handle)
            and self.text(handle) == title and int(self.user.GetWindow(handle, 4) or 0) == owner]
        if len(matches) > 1:
            raise ValueError('The exact owned native question is ambiguous.')
        return matches[0] if matches else None

    def no_button(self, question):
        matches = []
        for handle in self.windows(question):
            kind = ctypes.create_unicode_buffer(64)
            self.user.GetClassNameW(handle, kind, len(kind))
            if (self.pid(handle) == os.getpid() and kind.value.casefold() == 'button'
                    and self.user.IsWindowVisible(handle) and self.user.IsWindowEnabled(handle)
                    and self.text(handle).replace('&', '').strip().casefold() == 'no'):
                matches.append(handle)
        if len(matches) != 1:
            raise ValueError('The owned native question has no unique actual No button.')
        return matches[0]


def run(source, timeout):
    if sys.platform != 'win32':
        return {'status': 'NOT_RUN', 'reason': 'Windows native wx is required.', **QUALIFIERS}, 77
    import wx
    if not hasattr(wx, 'UIActionSimulator'):
        return {'status': 'NOT_RUN', 'reason': 'Native wx input simulation is unavailable.', **QUALIFIERS}, 77
    if source is not None:
        source = source.resolve(strict=True)
        sys.path[:0] = [str(source / 'src'), str(source)]
    modules = [importlib.import_module(name) for name in ORIGINS]
    origins = {module.__name__: str(Path(module.__file__).resolve(strict=True)) for module in modules}
    from carr_library.application import LibraryApp
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.voice_profiles import BUTTONS, COMMAND_ID
    from carr_library.audio.voice_profiles import VoiceProfileStore, _tree
    from carr_library.audio.jobs import checked_directory

    checks, errors, pressed = [], [], set()
    state = {'ended': False, 'wait': None, 'manager': None, 'manager_handle': None}
    frame, host_handle, executor, private = None, None, None, None
    settled = destroyed = cleaned = False
    private_identity = None
    deadline = time.monotonic() + timeout
    timers = []

    def check(label, condition):
        if label not in CHECKS or label in checks or not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS: ' + label, flush=True)

    def record_error(error):
        if not errors:
            errors.append(''.join(traceback.format_exception(type(error), error, error.__traceback__))[-12000:])
        state['ended'] = True

    class App(wx.App):
        def OnExceptionInMainLoop(self):
            record_error(sys.exc_info()[1])
            return True

    app = App(False)
    native_loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(native_loop)
    simulator, api = wx.UIActionSimulator(), Windows()

    def later(milliseconds, callback):
        if len(timers) >= 10000:
            raise RuntimeError('Native probe timer inventory exceeds its fixed allowance.')
        timer = wx.CallLater(milliseconds, callback)
        timers.append(timer)
        return timer

    def modal(title):
        values = [window for window in wx.GetTopLevelWindows()
            if isinstance(window, wx.Dialog) and window.GetTitle() == title
            and window.IsModal() and window.IsShown()]
        if len(values) > 1:
            raise ValueError('Ambiguous current native modal: ' + title)
        return values[0] if values else None

    def descendants(window):
        pending, result = [window], []
        while pending:
            item = pending.pop()
            if len(result) >= 256:
                raise ValueError('Native control inventory exceeds its fixed allowance.')
            result.append(item)
            pending.extend(item.GetChildren())
        return result

    def control(window, name):
        values = [item for item in descendants(window) if item.GetName() == name]
        if len(values) != 1:
            raise ValueError('Expected one exact native control: ' + name)
        return values[0]

    def wait_for(predicate, message, seconds=10):
        return predicate, min(deadline, time.monotonic() + seconds), message

    def key(window, code=wx.WXK_SPACE):
        window.SetFocus()
        yield wait_for(lambda: wx.Window.FindFocus() is window, 'Native control did not receive keyboard focus.')
        if not simulator.KeyDown(code):
            raise RuntimeError('Native key press failed.')
        pressed.add(code)
        def release():
            try:
                if not simulator.KeyUp(code):
                    raise RuntimeError('Native key release failed.')
            except BaseException as error:
                record_error(error)
            finally:
                pressed.discard(code)
        later(40, release)
        yield wait_for(lambda: code not in pressed, 'Native key release did not settle.')

    def answer_no(question):
        no = api.no_button(question)
        yield wait_for(lambda: api.user.GetForegroundWindow() == question and api.user.GetFocus() == no,
                       'The actual question did not focus its default No button.', 5)
        if not simulator.KeyDown(wx.WXK_SPACE):
            raise RuntimeError('Native default-No key press failed.')
        pressed.add(wx.WXK_SPACE)
        def release():
            try:
                if not simulator.KeyUp(wx.WXK_SPACE):
                    raise RuntimeError('Native default-No key release failed.')
            except BaseException as error:
                record_error(error)
            finally:
                pressed.discard(wx.WXK_SPACE)
        later(40, release)
        yield wait_for(lambda: wx.WXK_SPACE not in pressed and not api.user.IsWindow(question),
                       'The native No question did not return.', 5)

    def unwind():
        # Close only a genuine owned innermost modal, then let that loop unwind.
        manager = state['manager']
        if manager is None:
            return
        handle = state['manager_handle']
        for title in ('Approve this exact reference?', 'Enable this reviewed voice version?'):
            question = api.question(title, handle)
            if question is not None:
                api.user.PostMessageW(api.no_button(question), 0x00F5, 0, 0)
                later(25, unwind)
                return
        protected = modal('Select protected export')
        if protected is not None and protected.GetParent() is manager:
            protected.EndModal(wx.ID_CANCEL)
            later(25, unwind)
            return
        if api.user.IsWindow(handle) and manager.IsModal():
            manager.EndModal(wx.ID_CLOSE)

    def drive():
        if state['ended']:
            if errors:
                unwind()
            return
        later(25, drive)
        try:
            if time.monotonic() >= deadline:
                raise TimeoutError('Native voice manager exceeded its original deadline.')
            waiting = state['wait']
            if waiting is not None:
                predicate, end, message = waiting
                if not predicate():
                    if time.monotonic() >= end:
                        raise TimeoutError(message)
                    return
            state['wait'] = next(scenario)
        except StopIteration:
            state['ended'] = True
        except BaseException as error:
            record_error(error)
            unwind()

    try:
        if source is None:
            import site
            sites = tuple(Path(path).resolve(strict=True) for path in site.getsitepackages() if Path(path).is_dir())
            outside = all(any(Path(path).is_relative_to(directory) for directory in sites)
                          for path in origins.values())
        else:
            outside = all(Path(path).is_relative_to(source / 'src') for path in origins.values())
        check(CHECKS[0], outside)
        parent = checked_directory(Path(os.environ['RUNNER_TEMP']))
        private = Path(tempfile.mkdtemp(prefix='carr-native-voice-manager-', dir=parent))
        checked_directory(private)
        info = private.lstat()
        private_identity = (info.st_dev, info.st_ino)
        library = LibraryApp(private / 'library')
        workspace = library.create_workspace('Synthetic voice manager')
        topic = library.create_topic(workspace, 'Retained source')
        imported = library.add_text(workspace, 'Synthetic original', 'Original research stays exact — Україна.')
        original = library.assets.resolve(imported['asset'])
        original_bytes = original.read_bytes()
        frame = DesktopFrame(library)
        executor, host_handle = frame.executor, int(frame.GetHandle())
        app.SetTopWindow(frame)
        frame._open_workspace(workspace, topic)
        frame.Show()
        frame.Raise()
        store = VoiceProfileStore(library.root)
        initial = {}
        baseline = {}

        def preserved():
            return (frame.library is library and frame.active == (workspace, topic)
                    and original.read_bytes() == original_bytes)

        def open_manager():
            event = wx.CommandEvent(wx.EVT_MENU.typeId, initial['item'].GetId())
            if not frame.GetEventHandler().ProcessEvent(event):
                raise RuntimeError('The actual Tools manager event was not handled.')

        def flow():
            yield wait_for(lambda: not frame.working and not frame.busy,
                           'The current host bootstrap did not settle.', 25)
            tools = next(frame.menu_bar.GetMenu(index) for index in range(frame.menu_bar.GetMenuCount())
                         if frame.menu_bar.GetMenuLabel(index).replace('&', '').casefold() == 'tools')
            items = [item for item in tools.GetMenuItems()
                if item.GetItemLabel().replace('&', '').split('\t', 1)[0] ==
                   'Consented voice references and profiles...']
            check(CHECKS[1], len(items) == 1 and items[0].IsEnabled()
                  and callable(getattr(frame, 'voice_profile_actions', None)))
            initial['item'] = items[0]
            wx.CallAfter(open_manager)
            yield wait_for(lambda: modal('Consented voice references and profiles') is not None,
                           'The actual empty manager did not open.')
            manager = modal('Consented voice references and profiles')
            state.update(manager=manager, manager_handle=int(manager.GetHandle()))
            check(CHECKS[2], manager.GetParent() is frame and api.user.IsWindow(state['manager_handle']))
            buttons = {key: control(manager, label.replace('&', '').replace('...', '')) for key, label in BUTTONS}
            check(CHECKS[3], len(buttons) == 17 and all(isinstance(item, wx.Button) for item in buttons.values())
                  and len({label.split('&', 1)[1][0].casefold() for _, label in BUTTONS}) == 17)
            check(CHECKS[4], manager.GetDefaultItem() is buttons['close'] and not store.root.exists())
            handle = state['manager_handle']
            yield from key(buttons['close'])
            yield wait_for(lambda: not api.user.IsWindow(handle), 'The empty manager did not destroy its native window.')
            check(CHECKS[5], not store.root.exists() and preserved())
            state.update(manager=None, manager_handle=None)

            pcm = private / 'synthetic-reference.wav'
            with wave.open(str(pcm), 'wb') as audio:
                audio.setnchannels(1)
                audio.setsampwidth(2)
                audio.setframerate(8000)
                audio.writeframes(b''.join(struct.pack('<h', 1200 if index % 2 else -1200) for index in range(800)))
            consent = {'speaker': 'Synthetic native control', 'authority': 'Probe-owned synthetic waveform',
                'source': 'Locally generated square wave; no human voice', 'license': 'Synthetic test data',
                'permitted_use': 'Native form controls only; no acoustic qualification',
                'permission_confirmed': True, 'export_allowed': True}
            reference = store.import_reference(pcm, name='Synthetic control', transcript='Synthetic text', consent=consent)
            details = store.reference_details(reference['id'])
            check(CHECKS[6], not reference['reviewed'] and details['record']['audio']['frames'] == 800
                  and Path(details['path']).read_bytes() == pcm.read_bytes())
            # Deliberately unadmitted typed data exercises default No only.
            # It is not a runtime registration or a successfully prepared voice.
            pending = {'id': 'synthetic-native', 'version': '1.0.0', 'name': 'Synthetic pending voice',
                'engine': 'openvoice', 'languages': ['uk'], 'reference_id': reference['id'],
                'reference_sha256': reference['sha256'], 'runtime_id': '0' * 32,
                'runtime_sha256': '0' * 64, 'license': 'Synthetic test data',
                'permitted_use': 'Native default-No controls only', 'export_allowed': False,
                'state': 'waiting-input', 'receipt_sha256': None, 'reviewed': False, 'revocation_reason': ''}
            with store.writer():
                snapshot = store.snapshot()
                store._save(snapshot, {**snapshot.document, 'profiles': [pending]})
            from carr_library.runtime_settings import EngineProfileStore
            check(CHECKS[7], not EngineProfileStore(library.root).snapshot().profiles
                  and store.snapshot().profiles == (pending,))
            baseline['files'] = _tree(store.root, lambda: False)
            baseline['token'] = store.snapshot().token
            wx.CallAfter(open_manager)
            yield wait_for(lambda: modal('Consented voice references and profiles') is not None,
                           'The actual populated manager did not reopen.')
            manager = modal('Consented voice references and profiles')
            state.update(manager=manager, manager_handle=int(manager.GetHandle()))
            reference_list = control(manager, 'Retained references and current permission state')
            profile_list = control(manager, 'Named voice versions and activation state')
            buttons = {key: control(manager, label.replace('&', '').replace('...', '')) for key, label in BUTTONS}
            check(CHECKS[8], reference_list.GetCount() == profile_list.GetCount() == 1
                  and 'unreviewed' in reference_list.GetString(0)
                  and 'waiting-input' in profile_list.GetString(0))
            yield from key(reference_list, wx.WXK_HOME)
            yield wait_for(lambda: reference_list.GetSelection() == 0, 'Native reference selection did not settle.')
            check(CHECKS[9], wx.Window.FindFocus() is reference_list)
            yield from key(buttons['review_reference'])
            yield wait_for(lambda: api.question('Approve this exact reference?', state['manager_handle']) is not None,
                           'The real reference worker did not deliver its review question.', 25)
            question = api.question('Approve this exact reference?', state['manager_handle'])
            check(CHECKS[10], not frame.working and frame.operation_progress.event is not None
                  and details['record']['id'] in control(manager,
                      'Exact reference, profile, consent and immutable receipt details').GetValue())
            check(CHECKS[11], api.pid(question) == os.getpid()
                  and int(api.user.GetWindow(question, 4) or 0) == state['manager_handle'])
            yield wait_for(lambda: api.user.GetForegroundWindow() == question
                           and api.user.GetFocus() == api.no_button(question), 'Reference No did not receive default focus.', 5)
            check(CHECKS[12], api.user.GetFocus() == api.no_button(question))
            yield from answer_no(question)
            check(CHECKS[13], store.snapshot().token == baseline['token'] and _tree(store.root, lambda: False) == baseline['files'])
            yield from key(profile_list, wx.WXK_HOME)
            yield wait_for(lambda: profile_list.GetSelection() == 0, 'Native profile selection did not settle.')
            check(CHECKS[14], wx.Window.FindFocus() is profile_list)
            yield from key(buttons['activate'])
            yield wait_for(lambda: api.question('Enable this reviewed voice version?', state['manager_handle']) is not None,
                           'The actual activation question did not open.')
            question = api.question('Enable this reviewed voice version?', state['manager_handle'])
            check(CHECKS[15], api.pid(question) == os.getpid()
                  and int(api.user.GetWindow(question, 4) or 0) == state['manager_handle'])
            yield wait_for(lambda: api.user.GetForegroundWindow() == question
                           and api.user.GetFocus() == api.no_button(question), 'Activation No did not receive default focus.', 5)
            check(CHECKS[16], api.user.GetFocus() == api.no_button(question))
            yield from answer_no(question)
            check(CHECKS[17], store.snapshot().token == baseline['token']
                  and store.snapshot().profiles[0]['state'] == 'waiting-input')
            yield from key(buttons['export'])
            yield wait_for(lambda: modal('Select protected export') is not None,
                           'The actual protected export form did not open.')
            export = modal('Select protected export')
            password = control(export, 'Strong protected export passphrase')
            repeat = control(export, 'Repeat protected export passphrase')
            check(CHECKS[18], export.GetParent() is manager and
                  all(isinstance(item, wx.TextCtrl) and item.GetWindowStyleFlag() & wx.TE_PASSWORD
                      and item.GetValue() == '' for item in (password, repeat)))
            cancel = control(export, 'Cancel without changing voice data')
            check(CHECKS[19], export.GetDefaultItem() is cancel and not (store.root / 'transfer').exists())
            export_handle = int(export.GetHandle())
            yield from key(cancel, wx.WXK_ESCAPE)
            yield wait_for(lambda: not api.user.IsWindow(export_handle), 'The protected form did not destroy after Escape.')
            check(CHECKS[20], store.snapshot().token == baseline['token']
                  and _tree(store.root, lambda: False) == baseline['files'])
            handle = state['manager_handle']
            yield from key(buttons['close'])
            yield wait_for(lambda: not api.user.IsWindow(handle), 'The populated manager did not destroy after Close.')
            check(CHECKS[21], modal('Consented voice references and profiles') is None)
            state.update(manager=None, manager_handle=None)
            check(CHECKS[22], preserved() and _tree(store.root, lambda: False) == baseline['files'])

        scenario = flow()
        later(25, drive)
        while not state['ended']:
            app.Yield()
            wx.MilliSleep(10)
            if time.monotonic() >= deadline and not state['ended']:
                record_error(TimeoutError('Native manager outer event loop exceeded its deadline.'))
                unwind()
    except BaseException as error:
        record_error(error)
        try:
            unwind()
        except BaseException:
            pass
    finally:
        for code in tuple(pressed):
            simulator.KeyUp(code)
        if frame is not None:
            frame.cancel_event.set()
            frame._closing = True
        if executor is not None:
            try:
                barrier = executor.submit(lambda: None)
                end = time.monotonic() + 15
                while not barrier.done() and time.monotonic() < end:
                    app.Yield()
                    wx.MilliSleep(10)
                if not barrier.done():
                    raise TimeoutError('The actual current worker has not settled; fixtures are retained.')
                barrier.result()
                executor.shutdown(wait=True, cancel_futures=True)
                settled = True
                check(CHECKS[23], True)
            except BaseException as error:
                record_error(error)
        if frame is not None and settled:
            try:
                progress = getattr(frame, 'operation_progress', None)
                if progress is not None:
                    progress.close()
                    if not progress.notifications.quiescent:
                        raise RuntimeError('The current progress owner has not confirmed silence; fixtures are retained.')
                frame.Destroy()
                for _ in range(20):
                    app.Yield()
                    native_loop.ProcessIdle()
                    wx.MilliSleep(10)
                    if not api.user.IsWindow(host_handle):
                        break
                destroyed = not api.user.IsWindow(host_handle)
                if not destroyed:
                    raise RuntimeError('The exact native host has not been destroyed.')
            except BaseException as error:
                record_error(error)
        if private is not None and settled and destroyed:
            try:
                info = checked_directory(private).lstat()
                if (info.st_dev, info.st_ino) != private_identity:
                    raise ValueError('The private native fixture root changed; foreign data was retained.')
                shutil.rmtree(private)
                cleaned = not private.exists()
            except BaseException as error:
                record_error(error)
        if private is not None and cleaned:
            try:
                check(CHECKS[24], True)
            except BaseException as error:
                record_error(error)
        for timer in timers:
            timer.Stop()

    result = {'status': 'PASS' if not errors and tuple(checks) == CHECKS else 'FAIL',
        'checks': len(checks), 'check_names': checks, 'origins': origins,
        'native_key_backend': 'wx.UIActionSimulator', 'source_override': str(source) if source else None,
        'worker_settled': settled, 'host_destroyed': destroyed, 'fixtures_removed': cleaned,
        'retained_fixture': str(private) if private is not None and not cleaned else None,
        'errors': errors, **QUALIFIERS}
    return result, 0 if result['status'] == 'PASS' else 1


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--native', action='store_true')
    parser.add_argument('--source', type=Path)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--timeout', type=float, default=120)
    args = parser.parse_args()
    if not 5 <= args.timeout <= 120:
        parser.error('--timeout must be between 5 and 120 seconds.')
    try:
        result, code = run(args.source, args.timeout)
    except BaseException as error:
        result, code = {'status': 'FAIL', 'errors': [
            ''.join(traceback.format_exception(type(error), error, error.__traceback__))[-12000:]], **QUALIFIERS}, 1
    raw = json.dumps(result, ensure_ascii=True, sort_keys=True) + '\n'
    if len(raw.encode('ascii')) > 65536:
        raise ValueError('Native voice manager report exceeds its fixed byte allowance.')
    if args.report is not None:
        with args.report.open('x', encoding='ascii', newline='\n') as stream:
            stream.write(raw)
    print(raw, end='', flush=True)
    return code


if __name__ == '__main__':
    raise SystemExit(main())
