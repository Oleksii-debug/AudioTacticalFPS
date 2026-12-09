"""Actual source player keys, NVDA and attributed audio on disposable Windows CI.

The existing reader harness owns runtime admission, the fresh NVDA profile,
passive observer, endpoint capture and cleanup. Only its scenario callback is
temporarily replaced here. No product, synthesizer or audio backend is mocked.
The UI locale is selected independently from the retained Ukrainian NVDA voice.
Physical keyboard use, hearing, devices and human acceptance remain NOT_RUN.
"""
from argparse import ArgumentParser
from array import array
from concurrent.futures import ThreadPoolExecutor
import ctypes
from dataclasses import asdict
from hashlib import sha256
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import struct
import sys
from time import monotonic
import traceback
import wave


CHECKOUT = Path(__file__).resolve().parents[1]
FREQUENCIES = (523, 733, 997, 1423, 1877, 2333)
RATE = 24000
SLOT_SECONDS = .5
TONE_SECONDS = .35
SPEED = 1.25
# Microsoft Windows SDK values; waveOutMessage takes a device ID, not a handle.
# https://learn.microsoft.com/en-us/windows/win32/coreaudio/device-roles-for-legacy-windows-multimedia-applications
# https://microsoft.github.io/windows-docs-rs/doc/windows/Win32/Media/Multimedia/constant.DRV_QUERYFUNCTIONINSTANCEID.html
DRV_QUERYFUNCTIONINSTANCEID = 2065
DRV_QUERYFUNCTIONINSTANCEIDSIZE = 2066

LABELS = {
    'en': {
        'title': 'Independent playback controls',
        'dialog': 'Independent playback controls for the selected recording',
        'prepare': ('Prepare playback copy', 'Prepare playback copy'),
        'play': ('Play prepared copy', 'Play prepared copy'),
        'pause': ('Pause / resume', 'Pause / resume'),
        'seek': ('Go to original position', 'Go to original position'),
        'stop': ('Stop playback', 'Stop playback'),
        'position': 'Original recording position in seconds',
        'status': 'Prepared playback status and source-time qualification',
    },
    'uk': {
        'title': 'Незалежні параметри відтворення',
        'dialog': 'Незалежні параметри відтворення вибраного запису',
        'prepare': ('Підготувати копію для відтворення', 'Підготувати копію для відтворення (R)'),
        'play': ('Відтворити підготовлену копію', 'Відтворити підготовлену копію (P)'),
        'pause': ('Призупинити / продовжити', 'Призупинити / продовжити (A)'),
        'seek': ('Перейти до позиції в оригіналі', 'Перейти до позиції в оригіналі (G)'),
        'stop': ('Зупинити відтворення', 'Зупинити відтворення (S)'),
        'position': 'Позиція в оригінальному записі, секунди',
        'status': 'Стан підготовленого відтворення й точність часу джерела',
    },
}

# The fixed Ukrainian NVDA voice expands this symbol before queued speech.
# Pinned upstream: 4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/locale/uk/symbols.dic
# Native provider names above retain their literal slash and mnemonic suffix.
PAUSE_SPOKEN_CAPTIONS = {
    'en': 'Pause слеш resume',
    'uk': 'Призупинити слеш продовжити (A)',
}

# Independent expectation for this fixture's paused source 12.5 / prepared 10.0
# second position. The production timer must publish it before NVDA focus.
PAUSED_STATUS_TEXT = {
    'en': ('Paused: original 12.5 / 60.0 seconds; prepared 10.0 seconds. '
           'Position: driver_reported; source mapping: estimated_after_time_stretch.'),
    'uk': ('Призупинено: оригінал 12.5 / 60.0 с; підготовлений запис 10.0 с. '
           'Позиція: за даними драйвера; прив’язка до джерела: оцінка після зміни темпу або висоти тону.'),
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def spoken_button_caption(support, rows, after, target_pid, *, caption, name):
    """Keep the shared freshness/owner/name checks and require the whole caption."""
    for row in rows:
        matched = support.spoken([row], after, target_pid, text=caption, name=name)
        if (matched is not None and matched['text']
                and ' '.join(matched['text'][0].split()) == caption):
            return matched
    return None


def wait_native_input(pump, observe, expected, receipt):
    """Await delivered native text and Tab using the caller's existing deadline."""
    receipt.update(expected=expected, before=observe(), after=None, settled=False)

    def settled():
        value = receipt['after'] = observe()
        receipt['settled'] = (value['value'] == expected
                              and value['intended_focus'] is True
                              and value['owned_foreground'] is True)
        return receipt['settled']

    require(pump(settled) and receipt['settled'],
            'Native input did not settle at its exact value and intended owned focus: '
            + json.dumps(receipt, ensure_ascii=False))


def wait_paused_status(pump, observe, expected_text, expected_frame, receipt):
    """Await the real timer's exact native state/value before focus and speech."""
    receipt.update(expected_text=expected_text, expected_frame=expected_frame,
                   before=observe(), after=None, settled=False)

    def settled():
        value = receipt['after'] = observe()
        receipt['settled'] = (value['value'] == expected_text and value['state'] == 'paused'
                              and type(value['frame']) is int and value['frame'] == expected_frame
                              and value['owned_foreground'] is True)
        return receipt['settled']

    require(pump(settled) and receipt['settled'],
            'Paused status did not settle at its exact text, frame and owned foreground: '
            + json.dumps(receipt, ensure_ascii=False))


def load_reader_support():
    path = CHECKOUT / 'scripts/windows_nvda_reader_smoke.py'
    spec = importlib.util.spec_from_file_location('player_owned_reader_support', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    require(Path(module.__file__).resolve() == path, 'Unexpected owned NVDA lifecycle helper.')
    return module


def endpoint_text(raw):
    """The native query reports the byte size including its UTF-16 terminator."""
    require(type(raw) is bytes and 4 <= len(raw) <= 4096 and len(raw) % 2 == 0,
            'Invalid native endpoint string extent.')
    require(raw[-2:] == b'\0\0', 'The native endpoint ID is not terminated.')
    text = raw[:-2].decode('utf-16-le', 'strict')
    require(text and not any(ord(c) < 32 for c in text), 'Invalid native endpoint ID.')
    return text


def select_explicit_device(rows, endpoint_id):
    require(type(endpoint_id) is str and endpoint_id and endpoint_id != 'default',
            'Player acceptance requires an explicit prepared render endpoint.')
    require(type(rows) is list and 0 < len(rows) <= 128,
            'No bounded real WinMM output inventory is available.')
    indices = [row.get('index') for row in rows]
    require(all(type(i) is int and 0 <= i < 128 for i in indices)
            and len(set(indices)) == len(indices), 'WinMM device IDs are invalid or duplicated.')
    matched = [row for row in rows if type(row.get('endpoint_id')) is str
               and row['endpoint_id'].casefold() == endpoint_id.casefold()]
    require(len(matched) == 1, 'The prepared endpoint has no unique WinMM device; no fallback selected.')
    require(bool(matched[0].get('interface')), 'The selected WinMM device has no stable interface.')
    return dict(matched[0])


def observe_raw_winmm(count, query, endpoint_id, *, check=lambda: None):
    """Diagnostic only: no selection, no opening, no raw device strings in the report."""
    from carr_library.audio.playback_devices import (
        DRV_QUERYDEVICEINTERFACE, DRV_QUERYDEVICEINTERFACESIZE,
        MAX_DEVICES, MAX_INTERFACE_BYTES, _text,
    )

    def identity(index, size_command, value_command, maximum, decoder):
        # Endpoint size uses size_t; the older interface query writes ULONG.
        size = (ctypes.c_size_t(0) if size_command == DRV_QUERYFUNCTIONINSTANCEIDSIZE
                else ctypes.c_uint32(0xffffffff))
        check()
        code = int(query(ctypes.c_void_p(index), size_command, ctypes.addressof(size), 0))
        check()
        row = dict(size_result=code, bytes=size.value, value_result=None, fingerprint=None)
        if code != 0:
            return row
        if not 2 <= size.value <= maximum or size.value % 2:
            row['error'] = 'invalid extent'
            return row
        buffer = ctypes.create_string_buffer(size.value)
        ctypes.memset(ctypes.addressof(buffer), 0xff, size.value)
        check()
        code = int(query(ctypes.c_void_p(index), value_command, ctypes.addressof(buffer), size.value))
        check()
        row['value_result'] = code
        if code == 0:
            try:
                value = decoder(buffer.raw)
                if value:
                    row['fingerprint'] = sha256(value.encode('utf-8')).hexdigest()
                    row['matches_owned_endpoint'] = value.casefold() == endpoint_id.casefold()
            except (ValueError, RuntimeError, AssertionError, UnicodeError):
                row['error'] = 'invalid native text'
        return row

    def inventory():
        check()
        total = count()
        check()
        require(type(total) is int and 0 <= total <= MAX_DEVICES, 'Raw WinMM inventory exceeds bound.')
        rows = []
        for index in range(total):
            rows.append(dict(index=index,
                interface=identity(index, DRV_QUERYDEVICEINTERFACESIZE,
                                   DRV_QUERYDEVICEINTERFACE, MAX_INTERFACE_BYTES,
                                   lambda raw: _text(raw, 'diagnostic interface')),
                endpoint=identity(index, DRV_QUERYFUNCTIONINSTANCEIDSIZE,
                                  DRV_QUERYFUNCTIONINSTANCEID, 4096, endpoint_text)))
        check()
        final_total = count()
        check()
        require(total == final_total, 'Raw WinMM inventory changed during observation.')
        return rows

    first, second = inventory(), inventory()
    def duplicates(rows, field):
        fingerprints = [row[field]['fingerprint'] for row in rows if row[field]['fingerprint']]
        return len(fingerprints) - len(set(fingerprints))

    return dict(status='OBSERVED_NOT_ACCEPTED', stable=first == second,
                first=first, second=second,
                duplicate_interfaces=duplicates(first, 'interface'),
                duplicate_endpoints=duplicates(first, 'endpoint'),
                owned_endpoint_matches=sum(row['endpoint'].get('matches_owned_endpoint', False)
                                           for row in first))


def raw_winmm_diagnostic(endpoint_id):
    require(sys.platform == 'win32', 'Raw WinMM observation requires Windows.')
    dll = ctypes.WinDLL('winmm.dll', winmode=0x0800)
    count = dll.waveOutGetNumDevs
    count.argtypes, count.restype = [], ctypes.c_uint
    query = dll.waveOutMessage
    query.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_size_t, ctypes.c_size_t]
    query.restype = ctypes.c_uint32
    deadline = monotonic() + 2.0

    def check():
        require(monotonic() < deadline, 'Raw WinMM observation exceeded its budget.')

    return observe_raw_winmm(count, query, endpoint_id, check=check)


def observe_player_device(endpoint_id, *, receipt=None):
    """Bind the actual player's waveOut inventory to one exact MMDevice endpoint.

    DEVICEINTERFACE identifies the adapter and can be shared by its endpoints.
    FUNCTIONINSTANCEID identifies the endpoint used by the existing WASAPI
    receipt. The separate monitoring/rebind inventory keeps its own guards.
    """
    from carr_library.audio.playback import output_devices
    from carr_library.audio.playback_devices import (
        DRV_QUERYDEVICEINTERFACE, DRV_QUERYDEVICEINTERFACESIZE,
        MAX_ENUMERATION_SECONDS, MAX_INTERFACE_BYTES, _text,
    )
    require(sys.platform == 'win32', 'WinMM endpoint binding requires Windows.')
    receipt = {} if receipt is None else receipt
    receipt.update(inventory=[], verified_inventory=[], observation_passes=0,
                   inventory_api='carr_library.audio.playback.output_devices',
                   api='waveOutMessage DRV_QUERYFUNCTIONINSTANCEID', endpoint_id=endpoint_id)
    dll = ctypes.WinDLL('winmm.dll', winmode=0x0800)
    query = dll.waveOutMessage
    query.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_size_t, ctypes.c_size_t]
    query.restype = ctypes.c_uint32
    deadline = monotonic() + MAX_ENUMERATION_SECONDS

    def check():
        require(monotonic() < deadline, 'WinMM player endpoint discovery exceeded its time budget.')

    def string(index, size_message, text_message, *, size, observed, maximum, decode, allow_empty=False):
        check()
        code = int(query(ctypes.c_void_p(index), size_message, ctypes.addressof(size), 0))
        observed.update(size_result=code, bytes=int(size.value), id_result=None, value=None)
        check()
        if code != 0:
            return observed
        if size.value == 0 and allow_empty:
            observed['value'] = ''
            return observed
        require(2 <= size.value <= maximum and size.value % 2 == 0,
                'WinMM returned an invalid native identity byte count.')
        buffer = ctypes.create_string_buffer(size.value)
        ctypes.memset(ctypes.addressof(buffer), 0xff, size.value)
        check()
        observed['id_result'] = int(query(ctypes.c_void_p(index), text_message,
                                          ctypes.addressof(buffer), size.value))
        check()
        if observed['id_result'] == 0:
            observed['value'] = decode(buffer.raw)
        return observed

    inventories = (receipt['inventory'], receipt['verified_inventory'])
    for rows in inventories:
        check()
        devices = output_devices()
        check()
        require(0 < len(devices) <= 128, 'No bounded real WinMM player inventory is available.')
        for device in devices:
            row = asdict(device)
            row['index'] = row.pop('id')
            require(type(row['index']) is int and 0 <= row['index'] < 128,
                    'WinMM player returned an invalid explicit device ID.')
            row.update(interface=None, endpoint_id=None, interface_query={}, endpoint_query={})
            rows.append(row)
            interface = string(row['index'], DRV_QUERYDEVICEINTERFACESIZE, DRV_QUERYDEVICEINTERFACE,
                               size=ctypes.c_uint32(0xffffffff), observed=row['interface_query'],
                               maximum=MAX_INTERFACE_BYTES, allow_empty=True,
                               decode=lambda raw: _text(raw, 'playback interface'))
            row['interface'] = interface['value']
            endpoint = string(row['index'], DRV_QUERYFUNCTIONINSTANCEIDSIZE, DRV_QUERYFUNCTIONINSTANCEID,
                              # Microsoft's endpoint example receives size_t; this must hold
                              # a full pointer-width write on 64-bit Windows. Zero is invalid.
                              size=ctypes.c_size_t(0), observed=row['endpoint_query'],
                              maximum=4096, decode=endpoint_text)
            row['endpoint_id'] = endpoint['value']
        receipt['observation_passes'] += 1
    require(inventories[0] == inventories[1], 'The complete WinMM player inventory changed during binding.')
    receipt['selected'] = select_explicit_device(inventories[0], endpoint_id)
    return receipt


def synthetic_samples(*, rate=RATE, cycles=20, frequencies=FREQUENCIES):
    """Reproducible six-tone code; its order/timing cannot be proved by NVDA noise."""
    result = array('h')
    slot, active, fade = round(SLOT_SECONDS * rate), round(TONE_SECONDS * rate), round(.01 * rate)
    for _ in range(cycles):
        for frequency in frequencies:
            for index in range(active):
                envelope = min(1.0, index / fade, (active - index - 1) / fade)
                result.append(round(6500 * envelope * math.sin(2 * math.pi * frequency * index / rate)))
            result.extend([0] * (slot - active))
    return result


def write_source(path):
    samples = synthetic_samples()
    if sys.byteorder != 'little':
        samples.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, RATE, len(samples), 'NONE', 'PCM'))
        stream.writeframes(samples.tobytes())
    return dict(frames=len(samples), sample_rate=RATE, channels=1,
                sha256=sha256(path.read_bytes()).hexdigest(), frequencies=list(FREQUENCIES),
                slot_seconds=SLOT_SECONDS, tone_seconds=TONE_SECONDS, cycles=20)


def captured_mono(path, support):
    """Decode the retained capture's actual negotiated PCM/float WAV, bounded."""
    require(path.is_file() and 44 <= path.stat().st_size <= 64 * 1024 * 1024 + 128,
            'Captured player audio is absent or exceeds its bound.')
    raw = path.read_bytes()
    require(raw[:4] == b'RIFF' and raw[8:12] == b'WAVE'
            and struct.unpack_from('<I', raw, 4)[0] + 8 == len(raw),
            'Captured player audio is not a complete RIFF/WAVE.')
    chunks, offset = {}, 12
    while offset < len(raw):
        require(offset + 8 <= len(raw), 'Truncated captured WAV chunk header.')
        kind, length = struct.unpack_from('<4sI', raw, offset)
        start, end = offset + 8, offset + 8 + length
        require(end + length % 2 <= len(raw) and kind not in chunks, 'Invalid captured WAV extent.')
        chunks[kind] = raw[start:end]
        offset = end + length % 2
    require(b'fmt ' in chunks and b'data' in chunks, 'Captured WAV lacks its format or data.')
    descriptor = chunks[b'fmt ']
    if len(descriptor) == 16:
        descriptor += b'\0\0'
    native = support.render_capture_support()._load_script('windows_wasapi_capture')
    fmt = native.MixFormat.parse(descriptor)
    data = chunks[b'data']
    require(len(data) % fmt.block_align == 0, 'Captured PCM ends inside a frame.')
    step = max(1, fmt.sample_rate // 8000)
    samples, width = [], fmt.bits // 8
    for offset in range(0, len(data), fmt.block_align * step):
        word = data[offset:offset + width]
        if fmt.kind == 'float':
            value = struct.unpack('<f' if width == 4 else '<d', word)[0]
        else:
            value = ((word[0] - 128) / 128 if width == 1 else
                     int.from_bytes(word, 'little', signed=True) / (1 << (fmt.bits - 1)))
        require(math.isfinite(value), 'Captured player PCM contains a nonfinite sample.')
        samples.append(value)
    return samples, fmt.sample_rate / step, dict(fmt.record(), analyzed_channel=0, decimation=step)


def match_tone_sequence(samples, sample_rate, *, speed=SPEED):
    """Require two entire correctly ordered tone cycles at their declared pace.

    Each tone must dominate at least four successive 40 ms windows. RMS or any
    nonzero endpoint packet cannot satisfy this content-specific criterion.
    """
    require(type(speed) in (int, float) and math.isfinite(speed) and .25 <= speed <= 4,
            'Invalid declared signature speed.')
    require(4000 <= sample_rate <= 384000 and len(samples) <= sample_rate * 180,
            'Signature analysis is outside its bounded audio extent.')
    count = round(sample_rate * .04)
    kernels = [(tuple(math.cos(2 * math.pi * hz * n / sample_rate) for n in range(count)),
                tuple(math.sin(2 * math.pi * hz * n / sample_rate) for n in range(count)))
               for hz in FREQUENCIES]
    groups = []
    for start in range(0, len(samples) - count + 1, count):
        window = samples[start:start + count]
        require(all(math.isfinite(value) for value in window), 'Nonfinite signature sample.')
        energy = sum(value * value for value in window)
        if energy / count < 1e-5:
            continue
        ratios = [2 * (sum(v * c for v, c in zip(window, real)) ** 2
                       + sum(v * s for v, s in zip(window, imag)) ** 2) / (count * energy)
                  for real, imag in kernels]
        index = max(range(len(ratios)), key=ratios.__getitem__)
        if ratios[index] < .75 or max(r for i, r in enumerate(ratios) if i != index) > .12:
            continue
        when = start / sample_rate
        if groups and groups[-1]['tone'] == index and when - groups[-1]['end'] <= .06:
            groups[-1]['end'] = (start + count) / sample_rate
            groups[-1]['windows'] += 1
            groups[-1]['minimum_tone_ratio'] = min(groups[-1]['minimum_tone_ratio'], ratios[index])
        else:
            groups.append(dict(tone=index, start=when, end=(start + count) / sample_rate,
                               windows=1, minimum_tone_ratio=ratios[index]))
    qualified = [group for group in groups if group['windows'] >= 4]
    expected = list(range(len(FREQUENCIES))) * 2
    match = None
    for start in range(len(qualified) - len(expected) + 1):
        selected = qualified[start:start + len(expected)]
        if [row['tone'] for row in selected] != expected:
            continue
        if all(abs((b['start'] - a['start']) - SLOT_SECONDS / speed) <= .10
               for a, b in zip(selected, selected[1:])):
            match = selected
            break
    require(match is not None, 'WASAPI capture does not contain two complete ordered player tone cycles.')
    return dict(status='PASS', method='ordered-six-frequency-code-two-cycles', cycles=2,
                frequencies=list(FREQUENCIES), speed=speed, analyzed_sample_rate=sample_rate,
                minimum_windows=4, minimum_tone_ratio=.75, maximum_other_tone_ratio=.12,
                slot_tolerance_seconds=.10, matched_groups=match,
                physical_hearing='NOT_RUN', acoustic_quality='NOT_ASSESSED')


def exercise_player(private, events, nvda, native, report, *, support):
    import wx
    from carr_library.application import LibraryApp
    from carr_library.audio.ffmpeg import wav_info
    from carr_library.audio.jobs import file_identity, regular_file
    from carr_library.audio.player import WavePlayer
    from carr_library.audio.runtime import resolve_ffmpeg
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.playback_controls import PlaybackControlsDialog, PlaybackWorkspace

    require(wx.Platform == '__WXMSW__', 'Actual Windows native wx controls are required.')
    gui = wx.App(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    simulator = wx.UIActionSimulator()
    language, labels = report['ui_language'], LABELS[report['ui_language']]
    own_pid, deadline = os.getpid(), monotonic() + 120
    observations, keyboard, failures = [], [], []
    report.update(observed_speech=observations, keyboard_events=keyboard)
    directory = Path(report['output_directory'])
    endpoint = report.get('selected_render_endpoint')
    require(type(endpoint) is dict, 'This player route requires the admitted WASAPI endpoint.')
    # Retain independent raw API observations even when production refuses inventory.
    # The diagnostic cannot grant admission, select a device or bypass any existing gate.
    try:
        report['raw_winmm_identity'] = raw_winmm_diagnostic(endpoint['endpoint_id'])
    except Exception as exc:
        report['raw_winmm_identity'] = dict(status='OBSERVATION_FAILED', error_type=type(exc).__name__)
    binding = report['player_device_binding'] = dict(status='IN_PROGRESS', before={}, after={})
    before_binding = observe_player_device(endpoint['endpoint_id'], receipt=binding['before'])
    selected_device = before_binding['selected']
    original = private / 'Україна — player tone reference.wav'
    report['player_source'] = write_source(original)
    shutil.copyfile(original, directory / 'player-synthetic-source.wav')
    library = LibraryApp(private / 'player-library')
    workspace_id = library.create_workspace('Synthetic player qualification')
    frame = window = None
    player = WavePlayer()
    require(player.native is not None, 'Actual native Windows WavePlayer is unavailable.')
    player.set_playlist([original])
    ffmpeg = resolve_ffmpeg()
    require(ffmpeg is not None, 'Reviewed local FFmpeg preparation is required.')

    def pump(predicate, seconds=10):
        end = min(deadline, monotonic() + seconds)
        while monotonic() < end:
            gui.Yield()
            require(nvda.poll() is None, 'The owned NVDA process stopped during player acceptance.')
            if predicate():
                return True
            wx.MilliSleep(20)
        return False

    def mark():
        rows = support.read_events(events)
        return rows[-1]['sequence'] if rows else 0

    def focused(control):
        current = wx.Window.FindFocus()
        while current is not None:
            if current == control:
                return True
            current = current.GetParent()
        return False

    def press(key, modifiers=wx.MOD_NONE):
        focus = wx.Window.FindFocus()
        owner = wx.GetTopLevelParent(focus) if focus is not None else None
        require(owner is not None and native.GetForegroundWindow() == owner.GetHandle()
                and support.window_pid(native, owner.GetHandle()) == own_pid,
                'The owned foreground window is required for every native keyboard action.')
        accepted = simulator.Char(key, modifiers)
        keyboard.append(dict(key=key, modifiers=modifiers, native_window=int(owner.GetHandle()),
                             wx_accepted=bool(accepted)))
        require(accepted, 'Windows rejected the actual keyboard event.')

    def speech(label, after, text, name, native_text=None, *, caption=None):
        found = None
        def locate():
            nonlocal found
            rows = support.read_events(events)
            if caption is None:
                found = support.spoken(rows, after, own_pid,
                                       text=text, name=name, native_text=native_text)
            else:
                found = spoken_button_caption(support, rows, after, own_pid, caption=caption, name=name)
            return found is not None
        require(pump(locate), 'Actual NVDA did not announce ' + label + ': ' + text)
        observations.append(dict(check=label, sequence=found['sequence'],
                                 focus=found['focus'], text=found['text']))
        if caption is not None:
            observations[-1]['expected_caption'] = caption
        if native_text is not None:
            observations[-1]['expected_native_text'] = native_text
        report['checks'].append(label)

    def focus_button(name, *, activate=True):
        button, (accessible, provider) = window.buttons[name], labels[name]
        require(button.GetName() == accessible and button.GetLabel().replace('&', '') == provider,
                'The production button does not match the independent locale expectation: ' + name)
        require(button.IsEnabled(), 'The real player action is disabled: ' + name)
        before = mark()
        button.SetFocus()
        require(pump(lambda: focused(button)), 'Native focus did not reach player action: ' + name)
        caption = PAUSE_SPOKEN_CAPTIONS[language] if name == 'pause' else None
        speech('NVDA player ' + name, before, caption or accessible, provider, caption=caption)
        if activate:
            press(wx.WXK_SPACE)

    def wait_seconds(seconds):
        end = monotonic() + seconds
        require(pump(lambda: monotonic() >= end, seconds + 1), 'Player observation interval expired.')

    def enter_text(control, text):
        control.SetFocus()
        require(pump(lambda: focused(control)), 'Native editable control did not receive focus.')
        press(ord('A'), wx.MOD_CONTROL)
        require(simulator.Text(text.encode('ascii')), 'Windows refused actual text input.')
        keyboard.append(dict(text=text, wx_accepted=True, native_window=int(control.GetHandle())))

    def committed_input(key, control, expected, next_control):
        receipt = dict(control=control.GetName(), intended_control=next_control.GetName())
        report.setdefault('native_input_commits', {})[key] = receipt

        def observe():
            foreground = int(native.GetForegroundWindow())
            current = wx.Window.FindFocus()
            return dict(value=control.GetValue(), intended_focus=focused(next_control),
                        owned_foreground=(foreground == window.dialog.GetHandle()
                            and support.window_pid(native, foreground) == own_pid),
                        foreground_window=foreground,
                        focused_window=int(current.GetHandle()) if current is not None else None)

        wait_native_input(pump, observe, expected, receipt)

    try:
        frame = DesktopFrame(library, ui_language=language)
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        frame.choice.SetFocus()
        require(pump(lambda: frame.active is not None and frame.active[0] == workspace_id
                     and not frame.working), 'Actual desktop did not open its isolated library.')
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix='player-acceptance') as executor:
            workspace = PlaybackWorkspace(player, original, library_root=library.root, ffmpeg=ffmpeg,
                                          device_id=selected_device['index'])
            window = PlaybackControlsDialog(frame, workspace, executor=executor, language=language)

            def scenario():
                try:
                    require(window.dialog.IsModal() and not frame.IsEnabled()
                            and window.dialog.GetTitle() == labels['title']
                            and window.dialog.GetName() == labels['dialog'],
                            'The actual localized player modal does not own its parent.')
                    enter_text(window.fields['speed'], '1.25')
                    press(wx.WXK_TAB)
                    committed_input('speed', window.fields['speed'], SPEED, window.fields['pitch'])
                    focus_button('prepare')
                    require(pump(lambda: not window.busy and workspace.selection is not None, 25),
                            'Real FFmpeg preparation did not finish: ' + window.status.GetValue())
                    prepared = workspace.selection.prepared
                    info = wav_info(prepared.audio)
                    require((info.frames, info.rate, info.channels) ==
                            (round(report['player_source']['frames'] / SPEED), RATE, 2)
                            and prepared.controls.speed == SPEED and player.status().state == 'stopped',
                            'Prepared PCM geometry or explicit-only playback differs.')
                    shutil.copyfile(prepared.audio, directory / 'player-prepared-copy.wav')
                    report['player_prepared'] = dict(frames=info.frames, sample_rate=info.rate,
                        channels=info.channels, sha256=sha256(prepared.audio.read_bytes()).hexdigest(),
                        source_time_accuracy=prepared.source_time_accuracy, speed=SPEED)
                    raw_stage = Path(prepared._temporary.name)
                    canonical_stage = raw_stage.resolve(strict=True)
                    report['player_prepared_paths'] = dict(
                        raw_stage=str(raw_stage), canonical_stage=str(canonical_stage),
                        stage_same_file=raw_stage.samefile(canonical_stage),
                        raw_stage_identity=list(file_identity(raw_stage.stat())),
                        canonical_stage_identity=list(file_identity(canonical_stage.stat())),
                        prepared_audio=str(prepared.audio),
                        canonical_audio=str(prepared.audio.resolve(strict=True)),
                        prepared_audio_identity=list(file_identity(regular_file(prepared.audio))))
                    report['checks'].append('actual typed speed preparation preserves exact PCM extent')
                    focus_button('play', activate=False)
                    capture = support.create_render_capture(report['nvda_runtime'], directory / 'player-output.wav')
                    try:
                        with capture:
                            press(wx.WXK_SPACE)
                            require(pump(lambda: player.status().state == 'playing'),
                                    'Actual native Play did not start: ' + window.status.GetValue())
                            started = player.status()
                            require(started.device_id == selected_device['index']
                                    and started.device_name == selected_device['name'],
                                    'Actual WavePlayer opened a different output device.')
                            report['player_started'] = started.to_dict()
                            report['player_prepared_paths'].update(
                                player_path=str(player.path),
                                player_audio_identity=list(file_identity(regular_file(player.path))),
                                prepared_equals_player=prepared.audio == player.path)
                            wait_seconds(9)
                    finally:
                        report['player_capture'] = capture.evidence()
                    samples, rate, descriptor = captured_mono(capture.path, support)
                    proof = match_tone_sequence(samples, rate)
                    proof.update(captured_format=descriptor, wav_sha256=sha256(capture.path.read_bytes()).hexdigest(),
                                 endpoint_id=endpoint['endpoint_id'])
                    report['player_signal_match'] = proof
                    report['checks'].append('actual player tone code captured on its exact prepared endpoint')

                    # Observe the actual native button dispatch and the player/UI
                    # state before cleanup can overwrite a transient refusal.
                    # Never invoke the handler or supply an alternate keyboard edge.
                    pause_trace = report['pause_transition'] = dict(events=[], states=[])
                    pause_button = window.buttons['pause']
                    pause_start = monotonic()

                    def pause_snapshot():
                        snapshot = player.status().to_dict()
                        focus = wx.Window.FindFocus()
                        return dict(elapsed_ms=round((monotonic() - pause_start) * 1000),
                                    player=snapshot, ui_status=window.status.GetValue(),
                                    enabled=pause_button.IsEnabled(),
                                    focused=focused(pause_button),
                                    focused_window=int(focus.GetHandle()) if focus is not None else None)

                    def observe_pause_button(event):
                        try:
                            if len(pause_trace['events']) < 8:
                                pause_trace['events'].append(dict(
                                    event_id=event.GetId(), button_id=pause_button.GetId(),
                                    snapshot=pause_snapshot()))
                        finally:
                            event.Skip()  # Continue through the original production binding.

                    pause_button.Bind(wx.EVT_BUTTON, observe_pause_button)
                    try:
                        pause_trace['before'] = pause_snapshot()
                        focus_button('pause')

                        def observed_paused():
                            snapshot = pause_snapshot()
                            states = pause_trace['states']
                            if len(states) < 128 and (not states or
                                    (snapshot['player']['state'], snapshot['player']['error'],
                                     snapshot['ui_status'], snapshot['focused'], snapshot['enabled']) !=
                                    (states[-1]['player']['state'], states[-1]['player']['error'],
                                     states[-1]['ui_status'], states[-1]['focused'], states[-1]['enabled'])):
                                states.append(snapshot)
                            return snapshot['player']['state'] == 'paused'

                        settled = pump(observed_paused)
                        pause_trace['after'] = pause_snapshot()
                        require(settled, 'Actual keyboard Pause did not settle: ' +
                                repr(pause_trace['after']))
                    finally:
                        pause_button.Unbind(wx.EVT_BUTTON, handler=observe_pause_button)
                    paused = player.status().position_frames
                    wait_seconds(.35)
                    require(player.status().position_frames == paused, 'The paused native playhead moved.')
                    report['player_paused'] = player.status().to_dict()
                    report['checks'].append('actual paused WinMM playhead remains fixed')

                    before = mark()
                    window.position.SetFocus()
                    require(window.position.GetName() == labels['position'] and pump(lambda: focused(window.position)),
                            'The source-time input lacks its expected localized focus.')
                    speech('NVDA source-time input', before, labels['position'], labels['position'])
                    typed_position = '12,5' if language == 'uk' else '12.5'
                    enter_text(window.position, typed_position)
                    before = mark()
                    press(wx.WXK_TAB)
                    committed_input('source_time', window.position, typed_position, window.buttons['play'])
                    speech('NVDA Tab reaches Play', before, *labels['play'])
                    before = mark()
                    press(wx.WXK_TAB, wx.MOD_SHIFT)
                    require(pump(lambda: focused(window.position)), 'Actual Shift Tab did not return to source time.')
                    speech('NVDA Shift Tab returns to source time', before, labels['position'], labels['position'])
                    focus_button('seek')
                    target = round(prepared.source_to_audio(12.5) * info.rate)
                    require(pump(lambda: player.status().state == 'paused'
                                 and player.status().position_frames == target),
                            'Actual paused source-time seek did not retain the exact mapped frame.')
                    report['player_seek'] = dict(source_seconds=12.5, expected_prepared_frame=target,
                                                actual=player.status().to_dict())
                    report['checks'].append('keyboard source-time seek retains pause at exact prepared frame')
                    status_receipt = report['player_status_settlement'] = {}
                    expected_status = PAUSED_STATUS_TEXT[language]

                    def observe_paused_status():
                        current = player.status()
                        foreground = int(native.GetForegroundWindow() or 0)
                        return dict(value=window.status.GetValue(), state=current.state,
                            frame=current.position_frames, foreground_window=foreground,
                            owned_foreground=(foreground == window.dialog.GetHandle()
                                and support.window_pid(native, foreground) == own_pid))

                    wait_paused_status(pump, observe_paused_status, expected_status, target, status_receipt)
                    before = mark()
                    window.status.SetFocus()
                    require(window.status.GetName() == labels['status'] and not window.status.IsEditable(),
                            'The production status is not a named readonly native control.')
                    require(pump(lambda: focused(window.status)), 'Player status focus is unavailable.')
                    speech('NVDA exact paused player status', before, labels['status'], labels['status'],
                           expected_status)
                    focus_button('pause')
                    require(pump(lambda: player.status().state == 'playing'
                                 and player.status().position_frames > target),
                            'Actual keyboard Resume did not advance beyond the sought frame.')
                    report['checks'].append('actual keyboard Resume advances the native playhead')
                    focus_button('stop')
                    require(pump(lambda: player.status().state == 'stopped'), 'Actual Stop did not release playback.')
                    report['player_stopped'] = player.status().to_dict()
                    require(workspace.selection is not None and workspace.selection.prepared.ready() == prepared.audio,
                            'Stop lost the checked prepared copy before Close.')
                    report['checks'].append('actual keyboard Stop retains the checked prepared copy')
                    press(wx.WXK_ESCAPE)
                except BaseException:
                    failures.append(traceback.format_exc())
                    # Preserve the live refusal/status before Close releases
                    # the prepared file and destroys its native controls.
                    try:
                        selected = workspace.selection
                        report['player_failure_state'] = dict(
                            native_status=player.status().to_dict(),
                            status_text=window.status.GetValue(),
                            player_path=str(player.path) if player.path is not None else None,
                            prepared_audio=str(selected.prepared.audio) if selected is not None else None,
                            prepared_raw_stage=(selected.prepared._temporary.name
                                if selected is not None and selected.prepared._temporary is not None else None))
                    except BaseException as diagnostic_error:
                        report['player_failure_state_error'] = type(diagnostic_error).__name__
                    window.close()

            wx.CallLater(250, scenario)
            window.show()
            require(not failures, '\n'.join(failures))
            require(window.closed and workspace.closed and frame.IsEnabled()
                    and player.playlist == (original.resolve(),) and player.status().state == 'stopped',
                    'Actual Escape/Close did not restore the stopped original playlist and parent.')
            require(sha256(original.read_bytes()).hexdigest() == report['player_source']['sha256'],
                    'The native player route changed original source bytes.')
            report['checks'].extend(['actual Escape restores stopped original playlist and native parent',
                                     'original recording remains byte-identical'])
            report['player_original_unchanged'] = True
        after_binding = observe_player_device(endpoint['endpoint_id'], receipt=binding['after'])
        require(before_binding == after_binding, 'The WinMM endpoint binding changed during playback.')
        binding['status'] = 'PASS'
        report['product_module_sha256'] = support.module_origins(report['mode'], required_modules=(
            'bootstrap', 'carr_library.application', 'carr_library.ui.desktop_app',
            'carr_library.audio.player', 'carr_library.audio.playback',
            'carr_library.ui.playback_controls', 'carr_library.audio.playback_processing'))
    finally:
        if window is not None and not window.closed:
            window.close()
            pump(lambda: window.closed, 10)
        player.close()
        if frame is not None:
            hwnd = frame.GetHandle()
            frame.Close()
            require(pump(lambda: not native.IsWindow(hwnd)), 'Actual desktop Close retained its owned window.')
        del activation


def run_owned(args, report, *, support=None):
    support = load_reader_support() if support is None else support
    original = support.exercise_reader
    report['lifecycle_reuse'] = 'windows_nvda_reader_smoke.run; only the private scenario hook is replaced'
    report['nvda_voice_scope'] = 'fixed Ukrainian eSpeak; UI locale is independently selected'
    try:
        support.exercise_reader = lambda *values: exercise_player(*values, support=support)
        support.run(args, report)
    finally:
        support.exercise_reader = original


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--nvda-receipt', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--mode', choices=('source',), required=True)
    parser.add_argument('--require-uninstalled', action='store_true')
    parser.add_argument('--ui-language', choices=('en', 'uk'), required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args(argv)
    args.report = args.report.resolve()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    report = dict(status='FAIL', source_commit=args.source_commit, mode=args.mode, checks=[],
        ui_language=args.ui_language, output_directory=str(args.report.parent),
        automated_nvda='NOT_RUN', manual_nvda='NOT_RUN', physical_keyboard='NOT_RUN',
        physical_hearing='NOT_RUN', physical_device_acceptance='NOT_RUN', language_quality='NOT_RUN',
        scenario='real prepared player via native keys, passive NVDA and matched endpoint PCM')
    try:
        run_owned(args, report)
    except Exception:
        report.update(status='FAIL', error=traceback.format_exc())
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
