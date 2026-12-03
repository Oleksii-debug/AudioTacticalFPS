"""Real NVDA speech/focus acceptance for the real source reader on owned CI.

Run with -I -B on a disposable GitHub-hosted Windows VM after the pinned
prepare_nvda_acceptance.ps1. This never launches on a user's desktop and never
replaces an existing NVDA. Both source and installed modes execute production
LibraryApp, DesktopFrame, ReadingDialog, workers, persistence and key handlers.
Only the separate observer's passive NVDA extension points provide speech data.
Physical listening, manual NVDA use and language quality remain NOT_RUN.
"""
from argparse import ArgumentParser
import ctypes
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import sysconfig
import threading
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import traceback
from uuid import uuid4
import wave


CHECKOUT = Path(__file__).resolve().parents[1]
VERSION = '2026.3.2'
ASSET_URL = ('https://github.com/nvaccess/nvda/releases/download/'
             'release-2026.3.2/nvda_2026.3.2.exe')
ASSET_BYTES = 70215952
ASSET_SHA256 = 'daf2abfe6f94ba4cb842d39f1a65224a6c6954ad1cb965332d554b70169bd13e'
MAX_TRANSCRIPT_BYTES = 8 * 1024 * 1024
TIMEOUT = 120


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def validate_runtime_receipt(receipt):
    require(type(receipt) is dict and type(receipt.get('schema')) is int and receipt.get('schema') == 1,
            'Use a pinned NVDA runtime receipt with schema 1.')
    expected = dict(version=VERSION, download_url=ASSET_URL,
                    download_bytes=ASSET_BYTES, download_sha256=ASSET_SHA256,
                    preparation='official_create_portable_silent', existing_nvda='ABSENT')
    require(all(type(receipt.get(key)) is type(value) and receipt.get(key) == value
                for key, value in expected.items()),
            'NVDA runtime receipt differs from the exact official release pin.')
    require(isinstance(receipt.get('executable'), str) and
            re.fullmatch(r'[0-9a-f]{64}', receipt.get('executable_sha256', '')) is not None,
            'NVDA runtime receipt must identify the extracted executable.')


PCM_CHUNK_BYTES = 1152
PCM_FRAME_BYTES = 4


def validate_pcm_chunk(data):
    """Admit only complete stereo PCM16 frames from one bounded native buffer."""
    require(type(data) is bytes and 0 <= len(data) <= PCM_CHUNK_BYTES
            and len(data) % PCM_FRAME_BYTES == 0,
            'The native PCM buffer is oversized, mutable, or ends within a frame.')
    return len(data) == PCM_CHUNK_BYTES


def select_owned_capture_device(devices):
    """Never select WAVE_MAPPER, a default input, or an ambiguous capture name."""
    matches = [(device_id, name, channels) for device_id, name, channels in devices
               if type(device_id) is int and device_id >= 0 and type(name) is str
               and re.match(r'^CABLE Output(?: \(|$)', name) is not None]
    require(len(matches) == 1 and matches[0][2] >= 2,
            'The exact owned stereo CABLE Output capture device is absent or ambiguous.')
    return matches[0]


def owned_render_endpoint(audio):
    require(type(audio) is dict and audio.get('status') == 'PASS'
            and audio.get('preparation') == 'ordinary_signed_vbcable_pack46_driver'
            and audio.get('download_sha256') ==
                'bc44e8974191a5a2427d6c979e2dab08dbb09925f3f435dfa2f0ba3e45b6eb90'
            and audio.get('signing_policy') == 'UNCHANGED'
            and audio.get('initial_state') == 'ABSENT'
            and audio.get('capture_endpoint_name') == 'CABLE Output',
            'The owned normally signed VB-CABLE prerequisite did not pass.')
    endpoint = audio.get('render_endpoint_id')
    require(type(endpoint) is str and re.fullmatch(
        r'\{0\.0\.0\.00000000\}\.\{[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}',
        endpoint) is not None, 'Use the exact prepared CABLE Input MMDevice identifier.')
    return endpoint


class LoopbackPcmCapture:
    """Actual bounded PCM from the paired owned VB-CABLE capture endpoint.

    WinMM buffers are the packet unit in the stable evidence schema. Only a full
    1152-byte native buffer counts as a packet; no samples are supplied here.
    Nothing opens WAVE_MAPPER, a microphone, or another default recording input.
    """

    def __init__(self, path):
        self.path = path
        self.stop = threading.Event()
        self.thread = None
        self.error = None
        self.packet_count = 0
        self.nonzero_packets = 0
        self.pcm = bytearray()
        self.device_id = self.device_name = None
        self.winmm = self.kernel = None
        self.handle = ctypes.c_void_p()
        self.event = None
        self.buffers = []
        self.headers = []
        self.next_header = 0

    def _check(self, result, operation):
        require(result == 0, operation + ' failed with WinMM result ' + str(result))

    def _record_error(self, error):
        self.error = ((self.error + '; ') if self.error else '') + str(error)[:1024]

    def __enter__(self):
        require(sys.platform == 'win32', 'Real WinMM capture requires Windows.')
        uint = ctypes.c_uint32
        word = ctypes.c_uint16
        pointer = ctypes.c_void_p

        class WaveFormat(ctypes.Structure):
            _pack_ = 1
            _fields_ = [('tag', word), ('channels', word), ('rate', uint),
                        ('byte_rate', uint), ('align', word), ('bits', word), ('extra', word)]

        class WaveHeader(ctypes.Structure):
            _fields_ = [('data', pointer), ('length', uint), ('recorded', uint),
                        ('user', ctypes.c_size_t), ('flags', uint), ('loops', uint),
                        ('next', pointer), ('reserved', ctypes.c_size_t)]

        class WaveCaps(ctypes.Structure):
            _fields_ = [('manufacturer', word), ('product', word), ('version', uint),
                        ('name', word * 32), ('formats', uint), ('channels', word),
                        ('reserved', word)]

        require(ctypes.sizeof(WaveFormat) == 18 and ctypes.sizeof(WaveCaps) == 80
                and ctypes.sizeof(WaveHeader) == (48 if ctypes.sizeof(pointer) == 8 else 32),
                'Unexpected Windows waveform ABI.')
        self.header_type = WaveHeader
        self.winmm = ctypes.WinDLL('winmm.dll', winmode=0x00000800)
        self.kernel = ctypes.WinDLL('kernel32.dll', use_last_error=True, winmode=0x00000800)
        for name, args, result in (
            ('waveInGetNumDevs', [], uint),
            ('waveInGetDevCapsW', [ctypes.c_size_t, ctypes.POINTER(WaveCaps), uint], uint),
            ('waveInOpen', [ctypes.POINTER(pointer), uint, ctypes.POINTER(WaveFormat),
                            ctypes.c_size_t, ctypes.c_size_t, uint], uint),
            ('waveInPrepareHeader', [pointer, ctypes.POINTER(WaveHeader), uint], uint),
            ('waveInAddBuffer', [pointer, ctypes.POINTER(WaveHeader), uint], uint),
            ('waveInUnprepareHeader', [pointer, ctypes.POINTER(WaveHeader), uint], uint),
            ('waveInStart', [pointer], uint), ('waveInReset', [pointer], uint),
            ('waveInClose', [pointer], uint),
        ):
            function = getattr(self.winmm, name)
            function.argtypes, function.restype = args, result
        self.kernel.CreateEventW.argtypes = [pointer, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p]
        self.kernel.CreateEventW.restype = pointer
        self.kernel.WaitForSingleObject.argtypes = [pointer, uint]
        self.kernel.WaitForSingleObject.restype = uint
        self.kernel.CloseHandle.argtypes = [pointer]
        self.kernel.CloseHandle.restype = ctypes.c_int
        try:
            count = self.winmm.waveInGetNumDevs()
            require(count <= 64, 'Unexpected unbounded native recording device list.')
            devices = []
            for index in range(count):
                caps = WaveCaps()
                self._check(self.winmm.waveInGetDevCapsW(index, ctypes.byref(caps),
                                                        ctypes.sizeof(caps)), 'waveInGetDevCapsW')
                name = bytes(caps.name).decode('utf-16-le').split('\0', 1)[0]
                devices.append((index, name, caps.channels))
            self.device_id, self.device_name, _ = select_owned_capture_device(devices)
            self.event = self.kernel.CreateEventW(None, False, False, None)
            require(self.event, 'Could not create the owned capture completion event.')
            fmt = WaveFormat(1, 2, 44100, 44100 * PCM_FRAME_BYTES, PCM_FRAME_BYTES, 16, 0)
            self._check(self.winmm.waveInOpen(ctypes.byref(self.handle), self.device_id,
                                             ctypes.byref(fmt), self.event, 0, 0x00050000),
                        'waveInOpen exact CABLE Output')
            for _ in range(16):
                buffer = ctypes.create_string_buffer(PCM_CHUNK_BYTES)
                header = WaveHeader()
                header.data = ctypes.addressof(buffer)
                header.length = PCM_CHUNK_BYTES
                self.buffers.append(buffer)
                self.headers.append(header)
                self._check(self.winmm.waveInPrepareHeader(self.handle, ctypes.byref(header),
                                                           ctypes.sizeof(header)), 'waveInPrepareHeader')
                self._check(self.winmm.waveInAddBuffer(self.handle, ctypes.byref(header),
                                                      ctypes.sizeof(header)), 'waveInAddBuffer')
            self._check(self.winmm.waveInStart(self.handle), 'waveInStart')
            self.thread = threading.Thread(target=self._receive, name='owned-cable-pcm', daemon=True)
            self.thread.start()
        except BaseException as exc:
            self._record_error(exc)
            self._close()
            raise
        return self

    def _drain(self, requeue):
        for _ in range(len(self.headers)):
            header = self.headers[self.next_header]
            if not header.flags & 0x1:  # WHDR_DONE, set only by the actual device.
                break
            self.next_header = (self.next_header + 1) % len(self.headers)
            require(0 <= header.recorded <= PCM_CHUNK_BYTES, 'Native audio length exceeds its buffer.')
            data = ctypes.string_at(header.data, header.recorded)
            full = validate_pcm_chunk(data)
            nonzero = any(data)
            if full:
                self.packet_count += 1
                self.nonzero_packets += int(nonzero)
                require(self.packet_count <= 100000, 'The bounded real PCM capture is full.')
            if (self.pcm or nonzero) and len(self.pcm) + len(data) <= 2 * 1024 * 1024:
                self.pcm.extend(data)
            # Prevent a completed buffer from being counted twice during reset.
            header.recorded = 0
            if requeue and not self.stop.is_set():
                self._check(self.winmm.waveInAddBuffer(self.handle, ctypes.byref(header),
                                                      ctypes.sizeof(header)), 'waveInAddBuffer recycle')

    def _receive(self):
        try:
            while not self.stop.is_set():
                result = self.kernel.WaitForSingleObject(self.event, 100)
                require(result in (0, 258), 'The native capture completion wait failed.')
                self._drain(True)
        except BaseException as exc:
            self._record_error(exc)

    def _close(self):
        self.stop.set()
        if self.thread is not None:
            self.thread.join(timeout=2)
            if self.thread.is_alive():
                self._record_error('The owned PCM capture thread did not stop.')
                return  # Retain native buffers until this failing probe process exits.
        if self.handle.value:
            try:
                self._check(self.winmm.waveInReset(self.handle), 'waveInReset')
                self._drain(False)
            except BaseException as exc:
                self._record_error(exc)
            for header in self.headers:
                if header.flags & 0x2:  # WHDR_PREPARED
                    try:
                        self._check(self.winmm.waveInUnprepareHeader(self.handle, ctypes.byref(header),
                                                                    ctypes.sizeof(header)),
                                    'waveInUnprepareHeader')
                    except BaseException as exc:
                        self._record_error(exc)
            try:
                self._check(self.winmm.waveInClose(self.handle), 'waveInClose')
            except BaseException as exc:
                self._record_error(exc)
            self.handle = ctypes.c_void_p()
        if self.event:
            if not self.kernel.CloseHandle(self.event):
                self._record_error('Could not close the owned capture event.')
            self.event = None

    def __exit__(self, *_):
        self._close()
        if self.pcm:
            with wave.open(str(self.path), 'wb') as output:
                output.setnchannels(2)
                output.setsampwidth(2)
                output.setframerate(44100)
                output.writeframes(self.pcm)

    def evidence(self):
        return dict(endpoint=self.device_name, capture_device_id=self.device_id,
                    capture_backend='WinMM paired VB-CABLE capture',
                    packet_definition='one completed 1152-byte native stereo PCM16 buffer',
                    packet_count=self.packet_count, nonzero_packets=self.nonzero_packets,
                    captured_bytes=len(self.pcm),
                    formats=[dict(rate=44100, bits=16, channels=2, packets=self.packet_count)],
                    wav_sha256=sha256(self.path.read_bytes()).hexdigest() if self.path.exists() else None,
                    capture_error=self.error, physical_hearing='NOT_RUN')


def read_events(path, *, complete=False):
    if not path.exists():
        return []
    require(path.stat().st_size <= MAX_TRANSCRIPT_BYTES, 'NVDA transcript exceeds its bound.')
    raw = path.read_bytes()
    require(len(raw) <= MAX_TRANSCRIPT_BYTES, 'NVDA transcript exceeds its bound.')
    if raw and not raw.endswith(b'\n'):
        require(not complete, 'NVDA transcript ends with an incomplete record.')
        raw = raw.rsplit(b'\n', 1)[0] + b'\n' if b'\n' in raw else b''
    rows = [json.loads(line) for line in raw.splitlines()]
    require(len(rows) <= 10000 and all(type(row) is dict and
            row.get('sequence') == index for index, row in enumerate(rows, start=1)),
            'NVDA transcript has missing, duplicated or unordered records.')
    return rows


def spoken(rows, after, target_pid, *, text, name=None):
    """Only a fresh real queued-speech record for the owned process can qualify."""
    for row in rows:
        focus = row.get('focus', {})
        parts = row.get('text')
        if (row.get('kind') != 'speech' or row.get('sequence', 0) <= after
                or row.get('target_pid') != target_pid or focus.get('process_id') != target_pid
                or type(parts) is not list or any(type(part) is not str for part in parts)
                or (name is not None and focus.get('name') != name)):
            continue
        if text in ' '.join(' '.join(parts).split()):
            return row
    return None


def native_text_matches(actual, expected):
    # wx and the native edit TextInfo provider use different Windows line-end
    # representations. Every other source character remains an exact match.
    return type(actual) is str and actual.replace('\r\n', '\n') == expected.replace('\r\n', '\n')


def validate_ready(row, *, pid, target_pid, profile, observer):
    require(row.get('kind') == 'ready' and row.get('nvda_pid') == pid
            and row.get('target_pid') == target_pid and row.get('version') == VERSION
            and row.get('synthesizer') == 'espeak',
            'The actual owned pinned NVDA with its genuine eSpeak driver did not become ready: '
            + json.dumps({key: row.get(key) for key in ('kind', 'nvda_pid', 'target_pid',
                                                       'version', 'synthesizer')}, sort_keys=True))
    require(Path(row.get('config_path', '')).resolve() == profile.resolve()
            and Path(row.get('observer_path', '')).resolve() == observer.resolve(),
            'NVDA did not use this run\'s isolated configuration and passive observer.')


def native_functions():
    from ctypes import wintypes
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user.FindWindowW.restype = wintypes.HWND
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user.PostMessageW.restype = wintypes.BOOL
    user.IsWindow.argtypes = [wintypes.HWND]
    user.IsWindow.restype = wintypes.BOOL
    return user


def window_pid(native, hwnd):
    from ctypes import wintypes
    pid = wintypes.DWORD()
    native.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def require_no_nvda(native):
    require(not native.FindWindowW('wxWindowClassNR', 'NVDA'),
            'An NVDA instance already owns this desktop. No copy will be replaced.')
    # Also detect a starting copy that has not created its native window yet.
    # pwsh 7 can export its incompatible module path to a WinPS 5.1 child.
    # Bind only this child's system modules and fail closed if the query fails.
    powershell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    command = ("$ErrorActionPreference = 'Stop'; "
               "$env:PSModulePath = [IO.Path]::Combine($PSHOME, 'Modules'); "
               "@(Get-CimInstance Win32_Process -Filter \"Name = 'nvda.exe' OR "
               "Name = 'nvda_noUIAccess.exe' OR Name = 'nvda_slave.exe'\").Count")
    result = subprocess.run([str(powershell), '-NoProfile', '-NonInteractive', '-Command', command],
                            capture_output=True, text=True, timeout=15, check=True)
    require(result.stdout.strip() == '0',
            'An NVDA process already exists. No instance or configuration will be replaced.')


def isolated_profile(private, events, render_endpoint):
    profile = private / 'nvda-profile'
    plugin = profile / 'scratchpad/globalPlugins/resonanceAcceptanceObserver.py'
    plugin.parent.mkdir(parents=True)
    shutil.copyfile(CHECKOUT / 'scripts/nvda_acceptance_observer.py', plugin)
    (profile / 'nvda.ini').write_text(f'''[general]
language = en
showWelcomeDialogAtStartup = False
saveConfigurationOnExit = False
askToExit = False
[update]
askedAllowUsageStats = True
autoCheck = False
startupNotification = False
allowUsageStats = False
[audio]
outputDevice = {render_endpoint}
audioAwakeTime = 0
[speech]
synth = espeak
[[espeak]]
rate = 100
[development]
enableScratchpadDir = True
[virtualBuffers]
autoSayAllOnPageLoad = False
''', encoding='utf-8')
    environment = dict(os.environ, RESONANCE_NVDA_TARGET_PID=str(os.getpid()),
                       RESONANCE_NVDA_EVENTS=str(events))
    return profile, plugin, environment


def module_origins(mode):
    expected = (CHECKOUT / 'src/carr_library' if mode == 'source' else
                Path(sysconfig.get_paths()['purelib']) / 'carr_library').resolve()
    hashes = {}
    for name, module in tuple(sys.modules.items()):
        if name != 'carr_library' and not name.startswith('carr_library.'):
            continue
        relative = Path(*name.split('.')[1:])
        filename = getattr(module, '__file__', None)
        if filename is None:
            require(list(map(lambda p: Path(p).resolve(), module.__path__)) == [expected / relative],
                    'Namespace package belongs to another installation: ' + name)
            continue
        relative = relative / '__init__.py' if hasattr(module, '__path__') else relative.with_suffix('.py')
        origin = Path(filename).resolve(strict=True)
        require(origin == expected / relative, 'Unexpected product module origin: ' + name)
        digest = sha256(origin.read_bytes()).hexdigest()
        require(digest == sha256((CHECKOUT / 'src/carr_library' / relative).read_bytes()).hexdigest(),
                'Executed product bytes differ from the selected source: ' + name)
        hashes[name] = digest
    for name in ('carr_library.application', 'carr_library.ui.desktop_app',
                 'carr_library.ui.reading_desk', 'carr_library.ui.reading_shortcuts',
                 'carr_library.reader.reading_desk', 'carr_library.reader.reading_state'):
        require(name in hashes, 'Required production module was not executed: ' + name)
    return hashes


def exercise_reader(private, events, nvda, native, report):
    import wx
    from carr_library.application import LibraryApp
    from carr_library.reader.reading_desk import ReadingDesk
    from carr_library.reader.reading_state import ReadingState
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.reading_desk import ReadingActions, ReadingDialog

    require(wx.Platform == '__WXMSW__', 'A real Windows wx build is required.')
    gui = wx.App(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    simulator = wx.UIActionSimulator()
    deadline = monotonic() + TIMEOUT
    failures, observations = [], []
    frame = reader = None
    own_pid = os.getpid()

    def healthy():
        require(nvda.poll() is None, 'The owned NVDA process stopped during the reader workflow.')
        require(monotonic() < deadline, 'Native NVDA reader acceptance exceeded its deadline.')

    def pump(predicate, seconds=10):
        end = min(deadline, monotonic() + seconds)
        while monotonic() < end:
            gui.Yield()
            healthy()
            if predicate():
                return True
            wx.MilliSleep(20)
        return False

    def checkpoint(label, after, text, name=None):
        found = None
        def locate():
            nonlocal found
            found = spoken(read_events(events), after, own_pid, text=text, name=name)
            return found is not None
        require(pump(locate), 'NVDA did not queue the actual ' + label + ': ' + text)
        observations.append(dict(check=label, sequence=found['sequence'],
                                 focus=found['focus'], text=found['text']))
        report['checks'].append(label)

    def mark():
        rows = read_events(events)
        return rows[-1]['sequence'] if rows else 0

    def press(key, modifiers=wx.MOD_NONE):
        focus = wx.Window.FindFocus()
        owner = wx.GetTopLevelParent(focus) if focus is not None else None
        require(owner is not None and native.GetForegroundWindow() == owner.GetHandle()
                and window_pid(native, owner.GetHandle()) == own_pid,
                'The owned product window must hold foreground focus before any simulated key.')
        require(simulator.Char(key, modifiers), 'Windows refused the native keyboard event.')

    def at_page(ordinal):
        return not reader.busy and reader.controller.current is not None and \
            reader.controller.current.ordinal == ordinal

    nonce = uuid4().hex
    first = 'First exact source ' + nonce
    second = 'Second exact source ' + nonce
    source = first + '. Україна.\f' + second + '. Slovenská citácia.'
    library = LibraryApp(private / 'library')
    workspace = library.create_workspace('Synthetic NVDA acceptance library')
    book = library.add_text(workspace, 'Synthetic screen reader source', source)
    source_path = library.assets.resolve(book['asset'])
    source_digest = sha256(source_path.read_bytes()).hexdigest()
    reading_state = ReadingState(library.root)
    try:
        before_main = mark()
        frame = DesktopFrame(library, ui_language='uk')
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        frame.choice.SetFocus()
        require(pump(lambda: frame.active is not None and frame.active[0] == workspace
                     and not frame.working), 'The actual desktop did not open its synthetic library.')
        checkpoint('Ukrainian main window announced by real NVDA', before_main, 'Резонанс')
        actions = ReadingActions(frame)
        scope = actions._scope()
        reader = ReadingDialog(frame, ReadingDesk(library, workspace, book['edition']),
                               reading_state, lambda: actions._guard(scope))
        before_reader = mark()

        def scenario():
            try:
                require(pump(lambda: at_page(1) and wx.Window.FindFocus() == reader.text),
                        'The real reader did not present its first exact source.')
                require(reader.dialog.IsModal() and not reader.text.IsEditable()
                        and reader.text.GetValue() == source.split('\f')[0],
                        'Reader must expose the actual immutable source in its real modal.')
                checkpoint('first source text announced', before_reader, first,
                           'Full source page or text segment')
                source_focus = [row for row in read_events(events) if row.get('kind') == 'focus'
                                and row.get('focus', {}).get('name') == 'Full source page or text segment'
                                and row.get('focus', {}).get('process_id') == own_pid]
                require(source_focus, 'NVDA did not receive a real source-control focus event.')
                report['checks'].append('real NVDA source-control focus provider')

                before = mark()
                press(wx.WXK_PAGEDOWN, wx.MOD_CONTROL)
                require(pump(lambda: at_page(2)), 'Actual Ctrl+PageDown did not navigate the source.')
                checkpoint('next exact source announced after native shortcut', before, second,
                           'Full source page or text segment')

                before = mark()
                press(ord('L'), wx.MOD_CONTROL | wx.MOD_SHIFT)
                require(pump(lambda: not reader.busy and wx.Window.FindFocus() == reader.location),
                        'Actual Where am I shortcut did not focus the source location.')
                checkpoint('source location name announced after native shortcut', before,
                           'Current source location and verification status',
                           'Current source location and verification status')
                location = reader.location.GetValue()
                require(any(row.get('kind') == 'focus' and row.get('sequence', 0) > before
                            and native_text_matches(row.get('focus', {}).get('text_info'), location)
                            for row in read_events(events)),
                        'NVDA location provider did not expose the real current source location.')
                report['checks'].append('exact current location exposed by NVDA provider')

                before = mark()
                press(wx.WXK_PAGEUP, wx.MOD_CONTROL)
                require(pump(lambda: at_page(1)), 'Actual Ctrl+PageUp did not restore the first source.')
                checkpoint('previous exact source announced after native shortcut', before, first,
                           'Full source page or text segment')

                before = mark()
                press(wx.WXK_TAB)
                checkpoint('Tab reaches an announced native navigation button', before,
                           'Previous source location', 'Previous source location')
                require(wx.Window.FindFocus() == reader.command_buttons['reader.previous'][0],
                        'Actual Tab did not focus the expected production navigation button.')
                before = mark()
                press(wx.WXK_TAB, wx.MOD_SHIFT)
                require(pump(lambda: wx.Window.FindFocus() == reader.text),
                        'Actual Shift+Tab did not return to exact source text.')
                checkpoint('Shift Tab returns to announced exact source', before, first,
                           'Full source page or text segment')
                press(wx.WXK_ESCAPE)
                report['checks'].append('actual Escape closes the production reader')
            except BaseException:
                failures.append(traceback.format_exc())
                reader.close()

        wx.CallLater(200, scenario)
        reader.show()
        require(not failures, '\n'.join(failures))
        require(reader.closed and frame.IsEnabled(), 'Reader Close did not release its native modal owner.')
        require(sha256(source_path.read_bytes()).hexdigest() == source_digest,
                'Keyboard reading changed authenticated source bytes.')
        require(reading_state.resume(workspace, book['edition']).index == 1,
                'Actual reader did not persist the last accepted source position.')
        report['checks'].extend(['original source bytes unchanged', 'actual page resume persisted'])
        report.update(observed_speech=observations, source_sha256=source_digest,
                      source_nonce=nonce, product_module_sha256=module_origins(report['mode']))
    finally:
        if reader is not None and not reader.closed:
            reader.close()
        if frame is not None:
            hwnd = frame.GetHandle()
            frame.Close()
            require(pump(lambda: not native.IsWindow(hwnd)), 'Actual desktop Close did not destroy its owned window.')
        del activation


def run(args, report):
    require(sys.platform == 'win32' and os.environ.get('GITHUB_ACTIONS') == 'true'
            and os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted'
            and os.environ.get('RUNNER_OS') == 'Windows',
            'Actual NVDA acceptance is restricted to disposable GitHub-hosted Windows runners.')
    require(sys.flags.isolated and sys.dont_write_bytecode, 'Run acceptance with Python -I -B.')
    require(re.fullmatch(r'[0-9a-f]{40}', args.source_commit) is not None, 'Use an exact source commit.')
    actual = subprocess.check_output(['git', '--no-replace-objects', 'rev-parse', 'HEAD'],
                                     cwd=CHECKOUT, text=True, timeout=10).strip()
    require(actual == args.source_commit, 'The checkout differs from the admitted source commit.')
    receipt = json.loads(args.nvda_receipt.read_text(encoding='utf-8-sig'))
    validate_runtime_receipt(receipt)
    render_endpoint = owned_render_endpoint(receipt.get('audio_endpoint'))
    require(receipt.get('run_id') == os.environ.get('GITHUB_RUN_ID')
            and receipt.get('run_attempt') == os.environ.get('GITHUB_RUN_ATTEMPT'),
            'Prepare the official runtime in this exact disposable CI run and attempt.')
    executable = Path(receipt['executable']).resolve(strict=True)
    runner_temp = Path(os.environ['RUNNER_TEMP']).resolve(strict=True)
    require(executable.is_relative_to(runner_temp) and executable.name.lower() == 'nvda.exe'
            and sha256(executable.read_bytes()).hexdigest() == receipt['executable_sha256'],
            'The owned extracted NVDA executable changed or is outside RUNNER_TEMP.')
    if args.mode == 'source':
        sys.path.insert(0, str(CHECKOUT / 'src'))
    native = native_functions()
    require_no_nvda(native)
    report['nvda_runtime'] = receipt
    report['product_version'] = importlib.metadata.version('universal-research-library')
    with TemporaryDirectory(prefix='resonance-nvda-reader-', dir=runner_temp) as temporary:
        private = Path(temporary)
        events = private / 'nvda-events.ndjson'
        profile, observer, environment = isolated_profile(private, events, render_endpoint)
        profile_digest = sha256((profile / 'nvda.ini').read_bytes()).hexdigest()
        # All product preferences/cache locations also belong to this CI run.
        old_locations = {key: os.environ.get(key) for key in ('APPDATA', 'LOCALAPPDATA')}
        for key in old_locations:
            path = private / key.lower()
            path.mkdir()
            os.environ[key] = str(path)
            environment[key] = str(path)
        nvda = None
        try:
            require_no_nvda(native)
            nvda = subprocess.Popen([str(executable), '--minimal', '--no-sr-flag',
                '--config-path', str(profile), '--log-file', str(args.report.parent / 'nvda.log'),
                '--log-level', '20', '--lang', 'en'], env=environment,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            deadline = monotonic() + 40
            ready = None
            while monotonic() < deadline and nvda.poll() is None:
                ready = next((row for row in read_events(events) if row.get('kind') == 'ready'), None)
                if ready is not None:
                    break
                sleep(.05)
            require(ready is not None, 'The actual isolated NVDA did not report startup; inspect nvda.log.')
            report['nvda_startup'] = ready
            validate_ready(ready, pid=nvda.pid, target_pid=os.getpid(), profile=profile, observer=observer)
            report.update(nvda_pid=nvda.pid, product_pid=os.getpid(),
                          nvda_profile_sha256=profile_digest,
                          observer_sha256=sha256(observer.read_bytes()).hexdigest())
            report['checks'].append('owned official NVDA and actual eSpeak driver started in fresh profile')
            capture = LoopbackPcmCapture(args.report.parent / 'synthetic-reader-output.wav')
            try:
                with capture:
                    exercise_reader(private, events, nvda, native, report)
            finally:
                report['loopback_render_audio'] = capture.evidence()
            require(capture.error is None and capture.packet_count >= 10
                    and capture.nonzero_packets >= 10 and capture.path.is_file(),
                    'The actual product/NVDA workflow did not produce bounded non-silent loopback PCM.')
            report['checks'].append('real non-silent loopback render PCM recorded during product reading')
        finally:
            try:
                if nvda is not None and nvda.poll() is None:
                    hwnd = native.FindWindowW('wxWindowClassNR', 'NVDA')
                    require(hwnd and window_pid(native, hwnd) == nvda.pid,
                            'Refusing to send quit to an NVDA window not owned by this probe.')
                    require(native.PostMessageW(hwnd, 0x0012, 0, 0), 'Could not close the owned NVDA window.')
                    nvda.wait(timeout=15)
                    require(nvda.returncode == 0, 'Owned NVDA did not shut down successfully.')
                    report['checks'].append('only the owned NVDA process shut down normally')
            finally:
                if nvda is not None and nvda.poll() is None:
                    nvda.terminate()
                    nvda.wait(timeout=10)
                if events.exists():
                    shutil.copyfile(events, args.report.parent / 'nvda-events.ndjson')
                for key, value in old_locations.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value
        transcript = read_events(events, complete=True)
        require(transcript and transcript[-1].get('kind') == 'stopped',
                'The passive NVDA observer did not close its actual transcript.')
        report.update(status='PASS', automated_nvda='EXECUTED',
                      transcript_sha256=sha256(events.read_bytes()).hexdigest(),
                      transcript_records=len(transcript))


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--nvda-receipt', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--mode', choices=('source', 'installed'), required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args(argv)
    args.report = args.report.resolve()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    report = dict(status='FAIL', source_commit=args.source_commit, mode=args.mode, checks=[],
                  automated_nvda='NOT_RUN', manual_nvda='NOT_RUN', physical_keyboard='NOT_RUN',
                  physical_hearing='NOT_RUN', language_quality='NOT_RUN')
    try:
        run(args, report)
    except Exception:
        report['error'] = traceback.format_exc()
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
