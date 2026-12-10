"""D04-B: actual owned Windows input, retained edits, mix and playback.

Qualification only. RecordingService discovers and captures the real signed
fixture without input substitution. Native topology and WaveInID bind its exact
DirectShow moniker to the owned capture endpoint. No default device, display-name
fallback, privacy setting change or physical claim.

Primary contracts:
https://learn.microsoft.com/windows/win32/directshow/selecting-a-capture-device
https://learn.microsoft.com/windows/win32/coreaudio/endpoint-id-strings
https://learn.microsoft.com/windows/win32/coreaudio/device-roles-for-legacy-windows-multimedia-applications
FFmpeg dshow.c 74e4393595cf2b5857f0da925c4e0dd74ea306e5,
blob 6e9730485003235d7f5ffef536e74d610c77250b (moniker ':' -> '_').
"""
from __future__ import annotations

import argparse
from array import array
import ctypes as C
from dataclasses import asdict, replace
from hashlib import file_digest, sha256
import importlib.metadata
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
from time import monotonic, sleep
import traceback
import wave

HERE = Path(__file__).resolve().parent
CHECKOUT = HERE.parent
sys.path[:0] = [str(CHECKOUT / 'src'), str(CHECKOUT), str(HERE)]

import windows_render_endpoints as topology
import windows_nvda_player_smoke as tones

RATE = 24000
SEGMENT_SECONDS = 9
MAX_AUDIO_BYTES = 32 * 1024**2


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def digest(path):
    with Path(path).open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def save(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2,
                                    allow_nan=False) + '\n', encoding='utf-8')


def wait_for(predicate, *, timeout=10.0, label='native state'):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        ready = predicate()
        require(monotonic() < deadline, label + ' arrived after its deadline.')
        if ready:
            return ready
        sleep(.02)
    raise TimeoutError(label + ' did not arrive within its fixed allowance.')


def _native_worker(operation, *, timeout=10.0):
    """One COM owner with an outer bound; late results are never admitted."""
    require(sys.platform == 'win32' and C.sizeof(C.c_void_p) == 8,
            'Actual 64-bit Windows is required.')
    require(C.sizeof(topology._GUID) == 16 and C.sizeof(topology._PropertyKey) == 20
            and C.sizeof(topology._PropVariant) == 24 and topology._PropVariant.value.offset == 8,
            'The native property ABI differs from the accepted x64 layout.')
    result, started = {}, monotonic()
    def run():
        try:
            result['value'] = operation()
        except BaseException as error:
            result['error'] = error
        finally:
            result['finished'] = monotonic()
    worker = threading.Thread(target=run, daemon=True, name='res04-native-inventory')
    worker.start()
    worker.join(timeout + topology.CLEANUP_WAIT_SECONDS)
    require(not worker.is_alive(), 'Owned native inventory cleanup remains pending; stop this probe.')
    if 'error' in result:
        raise result['error']
    require(result.get('finished', float('inf')) < started + timeout,
            'Native inventory completed after its fixed deadline.')
    return result['value']


class CaptureTopology(topology._Native):
    """The existing read-only topology owner with explicit eCapture flow."""
    def row(self, enumerator, device):
        T = topology
        state = self.state(device)
        endpoint_id = self.string('IMMDevice.GetId',
            lambda out: self.call(device, 5, [C.POINTER(T.PVOID)], out))
        with self.pointer('IMMEndpoint.QueryInterface',
                lambda out: self.call(device, 0, [C.POINTER(T._GUID), C.POINTER(T.PVOID)],
                                      C.byref(T.IID_ENDPOINT), out)) as endpoint:
            flow = T.HRESULT()
            T._hr(self.call(endpoint, 3, [C.POINTER(T.HRESULT)], C.byref(flow)), 'GetDataFlow')
            require(flow.value == 1, 'The input endpoint is not eCapture.')
        with self.pointer('IMMDevice.Activate(IDeviceTopology)',
                lambda out: self.call(device, 3, [C.POINTER(T._GUID), T.DWORD, T.PVOID, C.POINTER(T.PVOID)],
                                      C.byref(T.IID_TOPOLOGY), 23, None, out)) as graph:
            count = T.DWORD()
            T._hr(self.call(graph, 3, [C.POINTER(T.DWORD)], C.byref(count)), 'GetConnectorCount')
            require(count.value == 1, 'The capture endpoint needs its single native connector.')
            with self.pointer('GetConnector',
                    lambda out: self.call(graph, 4, [T.DWORD, C.POINTER(T.PVOID)], 0, out)) as connector:
                adapter_id = self.string('GetDeviceIdConnectedTo',
                    lambda out: self.call(connector, 10, [C.POINTER(T.PVOID)], out))
        with self.pointer('GetDevice(adapter)',
                lambda out: self.call(enumerator, 5, [C.c_wchar_p, C.POINTER(T.PVOID)], adapter_id, out)) as adapter:
            require(self.string('Adapter.GetId', lambda out: self.call(adapter, 5,
                    [C.POINTER(T.PVOID)], out)) == adapter_id, 'Capture adapter changed identity.')
            with self.pointer('Adapter.OpenPropertyStore',
                    lambda out: self.call(adapter, 4, [T.DWORD, C.POINTER(T.PVOID)], 0, out)) as properties:
                instance = self.instance_id(properties)
        require(self.state(device) == state, 'Capture endpoint changed state.')
        return dict(endpoint_id=endpoint_id, adapter_device_id=adapter_id,
                    adapter_instance_id=instance, data_flow='eCapture', state=state, connector_count=1)

    def snapshot(self, enumerator):
        T, rows = topology, []
        with self.pointer('EnumAudioEndpoints(eCapture)',
                lambda out: self.call(enumerator, 3, [T.HRESULT, T.DWORD, C.POINTER(T.PVOID)], 1, 1, out)) as collection:
            count = T.DWORD()
            T._hr(self.call(collection, 3, [C.POINTER(T.DWORD)], C.byref(count)), 'GetCount')
            require(count.value <= T.MAX_ENDPOINTS, 'Capture inventory exceeds its finite bound.')
            for index in range(count.value):
                with self.pointer('Collection.Item',
                        lambda out: self.call(collection, 4, [T.DWORD, C.POINTER(T.PVOID)], index, out)) as device:
                    rows.append(self.row(enumerator, device))
        require(len({row['endpoint_id'] for row in rows}) == len(rows), 'Duplicate capture endpoints.')
        return sorted(rows, key=lambda row: row['endpoint_id'])


class _Record(C.Structure):
    _fields_ = [('record', C.c_void_p), ('info', C.c_void_p)]


class _VariantValue(C.Union):
    _fields_ = [('integer', C.c_int32), ('number', C.c_double), ('record', _Record)]


class _Variant(C.Structure):
    _fields_ = [('vt', C.c_uint16), ('reserved', C.c_uint16 * 3), ('value', _VariantValue)]


class AudioMonikers(topology._Native):
    def observe(self):
        T = topology
        require(C.sizeof(_Variant) == 24 and _Variant.value.offset == 8,
                'Unexpected x64 VARIANT layout.')
        self.library.CreateBindCtx.argtypes = [T.DWORD, C.POINTER(T.PVOID)]
        self.library.CreateBindCtx.restype = T.HRESULT
        automation = C.WinDLL('oleaut32.dll', winmode=0x0800)
        automation.VariantClear.argtypes = [C.POINTER(_Variant)]
        automation.VariantClear.restype = T.HRESULT
        clsid = T._GUID.parse('62be5d10-60eb-11d0-bd3b-00a0c911ce86')
        iid = T._GUID.parse('29840822-5b84-11d0-bd3b-00a0c911ce86')
        category = T._GUID.parse('33d9a762-90c8-11d0-bd43-00a0c911ce86')
        bag_iid = T._GUID.parse('55272a00-42cb-11ce-8135-00aa004bb851')
        initialized, primary = False, None
        try:
            self.check()
            code = self.library.CoInitializeEx(None, 0)
            initialized = code >= 0
            T._hr(code, 'CoInitializeEx')
            with self.pointer('CoCreateInstance(SystemDeviceEnum)',
                    lambda out: self.library.CoCreateInstance(C.byref(clsid), None, 1,
                                                                C.byref(iid), out)) as devices:
                first = self._rows(devices, category, bag_iid, automation)
                second = self._rows(devices, category, bag_iid, automation)
                require(first == second, 'DirectShow audio monikers changed between observations.')
                return first
        except BaseException as error:
            primary = error
            raise
        finally:
            if initialized:
                T._cleanup(primary, 'DirectShow COM cleanup', self.library.CoUninitialize)

    def _rows(self, devices, category, bag_iid, automation):
        T, rows = topology, []
        with self.pointer('CreateClassEnumerator(AudioInput)',
                lambda out: self.call(devices, 3, [C.POINTER(T._GUID), C.POINTER(T.PVOID), T.DWORD],
                                      C.byref(category), out, 0)) as iterator:
            with self.pointer('CreateBindCtx', lambda out: self.library.CreateBindCtx(0, out)) as context:
                for _ in range(129):
                    moniker, fetched, primary = T.PVOID(), T.DWORD(), None
                    try:
                        code = self.call(iterator, 3, [T.DWORD, C.POINTER(T.PVOID), C.POINTER(T.DWORD)],
                                         1, C.byref(moniker), C.byref(fetched))
                        T._hr(code, 'IEnumMoniker.Next')
                        if code == 1:
                            require(fetched.value == 0 and not moniker.value, 'Incomplete native moniker enumeration.')
                            break
                        require(code == 0 and fetched.value == 1 and moniker.value,
                                'A native audio moniker is missing.')
                        require(len(rows) < 128, 'DirectShow inventory exceeds its finite bound.')
                        name = self.string('IMoniker.GetDisplayName',
                            lambda out: self.call(moniker, 20, [T.PVOID, T.PVOID, C.POINTER(T.PVOID)],
                                                  context, None, out))
                        with self.pointer('IMoniker.BindToStorage(IPropertyBag)',
                                lambda out: self.call(moniker, 9,
                                    [T.PVOID, T.PVOID, C.POINTER(T._GUID), C.POINTER(T.PVOID)],
                                    None, None, C.byref(bag_iid), out)) as bag:
                            value, value_error = _Variant(), None
                            try:
                                read = self.call(bag, 3, [C.c_wchar_p, C.POINTER(_Variant), T.PVOID],
                                                 'WaveInID', C.byref(value), None)
                                index = None
                                if read >= 0:
                                    require(value.vt == 3 and 0 <= value.value.integer < 128,
                                            'WaveInID must be one bounded native VT_I4 device ID.')
                                    index = value.value.integer
                                rows.append(dict(moniker=name, alternative=name.replace(':', '_'),
                                                 wave_in_id=index, property_hresult=read))
                            except BaseException as error:
                                value_error = error
                                raise
                            finally:
                                T._cleanup(value_error, 'WaveInID VARIANT cleanup', lambda:
                                    T._hr(automation.VariantClear(C.byref(value)), 'VariantClear'))
                    except BaseException as error:
                        primary = error
                        raise
                    finally:
                        if moniker.value:
                            T._cleanup(primary, 'Moniker release', lambda: self.release(moniker))
                else:
                    raise AssertionError('The audio moniker inventory did not terminate.')
        require(len({row['alternative'] for row in rows}) == len(rows), 'Ambiguous DirectShow alternative names.')
        return sorted(rows, key=lambda row: row['alternative'])


def capture_endpoints():
    return _native_worker(lambda: CaptureTopology(topology._system_library()).observe())


def wave_inputs():
    from carr_library.audio import windows_recording as native
    library, deadline = native._api(), monotonic() + 10
    def check():
        require(monotonic() < deadline, 'waveIn endpoint discovery exceeded its fixed deadline.')
        return False
    def snapshot():
        rows = []
        for interface, (index, name) in native._devices(library, check).items():
            size = C.c_size_t()
            check()
            code = library.waveInMessage(index, tones.DRV_QUERYFUNCTIONINSTANCEIDSIZE, C.addressof(size), 0)
            check()
            require(code == 0 and 4 <= size.value <= 4096 and size.value % 2 == 0,
                    'waveIn endpoint size is unavailable or invalid.')
            buffer = C.create_string_buffer(size.value)
            C.memset(C.addressof(buffer), 0xff, size.value)
            code = library.waveInMessage(index, tones.DRV_QUERYFUNCTIONINSTANCEID,
                                         C.addressof(buffer), size.value)
            check()
            require(code == 0, 'waveIn endpoint query failed.')
            rows.append(dict(index=index, interface=interface, name=name,
                             endpoint_id=tones.endpoint_text(buffer.raw)))
        return sorted(rows, key=lambda row: row['index'])
    first, second = snapshot(), snapshot()
    require(first == second, 'waveIn endpoint inventory changed between observations.')
    return first


def select_input(devices, endpoints, inputs, monikers, adapter):
    owned = [row for row in endpoints if row['adapter_instance_id'] == adapter
             and row['data_flow'] == 'eCapture' and row['state'] == 1 and row['connector_count'] == 1]
    require(len(owned) == 1, 'Exactly one active capture endpoint must belong to the complete owned adapter.')
    endpoint = owned[0]
    matches = [row for row in inputs if row['endpoint_id'].casefold() == endpoint['endpoint_id'].casefold()]
    require(len(matches) == 1, 'Exactly one waveIn endpoint must match the owned capture endpoint.')
    wave_input = matches[0]
    allowed = [row for row in monikers if row['wave_in_id'] == wave_input['index']]
    selected = [device for device in devices if
        device.backend == 'winmm' and device.alternative == wave_input['interface'] or
        device.backend == 'dshow' and any(device.alternative == row['alternative'] for row in allowed)]
    require(len(selected) == 1, 'The ordinary RecordingService inventory has no unique owned native input.')
    return selected[0], dict(capture_endpoint=endpoint, wave_input=wave_input,
                            matched_moniker=next((row for row in allowed
                                if row['alternative'] == selected[0].alternative), None),
                            selected=asdict(selected[0]))


def observe_input(service, adapter):
    devices = service.devices()
    endpoints, inputs = capture_endpoints(), wave_inputs()
    monikers = (_native_worker(lambda: AudioMonikers(topology._system_library()).observe())
                if any(device.backend == 'dshow' for device in devices) else [])
    selected, binding = select_input(devices, endpoints, inputs, monikers, adapter)
    binding.update(observation_passes=2, endpoints=endpoints, wave_inputs=inputs,
                   monikers=monikers, product_inventory=[asdict(device) for device in devices])
    return selected, binding


def pcm(path):
    path = Path(path)
    require(path.is_file() and 44 <= path.stat().st_size <= MAX_AUDIO_BYTES,
            'Retained PCM is absent or exceeds its finite extent.')
    with wave.open(str(path), 'rb') as stream:
        require(stream.getsampwidth() == 2 and stream.getcomptype() == 'NONE', 'Expected ordinary PCM16.')
        count, channels, rate = stream.getnframes(), stream.getnchannels(), stream.getframerate()
        data = stream.readframes(count)
        require(len(data) == count * channels * 2 and not stream.readframes(1), 'Incomplete PCM extent.')
    return dict(frames=count, channels=channels, sample_rate=rate, sample_width=2), data


def validate_take(record, *, tones_required=True):
    path = Path(record['path'])
    geometry, raw = pcm(path)
    require(geometry == dict(frames=record['audio']['frames'], channels=1, sample_rate=RATE, sample_width=2)
            and digest(path) == record['audio']['sha256']
            and path.stat().st_size == record['audio']['size_bytes'], 'Retained take geometry/hash differs.')
    require(record['completion'] == 'stopped' and len(record['segments']) == 2,
            'The capture must retain exactly two paused/resumed segments and stop explicitly.')
    require([part['ended_by'] for part in record['segments']] == ['paused', 'stopped'],
            'The segment stop/pause history differs.')
    cursor, rows = 0, []
    for part in record['segments']:
        require(part['start_frame'] == cursor and part['frames'] >= SEGMENT_SECONDS * RATE,
                'The retained capture segment is non-contiguous or shorter than the fixture.')
        selected = raw[cursor * 2:(cursor + part['frames']) * 2]
        require(sha256(selected).hexdigest() == part['pcm_sha256'] and any(selected),
                'The retained joined PCM does not match the capture segment.')
        row = dict(part)
        if tones_required:
            values = array('h', selected)
            if sys.byteorder != 'little':
                values.byteswap()
            row['signal'] = tones.match_tone_sequence([v / 32768 for v in values[::3]], RATE / 3, speed=1.0)
        rows.append(row)
        cursor += part['frames']
    require(cursor == geometry['frames'], 'The final capture contains unaccounted samples.')
    return dict(status='PASS', geometry=geometry, wav_sha256=digest(path),
                pcm_sha256=sha256(raw).hexdigest(), segments=rows)


def no_leases(broker):
    snapshot = broker.snapshot()
    require(not snapshot['leases'] and not snapshot['exclusive_devices'], 'A native operation retained resource leases.')
    return snapshot


def capture_take(service, selected, report):
    from carr_library.audio.recording import RecordingOptions
    stop, cancel, pause = threading.Event(), threading.Event(), threading.Event()
    outcomes, notices, progress, primary = {}, [], [], None
    options = RecordingOptions(max_seconds=60, sample_rate=RATE, channels=1, max_bytes=MAX_AUDIO_BYTES)
    def record():
        try:
            outcomes['record'] = service.capture(selected.id, title='Реальний нативний запис Ω', options=options,
                stop_requested=stop.is_set, cancelled=cancel.is_set, pause_requested=pause.is_set,
                state_changed=lambda state: notices.append(asdict(state)), progress=progress.append)
        except BaseException as error:
            outcomes['error'] = error
    worker = threading.Thread(target=record, name='res04-recording-service')
    def ready(predicate):
        if 'error' in outcomes:
            raise outcomes['error']
        require(worker.is_alive(), 'Recording ended before the requested native control.')
        return predicate()
    worker.start()
    try:
        wait_for(lambda: ready(lambda: progress and progress[-1] >= SEGMENT_SECONDS),
                 timeout=25, label='first actual input segment')
        pause.set()
        wait_for(lambda: ready(lambda: notices and notices[-1]['state'] == 'paused'), label='settled native pause')
        held = notices[-1].copy()
        require(held['frames'] >= SEGMENT_SECONDS * RATE and held['segments'] == 1, 'Pause acknowledged wrong frames.')
        sleep(.3)
        require(notices[-1] == held and progress[-1] == held['frames'] / RATE,
                'Paused native input added PCM or changed state.')
        report['paused'] = dict(state=held, stable_seconds=.3)
        pause.clear()
        wait_for(lambda: ready(lambda: progress and progress[-1] >= held['frames'] / RATE + SEGMENT_SECONDS),
                 timeout=25, label='resumed actual input segment')
        stop.set()
        worker.join(10)
        require(not worker.is_alive(), 'Recording Stop did not release its actual input within the fixed bound.')
        if 'error' in outcomes:
            raise outcomes['error']
        require('record' in outcomes, 'No actual retained recording was returned.')
        phases = [row['state'] for row in notices]
        require(phases.count('recording') == 2 and phases.count('paused') == 1
                and phases[-1] == 'finalizing'
                and phases.index('recording') < phases.index('paused')
                < len(phases) - 1 - phases[::-1].index('recording'),
                'Actual input did not acknowledge recording, pause, resume, and finalization in order.')
        report.update(states=notices, progress_seconds=progress, worker_cleanup='JOINED',
                      record=outcomes['record'], options=asdict(options))
        return outcomes['record']
    except BaseException as error:
        primary = error
        raise
    finally:
        cancel.set()
        pause.clear()
        worker.join(10)
        report.update(states=notices, progress_seconds=progress, worker_alive=worker.is_alive())
        if worker.is_alive():
            if primary is not None:
                primary.add_note('The owned input worker remains alive after cleanup.')
            else:
                raise RuntimeError('The owned input worker remains alive after cleanup.')


def cancellation(service, selected, report):
    from carr_library.audio.capture_types import AudioCancelled
    from carr_library.audio.recording import RecordingOptions
    before = {path.name: digest(path) for path in service.root.iterdir() if path.suffix in ('.wav', '.json')}
    event, progress, outcomes, primary = threading.Event(), [], {}, None
    def observe(seconds):
        progress.append(seconds)
        if seconds >= .25:
            event.set()
    def record():
        try:
            outcomes['unexpected'] = service.capture(selected.id, title='Скасований дубль',
                options=RecordingOptions(max_seconds=60, sample_rate=RATE, channels=1, max_bytes=MAX_AUDIO_BYTES),
                cancelled=event.is_set, pause_requested=lambda: False, progress=observe)
        except BaseException as error:
            outcomes['error'] = error
    worker = threading.Thread(target=record, name='res04-cancelled-input')
    worker.start()
    try:
        worker.join(15)
        require(not worker.is_alive(), 'Actual cancellation did not settle within the fixed allowance.')
        require(progress and progress[-1] >= .25 and isinstance(outcomes.get('error'), AudioCancelled),
                'Cancellation did not occur after actual input PCM progress.')
        after = {path.name: digest(path) for path in service.root.iterdir() if path.suffix in ('.wav', '.json')}
        require(before == after, 'Cancelled native capture published a take or changed the previous original.')
        require(not any(path.name.startswith('.pending-recording-') for path in service.root.iterdir()),
                'Cancelled native capture retained unfinished staging.')
        report.update(status='PASS', progress_seconds=progress, before=before, after=after,
                      exception=type(outcomes['error']).__name__, worker_cleanup='JOINED')
    except BaseException as error:
        primary = error
        raise
    finally:
        event.set()
        worker.join(10)
        report['worker_alive'] = worker.is_alive()
        if worker.is_alive():
            if primary is not None:
                primary.add_note('Cancelled capture worker did not retire.')
            else:
                raise RuntimeError('Cancelled capture worker did not retire.')


def verify_mix(result, *, rate=RATE):
    output = Path(result['output'])
    master, samples = pcm(output)
    require(master == dict(frames=10 * rate, channels=2, sample_rate=rate, sample_width=2),
            'Mixed output changed its declared frame geometry.')
    directory = output.parent
    stems = {label.split(' (')[0]: directory / name for name, label in result['stem_labels'].items()}
    require(set(stems) == {'Clip track: sfx', 'Clip track: microphone'}, 'The mixed output needs exactly two foreground stems.')
    left, right = pcm(stems['Clip track: microphone']), pcm(stems['Clip track: sfx'])
    require(left[0] == right[0] == master, 'Foreground stem geometry differs from the master.')
    arrays = [array('h', raw) for raw in (samples, left[1], right[1])]
    if sys.byteorder != 'little':
        for data in arrays:
            data.byteswap()
    mixed, one, two = arrays
    require(any(one) and any(two), 'Both actual foreground tracks must contribute nonzero samples.')
    summed = [a + b for a, b in zip(one, two)]
    require(max(abs(value) for value in summed) < .95 * 32768, 'Fixture reached the existing limiter; linear oracle invalid.')
    gain = 10 ** (-3 / 20)
    errors = [abs(actual - expected * gain) for actual, expected in zip(mixed, summed)]
    require(max(errors) <= 1.0, 'The actual master is not the measured sum of both stems under -3dB gain.')
    return dict(status='PASS', frames=master['frames'], samples=len(mixed),
                channels=2, sample_rate=rate, gain_db=-3, maximum_pcm_error=max(errors),
                both_tracks_nonzero=True, limiter_active=False, master_sha256=digest(output),
                stems={label: dict(sha256=digest(path), path=str(path)) for label, path in stems.items()})


def edit_and_mix(take, project, *, ffmpeg, broker):
    from carr_library.audio.clips import ClipEditor
    from carr_library.audio.production import render_project
    from carr_library.audio.models import ProductionPlan
    project = Path(project)
    project.mkdir()
    original = digest(take)
    script = '[output sample_rate=24000]\n[master-effect gain gain_db=-3]\n# Запис Ω\n[duration 10]\n'
    edits = []
    for track, gain in (('microphone', -9), ('sfx', -15)):
        editor = ClipEditor(script, project)
        added = editor.apply(dict(action='add', scene_id=editor.plan.scenes[0].id,
            source=take, source_sha256=original, values=dict(track=track, duration=9.25, title='Recorded ' + track)))
        editor = ClipEditor(added['script'], project)
        changed = editor.apply(dict(action='edit', clip_id=added['clip_id'],
            values=dict(trim_start=.125, duration=9, gain_db=gain)))
        script = changed['script']
        edits.append(dict(clip_id=added['clip_id'], track=track, gain_db=gain, trim_start=.125, duration=9))
    plan = replace(ClipEditor(script, project).plan, disk_budget_bytes=256 * 1024**2)
    save(project / 'qualified-plan.json', plan.to_dict())
    reopened = ProductionPlan.from_dict(json.loads((project / 'qualified-plan.json').read_text(encoding='utf-8')))
    require(reopened == plan and digest(take) == original, 'Edit/save/reopen changed the plan or original recorded input.')
    first = render_project(reopened, project, engine=None, ffmpeg=ffmpeg, broker=broker)
    require(first['status'] == 'complete', 'Actual WAV production did not complete.')
    linear = verify_mix(first)
    second = render_project(reopened, project, engine=None, ffmpeg=ffmpeg, broker=broker)
    require(second == first, 'Reopened complete production did not reuse its same retained receipt.')
    encoded = render_project(replace(reopened, output_format='mp3'), project,
                             engine=None, ffmpeg=ffmpeg, broker=broker)
    require(encoded['status'] == 'complete' and Path(encoded['output']).suffix == '.mp3'
            and Path(encoded['output']).stat().st_size > 0, 'Actual MP3 production did not complete.')
    require(digest(Path(encoded['output']).parent / 'master.wav') == digest(first['output']),
            'The MP3 export changed the retained PCM master.')
    require(digest(take) == original, 'Editing or exporting changed the actual saved take.')
    return dict(status='PASS', edits=edits, plan_sha256=digest(project / 'qualified-plan.json'),
                original_sha256=original, wav=first, mp3=encoded, measured_mix=linear,
                original_unchanged=True, restored_plan=True, retained_production_reopen=True,
                leases=no_leases(broker))


def permissions():
    import winreg
    records = []
    paths = (r'SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone',
             r'SOFTWARE\Policies\Microsoft\Windows\AppPrivacy')
    for hive, label in ((winreg.HKEY_CURRENT_USER, 'HKCU'), (winreg.HKEY_LOCAL_MACHINE, 'HKLM')):
        for path in paths:
            row = dict(hive=label, path=path, values={})
            try:
                with winreg.OpenKey(hive, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
                    for name in ('Value', 'LetAppsAccessMicrophone'):
                        try:
                            value, kind = winreg.QueryValueEx(key, name)
                            row['values'][name] = dict(value=value, kind=kind)
                        except FileNotFoundError:
                            pass
                row['status'] = 'OBSERVED_READ_ONLY'
            except FileNotFoundError:
                row['status'] = 'ABSENT'
            records.append(row)
    return records


def verify_microphone_policy(before, report):
    """Retain read-only observations before enforcing the unchanged-policy gate."""
    after = permissions()
    previous = {(row['hive'], row['path']): row for row in before}
    current = {(row['hive'], row['path']): row for row in after}
    changes = []
    for hive, path in sorted(previous.keys() | current.keys()):
        old, new = previous.get((hive, path)), current.get((hive, path))
        if old is None or new is None:
            changes.append(dict(hive=hive, path=path, field='entry', before=old, after=new))
            continue
        if old['status'] != new['status']:
            changes.append(dict(hive=hive, path=path, field='status',
                                before=old['status'], after=new['status']))
        for name in sorted(old['values'].keys() | new['values'].keys()):
            old_value = dict(present=name in old['values'], value=old['values'].get(name))
            new_value = dict(present=name in new['values'], value=new['values'].get(name))
            if old_value != new_value:
                changes.append(dict(hive=hive, path=path, field='values.' + name,
                                    before=old_value, after=new_value))
    result = dict(status='UNCHANGED' if after == before else 'CHANGED',
                  before=before, observed=after, changes=changes,
                  policy_changes='NOT_RUN', observation='READ_ONLY',
                  change_attribution='NOT_ESTABLISHED')
    # cleanup_steps records errors separately. Store these bytes first so a
    # strict failure cannot discard the evidence explaining the mismatch.
    report['microphone_policy'] = result
    require(after == before, 'Microphone policy snapshot changed; read-only before/after observations retained.')
    return result


def source_identity(expected):
    actual = subprocess.check_output(['git', '--no-replace-objects', 'rev-parse', 'HEAD'],
                                     cwd=CHECKOUT, text=True, timeout=10).strip()
    require(actual == expected and re.fullmatch('[0-9a-f]{40}', expected), 'Wrong source commit.')
    tree = subprocess.check_output(['git', 'rev-parse', 'HEAD:carr-library/src'],
                                   cwd=CHECKOUT, text=True, timeout=10).strip()
    require(not list(importlib.metadata.distributions(name='universal-research-library')), 'Application unexpectedly installed.')
    subprocess.run(['git', 'diff', '--quiet', 'HEAD', '--', 'src', 'scripts', '../.github/workflows'],
                   cwd=CHECKOUT, check=True, timeout=10)
    modules = {}
    for name, module in tuple(sys.modules.items()):
        if name == 'carr_library' or name.startswith(('carr_library.', 'bootstrap.')):
            if getattr(module, '__file__', None):
                path = Path(module.__file__).resolve()
                base = CHECKOUT if name.startswith('bootstrap.') else CHECKOUT / 'src'
                require(path.is_relative_to(base), 'Imported implementation is outside the exact source: ' + name)
                modules[name] = dict(path=str(path.relative_to(CHECKOUT)), sha256=digest(path))
    return dict(commit=actual, source_tree=tree, imported_modules=modules,
                qualifier_sha256=digest(__file__), application_install='NOT_RUN')


def cleanup_steps(steps, report, *, primary=None):
    """Always attempt every independent postflight; preserve the first failure."""
    errors = []
    for name, operation in steps:
        try:
            report[name] = operation()
        except BaseException as error:
            errors.append(dict(step=name, type=type(error).__name__, message=str(error)))
            if primary is not None:
                primary.add_note(name + ': ' + repr(error))
    report['errors'] = errors
    if errors and primary is None:
        raise RuntimeError('Owned cleanup/postflight failed: ' + json.dumps(errors))
    return errors


def run(args, report):
    require(sys.flags.isolated and sys.dont_write_bytecode, 'Use the exact isolated Python with -I -B.')
    support = tones.load_reader_support()
    receipt, runner_temp, _ = support.admit_owned_runtime(args.nvda_receipt, args.source_commit)
    from carr_library.audio.player import WavePlayer
    from carr_library.audio.recording import RecordingService
    from carr_library.audio.runtime import resolve_ffmpeg, verify_runtime
    from carr_library.operations.broker import ResourceBroker
    from carr_library.operations.models import ResourceLimits
    directory = args.report.parent
    private = directory / 'private'
    private.mkdir()
    library = private / 'library'
    library.mkdir()
    binary = resolve_ffmpeg(args.ffmpeg)
    require(binary is not None, 'The selected pinned FFmpeg is unavailable.')
    verify_runtime(binary.parent)
    report['runtime'] = dict(ffmpeg=str(binary), sha256=digest(binary),
                             fixture_receipt_sha256=digest(args.nvda_receipt),
                             nvda_execution='NOT_RUN', physical_hardware='NOT_RUN')
    endpoint = support.selected_render_endpoint(receipt)
    broker = ResourceBroker.for_app(library, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=512*1024**2, min_free_disk_bytes=64*1024**2))
    service = RecordingService(library, ffmpeg=binary, broker=broker)
    before_source, before_permissions = source_identity(args.source_commit), permissions()
    report.update(source_before=before_source, permission_before=before_permissions,
                  fixture=receipt, selected_render_endpoint=endpoint,
                  capture={}, cancelled_capture={}, playback={}, postflight={})
    player, final_player, primary = WavePlayer(), WavePlayer(), None
    try:
        selected, binding = observe_input(service, endpoint['adapter_instance_id'])
        report['input_binding_before'] = binding
        output_binding = tones.observe_player_device(endpoint['endpoint_id'])
        report['output_binding_before'] = output_binding
        require(player.native is not None and final_player.native is not None, 'Actual Windows WinMM playback is required.')
        stimulus = private / 'generated-six-tone-stimulus.wav'
        report['stimulus'] = tones.write_source(stimulus)
        index = output_binding['selected']['index']
        player.play(stimulus, device_id=index)
        wait_for(lambda: player.status().state == 'playing', label='owned stimulus playback')
        record = capture_take(service, selected, report['capture'])
        report['capture']['measured'] = validate_take(record)
        report['capture']['leases'] = no_leases(broker)
        fresh = RecordingService(library, ffmpeg=binary, broker=broker)
        require(fresh.get(record['id']) == record, 'A new RecordingService cannot reopen the retained take.')
        report['capture']['new_service_reopen'] = 'PASS'
        cancellation(service, selected, report['cancelled_capture'])
        report['cancelled_capture']['leases'] = no_leases(broker)
        player.stop()
        require(player.status().state == 'stopped', 'Stimulus player failed to stop.')
        _, after_binding = observe_input(service, endpoint['adapter_instance_id'])
        require(after_binding == binding, 'The real input binding changed after capture.')
        report['input_binding_after'] = after_binding
        report['production'] = edit_and_mix(Path(record['path']), private / 'project', ffmpeg=binary, broker=broker)
        capture = support.create_render_capture(receipt, directory / 'exported-master-wasapi.wav')
        try:
            with capture:
                final_player.play(Path(report['production']['wav']['output']), device_id=index)
                wait_for(lambda: final_player.status().state == 'playing', label='actual exported master playback')
                played = final_player.status()
                require(played.device_id == index and played.device_name == output_binding['selected']['name'],
                        'Exported master opened a different output device.')
                report['playback']['started'] = played.to_dict()
                end = monotonic() + 9
                while monotonic() < end:
                    require(final_player.status().state == 'playing', 'Exported master stopped before nine seconds.')
                    sleep(.02)
                report['playback']['last'] = final_player.status().to_dict()
        finally:
            report['playback']['capture'] = capture.evidence()
        audio = report['playback']['capture']
        require(audio['status'] == 'PASS' and audio['actual_native'] == 'WASAPI_CAPTURED'
                and audio['binding_status'] == 'PASS' and audio['cleanup'] == 'OWNED_RESOURCES_CLOSED'
                and audio['signal_packets'] >= 10 and audio['nonzero_samples'] > 0
                and audio['capture_error'] is None and not audio['capture_errors']
                and audio['selected_endpoint'] == audio['binding_before'] == audio['binding_after'] == endpoint
                and audio['wav_sha256'] == digest(capture.path), 'Actual exported playback capture was not fully bound.')
        values, rate, descriptor = tones.captured_mono(capture.path, support)
        report['playback']['signal'] = tones.match_tone_sequence(values, rate, speed=1.0)
        report['playback']['format'] = descriptor
        require(tones.observe_player_device(endpoint['endpoint_id']) == output_binding, 'Playback endpoint changed.')
        require(fresh.get(record['id']) == record and digest(stimulus) == report['stimulus']['sha256'],
                'Retained recording or generated stimulus changed.')
    except BaseException as error:
        primary = error
        raise
    finally:
        def verify_source():
            after = source_identity(args.source_commit)
            require(after['commit'] == before_source['commit'] and after['source_tree'] == before_source['source_tree']
                    and all(after['imported_modules'].get(k) == v for k, v in before_source['imported_modules'].items()),
                    'Source implementation changed during native qualification.')
            return after
        def close_player(value):
            value.close()
            require(value.status().state == 'closed' and value.native is not None
                    and (value.native._thread is None or not value.native._thread.is_alive()),
                    'Owned WavePlayer did not close its native worker.')
            return value.status().to_dict()
        cleanup_steps((('stimulus_player', lambda: close_player(player)),
                       ('export_player', lambda: close_player(final_player)),
                       ('broker', lambda: no_leases(broker)),
                       ('source', verify_source),
                       ('microphone_policy', lambda: verify_microphone_policy(before_permissions, report['postflight']))),
                      report['postflight'], primary=primary)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--nvda-receipt', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--ffmpeg', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args(argv)
    report = dict(schema=1, gate='D04-B', status='FAIL', native_input='NOT_RUN',
                  physical_operator='NOT_RUN', physical_microphone='NOT_RUN',
                  native_nvda='NOT_RUN', dry_monitoring='NOT_RUN', listening_quality='NOT_RUN',
                  source_commit=args.source_commit, model_inference='NOT_RUN')
    args.report.parent.mkdir(parents=True, exist_ok=True)
    try:
        run(args, report)
        report.update(status='PASS', native_input='ACTUAL_OWNED_CAPTURE',
                      scope='RecordingService actual native input, pause/resume/cancel, saved original, ClipEditor and two-track FFmpeg mix, WAV/MP3, actual WavePlayer/WASAPI playback')
        code = 0
    except BaseException as error:
        report.update(error=type(error).__name__ + ': ' + str(error),
                      error_notes=list(getattr(error, '__notes__', ())), traceback=traceback.format_exc())
        code = 1
    save(args.report, report)
    print(json.dumps({key: report[key] for key in ('status', 'native_input', 'source_commit')}, ensure_ascii=False), flush=True)
    return code


if __name__ == '__main__':
    raise SystemExit(main())
