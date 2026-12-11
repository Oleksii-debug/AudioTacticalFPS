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


CHECKOUT = Path(__file__).resolve().parents[1]
PIN = json.loads((Path(__file__).parent / 'nvda-runtime.json').read_text(encoding='utf-8'))
SYNTHESIZERS = ('espeak', 'oneCore')


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def nvda_profile(synthesizer):
    require(synthesizer in SYNTHESIZERS, 'Select an explicit real NVDA speech synthesizer.')
    return ('[general]\nshowWelcomeDialogAtStartup = False\naskToExit = False\n'
            'saveConfigurationOnExit = False\n'
            '[speech]\nsynth = ' + synthesizer + '\n'
            '[update]\nautoCheck = False\nstartupNotification = False\n'
            '[development]\nenableScratchpadDir = True\n')


def require_nvda_identity(receipt, *, target_pid, nvda_pid, synthesizer):
    require(synthesizer in SYNTHESIZERS, 'Select an explicit real NVDA speech synthesizer.')
    require(receipt.get('version') == PIN['version'] and receipt.get('nvda_pid') == nvda_pid
            and receipt.get('target_pid') == target_pid
            and receipt.get('synthesizer') == synthesizer,
            'The actual owned NVDA version or selected speech synthesizer is unexpected.')


def load_script(name):
    spec = importlib.util.spec_from_file_location('_nvda_probe_' + Path(name).stem, CHECKOUT / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_json(path, value):
    path.write_bytes((json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))


def print_child_failure(path):
    """Keep the original child failure visible on legacy Windows consoles."""
    try:
        with path.open('rb') as stream:
            message = stream.read(65536).decode('utf-8', errors='replace')
    except FileNotFoundError:
        return
    except OSError as exc:
        message = f'Unable to read child failure report: {exc}'
    # Escape only non-ASCII characters, retaining JSON syntax and supplementary
    # Unicode as JSON surrogate pairs. The private UTF-8 report stays unchanged.
    escaped = re.sub(r'[^\x00-\x7f]',
                     lambda match: json.dumps(match.group(), ensure_ascii=True)[1:-1],
                     message)
    print('ACTUAL_NVDA_CHILD_FAILURE ' + escaped, flush=True)


def print_report_summary(report):
    print(json.dumps({key: value for key, value in report.items()
                      if key not in ('languages', 'source_sha256')}, ensure_ascii=True))


def publish_startup(path, value):
    """Publish a complete private handshake before its other process reads it."""
    pending = path.with_name(path.name + '.pending')
    with pending.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=False)
        stream.write('\n')
    pending.replace(path)


def owned_app_identity(process, path, *, source_commit, child_root):
    """Bind the real interpreter, which can differ from a Windows venv launcher."""
    import ctypes
    from carr_library.audio.windows_job import BOOL, JobProcess

    with path.open('rb') as stream:
        raw = stream.read(16385)
    require(len(raw) <= 16384, 'The app startup identity exceeds its byte allowance.')
    identity = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object)
    require(isinstance(identity, dict) and set(identity) == {
                'schema', 'kind', 'app_pid', 'source_commit', 'child_root', 'python'}
            and type(identity.get('schema')) is int and identity['schema'] == 1
            and identity.get('kind') == 'app_ready'
            and type(identity.get('app_pid')) is int and 0 < identity['app_pid'] <= 0xffffffff
            and identity.get('source_commit') == source_commit
            and identity.get('child_root') == str(child_root.resolve(strict=True))
            and identity.get('python') == str(Path(sys.executable).resolve(strict=True)),
            'The real installed app startup identity is unexpected.')
    require(isinstance(process, JobProcess) and process._job and process.poll() is None,
            'The app identity requires a live privately owned Windows process job.')
    # Enumerate only this existing private job and retain its exact native
    # handles on the owner. IsProcessInJob refuses a recycled or foreign PID;
    # those retained handles are released by the ordinary owned-family cleanup.
    process._capture_members(monotonic() + 5)
    pid = identity['app_pid']
    handle = process._members.get(pid)
    require(handle, 'The actual app interpreter is not a member of its owned job.')
    belongs = BOOL()
    require(process._api.IsProcessInJob(handle, process._job, ctypes.byref(belongs))
            and belongs.value
            and process._api.WaitForSingleObject(handle, 0) == 0x102,
            'The actual app interpreter is not live inside its owned job.')
    return pid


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


def speech_receipt(events, *, after, target_pid, nvda_pid, synthesizer, text):
    require(synthesizer in SYNTHESIZERS, 'Select an explicit real NVDA speech synthesizer.')
    for row in events:
        focus = row.get('focus')
        if (row.get('schema') == 1 and row.get('kind') == 'queued_speech'
                and type(row.get('sequence')) is int and row['sequence'] > after
                and row.get('target_pid') == target_pid and row.get('nvda_pid') == nvda_pid
                and row.get('synthesizer') == synthesizer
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


def native_menu_matches(menu, command_ids):
    """Use the complete native command inventory across distinct wx wrappers."""
    if menu is None or not command_ids or len(command_ids) > 64:
        return False
    observed = tuple(item.GetId() for item in menu.GetMenuItems() if not item.IsSeparator())
    return observed == command_ids and len(set(observed)) == len(observed)


def app_child(args, report):
    import ctypes
    from ctypes import wintypes
    from carr_library import __main__ as entrypoint, preferences
    from carr_library.ui.search_labels import search_caption
    root = source_identity(args.source_commit)
    private = args.child_root.resolve(strict=True)
    publish_startup(private / 'app-identity.json', dict(
        schema=1, kind='app_ready', app_pid=os.getpid(), source_commit=args.source_commit,
        child_root=str(private), python=str(Path(sys.executable).resolve(strict=True))))
    ready = private / 'start.json'
    deadline = monotonic() + 70
    while not ready.exists():
        require(monotonic() < deadline, 'NVDA did not authorize the app start in time.')
        sleep(.1)
    authorization = json.loads(ready.read_text(encoding='utf-8'), object_pairs_hook=unique_object)
    require(authorization.get('app_pid') == os.getpid()
            and type(authorization.get('nvda_pid')) is int and authorization['nvda_pid'] > 0,
            'NVDA startup authorization names another actual app process.')
    nvda_pid = authorization['nvda_pid']
    events_path = private / 'nvda-events.jsonl'
    settings = private / 'preferences/settings.json'
    original_preference_file = preferences.preference_file
    preferences.preference_file = lambda: settings
    stop = threading.Event()
    state = dict(phase='startup', since=monotonic(), cursor=0, frame=None, hwnd=0, errors=[])
    report.update(language=args.language, app_pid=os.getpid(), nvda_pid=nvda_pid,
                  speech_checks=[], keyboard=[])
    # Independent literal UA/EN expectations for the real native UI.
    # No supplied worker, model or recording is admitted in this probe.
    transcription = {
        'en': dict(menu='&Tools', item='Local speech &transcription...',
                   dialog='Local speech transcription workspace',
                   status='Transcription operation status and measured progress',
                   listed='0 saved local jobs. Select a job and review its frozen settings.',
                   picker='Pic&k saved runtime...',
                   error='No enabled transcription runtime is registered. Use Engine settings to review an installed manifest.'),
        'uk': dict(menu='Інструменти (&T)', item='Локальна транскрипція мовлення... (&T)',
                   dialog='Робоче вікно локального розпізнавання мовлення',
                   status='Стан розпізнавання та фактичний перебіг обробки',
                   listed='Збережених локальних завдань: 0. Виберіть завдання та перегляньте зафіксовані налаштування.',
                   picker='Вибрати збережене середовище... (&K)',
                   error='Немає зареєстрованого увімкненого середовища розпізнавання. Перевірте встановлений маніфест у налаштуваннях рушіїв.'),
    }[args.language]
    report['transcription'] = dict(status='FAIL', speech_checks=[], menu_opened=False,
                                  menu_closed=False, worker_execution='NOT_RUN')
    native = ctypes.WinDLL('user32', use_last_error=True)
    native.IsWindow.argtypes = [wintypes.HWND]
    native.IsWindow.restype = wintypes.BOOL
    native.GetForegroundWindow.restype = wintypes.HWND
    native.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    native.GetWindowThreadProcessId.restype = wintypes.DWORD
    native.GetMenu.argtypes = [wintypes.HWND]
    native.GetMenu.restype = wintypes.HANDLE
    native.GetMenuItemCount.argtypes = [wintypes.HANDLE]
    native.GetMenuItemCount.restype = ctypes.c_int
    native.GetMenuStringW.argtypes = [wintypes.HANDLE, wintypes.UINT,
                                      wintypes.LPWSTR, ctypes.c_int, wintypes.UINT]
    native.GetMenuStringW.restype = ctypes.c_int
    native.GetMenuItemID.argtypes = [wintypes.HANDLE, ctypes.c_int]
    native.GetMenuItemID.restype = wintypes.UINT
    native.GetMenuState.argtypes = [wintypes.HANDLE, wintypes.UINT, wintypes.UINT]
    native.GetMenuState.restype = wintypes.UINT
    native.GetSubMenu.argtypes = [wintypes.HANDLE, ctypes.c_int]
    native.GetSubMenu.restype = wintypes.HANDLE
    native.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
    native.MapVirtualKeyW.restype = wintypes.UINT
    native.GetAsyncKeyState.argtypes = [ctypes.c_int]
    native.GetAsyncKeyState.restype = ctypes.c_short

    # INPUT must have the full Win32 union, including the larger mouse
    # member, even when only keyboard events are sent (x86/x64 ABI).
    class MouseInput(ctypes.Structure):
        _fields_ = [('dx', wintypes.LONG), ('dy', wintypes.LONG),
                    ('mouseData', wintypes.DWORD), ('dwFlags', wintypes.DWORD),
                    ('time', wintypes.DWORD), ('dwExtraInfo', ctypes.c_size_t)]

    class KeyboardInput(ctypes.Structure):
        _fields_ = [('wVk', wintypes.WORD), ('wScan', wintypes.WORD),
                    ('dwFlags', wintypes.DWORD), ('time', wintypes.DWORD),
                    ('dwExtraInfo', ctypes.c_size_t)]

    class HardwareInput(ctypes.Structure):
        _fields_ = [('uMsg', wintypes.DWORD), ('wParamL', wintypes.WORD),
                    ('wParamH', wintypes.WORD)]

    class InputUnion(ctypes.Union):
        _fields_ = [('mi', MouseInput), ('ki', KeyboardInput), ('hi', HardwareInput)]

    class NativeInput(ctypes.Structure):
        _fields_ = [('type', wintypes.DWORD), ('value', InputUnion)]

    native.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(NativeInput), ctypes.c_int]
    native.SendInput.restype = wintypes.UINT

    def pressed_modifiers():
        return [vk for vk in (0x10, 0x11, 0x12, 0x5b, 0x5c)
                if native.GetAsyncKeyState(vk) & 0x8000]

    def send_keys(sequence):
        # Queue complete chords in one call: do not leave Alt held by a
        # synchronous GUI-thread simulator entering a modal menu loop.
        # Use real scan codes, including E0 for cursor keys, not scan=0.
        require(ctypes.sizeof(NativeInput) == (40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28),
                'Unexpected Win32 INPUT ABI.')
        inputs = (NativeInput * len(sequence))()
        for index, (vk, release) in enumerate(sequence):
            scan = native.MapVirtualKeyW(vk, 4)
            require(scan & 0xff and scan >> 8 in (0, 0xe0),
                    'Cannot map the requested native keyboard scan code.')
            flags = 0x8 | (0x1 if scan >> 8 == 0xe0 else 0) | (0x2 if release else 0)
            inputs[index].type = 1
            inputs[index].value.ki = KeyboardInput(0, scan & 0xff, flags, 0, 0)
        ctypes.set_last_error(0)
        sent = native.SendInput(len(inputs), inputs, ctypes.sizeof(NativeInput))
        require(sent == len(inputs),
                f'Incomplete native SendInput: {sent}/{len(inputs)}, error={ctypes.get_last_error()}.')

    class GuiThreadInfo(ctypes.Structure):
        _fields_ = [('cbSize', wintypes.DWORD), ('flags', wintypes.DWORD),
                    ('hwndActive', wintypes.HWND), ('hwndFocus', wintypes.HWND),
                    ('hwndCapture', wintypes.HWND), ('hwndMenuOwner', wintypes.HWND),
                    ('hwndMoveSize', wintypes.HWND), ('hwndCaret', wintypes.HWND),
                    ('rcCaret', wintypes.RECT)]

    native.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GuiThreadInfo)]
    native.GetGUIThreadInfo.restype = wintypes.BOOL

    def native_inventory(submenu, expected):
        # Match the entire ordered wx inventory before associating native
        # positions with wx command IDs. Negative wx IDs can be represented
        # as a UINT or its low word. Never query by command ID or accept aliases.
        count = native.GetMenuItemCount(submenu)
        rows = []
        valid = count == len(expected) and 0 < count <= 64
        if not 0 < count <= 64:
            return False, rows
        for position in range(count):
            label = ctypes.create_unicode_buffer(512)
            length = native.GetMenuStringW(submenu, position, label, len(label), 0x400)
            flags = native.GetMenuState(submenu, position, 0x400)
            command = native.GetMenuItemID(submenu, position)
            row = dict(position=position, native_id=int(command), label=label.value,
                       flags=int(flags), wx_id=None, matches=False)
            if position < len(expected):
                wx_id, wx_label, enabled = expected[position]
                row['wx_id'] = wx_id
                if wx_id is None:
                    row['matches'] = (flags != 0xffffffff and bool(flags & 0x800)
                                      and length == 0 and not label.value)
                else:
                    representations = {wx_id & 0xffffffff}
                    if wx_id < 0:
                        representations.add(wx_id & 0xffff)
                    row['matches'] = (flags != 0xffffffff and not flags & 0x800
                                      and 0 < length < len(label) - 1
                                      and label.value == wx_label
                                      and command in representations
                                      and bool(not flags & 0x3) == enabled
                                      and not native.GetSubMenu(submenu, position))
            rows.append(row)
        ids = [row['native_id'] for row in rows if row['wx_id'] is not None]
        valid = (valid and all(row['matches'] for row in rows)
                 and len(set(ids)) == len(ids)
                 and len(ids) == sum(item[0] is not None for item in expected))
        return valid, rows

    def drive_transcription_popup(record, submenu, expected, unique_mnemonic, deadline, cursor):
        """Continue real keyboard input while Windows owns its modal menu loop.

        wx timers may stop dispatching while Char('T') is inside the native
        menu loop. This thread never calls wx or an application handler; it
        checks the actual owned Win32 menu and delivers ordinary keystrokes.
        """
        hwnd = state['hwnd']
        thread_id = native.GetWindowThreadProcessId(hwnd, None)

        def popup_snapshot():
            info = GuiThreadInfo()
            info.cbSize = ctypes.sizeof(info)
            foreground = native.GetForegroundWindow()
            pid = wintypes.DWORD()
            native.GetWindowThreadProcessId(foreground, ctypes.byref(pid))
            observed = bool(thread_id and native.GetGUIThreadInfo(thread_id, ctypes.byref(info)))
            valid, inventory = native_inventory(submenu, expected)
            highlighted = [row['wx_id'] for row in inventory
                           if row['wx_id'] is not None and row['matches']
                           and row['flags'] & 0x80 and not row['flags'] & 0x3]
            return dict(foreground=int(foreground or 0), foreground_pid=int(pid.value),
                        expected_hwnd=int(hwnd), thread_id=int(thread_id), observed=observed,
                        flags=int(info.flags), menu_owner=int(info.hwndMenuOwner or 0),
                        active=int(info.hwndActive or 0), focus=int(info.hwndFocus or 0),
                        menu_opened=bool(record['menu_opened']),
                        menu_commands=list(record['observed_menu_open_commands']),
                        native_inventory_valid=valid, native_inventory=inventory,
                        highlighted=highlighted, pressed_modifiers=pressed_modifiers())

        def owned_menu_mode(p):
            return (p['foreground'] == hwnd and p['foreground_pid'] == os.getpid()
                    and p['observed'] and p['menu_owner'] == hwnd
                    and p['flags'] & 0x4 and not p['flags'] & 0x8)

        def owned_popup(snapshot=None):
            p = snapshot if snapshot is not None else popup_snapshot()
            # A menu-bar dropdown need not be a TrackPopupMenu popup.
            # Require the exact owned foreground/menu owner, actual wx menu
            # inventory event and a highlighted enabled native command in
            # the already verified Tools submenu instead of relying on the
            # GUI_POPUPMENUMODE bit alone. System menus remain forbidden.
            return (owned_menu_mode(p) and p['menu_opened']
                    and p['native_inventory_valid'] and len(p['highlighted']) == 1)

        def native_key(code):
            require(not stop.is_set() and owned_popup(),
                    'Refusing popup keyboard input outside the owned native menu.')
            require(not pressed_modifiers(), 'Refusing menu traversal with a held modifier.')
            send_keys(((code, False), (code, True)))
            report['keyboard'].append(dict(key=code, modifiers=0))
            print('TRANSCRIPTION_POPUP_KEY ' + str(code), flush=True)

        try:
            require(thread_id and submenu, 'The actual native Tools popup is absent.')
            last_snapshot = None
            diagnostics = []
            record['popup_diagnostics'] = diagnostics
            while monotonic() < deadline and not stop.is_set():
                snapshot = popup_snapshot()
                events = read_events(events_path)
                focus_rows = [row for row in events
                              if row['sequence'] > cursor and row['kind'] == 'focus'
                              and row.get('target_pid') == os.getpid()
                              and row.get('nvda_pid') == nvda_pid
                              and isinstance(row.get('focus'), dict)
                              and row['focus'].get('process_id') == os.getpid()
                              and row['focus'].get('role') == 'MENUITEM'
                              and row['focus'].get('window_handle') != hwnd]
                snapshot['fresh_menu_focus'] = [row['sequence'] for row in focus_rows]
                if snapshot != last_snapshot:
                    last_snapshot = snapshot
                    if len(diagnostics) < 32:
                        diagnostics.append(snapshot)
                        print('TRANSCRIPTION_POPUP_STATE ' + json.dumps(snapshot), flush=True)
                if owned_popup(snapshot) and focus_rows and not snapshot['pressed_modifiers']:
                    break
                sleep(.05)
            else:
                print('TRANSCRIPTION_POPUP_LAST ' + json.dumps(last_snapshot), flush=True)
                raise AssertionError('The real Tools popup and fresh NVDA menu-item focus were not observed.')
            record['native_popup_observed'] = True
            print('TRANSCRIPTION_POPUP_OBSERVED', flush=True)
            if unique_mnemonic:
                # The wx/native menu inventory and unique enabled target
                # mnemonic have already been checked on the GUI thread.
                native_key(ord('T'))
                return
            visited = set()
            previous = None
            previous_snapshot = None
            while monotonic() < deadline and not stop.is_set():
                snapshot = popup_snapshot()
                if snapshot != previous_snapshot:
                    previous_snapshot = snapshot
                    print('TRANSCRIPTION_TRAVERSAL_STATE ' + json.dumps(snapshot), flush=True)
                require(owned_popup(snapshot), 'Tools popup closed before the exact command was selected.')
                highlighted = snapshot['highlighted']
                if highlighted and highlighted[0] != previous:
                    previous = highlighted[0]
                    if previous == record['target_command']:
                        native_key(0x0d)  # Return on the exact highlighted command.
                        return
                    require(previous not in visited, 'Native menu traversal wrapped before the target.')
                    visited.add(previous)
                    native_key(0x28)  # Down, then require a fresh actual highlight.
                sleep(.05)
            raise AssertionError('Native menu traversal did not reach the exact target in time.')
        except Exception:
            record['menu_driver_error'] = traceback.format_exc()
            print('TRANSCRIPTION_POPUP_FAILURE ' + record['menu_driver_error'], flush=True)
            # Unwind an owned native menu on failure so the original FAIL
            # reaches the parent. Never dismiss another process's window.
            # Cleanup does not require the failed inventory predicate;
            # it only sends Escape to our verified menu owner, still FAIL.
            if not stop.is_set() and owned_menu_mode(popup_snapshot()):
                send_keys(((0x1b, False), (0x1b, True)))
                print('TRANSCRIPTION_POPUP_FAILURE_ESCAPE', flush=True)

    def tick():
        import wx
        from carr_library.ui.desktop_app import DesktopFrame, DesktopSearchPanel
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
                                 target_pid=os.getpid(), nvda_pid=nvda_pid, synthesizer=args.synthesizer, text=text)
            if row:
                report['speech_checks'].append(dict(phase=state['phase'], expected=text, evidence=row))
            return row is not None

        def dialogs():
            return [w for w in wx.GetTopLevelWindows() if isinstance(w, wx.Dialog) and w.IsShown()]

        def descendants(window):
            for child in window.GetChildren():
                yield child
                yield from descendants(child)

        def focused(control):
            focus = wx.Window.FindFocus()
            return focus is not None and focus.GetHandle() == control.GetHandle()

        def transcription_control():
            windows = dialogs()
            if not windows:
                return None
            require(len(windows) == 1 and windows[0].IsModal()
                    and windows[0].GetName() == transcription['dialog'],
                    'Expected the real localized transcription modal, not another window.')
            controls = [child for child in descendants(windows[0])
                        if isinstance(child, wx.TextCtrl) and child.GetName() == transcription['status']]
            require(len(controls) == 1 and not controls[0].IsEditable(),
                    'Expected one named read-only transcription status control.')
            return windows[0], controls[0]

        def begin_status_focus(phase, control):
            advance(phase)
            state['transcription_tabs'] = 0
            # Force a new focus announcement if the status already has focus.
            if focused(control):
                state['transcription_tabs'] += 1
                key(wx.WXK_TAB)

        def status_spoken(control, value, prefix):
            if not focused(control):
                require(state['transcription_tabs'] < 80,
                        'The transcription status could not be reached by native Tab.')
                state['transcription_tabs'] += 1
                key(wx.WXK_TAB)
                return False
            require(control.GetValue() == value, 'Native status changed before speech verification.')
            events = [row for row in read_events(events_path)
                      if isinstance(row.get('focus'), dict)
                      and row['focus'].get('name') == transcription['status']
                      and row['focus'].get('value') == value]
            records = report['transcription']['speech_checks']
            for kind, expected in ((prefix + '_name', transcription['status']),
                                   (prefix + '_value', value.split('.', 1)[0])):
                if any(row['kind'] == kind for row in records):
                    continue
                row = speech_receipt(events, after=state['cursor'], target_pid=os.getpid(),
                                     nvda_pid=nvda_pid, synthesizer=args.synthesizer, text=expected)
                if row is not None:
                    records.append(dict(kind=kind, expected=expected, evidence=row))
            return {prefix + '_name', prefix + '_value'} <= {row['kind'] for row in records}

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
                    panels = [(index, frame.book.GetPage(index))
                              for index in range(frame.book.GetPageCount())
                              if isinstance(frame.book.GetPage(index), DesktopSearchPanel)]
                    require(len(panels) == 1, 'Expected one native desktop search panel.')
                    index, panel = panels[0]
                    frame.book.ChangeSelection(index)
                    panel.query.SetFocus()
                    menus = [(frame.menu_bar.GetMenu(i), frame.menu_bar.GetMenuLabel(i))
                             for i in range(frame.menu_bar.GetMenuCount())
                             if re.search(r'(?<!&)&[Aa](?!&)', frame.menu_bar.GetMenuLabel(i))]
                    require(len(menus) == 1, 'Academic must own a unique Alt+A menu mnemonic.')
                    academic, label = menus[0]
                    require(label == ('Академічна бібліотека (&A)'
                                      if args.language == 'uk' else '&Academic'),
                            'Alt+A resolved to a different localized menu.')
                    commands = tuple(item.GetId() for item in academic.GetMenuItems()
                                     if not item.IsSeparator())
                    require(native_menu_matches(academic, commands),
                            'Academic menu commands must be nonempty, bounded and unique.')
                    state['academic_menu_commands'] = commands
                    report['academic_menu'] = dict(label=label, command_ids=list(commands),
                                                  opened=False, closed=False)

                    def opened(event):
                        if native_menu_matches(event.GetMenu(), state['academic_menu_commands']):
                            report['academic_menu']['opened'] = True
                        event.Skip()

                    def closed(event):
                        if (native_menu_matches(event.GetMenu(), state['academic_menu_commands'])
                                and report['academic_menu']['opened']):
                            report['academic_menu']['closed'] = True
                        event.Skip()

                    frame.Bind(wx.EVT_MENU_OPEN, opened)
                    frame.Bind(wx.EVT_MENU_CLOSE, closed)
                    advance('academic_focused')
            elif phase == 'academic_focused':
                focus = wx.Window.FindFocus()
                if focus is not None and focus is state['frame'].book.GetCurrentPage().query:
                    advance('academic_open')
                    # A native menu can run a nested event loop during Char.
                    # Arm the continuation before dispatching real Alt+A.
                    wx.CallLater(100, tick)
                    key(ord('A'), wx.MOD_ALT)
                    return
            elif phase == 'academic_open' and report['academic_menu']['opened']:
                require(not dialogs(), 'Alt+A opened a dialog instead of the Academic menu.')
                advance('academic_closed')
                key(wx.WXK_ESCAPE)
            elif phase == 'academic_closed' and report['academic_menu']['closed']:
                require(not dialogs(), 'Closing Academic unexpectedly opened a dialog.')
                # The first Escape closes the dropdown; leave native menubar
                # keyboard mode before exercising the next accelerator.
                advance('academic_left')
                key(wx.WXK_ESCAPE)
            elif phase == 'academic_left':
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
                frame = state['frame']
                menus = [(frame.menu_bar.GetMenu(i), frame.menu_bar.GetMenuLabel(i))
                         for i in range(frame.menu_bar.GetMenuCount())
                         if re.search(r'(?<!&)&[Tt](?!&)', frame.menu_bar.GetMenuLabel(i))]
                require(len(menus) == 1 and menus[0][1] == transcription['menu'],
                        'Tools must own the expected unique localized Alt+T mnemonic.')
                menu = menus[0][0]
                # Check the real Win32 menu bar, not just its wx wrappers.
                # A dynamically attached or disabled menu can look correct
                # in wx while the actual keyboard target is unavailable.
                handle = native.GetMenu(state['hwnd'])
                count = native.GetMenuItemCount(handle) if handle else -1
                require(0 < count <= 64 and count == frame.menu_bar.GetMenuCount(),
                        'The native and wx menu bar inventories differ.')
                native_labels = []
                for index in range(count):
                    label = ctypes.create_unicode_buffer(512)
                    length = native.GetMenuStringW(handle, index, label, len(label), 0x400)
                    require(0 < length < len(label) - 1, 'Cannot read a complete native top menu label.')
                    native_labels.append(label.value)
                record = report['transcription']
                record['native_top_menu_labels'] = native_labels
                targets_at = [index for index, label in enumerate(native_labels)
                              if re.search(r'(?<!&)&[Tt](?!&)', label)]
                require(len(targets_at) == 1
                        and native_labels[targets_at[0]] == transcription['menu'],
                        'The real Win32 Tools mnemonic is missing or ambiguous.')
                menu_state = native.GetMenuState(handle, targets_at[0], 0x400)
                record['native_tools_menu_state'] = menu_state
                require(menu_state != 0xffffffff and not menu_state & 0x3
                        and frame.menu_bar.IsEnabledTop(targets_at[0]),
                        'The real native Tools menu is disabled.')
                all_items = menu.GetMenuItems()
                items = [item for item in all_items if not item.IsSeparator()]
                commands = tuple(item.GetId() for item in items)
                expected_native = tuple((None, '', False) if item.IsSeparator()
                                        else (item.GetId(), item.GetItemLabel(), item.IsEnabled())
                                        for item in all_items)
                # Preserve the actual canonical menu caption, independently of dialog labels.
                record['wx_pre_menu_commands'] = [dict(id=item.GetId(), label=item.GetItemLabel(),
                                                       enabled=item.IsEnabled()) for item in items]
                targets = [item for item in items if item.GetItemLabel().split('\t', 1)[0] == transcription['item']]
                require(native_menu_matches(menu, commands) and len(targets) == 1 and targets[0].IsEnabled(),
                        'Expected one enabled transcription command in the actual native Tools menu.')
                record = report['transcription']
                record.update(menu_label=menus[0][1], target_command=targets[0].GetId(),
                              command_ids=list(commands))
                mnemonic = [item.GetId() for item in items if item.IsEnabled()
                            and re.search(r'(?<!&)&[Tt](?!&)', item.GetItemLabel().split('\t', 1)[0])]
                state['transcription_unique_mnemonic'] = mnemonic == [record['target_command']]
                record['enabled_t_mnemonics'] = mnemonic
                require(state['transcription_unique_mnemonic'],
                        'The enabled Tools T mnemonic must uniquely identify transcription.')
                state['transcription_submenu'] = native.GetSubMenu(handle, targets_at[0])
                require(state['transcription_submenu'], 'Tools has no actual native submenu.')
                state['transcription_native_expected'] = expected_native
                inventory_ok, inventory = native_inventory(state['transcription_submenu'], expected_native)
                record['native_pre_menu_inventory'] = inventory
                print('TRANSCRIPTION_NATIVE_INVENTORY ' + json.dumps(inventory), flush=True)
                require(inventory_ok, 'The actual ordered native Tools inventory differs from wx.')
                state['transcription_highlight'] = None
                state['transcription_visited'] = []

                record['observed_menu_open_commands'] = []

                def transcription_opened(event):
                    observed_menu = event.GetMenu()
                    record['observed_menu_open_commands'].append(
                        [item.GetId() for item in observed_menu.GetMenuItems() if not item.IsSeparator()]
                        if observed_menu is not None else None)
                    if native_menu_matches(observed_menu, commands):
                        record['menu_opened'] = True
                    event.Skip()

                def transcription_closed(event):
                    if native_menu_matches(event.GetMenu(), commands) and record['menu_opened']:
                        record['menu_closed'] = True
                    event.Skip()

                def transcription_highlighted(event):
                    if record['menu_opened'] and not record['menu_closed'] and event.GetMenuId() in commands:
                        state['transcription_highlight'] = event.GetMenuId()
                    event.Skip()

                frame.Bind(wx.EVT_MENU_OPEN, transcription_opened)
                frame.Bind(wx.EVT_MENU_CLOSE, transcription_closed)
                frame.Bind(wx.EVT_MENU_HIGHLIGHT, transcription_highlighted)
                # New-library cancellation restores the library chooser focus.
                # Re-establish the same native search focus used by Academic Alt+A
                # before delivering the real Tools accelerator.
                panels = [(index, frame.book.GetPage(index))
                          for index in range(frame.book.GetPageCount())
                          if isinstance(frame.book.GetPage(index), DesktopSearchPanel)]
                require(len(panels) == 1, 'Expected one native desktop search panel.')
                index, panel = panels[0]
                frame.book.ChangeSelection(index)
                panel.query.SetFocus()
                state['transcription_focus'] = panel.query
                advance('transcription_focused')
            elif phase == 'transcription_focused':
                require(not dialogs(), 'A dialog reopened after library cancellation.')
                focus = wx.Window.FindFocus()
                record = report['transcription']
                record['pre_menu_focus'] = (dict(hwnd=int(focus.GetHandle()),
                                                 control_type=type(focus).__name__)
                                            if focus is not None else None)
                if not focused(state['transcription_focus']):
                    return wx.CallLater(100, tick)
                owned_foreground()
                require(native.GetForegroundWindow() == state['hwnd'],
                        'The desktop must own foreground before the Tools accelerator.')
                record['pre_menu_foreground'] = int(native.GetForegroundWindow())
                # The exact #3941 product correction removes the competing
                # child mnemonic. Qualify the original direct Alt+T route
                # rather than relabelling the earlier F10 fallback as PASS.
                record['keyboard_menu_route'] = 'Alt+T'
                # The previous actual trace reached the Tools dropdown and
                # spoke its first item, but the main-thread Char remained in
                # Windows' modal menu loop until the process watchdog. Start
                # the independent native-key continuation before entering it.
                advance('transcription_dialog')
                driver = threading.Thread(target=drive_transcription_popup, args=(
                    record, state['transcription_submenu'], state['transcription_native_expected'],
                    state['transcription_unique_mnemonic'], state['since'] + 25,
                    state['cursor']), daemon=True)
                state['transcription_driver'] = driver
                driver.start()
                wx.CallLater(100, tick)
                # The actual foreground and native search focus were verified
                # above. Queue Alt down/T down/T up/Alt up atomically; the
                # continuation independently verifies the owned popup and NVDA.
                owned_foreground()
                require(native.GetForegroundWindow() == state['hwnd']
                        and not pressed_modifiers(), 'Unsafe initial Tools chord state.')
                send_keys(((0xa4, False), (ord('T'), False),
                           (ord('T'), True), (0xa4, True)))
                report['keyboard'].append(dict(key=ord('T'), modifiers=wx.MOD_ALT))
                return
            elif phase == 'transcription_dialog':
                require(not report['transcription'].get('menu_driver_error'),
                        report['transcription'].get('menu_driver_error', ''))
                observed = transcription_control()
                if observed is not None and observed[1].GetValue() == transcription['listed']:
                    report['transcription']['dialog_name'] = observed[0].GetName()
                    report['transcription']['listed_status'] = observed[1].GetValue()
                    begin_status_focus('transcription_list_focus', observed[1])
            elif phase == 'transcription_list_focus':
                observed = transcription_control()
                require(observed is not None, 'Transcription closed before the status could be read.')
                window, control = observed
                if status_spoken(control, transcription['listed'], 'listed'):
                    buttons = [child for child in descendants(window)
                               if isinstance(child, wx.Button) and child.GetLabel() == transcription['picker']]
                    require(len(buttons) == 1 and buttons[0].IsEnabled()
                            and re.search(r'(?<!&)&[Kk](?!&)', buttons[0].GetLabel()),
                            'The native Pick saved runtime command must be enabled and own Alt+K.')
                    advance('transcription_error_ready')
                    key(ord('K'), wx.MOD_ALT)
            elif phase == 'transcription_error_ready':
                observed = transcription_control()
                require(observed is not None, 'Transcription closed before runtime admission feedback.')
                if observed[1].GetValue() == transcription['error']:
                    report['transcription']['admission_error'] = observed[1].GetValue()
                    begin_status_focus('transcription_error_focus', observed[1])
            elif phase == 'transcription_error_focus':
                observed = transcription_control()
                require(observed is not None, 'Transcription closed before the runtime error could be read.')
                if status_spoken(observed[1], transcription['error'], 'error'):
                    advance('transcription_closed')
                    key(wx.WXK_ESCAPE)
            elif phase == 'transcription_closed' and not dialogs():
                record = report['transcription']
                require(record['menu_opened'] and record['menu_closed']
                        and record.get('native_popup_observed') is True
                        and not record.get('menu_driver_error')
                        and {row['kind'] for row in record['speech_checks']} ==
                            {'listed_name', 'listed_value', 'error_name', 'error_value'}
                        and len(record['speech_checks']) == 4,
                        'The native transcription status/error speech inventory is incomplete.')
                require(len(state['frame'].library.workspaces()) == 1,
                        'The transcription admission check changed the isolated library inventory.')
                record.update(status='PASS', ordinary_close=True)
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
        require(report['transcription']['status'] == 'PASS',
                'The actual transcription keyboard/status/admission-error route did not complete.')
        require(report['academic_menu']['opened'] and report['academic_menu']['closed'],
                'The actual Academic Alt+A and Escape route did not complete.')
        report.update(status='PASS', actual_nvda_queued_speech='PASS', native_keyboard='PASS',
                      ordinary_shutdown='PASS', native_window_destroyed=True)
    finally:
        stop.set()
        observer.join(timeout=2)
        driver = state.get('transcription_driver')
        if driver is not None:
            driver.join(timeout=2)
        preferences.preference_file = original_preference_file


def finish_owned_language(app, nvda, private, streams, primary=None):
    """Settle every owned family and stream without masking the scenario error."""
    from carr_library.audio.capture_process import stop_owned_process
    errors = []

    def attempt(action):
        try:
            action()
        except BaseException as error:
            errors.append(error)

    if app is not None:
        attempt(lambda: stop_owned_process(app))
    if nvda is not None:
        attempt(lambda: (private / 'stop-nvda').touch(exist_ok=True))

        def wait_for_nvda():
            try:
                nvda.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        attempt(wait_for_nvda)
        attempt(lambda: stop_owned_process(nvda))
    for stream in streams:
        attempt(stream.close)
    if errors:
        first = primary if primary is not None else errors[0]
        for error in errors:
            if error is not first:
                first.add_note('Owned NVDA scenario cleanup also failed: ' + str(error))
        if primary is None:
            raise first


def run_language(args, output, language):
    from carr_library.audio.capture_process import start_owned_process
    private = output / language
    private.mkdir()
    config = private / 'nvda-profile'
    plugin = config / 'scratchpad/globalPlugins'
    plugin.mkdir(parents=True)
    shutil.copyfile(Path(__file__).parent / 'nvda_speech_observer.py', plugin / 'resonanceObserver.py')
    (config / 'nvda.ini').write_text(nvda_profile(args.synthesizer), encoding='utf-8')
    environment = dict(os.environ)
    for name in ('LOCALAPPDATA', 'APPDATA'):
        isolated = private / name.lower()
        isolated.mkdir()
        environment[name] = str(isolated)
    app = nvda = None
    streams = []
    primary = None
    try:
        for name in ('app-process.log', 'nvda-process.log'):
            streams.append((private / name).open('wb'))
        app = start_owned_process([sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
            '--source-commit', args.source_commit, '--output', str(private),
            '--child-root', str(private), '--language', language, '--synthesizer', args.synthesizer],
            cwd=str(CHECKOUT), env=environment, stdout=streams[0], stderr=streams[0])
        app_ready = private / 'app-identity.json'
        deadline = monotonic() + 20
        while not app_ready.exists():
            require(app.poll() is None, 'The owned app exited before its real interpreter identity.')
            require(monotonic() < deadline, 'The real app interpreter did not become ready in time.')
            sleep(.1)
        app_pid = owned_app_identity(app, app_ready, source_commit=args.source_commit, child_root=private)
        environment.update(RESONANCE_NVDA_TARGET_PID=str(app_pid),
            RESONANCE_NVDA_EVENTS=str(private / 'nvda-events.jsonl'),
            RESONANCE_NVDA_STOP=str(private / 'stop-nvda'))
        nvda = start_owned_process([str(args.nvda_exe), '--minimal', '--ease-of-access', '--config-path=' + str(config),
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
        require_nvda_identity(receipt, target_pid=app_pid, nvda_pid=nvda.pid,
                              synthesizer=args.synthesizer)
        publish_startup(private / 'start.json', dict(app_pid=app_pid, nvda_pid=nvda.pid))
        app_status = app.wait(timeout=200)
        if app_status != 0:
            child_report = private / 'result.json'
            print_child_failure(child_report)
        require(app_status == 0, 'The installed keyboard/NVDA child failed; inspect its report.')
        result = json.loads((private / 'result.json').read_text(encoding='utf-8'))
        require(result.get('status') == 'PASS', 'The installed child did not report PASS.')
        require(result.get('app_pid') == app_pid and result.get('nvda_pid') == nvda.pid,
                'The completed child differs from the owned startup identities.')
        (private / 'stop-nvda').touch()
        require(nvda.wait(timeout=20) == 0, 'The owned NVDA process did not exit ordinarily.')
        result.update(nvda_runtime=receipt, nvda_ordinary_exit='PASS',
                      app_launcher_pid=app.pid, app_owned_job_identity='PASS')
        write_json(private / 'result.json', result)
        return result
    except BaseException as error:
        primary = error
        raise
    finally:
        finish_owned_language(app, nvda, private, streams, primary)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--nvda-exe', type=Path)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--child-root', type=Path)
    parser.add_argument('--language', choices=('en', 'uk'))
    parser.add_argument('--synthesizer', choices=SYNTHESIZERS, default='espeak',
                        help='Explicit real NVDA driver; OneCore also initializes on runners without an audio endpoint.')
    args = parser.parse_args(argv)
    if sys.platform != 'win32':
        print('This acceptance requires an actual Windows desktop and NVDA.', file=sys.stderr)
        return 77
    report = dict(schema=1, status='FAIL', source_commit=args.source_commit,
                  scope='Installed desktop, library creation/cancel, Academic Alt+A, Search Center and transcription status/admission-error keyboard navigation',
                  selected_synthesizer=args.synthesizer,
                  manual_nvda='NOT_RUN', auditory_quality='NOT_RUN', physical_braille='NOT_RUN')
    output_owned = args.child_root is not None
    try:
        if args.child_root:
            require(args.language is not None and args.output.resolve() == args.child_root.resolve(),
                    'The internal child output must stay inside its private directory.')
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
    print_report_summary(report)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
