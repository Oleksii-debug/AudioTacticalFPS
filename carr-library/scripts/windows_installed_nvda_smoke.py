"""Observe real installed Ukrainian controls through private portable NVDA.

Preparation consumes an already downloaded, exact pinned installer. This script
never downloads. Run --prepare after the application is installed; block the
installer EXE before preparation and every returned portable EXE before --run.
The normal NVDA speech pipeline is observed via its UTF-8 IO log. The dedicated
profile uses NVDA's built-in silence synth: audible output and human acceptance
are explicitly NOT_RUN. Neither an existing NVDA instance nor a user profile is
replaced, modified or quit. All started process families have owned Windows Jobs.
"""
import argparse
import ast
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
from hashlib import sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import sys
import threading
from time import monotonic
import traceback

CHECKOUT = Path(__file__).resolve().parents[1]
NVDA = {
    'version': '2026.3.2',
    'tag': 'release-2026.3.2',
    'source_commit': '4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42',
    'filename': 'nvda_2026.3.2.exe',
    'url': 'https://github.com/nvaccess/nvda/releases/download/release-2026.3.2/nvda_2026.3.2.exe',
    'bytes': 70215952,
    'sha256': 'daf2abfe6f94ba4cb842d39f1a65224a6c6954ad1cb965332d554b70169bd13e',
}
MAX_LOG = 4 * 1024 * 1024
PREPARE_SECONDS = 150
RUN_SECONDS = 150
# NVDA rewrites its profile at startup even with save-on-exit disabled.
# Use pinned ConfigObj's canonical indentation/newlines to retain exact bytes.
PROFILE = """schemaVersion = 25
[general]
	language = uk
	saveConfigurationOnExit = False
	askToExit = False
	playStartAndExitSounds = False
	showWelcomeDialogAtStartup = False
	preventDisplayTurningOff = False
[speech]
	synth = silence
[keyboard]
	keyboardLayout = desktop
	NVDAModifierKeys = 6
	handleInjectedKeys = True
[update]
	autoCheck = False
	startupNotification = False
	allowUsageStats = False
	askedAllowUsageStats = True
[addonStore]
	automaticUpdates = disabled
[remote]
	enabled = False
	[[controlServer]]
		autoconnect = False
[development]
	enableScratchpadDir = False
""".replace('\n', '\r\n')
EXPECTED = (
    ('library', 'Бібліотека й тема дослідження', 'initial focus'),
    ('open', 'Відкрити вибрану бібліотеку або тему', 'Tab'),
    ('refresh', 'Оновити бібліотеки й теми', 'Tab'),
    ('status', 'Стан операцій бібліотеки', 'Tab'),
    ('refresh_return', 'Оновити бібліотеки й теми', 'Shift+Tab'),
)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))


def plain(path, directory=False):
    info = path.lstat()
    require(not (getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
            and not path.is_symlink()
            and (stat.S_ISDIR(info.st_mode) if directory else
                 stat.S_ISREG(info.st_mode) and info.st_nlink == 1),
            'Use ordinary unlinked qualification paths: ' + str(path))
    return info


def digest(path, limit=1024 * 1024 * 1024):
    before = plain(path)
    require(before.st_size <= limit, 'Qualification file exceeds its byte limit.')
    value = sha256()
    with path.open('rb') as stream:
        remaining = before.st_size
        while remaining:
            block = stream.read(min(1024 * 1024, remaining))
            require(bool(block), 'Qualification file shortened while reading.')
            value.update(block)
            remaining -= len(block)
        require(not stream.read(1), 'Qualification file grew while reading.')
    after = plain(path)
    require((before.st_size, before.st_mtime_ns, before.st_ino) ==
            (after.st_size, after.st_mtime_ns, after.st_ino), 'Qualification file changed.')
    return value.hexdigest()


def read_log(path):
    if not path.exists():
        return b''
    require(plain(path).st_size <= MAX_LOG, 'NVDA diagnostics exceed the log budget.')
    raw = path.read_bytes()
    require(len(raw) <= MAX_LOG, 'NVDA diagnostics exceed the log budget.')
    return raw


def captured_speech(raw):
    """Require NVDA's actual focus-query input before any accepted speech."""
    text = raw.decode('utf-8', 'replace')
    match = re.search(r'^Input: kb\(desktop\):NVDA\+tab\s*$', text, re.M | re.I)
    if match is None:
        return []
    result = []
    for line in text[match.end():].splitlines():
        if not line.startswith('Speaking '):
            continue
        expression = line[len('Speaking '):]
        if len(expression) > 65536:
            raise ValueError('One NVDA announcement exceeds its text budget.')
        try:
            sequence = ast.parse(expression, mode='eval').body
        except (SyntaxError, RecursionError):
            continue
        if not isinstance(sequence, (ast.List, ast.Tuple)):
            continue
        # Speech command reprs are parsed but never evaluated. Only the literal
        # strings emitted by NVDA's speech logger are retained.
        strings = [item.value for item in sequence.elts
                   if isinstance(item, ast.Constant) and isinstance(item.value, str)]
        if strings:
            result.append(' '.join(strings))
    return result


def desktop_probe():
    path = CHECKOUT / 'scripts/windows_installed_desktop_smoke.py'
    spec = importlib.util.spec_from_file_location('_installed_nvda_desktop_helpers', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def admit(args, report):
    require(sys.platform == 'win32', 'This probe requires actual Windows.')
    probe = desktop_probe()
    bundle, manifest = probe.admit(args)
    report.update(manifest_sha256=manifest, interpreter=str(Path(sys.executable).resolve()),
                  nvda=dict(NVDA), probe_sha256=digest(Path(__file__).resolve()))
    return bundle, probe


def safe_work(bundle, path):
    work = Path(os.path.abspath(path))
    require(not work.is_relative_to(bundle) and not bundle.is_relative_to(work),
            'NVDA qualification must be outside the application bundle.')
    parent = work.parent
    while not parent.exists():
        parent = parent.parent
    for part in (parent, *parent.parents):
        plain(part, directory=True)
    return work


def user32():
    api = ctypes.WinDLL('user32', use_last_error=True)
    api.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    api.FindWindowW.restype = wintypes.HWND
    api.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    api.GetWindowThreadProcessId.restype = wintypes.DWORD
    api.GetForegroundWindow.restype = wintypes.HWND
    api.IsWindow.argtypes = [wintypes.HWND]
    api.IsWindow.restype = wintypes.BOOL
    return api


def nvda_window(api):
    return int(api.FindWindowW('wxWindowClassNR', 'NVDA') or 0)


def owner_pid(api, hwnd):
    owner = wintypes.DWORD()
    api.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
    return owner.value


def refuse_existing_nvda():
    require(not nvda_window(user32()), 'An existing NVDA instance must remain untouched.')


def environment(work):
    values = {key: value for key, value in os.environ.items()
              if not key.upper().startswith(('PYTHON', 'PIP_', 'NVDA_'))
              and key.upper() not in ('SSLKEYLOGFILE', 'FFREPORT')}
    for key, name in (('APPDATA', 'roaming'), ('LOCALAPPDATA', 'local'), ('TEMP', 'temp'), ('TMP', 'temp')):
        target = work / name
        target.mkdir(parents=True, exist_ok=True)
        values[key] = str(target)
    values.update(PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1', HF_HUB_OFFLINE='1',
                  TRANSFORMERS_OFFLINE='1', ORT_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1')
    return values


def nvda_arguments(profile, log):
    # The pinned NVDA entrypoint exits instead of replacing another instance
    # when --ease-of-access is set. This also closes the startup race after our
    # explicit existing-window refusal. Never use global --quit.
    return ['--minimal', '--disable-addons', '--no-sr-flag', '--ease-of-access',
            '--config-path=' + str(profile), '--log-file=' + str(log),
            '--log-level=12', '--lang=uk']


@contextmanager
def owned(command, work, process_log):
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    with process_log.open('wb') as stream:
        child = start_owned_process(command, cwd=work, env=environment(work),
                                    stdout=stream, stderr=stream)
        try:
            yield child
        finally:
            stop_owned_process(child)


def wait_owned(child, deadline, logs, *, observer_error=None):
    while child.poll() is None:
        if observer_error is not None:
            require(not observer_error.exists(), 'The application observer failed; see observer-error.json.')
        require(monotonic() < deadline, 'The owned qualification process timed out.')
        for path in logs:
            read_log(path)
        try:
            child.wait(timeout=.05)
        except subprocess.TimeoutExpired:
            pass
    if observer_error is not None:
        require(not observer_error.exists(), 'The application observer failed; see observer-error.json.')
    require(child.returncode == 0, 'The owned qualification process failed: ' + str(child.returncode))


def inventory(root):
    plain(root, directory=True)
    result, total = {}, 0
    for path in sorted(root.rglob('*')):
        if path.is_dir():
            plain(path, directory=True)
            continue
        info = plain(path)
        total += info.st_size
        require(len(result) < 12000 and total <= 1024 * 1024 * 1024,
                'Portable NVDA exceeds its inventory budget.')
        result[path.relative_to(root).as_posix()] = digest(path)
    require('nvda.exe' in result, 'Portable NVDA executable is missing.')
    require(any(Path(name).name.casefold() == 'copying.txt' for name in result),
            'Keep the original NVDA license in the private portable tree.')
    return result


def prepare(args, report, bundle):
    require(args.installer is not None, '--prepare requires the local pinned installer.')
    installer = args.installer.resolve(strict=True)
    require(plain(installer).st_size == NVDA['bytes'] and digest(installer) == NVDA['sha256'],
            'The NVDA installer differs from the exact published pin.')
    work = safe_work(bundle, args.work_dir)
    require(not os.path.lexists(work), 'Choose a NEW NVDA qualification directory.')
    refuse_existing_nvda()
    work.mkdir(parents=True)
    profile, portable = work / 'profile', work / 'portable'
    profile.mkdir()
    (profile / 'nvda.ini').write_bytes(PROFILE.encode('utf-8'))
    log, output = work / 'prepare-nvda.log', work / 'prepare-process.log'
    command = [str(installer), '--create-portable-silent', '--portable-path=' + str(portable),
               *nvda_arguments(profile, log)]
    with owned(command, work, output) as child:
        wait_owned(child, monotonic() + PREPARE_SECONDS, (log, output))
    refuse_existing_nvda()
    files = inventory(portable)
    require((profile / 'nvda.ini').read_bytes() == PROFILE.encode('utf-8'),
            'Preparation changed the private NVDA configuration.')
    report.update(status='PREPARED', portable_files=files,
                  executables=[str(portable / name) for name in files if name.lower().endswith('.exe')],
                  installer=str(installer), private_profile=str(profile),
                  source_commit=args.source_commit)
    write_json(work / 'prepared.json', report)


def prepared(args, report, bundle):
    work = safe_work(bundle, args.work_dir)
    plain(work, directory=True)
    raw = (work / 'prepared.json').read_bytes()
    require(len(raw) <= 8 * 1024 * 1024, 'Portable preparation receipt is oversized.')
    receipt = json.loads(raw)
    require(receipt.get('status') == 'PREPARED' and receipt.get('nvda') == NVDA
            and receipt.get('source_commit') == args.source_commit
            and receipt.get('manifest_sha256') == report['manifest_sha256'],
            'Portable NVDA preparation belongs to another pin, source or bundle.')
    require(inventory(work / 'portable') == receipt['portable_files'],
            'The prepared portable NVDA files changed.')
    require((work / 'profile/nvda.ini').read_bytes() == PROFILE.encode('utf-8'),
            'The dedicated NVDA profile differs from the fixed qualification profile.')
    return work, receipt


def queue_observer_when_ready(stop, deadline, callback, error_path):
    """Post only after the real entrypoint has created its native main loop."""
    try:
        while not stop.wait(.02):
            require(monotonic() < deadline, 'The application main loop did not become ready.')
            wx = sys.modules.get('wx')
            # wxPyApp publishes GetApp during its native constructor. Do not
            # touch that wrapper while construction/import is still in flight.
            running = getattr(getattr(wx, 'App', None), 'IsMainLoopRunning', None)
            if not callable(running) or not callable(getattr(wx, 'GetApp', None)):
                continue
            if not running():
                continue
            application = wx.GetApp()
            require(application is not None, 'The running application instance is missing.')
            wx.CallAfter(callback, application)
            return True
        return False
    except Exception as error:
        # A daemon-thread exception must fail the owned parent promptly; it
        # must not leave the real desktop idle until the outer deadline.
        write_json(error_path, dict(status='FAIL', error_type=type(error).__name__,
                                   error=str(error), traceback=traceback.format_exc()))
        traceback.print_exc()
        return False


def observe_child(args, report, probe):
    import carr_library
    from carr_library import __main__ as entrypoint, preferences
    origin = probe.load_script('scripts/windows_automatic_ocr_smoke.py')
    package = origin._installed_package_root(
        importlib.metadata.distributions(), carr_library.__file__, CHECKOUT)
    work = args.work_dir.resolve(strict=True)
    private = work / 'application'
    private.mkdir()
    data, settings = private / 'library', private / 'settings.json'
    log = work / 'nvda.log'
    api = user32()
    original_preferences = preferences.preference_file
    preferences.preference_file = lambda: settings
    stop = threading.Event()
    state = {'frame': None, 'application': None, 'errors': [], 'position': 0, 'observations': [], 'closing': False}
    deadline = monotonic() + 85
    report['observations'] = state['observations']

    def close():
        state['closing'] = True
        if state['frame'] is not None:
            state['frame'].Close()

    def fail():
        state['errors'].append(traceback.format_exc())
        close()
        import wx
        wx.GetApp().ExitMainLoop()

    def live(control):
        import wx
        frame = state['frame']
        require(wx.GetApp() is state['application'], 'The observed application instance changed.')
        require(monotonic() < deadline, 'The native NVDA observation timed out.')
        require(api.GetForegroundWindow() == frame.GetHandle(),
                'The actual application lost Windows foreground ownership.')
        require(wx.Window.FindFocus() == control and owner_pid(api, control.GetHandle()) == os.getpid(),
                'The actual native control does not own keyboard focus.')

    def record_when_spoken(control, start, query_deadline):
        import wx
        try:
            live(control)
            raw = read_log(log)
            speech = captured_speech(raw[start:])
            key, label, action = EXPECTED[state['position']]
            if not any(label in item for item in speech):
                require(monotonic() < query_deadline,
                        'NVDA did not report the expected control after NVDA+Tab: ' + label)
                wx.CallLater(30, record_when_spoken, control, start, query_deadline)
                return
            state['observations'].append(dict(control=key, expected_name=label, navigation=action,
                query='NVDA+Tab', speech=speech, log_start=start, log_end=len(raw),
                hwnd=int(control.GetHandle()), app_pid=os.getpid(), native_focus='PASS',
                foreground_owner='PASS'))
            state['position'] += 1
            if state['position'] == len(EXPECTED):
                probe.installed_origins(package, report)
                wx.CallLater(200, close)
            else:
                # NVDA repeats a rapidly repeated focus query as spelling.
                wx.CallLater(900, move_next)
        except Exception:
            fail()

    def query_focus(control):
        import wx
        try:
            live(control)
            start = len(read_log(log))
            simulator = state['simulator']
            require(simulator.KeyDown(wx.WXK_INSERT), 'Insert key-down was not injected.')
            try:
                require(simulator.Char(wx.WXK_TAB), 'NVDA+Tab was not injected.')
            finally:
                require(simulator.KeyUp(wx.WXK_INSERT), 'Insert key-up was not injected.')
            wx.CallLater(30, record_when_spoken, control, start, monotonic() + 10)
        except Exception:
            fail()

    def wait_focus(control, focus_deadline):
        import wx
        try:
            require(monotonic() < focus_deadline, 'Native Tab navigation did not reach the expected control.')
            require(api.GetForegroundWindow() == state['frame'].GetHandle(),
                    'The application does not own foreground for keyboard navigation.')
            if wx.Window.FindFocus() != control:
                wx.CallLater(25, wait_focus, control, focus_deadline)
                return
            wx.CallLater(350, query_focus, control)
        except Exception:
            fail()

    def move_next():
        import wx
        try:
            index = state['position']
            frame = state['frame']
            controls = (frame.choice, frame._shell_buttons[0][0], frame._shell_buttons[1][0],
                        frame.status, frame._shell_buttons[1][0])
            control = controls[index]
            require(control.IsEnabled() and control.IsShownOnScreen(), 'Expected native control is unavailable.')
            require(control.GetName() == EXPECTED[index][1], 'The installed control has an unexpected name.')
            if index == 0:
                frame.Raise()
                control.SetFocus()
            else:
                previous = controls[index - 1]
                live(previous)
                modifiers = wx.MOD_SHIFT if index == 4 else wx.MOD_NONE
                require(state['simulator'].Char(wx.WXK_TAB, modifiers), 'Tab navigation was not injected.')
            wx.CallLater(25, wait_focus, control, monotonic() + 5)
        except Exception:
            fail()

    def start_observer():
        import wx
        from carr_library.ui.desktop_app import DesktopFrame
        try:
            require(monotonic() < deadline, 'The installed desktop did not open.')
            frames = [window for window in wx.GetTopLevelWindows() if type(window) is DesktopFrame]
            if not frames or not frames[0].IsShownOnScreen():
                wx.CallLater(50, start_observer)
                return
            require(len(frames) == 1 and wx.Platform == '__WXMSW__' and wx.IsMainThread(),
                    'Use one actual Windows DesktopFrame on its native event loop.')
            frame = state['frame'] = frames[0]
            require(frame.ui_language == 'uk' and frame.GetTitle() == 'Резонанс',
                    'The real application did not open the Ukrainian desktop.')
            require(frame.library.root.resolve() == data.resolve(),
                    'The desktop opened an unexpected data directory.')
            hwnd = int(frame.GetHandle())
            require(owner_pid(api, hwnd) == os.getpid(), 'The desktop belongs to another process.')
            report['window'] = {'hwnd': hwnd, 'owner_pid': os.getpid(), 'title': frame.GetTitle()}
            state['simulator'] = wx.UIActionSimulator()
            frame.Raise()
            wx.CallLater(350, move_next)
        except Exception:
            fail()

    def start_bound_observer(application):
        import wx
        try:
            require(wx.IsMainThread() and wx.GetApp() is application
                    and application.IsMainLoopRunning(),
                    'The observer did not enter its captured running application.')
            state['application'] = application
            start_observer()
        except Exception:
            fail()

    watcher = threading.Thread(target=queue_observer_when_ready,
        args=(stop, deadline, start_bound_observer, work / 'observer-error.json'),
        name='nvda-desktop-observer', daemon=True)
    watcher.start()
    try:
        code = entrypoint.main(['--data-dir', str(data), '--ui-language', 'uk'])
    finally:
        stop.set()
        watcher.join(timeout=1)
        preferences.preference_file = original_preferences
    require(not state['errors'], '\n'.join(state['errors']))
    require(code == 0 and state['closing'] and len(state['observations']) == len(EXPECTED),
            'The actual desktop did not complete all native NVDA observations.')
    require(not api.IsWindow(report['window']['hwnd']) and not sys.modules['wx'].GetTopLevelWindows(),
            'The owned application window did not close normally.')
    with sqlite3.connect(data / 'library.sqlite') as database:
        require(database.execute('PRAGMA integrity_check').fetchone()[0] == 'ok',
                'The isolated application database failed integrity.')
    report.update(status='PASS', native_application='PASS', sqlite_integrity='PASS')


def validate_observations(observations, raw):
    require(len(observations) == len(EXPECTED), 'Expected five bounded native observations.')
    previous = 0
    for item, (control, label, action) in zip(observations, EXPECTED):
        start, end = item['log_start'], item['log_end']
        require(type(start) is int and type(end) is int and previous <= start < end <= len(raw),
                'NVDA observation log boundaries are inconsistent.')
        speech = captured_speech(raw[start:end])
        require(item['control'] == control and item['expected_name'] == label
                and item['navigation'] == action and item['query'] == 'NVDA+Tab'
                and item['native_focus'] == 'PASS' and item['foreground_owner'] == 'PASS'
                and speech == item['speech'] and any(label in text for text in speech),
                'The retained NVDA log does not support a native observation.')
        previous = end


def run(args, report, bundle):
    work, receipt = prepared(args, report, bundle)
    refuse_existing_nvda()
    log, process_log = work / 'nvda.log', work / 'nvda-process.log'
    require(not log.exists() and not (work / 'application').exists(),
            'Each qualification workspace may be run only once.')
    deadline = monotonic() + RUN_SECONDS
    command = [str(work / 'portable/nvda.exe'), *nvda_arguments(work / 'profile', log)]
    with owned(command, work, process_log) as nvda:
        api = user32()
        startup_deadline = min(deadline, monotonic() + 55)
        while True:
            require(nvda.poll() is None, 'The owned NVDA process exited before observation.')
            require(monotonic() < startup_deadline, 'NVDA did not become ready.')
            current = read_log(log).decode('utf-8', 'replace')
            hwnd = nvda_window(api)
            if ('NVDA initialized' in current and hwnd and owner_pid(api, hwnd) == nvda.pid):
                require('Starting NVDA version ' + NVDA['version'] in current,
                        'The live NVDA version differs from the pinned release.')
                require('Loaded synthDriver silence' in current,
                        'NVDA did not use the dedicated silent qualification profile.')
                report['nvda_pid'] = nvda.pid
                break
            threading.Event().wait(.05)
        child_report, child_log = work / 'application-result.json', work / 'application-process.log'
        child_command = [sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
            '--child', '--bundle', str(bundle), '--source-commit', args.source_commit,
            '--work-dir', str(work), '--report', str(child_report)]
        with owned(child_command, work, child_log) as child:
            wait_owned(child, deadline, (log, process_log, child_log),
                       observer_error=work / 'observer-error.json')
        require(child_report.is_file(), 'The installed native child produced no result.')
        result = json.loads(child_report.read_bytes())
        require(result.get('status') == 'PASS' and result.get('source_commit') == args.source_commit
                and result.get('manifest_sha256') == report['manifest_sha256'],
                'The installed native child did not qualify this bundle.')
        raw = read_log(log)
        validate_observations(result['observations'], raw)
        require(nvda.poll() is None, 'NVDA exited before all observations were verified.')
        report.update(observations=result['observations'], window=result['window'],
                      source_sha256=result['source_sha256'], installed_modules=result['installed_modules'],
                      native_application='PASS', sqlite_integrity=result['sqlite_integrity'])
    refuse_existing_nvda()
    require((work / 'profile/nvda.ini').read_bytes() == PROFILE.encode('utf-8'),
            'The private NVDA configuration changed.')
    report.update(status='PASS', nvda_generated_speech='PASS', native_keyboard='PASS',
                  owned_process_cleanup='PASS', portable_executables=receipt['executables'])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--prepare', action='store_true')
    mode.add_argument('--run', action='store_true')
    mode.add_argument('--child', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--work-dir', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--installer', type=Path)
    args = parser.parse_args(argv)
    report = dict(status='FAIL', source_commit=args.source_commit,
                  nvda_generated_speech='NOT_RUN', native_keyboard='NOT_RUN',
                  synthesizer='silence (dedicated temporary profile)',
                  audio_listening='NOT_RUN', human_nvda_acceptance='NOT_RUN',
                  physical_keyboard='NOT_RUN', braille='NOT_RUN')
    if sys.platform != 'win32':
        report.update(status='NOT_RUN', reason='Actual Windows and the installed bundle are required.')
        write_json(args.report, report)
        return 77
    try:
        bundle, probe = admit(args, report)
        # Activate only the installed bundle's verified native DLL directory.
        from carr_library.native_runtime import activate_bundled_runtime
        native_handle = activate_bundled_runtime()
        if args.prepare:
            prepare(args, report, bundle)
        elif args.child:
            observe_child(args, report, probe)
        else:
            run(args, report, bundle)
    except Exception as error:
        report.update(status='FAIL', error=str(error), traceback=traceback.format_exc())
    finally:
        if not args.child:
            for name in ('prepare-nvda.log', 'prepare-process.log', 'nvda.log',
                         'nvda-process.log', 'application-process.log', 'observer-error.json'):
                path = args.work_dir / name
                if path.is_file():
                    try:
                        raw = read_log(path)
                        artifact = args.report.with_name(args.report.stem + '-' + name)
                        artifact.parent.mkdir(parents=True, exist_ok=True)
                        artifact.write_bytes(raw)
                        report.setdefault('logs', {})[name] = {
                            'path': str(artifact), 'bytes': len(raw), 'sha256': sha256(raw).hexdigest()}
                    except Exception as error:
                        report.update(status='FAIL', log_error=str(error))
    write_json(args.report, report)
    print(json.dumps({key: value for key, value in report.items()
                      if key not in ('portable_files', 'source_sha256', 'traceback')},
                     ensure_ascii=False), flush=True)
    return 0 if report['status'] in ('PASS', 'PREPARED') else 1


if __name__ == '__main__':
    raise SystemExit(main())
