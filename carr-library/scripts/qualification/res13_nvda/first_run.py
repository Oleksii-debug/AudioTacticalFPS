"""Drive the installed desktop through real NVDA keyboard and speech events.

Only Windows UI Automation reads are used for independent observation. The
test never invokes UIA actions, changes native values through UIA, constructs
wx events, calls application handlers, or substitutes a speech/playback engine.
Upstream SystemTestSpy uses its capture synth: no acoustic/manual claim.
"""
from argparse import ArgumentParser
import ctypes
from ctypes import wintypes
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import socket
import subprocess
import sys
import time
import traceback
import xmlrpc.client


SOURCE_SENTENCE = 'The quiet library keeps every original sentence available.'
SOURCE = SOURCE_SENTENCE + ' ' + ' '.join(
    f'Reading check {number:02d} preserves the original words, their order, and the place where reading can resume.'
    for number in range(1, 21))
STATUS = 'Reading status; sentence-level highlight, no synthesized word timing'
SOURCE_CONTROL = 'Read-only text; the highlighted utterance is an exact source range'
VOICE = 'Explicit local voice'
LANGUAGE = 'Language code for the selected voice'
REPORT = {'schema': 'res13-nvda-first-run/1', 'status': 'IN_PROGRESS', 'checks': [], 'focus_speech': [],
    'manual_nvda_acceptance': 'NOT_RUN', 'physical_listening': 'NOT_RUN',
    'acoustic_quality': 'NOT_RUN', 'multilingual_voice_inventory': 'NOT_QUALIFIED',
    'automation': 'Real installed NVDA; unchanged upstream SystemTestSpy; captured speech sequences'}
DEADLINE = 0
REPORT_PATH = None


def checkpoint():
    if REPORT_PATH is not None:
        temporary = REPORT_PATH.with_suffix('.partial')
        temporary.write_text(json.dumps(REPORT, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        temporary.replace(REPORT_PATH)


def phase(label):
    REPORT['stage'] = label
    checkpoint()


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def wait_for(predicate, label, timeout=30):
    end = min(DEADLINE, time.monotonic() + timeout)
    last = None
    while time.monotonic() < end:
        try:
            value = predicate()
            if value:
                return value
        except (OSError, RuntimeError) as exc:
            last = str(exc)
        time.sleep(.1)
    raise AssertionError(label + ('; last observation: ' + last if last else ''))


def passed(label, **details):
    REPORT['checks'].append({'check': label, 'status': 'PASS', **details})
    print('PASS: ' + label, flush=True)
    checkpoint()


class TimedTransport(xmlrpc.client.Transport):
    def make_connection(self, host):
        connection = super().make_connection(host)
        connection.timeout = 35
        return connection


class Spy:
    allowed = frozenset(('init_max_keyword_duration', 'wait_for_NVDA_startup_to_complete',
        'get_next_speech_index', 'get_speech_at_index_until_now', 'get_all_speech',
        'wait_for_speech_to_finish', 'emulateKeyPress'))

    def __init__(self):
        self.remote = xmlrpc.client.ServerProxy('http://127.0.0.1:8270',
            transport=TimedTransport(), allow_none=True)
        methods = wait_for(self.connect, 'The owned NVDA SystemTestSpy did not become available.', 40)
        require(self.allowed <= set(methods), 'The upstream NVDA spy protocol differs.')
        self.call('init_max_keyword_duration', 30)
        self.call('wait_for_NVDA_startup_to_complete')

    def connect(self):
        try:
            return self.remote.get_keyword_names()
        except (OSError, xmlrpc.client.Error):
            return None

    def call(self, name, *args, **kwargs):
        require(name in self.allowed, 'Unexpected NVDA protocol operation.')
        require(time.monotonic() < DEADLINE, 'The native first-run deadline was exceeded.')
        result = self.remote.run_keyword(name, list(args), kwargs)
        require(type(result) is dict and result.get('status') == 'PASS',
            'NVDA keyword failed: ' + name + ': ' + str(result.get('error', result))[:6000])
        return result.get('return')

    def key(self, key):
        self.call('emulateKeyPress', key)
        time.sleep(.05)

    def start_speech(self):
        return int(self.call('get_next_speech_index'))

    def speech(self, index):
        self.call('wait_for_speech_to_finish', 6, errorMessage=None)
        return str(self.call('get_speech_at_index_until_now', index))

    def focus_report(self, label):
        index = self.start_speech()
        self.key('NVDA+tab')
        spoken = self.speech(index)
        REPORT['focus_speech'].append({'expected_name': label, 'spoken': spoken})
        require(label.casefold() in spoken.casefold(),
            'NVDA did not announce the actual focused control name: ' + label + '; speech=' + repr(spoken))
        return spoken


class Desktop:
    BUTTON, COMBO, EDIT = 50000, 50003, 50004

    def __init__(self, process, spy):
        from comtypes import COMError
        import comtypes.client
        self.com_error = COMError
        self.module = comtypes.client.GetModule('UIAutomationCore.dll')
        self.automation = comtypes.client.CreateObject(
            '{ff48dba4-60ef-4201-aa87-54103eef594e}', interface=self.module.IUIAutomation)
        self.process, self.spy = process, spy
        self.user = ctypes.WinDLL('user32', use_last_error=True)
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.user.GetForegroundWindow.restype = wintypes.HWND
        self.user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user.GetWindowTextW.restype = ctypes.c_int
        self.user.IsWindowVisible.argtypes = [wintypes.HWND]
        self.user.IsWindowVisible.restype = wintypes.BOOL
        self.user.IsWindowEnabled.argtypes = [wintypes.HWND]
        self.user.IsWindowEnabled.restype = wintypes.BOOL
        self.user.SetForegroundWindow.argtypes = [wintypes.HWND]
        self.user.SetForegroundWindow.restype = wintypes.BOOL
        self.user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        self.user.ShowWindow.restype = wintypes.BOOL
        self.kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        self.kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel.CloseHandle.restype = wintypes.BOOL

    def pids(self):
        # Windows venv python.exe can redirect to a child interpreter. Follow
        # only this still-owned launcher's descendants; never trust a title.
        require(self.process.poll() is None, 'The installed desktop process exited unexpectedly.')
        class ProcessEntry(ctypes.Structure):
            _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD),
                ('th32ProcessID', wintypes.DWORD), ('th32DefaultHeapID', ctypes.c_size_t),
                ('th32ModuleID', wintypes.DWORD), ('cntThreads', wintypes.DWORD),
                ('th32ParentProcessID', wintypes.DWORD), ('pcPriClassBase', wintypes.LONG),
                ('dwFlags', wintypes.DWORD), ('szExeFile', wintypes.WCHAR * 260)]
        self.kernel.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
        self.kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
        self.kernel.Process32FirstW.restype = self.kernel.Process32NextW.restype = wintypes.BOOL
        snapshot = self.kernel.CreateToolhelp32Snapshot(2, 0)
        require(snapshot != ctypes.c_void_p(-1).value, 'Could not inspect the owned process family.')
        rows = []
        try:
            entry = ProcessEntry()
            entry.dwSize = ctypes.sizeof(entry)
            more = self.kernel.Process32FirstW(snapshot, ctypes.byref(entry))
            while more:
                rows.append((int(entry.th32ProcessID), int(entry.th32ParentProcessID)))
                require(len(rows) < 32768, 'Process inventory exceeded its bound.')
                more = self.kernel.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            self.kernel.CloseHandle(snapshot)
        owned = {self.process.pid}
        for _ in range(64):
            expanded = owned | {pid for pid, parent in rows if parent in owned}
            if expanded == owned:
                return owned
            owned = expanded
        raise AssertionError('The owned process family exceeded its depth bound.')

    def window_pid(self, handle):
        pid = wintypes.DWORD()
        self.user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        return pid.value

    def title(self, handle):
        buffer = ctypes.create_unicode_buffer(4096)
        self.user.GetWindowTextW(handle, buffer, len(buffer))
        return buffer.value

    def windows(self):
        owned, result = self.pids(), []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        @callback_type
        def collect(handle, _):
            if self.window_pid(handle) in owned and self.user.IsWindowVisible(handle):
                result.append(handle)
            return True
        self.user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
        self.user.EnumWindows.restype = wintypes.BOOL
        require(self.user.EnumWindows(collect, 0), 'Could not enumerate the owned desktop windows.')
        foreground = self.user.GetForegroundWindow()
        return sorted(result, key=lambda handle: (handle != foreground, not bool(self.user.IsWindowEnabled(handle))))

    def foreground(self):
        windows = self.windows()
        require(windows, 'The installed desktop has no visible owned window.')
        if self.user.GetForegroundWindow() not in windows:
            enabled = next((handle for handle in windows if self.user.IsWindowEnabled(handle)), None)
            require(enabled is not None, 'The owned desktop has no enabled foreground window.')
            self.user.ShowWindow(enabled, 9)
            require(self.user.SetForegroundWindow(enabled), 'Windows refused focus for the owned desktop.')
            wait_for(lambda: self.window_pid(self.user.GetForegroundWindow()) in self.pids(),
                     'The actual foreground window is not the owned desktop.', 5)

    def value(self, element):
        for pattern_id, interface, attribute in (
                (10002, 'IUIAutomationValuePattern', 'CurrentValue'),
                (10018, 'IUIAutomationLegacyIAccessiblePattern', 'CurrentValue')):
            try:
                pattern = element.GetCurrentPattern(pattern_id).QueryInterface(getattr(self.module, interface))
                value = getattr(pattern, attribute)
                if isinstance(value, str) and value:
                    require(len(value) <= 1024 * 1024, 'An accessible value exceeded its qualification bound.')
                    return value
            except (self.com_error, ValueError, AttributeError):
                pass
        try:
            selection = element.GetCurrentPattern(10001).QueryInterface(
                self.module.IUIAutomationSelectionPattern).GetCurrentSelection()
            if selection.Length == 1:
                return str(selection.GetElement(0).CurrentName)
        except (self.com_error, ValueError, AttributeError):
            pass
        return ''

    def focused(self):
        try:
            element = self.automation.GetFocusedElement()
            return {'name': str(element.CurrentName or ''), 'type': element.CurrentControlType,
                'pid': element.CurrentProcessId, 'enabled': bool(element.CurrentIsEnabled),
                'focused': bool(element.CurrentHasKeyboardFocus), 'value': self.value(element)}
        except self.com_error:
            return {}

    def key(self, name):
        self.foreground()
        self.spy.key(name)

    def find(self, name, kind=None):
        condition = self.automation.CreatePropertyCondition(30005, name)
        if kind is not None:
            condition = self.automation.CreateAndCondition(condition,
                self.automation.CreatePropertyCondition(30003, kind))
        for handle in self.windows():
            if not self.user.IsWindowEnabled(handle):
                continue
            try:
                found = self.automation.ElementFromHandle(handle).FindFirst(4, condition)
                if found:
                    return found
            except self.com_error:
                pass
        return None

    def text(self, name):
        found = self.find(name, self.EDIT)
        return self.value(found) if found else ''

    def wait_text(self, name, expected, timeout=35):
        return wait_for(lambda: (value if expected.casefold() in (value := self.text(name)).casefold() else None),
            'Accessible status did not reach ' + repr(expected) + ': ' + name, timeout)

    def focus(self, name=None, kind=None, *, report=True):
        phase('Keyboard focus: ' + str(name if name is not None else kind))
        self.foreground()
        observed = []
        for _ in range(180):
            current = self.focused()
            if (current.get('pid') in self.pids() and current.get('enabled') and current.get('focused')
                    and (name is None or current.get('name') == name)
                    and (kind is None or current.get('type') == kind)):
                if report:
                    spoken = self.spy.focus_report(name or current['name'])
                    roles = {self.BUTTON: ('button',), self.COMBO: ('combo box',),
                             self.EDIT: ('edit',)}
                    expected_roles = roles.get(current['type'], ())
                    require(not expected_roles or any(role in spoken.casefold() for role in expected_roles),
                            'NVDA did not announce the focused native control role: ' + repr(current))
                    checkpoint()
                return current
            observed.append({key: current.get(key) for key in ('name', 'type', 'pid')})
            self.key('tab')
        raise AssertionError('Keyboard focus could not reach ' + repr(name) + '; last=' + repr(observed[-25:]))

    def click(self, name, *, report=True):
        wait_for(lambda: (element if (element := self.find(name, self.BUTTON))
            and element.CurrentIsEnabled else None), 'Required button is not enabled: ' + name)
        self.focus(name, self.BUTTON, report=report)
        self.key('space')

    def enter_text(self, text):
        require(self.focused().get('type') == self.EDIT, 'Text input requires the actually focused native edit.')
        put_clipboard(text, self.user.GetForegroundWindow())
        self.key('control+a')
        self.key('control+v')

    def read_line(self, control, expected):
        self.focus(control, self.EDIT)
        index = self.spy.start_speech()
        self.key('control+home')
        self.key('NVDA+upArrow')
        spoken = self.spy.speech(index)
        require(expected.casefold() in spoken.casefold(),
            'NVDA did not expose the visible original/status text: ' + repr(spoken))
        REPORT['focus_speech'].append({'expected_text': expected, 'spoken': spoken})
        checkpoint()
        return spoken

    def diagnostic(self):
        output = {'focus': self.focused(), 'windows': []}
        for handle in self.windows()[:8]:
            try:
                elements = self.automation.ElementFromHandle(handle).FindAll(
                    4, self.automation.CreateTrueCondition())
                controls = []
                for index in range(min(elements.Length, 120)):
                    element = elements.GetElement(index)
                    controls.append({'name': str(element.CurrentName or '')[:500],
                        'type': element.CurrentControlType, 'enabled': bool(element.CurrentIsEnabled),
                        'value': self.value(element)[:500]})
                output['windows'].append({'title': self.title(handle), 'controls': controls})
            except self.com_error:
                pass
        return output


def put_clipboard(value, owner):
    user, kernel = ctypes.WinDLL('user32', use_last_error=True), ctypes.WinDLL('kernel32', use_last_error=True)
    user.OpenClipboard.argtypes, user.OpenClipboard.restype = [wintypes.HWND], wintypes.BOOL
    user.SetClipboardData.argtypes, user.SetClipboardData.restype = [wintypes.UINT, wintypes.HANDLE], wintypes.HANDLE
    kernel.GlobalAlloc.argtypes, kernel.GlobalAlloc.restype = [wintypes.UINT, ctypes.c_size_t], wintypes.HANDLE
    kernel.GlobalLock.argtypes, kernel.GlobalLock.restype = [wintypes.HANDLE], ctypes.c_void_p
    kernel.GlobalUnlock.argtypes, kernel.GlobalUnlock.restype = [wintypes.HANDLE], wintypes.BOOL
    kernel.GlobalFree.argtypes, kernel.GlobalFree.restype = [wintypes.HANDLE], wintypes.HANDLE
    raw = value.encode('utf-16-le') + b'\0\0'
    require(owner and user.OpenClipboard(owner), 'Could not open the disposable test clipboard.')
    handle, handed_off = None, False
    try:
        require(user.EmptyClipboard(), 'Could not clear the disposable test clipboard.')
        handle = kernel.GlobalAlloc(0x2, len(raw))
        require(handle, 'Could not allocate the clipboard payload.')
        pointer = kernel.GlobalLock(handle)
        require(pointer, 'Could not lock the clipboard payload.')
        try:
            ctypes.memmove(pointer, raw, len(raw))
        finally:
            kernel.GlobalUnlock(handle)
        require(user.SetClipboardData(13, handle), 'Could not provide the native Unicode clipboard text.')
        handed_off = True
    finally:
        if handle and not handed_off:
            kernel.GlobalFree(handle)
        user.CloseClipboard()



def desktop_environment():
    """Observe the current input desktop; never switch/unlock desktop sessions."""
    user = ctypes.WinDLL('user32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    user.GetProcessWindowStation.argtypes, user.GetProcessWindowStation.restype = [], wintypes.HANDLE
    user.GetThreadDesktop.argtypes, user.GetThreadDesktop.restype = [wintypes.DWORD], wintypes.HANDLE
    user.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    user.OpenInputDesktop.restype = wintypes.HANDLE
    user.CloseDesktop.argtypes, user.CloseDesktop.restype = [wintypes.HANDLE], wintypes.BOOL
    user.GetUserObjectInformationW.argtypes = [wintypes.HANDLE, ctypes.c_int,
        ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    user.GetUserObjectInformationW.restype = wintypes.BOOL
    kernel.GetCurrentThreadId.argtypes, kernel.GetCurrentThreadId.restype = [], wintypes.DWORD
    kernel.ProcessIdToSessionId.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    kernel.ProcessIdToSessionId.restype = wintypes.BOOL
    kernel.WTSGetActiveConsoleSessionId.argtypes, kernel.WTSGetActiveConsoleSessionId.restype = [], wintypes.DWORD

    def object_name(handle):
        require(handle, 'The runner did not expose the requested window-station/desktop handle.')
        name, needed = ctypes.create_unicode_buffer(1024), wintypes.DWORD()
        require(user.GetUserObjectInformationW(handle, 2, name, ctypes.sizeof(name), ctypes.byref(needed)),
                'The runner could not identify its desktop object.')
        return name.value

    session = wintypes.DWORD()
    require(kernel.ProcessIdToSessionId(os.getpid(), ctypes.byref(session)),
            'The runner could not identify the native controller session.')
    report = {'controller_session': session.value,
        'active_console_session': kernel.WTSGetActiveConsoleSessionId(),
        'window_station': object_name(user.GetProcessWindowStation()),
        'thread_desktop': object_name(user.GetThreadDesktop(kernel.GetCurrentThreadId()))}
    incoming = user.OpenInputDesktop(0, False, 0x0001)  # DESKTOP_READOBJECTS only.
    if not incoming:
        report['input_desktop_error'] = ctypes.get_last_error()
        REPORT['desktop_environment'] = report
        checkpoint()
        raise RuntimeError('The runner has no accessible input desktop for actual NVDA keyboard input.')
    try:
        report['input_desktop'] = object_name(incoming)
    finally:
        require(user.CloseDesktop(incoming), 'The runner did not release its observed input desktop.')
    REPORT['desktop_environment'] = report
    checkpoint()
    require(report['thread_desktop'] == report['input_desktop'],
            'The controller desktop differs from the current input desktop; no desktop was switched.')
    # An RDP/disconnected session can differ from the physical console. Do not
    # infer failure from its ID: actual focus, keyboard and NVDA output must pass.
    passed('Win32 exposes the current input desktop to this owned process session')


def selected_source_commit(value=None):
    """Keep source identity separate from a cross-repository workflow event."""
    selected = os.environ.get('GITHUB_SHA') if value is None else value
    if (type(selected) is not str or len(selected) != 40
            or any(character not in '0123456789abcdef' for character in selected)):
        raise ValueError('Qualification requires a full lowercase source commit SHA.')
    return selected


def installed_origin(source_commit=None):
    expected = selected_source_commit(source_commit)
    import bootstrap
    import carr_library
    checkout = Path(__file__).resolve().parents[3]
    namespace = runpy.run_path(str(checkout / 'scripts/ci_check.py'))
    verification = {}
    exec(namespace['INSTALLED_IDENTITY'], verification)
    checked = verification['verify_packaged_python'](checkout,
        {'carr_library': Path(carr_library.__file__).parent, 'bootstrap': Path(bootstrap.__file__).parent})
    actual = subprocess.check_output(['git', '-C', str(checkout.parent), 'rev-parse', 'HEAD'],
                                    text=True, timeout=15).strip()
    require(actual == expected, 'Checked-out source differs from the selected source commit.')
    REPORT['source_commit'] = actual
    REPORT['installed_origin'] = str(Path(carr_library.__file__).resolve())
    REPORT['installed_python_files'] = checked
    passed('actual installed wheel matches every declared source Python file', files=checked)


def launch_application(root, report_dir, index, spy):
    output = (report_dir / f'application-{index}.txt').open('wb')
    process = subprocess.Popen([sys.executable, '-I', '-B', '-m', 'carr_library',
        '--data-dir', str(root), '--ui-language', 'en'], stdin=subprocess.DEVNULL,
        stdout=output, stderr=subprocess.STDOUT, cwd=report_dir)
    output.close()
    desktop = Desktop(process, spy)
    wait_for(desktop.windows, 'The actual installed application did not show a window.', 45)
    desktop.foreground()
    return process, desktop


def open_source(desktop):
    desktop.key('control+r')
    def reader_or_choice():
        names = [desktop.title(handle) for handle in desktop.windows()]
        return names if any(name.startswith('Read book') or name == 'Read a book' for name in names) else None
    names = wait_for(reader_or_choice, 'The keyboard reading command did not open a book chooser.', 35)
    if 'Read a book' in names:
        desktop.key('home')
        desktop.key('enter')
    wait_for(lambda: SOURCE_SENTENCE in desktop.text('Full source page or text segment'),
             'The actual imported source did not open in the native reader.', 35)
    text = desktop.text('Full source page or text segment')
    require(text == SOURCE, 'The reader text differs from the imported original.')
    desktop.read_line('Full source page or text segment', SOURCE_SENTENCE)
    desktop.click('Read aloud from this source...')
    desktop.wait_text(SOURCE_CONTROL, SOURCE_SENTENCE)
    require(desktop.text(SOURCE_CONTROL) == SOURCE, 'The live reader changed its original source.')
    desktop.read_line(SOURCE_CONTROL, SOURCE_SENTENCE)
    desktop.click('Refresh voices and output devices')
    desktop.wait_text(STATUS, 'usable local voices found', timeout=60)


def stop_reading(desktop):
    desktop.click('Stop reading')
    desktop.wait_text(STATUS, 'Reading stopped', timeout=40)
    require(desktop.text(SOURCE_CONTROL) == SOURCE, 'Stop changed the visible original text.')
    desktop.read_line(STATUS, 'Reading stopped')


def close_readers(desktop):
    desktop.click('Close reader')
    wait_for(lambda: not any(desktop.title(handle).startswith('Read aloud') for handle in desktop.windows()),
             'The live reader did not settle and close.')
    require(desktop.text('Full source page or text segment') == SOURCE, 'Closing speech changed the source reader.')
    desktop.key('escape')
    wait_for(lambda: not any(desktop.title(handle).startswith('Read book') for handle in desktop.windows()),
             'The source reader did not return to the library.')


def terminate_owned(process):
    if process is not None and process.poll() is None:
        # Fixed PID from our own live Popen handle; no image-name or unrelated
        # global process termination. The disposable VM contains only fixtures.
        subprocess.run(['taskkill.exe', '/PID', str(process.pid), '/T', '/F'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15, check=False)
        process.wait(timeout=15)


def run(args):
    global DEADLINE, REPORT_PATH
    DEADLINE = time.monotonic() + 600
    require(sys.platform == 'win32' and os.environ.get('GITHUB_ACTIONS') == 'true',
            'Run the keyboard qualification on a disposable Windows Actions runner only.')
    report = args.report.resolve()
    report.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH = report
    expected = selected_source_commit(args.source_commit)
    REPORT['workflow_commit'] = selected_source_commit()
    REPORT['requested_source_commit'] = expected
    phase('Verifying exact upstream preparation and installed candidate')
    preparation = json.loads(args.preparation.read_text(encoding='utf-8'))
    require(preparation['source_commit'] == expected
            and preparation['workflow_commit'] == REPORT['workflow_commit']
            and preparation['status'] == 'PASS',
            'The NVDA preparation receipt is not for this exact source and workflow.')
    executable = Path(preparation['portable']) / 'nvda.exe'
    require(sha256(executable.read_bytes()).hexdigest() == preparation['nvda_executable']['sha256'],
            'The prepared NVDA executable changed before the gate.')
    for entry in preparation['upstream_sources']:
        path = Path(preparation['portable']).parent / entry['destination']
        raw = path.read_bytes()
        require(len(raw) == entry['bytes'] and sha256(raw).hexdigest() == entry['sha256'],
                'An unchanged upstream NVDA test file changed before startup: ' + entry['source'])
    REPORT['nvda_release'], REPORT['nvda_commit'] = preparation['nvda_release'], preparation['nvda_commit']
    REPORT['nvda_executable'] = preparation['nvda_executable']
    private = args.private.resolve()
    private.mkdir(parents=True, exist_ok=False)
    root = private / 'library'
    source = private / 'first-run-original.txt'
    source.write_bytes(SOURCE.encode('utf-8'))
    original_hash = sha256(source.read_bytes()).hexdigest()
    REPORT['original_sha256'] = original_hash
    nvda = application = desktop = spy = None
    try:
        installed_origin(expected)
        desktop_environment()
        phase('Starting the owned official NVDA spy')
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 8270))
        check = subprocess.run([str(executable), '--check-running'], timeout=20, check=False)
        require(check.returncode == 1, 'Another NVDA instance already exists; it was not replaced.')
        with (report.parent / 'nvda-process.txt').open('wb') as output:
            nvda = subprocess.Popen([str(executable), '--minimal', '--no-sr-flag', '--lang=en',
                '--config-path=' + preparation['profile'],
                '--log-file=' + str(report.parent / 'nvda-events.txt'), '--log-level=10'],
                stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT)
        spy = Spy()
        require(nvda.poll() is None, 'The owned NVDA process exited during startup.')
        passed('real pinned NVDA started with its isolated upstream SystemTestSpy profile')
        application, desktop = launch_application(root, report.parent, 1, spy)
        desktop.wait_text('Library operation status', 'Welcome.')
        passed('first launch reached the usable native library window')
        desktop.key('control+n')
        wait_for(lambda: any(desktop.title(handle) == 'New library' for handle in desktop.windows()),
                 'Ctrl+N did not open the actual new-library dialog.')
        desktop.focus(kind=Desktop.EDIT, report=False)
        spy.focus_report('Library name')
        desktop.enter_text('NVDA keyboard qualification')
        desktop.key('enter')
        desktop.focus(kind=Desktop.EDIT, report=False)
        spy.focus_report('Library description')
        desktop.enter_text('Synthetic public qualification text only.')
        desktop.click('OK')
        wait_for(lambda: not any(desktop.title(handle) == 'New library' for handle in desktop.windows()),
                 'The named library was not created.')
        passed('NVDA keyboard created a new library with an accessible name and description')
        desktop.key('control+i')
        wait_for(lambda: any(desktop.title(handle) == 'Import locally owned books' for handle in desktop.windows()),
                 'Ctrl+I did not open the native import picker.')
        desktop.key('alt+n')
        desktop.focus(kind=Desktop.EDIT, report=False)
        spy.focus_report('File name')
        desktop.enter_text(str(source))
        desktop.key('enter')
        desktop.wait_text('Library operation status', '1 of 1 books imported', timeout=90)
        desktop.read_line('Library operation status', '1 of 1 books imported')
        passed('NVDA keyboard imported the actual local text through the native file picker')
        open_source(desktop)
        passed('NVDA read the exact imported source in both native reading views')
        desktop.focus(VOICE, Desktop.COMBO)
        desktop.key('home')
        for _ in range(100):
            selected = desktop.focused()['value']
            if 'sapi5:' in selected and ('en-' in selected or '— en —' in selected):
                break
            before = selected
            desktop.key('downArrow')
            require(desktop.focused()['value'] != before, 'No installed English SAPI voice was reachable.')
        else:
            raise AssertionError('The local voice choice exceeded its bounded inventory.')
        REPORT['selected_voice_label'] = selected
        desktop.focus(LANGUAGE, Desktop.EDIT)
        desktop.enter_text('en-US')
        desktop.click('Prepare first excerpt')
        desktop.wait_text(STATUS, 'Prepared characters', timeout=90)
        desktop.read_line(STATUS, 'Prepared characters')
        saved_path = root / 'state/ui/live-reading.json'
        saved_raw = saved_path.read_bytes()
        saved = json.loads(saved_raw)
        require(saved['preferences']['language'] == 'en-US'
                and saved['preferences']['voice'] in selected
                and saved['preferences']['language_voices'] == [],
                'The actual explicit Prepare action did not retain the exact selected voice and locale.')
        REPORT['preferences'] = saved
        REPORT['preferences_sha256'] = sha256(saved_raw).hexdigest()
        passed('actual Windows SAPI prepared a measured utterance and retained the exact user voice/locale')
        stop_reading(desktop)
        passed('keyboard Stop settled the actual speech owner without changing the source')
        desktop.focus(SOURCE_CONTROL, Desktop.EDIT)
        desktop.key('control+home')
        desktop.click('Read aloud')
        desktop.click('Pause / resume', report=False)
        desktop.wait_text(STATUS, 'paused', timeout=90)
        desktop.read_line(STATUS, 'paused')
        from carr_library.audio.playback import playback_capabilities
        REPORT['playback_devices'] = playback_capabilities()
        REPORT['physical_playback_resume'] = 'NOT_RUN'
        passed('keyboard Pause retained the real reading sequence between utterances')
        stop_reading(desktop)
        close_readers(desktop)
        desktop.key('alt+f4')
        require(application.wait(timeout=30) == 0, 'The installed application did not close normally.')
        application = None
        passed('the actual first-launch process closed normally after Stop')
        application, desktop = launch_application(root, report.parent, 2, spy)
        open_source(desktop)
        desktop.wait_text(STATUS, 'Reading has not started')
        voice = desktop.focus(VOICE, Desktop.COMBO)
        require(saved['preferences']['voice'] in voice['value'], 'Restart selected a different voice.')
        language = desktop.focus(LANGUAGE, Desktop.EDIT)
        require(language['value'] == 'en-US', 'Restart discarded the exact selected locale.')
        require(saved_path.read_bytes() == saved_raw, 'Passive reopen or refresh rewrote the retained preference.')
        desktop.read_line(STATUS, 'Reading has not started')
        passed('restart and fresh enumeration restored the exact passive voice/locale without starting reading')
        desktop.click('Prepare first excerpt')
        desktop.wait_text(STATUS, 'Prepared characters', timeout=90)
        passed('the restored explicitly selected voice prepared real SAPI speech after restart')
        stop_reading(desktop)
        close_readers(desktop)
        desktop.key('alt+f4')
        require(application.wait(timeout=30) == 0, 'The restarted application did not close normally.')
        application = None
        require(sha256(source.read_bytes()).hexdigest() == original_hash, 'The supplied original file changed.')
        passed('all keyboard reading and restart actions preserved the original input bytes')
        REPORT['status'] = 'PASS'
    except BaseException as exc:
        REPORT['status'] = 'FAIL'
        REPORT['error_type'] = type(exc).__name__
        REPORT['error'] = str(exc)
        REPORT['traceback'] = traceback.format_exc()
        if desktop is not None and application is not None and application.poll() is None:
            try:
                REPORT['failure_desktop'] = desktop.diagnostic()
            except Exception as diagnostic_error:
                REPORT['failure_desktop_error'] = str(diagnostic_error)
        print(REPORT['traceback'], flush=True)
    finally:
        if spy is not None:
            try:
                spoken = str(spy.call('get_all_speech'))
                require(len(spoken) <= 2 * 1024 * 1024, 'The synthetic speech transcript exceeded its bound.')
                (report.parent / 'nvda-speech.txt').write_text(spoken, encoding='utf-8')
            except Exception as exc:
                REPORT['speech_transcript_error'] = str(exc)
                REPORT['status'] = 'FAIL'
        try:
            terminate_owned(application)
            if nvda is not None and nvda.poll() is None:
                subprocess.run([str(executable), '--quit'], timeout=20, check=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                nvda.wait(timeout=20)
        except Exception as exc:
            REPORT['cleanup_error'] = str(exc)
            REPORT['status'] = 'FAIL'
        finally:
            try:
                terminate_owned(nvda)
            except Exception as exc:
                REPORT['nvda_cleanup_error'] = str(exc)
                REPORT['status'] = 'FAIL'
        report.write_text(json.dumps(REPORT, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({key: REPORT[key] for key in ('status', 'checks',
            'manual_nvda_acceptance', 'physical_listening', 'acoustic_quality')}, ensure_ascii=False), flush=True)
    return 0 if REPORT['status'] == 'PASS' else 1


if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('--preparation', type=Path, required=True)
    parser.add_argument('--private', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--source-commit',
                        help='Exact source checkout commit; defaults to the workflow event SHA.')
    raise SystemExit(run(parser.parse_args()))
