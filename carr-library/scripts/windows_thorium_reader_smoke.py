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
TEXT = 50020
GROUP = 50026
DOCUMENT = 50030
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


def daisy_multimedia_type(path):
    from defusedxml.ElementTree import fromstring
    with zipfile.ZipFile(path) as book:
        root = fromstring(book.read('ncc.html'))
    values = [node.get('content') for node in root.iter()
              if node.tag.split('}')[-1] == 'meta'
              and node.get('name', '').lower() == 'ncc:multimediatype']
    require(len(values) == 1, 'The original DAISY publication has no unique multimedia type.')
    return values[0]


def chapter_document_name(path, format_name):
    """Derive the pinned reader's inner document name from the original ZIP.

    Its audioPartText converter titles generated HTML with smilPathInZip
    (daisy-convert-to-epub.ts:507), not the NCC publication title.
    """
    if format_name == 'epub':
        return publication_title(path)
    require(format_name == 'daisy-2.02', 'The chapter document format is not admitted.')
    with zipfile.ZipFile(path) as book:
        names = [name for name in book.namelist() if name.lower().endswith('.smil')]
    require(len(names) == 1, 'The retained DAISY chapter document needs one exact original SMIL entry.')
    return names[0]


def caption_contract(format_name, role, multimedia_type=None):
    """Keep the original publication type and the pinned reader's actual limits.

    Thorium 3.5.1's NCC converter maps audioPartText to audioNCX, generating
    navigation labels instead of retaining the supplied partial text. The EPUB
    media-overlay additionally requires literal active source text; its escaped
    overlay defect must remain visible in the receipt. The audioFullText control
    retains its simple literal caption.
    """
    require(format_name in ('epub', 'daisy-2.02') and role in ('product', 'experimental-control'),
            'The caption contract is outside the four admitted reader cases.')
    if format_name == 'daisy-2.02':
        expected = 'audioPartText' if role == 'product' else 'audioFullText'
        require(multimedia_type == expected, 'The immutable DAISY multimedia type differs from its admitted case.')
    else:
        require(multimedia_type is None, 'An EPUB must not acquire a synthetic DAISY classification.')
    if role == 'experimental-control':
        return dict(kind='CONTROL_TEXT', expected=[CONTROL],
                    source_sentence_captions='NOT_APPLICABLE_CONTROL', limitations=[],
                    source_sentences=[], source_ids=[],
                    text_audio_scope='MEASURED_CONTROL_CAPTION_AND_SYNTHETIC_TONE')
    if format_name == 'epub':
        # Upstream normalizeText escapes these characters before assigning the
        # result to p.textContent. Keep the actually displayed escaped caption,
        # and separately require the literal current source node in the book.
        return dict(kind='SOURCE_SENTENCE_CAPTION',
                    expected=['Exact &lt;source&gt; &amp; preserved words.', SECOND, THIRD],
                    source_sentence_captions='LITERAL_HIGHLIGHT_WITH_ESCAPED_OUTER_CAPTION',
                    limitations=['THORIUM_3_5_1_OVERLAY_ESCAPES_LITERAL_TEXT',
                                 'THORIUM_STOP_RESETS_PAGINATED_EPUB_POSITION'],
                    source_sentences=[FIRST, SECOND, THIRD], source_ids=['interval-1', 'interval-3', 'interval-4'],
                    text_audio_scope='MEASURED_SOURCE_SENTENCE_SMIL_AND_SYNTHETIC_TONE')
    return dict(kind='NATIVE_NAVIGATION_INTERVAL', expected=['Архів &amp; letters', '... [2]', 'Closing'],
                source_sentence_captions='UNSUPPORTED_AUDIO_PART_TEXT_BY_PINNED_READER',
                source_sentences=[], source_ids=[],
                limitations=['THORIUM_3_5_1_DROPS_AUDIO_PART_TEXT',
                             'GENERATED_NAVIGATION_LABEL_RETAINS_ENCODED_ENTITY'],
                text_audio_scope='MEASURED_NATIVE_SMIL_NAVIGATION_AND_SYNTHETIC_TONE')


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


def native_key_sequence(code, control, map_scan):
    """Use native scan identities so Electron receives its documented code keys."""
    sequence = ([(17, False)] if control else []) + [(code, False), (code, True)] + ([(17, True)] if control else [])
    rows = []
    for key, released in sequence:
        require(type(key) is int and 1 <= key <= 254, 'The native virtual key is invalid.')
        scan = map_scan(key, 4)  # MAPVK_VK_TO_VSC_EX, including the native extended prefix.
        require(type(scan) is int and scan & 0xFF and scan >> 8 in (0, 0xE0),
                'Windows did not provide a supported native scan identity.')
        flags = 0x0008 | (0x0002 if released else 0) | (0x0001 if scan >> 8 == 0xE0 else 0)
        rows.append(dict(vk=key, scan=scan & 0xFF, flags=flags))
    return rows


def observed_nvda_focus(events, *, target_pid, name, since_ns):
    """Require the real latest NVDA focus and its speech, not only UIA focus."""
    focus = [row for row in events if row.get('kind') == 'focus']
    if not focus:
        return None
    latest = focus[-1]
    def matches(row):
        observed = row.get('focus', {})
        return (row.get('target_pid') == target_pid and observed.get('process_id') == target_pid
                and observed.get('name') == name and 'FOCUSED' in observed.get('states', ())
                and row.get('perf_counter_ns', 0) >= since_ns)
    if not matches(latest):
        return None
    speech = [row for row in events if row.get('kind') == 'speech' and row.get('text') and matches(row)
              and row['perf_counter_ns'] >= latest['perf_counter_ns']]
    if not speech:
        return None
    return dict(focus=latest, speech=speech[-1])


def native_caption_candidate(row, text, ancestors, document):
    """The real overlay belongs to Thorium's document, not its book webview."""
    if (row['name'] != text or row['role'] != TEXT or row['offscreen']
            or row['process_id'] != document['process_id'] or not ancestors or len(ancestors) > 64):
        return False
    containing = next((parent for parent in ancestors if parent['role'] == DOCUMENT), None)
    return bool(containing and containing['runtime_id'] == document['runtime_id']
                and containing['name'] == document['name']
                and containing['process_id'] == document['process_id'])


def native_source_candidate(row, text, identity, ancestors, document):
    """Require the real current EPUB highlight, not any matching page text."""
    if (row['name'] != text or row['role'] != GROUP or row['offscreen']
            or row['automation_id'] != identity or 'active-line' not in row['class_name'].split()
            or row['process_id'] != document['process_id'] or not ancestors or len(ancestors) > 64):
        return False
    containing = next((parent for parent in ancestors if parent['role'] == DOCUMENT), None)
    return bool(containing and containing['runtime_id'] == document['runtime_id']
                and containing['name'] == document['name']
                and containing['process_id'] == document['process_id'])


def native_chapter_candidate(row, name, identity, ancestors, title, outer, document_name):
    """The real destination of TOC navigation, not a toolbar or old source.

    Thorium's temporary r2-link-target outline expires after 1--2 seconds.
    Identity and owned book ancestry remain stable; wait_chapter_navigation
    separately requires fresh native focus and speech after the actual Return.
    """
    if (not ancestors or len(ancestors) > 64 or outer['role'] != DOCUMENT
            or outer['name'] != 'Thorium - ' + title):
        return False
    document = next((item for item in ancestors if item['role'] == DOCUMENT), None)
    return bool(row['name'] == name and row['role'] == GROUP and not row['offscreen']
        and row['enabled'] and row['focusable'] and row['automation_id'] == identity
        and row['process_id'] == outer['process_id'] and document
        and document['name'] == document_name and document['process_id'] == outer['process_id']
        and document['runtime_id'] != outer['runtime_id'])


class NativeDesktop:
    """Observe only one owned Thorium window, then inject ordinary native keys."""
    def __init__(self, process, record, output, events, support):
        import comtypes
        import comtypes.client
        from comtypes import GUID
        from ctypes import wintypes
        self.process, self.record, self.output, self.hwnd = process, record, output, None
        self.events, self.support = events, support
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
        self.user.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
        self.user.MapVirtualKeyW.restype = wintypes.UINT
        self.callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        self.user.EnumWindows.argtypes = [self.callback, wintypes.LPARAM]
        self.user.EnumWindows.restype = wintypes.BOOL
        self.last = []
        self.main_document = None
        self.book_document = None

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
                _, self.main_document = self.wait(lambda: self.find(matching[0]['title'], DOCUMENT),
                    'The owned outer reader document is not exposed by native UIA.', 10)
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

    def caption_ancestors(self, element):
        rows = []
        walker = self.automation.RawViewWalker
        for _ in range(64):
            element = walker.GetParentElement(element)
            if not element:
                return rows
            row = self.describe(element)
            rows.append(row)
            if row['role'] == DOCUMENT:
                return rows
        raise AssertionError('The native caption ancestry exceeds its finite bound.')

    def focus(self, element):
        def owned_foreground():
            require(self.user.GetForegroundWindow() == self.hwnd
                    and self.pid(self.hwnd) in self.process._process_ids(),
                    'Native focus requires the owned foreground reader.')
            return True
        owned_foreground()
        name = str(element.CurrentName or '')
        require(name, 'A native action requires the observed named target.')
        since = 0 if element.CurrentHasKeyboardFocus else perf_counter_ns()
        # A Play/Pause label mutation keeps the same focused native button.
        # NVDA announces its changed name without sending a new focus event.
        # Preserve the strict focus+speech predicate by making a real bounded
        # keyboard departure before asking UIA to focus that same target again.
        current = observed_nvda_focus(self.support.read_events(self.events),
            target_pid=self.process.pid, name=name, since_ns=0)
        if element.CurrentHasKeyboardFocus and current is None:
            before = self.describe(element)
            self.key(9)
            key_index = len(self.record['keyboard_events']) - 1
            self.wait(lambda: owned_foreground() and not element.CurrentHasKeyboardFocus,
                      'The owned native Tab did not leave the renamed focus target.', 3)
            after_tab = self.describe(element)
            require(before['runtime_id'] == after_tab['runtime_id'] and before['name'] == after_tab['name'] == name,
                    'The native focus target changed identity during keyboard re-entry.')
            since = perf_counter_ns()
            self.record.setdefault('focus_reentries', []).append(dict(name=name, hwnd=self.hwnd,
                before=before, after_tab=after_tab, key_index=key_index, requested_after_ns=since,
                observation_index=len(self.record.get('focus_observations', []))))
        owned_foreground()
        element.SetFocus()
        self.wait(lambda: owned_foreground() and bool(element.CurrentHasKeyboardFocus),
                  'The actual UIA target did not receive focus.', 3)
        stable_since = None
        def settled():
            nonlocal stable_since
            owned_foreground()
            observed = observed_nvda_focus(self.support.read_events(self.events),
                target_pid=self.process.pid, name=name, since_ns=since)
            if not element.CurrentHasKeyboardFocus or observed is None:
                stable_since = None
                return None
            if stable_since is None:
                stable_since = monotonic()
            return observed if monotonic() - stable_since >= .2 else None
        observed = self.wait(settled, 'Real NVDA focus and speech did not settle on the actual native target: ' + name, 8)
        self.record.setdefault('focus_observations', []).append(dict(name=name, hwnd=self.hwnd,
            requested_after_ns=since, confirmed_at_ns=perf_counter_ns(), **observed))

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
        sequence = native_key_sequence(code, control, self.user.MapVirtualKeyW)
        events = (Input * len(sequence))()
        for event, key in zip(events, sequence, strict=True):
            event.type, event.value.key = 1, Key(0, key['scan'], key['flags'], 0, 0)
        self.user.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int]
        self.user.SendInput.restype = wintypes.UINT
        before = perf_counter_ns()
        require(self.user.SendInput(len(events), events, ctypes.sizeof(Input)) == len(events), 'Windows refused the owned native key batch.')
        self.record.setdefault('keyboard_events', []).append(dict(hwnd=self.hwnd, vk=code, control=control,
            native_scan_sequence=sequence, perf_counter_ns=before))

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


def wait_caption(desktop, text, baseline_ids, *, source_text=None, source_id=None, seconds=15):
    def observed():
        candidates, sources = [], []
        for element, row in desktop.elements():
            if source_text is not None and row['name'] == source_text and row['automation_id'] == source_id:
                ancestors = desktop.caption_ancestors(element)
                if native_source_candidate(row, source_text, source_id, ancestors, desktop.book_document):
                    sources.append((element, dict(provider=row, ancestors=ancestors, document=desktop.book_document)))
            if row['name'] != text or row['offscreen'] or tuple(row['runtime_id']) in baseline_ids:
                continue
            ancestors = desktop.caption_ancestors(element)
            if native_caption_candidate(row, text, ancestors, desktop.main_document):
                candidates.append(dict(provider=row, ancestors=ancestors, document=desktop.main_document))
        require(len(candidates) <= 1, 'The current text is not an unambiguous new native caption node.')
        require(len(sources) <= 1, 'The current literal EPUB source highlight is ambiguous.')
        if candidates:
            evidence = dict(text=text, **candidates[0])
            if source_text is not None:
                if not sources:
                    return None
                element, literal = sources[0]
                after = desktop.describe(element)
                if not native_source_candidate(after, source_text, source_id, literal['ancestors'], desktop.book_document):
                    return None
                require(after['runtime_id'] == literal['provider']['runtime_id'], 'The native source identity changed during observation.')
                evidence['literal_source'] = dict(text=source_text, id=source_id, after=after, **literal)
            evidence['perf_counter_ns'] = perf_counter_ns()
            return evidence
    result = desktop.wait(observed, 'No independent outer-reader caption for expected text: ' + text, seconds)
    desktop.record.setdefault('captions', []).append(result)
    return result


def wait_chapter_navigation(desktop):
    """Wait for the reader's deferred native TOC focus before toolbar input.

    Pinned Thorium closes the navigation panel before focusing its destination
    inside the book webview. A visible toolbar alone is not that completion.
    No input or synthetic event is issued while observing this native boundary.
    """
    report = desktop.record
    require(report['role'] == 'product' and report['format'] in ('epub', 'daisy-2.02'),
            'Chapter settlement belongs only to the two retained product publications.')
    epub = report['format'] == 'epub'
    name = 'Closing Narrator: ' + THIRD if epub else 'Closing'
    identity, role = ('chapter-2', 'SECTION') if epub else ('par-interval-4', 'PARAGRAPH')
    document_name = report['chapter_document_name']
    key_index = len(report['keyboard_events']) - 1
    key = report['keyboard_events'][key_index]
    require(key['vk'] == 13 and key['control'] is False and key['hwnd'] == desktop.hwnd,
            'Chapter settlement requires the preceding owned native TOC Return.')
    since = key['perf_counter_ns']
    stable_since = None
    def observed():
        nonlocal stable_since
        foreground = desktop.user.GetForegroundWindow()
        foreground_pid = desktop.pid(desktop.hwnd)
        inputs = dict(expected_name=name, expected_identity=identity, expected_document_name=document_name,
            expected_nvda_role=role, expected_pid=desktop.process.pid, requested_after_ns=since,
            hwnd=desktop.hwnd, foreground_hwnd=foreground, foreground_pid=foreground_pid,
            outer_document=desktop.main_document, targets=[], matching_candidates=0,
            latest_nvda_focus=None, latest_nvda_speech=None, matching_nvda=None)
        # Keep only the latest bounded observation, including rejected inputs.
        # Provider rows and genuine NVDA events are never synthesized here.
        report['last_chapter_observation'] = inputs
        require(foreground == desktop.hwnd
                and foreground_pid in desktop.process._process_ids(),
                'Chapter settlement lost the owned foreground reader.')
        candidates = []
        for element, row in desktop.elements():
            if row['automation_id'] != identity:
                continue
            ancestors = desktop.caption_ancestors(element)
            valid = native_chapter_candidate(row, name, identity, ancestors, report['title'],
                                             desktop.main_document, document_name)
            if len(inputs['targets']) < 2:
                inputs['targets'].append(dict(provider=row, ancestors=ancestors, candidate_valid=valid))
            if valid:
                candidates.append((element, row, ancestors))
        inputs['matching_candidates'] = len(candidates)
        require(len(candidates) <= 1, 'The native chapter navigation destination is ambiguous.')
        events = desktop.support.read_events(desktop.events)
        inputs['latest_nvda_focus'] = next((event for event in reversed(events) if event.get('kind') == 'focus'), None)
        inputs['latest_nvda_speech'] = next((event for event in reversed(events) if event.get('kind') == 'speech'), None)
        focus = observed_nvda_focus(events,
            target_pid=desktop.process.pid, name=name, since_ns=since)
        inputs['matching_nvda'] = focus
        inputs['observed_ns'] = perf_counter_ns()
        if not candidates or focus is None or focus['focus']['focus'].get('role') != role:
            stable_since = None
            return None
        if stable_since is None:
            stable_since = monotonic()
        if monotonic() - stable_since < .2:
            return None
        element, before, ancestors = candidates[0]
        after = desktop.describe(element)
        if (after['runtime_id'] != before['runtime_id']
                or not native_chapter_candidate(after, name, identity, ancestors, report['title'],
                                                desktop.main_document, document_name)):
            stable_since = None
            return None
        return dict(name=name, identity=identity, nvda_role=role, provider=before, after=after,
            ancestors=ancestors, outer_document=desktop.main_document, provider_rows=desktop.last, **focus)
    result = desktop.wait(observed, 'The actual native chapter destination focus and speech did not settle.', 8)
    result.update(hwnd=desktop.hwnd, navigation_key_index=key_index, requested_after_ns=since,
        confirmed_at_ns=perf_counter_ns(), next_focus_observation_index=len(report.get('focus_observations', [])))
    report['chapter_navigation_focus'] = result
    return result


def pause_state(desktop, paused):
    return desktop.wait(lambda: desktop.find('Play Readaloud' if paused else 'Pause Readaloud', BUTTON),
                        'Thorium did not expose the expected native Readaloud state.')


def audio_phase(desktop, record, name, *, tone, seconds=1.6):
    # NVDA announces real focused controls before this stage. Its ordinary Ctrl
    # stop-speech gesture prevents that speech sharing the authored-tone window;
    # the complete genuine transcript is retained, and PCM thresholds stay fixed.
    desktop.key(17)
    speech_key = len(record['keyboard_events']) - 1
    sleep(.35)
    pause_state(desktop, not tone)
    started = perf_counter_ns()
    sleep(seconds)
    ended = perf_counter_ns()
    record.setdefault('audio_phases', []).append(dict(name=name, start_ns=started, end_ns=ended, tone=tone,
        nvda_speech_control='OWNED_NATIVE_CONTROL_KEY', speech_key_index=speech_key))


def retained_reader_locator(profile, output, phase):
    """Copy the reader's original bounded locator, without writing its profile."""
    profile = Path(profile).resolve(strict=True)
    output = Path(output).resolve(strict=True)
    require(not output.is_relative_to(profile) and phase in ('before_close', 'after_close', 'after_reopen'),
            'Locator evidence must stay outside the owned reader profile with a fixed stage name.')
    paths = list(profile.glob('config-data-json/publication/*/locator.json'))
    require(len(paths) == 1, 'The isolated reader has no unique persisted publication locator.')
    path = paths[0]
    require(path.resolve(strict=True).is_relative_to(profile) and not path.is_symlink(),
            'The original reader locator escaped its isolated profile.')
    require(0 < path.stat().st_size <= 131072, 'The original reader locator exceeds its read-only bound.')
    raw = path.read_bytes()
    require(len(raw) <= 131072, 'The original reader locator changed size while being read.')
    artifact = 'reader-locator-' + phase + '.json'
    (output / artifact).write_bytes(raw)
    value = json.loads(raw)
    locator = value.get('locator') if isinstance(value, dict) else None
    require(isinstance(locator, dict) and isinstance(locator.get('locations'), dict),
            'The original reader locator has no native publication position.')
    require(locator['locations'].get('cssSelector') == '#interval-4',
            'The reader did not persist the last literal EPUB source interval before/after close.')
    return dict(phase=phase, source_path=path.relative_to(profile).as_posix(), artifact=artifact,
                bytes=len(raw), sha256=sha256(raw).hexdigest(), original=value,
                observed_ns=perf_counter_ns(),
                observation='READ_ONLY_ORIGINAL_OWNED_READER_PROFILE')


def prepare_native_close(desktop, record):
    if (record['format'], record['role']) != ('epub', 'product'):
        desktop.activate('Stop Readaloud')
        desktop.wait(lambda: desktop.find('Activate Readaloud', BUTTON), 'Stop did not complete before close.')
        record['close_state'] = 'STOPPED_BEFORE_CLOSE'
        desktop.snapshot('stopped_before_close')
        return
    # Actual run48356882149 observed Thorium Stop reset the paginated EPUB to
    # its first page before close. Keep that external limitation explicit and
    # exercise continuity via Pause; Stop is still executed before chapter
    # navigation and after the same retained final sentence is reopened.
    desktop.activate('Pause Readaloud')
    _, button = pause_state(desktop, True)
    require(button['name'] == 'Play Readaloud' and button['focused'] and button['enabled']
            and not button['offscreen'], 'The native close boundary did not retain its paused button.')
    desktop.key(17)
    key_index = len(record['keyboard_events']) - 1
    sleep(.35)
    pause_state(desktop, True)
    started = perf_counter_ns()
    sleep(1.6)
    ended = perf_counter_ns()
    record['close_state'] = 'PAUSED_AT_CURRENT_SOURCE'
    record['close_boundary_pause'] = dict(provider=button, start_ns=started, end_ns=ended,
        nvda_speech_control='OWNED_NATIVE_CONTROL_KEY', speech_key_index=key_index,
        scope='ADDITIONAL_CLOSE_BOUNDARY_SILENCE_NOT_A_REPLACEMENT_FOR_24_PHASES')
    desktop.snapshot('paused_before_close')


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
    output = output.resolve(strict=True)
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
    multimedia_type = daisy_multimedia_type(book) if row['format'] == 'daisy-2.02' else None
    contract = caption_contract(row['format'], row['role'], multimedia_type)
    unit = 'native_interval' if contract['kind'] == 'NATIVE_NAVIGATION_INTERVAL' else 'source_line'
    report = dict(status='FAIL', format=row['format'], role=row['role'], title=title, file=book.name,
                  source_sha256=row['sha256'], checks=[], provider_snapshots=[], keyboard_events=[],
                  physical_keyboard='NOT_RUN', physical_audio_device='NOT_RUN', human_listening='NOT_RUN',
                  word_alignment='NOT_RUN', speech_quality='NOT_RUN', text_audio_scope=contract['text_audio_scope'],
                  caption_contract=contract, original_daisy_multimedia_type=multimedia_type)
    if row['role'] == 'product':
        report['chapter_document_name'] = chapter_document_name(book, row['format'])
    output.mkdir()
    output = output.resolve(strict=True)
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
            desktop = NativeDesktop(reader, report, output, events, support)
            desktop.wait_window(title)
            if contract['source_sentences']:
                _, desktop.book_document = desktop.wait(lambda: desktop.find(title, DOCUMENT),
                    'The actual EPUB document for literal source observation is unavailable.')
                require(desktop.book_document['runtime_id'] != desktop.main_document['runtime_id'],
                        'The publication and outer-reader documents must have distinct native identities.')
            desktop.wait(lambda: desktop.find('Activate Readaloud', BUTTON), 'The independent publication has no Readaloud toolbar.', 30)
            desktop.snapshot('imported_reading_window')
            baseline = configure_captions(desktop)
            desktop.snapshot('captions_enabled_before_play')
            first = contract['expected'][0]
            last_index = 0
            def observe_caption(index, before, seconds=15):
                literal = dict(source_text=contract['source_sentences'][index], source_id=contract['source_ids'][index]) \
                    if contract['source_sentences'] else {}
                return wait_caption(desktop, contract['expected'][index], before, seconds=seconds, **literal)
            capture = support.create_render_capture(receipt, output / 'reader-output.wav')
            try:
                with capture:
                    desktop.activate('Activate Readaloud')
                    pause_state(desktop, False)
                    initial = observe_caption(0, baseline)
                    observe_reader_session(receipt, support, reader, report, 'first_play')
                    audio_phase(desktop, report, 'play_first_' + unit, tone=True)
                    report['checks'].append('native Readaloud and exact outer-reader ' + contract['kind'])
                    if row['role'] == 'product':
                        second_text = contract['expected'][1]
                        second = observe_caption(1, baseline, seconds=23)
                        elapsed = (second['perf_counter_ns'] - initial['perf_counter_ns']) / 1e9
                        require(15.7 <= elapsed <= 20.7, 'The automatic caption did not follow the measured 18.2-second source SMIL boundary.')
                        report['automatic_transition'] = dict(status='PASS', kind=contract['kind'], elapsed_seconds=elapsed,
                            expected_seconds=18.2, tolerance_seconds=2.5,
                            first_caption_sha256=sha256(first.encode()).hexdigest(),
                            second_caption_sha256=sha256(second_text.encode()).hexdigest())
                        if contract['source_sentences']:
                            report['automatic_transition']['literal_source_sha256'] = [
                                sha256(item['literal_source']['text'].encode()).hexdigest() for item in (initial, second)]
                        last_index = 1
                        audio_phase(desktop, report, 'automatic_second_' + unit, tone=True)
                    desktop.activate('Pause Readaloud')
                    pause_state(desktop, True)
                    desktop.snapshot('paused')
                    sleep(.3)
                    audio_phase(desktop, report, 'paused_no_authored_tone', tone=False)
                    desktop.activate('Play Readaloud')
                    pause_state(desktop, False)
                    observe_caption(last_index, baseline)
                    observe_reader_session(receipt, support, reader, report, 'resumed')
                    audio_phase(desktop, report, 'resumed_same_' + unit, tone=True)
                    if row['role'] == 'product':
                        desktop.activate('Next Readaloud')
                        observe_caption(2, baseline)
                        audio_phase(desktop, report, 'next_interval_seek', tone=True)
                        desktop.activate('Previous Readaloud')
                        observe_caption(1, baseline)
                        audio_phase(desktop, report, 'previous_interval_seek', tone=True)
                        desktop.activate('Stop Readaloud')
                        desktop.wait(lambda: desktop.find('Activate Readaloud', BUTTON), 'Stop did not return the original native toolbar.')
                        desktop.activate('Navigation')
                        chapter = desktop.wait(lambda: desktop.find('Closing', focused=True)
                                               or desktop.find('Closing (***)', focused=True),
                                               'The original publication chapter is absent from native navigation.')
                        desktop.focus(chapter[0])
                        desktop.key(13)
                        desktop.wait(lambda: desktop.find('Activate Readaloud', BUTTON), 'Chapter navigation did not return to the reader.')
                        wait_chapter_navigation(desktop)
                        desktop.activate('Activate Readaloud')
                        pause_state(desktop, False)
                        observe_caption(2, baseline)
                        audio_phase(desktop, report, 'chapter_navigation', tone=True)
                        last_index = 2
                    prepare_native_close(desktop, report)
                    if report['close_state'] == 'PAUSED_AT_CURRENT_SOURCE':
                        report['persisted_locators'] = [retained_reader_locator(profile, output, 'before_close')]
                    old_hwnd = desktop.hwnd
                    desktop.activate('Close this reading window (back to bookshelf)')
                    desktop.wait(lambda: not any(item['hwnd'] == old_hwnd for item in desktop.windows()),
                                 'The reading window did not close.')
                    if report['close_state'] == 'PAUSED_AT_CURRENT_SOURCE':
                        report['persisted_locators'].append(retained_reader_locator(profile, output, 'after_close'))
                    command = start_owned_process(reader_arguments(executable, profile, title=title),
                                                  env=environment, stdout=log, stderr=log)
                    try:
                        require(command.wait(timeout=20) == 0, 'The documented import-library reopen command failed.')
                    finally:
                        stop_owned_process(command)
                    desktop.wait_window(title)
                    if contract['source_sentences']:
                        _, desktop.book_document = desktop.wait(lambda: desktop.find(title, DOCUMENT),
                            'The reopened EPUB document for literal source observation is unavailable.')
                        require(desktop.book_document['runtime_id'] != desktop.main_document['runtime_id'],
                                'The reopened source and outer reader have the same native identity.')
                    desktop.wait(lambda: desktop.find('Activate Readaloud', BUTTON), 'The saved publication did not reopen.')
                    desktop.snapshot('reopened_saved_publication')
                    if report['close_state'] == 'PAUSED_AT_CURRENT_SOURCE':
                        report['persisted_locators'].append(retained_reader_locator(profile, output, 'after_reopen'))
                    baseline_reopen = {tuple(item['runtime_id']) for _, item in desktop.elements()}
                    desktop.activate('Activate Readaloud')
                    pause_state(desktop, False)
                    observe_caption(last_index, baseline_reopen)
                    audio_phase(desktop, report, 'reopened_saved_position', tone=True)
                    desktop.activate('Stop Readaloud')
                    desktop.wait(lambda: desktop.find('Activate Readaloud', BUTTON), 'Final native Stop did not settle.')
                    desktop.snapshot('final_stopped')
            finally:
                report['capture'] = capture.evidence()
            windows = pcm_windows(output / 'reader-output.wav', report['capture'])
            (output / 'spectral-windows.json').write_text(json.dumps(windows), encoding='utf-8')
            for phase in report['audio_phases']:
                phase['measurement'] = evaluate_phase(windows, phase['start_ns'], phase['end_ns'], tone=phase['tone'])
            if 'close_boundary_pause' in report:
                phase = report['close_boundary_pause']
                phase['measurement'] = evaluate_phase(windows, phase['start_ns'], phase['end_ns'], tone=False)
            report['default_after'] = same_default_endpoint(receipt, nvda.pid)
            report['audio_sessions'] = support.audio_state_support().observe_audio_state(
                receipt['render_capture']['endpoint']['endpoint_id'], reader.pid)
            require(digest(book) == row['sha256'], 'The external reader changed its original publication.')
            report['checks'].extend(['actual recorded authored tone and pause/resume', 'native close/reopen at retained SMIL position',
                                     'original publication bytes unchanged'])
            if row['role'] == 'product':
                report['checks'].extend(['automatic measured ' + contract['kind'] + ' transition', 'native next/previous interval seek',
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
        # Remove the owned external reader first so NVDA can release its live
        # Electron accessibility objects before the existing graceful shutdown.
        # Keep the actual observation before releasing our UIA client as well.
        if desktop is not None:
            report['last_provider_rows'] = desktop.last
            desktop.automation = None
        for process, label in ((reader, 'reader'), (nvda, 'nvda')):
            if process is not None:
                try:
                    if label == 'nvda' and process.poll() is None:
                        observation = {}
                        report['nvda_shutdown'] = observation
                        support.shutdown_owned_nvda(process, support.native_functions(), observation)
                    stop_owned_process(process)
                    report[label + '_family_cleanup'] = 'OWNED_JOB_CLOSED'
                except Exception:
                    report['status'] = 'FAIL'
                    report[label + '_cleanup_error'] = traceback.format_exc()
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
        report['format_capabilities'] = {row['format']: dict(
            source_sentence_captions=('EXECUTED_LITERAL_HIGHLIGHT_WITH_ESCAPED_OUTER_CAPTIONS' if row['format'] == 'epub'
                                     else 'UNSUPPORTED_AUDIO_PART_TEXT_BY_PINNED_READER'),
            native_audio_interval_chapter_and_reopen='EXECUTED', limitations=row['caption_contract']['limitations'])
            for row in report['results'] if row['role'] == 'product'}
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
