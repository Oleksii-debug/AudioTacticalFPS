"""Observe real NVDA speech for real installed desktop keyboard workflows.

Use a dedicated Windows runner and an official hash-pinned portable NVDA copy.
The observer records only the owned synthetic app's focus/speech. It never
substitutes wx, the application's entrypoint, NVDA speech, or MSAA/UIA providers.
Queued speech proves NVDA execution, not a human listening or Braille result.
"""
import argparse
from hashlib import sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
from time import monotonic, sleep
import traceback
from uuid import uuid4


CHECKOUT = Path(__file__).resolve().parents[1]
PIN = json.loads((Path(__file__).parent / 'nvda-runtime.json').read_text(encoding='utf-8'))


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def load_script(name):
    spec = importlib.util.spec_from_file_location('_nvda_probe_' + Path(name).stem, CHECKOUT / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_json(path, value):
    path.write_bytes((json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))


def unique_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError('Duplicate NVDA evidence field: ' + key)
        value[key] = item
    return value


def read_events(path):
    if not path.exists():
        return []
    with path.open('rb') as stream:
        raw = stream.read(4 * 1024 * 1024 + 1)
    require(len(raw) <= 4 * 1024 * 1024, 'NVDA evidence exceeded its byte allowance.')
    lines = raw.split(b'\n')[:-1]  # The writer may still be completing its last line.
    require(len(lines) <= 10000, 'NVDA evidence exceeded its event allowance.')
    rows = []
    for expected, line in enumerate(lines, 1):
        row = json.loads(line.decode('utf-8'), object_pairs_hook=unique_object)
        require(isinstance(row, dict) and row.get('schema') == 1
                and type(row.get('sequence')) is int and row['sequence'] == expected,
                'NVDA evidence must have a contiguous unique sequence.')
        require(all(type(row.get(key)) is int and row[key] > 0
                    for key in ('target_pid', 'nvda_pid')), 'NVDA evidence lacks real process identities.')
        rows.append(row)
    return rows


def speech_receipt(events, *, after, target_pid, nvda_pid, text):
    for row in events:
        focus = row.get('focus')
        if (row.get('schema') == 1 and row.get('kind') == 'queued_speech'
                and type(row.get('sequence')) is int and row['sequence'] > after
                and row.get('target_pid') == target_pid and row.get('nvda_pid') == nvda_pid
                and isinstance(focus, dict) and focus.get('process_id') == target_pid
                and isinstance(row.get('text'), str) and text.casefold() in row['text'].casefold()):
            return row
    return None


def source_identity(commit):
    require(re.fullmatch(r'[0-9a-f]{40}', commit), 'Use an exact source commit.')
    actual = subprocess.check_output(['git', '--no-replace-objects', 'rev-parse', 'HEAD'],
                                     cwd=CHECKOUT, text=True, timeout=10).strip()
    require(actual == commit, 'The checkout differs from the selected source commit.')
    require(sys.flags.isolated and sys.dont_write_bytecode, 'Use the installed Python with -I -B.')
    import carr_library
    origin = load_script('scripts/windows_automatic_ocr_smoke.py')
    return origin._installed_package_root(
        importlib.metadata.distributions(), carr_library.__file__, CHECKOUT)


def app_child(args, report):
    import ctypes
    from ctypes import wintypes
    from carr_library import __main__ as entrypoint, preferences
    from carr_library.ui.search_labels import search_caption
    root = source_identity(args.source_commit)
    private = args.child_root.resolve(strict=True)
    owner_probe = load_script('scripts/windows_fixture_ownership.py')
    owner_probe.atomic_state(private / 'fixture-ready.json',
                             dict(pid=os.getpid(), nonce=args.child_nonce))
    ready = private / 'start.json'
    deadline = monotonic() + 70
    while not ready.exists():
        require(monotonic() < deadline, 'NVDA did not authorize the app start in time.')
        sleep(.1)
    authorization = owner_probe.read_state(ready)
    require(authorization.get('nonce') == args.child_nonce and
            authorization.get('app_pid') == os.getpid(),
            'The NVDA start authorization belongs to another owned fixture.')
    nvda_pid = authorization['nvda_pid']
    events_path = private / 'nvda-events.jsonl'
    settings = private / 'preferences/settings.json'
    original_preference_file = preferences.preference_file
    preferences.preference_file = lambda: settings
    stop = threading.Event()
    state = dict(phase='startup', since=monotonic(), cursor=0, frame=None, hwnd=0, errors=[])
    report.update(language=args.language, app_pid=os.getpid(), nvda_pid=nvda_pid,
                  speech_checks=[], keyboard=[])
    native = ctypes.WinDLL('user32', use_last_error=True)
    native.IsWindow.argtypes = [wintypes.HWND]
    native.IsWindow.restype = wintypes.BOOL
    native.GetForegroundWindow.restype = wintypes.HWND
    native.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    native.GetWindowThreadProcessId.restype = wintypes.DWORD

    def tick():
        import wx
        from carr_library.ui.desktop_app import DesktopFrame
        simulator = wx.UIActionSimulator()

        def owned_foreground():
            owner = wintypes.DWORD()
            native.GetWindowThreadProcessId(native.GetForegroundWindow(), ctypes.byref(owner))
            require(owner.value == os.getpid(), 'Refusing keyboard input outside the owned app.')

        def key(code, modifiers=wx.MOD_NONE):
            owned_foreground()
            require(simulator.Char(code, modifiers), 'Native keyboard injection failed.')
            report['keyboard'].append(dict(key=code, modifiers=modifiers))

        def type_text(text):
            owned_foreground()
            require(simulator.Text(text.encode('ascii')), 'Native text entry failed.')
            report['keyboard'].append(dict(typed=text))

        def advance(phase):
            state.update(phase=phase, since=monotonic(),
                         cursor=max((row['sequence'] for row in read_events(events_path)), default=0))

        def heard(text):
            row = speech_receipt(read_events(events_path), after=state['cursor'],
                                 target_pid=os.getpid(), nvda_pid=nvda_pid, text=text)
            if row:
                report['speech_checks'].append(dict(phase=state['phase'], expected=text, evidence=row))
            return row is not None

        def dialogs():
            return [w for w in wx.GetTopLevelWindows() if isinstance(w, wx.Dialog) and w.IsShown()]

        try:
            require(wx.Platform == '__WXMSW__' and wx.IsMainThread(), 'Use the real wxMSW event loop.')
            require(monotonic() - state['since'] < 25,
                    'Native keyboard/NVDA stage timed out: ' + state['phase'])
            phase = state['phase']
            name = 'Назва бібліотеки' if args.language == 'uk' else 'Library name'
            description = ('Опис бібліотеки' if args.language == 'uk'
                           else 'Library description')
            if phase == 'startup':
                frames = [w for w in wx.GetTopLevelWindows()
                          if type(w) is DesktopFrame and w.IsShownOnScreen()]
                if frames:
                    require(len(frames) == 1, 'Expected one owned desktop.')
                    frame = state['frame'] = frames[0]
                    require(frame.ui_language == args.language, 'The selected UI language was lost.')
                    require(frame.GetTitle() == ('Резонанс' if args.language == 'uk' else 'Resonance'),
                            'The actual localized desktop did not open.')
                    require(frame.library.root.resolve() == private / 'library',
                            'The real desktop did not open its isolated library.')
                    state['hwnd'] = int(frame.GetHandle())
                    require(native.IsWindow(state['hwnd']), 'The desktop HWND is absent.')
                    frame.Raise()
                    frame.SetFocus()
                    advance('library_name')
                    key(ord('N'), wx.MOD_CONTROL)
            elif phase == 'library_name' and heard(name):
                require(any(isinstance(w, wx.TextEntryDialog) for w in dialogs()),
                        'The spoken library prompt is not a real native text dialog.')
                advance('library_description')
                type_text('NVDA regression library')
                key(wx.WXK_RETURN)
            elif phase == 'library_description' and heard(description):
                advance('confirm_description')
                type_text('Synthetic accessible library')
                key(wx.WXK_TAB)
            elif phase == 'confirm_description':
                focus = wx.Window.FindFocus()
                if focus is not None and focus.GetId() == wx.ID_OK:
                    advance('created')
                    key(wx.WXK_RETURN)
            elif phase == 'created':
                frame = state['frame']
                rows = frame.library.workspaces()
                if frame.active and len(rows) == 1 and not dialogs():
                    require(rows[0].name == 'NVDA regression library'
                            and rows[0].description == 'Synthetic accessible library',
                            'Keyboard-created library data differs from the entered text.')
                    advance('search_query')
                    key(ord('F'), wx.MOD_CONTROL | wx.MOD_ALT)
            elif phase == 'search_query' and heard(search_caption(
                    'Search query (Enter starts search)', args.language).split(' (', 1)[0]):
                advance('search_method')
                key(wx.WXK_TAB)
            elif phase == 'search_method' and heard(search_caption('Retrieval method', args.language)):
                advance('search_closed')
                key(wx.WXK_ESCAPE)
            elif phase == 'search_closed' and not dialogs():
                advance('cancel_name')
                key(ord('N'), wx.MOD_CONTROL)
            elif phase == 'cancel_name' and heard(name):
                advance('cancelled')
                key(wx.WXK_ESCAPE)
            elif phase == 'cancelled' and not dialogs():
                require(len(state['frame'].library.workspaces()) == 1,
                        'Cancelling New library changed durable library data.')
                load_script('scripts/windows_installed_desktop_smoke.py').installed_origins(root, report)
                advance('closing')
                key(wx.WXK_F4, wx.MOD_ALT)
                return
            wx.CallLater(100, tick)
        except Exception:
            state['errors'].append(traceback.format_exc())
            report['failed_phase'] = state['phase']
            for dialog in dialogs():
                if dialog.IsModal():
                    dialog.EndModal(wx.ID_CANCEL)
                else:
                    dialog.Close()
            frame = state['frame']
            if frame is not None:
                wx.CallAfter(frame.Close)
            wx.CallLater(500, wx.GetApp().ExitMainLoop)

    def await_loop():
        while not stop.wait(.05):
            # Let the real entrypoint activate bundled native DLLs and import
            # wx on its main thread before this observer queues any work.
            wx = sys.modules.get('wx')
            if wx is not None and callable(getattr(wx, 'GetApp', None)) and wx.GetApp() is not None:
                wx.CallAfter(tick)
                return

    observer = threading.Thread(target=await_loop, daemon=True)
    observer.start()
    try:
        result = entrypoint.main(['--data-dir', str(private / 'library'),
                                  '--ui-language', args.language])
        import wx
        require(not state['errors'], '\n'.join(state['errors']))
        require(result == 0 and state['phase'] == 'closing', 'The ordinary app exit did not complete.')
        require(not native.IsWindow(state['hwnd']) and not wx.GetTopLevelWindows(),
                'The actual desktop left native top-level windows open.')
        require(len(report['speech_checks']) == 5, 'A required fresh NVDA speech check is absent.')
        report.update(status='PASS', actual_nvda_queued_speech='PASS', native_keyboard='PASS',
                      ordinary_shutdown='PASS', native_window_destroyed=True)
    finally:
        stop.set()
        observer.join(timeout=2)
        preferences.preference_file = original_preference_file


def run_language(args, output, language):
    owner_probe = load_script('scripts/windows_fixture_ownership.py')
    ownership, ownership_origins = owner_probe.installed_owner(CHECKOUT)
    start_owned_process = ownership.start_owned_process
    stop_owned_process = ownership.stop_owned_process
    private = output / language
    private.mkdir()
    config = private / 'nvda-profile'
    plugin = config / 'scratchpad/globalPlugins'
    plugin.mkdir(parents=True)
    shutil.copyfile(Path(__file__).parent / 'nvda_speech_observer.py', plugin / 'resonanceObserver.py')
    (config / 'nvda.ini').write_text(
        '[general]\nshowWelcomeDialogAtStartup = False\naskToExit = False\n'
        'saveConfigurationOnExit = False\n'
        '[speech]\nsynth = espeak\n'
        '[update]\nautoCheck = False\nstartupNotification = False\n'
        '[development]\nenableScratchpadDir = True\n', encoding='utf-8')
    environment = dict(os.environ)
    for name in ('LOCALAPPDATA', 'APPDATA'):
        isolated = private / name.lower()
        isolated.mkdir()
        environment[name] = str(isolated)
    app = nvda = None
    streams = []
    try:
        for name in ('app-process.log', 'nvda-process.log'):
            streams.append((private / name).open('wb'))
        nonce = uuid4().hex
        app = start_owned_process([sys.executable, '-I', '-B', '-X', 'utf8',
            str(Path(__file__).resolve()),
            '--source-commit', args.source_commit, '--output', str(private),
            '--child-root', str(private), '--language', language, '--child-nonce', nonce],
            cwd=str(CHECKOUT), env=environment, stdout=streams[0], stderr=streams[0])
        identity_path = private / 'fixture-ready.json'
        deadline = monotonic() + 40
        while not identity_path.is_file():
            require(app.poll() is None, 'The owned app exited before publishing its fixture identity.')
            require(monotonic() < deadline, 'The owned app did not publish its fixture identity.')
            sleep(.05)
        app_pid = owner_probe.admit_fixture_state(
            app, owner_probe.read_state(identity_path), nonce=nonce)
        write_json(private / 'process-ownership.json',
                   dict(app_launcher_pid=int(app.pid), app_pid=app_pid, nonce=nonce,
                        native_job_membership=True, ownership_origins=ownership_origins))
        environment.update(RESONANCE_NVDA_TARGET_PID=str(app_pid),
            RESONANCE_NVDA_EVENTS=str(private / 'nvda-events.jsonl'),
            RESONANCE_NVDA_STOP=str(private / 'stop-nvda'))
        nvda = start_owned_process([str(args.nvda_exe), '--minimal', '--config-path=' + str(config),
            '--log-file=' + str(private / 'nvda.log'), '--log-level=20', '--lang=' + language],
            cwd=str(args.nvda_exe.parent), env=environment, stdout=streams[1], stderr=streams[1])
        deadline = monotonic() + 50
        receipt = None
        while receipt is None:
            require(app.poll() is None and nvda.poll() is None, 'An owned app or NVDA exited before readiness.')
            require(monotonic() < deadline, 'The real NVDA observer did not become ready in time.')
            receipt = next((row for row in read_events(private / 'nvda-events.jsonl')
                            if row.get('kind') == 'observer_ready'), None)
            if receipt is None:
                sleep(.1)
        nvda_pid = owner_probe.admit_live_member(nvda, receipt['nvda_pid'])
        owner_probe.require_live_member(app, app_pid)
        require(receipt.get('version') == PIN['version']
                and receipt['target_pid'] == app_pid and receipt.get('synthesizer') == 'espeak',
                'The actual owned NVDA version or active speech synthesizer is unexpected. '
                + json.dumps({
                    'expected': {'version': PIN['version'], 'synthesizer': 'espeak',
                                 'target_pid': app_pid},
                    'observed': {key: receipt.get(key) for key in
                                 ('version', 'synthesizer', 'target_pid')},
                }, ensure_ascii=True, sort_keys=True))
        owner_probe.atomic_state(private / 'start.json',
                                 dict(nvda_pid=nvda_pid, app_pid=app_pid, nonce=nonce))
        require(app.wait(timeout=200) == 0, 'The installed keyboard/NVDA child failed; inspect its report.')
        require(owner_probe.completed_member_exit(app, app_pid) == 0,
                'The admitted GUI interpreter did not exit successfully.')
        result = json.loads((private / 'result.json').read_text(encoding='utf-8'))
        require(result.get('status') == 'PASS' and result.get('app_pid') == app_pid
                and result.get('nvda_pid') == nvda_pid,
                'The installed child report differs from the admitted native processes.')
        (private / 'stop-nvda').touch()
        require(nvda.wait(timeout=20) == 0, 'The owned NVDA process did not exit ordinarily.')
        require(owner_probe.completed_member_exit(nvda, nvda_pid) == 0,
                'The admitted NVDA observer process did not exit successfully.')
        stop_owned_process(app)
        stop_owned_process(nvda)
        result.update(nvda_runtime=receipt, nvda_ordinary_exit='PASS',
                      app_launcher_pid=int(app.pid), nvda_launcher_pid=int(nvda.pid),
                      fixture_nonce=nonce, native_job_membership='PASS',
                      owned_families_quiescent='PASS')
        write_json(private / 'result.json', result)
        return result
    finally:
        if app is not None:
            stop_owned_process(app)
        if nvda is not None:
            (private / 'stop-nvda').touch(exist_ok=True)
            try:
                nvda.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
            stop_owned_process(nvda)
        for stream in streams:
            stream.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--nvda-exe', type=Path)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--child-root', type=Path)
    parser.add_argument('--child-nonce')
    parser.add_argument('--language', choices=('en', 'uk'))
    args = parser.parse_args(argv)
    if sys.platform != 'win32':
        print('This acceptance requires an actual Windows desktop and NVDA.', file=sys.stderr)
        return 77
    report = dict(schema=1, status='FAIL', source_commit=args.source_commit,
                  scope='Installed desktop, library creation/cancel and Search Center keyboard navigation',
                  manual_nvda='NOT_RUN', auditory_quality='NOT_RUN', physical_braille='NOT_RUN')
    output_owned = args.child_root is not None
    try:
        if args.child_root:
            require(args.language is not None and args.output.resolve() == args.child_root.resolve()
                    and type(args.child_nonce) is str
                    and re.fullmatch('[0-9a-f]{32}', args.child_nonce) is not None,
                    'The internal child requires its private output and fresh launch nonce.')
            app_child(args, report)
        else:
            source_identity(args.source_commit)
            require(args.nvda_exe is not None, 'Select the verified portable NVDA executable.')
            args.nvda_exe = args.nvda_exe.resolve(strict=True)
            existing = subprocess.run([str(args.nvda_exe), '--check-running'],
                                      capture_output=True, timeout=15, check=False)
            require(existing.returncode == 1, 'Refusing to replace an already-running NVDA instance.')
            args.output = args.output.resolve()
            args.output.mkdir(parents=True, exist_ok=False)
            output_owned = True
            report.update(nvda_pin=PIN, nvda_exe_sha256=sha256(args.nvda_exe.read_bytes()).hexdigest())
            report['languages'] = [run_language(args, args.output, language) for language in ('en', 'uk')]
            report['status'] = 'PASS'
    except Exception:
        report['error'] = traceback.format_exc()
    if output_owned:
        write_json(args.output / 'result.json', report)
    print(json.dumps({key: value for key, value in report.items()
                      if key not in ('languages', 'source_sha256')}, ensure_ascii=False))
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
