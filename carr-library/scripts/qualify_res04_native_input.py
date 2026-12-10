"""Actual ordinary Windows input qualification, reconstructed from the frozen map.

The unpublished pre-outage implementation was lost. This is a new implementation,
not recovery of those bytes or reuse of its uncollected source result. The nine
requirements are recorded in release-control/evidence/res04-native-input-20261210/
prereview-cloud-checkpoint.json. No microphone permission or default is changed.
Only the already prepared, initially absent signed fixture may supply input.

Primary native ABI references:
https://learn.microsoft.com/windows/win32/directshow/selecting-a-capture-device
https://learn.microsoft.com/windows/win32/directshow/using-the-system-device-enumerator
https://learn.microsoft.com/windows-hardware/drivers/audio/obtaining-a-device-interface-name
https://learn.microsoft.com/windows/win32/coreaudio/enumerating-audio-devices
https://learn.microsoft.com/windows-hardware/drivers/audio/installing-device-interfaces-for-an-audio-adapter
https://www.ffmpeg.org/doxygen/trunk/dshow_8c_source.html
"""
from __future__ import annotations

import argparse
from array import array
import ctypes as C
from dataclasses import asdict, replace
from hashlib import sha1, sha256
import importlib.machinery
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from time import monotonic, sleep
import traceback
import wave

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT / 'src'), str(ROOT), str(HERE)]
import windows_render_endpoints as topology
import windows_nvda_player_smoke as player_proof
import nvda_render_capture as render_capture

RATE = 24000
EXPECTED_BASE = '0e7dcb255dfbc1ce60077f197780858107df28a4'
REQUIRED = ('capture', 'controls', 'cancel', 'reopen', 'edit', 'mix_export',
            'playback', 'cleanup', 'source')


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def digest(path):
    with Path(path).open('rb') as stream:
        value = sha256()
        while chunk := stream.read(1024 * 1024):
            value.update(chunk)
    return value.hexdigest()


def save(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def pcm(path):
    with wave.open(str(path), 'rb') as reader:
        geometry = (reader.getnframes(), reader.getframerate(), reader.getnchannels(), reader.getsampwidth())
        require(reader.getcomptype() == 'NONE' and geometry[3] == 2, 'Expected ordinary PCM16 WAV.')
        require(0 < geometry[0] * geometry[2] * 2 <= 32 * 1024**2, 'PCM exceeds finite qualification allowance.')
        raw = reader.readframes(geometry[0])
        require(len(raw) == geometry[0] * geometry[2] * 2 and not reader.readframes(1), 'Truncated or extended WAV.')
    values = array('h', raw)
    if sys.byteorder != 'little':
        values.byteswap()
    return geometry, values, raw


def require_fixture(receipt, *, source, run_id, attempt):
    require(type(receipt) is dict and receipt.get('schema') == 1
            and receipt.get('preparation') == 'pinned_distribution_portable_copy'
            and receipt.get('existing_nvda') == 'ABSENT',
            'Only the actual pinned, owned fixture preparation is admitted.')
    require(receipt.get('source_commit') == source and receipt.get('run_id') == run_id
            and receipt.get('run_attempt') == attempt, 'Fixture differs from exact checkout or runner attempt.')
    audio = receipt.get('audio_endpoint')
    require(type(audio) is dict and audio.get('schema') == 2 and audio.get('status') == 'PASS'
            and audio.get('preparation') == 'ordinary_signed_vbcable_pack46_win10_x64'
            and audio.get('initial_state') == 'ABSENT' and audio.get('installation_started') is True
            and audio.get('run_id') == run_id and audio.get('run_attempt') == attempt,
            'The native fixture is not owned by this exact runner attempt.')
    require(audio.get('signing_policy') == 'UNCHANGED'
            and audio.get('trust_store_changes') == 'NOT_RUN'
            and audio.get('kernel_policy') == 'CURRENT_HOST_DEFAULT_WITH_EXPLICIT_KP_AND_MATCHING_CATALOG'
            and audio.get('held_inputs_unchanged') == 'PASS', 'Signed fixture provenance is incomplete.')
    require(type(audio.get('device_ids')) is list and len(audio['device_ids']) == 1,
            'Exactly one initially absent owned adapter is required.')
    endpoint = render_capture.receipt_endpoint(receipt)
    require(endpoint is not None, 'Explicit owned WASAPI endpoint is required.')
    require(endpoint['adapter_instance_id'] == audio['device_ids'][0], 'Render fixture adapter differs.')
    return endpoint


class CaptureTopology(topology._Native):
    """The existing bounded COM owner, with explicit eCapture enumeration."""

    def row(self, enumerator, device):
        state = self.state(device)
        endpoint_id = self.string('Capture IMMDevice.GetId',
            lambda out: self.call(device, 5, [C.POINTER(topology.PVOID)], out))
        with self.pointer('Capture IMMEndpoint.QueryInterface',
                lambda out: self.call(device, 0, [C.POINTER(topology._GUID), C.POINTER(topology.PVOID)],
                                      C.byref(topology.IID_ENDPOINT), out)) as endpoint:
            flow = topology.HRESULT()
            topology._hr(self.call(endpoint, 3, [C.POINTER(topology.HRESULT)], C.byref(flow)), 'GetDataFlow')
            require(flow.value == 1, 'Expected eCapture, not a render endpoint or default.')
        with self.pointer('Capture IDeviceTopology',
                lambda out: self.call(device, 3, [C.POINTER(topology._GUID), topology.DWORD,
                                     topology.PVOID, C.POINTER(topology.PVOID)],
                                     C.byref(topology.IID_TOPOLOGY), 23, None, out)) as graph:
            count = topology.DWORD()
            topology._hr(self.call(graph, 3, [C.POINTER(topology.DWORD)], C.byref(count)), 'GetConnectorCount')
            require(count.value == 1, 'Capture endpoint must have one documented topology connector.')
            with self.pointer('Capture connector',
                    lambda out: self.call(graph, 4, [topology.DWORD, C.POINTER(topology.PVOID)], 0, out)) as connector:
                adapter_id = self.string('Capture connected adapter',
                    lambda out: self.call(connector, 10, [C.POINTER(topology.PVOID)], out))
        with self.pointer('Capture adapter',
                lambda out: self.call(enumerator, 5, [C.c_wchar_p, C.POINTER(topology.PVOID)], adapter_id, out)) as adapter:
            require(self.string('Capture adapter identity',
                lambda out: self.call(adapter, 5, [C.POINTER(topology.PVOID)], out)) == adapter_id,
                'Capture adapter identity changed.')
            with self.pointer('Capture adapter properties',
                    lambda out: self.call(adapter, 4, [topology.DWORD, C.POINTER(topology.PVOID)], 0, out)) as props:
                instance = self.instance_id(props)
        with self.pointer('Capture endpoint properties',
                lambda out: self.call(device, 4, [topology.DWORD, C.POINTER(topology.PVOID)], 0, out)) as props:
            form_factor = self.form_factor(props)
        require(self.state(device) == state, 'Capture endpoint state changed.')
        return dict(endpoint_id=endpoint_id, adapter_device_id=adapter_id, adapter_instance_id=instance,
                    state=state, data_flow='eCapture', connector_count=1, form_factor=form_factor)

    def snapshot(self, enumerator):
        rows = []
        with self.pointer('EnumAudioEndpoints(eCapture)',
                lambda out: self.call(enumerator, 3, [topology.HRESULT, topology.DWORD,
                                     C.POINTER(topology.PVOID)], 1, 1, out)) as collection:
            count = topology.DWORD()
            topology._hr(self.call(collection, 3, [C.POINTER(topology.DWORD)], C.byref(count)), 'GetCount')
            require(count.value <= topology.MAX_ENDPOINTS, 'Capture inventory exceeds its bound.')
            for index in range(count.value):
                with self.pointer('Capture endpoint',
                        lambda out: self.call(collection, 4, [topology.DWORD, C.POINTER(topology.PVOID)], index, out)) as device:
                    rows.append(self.row(enumerator, device))
        require(len({r['endpoint_id'] for r in rows}) == len(rows), 'Duplicate capture endpoint identity.')
        return sorted(rows, key=lambda row: row['endpoint_id'])


def capture_topology():
    """Use a fresh MTA with the existing ten-second inventory owner deadline."""
    outcome = {}
    def run():
        try:
            outcome['rows'] = CaptureTopology(topology._system_library()).observe()
        except BaseException as error:
            outcome['error'] = error
    worker = threading.Thread(target=run, name='owned-capture-topology', daemon=True)
    worker.start()
    worker.join(topology.MAX_SECONDS + topology.CLEANUP_WAIT_SECONDS)
    if worker.is_alive():
        raise topology.InventoryCleanupPending('Owned capture topology did not retire; stop this probe process.')
    if 'error' in outcome:
        raise outcome['error']
    require('rows' in outcome, 'Capture topology produced no complete observation.')
    return outcome['rows']


def select_capture(rows, render):
    # Render and capture can be separate topology subdevices of the same PnP
    # adapter. The signed fixture owns the PnP instance, not one flow's filter.
    # CaptureTopology independently resolves and stabilizes the capture filter's
    # own ID; the complete observation is checked again after actual capture.
    selected = [r for r in rows if r.get('adapter_instance_id') == render['adapter_instance_id']
                and r.get('data_flow') == 'eCapture' and r.get('state') == 1]
    require(len(selected) == 1, 'Owned adapter has no unique active capture endpoint; no fallback.')
    require(all(type(selected[0].get(key)) is str and bool(selected[0][key])
                for key in ('endpoint_id', 'adapter_device_id'))
            and selected[0].get('connector_count') == 1,
            'Capture has no complete independent topology identity.')
    return selected[0]


def wavein_inventory():
    from carr_library.audio import windows_recording as native
    dll = native._api()
    deadline = monotonic() + 10
    def check():
        require(monotonic() < deadline, 'waveIn identity observation exceeded its bound.')
        return False
    def observe():
        rows = []
        devices = native._devices(dll, check)
        for interface, (index, name) in devices.items():
            size = C.c_size_t()
            check()
            code = dll.waveInMessage(index, player_proof.DRV_QUERYFUNCTIONINSTANCEIDSIZE, C.addressof(size), 0)
            require(code == 0 and 2 <= size.value <= 4096 and size.value % 2 == 0,
                    'waveIn endpoint size is unavailable or invalid.')
            buffer = C.create_string_buffer(size.value)
            C.memset(C.addressof(buffer), 0xff, size.value)
            code = dll.waveInMessage(index, player_proof.DRV_QUERYFUNCTIONINSTANCEID,
                                     C.addressof(buffer), size.value)
            check()
            require(code == 0, 'waveIn exact endpoint identity is unavailable.')
            rows.append(dict(index=index, interface=interface, name=name,
                             endpoint_id=player_proof.endpoint_text(buffer.raw)))
        return sorted(rows, key=lambda r: r['index'])
    first, second = observe(), observe()
    require(first == second, 'waveIn inventory changed between independent observations.')
    return first


class _VariantData(C.Union):
    _fields_ = [('integer', C.c_int32), ('pointer', C.c_void_p), ('padding', C.c_uint64 * 2)]


class _Variant(C.Structure):
    _fields_ = [('vt', C.c_uint16), ('reserved', C.c_uint16 * 3), ('value', _VariantData)]


def dshow_monikers():
    """Bind FFmpeg's exact alternative moniker to its documented WaveInID."""
    require(C.sizeof(C.c_void_p) == 8 and C.sizeof(_Variant) == 24
            and _Variant.value.offset == 8, 'The reviewed DirectShow VARIANT ABI is unavailable.')
    native = topology._Native(topology._system_library())
    oleaut = C.WinDLL('oleaut32.dll', winmode=0x0800)
    oleaut.VariantClear.argtypes, oleaut.VariantClear.restype = [C.POINTER(_Variant)], topology.HRESULT
    library = native.library
    library.CreateBindCtx.argtypes = [topology.DWORD, C.POINTER(topology.PVOID)]
    library.CreateBindCtx.restype = topology.HRESULT
    enum_class = topology._GUID.parse('62be5d10-60eb-11d0-bd3b-00a0c911ce86')
    enum_iid = topology._GUID.parse('29840822-5b84-11d0-bd3b-00a0c911ce86')
    category = topology._GUID.parse('33d9a762-90c8-11d0-bd43-00a0c911ce86')
    bag_iid = topology._GUID.parse('55272a00-42cb-11ce-8135-00aa004bb851')
    initialized, primary = False, None
    try:
        code = library.CoInitializeEx(None, 0)
        initialized = code >= 0
        topology._hr(code, 'DirectShow CoInitializeEx')
        with native.pointer('SystemDeviceEnum', lambda out: library.CoCreateInstance(
                C.byref(enum_class), None, 1, C.byref(enum_iid), out)) as system:
            with native.pointer('Audio category', lambda out: native.call(system, 3,
                    [C.POINTER(topology._GUID), C.POINTER(topology.PVOID), topology.DWORD],
                    C.byref(category), out, 0)) as iterator:
                with native.pointer('Bind context', lambda out: library.CreateBindCtx(0, out)) as context:
                    rows = []
                    for _ in range(129):
                        moniker, fetched = topology.PVOID(), topology.DWORD()
                        code = native.call(iterator, 3, [topology.DWORD, C.POINTER(topology.PVOID),
                                           C.POINTER(topology.DWORD)], 1, C.byref(moniker), C.byref(fetched))
                        row_primary = None
                        try:
                            if code == 1:
                                require(fetched.value == 0 and not moniker.value, 'Invalid exhausted moniker iterator.')
                                return rows
                            require(code == 0 and fetched.value == 1 and moniker.value, 'Incomplete device moniker.')
                            require(len(rows) < 128, 'DirectShow inventory exceeds its bound.')
                            name = native.string('IMoniker.GetDisplayName', lambda out: native.call(moniker, 20,
                                [topology.PVOID, topology.PVOID, C.POINTER(topology.PVOID)], context, None, out))
                            with native.pointer('IMoniker.BindToStorage', lambda out: native.call(moniker, 9,
                                    [topology.PVOID, topology.PVOID, C.POINTER(topology._GUID), C.POINTER(topology.PVOID)],
                                    None, None, C.byref(bag_iid), out)) as bag:
                                value, read_primary = _Variant(), None
                                try:
                                    code = native.call(bag, 3, [C.c_wchar_p, C.POINTER(_Variant), topology.PVOID],
                                                       'WaveInID', C.byref(value), None)
                                    # Non-wave filters are retained as unbound, never selected by name.
                                    index = value.value.integer if code == 0 and value.vt == 3 else None
                                    rows.append(dict(alternative=name.replace(':', '_'), wavein_id=index))
                                except BaseException as error:
                                    read_primary = error
                                    raise
                                finally:
                                    topology._cleanup(read_primary, 'WaveInID VARIANT',
                                        lambda: topology._hr(oleaut.VariantClear(C.byref(value)), 'VariantClear'))
                        except BaseException as error:
                            row_primary = error
                            raise
                        finally:
                            if moniker.value:
                                topology._cleanup(row_primary, 'Moniker release', lambda: native.release(moniker))
                    raise AssertionError('Unbounded DirectShow iterator.')
    except BaseException as error:
        primary = error
        raise
    finally:
        if initialized:
            topology._cleanup(primary, 'DirectShow COM apartment', library.CoUninitialize)


def choose_recording(devices, inputs, monikers, endpoint):
    waves = [r for r in inputs if r.get('endpoint_id') == endpoint['endpoint_id']]
    require(len(waves) == 1, 'Capture endpoint has no unique waveIn identity.')
    wavein = waves[0]
    selected = []
    for device in devices:
        if device.backend == 'winmm' and device.alternative == wavein['interface']:
            selected.append(device)
        elif device.backend == 'dshow':
            matches = [r for r in monikers if r['alternative'] == device.alternative
                       and type(r['wavein_id']) is int and r['wavein_id'] == wavein['index']]
            if len(matches) == 1:
                selected.append(device)
    require(len(selected) == 1, 'No unique RecordingService device is bound to the owned capture endpoint.')
    return selected[0]


def wait_for(predicate, *, seconds, stop, errors, label):
    deadline = monotonic() + seconds
    while not predicate():
        require(not errors, label + ': owned capture failed: ' + repr(errors))
        if monotonic() >= deadline:
            stop.set()
            raise TimeoutError(label)
        sleep(.025)


def capture_take(service, device, stimulus, output_index, report):
    from carr_library.audio.recording import RecordingOptions
    from carr_library.audio.player import WavePlayer
    stop, cancel, pause = threading.Event(), threading.Event(), threading.Event()
    lock, states, errors, result = threading.Lock(), [], [], []
    progress = [0.0]
    def observe(state):
        with lock:
            states.append(asdict(state))
    def measured(value):
        with lock:
            progress[0] = value
    def perform():
        try:
            result.append(service.capture(device.id, title='Owned native generated stimulus',
                options=RecordingOptions(max_seconds=60, sample_rate=RATE, channels=1, max_bytes=32*1024**2),
                stop_requested=stop.is_set, cancelled=cancel.is_set, pause_requested=pause.is_set,
                state_changed=observe, progress=measured))
        except BaseException as error:
            errors.append(error)
    player, thread = WavePlayer(), threading.Thread(target=perform, name='owned-native-recording')
    primary = None
    try:
        require(player.native is not None, 'Stimulus must use actual Windows WavePlayer.')
        player.play(stimulus, device_id=output_index)
        thread.start()
        wait_for(lambda: progress[0] >= 9, seconds=25, stop=cancel, errors=errors, label='First actual capture segment')
        pause.set()
        wait_for(lambda: states and states[-1]['state'] == 'paused', seconds=10, stop=cancel,
                 errors=errors, label='Acknowledged native pause')
        frozen = dict(states[-1])
        retained = {str(p):digest(p) for p in service.root.rglob('segment-*.wav')}
        require(retained and frozen['segments'] == 1 and frozen['frames'] >= 9*RATE,
                'Pause did not seal the first real capture segment.')
        sleep(.35)
        require(states[-1] == frozen and retained == {str(p):digest(p) for p in service.root.rglob('segment-*.wav')},
                'Paused input retained frames or PCM changed.')
        pause.clear()
        wait_for(lambda: progress[0] >= frozen['frames']/RATE + 9, seconds=25, stop=cancel,
                 errors=errors, label='Second actual capture segment')
        stop.set()
        thread.join(12)
        require(not thread.is_alive() and not errors and len(result) == 1,
                'Native capture did not terminate with one saved take.')
        take = result[0]
        require(take['completion'] == 'stopped' and len(take['segments']) == 2,
                'Actual pause/resume did not retain exactly two segments.')
        order=[state['state'] for state in states]
        first_recording=order.index('recording')
        paused=order.index('paused',first_recording+1)
        resumed=order.index('recording',paused+1)
        require('finalizing' in order[resumed+1:] and take['segments'][0]['ended_by']=='paused'
                and take['segments'][1]['ended_by']=='stopped', 'Actual control transitions are incomplete.')
        report['controls'] = dict(status='PASS', states=states, paused=frozen,
            paused_segment_hashes=retained, paused_seconds=.35, stopped_completion=take['completion'],
            final_progress_seconds=progress[0])
        return take
    except BaseException as error:
        primary = error
        raise
    finally:
        cancel.set()
        cleanup = []
        if thread.ident is not None:
            thread.join(12)
            if thread.is_alive():
                cleanup.append(RuntimeError('Owned capture thread did not retire.'))
        try:
            player.close()
        except BaseException as error:
            cleanup.append(error)
        report['capture_owner_retired'] = not thread.is_alive()
        report['capture_cleanup_errors'] = [repr(e) for e in cleanup]
        if cleanup:
            if primary is not None:
                for error in cleanup:
                    primary.add_note('Capture cleanup also failed: '+repr(error))
            else:
                raise cleanup[0]


def inspect_take(take, saved, report):
    geometry, values, raw = pcm(saved)
    require(geometry[1:] == (RATE,1,2) and any(values), 'Actual retained recording is blank or wrong geometry.')
    report['capture'] = dict(status='IN_PROGRESS', actual_backend=take['source']['backend'],
        recording_sha256=digest(saved), geometry=list(geometry), segments=[])
    cursor = 0
    for segment in take['segments']:
        frames = segment['frames']
        require(type(frames) is int and frames >= 9*RATE, 'A retained native segment is too short for two tone cycles.')
        part = raw[cursor*2:(cursor+frames)*2]
        samples = array('h',part)
        if sys.byteorder != 'little':samples.byteswap()
        score = player_proof.match_tone_sequence([v/32768 for v in samples], RATE, speed=1.0)
        require(sha256(part).hexdigest() == segment['pcm_sha256'], 'Retained segment PCM differs from recording receipt.')
        report['capture']['segments'].append(dict(frames=frames, pcm_sha256=sha256(part).hexdigest(), tone_match=score))
        cursor += frames
    require(cursor == geometry[0], 'Retained capture segments do not join to the exact original.')
    report['capture']['status'] = 'PASS'


def cancel_take(service, device, stimulus, output_index, broker, report):
    from carr_library.audio.capture_types import AudioCancelled
    from carr_library.audio.recording import RecordingOptions
    from carr_library.audio.player import WavePlayer
    before = {p.name:digest(p) for p in service.root.iterdir() if p.suffix in ('.wav','.json')}
    cancel, progress = threading.Event(), []
    def measured(value):
        progress.append(value)
        if value >= .4:cancel.set()
    player = WavePlayer()
    primary = None
    try:
        player.play(stimulus, device_id=output_index)
        try:
            service.capture(device.id, options=RecordingOptions(max_seconds=10,sample_rate=RATE,channels=1,max_bytes=32*1024**2),
                            cancelled=cancel.is_set, progress=measured, state_changed=lambda state: None)
        except AudioCancelled:
            pass
        else:
            raise AssertionError('Separate real native cancellation was not acknowledged.')
    except BaseException as error:
        primary = error
        raise
    finally:
        topology._cleanup(primary, 'Cancellation stimulus player', player.close)
    after = {p.name:digest(p) for p in service.root.iterdir() if p.suffix in ('.wav','.json')}
    require(progress and max(progress)>=.4 and before == after and not broker.snapshot()['leases'],
            'Cancellation lost prior data, published a new take or retained a lease.')
    report['cancel'] = dict(status='PASS', progress=progress, before=before, after=after, exception='AudioCancelled')


def mix_take(saved, project, ffmpeg, broker):
    from carr_library.audio.clips import ClipEditor
    from carr_library.audio.models import Effect
    from carr_library.audio.production import parse_script, render_project, save_plan, load_plan
    original = digest(saved)
    project.mkdir()
    script = '[duration 12]\n'
    chosen = []
    for track,gain,pan in [('microphone',-6,-.4),('sfx',-12,.4)]:
        editor = ClipEditor(script, project)
        added = editor.apply(dict(action='add',scene_id=editor.plan.scenes[0].id,
            source=saved,source_sha256=original,values=dict(track=track,gain_db=0,pan=pan)))
        script = added['script']
        editor = ClipEditor(script, project)
        revised = editor.apply(dict(action='edit',clip_id=added['clip_id'],
            values=dict(gain_db=gain,trim_start=.25,duration=12)))
        script = revised['script']
        chosen.append(added['clip_id'])
    plan = replace(parse_script(script,title='Actual recorded take mixed twice'),sample_rate=RATE,
                   output_format='mp3',master_effects=(Effect('gain',(('gain_db',-3),)),),schema_version=3)
    save_plan(plan, project/'plan.json')
    require(load_plan(project/'plan.json') == plan, 'Edited production plan does not reopen exactly.')
    result = render_project(plan,project,engine=None,ffmpeg=ffmpeg,broker=broker)
    output = Path(result['output']).parent
    master = output/'master.wav'
    geometry, main, _ = pcm(master)
    stems = result['stems']
    require(len(stems) == 2, 'Expected two independently nonzero foreground stems.')
    require(all(Path(value).parent == output for value in stems), 'A retained stem escaped its output directory.')
    waves = [pcm(value) for value in stems]
    require(all(g == geometry and any(samples) for g,samples,raw in waves), 'Stem geometry or contribution is absent.')
    peak, maximum_error = check_master_sum(main, waves[0][1], waves[1][1])
    require((output/'master.mp3').is_file() and (output/'master.mp3').stat().st_size>0, 'Actual MP3 export is absent.')
    again = render_project(load_plan(project/'plan.json'),project,engine=None,ffmpeg=ffmpeg,broker=broker)
    require(again == result and digest(saved) == original and not broker.snapshot()['leases'],
            'Reopen changed the mix, original take or resource ownership.')
    return dict(status='PASS',script=script,clip_ids=chosen,result=result,
        original_sha256=original,master_sha256=digest(master),mp3_sha256=digest(output/'master.mp3'),
        geometry=list(geometry),maximum_sample_error=maximum_error,pre_master_peak=peak,
        stems=[dict(path=value,sha256=digest(value),label=result['stem_labels'][Path(value).name])
               for value in stems]),master


def check_master_sum(master, first, second):
    require(len(master) == len(first) == len(second) and any(first) and any(second),
            'Both complete, nonzero foreground stems must contribute.')
    expected = [(a+b)*10**(-3/20) for a,b in zip(first,second)]
    peak = max(abs(a+b) for a,b in zip(first,second))
    maximum_error = max(abs(actual-wanted) for actual,wanted in zip(master,expected))
    require(peak < .95*32768 and maximum_error <= 1,
            'Every master sample must equal both stems under -3dB within one PCM16 unit.')
    return peak, maximum_error


def actual_playback(master, endpoint, output_index, directory, report):
    from carr_library.audio.player import WavePlayer
    before = player_proof.observe_player_device(endpoint['endpoint_id'])
    require(before['selected']['index'] == output_index, 'Owned output changed before final playback.')
    player = WavePlayer()
    capture = render_capture.OwnedWasapiCapture(endpoint, directory/'master-loopback.wav')
    primary = None
    try:
        with capture:
            player.play(master,device_id=output_index)
            # PCMPlayer publishes starting before its owned native worker can
            # open, queue and resume the selected output. Observe that ordinary
            # transition before beginning the unchanged nine-second interval.
            startup_deadline=monotonic()+10
            while True:
                started=player.status()
                require(monotonic()<startup_deadline, 'Master playback startup exceeded ten seconds.')
                require(started.device_id==output_index, 'Master uses a wrong explicit output during startup.')
                if started.state=='playing':
                    break
                require(started.state=='starting', 'Master playback failed during startup: '+started.state)
                sleep(.025)
            end=monotonic()+9
            while monotonic()<end:
                require(player.status().state=='playing','Master stopped before two full independent tone cycles.')
                sleep(.05)
            player.stop()
            require(player.status().state=='stopped','Final player did not stop.')
    except BaseException as error:
        primary = error
        raise
    finally:
        try:
            topology._cleanup(primary, 'Final WavePlayer', player.close)
        finally:
            report['playback_capture']=capture.evidence()
    samples,rate,descriptor=player_proof.captured_mono(capture.path,player_proof.load_reader_support())
    score=player_proof.match_tone_sequence(samples,rate,speed=1.0)
    require(player_proof.observe_player_device(endpoint['endpoint_id'])==before,'Final output binding changed.')
    report['playback']=dict(status='PASS',binding=before,started=started.to_dict(),tone_match=score,
                           captured_format=descriptor,wav_sha256=digest(capture.path))


def source_inventory(source):
    actual=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    require(actual==source,'Exact source HEAD differs.')
    require(not list(importlib.metadata.distributions(name='universal-research-library')),
            'This qualification must not install the application.')
    require(not subprocess.check_output(['git','diff','--name-only','HEAD'],cwd=ROOT,text=True).strip(),
            'Tracked source is modified.')
    tracked={}
    listing=subprocess.check_output(['git','ls-tree','-r','-z','--full-tree','HEAD','--','carr-library/src'],cwd=ROOT.parent)
    for row in listing.split(b'\0'):
        if row:
            header,path=row.split(b'\t',1)
            mode,kind,object_id=header.decode('ascii').split()
            require(kind=='blob', 'Unexpected tracked application entry.')
            tracked[path.decode('utf-8')]=(mode,object_id)
    modules,namespaces={},{}
    for name,module in tuple(sys.modules.items()):
        if name=='carr_library' or name.startswith('carr_library.'):
            expected=ROOT/'src'/Path(*name.split('.'))
            if getattr(module,'__file__',None) is None:
                spec=getattr(module,'__spec__',None)
                require(spec is not None and spec.origin is None
                        and isinstance(spec.loader,importlib.machinery.NamespaceLoader)
                        and expected.is_dir() and not (expected/'__init__.py').exists()
                        and tuple(Path(p).resolve(strict=True) for p in module.__path__)==(expected,)
                        and tuple(Path(p).resolve(strict=True) for p in spec.submodule_search_locations)==(expected,),
                        'Foreign or unbound application namespace: '+name)
                relative=expected.relative_to(ROOT.parent).as_posix()
                namespaces[name]=subprocess.check_output(['git','rev-parse','HEAD:'+relative],cwd=ROOT,text=True).strip()
                require(subprocess.check_output(['git','cat-file','-t',namespaces[name]],cwd=ROOT,text=True).strip()=='tree',
                        'Application namespace is not an exact tracked source tree.')
                continue
            path=Path(module.__file__).resolve()
            expected=expected/'__init__.py' if expected.is_dir() else expected.with_suffix('.py')
            require(path==expected,'Foreign application import: '+name)
            raw=path.read_bytes()
            identity=tracked.get(path.relative_to(ROOT.parent).as_posix())
            require(identity is not None and identity[0] in ('100644','100755')
                    and identity[1]==sha1(b'blob '+str(len(raw)).encode('ascii')+b'\0'+raw).hexdigest(),
                    'Application import differs from its exact tracked Git blob: '+name)
            modules[name]=sha256(raw).hexdigest()
    scripts={p.name:digest(p) for p in (Path(__file__),HERE/'windows_render_endpoints.py',
        HERE/'windows_nvda_player_smoke.py',HERE/'nvda_render_capture.py',HERE/'windows_wasapi_capture.py',
        HERE/'windows_nvda_reader_smoke.py',HERE/'prepare_nvda_acceptance.ps1')}
    return dict(status='PASS',source_commit=source,source_tree=subprocess.check_output(
        ['git','rev-parse','HEAD:carr-library/src'],cwd=ROOT,text=True).strip(),
        modules=modules,namespaces=namespaces,scripts=scripts)


def owned_cleanup_status(broker):
    from carr_library.audio import cleanup
    with cleanup._RETAINED_LOCK:
        remaining = [dict(quiescent=owner.quiescent, last_error=repr(owner.last_error))
                     for owner in cleanup._RETAINED]
    leases = broker.snapshot()['leases']
    return dict(status='FAIL' if remaining or leases else 'PASS', resource_leases=leases,
                pending_native_cleanup=remaining, fixture_cleanup='REQUIRED_BY_OUTER_WORKFLOW')


def observe_microphone_policy():
    """Observe global policy only; never enumerate personal app history or write."""
    import winreg
    result = {}
    for label, hive, path, value in (
        ('machine_consent', winreg.HKEY_LOCAL_MACHINE,
         r'SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone', 'Value'),
        ('user_consent', winreg.HKEY_CURRENT_USER,
         r'SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone', 'Value'),
        ('machine_policy', winreg.HKEY_LOCAL_MACHINE,
         r'SOFTWARE\Policies\Microsoft\Windows\AppPrivacy', 'LetAppsAccessMicrophone'),
    ):
        try:
            with winreg.OpenKey(hive, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
                observed, kind = winreg.QueryValueEx(key, value)
            result[label] = dict(value=observed, registry_type=kind)
        except FileNotFoundError:
            result[label] = 'ABSENT'
    return result


def run(args):
    require(sys.platform=='win32' and C.sizeof(C.c_void_p)==8,'Actual Windows x64 is required.')
    directory=Path(args.output).resolve()
    directory.mkdir(parents=True,exist_ok=False)
    report=dict(schema=1,status='FAIL',source_commit=args.source,required_rows=list(REQUIRED),
        implementation='new reconstruction from frozen prereview; previous bytes unavailable',
        physical_microphone='NOT_RUN',manual_keyboard='NOT_RUN',manual_nvda='NOT_RUN',
        physical_hearing='NOT_RUN',dry_monitoring='NOT_RUN',application_installation='NOT_RUN')
    primary, broker = None, None
    try:
        from carr_library.application import LibraryApp
        from carr_library.audio.recording import RecordingService
        from carr_library.operations.broker import ResourceBroker
        from carr_library.operations.models import ResourceLimits
        from carr_library.audio.runtime import verify_runtime
        report['initial_source']=source_inventory(args.source)
        receipt=json.loads(Path(args.fixture).read_text(encoding='utf-8-sig'))
        endpoint=require_fixture(receipt,source=args.source,run_id=os.environ['GITHUB_RUN_ID'],
                                 attempt=os.environ['GITHUB_RUN_ATTEMPT'])
        binary=Path(args.ffmpeg).resolve(strict=True)
        verify_runtime(binary.parent)
        report['fixture_receipt_sha256']=digest(args.fixture)
        report['render_endpoint']=endpoint
        report['ffmpeg_sha256']=digest(binary)
        report['microphone_policy']=observe_microphone_policy()
        inputs=capture_topology()
        # Retain exact owned observations even when strict selection refuses.
        # Ambient endpoints are counted only; no unrelated device IDs are exported.
        report['capture_topology']=[row for row in inputs
            if row['adapter_instance_id']==endpoint['adapter_instance_id']]
        report['other_capture_endpoint_count']=len(inputs)-len(report['capture_topology'])
        report['capture_selection_constraints']=dict(adapter_instance_id=endpoint['adapter_instance_id'],
            data_flow='eCapture',state=1,required_matches=1,independent_capture_topology='REQUIRED')
        captured=select_capture(inputs,endpoint)
        report['selected_capture_endpoint']=captured
        app=LibraryApp(directory/'library');app.create_workspace('Owned native input qualification')
        broker=ResourceBroker.for_app(app.root,limits=ResourceLimits(cpu_slots=2,memory_bytes=1024**3,
            disk_bytes=512*1024**2,min_free_disk_bytes=32*1024**2))
        service=RecordingService(app.root,ffmpeg=binary,broker=broker)
        devices=service.devices()
        waveins=wavein_inventory()
        monikers=dshow_monikers() if any(d.backend=='dshow' for d in devices) else []
        selected=choose_recording(devices,waveins,monikers,captured)
        report['recording_binding']=dict(devices=[asdict(d) for d in devices],wavein=waveins,
                                       monikers=monikers,selected=asdict(selected))
        output_binding=player_proof.observe_player_device(endpoint['endpoint_id'])
        report['output_binding']=output_binding
        output_index=output_binding['selected']['index']
        stimulus=directory/'generated-stimulus.wav';player_proof.write_source(stimulus)
        report['stimulus_sha256']=digest(stimulus)
        take=capture_take(service,selected,stimulus,output_index,report)
        saved=Path(take['path'])
        inspect_take(take,saved,report)
        report['take']=take
        cancel_take(service,selected,stimulus,output_index,broker,report)
        reopened=RecordingService(app.root,ffmpeg=binary,broker=broker).get(take['id'])
        require(reopened==take,'New RecordingService cannot verify the same saved take.')
        report['reopen']=dict(status='PASS',recording_id=take['id'],sha256=digest(saved))
        mixed,master=mix_take(saved,directory/'project',binary,broker)
        report['edit']=dict(status='PASS',clip_ids=mixed['clip_ids'],original_sha256=mixed['original_sha256'])
        report['mix_export']=mixed
        actual_playback(master,endpoint,output_index,directory,report)
        require(capture_topology()==inputs,'Native capture topology changed.')
        require(wavein_inventory()==waveins,'waveIn bindings changed.')
        require(observe_microphone_policy()==report['microphone_policy'], 'Microphone policy changed.')
        report['cleanup']=owned_cleanup_status(broker)
        require(report['cleanup']['status']=='PASS', 'Native or resource owner remains active.')
        report['source']=source_inventory(args.source)
        require(report['source']['scripts']==report['initial_source']['scripts'], 'Qualification source changed.')
        require(all(report['source']['modules'][name]==value for name,value in
                    report['initial_source']['modules'].items()), 'An initial application module changed.')
        require(all(report['source']['namespaces'][name]==value for name,value in
                    report['initial_source']['namespaces'].items()), 'An initial application namespace changed.')
        require(all(report.get(k,{}).get('status')=='PASS' for k in REQUIRED),'A frozen required row is incomplete.')
        report['status']='PASS'
    except BaseException as error:
        primary=error
        report['error']=traceback.format_exc()
        report['exception_notes']=list(getattr(error,'__notes__',[]))
    finally:
        if broker is not None:
            try:
                report['cleanup']=owned_cleanup_status(broker)
                require(report['cleanup']['status']=='PASS', 'Native or resource owner remains active at postflight.')
            except BaseException as error:
                report['status']='FAIL'
                report['cleanup_error']=traceback.format_exc()
                if primary is None:
                    primary=error
                else:
                    primary.add_note('Postflight cleanup also failed: '+repr(error))
        if primary is not None:
            report['exception_notes']=list(getattr(primary,'__notes__',[]))
        save(directory/'qualification.json',report)
        print(json.dumps({k:report.get(k) for k in ('status','source_commit','error')}),flush=True)
    if primary is not None:
        raise primary


def verify_retained(args):
    """Independently re-read retained audio after the outer signed-driver cleanup."""
    directory=Path(args.output).resolve(strict=True)
    report=json.loads((directory/'qualification.json').read_text(encoding='utf-8'))
    require(report.get('status')=='PASS' and report.get('source_commit')==args.source,
            'No completed exact-source native qualification is available.')
    require(report['required_rows']==list(REQUIRED)
            and all(report.get(name,{}).get('status')=='PASS' for name in REQUIRED),
            'All nine unchanged frozen rows are required.')
    receipt=json.loads(Path(args.fixture).read_text(encoding='utf-8-sig'))
    endpoint=require_fixture(receipt,source=args.source,run_id=os.environ['GITHUB_RUN_ID'],
                             attempt=os.environ['GITHUB_RUN_ATTEMPT'])
    audio=json.loads(Path(args.cleanup_receipt).read_text(encoding='utf-8-sig'))
    require(audio['status']=='PASS' and audio['cleanup']=='PASS'
            and audio['device_ids']==receipt['audio_endpoint']['device_ids']
            and audio['run_id']==os.environ['GITHUB_RUN_ID']
            and audio['run_attempt']==os.environ['GITHUB_RUN_ATTEMPT'], 'Signed fixture cleanup did not pass.')
    require(digest(args.fixture)==report['fixture_receipt_sha256'], 'Prepared fixture receipt changed.')
    require(select_capture(report['capture_topology'],endpoint)==report['selected_capture_endpoint'],
            'Retained capture topology does not identify the unique owned adapter input.')
    from carr_library.audio.recording import validate_recording_receipt, verify_recording_segments
    take=report['take'];saved=Path(take['path'])
    require(saved.is_relative_to(directory), 'Retained take is outside owned evidence.')
    validate_recording_receipt({key:value for key,value in take.items() if key!='path'},recording_id=take['id'])
    verify_recording_segments(saved,take)
    repeated={};inspect_take(take,saved,repeated)
    require(repeated['capture']==report['capture'], 'Independent retained capture scoring differs.')
    controls=report['controls'];names=[row['state'] for row in controls['states']]
    one=names.index('recording');paused=names.index('paused',one+1);two=names.index('recording',paused+1)
    require('finalizing' in names[two+1:] and controls['stopped_completion']=='stopped'
            and len(take['segments'])==2 and controls['paused']['frames']==take['segments'][0]['frames'],
            'Retained control timeline is incomplete.')
    cancel=report['cancel']
    require(cancel['before']==cancel['after'] and cancel['exception']=='AudioCancelled'
            and max(cancel['progress'])>=.4, 'Retained independent cancellation is incomplete.')
    mixed=report['mix_export'];output=Path(mixed['result']['output']).parent
    require(output.is_relative_to(directory), 'Retained output is outside owned evidence.')
    master=output/'master.wav';geometry,main,_=pcm(master)
    require(digest(master)==mixed['master_sha256'] and digest(output/'master.mp3')==mixed['mp3_sha256'],
            'Retained master/MP3 bytes changed.')
    require(len(mixed['stems'])==2 and geometry==tuple(mixed['geometry']), 'Retained mix geometry changed.')
    stems=[]
    for row in mixed['stems']:
        path=Path(row['path']);require(path.parent==output and digest(path)==row['sha256'], 'Retained stem changed.')
        shape,values,_=pcm(path);require(shape==geometry, 'Retained stem geometry differs.');stems.append(values)
    peak,error=check_master_sum(main,*stems)
    require(peak==mixed['pre_master_peak'] and error==mixed['maximum_sample_error'], 'Independent sample sum differs.')
    require(digest(saved)==mixed['original_sha256'], 'Clip editing changed the original recording.')
    from carr_library.audio.production import load_plan, render_project
    result=render_project(load_plan(directory/'project/plan.json'),directory/'project',engine=None,
                          ffmpeg=Path(args.ffmpeg))
    require(result==mixed['result'], 'Normal renderer cannot reopen the complete measured output.')
    captured=report['playback_capture'];loopback=directory/'master-loopback.wav'
    require(captured['status']=='PASS' and captured['actual_native']=='WASAPI_CAPTURED'
            and captured['backend']=='wasapi-loopback' and captured['binding_status']=='PASS'
            and captured['selected_endpoint']==captured['binding_before']==captured['binding_after']==endpoint
            and captured['cleanup']=='OWNED_RESOURCES_CLOSED' and captured['ended_by']=='owner_stop'
            and captured['capture_error'] is None and not captured['capture_errors']
            and captured['signal_packets']>=10 and captured['nonzero_samples']>0
            and captured['packet_count']==len(captured['packets'])>=10
            and digest(loopback)==captured['wav_sha256']==report['playback']['wav_sha256']
            and loopback.stat().st_size==captured['wav_bytes'], 'Retained actual loopback predicate failed.')
    samples,rate,descriptor=player_proof.captured_mono(loopback,player_proof.load_reader_support())
    require(player_proof.match_tone_sequence(samples,rate,speed=1.0)==report['playback']['tone_match']
            and descriptor==report['playback']['captured_format'], 'Independent loopback tone match differs.')
    current=source_inventory(args.source)
    require(current['scripts']==report['source']['scripts'], 'Helper source changed after actual execution.')
    for name,value in report['source']['modules'].items():
        path=ROOT/'src'/Path(*name.split('.'))
        path=path/'__init__.py' if path.is_dir() else path.with_suffix('.py')
        require(digest(path)==value, 'An actual imported application module changed: '+name)
    for name,value in report['source']['namespaces'].items():
        relative=(ROOT/'src'/Path(*name.split('.'))).relative_to(ROOT.parent).as_posix()
        require(subprocess.check_output(['git','rev-parse','HEAD:'+relative],cwd=ROOT,text=True).strip()==value,
                'An actual imported namespace source tree changed: '+name)
    require(digest(args.ffmpeg)==report['ffmpeg_sha256'], 'Pinned runtime changed.')
    require(report['cleanup']['resource_leases']==[] and report['cleanup']['pending_native_cleanup']==[]
            and report['capture_owner_retired'] and not report['capture_cleanup_errors'], 'Owned native cleanup incomplete.')
    for key in ('physical_microphone','manual_keyboard','manual_nvda','physical_hearing','dry_monitoring','application_installation'):
        require(report[key]=='NOT_RUN', 'Hosted fixture must not imply physical or manual acceptance.')
    verdict=dict(status='PASS',source_commit=args.source,required_rows=list(REQUIRED),
        original_report_sha256=digest(directory/'qualification.json'),fixture_cleanup_sha256=digest(args.cleanup_receipt),
        fixture_cleanup='PASS',retained_pcm='PASS',physical_hearing='NOT_RUN',dry_monitoring='NOT_RUN')
    save(directory/'verified-after-fixture-cleanup.json',verdict)
    print(json.dumps(verdict),flush=True)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture',required=True)
    parser.add_argument('--ffmpeg',required=True)
    parser.add_argument('--source',required=True)
    parser.add_argument('--output',required=True)
    parser.add_argument('--verify',action='store_true')
    parser.add_argument('--cleanup-receipt')
    args=parser.parse_args(argv)
    if args.verify:
        require(args.cleanup_receipt is not None, 'Independent verification requires actual cleanup receipt.')
        verify_retained(args)
    else:
        run(args)


if __name__=='__main__':main()
