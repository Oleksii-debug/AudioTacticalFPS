"""Native keyboard provider selection, exact consent and restored derivatives.

Only two owned numeric-loopback HTTP fixtures are used. Their deterministic
responses are deliberately not model inference or translation-quality evidence.
The admitted owned portable NVDA uses actual eSpeak and the signed isolated
WASAPI render endpoint. Two independent derivative-read windows retain fresh
owned speech events and actual non-silent PCM; acoustic content alignment,
physical hearing, human keyboard and language quality remain NOT_RUN.
No application build/install, remote account, private input or paid API is used.
"""
from argparse import ArgumentParser
from contextlib import ExitStack, contextmanager
import ctypes
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from threading import Thread, Timer
from time import monotonic, perf_counter_ns
import traceback


SOURCE_TEXT = 'The archive keeps this exact text.'
DERIVATIVE = 'CONTROLLED LOCAL DERIVATIVE: ' + SOURCE_TEXT
QUEUED_TEXT = 'Queued source requires a fresh decision after restore.'
FIRST_NAME = 'First unused local translator'
SECOND_NAME = 'Second selected local translator'
QUEUED_TITLE = 'Queued before restore'


@contextmanager
def local_endpoint(*, selected):
    """An actual bounded HTTP peer; an unused-profile request is a failure."""
    calls, errors = [], []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def send_value(self, value):
            raw = json.dumps(value, ensure_ascii=False).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def record(self, method, body=None):
            headers = dict(self.headers)
            row = {'method': method, 'path': self.path, 'body': body,
                   'headers': headers, 'client': self.client_address[0]}
            calls.append(row)
            assert selected, 'The first, unselected provider was contacted.'
            assert row['client'] == '127.0.0.1'
            assert not {'authorization', 'x-goog-api-key', 'xi-api-key'}.intersection(
                key.casefold() for key in headers), 'A local request carried credentials.'

        def do_GET(self):
            try:
                self.record('GET')
                assert self.path == '/languages'
                self.send_value([
                    {'code': 'en', 'name': 'English', 'targets': ['uk']},
                    {'code': 'uk', 'name': 'Ukrainian', 'targets': ['en']},
                ])
            except BaseException:
                errors.append(traceback.format_exc())
                self.send_error(400)

        def do_POST(self):
            try:
                count = int(self.headers['Content-Length'])
                assert 0 < count <= 4096
                body = json.loads(self.rfile.read(count))
                self.record('POST', body)
                assert self.path == '/translate'
                assert body == {'q': SOURCE_TEXT, 'source': 'en', 'target': 'uk', 'format': 'text'}
                self.send_value({'translatedText': DERIVATIVE})
            except BaseException:
                errors.append(traceback.format_exc())
                self.send_error(400)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    thread = Thread(target=lambda: server.serve_forever(poll_interval=.02), daemon=True)
    thread.start()
    try:
        yield {'endpoint': f'http://127.0.0.1:{server.server_port}',
               'calls': calls, 'errors': errors}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        if thread.is_alive():
            raise RuntimeError('Owned loopback fixture did not stop.')


def files_below(folder):
    return {path.relative_to(folder).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in folder.rglob('*') if path.is_file()}


def restored_export_evidence(before, after):
    """Require exact payload bytes and the one documented authority transition."""
    expected, actual = files_below(before), files_below(after)
    if set(expected) != set(actual) or 'translation-provenance.json' not in expected:
        raise AssertionError('The restored export inventory changed.')
    for name in expected.keys() - {'translation-provenance.json'}:
        if expected[name] != actual[name]:
            raise AssertionError('The restored derivative payload changed: ' + name)
    first = json.loads((before / 'translation-provenance.json').read_text(encoding='utf-8'))
    second = json.loads((after / 'translation-provenance.json').read_text(encoding='utf-8'))
    if first.pop('decoded_receipt_evidence', None) != ['ledger-bound']:
        raise AssertionError('The original one-part export lacks live ledger evidence.')
    if second.pop('decoded_receipt_evidence', None) != ['checkpoint-only']:
        raise AssertionError('The restored export must declare checkpoint-only evidence.')
    if first != second:
        raise AssertionError('Restored export changed provenance outside its authority field.')
    return {'payload_bytes': 'IDENTICAL', 'before': expected, 'after': actual,
            'provenance_transition': {'decoded_receipt_evidence':
                {'before': ['ledger-bound'], 'after': ['checkpoint-only']}}}


def nvda_source_helper():
    # -I deliberately removes the probe directory from sys.path. Load the
    # established lifecycle helper by its admitted sibling source path.
    path = Path(__file__).with_name('native_nvda_research_smoke.py')
    spec = importlib.util.spec_from_file_location('res14_owned_nvda_capture', path)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    return helper


def nvda_probe_paths(report_path):
    """Use absolute paths before a different executable changes its cwd."""
    report = Path(report_path).resolve()
    folder = report.parent / (report.stem + '-nvda')
    return folder, folder / 'profile', folder / 'nvda.log'


def read_native_derivative(capture, wx, simulator, foreground, actions,
                           control, expected, wait):
    """Finish owned key edges before the next navigation event can be sent."""
    if control.GetValue() != expected:
        raise AssertionError('The focused native derivative changed before review.')
    reader = capture.NativeReadAll(wx, simulator, foreground, actions, control, expected)
    completed = False
    try:
        # Reuse the qualified reader: Ctrl+Home and NVDA+Down each deliver one
        # key edge per event-loop turn, including every modifier release.
        yield from wait(reader, 'Native derivative read command and modifier release', 10)
        completed = True
    finally:
        reader.close(suppress_errors=not completed)


def derivative_speech_evidence(events, boundary, *, observer_pid, process_id,
                               hwnd, is_child):
    """Finish observed speech before closing the independently owned capture.

    WASAPI packet totals are finalized on context exit. They cannot be used as
    a readiness predicate while that context is still open. Keep this event
    predicate separate from the mandatory closed-capture packet verification.
    """
    def fresh(kind):
        return [row for row in events[boundary['event_index']:]
                if row.get('kind') == kind and row.get('pid') == observer_pid
                and row.get('synth') == 'espeak'
                and row.get('sequence', 0) > boundary['sequence']
                and row.get('perf_counter_ns', 0) > boundary['perf_counter_ns']
                and row.get('focus', {}).get('process_id') == process_id
                and (row.get('focus', {}).get('window_handle') == hwnd or
                     (row.get('focus', {}).get('window_handle') and
                      is_child(hwnd, row['focus']['window_handle'])))]

    def joined(rows):
        return ' '.join(' '.join(row.get('text', '') for row in rows).split()).casefold()

    generated, synthesized = fresh('generated_speech'), fresh('synth_speech')
    if (' '.join(DERIVATIVE.split()).casefold() not in joined(generated)
            or SOURCE_TEXT.casefold().rstrip('.') not in joined(synthesized)):
        return None
    last_speech = max(synthesized, key=lambda row: row['sequence'])
    completed = [row for row in events[boundary['event_index']:]
                 if row.get('kind') == 'synth_done' and row.get('pid') == observer_pid
                 and row.get('synth') == 'espeak'
                 and row.get('sequence', 0) > last_speech['sequence']
                 and row.get('perf_counter_ns', 0) > last_speech['perf_counter_ns']]
    if not completed:
        return None
    return {'generated': generated, 'synthesized': synthesized,
            'synth_completed': completed}


def verify_derivative_wave(path, render):
    """Independently verify the original PCM or float WAV and packet hashes."""
    # Reuse the qualified format-aware native WAV reader. Python's wave module
    # cannot decode the genuine IEEE-float WAVEFORMATEXTENSIBLE endpoint output.
    source = Path(__file__).resolve().parents[2] / 'scripts/windows_thorium_reader_smoke.py'
    spec = importlib.util.spec_from_file_location('derivative_native_wave_reader', source)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    if (render.get('status') != 'PASS' or render.get('actual_native') != 'WASAPI_CAPTURED'
            or render.get('cleanup') != 'OWNED_RESOURCES_CLOSED'
            or render.get('capture_error') is not None
            or render.get('packet_count', 0) < 10
            or render.get('nonzero_packets', 0) < 10):
        raise AssertionError('The completed derivative capture lacks native packet evidence.')
    windows = helper.pcm_windows(path, render)
    if not windows or not any(row['rms'] > 1e-5 for row in windows):
        raise AssertionError('The independently decoded derivative WAV is silent.')
    return {'status': 'PASS', 'wav_sha256': sha256(Path(path).read_bytes()).hexdigest(),
            'windows': len(windows), 'nonzero_windows': sum(row['rms'] > 1e-5 for row in windows),
            'format_kind': render['format']['kind'], 'packet_hashes': 'VERIFIED',
            'acoustic_content_alignment': 'NOT_RUN'}


def native_confirmation_button(rows, *, affirmative):
    """Resolve one owned enabled native button, never trust an ambiguous ID."""
    captions = {'Yes', '&Yes', 'Так', '&Так'} if affirmative else {'No', '&No', 'Ні', '&Ні'}
    ids = {0, 6, 5103} if affirmative else {0, 7, 5104}
    matches = [row for row in rows if row['caption'] in captions and row['class'].lower() == 'button'
               and row['owned'] and row['visible'] and row['enabled']]
    if len(matches) != 1 or matches[0]['id'] not in ids:
        raise AssertionError('Native confirmation button is ambiguous, disabled, unowned or contradictory.')
    return matches[0]


def confirmation_event_mark(events, recorded_ns):
    """Bind observations before the key that opens a new native confirmation."""
    sequences = [row['sequence'] for row in events]
    if (type(recorded_ns) is not int or recorded_ns <= 0
            or any(type(value) is not int or value <= 0 for value in sequences)
            or sequences != sorted(set(sequences))):
        raise AssertionError('The consent observation boundary is invalid.')
    return {'event_index': len(events), 'sequence': sequences[-1] if sequences else 0,
            'perf_counter_ns': recorded_ns}


def observed_activation(focus_route, observe, activate):
    """Observe after keyboard focus, but before activation can emit dialog text."""
    yield from focus_route
    boundary = observe()
    activate()
    return boundary


def owned_native_thread(native, hwnd, process_id):
    if type(hwnd) is not int or hwnd <= 0 or not native.IsWindow(hwnd):
        return None
    process = ctypes.c_ulong()
    thread = native.GetWindowThreadProcessId(hwnd, ctypes.byref(process))
    return thread if thread and process.value == process_id else None


def confirmation_speech_evidence(events, boundary, *, native, dialog_hwnd,
                                 observer_pid, process_id, required,
                                 event_kind='generated_speech', synth='silence'):
    """Read exact consent content from fresh, owned accessibility observations."""
    if ((event_kind, synth) not in (('generated_speech', 'silence'), ('synth_speech', 'espeak'))
            or not required or any(not isinstance(value, str) or not value for value in required)
            or type(observer_pid) is not int or observer_pid <= 0
            or type(process_id) is not int or process_id <= 0
            or set(boundary) != {'event_index', 'sequence', 'perf_counter_ns'}
            or any(type(value) is not int for value in boundary.values())
            or boundary['event_index'] < 0 or boundary['sequence'] < 0
            or boundary['perf_counter_ns'] <= 0):
        raise AssertionError('The exact consent evidence request is invalid.')
    thread = owned_native_thread(native, dialog_hwnd, process_id)
    if thread is None:
        raise AssertionError('The consent dialog HWND is not live and owned.')
    observed = []
    for row in events[boundary['event_index']:]:
        focus = row.get('focus', {})
        sequence, recorded = row.get('sequence'), row.get('perf_counter_ns')
        hwnd = focus.get('window_handle')
        if (row.get('kind') != event_kind or row.get('pid') != observer_pid
                or row.get('synth') != synth or focus.get('process_id') != process_id
                or type(sequence) is not int or sequence <= boundary['sequence']
                or type(recorded) is not int or recorded <= boundary['perf_counter_ns']
                or not isinstance(row.get('text'), str)
                or owned_native_thread(native, hwnd, process_id) != thread
                or hwnd != dialog_hwnd and not native.IsChild(dialog_hwnd, hwnd)):
            continue
        observed.append({key: row[key] for key in
            ('sequence', 'perf_counter_ns', 'pid', 'kind', 'synth', 'text', 'focus')})
    body = '\n'.join(row['text'] for row in observed)
    if not all(value in body for value in required):
        return None
    return {'source': 'owned NVDA ' + event_kind, 'boundary': dict(boundary),
            'dialog_hwnd': dialog_hwnd, 'dialog_thread_id': thread,
            'observed_content': body, 'events': observed}


def paired_confirmation_speech_evidence(events, boundary, *, native, dialog_hwnd,
                                        observer_pid, process_id, required):
    """Keep exact disclosure text and its causally linked synth event separate.

    The read-only NVDA observer binds the original cancellable command object
    to the manager's actual utterance index. Neither event adjacency nor a
    guessed pronunciation of an endpoint can establish that binding.
    """
    if (not required or any(not isinstance(value, str) or not value for value in required)
            or type(observer_pid) is not int or observer_pid <= 0
            or type(process_id) is not int or process_id <= 0
            or set(boundary) != {'event_index', 'sequence', 'perf_counter_ns'}
            or any(type(value) is not int for value in boundary.values())
            or boundary['event_index'] < 0 or boundary['sequence'] < 0
            or boundary['perf_counter_ns'] <= 0):
        raise AssertionError('The exact paired consent evidence request is invalid.')
    thread = owned_native_thread(native, dialog_hwnd, process_id)
    if thread is None:
        raise AssertionError('The paired consent dialog HWND is not live and owned.')

    def owned(row, kind):
        focus = row.get('focus', {})
        sequence, recorded = row.get('sequence'), row.get('perf_counter_ns')
        hwnd = focus.get('window_handle')
        return (row.get('kind') == kind and row.get('pid') == observer_pid
                and row.get('synth') == 'espeak' and focus.get('process_id') == process_id
                and type(sequence) is int and sequence > boundary['sequence']
                and type(recorded) is int and recorded > boundary['perf_counter_ns']
                and isinstance(row.get('text'), str) and bool(row['text'].strip())
                and owned_native_thread(native, hwnd, process_id) == thread
                and (hwnd == dialog_hwnd or native.IsChild(dialog_hwnd, hwnd)))

    fresh = events[boundary['event_index']:]
    generated = {}
    for position, row in enumerate(fresh):
        if (owned(row, 'generated_speech')
                and row.get('commands') == ['FocusLossCancellableSpeechCommand']):
            generated.setdefault(row['sequence'], []).append((position, row))
    raw_events, audible_events, bindings = [], [], []
    used_raw, used_synth, used_indices = set(), set(), set()
    for position, row in enumerate(fresh):
        if not owned(row, 'synth_speech'):
            continue
        link, indices, commands = (row.get('speech_link'), row.get('speech_indices'),
                                   row.get('commands'))
        if (not isinstance(link, dict)
                or set(link) != {'schema', 'generated_sequence', 'utterance_index'}
                or link.get('schema') != 'nvda-generated-synth-link/1'
                or type(link.get('generated_sequence')) is not int
                or link['generated_sequence'] <= 0
                or type(link.get('utterance_index')) is not int
                or link['utterance_index'] < 0
                or not isinstance(indices, list) or not indices
                or any(type(index) is not int or index < 0 for index in indices)
                or len(indices) != len(set(indices))
                or link['utterance_index'] not in indices
                or not isinstance(commands, list)
                or commands.count('IndexCommand') != len(indices)):
            continue
        sources = generated.get(link['generated_sequence'], [])
        if len(sources) != 1:
            continue
        source_position, source = sources[0]
        if (source_position >= position or source['sequence'] >= row['sequence']
                or source['perf_counter_ns'] >= row['perf_counter_ns']
                or source['focus'] != row['focus']):
            continue
        if (source['sequence'] in used_raw or row['sequence'] in used_synth
                or used_indices.intersection(indices)):
            return None
        used_raw.add(source['sequence'])
        used_synth.add(row['sequence'])
        used_indices.update(indices)
        raw_events.append(source)
        audible_events.append(row)
        bindings.append({**link, 'synth_sequence': row['sequence']})
    body = '\n'.join(row['text'] for row in raw_events)
    if not all(value in body for value in required):
        return None
    return {'source': 'owned NVDA generated_speech causally linked to synth_speech',
            'boundary': dict(boundary), 'dialog_hwnd': dialog_hwnd,
            'dialog_thread_id': thread, 'observed_content': body,
            'audible_content': '\n'.join(row['text'] for row in audible_events),
            'events': raw_events, 'audible_events': audible_events, 'bindings': bindings}


def reject_owned_confirmation(native, dialog_hwnd, controls, *, process_id):
    """Failure cleanup clicks only the proven semantic No child of this dialog."""
    thread = owned_native_thread(native, dialog_hwnd, process_id)
    if thread is None:
        raise AssertionError('The failed confirmation HWND is not live and owned.')
    wanted = native_confirmation_button(controls, affirmative=False)
    hwnd = wanted['hwnd']
    if (owned_native_thread(native, hwnd, process_id) != thread
            or not native.IsChild(dialog_hwnd, hwnd)
            or not native.IsWindowVisible(hwnd) or not native.IsWindowEnabled(hwnd)
            or native.GetDlgCtrlID(hwnd) != wanted['id']):
        raise AssertionError('The failure-cleanup No button changed native ownership.')
    # Cleanup is not an acceptance keyboard action. Posting BM_CLICK avoids
    # Enter at an unknown focus and Escape before a TaskDialog is ready.
    if not native.PostMessageW(hwnd, 0x00F5, 0, 0):  # BM_CLICK
        raise AssertionError('Windows rejected the owned confirmation refusal.')
    return {'dialog_hwnd': dialog_hwnd, 'button_hwnd': hwnd,
            'button_id': wanted['id'], 'button_caption': wanted['caption'],
            'method': 'owned semantic No BM_CLICK', 'acceptance_evidence': False}


def failed_cleanup_exit(exit_process=os._exit):
    try:
        print('FAIL: Owned native confirmation cleanup exceeded its five-second bound.', flush=True)
    finally:
        exit_process(1)


def start_nvda_for_report(capture, root, report, language):
    # NVDA changes cwd to its portable app directory before normalizing CLI
    # paths. Both the prepared profile and its log must therefore be absolute.
    folder = report.parent.resolve(strict=True) / (report.stem + '-nvda')
    folder.mkdir(parents=False, exist_ok=False)
    return capture.start_nvda(root.resolve(strict=True), folder / 'profile',
                              folder / 'nvda.log', 'silence', ui_language=language)


def retire_desktop(wx, gui, frame, retired, *, native, require_main_loop=True):
    """Close once through production and prove the exact owned HWND is gone."""
    if not retired:
        hwnd = frame.GetHandle()
        if not hwnd or not native.IsWindow(hwnd):
            raise AssertionError('The provider desktop has no live native HWND.')
        process = ctypes.c_ulong()
        thread = native.GetWindowThreadProcessId(hwnd, ctypes.byref(process))
        if not thread or process.value != os.getpid():
            raise AssertionError('The provider desktop HWND is not owned by this process.')
        retired.update(source_hwnd=hwnd, source_process_id=process.value,
                       source_thread_id=thread, destroyed=False,
                       wx_destroy_identity_observed=False, close_requested=False)

        def observe_destroy(event):
            if event.GetEventObject() is frame:
                retired['wx_destroy_identity_observed'] = True
            event.Skip()

        frame.Bind(wx.EVT_WINDOW_DESTROY, observe_destroy)
    if not retired['close_requested']:
        gui.SetTopWindow(None)
        if not frame.Close():
            raise AssertionError('The provider desktop refused its normal close handler.')
        retired.update(close_requested=True, frame_closing=bool(frame._closing),
                       progress_closed=bool(frame.operation_progress.closed),
                       progress_timer_stopped=not frame.operation_progress.timer.IsRunning())
    if not all(retired[key] for key in ('frame_closing', 'progress_closed', 'progress_timer_stopped')):
        raise AssertionError('The provider desktop did not stop progress before destruction.')
    # A wx destroy callback can use another Python wrapper, and even an exact
    # callback does not prove that the captured operating-system window is gone.
    yield (lambda: not native.IsWindow(retired['source_hwnd']),
           'provider desktop completed native retirement', 20)
    retired['destroyed'] = not bool(native.IsWindow(retired['source_hwnd']))
    receipt = {key: retired[key] for key in ('destroyed', 'close_requested', 'frame_closing',
                                           'progress_closed', 'progress_timer_stopped',
                                           'source_hwnd', 'source_process_id', 'source_thread_id',
                                           'wx_destroy_identity_observed')}
    receipt.update(main_loop_running=bool(gui.IsMainLoopRunning()),
                   exit_on_frame_delete=bool(gui.GetExitOnFrameDelete()))
    if (not receipt['destroyed'] or receipt['exit_on_frame_delete']
            or require_main_loop and not receipt['main_loop_running']):
        raise AssertionError('The provider desktop did not complete native retirement.')
    return receipt


def native_menu_matches(menu, command_ids):
    """Bind a native menu event by its complete command inventory, not its wrapper."""
    if menu is None or not command_ids or len(command_ids) > 64:
        return False
    observed = tuple(item.GetId() for item in menu.GetMenuItems() if not item.IsSeparator())
    return observed == command_ids and len(set(observed)) == len(observed)


def run_native(args, report):
    import wx
    from carr_library.application import LibraryApp
    from carr_library.assistant.translation import TranslationService, translation_approval
    from carr_library.library_backup import create_backup, restore_backup, verify_backup
    from carr_library.providers import ProfileStore, ProviderProfile
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.api_connection_labels import UK as API_UK
    from carr_library.ui.translation_labels import UK as TRANSLATION_UK
    from carr_library.ui.studio_dialog_language import accessible_caption

    checks, failures, actions = report['checks'], report['failures'], report['keyboard_events']
    timers, frames, frame_lifetimes = [], [], {}
    state = {'done': False, 'failed': False, 'pending': None, 'confirmation': None}
    failure_watchdog = None
    nvda_process = nvda_events = nvda_identity = None
    capture = None
    from windows_nvda_reader_smoke import (admit_owned_runtime, selected_render_endpoint,
                                           create_render_capture)
    receipt, _, executable = admit_owned_runtime(args.audio_receipt, args.source_commit)
    endpoint = selected_render_endpoint(receipt)
    if endpoint is None or executable.parent != args.nvda_root.resolve(strict=True):
        raise AssertionError('The exact owned WASAPI endpoint and portable NVDA are required.')
    report['selected_render_endpoint'] = endpoint
    report['audio_phases'] = []
    foreground = ctypes.windll.user32.GetForegroundWindow
    foreground.restype = ctypes.c_void_p
    get_focus = ctypes.windll.user32.GetFocus
    get_focus.restype = ctypes.c_void_p
    user32 = ctypes.windll.user32
    user32.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
    user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    user32.GetWindowThreadProcessId.restype = ctypes.c_ulong
    user32.GetDlgCtrlID.argtypes = [ctypes.c_void_p]
    user32.GetDlgCtrlID.restype = ctypes.c_int
    user32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    for name in ('IsWindow', 'IsWindowVisible', 'IsWindowEnabled'):
        fn = getattr(user32, name)
        fn.argtypes = [ctypes.c_void_p]
        fn.restype = ctypes.c_int
    user32.IsChild.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    user32.IsChild.restype = ctypes.c_int
    user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    user32.PostMessageW.restype = ctypes.c_int

    def checked(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS: ' + label, flush=True)

    def fail(reason):
        nonlocal failure_watchdog
        if state['failed']:
            return
        state['failed'] = True
        failures.append(reason)
        # Schedule bounded refusal before attempting any fallible persistence.
        # The watchdog only terminates this failed probe, never another process.
        failure_watchdog = Timer(5, failed_cleanup_exit)
        failure_watchdog.daemon = True
        failure_watchdog.start()
        timers.append(wx.CallLater(0, failure_cleanup_step))
        # Preserve the first failure before native modal/window teardown, which
        # can itself fail to return. Final acceptance still needs result.json.
        try:
            print('FAIL: ' + reason, flush=True)
            partial = args.report.with_name(args.report.stem + '-failure.json')
            with partial.open('x', encoding='utf-8', newline='\n') as stream:
                json.dump(report, stream, ensure_ascii=False, indent=2)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
        except OSError:
            failures.append('Failure receipt could not be persisted: ' + traceback.format_exc())
        for frame in frames:
            if frame:
                frame.cancel_event.set()

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            fail(traceback.format_exc())
            # Keep dispatching long enough to retire the exact owned modal.
            # The failure-only watchdog bounds this cleanup independently.
            return True

    gui = ProbeApp(False)
    gui.SetExitOnFrameDelete(False)
    simulator = wx.UIActionSimulator()
    checked('Actual Windows wx native controls', wx.Platform == '__WXMSW__')

    def text_of(handle):
        size = user32.GetWindowTextLengthW(handle)
        if size > 65536:
            raise ValueError('Native window text exceeds the fixture limit.')
        buffer = ctypes.create_unicode_buffer(size + 1)
        user32.GetWindowTextW(handle, buffer, len(buffer))
        return buffer.value

    def owned_foreground():
        handle = foreground()
        process = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(process))
        return handle if handle and process.value == os.getpid() else None

    def press(key, modifiers=wx.MOD_NONE):
        if not owned_foreground():
            raise RuntimeError('The fixture does not own native foreground input.')
        if not simulator.Char(key, modifiers):
            raise RuntimeError('Windows rejected keyboard input.')
        actions.append({'key': key, 'modifiers': modifiers})

    def type_ascii(value):
        value.encode('ascii')
        if not owned_foreground() or not simulator.Text(value.encode('ascii')):
            raise RuntimeError('Windows rejected typed fixture text.')
        actions.append({'typed_ascii': value})

    def wait(predicate, label, timeout=15):
        yield predicate, label, timeout

    def modal(title):
        return next((window for window in wx.GetTopLevelWindows()
                     if isinstance(window, wx.Dialog) and window.IsShown()
                     and window.GetTitle() == title), None)

    def named(window, name):
        pending, found = [window], []
        while pending:
            child = pending.pop()
            if child.GetName() == name:
                found.append(child)
            pending.extend(child.GetChildren())
        if len(found) != 1:
            raise AssertionError(f'Expected one native control {name!r}, found {len(found)}.')
        return found[0]

    def descendants(window):
        pending = list(window.GetChildren())
        while pending:
            child = pending.pop()
            yield child
            pending.extend(child.GetChildren())

    def label(value, *, api=False):
        translations = API_UK if api else TRANSLATION_UK
        return translations.get(value, value) if args.language == 'uk' else value

    def control(dialog, caption, *, api=False):
        return named(dialog, accessible_caption(label(caption, api=api)))

    def focus(target, label_text):
        checked('Keyboard target is available: ' + label_text,
                target.IsShownOnScreen() and target.IsEnabled() and target.AcceptsFocusFromKeyboard())
        for _ in range(90):
            if wx.Window.FindFocus() == target:
                return
            previous = wx.Window.FindFocus()
            press(wx.WXK_TAB)
            yield from wait(lambda: wx.Window.FindFocus() != previous,
                            'Native Tab advances focus: ' + label_text, 5)
        raise AssertionError('Tab did not reach ' + label_text)

    def activate(target, label_text, *, consent_title=None):
        if consent_title is not None:
            state['confirmation'] = {'title': consent_title, 'hwnd': None}
            return (yield from observed_activation(focus(target, label_text),
                mark_confirmation, lambda: press(wx.WXK_SPACE)))
        yield from focus(target, label_text)
        press(wx.WXK_SPACE)

    def select_item(choice, index, label_text):
        yield from focus(choice, label_text)
        press(wx.WXK_HOME)
        yield from wait(lambda: choice.GetSelection() == 0, label_text + ' selects first item')
        for selected_index in range(1, index + 1):
            press(wx.WXK_DOWN)
            yield from wait(lambda value=selected_index: choice.GetSelection() == value,
                            label_text + ' advances by Down')

    def mark():
        return len(capture.read_events(nvda_events)) if nvda_events is not None else 0

    def mark_confirmation():
        if nvda_events is None or nvda_identity is None:
            raise AssertionError('Exact native consent requires the owned accessibility observer.')
        return confirmation_event_mark(capture.read_events(nvda_events), perf_counter_ns())

    def speech_since(start, required, description):
        if nvda_events is None:
            return
        def rows():
            return [row for row in capture.read_events(nvda_events)[start:]
                    if row.get('kind') == 'generated_speech'
                    and row.get('focus', {}).get('process_id') == os.getpid()]
        def matches():
            # Native say-all can split a visually wrapped line into segments
            # that already end with whitespace. Keep the raw receipt and exact
            # control value; only compare inter-word speech spacing here.
            actual = ' '.join(' '.join(row.get('text', '') for row in rows()).split()).casefold()
            return all(' '.join(part.split()).casefold() in actual for part in required)
        yield from wait(matches, 'Actual NVDA-generated text: ' + description, 20)
        observed = rows()
        checked('Owned NVDA identity: ' + description,
                all(row.get('pid') == nvda_identity['pid'] and row.get('synth') == 'espeak'
                    for row in observed))
        report['nvda_observations'].append({'description': description, 'required': required,
            'events': [{'sequence': row['sequence'], 'text': row['text'],
                        'focus': row['focus']} for row in observed]})

    def read_derivative_audio(control_value, description, file_name):
        # The existing exact control-value/read-key checks are unchanged.
        # Only the read phase is captured, separately for the live and restored
        # derivative. A text event is not itself proof of rendered PCM.
        yield from focus(control_value, description)
        hwnd = int(control_value.GetHandle())
        if not owned_native_thread(user32, hwnd, os.getpid()):
            raise AssertionError('The derivative control is not a live owned HWND.')
        audio = create_render_capture(receipt, args.report.parent / file_name)
        phase = {'description': description, 'status': 'FAIL', 'hwnd': hwnd,
                 'acoustic_content_alignment': 'NOT_RUN'}
        report['audio_phases'].append(phase)
        try:
            try:
                with audio:
                    boundary = confirmation_event_mark(capture.read_events(nvda_events), perf_counter_ns())
                    phase['boundary'] = boundary
                    yield from read_native_derivative(capture, wx, simulator, foreground,
                                                      actions, control_value, DERIVATIVE, wait)
                    def observed():
                        evidence = derivative_speech_evidence(capture.read_events(nvda_events), boundary,
                            observer_pid=nvda_identity['pid'], process_id=os.getpid(),
                            hwnd=hwnd, is_child=user32.IsChild)
                        if evidence is not None:
                            phase.update(evidence)
                        return evidence is not None
                    yield from wait(observed, 'Fresh owned derivative eSpeak completed: ' + description, 20)
            finally:
                # Preserve actual render diagnostics even when speech or owned
                # cleanup fails. Never rewrite a failed attempt as native PASS.
                phase['render'] = audio.evidence()
            checked('Exact endpoint-bound derivative render: ' + description,
                    phase['render']['status'] == 'PASS'
                    and phase['render']['actual_native'] == 'WASAPI_CAPTURED'
                    and phase['render']['selected_endpoint'] == phase['render']['binding_before']
                    == phase['render']['binding_after'] == endpoint
                    and phase['render']['cleanup'] == 'OWNED_RESOURCES_CLOSED'
                    and phase['render']['capture_error'] is None
                    and audio.packet_count >= 10 and audio.nonzero_packets >= 10
                    and audio.path.is_file())
            phase['independent_wave'] = verify_derivative_wave(audio.path, phase['render'])
            phase['status'] = 'PASS'
            # Retain the original independent generated-text receipt too.
            yield from speech_since(boundary['event_index'], [DERIVATIVE], description)
        except BaseException:
            phase['status'] = 'FAIL'
            phase['failure'] = traceback.format_exc()
            raise

    menu_state = {}
    def observe_menu_open(event):
        if native_menu_matches(event.GetMenu(), menu_state.get('command_ids', ())):
            menu_state['opened'] = True
        event.Skip()

    def observe_menu_highlight(event):
        if menu_state.get('opened'):
            menu_state['highlight'] = event.GetId()
        event.Skip()

    def open_menu(frame, item):
        target_id = item.GetId()
        positions = [index for index in range(frame.menu_bar.GetMenuCount())
                     if any(entry.GetId() == target_id
                            for entry in frame.menu_bar.GetMenu(index).GetMenuItems()
                            if not entry.IsSeparator())]
        checked('Selected command belongs to one native menu', len(positions) == 1 and item.IsEnabled())
        menu = frame.menu_bar.GetMenu(positions[0])
        command_ids = tuple(entry.GetId() for entry in menu.GetMenuItems() if not entry.IsSeparator())
        checked('Native menu command inventory is bounded and unique',
                native_menu_matches(menu, command_ids))
        menu_state.clear()
        menu_state.update(command_ids=command_ids, opened=False, highlight=None)
        # F10 uses the ordinary Windows menu route without assuming the current
        # keyboard layout maps an ASCII access key to the intended command.
        # Each yield lets the original wx dispatcher deliver native key events.
        press(wx.WXK_F10)
        yield from wait(lambda: True, 'Enter the actual native menu bar')
        press(wx.WXK_HOME)
        yield from wait(lambda: True, 'Select the first native menu')
        for _ in range(positions[0]):
            press(wx.WXK_RIGHT)
            yield from wait(lambda: True, 'Navigate the actual native menu bar')
        press(wx.WXK_DOWN)
        yield from wait(lambda: menu_state['opened'], 'Exact native menu opened from the keyboard')
        entries = [entry for entry in menu.GetMenuItems() if not entry.IsSeparator() and entry.IsEnabled()]
        entry_ids = [entry.GetId() for entry in entries]
        checked('Native menu target is bounded and unique', len(entries) <= 64 and entry_ids.count(target_id) == 1)
        press(wx.WXK_HOME)
        yield from wait(lambda: menu_state['highlight'] == entries[0].GetId(), 'Home selects first menu item')
        for position in range(1, entry_ids.index(target_id) + 1):
            press(wx.WXK_DOWN)
            yield from wait(lambda selected=entries[position].GetId(): menu_state['highlight'] == selected,
                            'Down selects next native menu item')
        checked('Exact intended command highlighted', menu_state['highlight'] == target_id)
        press(wx.WXK_RETURN)

    def native_confirmation(title):
        handle = owned_foreground()
        return handle if handle and text_of(handle) == title else None

    def confirmation_controls(handle):
        controls = []
        callback_type = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
        def observed(child, _):
            caption = text_of(child)
            class_name = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(child, class_name, len(class_name))
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(child, ctypes.byref(pid))
            controls.append({'hwnd': child, 'caption': caption, 'class': class_name.value,
                'id': user32.GetDlgCtrlID(child),
                'owned': bool(user32.IsChild(handle, child)) and pid.value == os.getpid(),
                'visible': bool(user32.IsWindowVisible(child)),
                'enabled': bool(user32.IsWindowEnabled(child))})
            return 1
        callback = callback_type(observed)
        user32.EnumChildWindows.argtypes = [ctypes.c_void_p, callback_type, ctypes.c_void_p]
        user32.EnumChildWindows(handle, callback, None)
        return controls

    def failure_cleanup_step():
        try:
            confirmation = state['confirmation']
            if confirmation is not None:
                handle = confirmation['hwnd']
                if handle is None:
                    handle = native_confirmation(confirmation['title'])
                    confirmation['hwnd'] = handle
                if handle is None or user32.IsWindow(handle):
                    if handle is not None and not confirmation.get('refusal_posted'):
                        report['failure_confirmation_cleanup'] = reject_owned_confirmation(
                            user32, handle, confirmation_controls(handle), process_id=os.getpid())
                        confirmation['refusal_posted'] = True
                    timers.append(wx.CallLater(80, failure_cleanup_step))
                    return
                report.setdefault('failure_confirmation_cleanup', {})['native_destroyed'] = True
                state['confirmation'] = None
            for window in list(wx.GetTopLevelWindows()):
                if isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
            loop = gui.GetMainLoop()
            if loop is not None:
                loop.ScheduleExit(1)
        except BaseException:
            # A not-yet-created or ambiguous No button never permits a guessed
            # key. Retry while the five-second failure watchdog remains armed.
            if not state.get('cleanup_error_recorded'):
                failures.append('Native refusal cleanup: ' + traceback.format_exc())
                state['cleanup_error_recorded'] = True
            timers.append(wx.CallLater(80, failure_cleanup_step))

    def confirm(title, accept, required, *, boundary):
        yield from wait(lambda: native_confirmation(title) is not None, 'Native confirmation: ' + title)
        handle = native_confirmation(title)
        state['confirmation']['hwnd'] = handle
        evidence = None

        def exact_observation():
            nonlocal evidence
            if native_confirmation(title) != handle:
                raise AssertionError('The exact confirmation lost its owned native foreground.')
            evidence = paired_confirmation_speech_evidence(capture.read_events(nvda_events), boundary,
                native=user32, dialog_hwnd=int(handle), observer_pid=nvda_identity['pid'],
                process_id=os.getpid(), required=required)
            return evidence is not None

        yield from wait(exact_observation, 'Owned accessibility exposes exact consent: ' + title)
        controls = confirmation_controls(handle)
        no = native_confirmation_button(controls, affirmative=False)
        checked('Native confirmation defaults to No', get_focus() == no['hwnd'])
        checked('Native confirmation exposes the exact selected endpoint and task',
                all(value in evidence['observed_content'] for value in required))
        wanted = native_confirmation_button(controls, affirmative=accept)
        for _ in range(8):
            focused = get_focus()
            if focused == wanted['hwnd']:
                break
            press(wx.WXK_TAB)
            yield from wait(lambda previous=focused: get_focus() != previous, 'Tab selects confirmation decision')
        checked('Native confirmation decision is explicit', get_focus() == wanted['hwnd'])
        report['consent_decisions'].append({'title': title, 'accepted': accept,
                                            'button_id': wanted['id'], 'button_caption': wanted['caption'],
                                            'button_hwnd': int(wanted['hwnd']), 'owned_handle': int(handle),
                                            'required_content': list(required),
                                            'observed_content': evidence['observed_content'],
                                            'accessibility_evidence': evidence})
        press(wx.WXK_RETURN)
        yield from wait(lambda: native_confirmation(title) is None, 'Native confirmation closed')
        state['confirmation'] = None

    def attach_frame(library):
        frame = DesktopFrame(library, ui_language=args.language)
        frame.Bind(wx.EVT_MENU_OPEN, observe_menu_open)
        frame.Bind(wx.EVT_MENU_HIGHLIGHT_ALL, observe_menu_highlight)
        frame.SetSize((1250, 1000))
        frame.Show()
        frame.Raise()
        frames.append(frame)
        frame_lifetimes[id(frame)] = {}
        gui.SetTopWindow(frame)
        return frame

    with ExitStack() as resources, TemporaryDirectory(prefix='res14-native-provider-') as temporary, \
            local_endpoint(selected=False) as unused, local_endpoint(selected=True) as selected_server:
        # Retain actual observations even when a later native step fails.
        report['http_calls'] = {'unused_profile': unused['calls'],
                                'selected_profile': selected_server['calls']}
        report['http_errors_by_profile'] = {'unused_profile': unused['errors'],
                                          'selected_profile': selected_server['errors']}
        root = Path(temporary)
        original_root = root / 'original-library'
        library = LibraryApp(original_root)
        workspace = library.create_workspace('Native provider source')
        imported = library.add_text(workspace, 'Original source', SOURCE_TEXT)
        original_bytes = library.assets.resolve(imported['asset']).read_bytes()
        store = ProfileStore(library.root / 'api-connections.json')
        first = store.save(ProviderProfile('a-unused', FIRST_NAME, 'libretranslate-local',
            unused['endpoint'], 'controlled-unused-runtime', ('translation',), local=True))
        second = store.save(ProviderProfile('b-selected', SECOND_NAME, 'libretranslate-local',
            selected_server['endpoint'], 'controlled-selected-runtime', ('translation',), local=True))
        checked('Two saved local profiles retain their order', store.profiles() == (first, second))
        service = TranslationService(library.root)
        checked('Opening profiles has no provider side effects', not unused['calls'] and not selected_server['calls'])
        if args.nvda_root is not None:
            capture = nvda_source_helper()
            import prepare_nvda_portable as portable
            manifest = portable.reviewed_tree_manifest(args.nvda_root.resolve(strict=True))
            manifest_identity = portable._manifest_identity(manifest)
            checked('Complete official portable NVDA matches its reviewed bytes',
                    manifest_identity == {key: portable.PORTABLE_PIN[key]
                        for key in ('files', 'total_bytes', 'manifest_sha256')})
            executable_hash = sha256((args.nvda_root / 'nvda.exe').read_bytes()).hexdigest()
            checked('Portable NVDA executable matches the exact pin',
                    executable_hash == portable.PORTABLE_PIN['executable_sha256'])
            _, nvda_profile, nvda_log = nvda_probe_paths(args.report)
            report['nvda_startup_paths'] = {'profile': str(nvda_profile), 'log': str(nvda_log)}
            nvda_profile.parent.mkdir(parents=True, exist_ok=False)
            nvda_process, nvda_events, nvda_identity = capture.start_nvda(
                args.nvda_root.resolve(strict=True), nvda_profile, nvda_log, 'espeak',
                output_device=endpoint['endpoint_id'], ui_language=args.language)
            def stop_nvda():
                from carr_library.audio.capture_process import stop_owned_process
                stop_owned_process(nvda_process)
                report['nvda_process_stopped'] = True
                after = portable._manifest_identity(portable.reviewed_tree_manifest(
                    args.nvda_root.resolve(strict=True)))
                checked('Portable NVDA bytes remain unchanged after the owned run', after == manifest_identity)
            resources.callback(stop_nvda)
            report.update(nvda_identity=nvda_identity, nvda_events=str(nvda_events),
                          nvda_distribution={**manifest_identity, 'version': portable.VERSION,
                                             'executable_sha256': executable_hash})
        frame = attach_frame(library)

        def sequence():
            nonlocal frame, library, service
            yield from wait(lambda: not frame.working and owned_foreground(), 'Native frame is ready')
            wanted = 'Підключення ШІ та API...' if args.language == 'uk' else 'AI and API connections...'
            matches = [item for index in range(frame.menu_bar.GetMenuCount())
                       for item in frame.menu_bar.GetMenu(index).GetMenuItems()
                       if item.GetItemLabelText() == wanted]
            checked('Saved-provider command is unique', len(matches) == 1)
            yield from open_menu(frame, matches[0])
            yield from wait(lambda: modal(label('AI and API connections', api=True)) is not None,
                            'Saved providers dialog opened')
            connections = modal(label('AI and API connections', api=True))
            profiles = control(connections, 'Saved provider accounts', api=True)
            checked('Both saved providers are present', profiles.GetCount() == 2)
            before = mark()
            yield from select_item(profiles, 1, 'Second saved provider')
            yield from speech_since(before, [SECOND_NAME], 'second saved provider')
            before = mark()
            yield from activate(control(connections, 'Run a re&viewed task', api=True), 'Run reviewed task')
            title = label('Translation — selected text derivatives')
            yield from wait(lambda: modal(title) is not None, 'Translation workspace opened')
            dialog = modal(title)
            provider = control(dialog, 'Translation &connection; Google Basic, Advanced or local')
            checked('Translation retains the selected second profile', provider.GetSelection() == 1
                    and provider.GetStringSelection().startswith(SECOND_NAME + ' — '))
            checked('Handoff does not contact either provider', not unused['calls'] and not selected_server['calls'])
            yield from focus(provider, 'Selected translation connection after handoff')
            yield from speech_since(before, [SECOND_NAME], 'translation connection after handoff')
            languages = control(dialog, '&Fetch languages')
            discovery_title = label('Approve supported-language discovery')
            before_consent = yield from activate(languages, 'Fetch languages', consent_title=discovery_title)
            yield from confirm(discovery_title, False,
                               [selected_server['endpoint']], boundary=before_consent)
            checked('Declined discovery sends no request', not unused['calls'] and not selected_server['calls'])
            before_consent = yield from activate(languages, 'Fetch languages again', consent_title=discovery_title)
            yield from confirm(discovery_title, True,
                               [selected_server['endpoint']], boundary=before_consent)
            yield from wait(lambda: not frame.working and len(selected_server['calls']) == 1,
                            'Approved discovery completed')
            source = control(dialog, '&Source language')
            target = control(dialog, 'Target &language')
            source_index = next(i for i, item in enumerate(source.GetItems()) if item.startswith('en — '))
            target_index = next(i for i, item in enumerate(target.GetItems()) if item.startswith('uk — '))
            yield from select_item(source, source_index, 'English source')
            yield from select_item(target, target_index, 'Ukrainian target')
            text = control(dialog, 'Selected te&xt; originals remain unchanged')
            yield from focus(text, 'Exact selected text')
            press(ord('A'), wx.MOD_CONTROL)
            type_ascii(SOURCE_TEXT)
            yield from wait(lambda: text.GetValue() == SOURCE_TEXT, 'Exact text entered through keyboard')
            yield from activate(control(dialog, '&Preview'), 'Preview exact task')
            status = control(dialog, 'Preview, language inventory and charge status')
            yield from wait(lambda: '"provider_name": "' + SECOND_NAME + '"' in status.GetValue(),
                            'Preview identifies the selected provider')
            checked('Preview keeps text local', len(selected_server['calls']) == 1 and not unused['calls'])
            run = control(dialog, 'T&ranslate / resume')
            transfer_title = label('Approve exact text transfer')
            before_consent = yield from activate(run, 'Translate exact task', consent_title=transfer_title)
            yield from confirm(transfer_title, False,
                               [SECOND_NAME, selected_server['endpoint'], second.model, str(len(SOURCE_TEXT))],
                               boundary=before_consent)
            checked('Declined exact task creates no job and sends no text', service.list() == ()
                    and len(selected_server['calls']) == 1 and not unused['calls'])
            before_consent = yield from activate(run, 'Translate exact task again', consent_title=transfer_title)
            yield from confirm(transfer_title, True,
                               [SECOND_NAME, selected_server['endpoint'], second.model, str(len(SOURCE_TEXT))],
                               boundary=before_consent)
            result = control(dialog, 'Accepted translation derivative; not a source quotation')
            yield from wait(lambda: not frame.working and result.GetValue() == DERIVATIVE,
                            'Approved exact response displayed')
            completed, = service.list()
            identity = completed['id']
            job = service.jobs.load(identity)
            checked('Completed job uses the selected profile fingerprint', job['approval']['profile_fingerprint'] == second.fingerprint)
            checked('Exactly one text request follows explicit consent', len(selected_server['calls']) == 2
                    and [row['method'] for row in selected_server['calls']] == ['GET', 'POST']
                    and not unused['calls'] and not selected_server['errors'] and not unused['errors'])
            checked('Original remains unchanged', library.assets.resolve(imported['asset']).read_bytes() == original_bytes)
            yield from read_derivative_audio(result, 'actual accepted derivative', 'accepted-derivative.wav')
            ledger, = service.gateway.ledger.report(identity)
            checked('Local task has one settled zero-cost record', ledger['state'] == 'complete' and ledger['estimate_micros'] == 0)
            report['task'] = {'id': identity, 'profile_fingerprint': second.fingerprint,
                'source_sha256': sha256(SOURCE_TEXT.encode()).hexdigest(),
                'derivative_sha256': sha256(DERIVATIVE.encode()).hexdigest(), 'ledger': ledger}
            before_export = root / 'before-export'
            checked('Completed derivative exports through production service', service.export(identity, before_export)['status'] == 'complete')
            queued = service.submit(second, QUEUED_TEXT, 'en', 'uk', title=QUEUED_TITLE,
                approval=translation_approval(second, QUEUED_TEXT, 'en', 'uk', 0))
            queued_bytes = service.jobs.path(queued).read_bytes()
            complete_bytes = service.jobs.path(identity).read_bytes()
            checked('Queued fixture is durable without a second text request', service.jobs.load(queued)['status'] == 'queued'
                    and len(selected_server['calls']) == 2)
            yield from activate(control(dialog, 'Cl&ose'), 'Close translation workspace')
            yield from wait(lambda: modal(title) is None, 'Translation workspace closed')
            report['original_desktop_retirement'] = yield from retire_desktop(
                wx, gui, frame, frame_lifetimes[id(frame)], native=user32)
            backup = root / 'backup'
            checksum = create_backup(library, backup)
            verify_backup(backup, checksum)
            expected_archive = files_below(backup)
            detached = root / 'detached-original-library'
            original_root.rename(detached)
            restored_root = root / 'restored-library'
            restore_backup(backup, restored_root, checksum)
            checked('Restored library is independent of the original path', not original_root.exists()
                    and restored_root.is_dir() and detached.is_dir())
            checked('Live provider profiles and accounting authority were not transferred',
                    not (restored_root / 'api-connections.json').exists()
                    and not (restored_root / 'api-operations.sqlite').exists())
            library = LibraryApp(restored_root)
            service = TranslationService(restored_root)
            checked('Completed and queued historical job bytes survive restore',
                    service.jobs.path(identity).read_bytes() == complete_bytes
                    and service.jobs.path(queued).read_bytes() == queued_bytes)
            hit, = library.search(workspace, SOURCE_TEXT)
            checked('Local original search remains available without a provider',
                    SOURCE_TEXT in hit.quote and library.assets.resolve(imported['asset']).read_bytes() == original_bytes)
            after_export = root / 'after-export'
            service.export(identity, after_export)
            export_evidence = restored_export_evidence(before_export, after_export)
            checked('Restored payload bytes are exact and provenance declares lost ledger authority',
                    export_evidence['payload_bytes'] == 'IDENTICAL')
            frame = attach_frame(library)
            yield from wait(lambda: not frame.working and owned_foreground(), 'Restored native frame is ready')
            yield from open_menu(frame, frame.keyboard_commands.bindings['translation.text'].item)
            yield from wait(lambda: modal(title) is not None, 'Restored translation workspace opened')
            dialog = modal(title)
            provider = control(dialog, 'Translation &connection; Google Basic, Advanced or local')
            checked('Restored workspace has no silently connected profile', provider.GetCount() == 0
                    and provider.GetSelection() == wx.NOT_FOUND)
            for wanted_title, expected_text in (('Translation', DERIVATIVE), (QUEUED_TITLE, '')):
                yield from activate(control(dialog, 'Saved &jobs'), 'Open historical jobs')
                chooser_title = label('Translation jobs')
                yield from wait(lambda: modal(chooser_title) is not None, 'Historical job chooser opened')
                chooser = modal(chooser_title)
                choices = [child for child in descendants(chooser) if isinstance(child, wx.ListBox)]
                checked('Historical chooser has one native list', len(choices) == 1)
                choices = choices[0]
                index = next(i for i, value in enumerate(choices.GetItems()) if value.startswith(wanted_title + ';'))
                yield from select_item(choices, index, 'Historical ' + wanted_title)
                press(wx.WXK_RETURN)
                yield from wait(lambda: modal(chooser_title) is None, 'Historical job selected')
                result = control(dialog, 'Accepted translation derivative; not a source quotation')
                checked('Historical derivative is displayed exactly: ' + wanted_title, result.GetValue() == expected_text)
                if wanted_title == 'Translation':
                    yield from read_derivative_audio(result, 'restored accepted derivative', 'restored-derivative.wav')
                else:
                    yield from activate(control(dialog, 'T&ranslate / resume'), 'Attempt historical queued resume')
                    status = control(dialog, 'Preview, language inventory and charge status')
                    refusal = label('Choose an explicit Google or local translation profile in AI/API connections.')
                    yield from wait(lambda: not frame.working and status.GetValue() == refusal,
                                    'Restored job refuses an absent current account before resume')
                    checked('Restored queued resume creates no current account or ledger authority',
                            provider.GetCount() == 0 and provider.GetSelection() == wx.NOT_FOUND
                            and not service.profiles.profiles() and not service.gateway.ledger.report(queued))
                    report['restored_queue_refusal'] = {
                        'stage': 'current-profile-admission', 'observed_status': status.GetValue(),
                        'status_hwnd': int(status.GetHandle()), 'current_profiles': 0,
                        'queued_ledger_entries': 0}
            checked('Restored incomplete job did not borrow old consent', len(selected_server['calls']) == 2
                    and not unused['calls'] and service.jobs.path(queued).read_bytes() == queued_bytes)
            checked('Completed output and backup remain unchanged after native reopening',
                    service.jobs.path(identity).read_bytes() == complete_bytes and files_below(backup) == expected_archive)
            report['restore'] = {'status': 'PASS', 'source_detached': True,
                'original_sha256': sha256(original_bytes).hexdigest(), 'export': export_evidence,
                'completed_job_sha256': sha256(complete_bytes).hexdigest(),
                'queued_job_sha256': sha256(queued_bytes).hexdigest(),
                'live_profile_authority_transferred': False, 'queued_resume': 'REFUSED',
                'backup_operation': 'production service API', 'reopen_operation': 'native keyboard',
                'keys': 'local profiles have no keys; no private credential used'}
            yield from activate(control(dialog, 'Cl&ose'), 'Close restored translation')
            yield from wait(lambda: modal(title) is None, 'Restored translation closed')
            report['restored_desktop_retirement'] = yield from retire_desktop(
                wx, gui, frame, frame_lifetimes[id(frame)], native=user32)
            report['http_calls'] = {'unused_profile': unused['calls'], 'selected_profile': selected_server['calls']}
            report['http_errors'] = unused['errors'] + selected_server['errors']
            checked('No fixture HTTP errors', not report['http_errors'])
            if nvda_events is not None:
                rows = capture.read_events(nvda_events)
                checked('NVDA observed actual native application focus', any(row.get('kind') == 'focus'
                    and row.get('process_id') == os.getpid() for row in rows))
                checked('Four independent NVDA-generated text observations completed', len(report['nvda_observations']) == 4)
                checked('Two derivative render phases passed independently',
                        len(report['audio_phases']) == 2 and all(row['status'] == 'PASS' for row in report['audio_phases']))
                report['nvda'] = 'GENERATED_TEXT_AND_ESPEAK_EVENTS_PASS'
                report['audio_synthesis'] = 'ESPEAK_EVENTS_AND_BOUND_WASAPI_RENDER_PASS'
            report['status'] = 'PASS'
            state['done'] = True
            gui.ExitMainLoop()
            yield from ()

        driver = sequence()
        def step():
            if state['failed'] or state['done']:
                return
            try:
                pending = state['pending']
                if pending is not None:
                    predicate, description, deadline = pending
                    if predicate():
                        checks.append(description)
                        state['pending'] = None
                    elif monotonic() >= deadline:
                        raise TimeoutError(description)
                if state['pending'] is None:
                    predicate, description, timeout = next(driver)
                    state['pending'] = predicate, description, monotonic() + timeout
                timers.append(wx.CallLater(80, step))
            except StopIteration:
                if not state['done']:
                    fail('Native sequence ended without its acceptance verdict.')
            except BaseException:
                fail(traceback.format_exc())

        timers.append(wx.CallLater(300, step))
        timers.append(wx.CallLater(args.timeout * 1000, fail, 'Provider native acceptance exceeded its total deadline.'))
        try:
            gui.MainLoop()
        finally:
            if failure_watchdog is not None:
                failure_watchdog.cancel()
            driver.close()
            for timer in timers:
                timer.Stop()
            cleanup_loop = wx.GUIEventLoop()
            activation = wx.EventLoopActivator(cleanup_loop)
            for frame in frames:
                try:
                    retirement = retire_desktop(wx, gui, frame, frame_lifetimes[id(frame)],
                                                native=user32, require_main_loop=False)
                    for predicate, description, timeout in retirement:
                        deadline = monotonic() + timeout
                        while not predicate():
                            if monotonic() >= deadline:
                                raise TimeoutError(description)
                            gui.Yield()
                            gui.ProcessPendingEvents()
                            cleanup_loop.ProcessIdle()
                            wx.MilliSleep(10)
                except BaseException:
                    failures.append('Desktop retirement cleanup: ' + traceback.format_exc())
            del activation
    if report['status'] != 'PASS' or failures:
        report['status'] = 'FAIL'
        raise AssertionError('Native provider route failed; see retained failures.')


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--native', action='store_true')
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--language', choices=('en', 'uk'), default='en')
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=180)
    parser.add_argument('--nvda-root', type=Path, required=True)
    parser.add_argument('--audio-receipt', type=Path, required=True)
    args = parser.parse_args(argv)
    args.report = args.report.resolve()
    if not 30 <= args.timeout <= 600:
        parser.error('--timeout must be between 30 and 600 seconds.')
    report = {'status': 'FAIL', 'language': args.language, 'checks': [], 'failures': [],
              'keyboard_events': [], 'consent_decisions': [], 'nvda_observations': [],
              'nvda': 'NOT_RUN', 'model_inference': 'NOT_RUN', 'language_quality': 'NOT_RUN',
              'audio_synthesis': 'NOT_RUN', 'physical_keyboard': 'NOT_RUN', 'human_listening': 'NOT_RUN',
              'application_build': 'NOT_RUN', 'application_install': 'NOT_RUN',
              'scope': 'native keyboard, selected local provider, exact consent and restored historical derivatives'}
    code = 1
    try:
        if not args.native or sys.platform != 'win32':
            report.update(status='NOT_RUN', reason='Explicit actual Windows source run required.')
            code = 77
        else:
            project = Path(__file__).resolve().parents[2]
            sys.path.insert(0, str(project / 'scripts'))
            from windows_incremental_backup_smoke import source_checkout, source_module_proof, _blob
            context = source_checkout(project / 'src', args.source_commit)
            script = Path(__file__).resolve(strict=True)
            if _blob(script.read_bytes()) != context['inventory'].get(script.relative_to(context['repository']).as_posix()):
                raise AssertionError('The provider probe differs from its committed source.')
            try:
                importlib.metadata.distribution('universal-research-library')
            except importlib.metadata.PackageNotFoundError:
                pass
            else:
                raise AssertionError('The application must remain uninstalled for this source probe.')
            sys.path[:0] = [str(context['source']), str(project)]
            source_module_proof(context, [name for name in sys.modules
                if name == 'carr_library' or name.startswith('carr_library.')])
            report.update(source_commit=context['commit'], source_tree=context['tree'],
                          probe_sha256=sha256(script.read_bytes()).hexdigest(), process_id=os.getpid())
            from windows_nvda_reader_smoke import isolated_product_locations
            with TemporaryDirectory(prefix='res14-provider-settings-') as settings, \
                    isolated_product_locations(Path(settings)):
                report['profile_isolation'] = {key: os.environ[key] for key in ('APPDATA', 'LOCALAPPDATA')}
                run_native(args, report)
            repeated = source_checkout(context['source'], args.source_commit)
            if repeated['tree'] != context['tree']:
                raise AssertionError('Source tree changed during native qualification.')
            report['source_modules'] = source_module_proof(context, [name for name in sys.modules
                if name == 'carr_library' or name.startswith('carr_library.')])
            code = 0
    except BaseException:
        report['status'] = 'FAIL'
        report['failures'].append(traceback.format_exc())
    with args.report.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return code


if __name__ == '__main__':
    raise SystemExit(main())
