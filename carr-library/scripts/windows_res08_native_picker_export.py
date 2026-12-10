"""Distinct native file chooser and export continuation of accepted #3726.
No physical hearing, manual NVDA or final installation claim. Preset and job selection remain harness-driven.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import faulthandler
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import sys
from time import monotonic, monotonic_ns, perf_counter_ns, sleep
import ctypes
from ctypes import wintypes

spec = importlib.util.spec_from_file_location('res08_combined', Path(__file__).with_name('windows_res08_combined_route.py'))
combined = importlib.util.module_from_spec(spec)
spec.loader.exec_module(combined)
helper, require, digest, pcm = combined.helper, combined.require, combined.digest, combined.pcm

MEDIA = {
    'en': dict(inspect='Inspect streams', apply='Apply to selected input',
        prepare='Prepare retained originals', start='Start or resume', verify='Verify outputs',
        new='New job', refresh='Refresh saved jobs', load='Review saved job', close='Close'),
    'uk': dict(inspect='Перевірити потоки', apply='Застосувати до вибраного файла',
        prepare='Підготувати збережені оригінали', start='Запустити або продовжити',
        verify='Перевірити вихідні файли', new='Нове завдання', refresh='Оновити збережені завдання',
        load='Переглянути збережене завдання', close='Закрити')}
MEDIA['en'].update(files='Add files', export='Export new folder')
MEDIA['uk'].update(files='Додати файли', export='Експортувати в нову папку')
PICKER_CAPTIONS = {
    'en': dict(files='Add files...', export='Export new folder...'),
    'uk': dict(files='Додати файли... (F)', export='Експортувати в нову папку... (E)')}
MEDIA_TITLES = {'en': 'Audio and video conversion', 'uk': 'Перетворення аудіо й відео'}
PICKER_TITLES = {
    'en': ('Choose local audio or video files', 'Choose the parent of a new export folder',
           'Export verified audio'),
    'uk': ('Виберіть локальні аудіо- або відеофайли',
           'Виберіть батьківську папку для нової папки експорту',
           'Експортувати перевірене аудіо')}

KEYS = dict(inspect='I', apply='A', prepare='P', start='S', verify='V', new='N', refresh='J', close='C')
ORDER = ('files', 'inspect', 'apply', 'prepare', 'start', 'verify', 'new', 'refresh', 'load', 'verify', 'export', 'close')

# Initial native accessibility-tree readiness is separate from command latency.
# Exact c90 recorded a correct introduction at 10.0280641s; the former 10s
# modal prerequisite was introduced by this harness, not a product SLA.
# Keep one bounded pre-open budget; command/picker deadlines stay unchanged.
INITIAL_MODAL_READY_SECONDS = 15

TRACEBACK_INTERVAL_SECONDS = 30
PHASE_JOURNAL_MAX_BYTES = 4096
PHASE_BOUNDARIES = tuple((phase, edge) for phase in ('player', 'combined', 'ui')
                         for edge in ('begin', 'end'))
# The native watchdog owns this raw descriptor until cancellation succeeds.
# In particular, a failed cancellation must not leave it pointing at a reused FD.
_diagnostic_stack_stream = None


def retain_owned_events(private, events, directory):
    """Keep the already-admitted observer's exact inode, including later appends."""
    private, events, directory = (Path(path).absolute() for path in (private, events, directory))

    def plain(path, *, folder=False):
        info = path.lstat()
        expected = stat.S_ISDIR if folder else stat.S_ISREG
        require(expected(info.st_mode)
                and not getattr(info, 'st_file_attributes', 0) & 0x400,
                'Diagnostic evidence must use a plain owned path: ' + str(path))
        return info

    require(events == private / 'nvda-events.ndjson'
            and private.resolve(strict=True) == private
            and directory.resolve(strict=True) == directory,
            'Live NVDA events must be the exact owned private transcript.')
    plain(private, folder=True)
    target_info = plain(directory, folder=True)
    source_info = plain(events)
    require(source_info.st_nlink == 1 and source_info.st_dev == target_info.st_dev,
            'Live NVDA events require an unshared source on the evidence volume.')
    destination = directory / 'nvda-live-events.ndjson'
    require(not os.path.lexists(destination), 'Live NVDA evidence destination already exists.')
    identity = lambda info: (info.st_dev, info.st_ino)
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    descriptor = os.open(events, flags)
    linked_identity = None
    try:
        require(identity(os.fstat(descriptor)) == identity(source_info),
                'Owned NVDA events changed before retention.')
        try:
            os.link(events, destination, follow_symlinks=False)
        except OSError as error:
            error.add_note('Live NVDA evidence requires an exclusive same-volume hard link; no copy fallback.')
            raise
        linked_identity = identity(destination.lstat())
        require(linked_identity == identity(source_info) == identity(plain(events))
                == identity(plain(destination)) == identity(os.fstat(descriptor)),
                'Live NVDA evidence does not retain the owned transcript identity.')
        return destination
    except BaseException as primary:
        if linked_identity is not None:
            try:
                require(identity(destination.lstat()) == linked_identity,
                        'Refusing to remove changed diagnostic evidence.')
                destination.unlink()
            except BaseException as error:
                primary.add_note('Diagnostic link cleanup also failed: ' + str(error))
        raise
    finally:
        primary = sys.exc_info()[1]
        try:
            os.close(descriptor)
        except BaseException as error:
            if primary is None:
                raise
            primary.add_note('Diagnostic source descriptor close also failed: ' + str(error))


@contextmanager
def retained_journey_diagnostics(private, events, directory):
    """Retain progress even if the runner kills the journey before final cleanup.

    The C watchdog does not depend on GUI dispatch. Its fixed 30-second cadence
    runs inside the existing 10-minute native step; it adds no timeout or retry.
    Coverage ends with this journey, before the reader harness's outer cleanup.
    """
    global _diagnostic_stack_stream
    require(_diagnostic_stack_stream is None, 'A diagnostic stack descriptor is still owned.')
    directory = Path(directory)
    retain_owned_events(private, events, directory)
    phases = stacks = None
    timer_attempted = False
    try:
        phases = (directory / 'native-journey-phases.ndjson').open('x', encoding='utf-8', newline='\n')
        stacks = (directory / 'native-journey-stacks.txt').open('xb', buffering=0)
        _diagnostic_stack_stream = stacks
        timer_attempted = True
        faulthandler.dump_traceback_later(TRACEBACK_INTERVAL_SECONDS, repeat=True,
                                        file=stacks, exit=False)
        position = 0

        def mark(phase, edge):
            nonlocal position
            require(position < len(PHASE_BOUNDARIES)
                    and (phase, edge) == PHASE_BOUNDARIES[position],
                    'Diagnostic phase boundary is out of order or exceeds its bound.')
            row = json.dumps(dict(sequence=position + 1, phase=phase, edge=edge,
                                  monotonic_ns=monotonic_ns(), product_pid=os.getpid())) + '\n'
            require(phases.tell() + len(row.encode('utf-8')) <= PHASE_JOURNAL_MAX_BYTES,
                    'Diagnostic phase journal exceeds its byte bound.')
            phases.write(row)
            phases.flush()
            os.fsync(phases.fileno())
            position += 1

        yield mark
    finally:
        primary, errors, cancelled = sys.exc_info()[1], [], not timer_attempted
        if timer_attempted:
            try:
                faulthandler.cancel_dump_traceback_later()
                cancelled = True
            except BaseException as error:
                errors.append(error)
        for stream in (phases, stacks if cancelled else None):
            if stream is not None:
                try:
                    stream.close()
                except BaseException as error:
                    errors.append(error)
        if stacks is not None and stacks.closed:
            _diagnostic_stack_stream = None
        if errors:
            first = primary if primary is not None else errors[0]
            for error in errors:
                if error is not first:
                    first.add_note('Journey diagnostic cleanup also failed: ' + str(error))
            if primary is None:
                raise first


def run_journey(player, private, events, nvda, native, report, *, support):
    with retained_journey_diagnostics(private, events, report['output_directory']) as mark:
        for phase, action in (('player', player), ('combined', combined.continue_route), ('ui', extra_route)):
            mark(phase, 'begin')
            action(private, events, nvda, native, report, support=support)
            mark(phase, 'end')


def modal_announcement(row, after, pid, nvda_pid, title):
    """The dialog introduction can describe a focused child with role UNKNOWN."""
    focus, parts = row.get('focus', {}), row.get('text')
    return (row.get('kind') == 'speech' and type(row.get('sequence')) is int
            and row['sequence'] > after and row.get('target_pid') == pid
            and row.get('nvda_pid') == nvda_pid and focus.get('process_id') == pid
            and type(focus.get('hwnd')) is int and focus['hwnd'] > 0
            and isinstance(focus.get('role'), str) and bool(focus['role'])
            and isinstance(parts, list) and len(parts) >= 2
            and all(isinstance(part, str) for part in parts)
            and parts[0].strip() == title and parts[1].strip() == 'dialog')


def button_focus_continuous(rows, first, last, *, pid, nvda_pid, hwnd):
    """A retained button speech cannot survive a later different focus."""
    observed = [row for row in rows if first <= row.get('sequence', 0) <= last
                and row.get('kind') in ('focus', 'speech')]
    return bool(observed) and all(
        row.get('target_pid') == pid and row.get('nvda_pid') == nvda_pid
        and row.get('focus', {}).get('process_id') == pid
        and row['focus'].get('hwnd') == hwnd and row['focus'].get('role') == 'BUTTON'
        for row in observed)


def verify_modal_arrival(arrival, row, first, *, pid, nvda_pid, title, admission, transcript):
    entry, tail = first['entry_native'], first['entry_tail']
    observed = first['observed_tail']
    raw = {item['sequence']: item for item in transcript}
    speech = raw.get(first['speech_sequence'])
    native_entry_matches = (entry['foreground_hwnd'] == first['owned_window']
        and entry['foreground_pid'] == entry['focus_pid'] == pid
        and entry['focus_hwnd'] == first['control_hwnd'])
    basis_matches = (
        first['speech_basis'] == 'modal_arrival'
        and native_entry_matches and first['after'] == row['sequence']
        and first['speech_sequence'] == first['entry_speech_sequence'] <= tail
    ) or (
        first['speech_basis'] == 'current_tail'
        and first['after'] == max(tail, row['sequence'])
    )
    require(arrival['status'] == 'PASS' and arrival['clock'] == 'time.perf_counter_ns'
            and arrival['timeout_seconds'] == INITIAL_MODAL_READY_SECONDS
            and arrival['deadline_ns'] == arrival['started_ns'] + INITIAL_MODAL_READY_SECONDS * 1_000_000_000
            and arrival['started_ns'] <= row['perf_counter_ns'] <= arrival['observed_ns']
                < arrival['deadline_ns']
            and arrival['pid'] == arrival['focus_window_pid'] == pid
            and arrival['nvda_pid'] == nvda_pid and arrival['focus_in_modal'] is True
            and arrival['modal'] is True and arrival['parent_disabled'] is True
            and arrival['owned_window'] == arrival['foreground_window'] == first['owned_window'] > 0
            and arrival['title'] == title and arrival['announced_role'] == 'dialog'
            and arrival['speech_sequence'] == row['sequence'] <= tail <= observed
            and basis_matches
            and admission['status'] == 'READY'
            and first['after'] == admission['after']
            and first['speech_basis'] == admission['speech_basis']
            and entry == admission['initial_native'] and tail == admission['entry_tail']
            and first['entry_speech_sequence'] == admission['entry_speech_sequence']
            and observed == admission['last_observed_sequence']
            and first['speech_sequence'] == admission['matching_speech_sequence']
            and first['control_hwnd'] == admission['target_hwnd']
            and first['owned_window'] == admission['owned_window']
            and admission['target_pid'] == pid
            and first['focus']['role'] == 'BUTTON'
            and first['control_hwnd'] == first['focus']['hwnd'] > 0
            and first['after'] < first['speech_sequence'] <= observed
            and tail in raw and observed in raw
            and speech is not None and speech.get('kind') == 'speech'
            and first['focus'] == speech.get('focus') and first['text'] == speech.get('text')
            and button_focus_continuous(transcript, first['speech_sequence'], observed,
                                       pid=pid, nvda_pid=nvda_pid, hwnd=first['control_hwnd'])
            and arrival['focus'] == row['focus'] and arrival['text'] == row['text']
            and modal_announcement(row, arrival['after'], pid, nvda_pid, title),
            'Unbound, stale or late native modal-arrival speech.')


def retire_reader_with_dispatch(wx, gui, frame, process, native, support, report):
    """Reuse the accepted owned-reader retirement while its GUI serves COM."""
    path = Path(__file__).resolve().parents[1] / 'tests/ui/native_nvda_backup_restore_smoke.py'
    spec = importlib.util.spec_from_file_location('res08_owned_reader_retirement', path)
    retirement = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(retirement)
    state, pending, failures = {}, [None], []
    finished = False
    driver = retirement.retire_owned_reader(gui, frame, process, native, support, report, state)

    def require_pending_deadline():
        if pending[0] is not None:
            _, label, deadline = pending[0]
            require(monotonic() < deadline, 'Native retirement timed out: ' + label)

    def step():
        nonlocal finished
        try:
            require_pending_deadline()
            if 'nvda_shutdown_future' not in state:
                endpoint = report.get('selected_render_endpoint')
                if endpoint is not None:
                    report.setdefault('audio_session_diagnostics', {})['before_shutdown'] = (
                        support.observe_owned_audio(endpoint['endpoint_id'], process))
            if pending[0] is not None:
                predicate, label, deadline = pending[0]
                ready = predicate()
                require_pending_deadline()
                if not ready:
                    wx.CallLater(20, step)
                    return
            try:
                predicate, label, seconds = next(driver)
            except StopIteration:
                require_pending_deadline()
                finished = True
                gui.ExitMainLoop()
                return
            require_pending_deadline()
            pending[0] = predicate, label, monotonic() + seconds
            wx.CallLater(20, step)
        except BaseException as error:
            failures.append(error)
            gui.ExitMainLoop()

    # The route's modal loops have returned. Start an ordinary dispatcher for
    # the existing bounded worker+retirement generator; never wait on the GUI.
    wx.CallAfter(step)
    gui.MainLoop()
    if failures:
        raise failures[0]
    require(finished, 'The native GUI stopped before owned reader retirement.')


def close_route_resources(window, player, frame, native, pump, result, primary=None):
    """Attempt every native close without replacing the scenario's failure."""
    errors = []

    def cleanup(action):
        try:
            action()
        except BaseException as error:
            errors.append(error)

    def close_window():
        if not window.closed:
            window.close()
            require(pump(lambda: window.closed, 10), 'Native player Close did not settle.')

    def close_frame():
        hwnd = frame.GetHandle()
        frame.Close()
        require(pump(lambda: not native.IsWindow(hwnd)), 'Native desktop Close did not settle.')

    if window is not None:
        cleanup(close_window)
    if player is not None:
        cleanup(player.close)
    if frame is not None:
        cleanup(close_frame)
    if errors:
        result['cleanup_errors'] = [type(error).__name__ + ': ' + str(error) for error in errors]
        first = primary if primary is not None else errors[0]
        for error in errors:
            if error is not first:
                first.add_note('Native route cleanup also failed: ' + str(error))
        if primary is None:
            raise first


def drive_owned_pickers(owner, stages, records, speech_watermark):
    """Drive only the isolated current process's exact owned native modal by keyboard.

    No product dialog replacement, SetValue, WM_SETTEXT, clipboard, UIA invocation
    or direct service export. Refuse unknown window/focus; report actual edit readback.
    """
    u = ctypes.WinDLL('user32', use_last_error=True)
    H, D, U, L, W = (wintypes.HWND, wintypes.DWORD, wintypes.UINT,
                     wintypes.LONG, wintypes.WORD)
    P = ctypes.c_size_t

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [('wVk', W), ('wScan', W), ('dwFlags', D),
                    ('time', D), ('dwExtraInfo', P)]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [('dx', L), ('dy', L), ('mouseData', D), ('dwFlags', D),
                    ('time', D), ('dwExtraInfo', P)]

    class INPUTUNION(ctypes.Union):
        _fields_ = [('ki', KEYBDINPUT), ('mi', MOUSEINPUT)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ('value',)
        _fields_ = [('type', D), ('value', INPUTUNION)]

    class GUITHREADINFO(ctypes.Structure):
        _fields_ = [('cbSize', D), ('flags', D), ('hwndActive', H),
                    ('hwndFocus', H), ('hwndCapture', H), ('hwndMenuOwner', H),
                    ('hwndMoveSize', H), ('hwndCaret', H), ('rcCaret', wintypes.RECT)]

    signatures = {
        'GetForegroundWindow': (H, []),
        'GetWindow': (H, [H, U]),
        'GetWindowThreadProcessId': (D, [H, ctypes.POINTER(D)]),
        'GetGUIThreadInfo': (wintypes.BOOL, [D, ctypes.POINTER(GUITHREADINFO)]),
        'GetWindowTextW': (ctypes.c_int, [H, wintypes.LPWSTR, ctypes.c_int]),
        'GetClassNameW': (ctypes.c_int, [H, wintypes.LPWSTR, ctypes.c_int]),
        'IsChild': (wintypes.BOOL, [H, H]),
        'IsWindowVisible': (wintypes.BOOL, [H]),
        'IsWindowEnabled': (wintypes.BOOL, [H]),
        'GetDlgItem': (H, [H, ctypes.c_int]),
        'GetDlgCtrlID': (ctypes.c_int, [H]),
        'PostMessageW': (wintypes.BOOL, [H, U, P, ctypes.c_ssize_t]),
        'SendInput': (U, [U, ctypes.POINTER(INPUT), ctypes.c_int]),
    }
    for name, (restype, argtypes) in signatures.items():
        fn = getattr(u, name)
        fn.restype, fn.argtypes = restype, argtypes

    def pid_thread(hwnd):
        pid = D()
        thread = u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value, thread

    def get_text(hwnd, class_name=False):
        buf = ctypes.create_unicode_buffer(32768 if not class_name else 256)
        fn = u.GetClassNameW if class_name else u.GetWindowTextW
        fn(hwnd, buf, len(buf))
        return buf.value

    def owner_chain(hwnd):
        chain = []
        while hwnd and hwnd not in chain and len(chain) < 16:
            chain.append(int(hwnd))
            hwnd = u.GetWindow(hwnd, 4)  # GW_OWNER
        return chain

    def owned(hwnd, title):
        return bool(hwnd and hwnd != owner and pid_thread(hwnd)[0] == os.getpid()
                    and owner in owner_chain(hwnd)[1:] and get_text(hwnd) == title)

    def wait(predicate, seconds=10):
        end = monotonic() + seconds
        while monotonic() < end:
            value = predicate()
            if value:
                return value
            sleep(.03)
        return None

    def focused_child(hwnd):
        info = GUITHREADINFO()
        info.cbSize = ctypes.sizeof(info)
        _, tid = pid_thread(hwnd)
        if not tid or not u.GetGUIThreadInfo(tid, ctypes.byref(info)):
            return None
        child = int(info.hwndFocus or 0)
        if child and u.IsChild(hwnd, child) and pid_thread(child)[0] == os.getpid():
            return child
        return None

    def focus(hwnd):
        child = focused_child(hwnd)
        if child and get_text(child, True).lower() in ('edit', 'richedit20w', 'richedit50w'):
            return child
        return None

    def inject(hwnd, title, events):
        require(u.GetForegroundWindow() == hwnd and owned(hwnd, title),
                'Refusing keyboard outside expected owned modal.')
        batch = (INPUT * len(events))()
        for item, (vk, scan, flags) in zip(batch, events):
            item.type = 1  # INPUT_KEYBOARD
            item.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
        require(u.SendInput(len(batch), batch, ctypes.sizeof(INPUT)) == len(batch),
                'Native keyboard injection failed.')

    def chord(hwnd, title, modifier, key):
        inject(hwnd, title, [(modifier, 0, 0), (key, 0, 0),
                             (key, 0, 2), (modifier, 0, 2)])

    def key(hwnd, title, vk):
        inject(hwnd, title, [(vk, 0, 0), (vk, 0, 2)])

    for kind, title, expected in stages:
        def matching():
            hwnd = u.GetForegroundWindow()
            return int(hwnd) if owned(hwnd, title) else None
        hwnd = wait(matching)
        require(hwnd, 'Expected owned native modal did not open: ' + title)
        try:
            edit = focus(hwnd)
            if not edit and kind in ('file', 'folder'):
                # Windows-2022 English native shell dialog filename/folder mnemonic.
                chord(hwnd, title, 0x12, ord('N'))
                edit = wait(lambda: focus(hwnd) if matching() == hwnd else None, 3)
            require(edit and matching() == hwnd, 'Native modal has no owned editable focus: ' + title)
            chord(hwnd, title, 0x11, ord('A'))
            units = expected.encode('utf-16-le')
            code_units = [int.from_bytes(units[i:i+2], 'little') for i in range(0, len(units), 2)]
            require(focus(hwnd) == edit, 'Native focus changed before Unicode typing.')
            inject(hwnd, title, [(0, unit, flag) for unit in code_units for flag in (4, 6)])
            actual = wait(lambda: get_text(edit) if matching() == hwnd
                          and focus(hwnd) == edit and get_text(edit) == expected else None, 5)
            require(actual == expected, 'Native Unicode edit did not settle: ' + title)
            row = dict(kind=kind, title=title, hwnd=hwnd, owner=owner, owner_chain=owner_chain(hwnd),
                       pid=os.getpid(), edit=edit, edit_class=get_text(edit, True), typed=expected,
                       edit_readback=actual, input='SendInput Unicode + Enter', settled=False,
                       speech_before_enter=speech_watermark())
            records.append(row)
            key(hwnd, title, 0x0D)
            if kind == 'folder':
                # Enter in the native Folder edit navigates into the typed
                # directory. It does not accept the folder chooser. Observe the
                # actual navigation, then reach the owned IDOK button with Tab
                # and activate it with Space, just as a keyboard user does.
                leaf = Path(expected).name
                require(wait(lambda: matching() == hwnd and focus(hwnd) == edit
                             and get_text(edit) == leaf, 8),
                        'Native folder navigation did not settle: ' + title)
                row['navigation_edit_readback'] = get_text(edit)
                accept = int(u.GetDlgItem(hwnd, 1) or 0)
                require(accept and u.IsChild(hwnd, accept)
                        and pid_thread(accept)[0] == os.getpid()
                        and get_text(accept, True).lower() == 'button'
                        and u.GetDlgCtrlID(accept) == 1
                        and u.IsWindowVisible(accept) and u.IsWindowEnabled(accept)
                        and get_text(accept).replace('&', '') == 'Select Folder',
                        'Native folder acceptance button is not the expected owned IDOK.')
                tabs = 0
                while focused_child(hwnd) != accept and tabs < 32:
                    before = focused_child(hwnd)
                    key(hwnd, title, 0x09)
                    require(wait(lambda: matching() == hwnd
                                 and focused_child(hwnd)
                                 and focused_child(hwnd) != before, 2),
                            'Native folder Tab did not move owned focus.')
                    tabs += 1
                require(matching() == hwnd and focused_child(hwnd) == accept
                        and u.IsWindowVisible(accept) and u.IsWindowEnabled(accept)
                        and int(u.GetDlgItem(hwnd, 1) or 0) == accept,
                        'Native folder acceptance button did not receive keyboard focus.')
                row['confirmation'] = dict(hwnd=accept, control_id=u.GetDlgCtrlID(accept),
                    native_caption=get_text(accept), focused_hwnd=focused_child(hwnd),
                    pid=pid_thread(accept)[0], keyboard='SPACE', tab_presses=tabs,
                    speech_before_space=speech_watermark())
                key(hwnd, title, 0x20)
            require(wait(lambda: not owned(hwnd, title), 8),
                    'Native modal did not accept keyboard confirmation: ' + title)
            row['settled'] = True
        except BaseException:
            # Close only this exact synthetic owned modal, never another app/window.
            if owned(hwnd, title):
                u.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE, failure cleanup only
            raise


def extra_route(private, events, nvda, native, report, *, support):
    import wx
    from carr_library.application import LibraryApp
    from carr_library.audio.media_conversion import MediaConversionService
    from carr_library.audio.runtime import resolve_ffmpeg
    from carr_library.audio.ffmpeg import wav_info
    from carr_library.audio.player import WavePlayer
    from carr_library.operations.broker import ResourceBroker
    from carr_library.operations.models import ResourceLimits
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui import media_conversion as ui
    from carr_library.ui.playback_controls import PlaybackControlsDialog, PlaybackWorkspace

    result = report['same_recording_ui'] = dict(status='IN_PROGRESS', actions=[],
        fixture_and_preset_selection='NATIVE_FILE_HARNESS_PRESET', export_destination='NATIVE_UI',
        system_file_pickers='PENDING', picker_receipts=[], picker_returns=[], manual_nvda='NOT_RUN',
        physical_keyboard='NOT_RUN', physical_hearing='NOT_RUN')
    original = private / 'Україна — player tone reference.wav'
    directory = Path(report['output_directory'])
    source_pcm = pcm(original)
    require(source_pcm == tuple(report['combined_route']['source_pcm'])
            and digest(original) == report['player_source']['sha256'], 'Wrong source recording.')
    language, pid = report['ui_language'], os.getpid()
    gui = wx.GetApp() or wx.App(False)
    gui.SetExitOnFrameDelete(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    simulator = wx.UIActionSimulator()
    deadline = monotonic() + 180
    failures = []
    frame = player = window = None
    prepared_paths = []
    library = LibraryApp(private / 'same-recording-ui-library')
    workspace_id = library.create_workspace('Synthetic native same-recording UI')
    ffmpeg = resolve_ffmpeg()
    require(ffmpeg is not None, 'Pinned local FFmpeg required.')
    broker = ResourceBroker.for_app(library.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256*1024**2, min_free_disk_bytes=32*1024**2))
    service = MediaConversionService(library.root, ffmpeg=ffmpeg, broker=broker)

    def pump(predicate, seconds=10, *, observation=None):
        started = monotonic()
        end = min(deadline, started + seconds)
        if observation is not None:
            observation.update(started=started, deadline=end, seconds=seconds,
                               status='WAITING', dispatches=0)
        try:
            while monotonic() < end:
                if observation is not None:
                    observation['before_dispatch'] = monotonic()
                    observation['dispatches'] += 1
                gui.Yield()
                after_dispatch = monotonic()
                if observation is not None:
                    observation['after_dispatch'] = after_dispatch
                require(nvda.poll() is None, 'Owned NVDA stopped.')
                if after_dispatch >= end or monotonic() >= end:
                    break
                ready = predicate()
                # Dispatch and predicate evaluation can each outlive the fixed
                # deadline. A newly ready result must still arrive before it.
                if monotonic() >= end:
                    break
                if ready:
                    if observation is not None:
                        observation['status'] = 'READY'
                    return True
                wx.MilliSleep(20)
            if observation is not None:
                observation['status'] = 'DEADLINE_EXPIRED'
            return False
        except BaseException as error:
            if observation is not None:
                observation.update(status='ERROR', error=type(error).__name__ + ': ' + str(error))
            raise
        finally:
            if observation is not None:
                observation['finished'] = monotonic()

    def cleanup_pump(predicate, seconds=10):
        # A failed reader exit must not disable dispatch of the remaining
        # product-window cleanup or replace that primary failure.
        end = monotonic() + seconds
        while monotonic() < end:
            gui.Yield()
            if predicate():
                return True
            wx.MilliSleep(20)
        return False

    def focused(control):
        current = wx.Window.FindFocus()
        while current is not None:
            if current == control:
                return True
            current = current.GetParent()
        return False

    def owned(dialog):
        hwnd = int(native.GetForegroundWindow() or 0)
        return hwnd == dialog.GetHandle() and support.window_pid(native, hwnd) == pid

    def button(dialog, control, name, stage, key, *, provider=None, activate=True,
               before_activate=None, speech_after=None):
        caption = control.GetLabel().replace('&', '')
        if provider is None:
            expected = (name, name + ' (' + KEYS[key] + ')') if language == 'uk' and key in KEYS else (name,)
            require(caption in expected, 'Unexpected localized native caption: ' + key)
        else:
            require(caption == provider, 'Unexpected player caption: ' + key)
        require(control.GetName() == name and control.IsEnabled(), 'Wrong/disabled action: ' + key)
        rows = support.read_events(events)
        entry_tail = rows[-1]['sequence'] if rows else 0
        after = entry_tail if speech_after is None else max(entry_tail, speech_after)
        admission = dict(stage=stage, action=key, after=after, clock='time.monotonic',
                         diagnostic_only=True, native_acceptance='NOT_ESTABLISHED',
                         status='WAITING', target_hwnd=int(control.GetHandle()),
                         owned_window=int(dialog.GetHandle()), target_pid=pid,
                         entry_tail=entry_tail, last_observed_sequence=entry_tail,
                         focus_wait={}, speech_wait={})
        result.setdefault('action_admissions', []).append(admission)

        def native_snapshot():
            foreground = int(native.GetForegroundWindow() or 0)
            current = wx.Window.FindFocus()
            return dict(foreground_hwnd=foreground,
                        foreground_pid=support.window_pid(native, foreground) if foreground else 0,
                        focus_hwnd=int(current.GetHandle()) if current is not None else 0,
                        focus_pid=support.window_pid(native, int(current.GetHandle()))
                            if current is not None else 0)

        admission['initial_native'] = native_snapshot()
        entry_speech, basis = None, 'current_tail'

        def bound_speech(rows, after):
            # Prefer a later eligible announcement after an intervening focus;
            # the earliest old speech must not hide a newly valid one.
            last = rows[-1]['sequence'] if rows else 0
            for row in reversed(rows):
                if not button_focus_continuous(rows, row['sequence'], last,
                        pid=pid, nvda_pid=nvda.pid, hwnd=int(control.GetHandle())):
                    continue
                for expected_name in dict.fromkeys((caption, name)):
                    if support.spoken([row], after, pid, text=name, name=expected_name) is not None:
                        return row
            return None

        if speech_after is not None:
            entry = admission['initial_native']
            if (entry['foreground_hwnd'] == int(dialog.GetHandle())
                    and entry['foreground_pid'] == entry['focus_pid'] == pid
                    and entry['focus_hwnd'] == int(control.GetHandle())):
                entry_speech = bound_speech(rows, speech_after)
            if entry_speech is not None:
                after, basis = speech_after, 'modal_arrival'
            admission.update(after=after, speech_basis=basis,
                             entry_speech_sequence=entry_speech['sequence'] if entry_speech else None)
        speech = None
        def announced():
            nonlocal speech, after, basis
            rows = support.read_events(events)
            admission['last_observed_sequence'] = rows[-1]['sequence'] if rows else 0
            if speech_after is not None:
                if basis == 'modal_arrival' and not button_focus_continuous(
                        rows, entry_speech['sequence'], admission['last_observed_sequence'],
                        pid=pid, nvda_pid=nvda.pid, hwnd=int(control.GetHandle())):
                    # Lose reuse permanently. Keep the entry watermark and the
                    # already-running deadline; never restart either wait.
                    after, basis = max(entry_tail, speech_after), 'current_tail'
                    admission.update(after=after, speech_basis=basis)
                speech = entry_speech if basis == 'modal_arrival' else bound_speech(rows, after)
            else:
                for expected_name in dict.fromkeys((caption, name)):
                    speech = support.spoken(rows, after, pid, text=name, name=expected_name)
                    if speech is not None:
                        break
            if speech is not None:
                admission['matching_speech_sequence'] = speech['sequence']
                return True
            return False
        try:
            control.SetFocus()
            require(pump(lambda: owned(dialog) and focused(control), observation=admission['focus_wait']),
                    'Owned native focus absent: ' + key)
            require(pump(announced, observation=admission['speech_wait']),
                    'Fresh actual NVDA speech absent: ' + key)
            require(owned(dialog) and focused(control), 'Focus changed before input.')
            admission['status'] = 'READY'
        except BaseException as error:
            admission.update(status='FAIL', error=type(error).__name__ + ': ' + str(error))
            raise
        finally:
            primary = sys.exc_info()[1]
            try:
                admission['final_native'] = native_snapshot()
            except BaseException as error:
                admission['status'] = 'FAIL'
                admission['snapshot_error'] = type(error).__name__ + ': ' + str(error)
                if primary is None:
                    raise
                primary.add_note('Admission diagnostic snapshot also failed: ' + str(error))
        result['actions'].append(dict(stage=stage, action=key, caption=name, native_caption=caption,
            after=after, speech_sequence=speech['sequence'], focus=speech['focus'], text=speech['text'],
            owned_window=int(dialog.GetHandle()), keyboard='PENDING'))
        if speech_after is not None:
            result['actions'][-1].update(speech_basis=basis, control_hwnd=int(control.GetHandle()),
                entry_tail=entry_tail, entry_native=dict(admission['initial_native']),
                entry_speech_sequence=admission['entry_speech_sequence'],
                observed_tail=admission['last_observed_sequence'])
        if activate:
            dispatch = []
            def observed(event):
                dispatch.append(event.GetId())
                event.Skip()
            control.Bind(wx.EVT_BUTTON, observed)
            try:
                if before_activate is not None:
                    before_activate()
                    require(owned(dialog) and focused(control), 'Focus changed before input.')
                require(simulator.Char(wx.WXK_SPACE), 'Actual Space key refused: ' + key)
                require(pump(lambda: bool(dispatch)), 'Actual button event did not arrive: ' + key)
                require(dispatch == [control.GetId()], 'Wrong or repeated native button dispatch: ' + key)
                result['actions'][-1]['keyboard'] = 'SPACE'
                result['actions'][-1]['dispatch'] = 'EVT_BUTTON'
            finally:
                control.Unbind(wx.EVT_BUTTON, handler=observed)

    def idle(view, predicate):
        require(pump(lambda: not view.session.busy and not frame.working and predicate(), 35),
                'Native conversion did not settle: ' + view.status.GetValue())

    def admit_media_arrival(view, arrival):
        arrival['callback_ns'] = perf_counter_ns()
        arrival['last_observed_sequence'] = arrival['after']
        observation = arrival['wait'] = dict(clock='time.monotonic', status='NOT_STARTED')
        dialog = view.dialog
        hwnd, title = int(dialog.GetHandle()), dialog.GetTitle()
        require(title == MEDIA_TITLES[language], 'Unexpected native media dialog title.')
        arrival.update(pid=pid, nvda_pid=nvda.pid, owned_window=hwnd, title=title)
        native.IsChild.argtypes = [wintypes.HWND, wintypes.HWND]
        native.IsChild.restype = wintypes.BOOL
        speech = None

        def announced():
            nonlocal speech
            if (perf_counter_ns() >= arrival['deadline_ns'] or not owned(dialog)
                    or not dialog.IsModal() or frame.IsEnabled()):
                return False
            rows = support.read_events(events)
            arrival['last_observed_sequence'] = rows[-1]['sequence'] if rows else 0
            for row in rows:
                if not modal_announcement(row, arrival['after'], pid, nvda.pid, title):
                    continue
                focused_hwnd = row['focus']['hwnd']
                if (arrival['started_ns'] <= row['perf_counter_ns']
                        and support.window_pid(native, focused_hwnd) == pid
                        and (focused_hwnd == hwnd or native.IsChild(hwnd, focused_hwnd))):
                    speech = row
                    return True
            return False

        remaining = (arrival['deadline_ns'] - perf_counter_ns()) / 1_000_000_000
        arrival['remaining_seconds_before_wait'] = remaining
        require(remaining > 0 and pump(announced, remaining, observation=observation),
                'Fresh owned native modal announcement absent.')
        foreground = int(native.GetForegroundWindow())
        focus_pid = support.window_pid(native, speech['focus']['hwnd'])
        focus_in_modal = bool(speech['focus']['hwnd'] == hwnd
                              or native.IsChild(hwnd, speech['focus']['hwnd']))
        modal, parent_disabled = dialog.IsModal(), not frame.IsEnabled()
        require(foreground == hwnd and support.window_pid(native, hwnd) == pid
                and focus_pid == pid and focus_in_modal and modal and parent_disabled,
                'Native modal admission changed owner.')
        observed = perf_counter_ns()
        require(speech['perf_counter_ns'] <= observed < arrival['deadline_ns'], 'Native modal admission expired.')
        arrival.update(status='PASS', observed_ns=observed, speech_sequence=speech['sequence'],
            focus=speech['focus'], text=speech['text'], announced_role=speech['text'][1].strip(),
            foreground_window=foreground, focus_window_pid=focus_pid,
            focus_in_modal=focus_in_modal, modal=modal, parent_disabled=parent_disabled)
        print('Fresh owned media modal admitted before first command: ' + title, flush=True)

    try:
        frame = DesktopFrame(library, ui_language=language)
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        frame.choice.SetFocus()
        require(pump(lambda: frame.active is not None and frame.active[0] == workspace_id
                     and not frame.working), 'Native desktop did not open its isolated library.')

        def media(view):
            try:
                require(view.dialog.IsModal() and not frame.IsEnabled(), 'Media modal not owned.')
                admit_media_arrival(view, arrival)
                idle(view, lambda: True)
                export_parent = private / 'Експорт UI Ω'
                export_parent.mkdir()
                export_name = 'Результат Ω'
                exported_dir = export_parent / export_name
                require(not exported_dir.exists(), 'Export target must be new.')
                titles = PICKER_TITLES[language]
                def picker_button(key, stages, *, speech_after=None):
                    def watermark():
                        rows = support.read_events(events)
                        return rows[-1]['sequence'] if rows else 0
                    control = view.buttons[key]
                    with ThreadPoolExecutor(max_workers=1, thread_name_prefix='res08-picker') as worker:
                        future = None
                        def arm_picker():
                            nonlocal future
                            # The native-open deadline must not expire while
                            # focus and fresh NVDA speech are still being admitted.
                            print('Native picker admission complete; arming keyboard driver: ' + key,
                                  flush=True)
                            future = worker.submit(drive_owned_pickers, int(view.dialog.GetHandle()),
                                                   stages, result['picker_receipts'], watermark)
                        button(view.dialog, control, MEDIA[language][key], 'converter', key,
                               provider=PICKER_CAPTIONS[language][key], before_activate=arm_picker,
                               speech_after=speech_after)
                        require(future is not None, 'Native picker driver was not armed before input.')
                        future.result(timeout=45)
                        print('Native picker keyboard driver settled: ' + key, flush=True)
                    require(pump(lambda: owned(view.dialog) and focused(control)),
                            'Native picker did not return focus: ' + key)
                    # Native shell return is asynchronous for NVDA even after wx focus returns.
                    # Require its own fresh receipt before moving focus to the next command.
                    # The prior run delivered this speech ~9.4 s after the last edit echo,
                    # then Inspect only after the unchanged 10 s command deadline.
                    after = result['picker_receipts'][-1]['speech_before_enter']
                    speech = None
                    def returned():
                        nonlocal speech
                        speech = support.spoken(support.read_events(events), after, pid,
                            text=MEDIA[language][key], name=PICKER_CAPTIONS[language][key])
                        return (owned(view.dialog) and focused(control) and speech is not None
                                and speech['focus']['role'] == 'BUTTON'
                                and speech['focus']['hwnd'] == int(control.GetHandle()))
                    require(pump(returned, 25), 'Fresh NVDA picker-return speech absent: ' + key)
                    result['picker_returns'].append(dict(action=key, after=after,
                        speech_sequence=speech['sequence'], focus=speech['focus'], text=speech['text'],
                        control_hwnd=int(control.GetHandle()), owned_window=int(view.dialog.GetHandle())))
                picker_button('files', [('file', titles[0], str(original))],
                              speech_after=arrival['speech_sequence'])
                require(view.sources == (str(original.absolute()),)
                        and view.source_list.GetCount() == 1, 'File chooser did not select exact source.')
                view.title.ChangeValue('RES-08 same recording')
                view.disk.SetValue(64)
                view.timeout.SetValue(90)
                view.threads.SetValue(2)
                def act(key):
                    button(view.dialog, view.buttons[key], MEDIA[language][key], 'converter', key)
                act('inspect')
                idle(view, lambda: len(view.setup.inspections) == 1)
                require(len(view.setup.inspections[0].streams) == 1 and not service.jobs(), 'Wrong inspection.')
                for key, value in (('format', 'wav'), ('pcm_bits', 16), ('sample_rate', 24000), ('channels', 1)):
                    view.fields[key].SetSelection(ui._CHOICES[key].index(value))
                act('apply')
                idle(view, lambda: bool(view.setup.choices))
                preset = view.setup.frozen_choices()[0].preset
                require((preset.format, preset.pcm_bits, preset.sample_rate, preset.channels)
                        == ('wav', 16, 24000, 1), 'Wrong frozen native preset.')
                act('prepare')
                idle(view, lambda: view.current_job is not None)
                job = view.current_job
                require(service.jobs()[0]['status'] == 'prepared' and not view.buttons['prepare'].IsEnabled(),
                        'Prepare was not separate from Start.')
                act('start')
                idle(view, lambda: view.summary is not None and view.summary['status'] == 'complete')
                first = view.summary
                require(first['completed'] == first['total'] == 1, 'Native Start did not publish one output.')
                act('verify')
                idle(view, lambda: view.summary == first and view.outputs.GetCount() == 1)
                act('new')
                idle(view, lambda: view.current_job is None)
                act('refresh')
                idle(view, lambda: any(row['id'] == job for row in view.rows))
                view.jobs_list.SetSelection(next(i for i, row in enumerate(view.rows) if row['id'] == job))
                view.controls()
                act('load')
                idle(view, lambda: view.current_job == job)
                act('verify')
                idle(view, lambda: view.summary == first and view.outputs.GetCount() == 1)
                require(view.buttons['export'].IsEnabled() and not broker.snapshot()['leases'],
                        'Reopened native job is not verified/exportable.')
                picker_button('export', [('folder', titles[1], str(export_parent)),
                                         ('name', titles[2], export_name)])
                idle(view, lambda: exported_dir.is_dir()
                     and view.status.GetValue() == view._t('Verified audio and provenance exported to the selected new folder.'))
                require((exported_dir / 'media-export.json').is_file(), 'Native export missing manifest.')
                result.update(job=job, job_receipt=first, native_review='PASS',
                              system_file_pickers='AUTOMATED_NATIVE', native_export_path=str(exported_dir))
                act('close')
            except BaseException:
                import traceback
                failures.append(traceback.format_exc())
                view.close()
        rows = support.read_events(events)
        arrival = result['modal_arrival'] = dict(status='PENDING', after=rows[-1]['sequence'] if rows else 0,
            clock='time.perf_counter_ns', started_ns=perf_counter_ns(),
            timeout_seconds=INITIAL_MODAL_READY_SECONDS)
        arrival['deadline_ns'] = arrival['started_ns'] + INITIAL_MODAL_READY_SECONDS * 1_000_000_000
        ui.show_media_conversion(frame, service=service, on_ready=media)
        require(not failures, '\n'.join(failures))
        require(frame.IsEnabled() and result.get('native_review') == 'PASS', 'Native media Close failed.')
        row = result['job_receipt']['outputs'][0]
        exported_dir = Path(result['native_export_path'])
        exported = exported_dir / Path(row['path']).name
        require(digest(exported) == row['sha256'] and pcm(exported) == source_pcm,
                'Actual UI conversion changed original PCM.')
        reopened = MediaConversionService(library.root, ffmpeg=ffmpeg, broker=broker)
        require(reopened.verify(result['job']) == result['job_receipt'], 'New service could not reopen UI job.')
        shutil.copyfile(exported, directory / 'ui-converted-reopened.wav')
        shutil.copyfile(exported_dir / 'media-export.json', directory / 'ui-converted-export.json')
        result.update(export_sha256=digest(exported), pcm=list(pcm(exported)),
            export_manifest_sha256=digest(directory / 'ui-converted-export.json'))
        endpoint = report['selected_render_endpoint']['endpoint_id']
        binding = helper.observe_player_device(endpoint)
        require(binding == report['player_device_binding']['after'], 'Owned endpoint changed before reopen.')
        player = WavePlayer()
        require(player.native is not None, 'Actual reopened WinMM required.')
        player.set_playlist([exported])
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix='res08-ui-reopen') as executor:
            workspace = PlaybackWorkspace(player, exported, library_root=library.root, ffmpeg=ffmpeg,
                                          device_id=binding['selected']['index'])
            window = PlaybackControlsDialog(frame, workspace, executor=executor, language=language)
            def play_reopened():
                try:
                    require(window.dialog.IsModal() and not frame.IsEnabled(), 'Reopened modal not owned.')
                    def act(key, activate=True):
                        name, caption = helper.LABELS[language][key]
                        button(window.dialog, window.buttons[key], name, 'reopened_player', key,
                               provider=caption, activate=activate)
                    act('prepare')
                    require(pump(lambda: not window.busy and workspace.selection is not None, 35),
                            'Reopened native Prepare failed: ' + window.status.GetValue())
                    prepared = workspace.selection.prepared
                    prepared_paths.append(prepared.audio)
                    info = wav_info(prepared.audio)
                    require((info.frames, info.rate, info.channels) == (1440000, 24000, 2)
                            and prepared.source_sha256 == row['sha256'] and prepared.controls.speed == 1.0,
                            'Reopened prepared PCM is not exact.')
                    shutil.copyfile(prepared.audio, directory / 'ui-reopened-prepared.wav')
                    result['prepared_sha256'] = digest(prepared.audio)
                    act('play', activate=False)
                    capture = support.create_render_capture(report['nvda_runtime'], directory / 'ui-reopened-output.wav')
                    try:
                        with capture:
                            require(owned(window.dialog) and focused(window.buttons['play'])
                                    and simulator.Char(wx.WXK_SPACE), 'Reopened Play input refused.')
                            result['actions'][-1]['keyboard'] = 'SPACE'
                            require(pump(lambda: player.status().state == 'playing'), 'Reopened UI Play failed.')
                            started = player.status()
                            require(started.device_id == binding['selected']['index']
                                    and started.device_name == binding['selected']['name'], 'Wrong endpoint.')
                            result['started'] = started.to_dict()
                            end = monotonic() + 9
                            def playing():
                                require(player.status().state == 'playing', 'Reopened playback stopped early.')
                                return monotonic() >= end
                            require(pump(playing, 10), 'Reopened audio observation expired.')
                    finally:
                        result['capture'] = capture.evidence()
                    samples, rate, descriptor = helper.captured_mono(capture.path, support)
                    proof = helper.match_tone_sequence(samples, rate, speed=1.0)
                    proof.update(captured_format=descriptor, wav_sha256=digest(capture.path), endpoint_id=endpoint)
                    result['signal_match'] = proof
                    act('stop')
                    require(pump(lambda: player.status().state == 'stopped'), 'Reopened UI Stop failed.')
                    require(owned(window.dialog) and simulator.Char(wx.WXK_ESCAPE), 'Actual Escape refused.')
                    result['escape_accepted'] = True
                except BaseException:
                    import traceback
                    failures.append(traceback.format_exc())
                    window.close()
            wx.CallLater(250, play_reopened)
            window.show()
            require(not failures, '\n'.join(failures))
            require(window.closed and workspace.closed and frame.IsEnabled()
                    and player.playlist == (exported.resolve(),) and player.status().state == 'stopped'
                    and len(prepared_paths) == 1 and not prepared_paths[0].exists(),
                    'Reopened UI did not restore parent/queue and remove private PCM.')
        require(helper.observe_player_device(endpoint) == binding
                and digest(original) == report['player_source']['sha256']
                and digest(exported) == row['sha256'] and not broker.snapshot()['leases'],
                'Endpoint, original, exported file or leases changed.')
        result.update(status='PASS', queue_restored=True, binding=binding,
            module_sha256=support.module_origins(report['mode'], required_modules=(
                'carr_library.ui.media_conversion', 'carr_library.ui.transcription_dialog',
                'carr_library.ui.desktop_app', 'carr_library.audio.media_conversion',
                'carr_library.ui.playback_controls', 'carr_library.audio.player')))
        hwnd = frame.GetHandle()
        try:
            retire_reader_with_dispatch(wx, gui, frame, nvda, native, support, report)
        finally:
            if not native.IsWindow(hwnd):
                frame = None
    finally:
        try:
            close_route_resources(window, player, frame, native, cleanup_pump, result,
                                  sys.exc_info()[1])
        finally:
            del activation


def verify(directory, expected):
    combined.verify(directory, expected)
    report = json.loads((directory / 'result.json').read_text(encoding='utf-8'))
    route = report['same_recording_ui']
    require(route['status'] == route['native_review'] == 'PASS'
            and route['queue_restored'] and route['escape_accepted'], 'Incomplete native UI continuation.')
    for key in ('physical_hearing', 'physical_keyboard', 'manual_nvda'):
        require(route[key] == 'NOT_RUN', 'Scope falsely promoted: ' + key)
    require((route['fixture_and_preset_selection'], route['export_destination'], route['system_file_pickers'])
            == ('NATIVE_FILE_HARNESS_PRESET', 'NATIVE_UI', 'AUTOMATED_NATIVE'), 'Wrong fixture scope.')
    pickers = route['picker_receipts']
    require([row['kind'] for row in pickers] == ['file', 'folder', 'name']
            and [row['title'] for row in pickers] == list(PICKER_TITLES[report['ui_language']]),
            'Wrong native picker sequence.')
    for row in pickers:
        require(row['pid'] == report['product_pid'] and row['hwnd'] > 0 and row['edit'] > 0
                and row['owner'] in row['owner_chain'][1:] and row['owner_chain'][0] == row['hwnd']
                and row['input'] == 'SendInput Unicode + Enter' and row['settled'] is True
                and row['typed'] == row['edit_readback'], 'Missing native edit/ownership receipt.')
    folder = pickers[1]
    confirmation = folder['confirmation']
    require(folder['navigation_edit_readback'] == Path(folder['typed']).name
            and confirmation['control_id'] == 1
            and confirmation['hwnd'] == confirmation['focused_hwnd'] > 0
            and confirmation['pid'] == report['product_pid']
            and confirmation['native_caption'].replace('&', '') == 'Select Folder'
            and confirmation['keyboard'] == 'SPACE'
            and type(confirmation['tab_presses']) is int
            and 0 <= confirmation['tab_presses'] <= 32
            and folder['speech_before_enter'] <= confirmation['speech_before_space'],
            'Missing owned keyboard folder acceptance after navigation.')
    require(Path(pickers[0]['typed']).name == 'Україна — player tone reference.wav'
            and Path(pickers[1]['typed']).name == 'Експорт UI Ω'
            and pickers[2]['typed'] == 'Результат Ω'
            and Path(route['native_export_path']) == Path(pickers[1]['typed']) / pickers[2]['typed'],
            'Native selected source or export path differs.')
    actions = route['actions']
    require([(r['stage'], r['action']) for r in actions] == [('converter', key) for key in ORDER]
            + [('reopened_player', key) for key in ('prepare', 'play', 'stop')], 'Wrong exact action order.')
    rows = {r['sequence']: r for r in map(json.loads,
            (directory / 'nvda-events.ndjson').read_text(encoding='utf-8').splitlines())}
    support = helper.load_reader_support()
    arrival = route['modal_arrival']
    verify_modal_arrival(arrival, rows[arrival['speech_sequence']], actions[0],
                         pid=report['product_pid'], nvda_pid=report['nvda_pid'],
                         title=MEDIA_TITLES[report['ui_language']],
                         admission=route['action_admissions'][0], transcript=list(rows.values()))
    returns = route['picker_returns']
    require([r['action'] for r in returns] == ['files', 'export'], 'Missing picker-return receipts.')
    for returned, picker, following in zip(returns, (pickers[0], pickers[2]), ('inspect', 'close')):
        key = returned['action']
        action = next(a for a in actions if a['stage'] == 'converter' and a['action'] == key)
        next_action = next(a for a in actions if a['stage'] == 'converter' and a['action'] == following)
        row = rows[returned['speech_sequence']]
        require(action['speech_sequence'] <= returned['after'] == picker['speech_before_enter']
                < row['sequence'] <= next_action['after']
                and returned['owned_window'] == action['owned_window'] == picker['owner']
                and returned['focus'] == row['focus'] and returned['text'] == row['text']
                and row['focus']['hwnd'] == returned['control_hwnd'] == action['focus']['hwnd']
                and row['focus']['role'] == 'BUTTON'
                and support.spoken([row], returned['after'], report['product_pid'],
                    text=MEDIA[report['ui_language']][key], name=PICKER_CAPTIONS[report['ui_language']][key]) == row,
                'Unbound or out-of-order native picker-return speech.')
    previous = 0
    for action in actions:
        row = rows[action['speech_sequence']]
        name = (MEDIA[report['ui_language']][action['action']] if action['stage'] == 'converter'
                else helper.LABELS[report['ui_language']][action['action']][0])
        require(action['caption'] == name and previous <= action['after'] < row['sequence']
                and action['keyboard'] == 'SPACE' and action['owned_window'] > 0
                and (action.get('dispatch') == 'EVT_BUTTON' or
                     (action['stage'], action['action']) == ('reopened_player', 'play'))
                and row['focus'] == action['focus'] and row['text'] == action['text']
                and row['focus']['name'] in (name, action['native_caption'])
                and support.spoken([row], action['after'], report['product_pid'], text=name,
                                   name=row['focus']['name']) == row, 'Unbound keyboard/NVDA observation.')
        previous = row['sequence']
    original, exported = directory / 'player-synthetic-source.wav', directory / 'ui-converted-reopened.wav'
    require(pcm(original) == pcm(exported) == tuple(route['pcm'])
            and digest(exported) == route['export_sha256'] == route['job_receipt']['outputs'][0]['sha256'],
            'UI export differs from source PCM or receipt.')
    manifest_path = directory / 'ui-converted-export.json'
    require(digest(manifest_path) == route['export_manifest_sha256'], 'UI export manifest changed.')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    require(manifest['job'] == route['job'] and len(manifest['outputs']) == 1
            and manifest['outputs'][0]['output']['sha256'] == digest(exported), 'UI manifest differs.')
    prepared = directory / 'ui-reopened-prepared.wav'
    require(digest(prepared) == route['prepared_sha256'] and pcm(prepared)[:4] == (1440000, 24000, 2, 2),
            'UI prepared copy differs.')
    endpoint, binding = report['selected_render_endpoint'], route['binding']
    require(binding == report['player_device_binding']['after'] and binding['endpoint_id'] == endpoint['endpoint_id']
            and binding['selected']['index'] == route['started']['device_id']
            and binding['selected']['name'] == route['started']['device_name'], 'Reopened endpoint differs.')
    capture, wav = route['capture'], directory / 'ui-reopened-output.wav'
    require(capture['status'] == 'PASS' and capture['backend'] == 'wasapi-loopback'
            and capture['actual_native'] == 'WASAPI_CAPTURED' and capture['binding_status'] == 'PASS'
            and capture['selected_endpoint'] == capture['binding_before'] == capture['binding_after'] == endpoint
            and capture['cleanup'] == 'OWNED_RESOURCES_CLOSED' and capture['ended_by'] == 'owner_stop'
            and capture['capture_error'] is None and not capture['capture_errors']
            and capture['signal_packets'] >= 10 and capture['nonzero_samples'] > 0
            and digest(wav) == capture['wav_sha256'] and wav.stat().st_size == capture['wav_bytes'],
            'Reopened UI capture not bound.')
    samples, rate, descriptor = helper.captured_mono(wav, support)
    proof = helper.match_tone_sequence(samples, rate, speed=1.0)
    recorded = route['signal_match']
    require(all(recorded[key] == value for key, value in proof.items())
            and recorded['captured_format'] == descriptor and recorded['wav_sha256'] == digest(wav)
            and recorded['endpoint_id'] == endpoint['endpoint_id'], 'Reopened UI signal differs.')
    root = Path(__file__).resolve().parent.parent
    for module, expected_hash in route['module_sha256'].items():
        parts = module.split('.')
        path = (root / 'src' if parts[0] == 'carr_library' else root).joinpath(*parts)
        path = path / '__init__.py' if path.is_dir() else path.with_suffix('.py')
        require(digest(path) == expected_hash, 'UI runtime module changed: ' + module)
    print(json.dumps(dict(status='PASS', source_commit=expected, ui_language=report['ui_language'],
                          keyboard_actions=len(actions), native_reopened_capture='PASS',
                          manual_nvda='NOT_RUN', physical_hearing='NOT_RUN')))


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--verify':
        verify(Path(sys.argv[2]), sys.argv[3])
    else:
        original_exercise = helper.exercise_player
        def journey(*args, **kwargs):
            run_journey(original_exercise, *args, **kwargs)
        helper.exercise_player = journey
        raise SystemExit(helper.main())
