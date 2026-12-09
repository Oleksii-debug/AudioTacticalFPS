"""Independent Windows Thorium acceptance with original packaged reader bytes.

Uses native UI Automation and owned-window keyboard injection, an isolated
upstream-supported user-data directory, official portable NVDA, and the existing
owned signed virtual endpoint/WASAPI helpers. Never enables a remote/debug
interface, patches an ASAR, installs Resonance, or calls injected renderer code.
Synthetic retained 440-Hz publications establish measured line/SMIL navigation,
not speech quality, word alignment, physical hearing or tactile-device use.
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
import ctypes
from hashlib import sha256
import importlib.metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from time import monotonic, perf_counter_ns, sleep
import traceback
import zipfile


ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = '137e8901196bc47173580856105fe78b40473570'
FIRST = 'Exact <source> & preserved words.'
SECOND = 'Другий рядок «цитати».'
THIRD = 'The final line.'
CONTROL = '440 Hz control tone'
CAPTION = 'Captions / clean view'
BUTTON = 50000
CHECKBOX = 50002
MAX_NODES = 3000


def require(value, message):
    if not value:
        raise AssertionError(message)


def digest(path):
    with Path(path).open('rb') as stream:
        import hashlib
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def load_helper(name, path=None):
    path = (ROOT / 'scripts' / (name + '.py')) if path is None else Path(path)
    spec = importlib.util.spec_from_file_location('_thorium_' + name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    require(Path(module.__file__).resolve() == path.resolve(), 'A native helper escaped its admitted source path.')
    return module


def publication_title(path):
    from defusedxml.ElementTree import fromstring
    with zipfile.ZipFile(path) as book:
        if path.suffix == '.epub':
            names = [name for name in book.namelist() if name.endswith('.opf')]
            require(len(names) == 1, 'The fixture must have exactly one EPUB package.')
            root = fromstring(book.read(names[0]))
            titles = [node.text for node in root.iter() if node.tag == '{http://purl.org/dc/elements/1.1/}title']
        else:
            root = fromstring(book.read('ncc.html'))
            titles = [node.get('content') for node in root.iter()
                      if node.tag.split('}')[-1] == 'meta' and node.get('name', '').lower() == 'dc:title']
    require(len(titles) == 1 and titles[0] and titles[0].strip(), 'The fixture has no unique literal title.')
    return titles[0].strip()


def clean_environment(private):
    environment = {key: value for key, value in os.environ.items()
                   if not key.startswith('ELECTRON_') and key not in ('NODE_OPTIONS', 'NODE_EXTRA_CA_CERTS')}
    for key in ('APPDATA', 'LOCALAPPDATA', 'TEMP', 'TMP'):
        directory = private / key.lower()
        directory.mkdir()
        environment[key] = str(directory)
    return environment


def reader_arguments(executable, profile, *, publication=None, title=None):
    require((publication is None) != (title is None), 'Choose one native reader launch route.')
    result = [str(executable), '--user-data-dir=' + str(profile)]
    result += [str(publication)] if publication is not None else ['read', title]
    # The original packaged upstream explicitly rejects these switches.
    prohibited = ('--debug', '--remote', '--inspect', '--enable', '--disable',
                  '--force', '--require', '--import', '--no-sandbox')
    require(not any(any(part in arg for part in prohibited) for arg in result[1:]),
            'The reader arguments contain a forbidden upstream bypass switch.')
    return result


def pcm_windows(path, capture):
    """Read actual native WAV packets, retaining their QPC time axis."""
    raw = Path(path).read_bytes()
    require(len(raw) <= 64 * 1024 ** 2 and raw[:4] == b'RIFF' and raw[8:12] == b'WAVE',
            'The capture is not a bounded ordinary RIFF/WAVE recording.')
    require(len(raw) == capture['wav_bytes'] and sha256(raw).hexdigest() == capture['wav_sha256'],
            'The native capture changed after close.')
    chunks = {}
    offset = 12
    while offset + 8 <= len(raw):
        kind, size = struct.unpack_from('<4sI', raw, offset)
        offset += 8
        require(offset + size <= len(raw) and kind not in chunks, 'The native WAV chunks are incomplete or duplicate.')
        chunks[kind] = raw[offset:offset + size]
        offset += size + (size & 1)
    fmt = capture['format']
    require(chunks[b'fmt '] == bytes.fromhex(fmt['waveformat_hex']), 'The WAV format differs from the native descriptor.')
    audio = chunks[b'data']
    rate, channels, align = fmt['sample_rate'], fmt['channels'], fmt['block_align']
    bits, kind = fmt['container_bits'], fmt['kind']
    require(len(audio) == capture['audio_bytes'] == capture['frames'] * align, 'The native frame count does not bind the WAV.')
    require(sha256(audio).hexdigest() == capture['audio_sha256'], 'The retained audio payload digest differs.')
    require(capture['timestamp_errors'] == 0, 'Timestamp-error packets cannot establish a text/audio time axis.')
    packets = capture['packets']
    require(packets and all(row['qpc_100ns'] > 0 for row in packets), 'Native QPC packet timestamps are required.')
    starts, count = [], 0
    for row in packets:
        require(type(row['frames']) is int and row['frames'] > 0, 'A packet needs a positive exact native frame extent.')
        starts.append(count)
        payload = audio[count * align:(count + row['frames']) * align]
        require(len(payload) == row['frames'] * align and sha256(payload).hexdigest() == row['payload_sha256'],
                'The retained packet extent or payload digest differs from its WAV segment.')
        count += row['frames']
    require(count == capture['frames'], 'The native packet inventory does not cover the recorded frames.')
    window = rate // 20
    require(window * 20 == rate, 'The negotiated sample rate cannot form exact 50-ms analysis windows.')
    hann = [.5 - .5 * math.cos(2 * math.pi * index / (window - 1)) for index in range(window)]
    coefficients = [2 * math.cos(2 * math.pi * index / window) for index in range(20, 25)]
    output = []
    for frame in range(0, count - window + 1, window):
        chunk = audio[frame * align:(frame + window) * align]
        if kind == 'float':
            values = [item[0] for item in struct.iter_unpack('<f' if bits == 32 else '<d', chunk)]
        elif bits == 8:
            values = [(item - 128) / 128 for item in chunk]
        elif bits == 24:
            values = [int.from_bytes(chunk[index:index + 3], 'little', signed=True) / (1 << 23)
                      for index in range(0, len(chunk), 3)]
        else:
            values = [item[0] / (1 << (bits - 1)) for item in
                      struct.iter_unpack('<h' if bits == 16 else '<i', chunk)]
        require(all(math.isfinite(value) for value in values), 'A captured sample is not finite.')
        mono = [sum(values[index:index + channels]) / channels for index in range(0, len(values), channels)]
        rms = math.sqrt(sum(value * value for value in mono) / window)
        tapered = [value * weight for value, weight in zip(mono, hann, strict=True)]
        energy = window * sum(value * value for value in tapered) / 2
        band = 0.0
        for coefficient in coefficients:
            first = second = 0.0
            for value in tapered:
                current = value + coefficient * first - second
                second, first = first, current
            band += max(0.0, first * first + second * second - coefficient * first * second)
        fraction = min(1.0, band / max(energy, 1e-30))
        center = frame + window // 2
        packet_index = bisect_right(starts, center) - 1
        packet = packets[packet_index]
        qpc = packet['qpc_100ns'] + round((center - starts[packet_index]) * 10000000 / rate)
        output.append(dict(qpc_100ns=qpc, rms=rms, band_400_480_fraction=fraction,
                           authored_tone=rms >= .0015 and fraction >= .7))
    return output


def evaluate_phase(windows, start_ns, end_ns, *, tone):
    require(type(start_ns) is int and type(end_ns) is int and end_ns > start_ns,
            'A phase requires an ordered observed native time interval.')
    begin, end = start_ns // 100, end_ns // 100
    selected = [row for row in windows if begin <= row['qpc_100ns'] <= end]
    require(len(selected) >= 20, 'The phase has fewer than one second of actual packet-backed PCM.')
    gaps = [b['qpc_100ns'] - a['qpc_100ns'] for a, b in zip(selected, selected[1:])]
    require(all(0 < gap <= 1500000 for gap in gaps), 'The phase has a capture gap; absence of packets is not silence.')
    require(selected[-1]['qpc_100ns'] - selected[0]['qpc_100ns'] >= 9000000,
            'The observed PCM time span is too short.')
    hits = sum(row['authored_tone'] for row in selected)
    fraction = hits / len(selected)
    require(fraction >= .7 if tone else fraction <= .05,
            'Authored 440-Hz evidence did not match the observed play/pause phase.')
    return dict(status='PASS', start_perf_counter_ns=start_ns, end_perf_counter_ns=end_ns,
                windows=len(selected), authored_tone_windows=hits, authored_tone_fraction=fraction,
                expectation='AUTHORED_TONE' if tone else 'NO_AUTHORED_TONE')


class NativeDesktop:
    """Observe only one owned Thorium window, then inject ordinary native keys."""
    def __init__(self, process, record, output):
        import comtypes
        import comtypes.client
        from comtypes import GUID
        from ctypes import wintypes
        self.process, self.record, self.output, self.hwnd = process, record, output, None
        self.library = comtypes.client.GetModule('UIAutomationCore.dll')
        self.automation = comtypes.client.CreateObject(GUID('{ff48dba4-60ef-4201-aa87-54103eef594e}'),
                                                       interface=self.library.IUIAutomation)
        self.user = ctypes.WinDLL('user32', use_last_error=True)
        self.user.GetForegroundWindow.restype = wintypes.HWND
        self.user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user.GetWindowTextW.restype = ctypes.c_int
        self.user.IsWindowVisible.argtypes = [wintypes.HWND]
        self.user.IsWindowVisible.restype = wintypes.BOOL
        self.user.SetForegroundWindow.argtypes = [wintypes.HWND]
        self.user.SetForegroundWindow.restype = wintypes.BOOL
        self.user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        self.user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        self.user.PostMessageW.restype = wintypes.BOOL
        self.callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        self.user.EnumWindows.argtypes = [self.callback, wintypes.LPARAM]
        self.user.EnumWindows.restype = wintypes.BOOL
        self.last = []

    def pid(self, hwnd):
        from ctypes import wintypes
        result = wintypes.DWORD()
        self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(result))
        return result.value

    def windows(self):
        members = set(self.process._process_ids())
        rows = []
        @self.callback
        def visitor(hwnd, extra):
            if self.pid(hwnd) in members and self.user.IsWindowVisible(hwnd):
                title = ctypes.create_unicode_buffer(2048)
                self.user.GetWindowTextW(hwnd, title, len(title))
                rows.append(dict(hwnd=int(hwnd), pid=self.pid(hwnd), title=title.value))
            return True
        require(self.user.EnumWindows(visitor, 0), 'Owned native-window enumeration failed.')
        return rows

    def wait_window(self, title, seconds=45):
        deadline = monotonic() + seconds
        while monotonic() < deadline:
            require(self.process.poll() is None, 'The owned reader exited before its reading window appeared.')
            rows = self.windows()
            matching = [row for row in rows if title in row['title']]
            require(len(matching) <= 1, 'More than one owned reading window has the exact publication title.')
            if matching:
                self.hwnd = matching[0]['hwnd']
                self.user.ShowWindow(self.hwnd, 9)
                self.user.SetForegroundWindow(self.hwnd)
                self.record.setdefault('windows', []).append(matching[0])
                self.wait(lambda: self.user.GetForegroundWindow() == self.hwnd, 'Owned reader did not obtain foreground.', 5)
                return self.hwnd
            self.last = rows
            sleep(.1)
        raise TimeoutError('No owned Thorium reading window; observed ' + repr(self.last))

    def wait(self, action, message, seconds=15):
        deadline = monotonic() + seconds
        while monotonic() < deadline:
            value = action()
            if value:
                return value
            require(self.process.poll() is None, 'The owned reader exited during native observation.')
            sleep(.08)
        raise TimeoutError(message + '; last native rows: ' + repr(self.last[-12:]))

    @staticmethod
    def describe(element):
        rectangle = element.CurrentBoundingRectangle
        runtime = tuple(int(value) for value in element.GetRuntimeId())
        return dict(runtime_id=list(runtime), name=element.CurrentName, role=int(element.CurrentControlType),
                    automation_id=element.CurrentAutomationId, class_name=element.CurrentClassName,
                    process_id=int(element.CurrentProcessId), enabled=bool(element.CurrentIsEnabled),
                    focusable=bool(element.CurrentIsKeyboardFocusable), focused=bool(element.CurrentHasKeyboardFocus),
                    offscreen=bool(element.CurrentIsOffscreen),
                    bounds=[rectangle.left, rectangle.top, rectangle.right, rectangle.bottom])

    def elements(self):
        require(self.hwnd and self.pid(self.hwnd) in self.process._process_ids(), 'The reader HWND no longer belongs to its owned job.')
        root = self.automation.ElementFromHandle(self.hwnd)
        children = root.FindAll(4, self.automation.CreateTrueCondition())
        require(children.Length <= MAX_NODES, 'The owned reader accessibility tree exceeds its observation bound.')
        rows = []
        for index in range(children.Length):
            element = children.GetElement(index)
            try:
                row = self.describe(element)
            except Exception:
                # UIA may invalidate a removed React node while the tree changes.
                # No substitute/default observation is manufactured.
                continue
            require(len(row['name']) <= 16384, 'A provider name exceeds the bounded text observation.')
            rows.append((element, row))
        self.last = [row for _, row in rows]
        return rows

    def snapshot(self, phase):
        rows = [row for _, row in self.elements()]
        record = dict(phase=phase, perf_counter_ns=perf_counter_ns(), hwnd=self.hwnd, rows=rows)
        self.record.setdefault('provider_snapshots', []).append(record)
        (self.output / 'live-evidence.json').write_text(
            json.dumps(self.record, ensure_ascii=False, indent=2), encoding='utf-8')
        return record

    def find(self, name, role=None, *, focused=False):
        rows = [(element, row) for element, row in self.elements()
                if row['name'] == name and not row['offscreen']
                and (role is None or row['role'] == role)
                and (not focused or row['focusable'])]
        require(len(rows) <= 1, 'The native target is ambiguous: ' + name)
        return rows[0] if rows else None

    def target(self, name, role=None):
        return self.wait(lambda: self.find(name, role, focused=True), 'The native target is unavailable: ' + name)

    def focus(self, element):
        require(self.user.GetForegroundWindow() == self.hwnd, 'Native focus requires the owned foreground reader.')
        element.SetFocus()
        self.wait(lambda: bool(element.CurrentHasKeyboardFocus), 'The actual UIA target did not receive focus.', 3)

    def key(self, code, *, control=False):
        from ctypes import wintypes
        require(self.user.GetForegroundWindow() == self.hwnd
                and self.pid(self.hwnd) in self.process._process_ids(), 'Native input lost owned foreground scope.')
        class Key(ctypes.Structure):
            _fields_ = [('vk', wintypes.WORD), ('scan', wintypes.WORD), ('flags', wintypes.DWORD),
                        ('time', wintypes.DWORD), ('extra', ctypes.c_size_t)]
        class Mouse(ctypes.Structure):
            _fields_ = [('x', wintypes.LONG), ('y', wintypes.LONG), ('data', wintypes.DWORD),
                        ('flags', wintypes.DWORD), ('time', wintypes.DWORD), ('extra', ctypes.c_size_t)]
        class Union(ctypes.Union):
            _fields_ = [('key', Key), ('mouse', Mouse)]
        class Input(ctypes.Structure):
            _fields_ = [('type', wintypes.DWORD), ('value', Union)]
        sequence = ([(17, 0)] if control else []) + [(code, 0), (code, 2)] + ([(17, 2)] if control else [])
        events = (Input * len(sequence))()
        for event, (key, flags) in zip(events, sequence, strict=True):
            event.type, event.value.key = 1, Key(key, 0, flags, 0, 0)
        self.user.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int]
        self.user.SendInput.restype = wintypes.UINT
        before = perf_counter_ns()
        require(self.user.SendInput(len(events), events, ctypes.sizeof(Input)) == len(events), 'Windows refused the owned native key batch.')
        self.record.setdefault('keyboard_events', []).append(dict(hwnd=self.hwnd, vk=code, control=control, perf_counter_ns=before))

    def activate(self, name, role=BUTTON, key=13):
        # The independent reader exposes native HTML buttons, including its
        # modal options trigger. Use Enter on the exact focused provider;
        # do not depend on NVDA browse-mode handling of global Ctrl+number.
        element, observed = self.target(name, role)
        self.focus(element)
        focused = self.describe(element)
        require(focused['name'] == name and focused['role'] == role
                and focused['focused'] and not focused['offscreen']
                and focused['enabled'], 'The native activation target changed before input.')
        self.key(key)
        self.record.setdefault('native_activations', []).append(dict(
            name=name, role=role, vk=key, provider=focused))
        return observed


def wait_caption(desktop, text, baseline_ids, *, seconds=15):
    def observed():
        candidates = [row for _, row in desktop.elements() if row['name'] == text and not row['offscreen']
                      and tuple(row['runtime_id']) not in baseline_ids]
        require(len(candidates) <= 1, 'The current text is not an unambiguous new native caption node.')
        if candidates:
            return dict(text=text, perf_counter_ns=perf_counter_ns(), provider=candidates[0])
    result = desktop.wait(observed, 'No independent native caption for literal source: ' + text, seconds)
    desktop.record.setdefault('captions', []).append(result)
    return result


def pause_state(desktop, paused):
    return desktop.wait(lambda: desktop.find('Play Readaloud' if paused else 'Pause Readaloud', BUTTON),
                        'Thorium did not expose the expected native Readaloud state.')


def audio_phase(record, name, *, tone, seconds=1.6):
    started = perf_counter_ns()
    sleep(seconds)
    ended = perf_counter_ns()
    record.setdefault('audio_phases', []).append(dict(name=name, start_ns=started, end_ns=ended, tone=tone))


def configure_captions(desktop):
    desktop.activate('TTS options')
    element, _ = desktop.target(CAPTION, CHECKBOX)
    pattern = element.GetCurrentPattern(10015).QueryInterface(desktop.library.IUIAutomationTogglePattern)
    require(pattern.CurrentToggleState == 0, 'The fresh reader unexpectedly had captions already enabled.')
    desktop.focus(element)
    desktop.key(32)
    desktop.wait(lambda: pattern.CurrentToggleState == 1, 'The actual checkbox did not enable captions.')
    desktop.key(27)
    desktop.wait(lambda: desktop.find('Activate Readaloud', BUTTON), 'The actual Readaloud toolbar is unavailable.')
    return {tuple(row['runtime_id']) for _, row in desktop.elements()}


def same_default_endpoint(receipt, nvda_pid):
    helper = load_helper('windows_nvda_audio_sessions', ROOT.parent / '.github/scripts/windows_nvda_audio_sessions.py')
    selected = receipt['render_capture']['endpoint']['endpoint_id']
    observed = helper.observe_sessions(selected_endpoint_id=selected, nvda_pid=nvda_pid, timeout=4.0)
    defaults = [row for row in observed['endpoints'] if row['is_default_console']]
    require(len(defaults) == 1 and defaults[0]['endpoint_id'] == selected,
            'The existing native default is not the prepared owned endpoint; no routing will be changed.')
    return observed


def observe_reader_session(receipt, support, reader, report, phase):
    before = set(reader._process_ids())
    observed = support.audio_state_support().observe_audio_state(
        receipt['render_capture']['endpoint']['endpoint_id'], reader.pid)
    after = set(reader._process_ids())
    require(observed['status'] == 'PASS_READ_ONLY_OBSERVATION', 'The native reader audio-session observation failed.')
    selected = [row for row in observed['sessions'] if row['single_process']
                and row['process_id'] in before & after and row['state'] == 'active'
                and not row['muted'] and row['volume'] > 0]
    require(selected and not observed['endpoint_muted'] and observed['endpoint_volume'] > 0,
            'No active unmuted owned Thorium process produced audio on the admitted endpoint.')
    report.setdefault('reader_audio_sessions', []).append(dict(
        phase=phase, owned_process_ids_before=sorted(before), owned_process_ids_after=sorted(after),
        observed=observed, matching_owned_sessions=selected,
        pcm_source_exclusivity='NOT_ESTABLISHED_MIXED_ENDPOINT'))


def profile_baseline():
    """Only absence checks on known default reader locations in disposable CI."""
    candidates = []
    for key in ('APPDATA', 'LOCALAPPDATA'):
        root = Path(os.environ[key])
        for name in ('Thorium', 'EDRLab/Thorium'):
            path = root / name
            require(not path.exists(), 'A default Thorium profile already exists; it will not be read or changed.')
            candidates.append(str(path))
    return candidates


def positive_control(fixtures, output, receipt, support, runner_temp):
    """The retained exact MP3 through Windows PlaySound on the observed default.

    This independent infrastructure stimulus stops before a reader case starts.
    It changes neither default routing nor endpoint/session volume. Its separate
    WAV cannot count as any Thorium case's authored-audio evidence.
    """
    import winsound
    from carr_library.audio.runtime import resolve_ffmpeg
    output.mkdir()
    observations = dict(status='FAIL', native_api='Windows PlaySound',
                        default_before=same_default_endpoint(receipt, os.getpid()))
    with TemporaryDirectory(prefix='res13-tone-control-', dir=runner_temp) as temporary:
        private = Path(temporary).resolve(strict=True)
        source = private / 'authored.mp3'
        target = private / 'positive.wav'
        with zipfile.ZipFile(fixtures / 'epub-narrated-from-wav.epub') as book:
            names = [name for name in book.namelist() if name.endswith('.mp3')]
            require(len(names) == 1, 'The positive control requires the exact one retained MP3.')
            source.write_bytes(book.read(names[0]))
        from prepare_thorium_acceptance import PIN
        require(digest(source) == PIN['fixture_artifact']['audio_sha256'], 'The positive-control audio identity changed.')
        ffmpeg = resolve_ffmpeg()
        require(ffmpeg is not None, 'The reviewed FFmpeg runtime is unavailable for the positive control.')
        subprocess.run([str(ffmpeg), '-hide_banner', '-nostdin', '-loglevel', 'error', '-i', str(source),
                        '-t', '2', '-ac', '1', '-ar', '48000', '-c:a', 'pcm_s16le', str(target)],
                       check=True, timeout=30)
        observations['processor_sha256'] = digest(ffmpeg)
        observations['authored_pcm_sha256'] = digest(target)
        capture = support.create_render_capture(receipt, output / 'positive-output.wav')
        try:
            with capture:
                observations['stimulus_start_ns'] = perf_counter_ns()
                # Python 3.11 uses synchronous playback by default. SND_SYNC
                # is a newer Python export; never request SND_ASYNC here.
                winsound.PlaySound(str(target), winsound.SND_FILENAME)
                observations['stimulus_end_ns'] = perf_counter_ns()
                sleep(.25)
        finally:
            observations['capture'] = capture.evidence()
        windows = pcm_windows(output / 'positive-output.wav', observations['capture'])
        hits = sum(row['authored_tone'] for row in windows)
        require(hits >= 20, 'The independent positive control did not capture one second of the retained authored tone.')
        observations['measurement'] = evaluate_phase(windows, observations['stimulus_start_ns'],
                                                      observations['stimulus_end_ns'], tone=True)
        observations.update(status='PASS', authored_tone_windows=hits, default_after=same_default_endpoint(receipt, os.getpid()))
    (output / 'report.json').write_text(json.dumps(observations, ensure_ascii=False, indent=2), encoding='utf-8')
    return observations


def one(executable, fixtures, row, output, receipt, runtime, support, runner_temp):
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    book = (fixtures / row['file']).resolve(strict=True)
    require(book.parent == fixtures and digest(book) == row['sha256'], 'The selected publication identity changed.')
    title = publication_title(book)
    report = dict(status='FAIL', format=row['format'], role=row['role'], title=title, file=book.name,
                  source_sha256=row['sha256'], checks=[], provider_snapshots=[], keyboard_events=[],
                  physical_keyboard='NOT_RUN', physical_audio_device='NOT_RUN', human_listening='NOT_RUN',
                  word_alignment='NOT_RUN', speech_quality='NOT_RUN', text_audio_scope='MEASURED_LINE_SMIL_AND_SYNTHETIC_TONE')
    output.mkdir()
    reader = nvda = desktop = None
    private_path = None
    temporary = events = None
    normal = False
    try:
        temporary = TemporaryDirectory(prefix='res13-thorium-', dir=runner_temp)
        private = Path(temporary.name).resolve(strict=True)
        private_path = private
        environment = clean_environment(private)
        profile = private / 'reader-profile'
        require(not profile.exists(), 'The reader profile must be new.')
        with (output / 'reader.log').open('wb') as log:
            reader = start_owned_process(reader_arguments(executable, profile, publication=book),
                                         env=environment, stdout=log, stderr=log)
            native = support.native_functions()
            support.require_no_nvda(native)
            events = private / 'nvda-events.ndjson'
            nvda_profile, observer, nvda_env = support.isolated_profile(
                private, events, output_device=receipt['render_capture']['endpoint']['endpoint_id'])
            nvda_env.update({key: environment[key] for key in ('APPDATA', 'LOCALAPPDATA', 'TEMP', 'TMP')})
            nvda_env['RESONANCE_NVDA_TARGET_PID'] = str(reader.pid)
            nvda = start_owned_process([receipt['executable'], '--minimal', '--ease-of-access', '--no-sr-flag',
                '--config-path', str(nvda_profile), '--log-file', str(output / 'nvda.log'),
                '--log-level', '20', '--lang', 'en'], env=nvda_env,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            until = monotonic() + 40
            ready = None
            while monotonic() < until and nvda.poll() is None:
                if events.exists():
                    ready = next((item for item in support.read_events(events) if item.get('kind') == 'ready'), None)
                if ready:
                    break
                sleep(.1)
            require(ready is not None, 'The official isolated NVDA did not become ready.')
            support.validate_ready(ready, pid=nvda.pid, target_pid=reader.pid, profile=nvda_profile,
                                   observer=observer, output_device=receipt['render_capture']['endpoint']['endpoint_id'],
                                   ui_language='uk')
            report['nvda_startup'] = ready
            report['default_before'] = same_default_endpoint(receipt, nvda.pid)
            desktop = NativeDesktop(reader, report, output)
            desktop.wait_window(title)
            desktop.wait(lambda: desktop.find('Activate Readaloud', BUTTON), 'The independent publication has no Readaloud toolbar.', 30)
            desktop.snapshot('imported_reading_window')
            baseline = configure_captions(desktop)
            desktop.snapshot('captions_enabled_before_play')
            first = CONTROL if row['role'] == 'experimental-control' else FIRST
            last = first
            capture = support.create_render_capture(receipt, output / 'reader-output.wav')
            try:
                with capture:
                    desktop.activate('Activate Readaloud')
                    pause_state(desktop, False)
                    initial = wait_caption(desktop, first, baseline)
                    observe_reader_session(receipt, support, reader, report, 'first_play')
                    audio_phase(report, 'play_first_source_line', tone=True)
                    report['checks'].append('native Readaloud and first exact source caption')
                    if row['role'] == 'product':
                        second = wait_caption(desktop, SECOND, baseline, seconds=23)
                        elapsed = (second['perf_counter_ns'] - initial['perf_counter_ns']) / 1e9
                        require(15.7 <= elapsed <= 20.7, 'Automatic second-line caption did not follow the measured 18.2-second source boundary.')
                        report['automatic_line_transition'] = dict(status='PASS', elapsed_seconds=elapsed,
                            expected_seconds=18.2, tolerance_seconds=2.5,
                            first_sha256=sha256(FIRST.encode()).hexdigest(), second_sha256=sha256(SECOND.encode()).hexdigest())
                        last = SECOND
                        audio_phase(report, 'automatic_second_source_line', tone=True)
                    desktop.activate('Pause Readaloud')
                    pause_state(desktop, True)
                    desktop.snapshot('paused')
                    sleep(.3)
                    audio_phase(report, 'paused_no_authored_tone', tone=False)
                    desktop.activate('Play Readaloud')
                    pause_state(desktop, False)
                    wait_caption(desktop, last, baseline)
                    observe_reader_session(receipt, support, reader, report, 'resumed')
                    audio_phase(report, 'resumed_same_source_line', tone=True)
                    if row['role'] == 'product':
                        desktop.activate('Next Readaloud')
                        wait_caption(desktop, THIRD, baseline)
                        audio_phase(report, 'next_interval_seek', tone=True)
                        desktop.activate('Previous Readaloud')
                        wait_caption(desktop, SECOND, baseline)
                        audio_phase(report, 'previous_interval_seek', tone=True)
                        desktop.activate('Stop Readaloud')
                        desktop.wait(lambda: desktop.find('Activate Readaloud', BUTTON), 'Stop did not return the original native toolbar.')
                        desktop.activate('Navigation')
                        chapter = desktop.wait(lambda: desktop.find('Closing', focused=True)
                                               or desktop.find('Closing (***)', focused=True),
                                               'The original publication chapter is absent from native navigation.')
                        desktop.focus(chapter[0])
                        desktop.key(13)
                        desktop.wait(lambda: desktop.find('Activate Readaloud', BUTTON), 'Chapter navigation did not return to the reader.')
                        desktop.activate('Activate Readaloud')
                        pause_state(desktop, False)
                        wait_caption(desktop, THIRD, baseline)
                        audio_phase(report, 'chapter_navigation', tone=True)
                        last = THIRD
                    desktop.activate('Stop Readaloud')
                    desktop.wait(lambda: desktop.find('Activate Readaloud', BUTTON), 'Stop did not complete before close.')
                    desktop.snapshot('stopped_before_close')
                    old_hwnd = desktop.hwnd
                    desktop.activate('Close this reading window (back to bookshelf)')
                    desktop.wait(lambda: not any(item['hwnd'] == old_hwnd for item in desktop.windows()),
                                 'The reading window did not close.')
                    command = start_owned_process(reader_arguments(executable, profile, title=title),
                                                  env=environment, stdout=log, stderr=log)
                    try:
                        require(command.wait(timeout=20) == 0, 'The documented import-library reopen command failed.')
                    finally:
                        stop_owned_process(command)
                    desktop.wait_window(title)
                    desktop.wait(lambda: desktop.find('Activate Readaloud', BUTTON), 'The saved publication did not reopen.')
                    desktop.snapshot('reopened_saved_publication')
                    baseline_reopen = {tuple(item['runtime_id']) for _, item in desktop.elements()}
                    desktop.activate('Activate Readaloud')
                    pause_state(desktop, False)
                    wait_caption(desktop, last, baseline_reopen)
                    audio_phase(report, 'reopened_saved_position', tone=True)
                    desktop.activate('Stop Readaloud')
                    desktop.wait(lambda: desktop.find('Activate Readaloud', BUTTON), 'Final native Stop did not settle.')
                    desktop.snapshot('final_stopped')
            finally:
                report['capture'] = capture.evidence()
            windows = pcm_windows(output / 'reader-output.wav', report['capture'])
            (output / 'spectral-windows.json').write_text(json.dumps(windows), encoding='utf-8')
            for phase in report['audio_phases']:
                phase['measurement'] = evaluate_phase(windows, phase['start_ns'], phase['end_ns'], tone=phase['tone'])
            report['default_after'] = same_default_endpoint(receipt, nvda.pid)
            report['audio_sessions'] = support.audio_state_support().observe_audio_state(
                receipt['render_capture']['endpoint']['endpoint_id'], reader.pid)
            require(digest(book) == row['sha256'], 'The external reader changed its original publication.')
            report['checks'].extend(['actual recorded authored tone and pause/resume', 'native close/reopen at retained source position',
                                     'original publication bytes unchanged'])
            if row['role'] == 'product':
                report['checks'].extend(['automatic measured source-line transition', 'native next/previous interval seek',
                                         'native chapter navigation'])
            report['reader_profile_files'] = sorted(path.relative_to(profile).as_posix()
                                                   for path in profile.rglob('*') if path.is_file())
            require(report['reader_profile_files'], 'The explicit isolated reader profile contains no persisted library.')
            normal = True
            report['status'] = 'PASS'
    except Exception:
        report['error'] = traceback.format_exc()
    finally:
        # Cleanup must happen while the profile directories still exist. Failures
        # are retained, and only handles owned by this exact probe are closed.
        for process, label in ((nvda, 'nvda'), (reader, 'reader')):
            if process is not None:
                try:
                    if label == 'nvda' and process.poll() is None:
                        observation = {}
                        support.shutdown_owned_nvda(process, support.native_functions(), observation)
                        report['nvda_shutdown'] = observation
                    stop_owned_process(process)
                    report[label + '_family_cleanup'] = 'OWNED_JOB_CLOSED'
                except Exception:
                    report['status'] = 'FAIL'
                    report[label + '_cleanup_error'] = traceback.format_exc()
        if desktop is not None:
            report['last_provider_rows'] = desktop.last
        if events is not None and events.exists():
            try:
                raw_events = events.read_bytes()
                require(len(raw_events) <= support.MAX_TRANSCRIPT_BYTES, 'The passive NVDA event log exceeds its bound.')
                (output / 'nvda-events.ndjson').write_bytes(raw_events)
                observed_events = support.read_events(events, complete=True)
                speech = [row for row in observed_events if row.get('kind') == 'speech'
                          and row.get('target_pid') == reader.pid and row.get('text')]
                report['nvda_target_speech_events'] = len(speech)
                if normal:
                    require(speech, 'No genuine NVDA speech event identified this owned reader.')
            except Exception:
                report['status'] = 'FAIL'
                report['nvda_event_error'] = traceback.format_exc()
        if temporary is not None:
            try:
                temporary.cleanup()
            except Exception:
                report['status'] = 'FAIL'
                report['profile_cleanup_error'] = traceback.format_exc()
        if private_path is not None:
            report['profile_removed'] = not private_path.exists()
    (output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-report', type=Path, required=True)
    parser.add_argument('--nvda-receipt', type=Path, required=True)
    parser.add_argument('--fixtures', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=720)
    args = parser.parse_args(argv)
    report = dict(status='FAIL', source_commit=args.source_commit, reader_commit=UPSTREAM, results=[],
                  native_keyboard='NOT_RUN', actual_nvda='NOT_RUN', physical_keyboard='NOT_RUN',
                  physical_audio_device='NOT_RUN', human_listening='NOT_RUN', tactile_display='NOT_RUN',
                  speech_quality='NOT_RUN', word_alignment='NOT_RUN', application_build='NOT_RUN',
                  application_install='NOT_RUN', application_installed=False, whole_plan_acceptance='NOT_CLAIMED')
    args.output.mkdir(parents=True, exist_ok=True)
    finished = threading.Event()
    def watchdog():
        if not finished.wait(args.timeout):
            report.update(status='FAIL', error='The independent native reader exceeded its total deadline; owned cleanup is incomplete.')
            (args.output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
            os._exit(124)
    try:
        require(sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode
                and sys.flags.utf8_mode, 'The native source probe requires Windows Python -I -B -X utf8.')
        require(not list(importlib.metadata.distributions(name='universal-research-library')),
                'Resonance must remain uninstalled for this independent source gate.')
        require(30 <= args.timeout <= 900, 'The native total timeout must be between thirty and nine hundred seconds.')
        threading.Thread(target=watchdog, daemon=True).start()
        sys.path[:0] = [str(ROOT / 'scripts'), str(ROOT / 'src'), str(ROOT)]
        from windows_incremental_backup_smoke import source_checkout, source_module_proof, _blob
        from prepare_thorium_acceptance import file_inventory, PIN
        context = source_checkout(ROOT / 'src', args.source_commit)
        for name in ('windows_thorium_reader_smoke.py', 'prepare_thorium_acceptance.py',
                     'res13_reader_control.py', 'thorium-runtime.json'):
            path = ROOT / 'scripts' / name
            require(_blob(path.read_bytes()) == context['inventory'].get(path.relative_to(context['repository']).as_posix()),
                    'A probe/helper differs from its admitted committed bytes.')
        support = load_helper('windows_nvda_reader_smoke')
        receipt, runner_temp, _ = support.admit_owned_runtime(args.nvda_receipt, args.source_commit)
        runtime = json.loads(args.runtime_report.read_text(encoding='utf-8'))
        require(runtime['status'] == 'PASS' and runtime['upstream_commit'] == UPSTREAM
                and runtime['archive_sha256'] == PIN['sha256'] and runtime['packaged_program_modified'] is False,
                'The original pinned Thorium payload has not been admitted.')
        executable = Path(runtime['executable']).resolve(strict=True)
        require(executable.is_relative_to(runner_temp), 'The independent reader is outside the owned CI runtime.')
        require(file_inventory(executable.parent) == runtime['files'], 'The original reader payload changed.')
        baseline = profile_baseline()
        fixtures = args.fixtures.resolve(strict=True)
        admission = json.loads((fixtures / 'admission.json').read_text(encoding='utf-8'))
        require(admission['status'] == 'PASS' and admission['current_source_commit'] == args.source_commit,
                'The retained publications have not been admitted against this exact current source.')
        report['fixture_admission'] = admission
        report['positive_control_before'] = positive_control(fixtures, args.output / 'positive-before', receipt, support, runner_temp)
        for index, row in enumerate(admission['rows']):
            outcome = one(executable, fixtures, row, args.output / ('case-' + str(index + 1)), receipt, runtime, support, runner_temp)
            report['results'].append(outcome)
            print(json.dumps({key: outcome.get(key) for key in ('status', 'role', 'format', 'error')}, ensure_ascii=True), flush=True)
        report['positive_control_after'] = positive_control(fixtures, args.output / 'positive-after', receipt, support, runner_temp)
        require(all(not Path(path).exists() for path in baseline), 'A default reader profile was created outside the owned scope.')
        require(file_inventory(executable.parent) == runtime['files'], 'The original packaged reader changed during acceptance.')
        report['default_profiles_unchanged'] = baseline
        report['packaged_program_unchanged'] = True
        report['source_tree'] = context['tree']
        report['source_modules'] = source_module_proof(context, [
            name for name in sys.modules if name == 'carr_library' or name.startswith('carr_library.')])
        require(source_checkout(ROOT / 'src', args.source_commit)['tree'] == context['tree'], 'The source changed during independent-reader acceptance.')
        report['helper_sha256'] = {name: digest(ROOT / 'scripts' / name) for name in (
            'windows_thorium_reader_smoke.py', 'prepare_thorium_acceptance.py', 'res13_reader_control.py',
            'thorium-runtime.json', 'windows_nvda_reader_smoke.py', 'nvda_render_capture.py',
            'windows_wasapi_capture.py', 'windows_render_endpoints.py', 'nvda_acceptance_observer.py',
            'nvda_pcm_observer.py', 'windows_audio_session_observer.py')}
        report['repository_helper_sha256'] = {
            '.github/scripts/windows_nvda_audio_sessions.py': digest(
                ROOT.parent / '.github/scripts/windows_nvda_audio_sessions.py')}
        require(len(report['results']) == 4 and all(row['status'] == 'PASS' and row.get('profile_removed') is True
                for row in report['results']), 'Every product/control route and its owned cleanup must complete.')
        report.update(status='PASS', native_keyboard='EXECUTED', actual_nvda='OFFICIAL_ISOLATED_RUNTIME_OBSERVED')
    except Exception:
        report['error'] = traceback.format_exc()
    finally:
        finished.set()
    (args.output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({key: value for key, value in report.items()
                     if key not in ('results', 'source_modules', 'fixture_admission')}, ensure_ascii=True), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
