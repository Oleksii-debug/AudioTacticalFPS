"""D04-B: actual owned Windows input, edit, mix/export and native playback.

New qualification against the current source, not a reconstruction of the lost
2026-12-10 workspace. The nine predicates were frozen before any native output:
docs/release-control/evidence/res04-native-input-20261210/prereview-cloud-checkpoint.json
on resonance/release-control-v1. No product API or backend is replaced here.
Physical listening, dry monitoring and the wider manual D04-C remain NOT_RUN.
"""
from __future__ import annotations

import argparse
from array import array
from dataclasses import asdict, replace
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import threading
import time
import traceback
import wave

CHECKOUT = Path(__file__).resolve().parents[1]
REPOSITORY = CHECKOUT.parent
ROWS = ('capture', 'controls', 'cancel', 'reopen', 'edit', 'mix_export', 'playback', 'cleanup', 'source')
RATE = 24000
SEGMENT_SECONDS = 9
MAX_JSON_BYTES = 16 * 1024**2
MAX_PCM_BYTES = 32 * 1024**2
QUALIFIER_PATHS = ('.github/workflows/res04-native-input-qualification.yml',
    'carr-library/scripts/qualify_res04_native_input.py',
    'carr-library/scripts/windows_capture_endpoints.py',
    'carr-library/scripts/test_res04_native_input_qualification.py')


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def digest_file(path):
    digest = sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def save(path, value):
    raw = (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    require(len(raw) <= MAX_JSON_BYTES, 'The qualification report exceeds its finite byte bound.')
    path = Path(path)
    temporary = path.with_suffix(path.suffix + '.new')
    with temporary.open('xb') as stream:
        require(stream.write(raw) == len(raw), 'Incomplete evidence write.')
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def read_json(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= MAX_JSON_BYTES,
            'A bounded ordinary JSON evidence file is required: ' + str(path))
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'Duplicate JSON evidence key: ' + key)
            result[key] = value
        return result
    return json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=unique)


def pcm16(path):
    """Independent complete RIFF parser; no product decoder establishes this proof."""
    path = Path(path)
    require(path.is_file() and not path.is_symlink() and 44 <= path.stat().st_size <= MAX_PCM_BYTES,
            'PCM evidence is absent or unbounded.')
    raw = path.read_bytes()
    require(raw[:4] == b'RIFF' and raw[8:12] == b'WAVE'
            and struct.unpack_from('<I', raw, 4)[0] + 8 == len(raw), 'PCM evidence is not complete RIFF/WAVE.')
    chunks, offset = {}, 12
    while offset < len(raw):
        require(offset + 8 <= len(raw), 'Truncated PCM chunk header.')
        kind, length = struct.unpack_from('<4sI', raw, offset)
        begin, end = offset + 8, offset + 8 + length
        require(end + length % 2 <= len(raw) and kind not in chunks, 'Invalid or duplicate PCM chunk.')
        chunks[kind] = raw[begin:end]
        offset = end + length % 2
    require(b'fmt ' in chunks and b'data' in chunks and len(chunks[b'fmt ']) in (16, 18, 40),
            'PCM evidence lacks complete format/data chunks.')
    fmt, payload = chunks[b'fmt '], chunks[b'data']
    tag, channels, rate, average, align, bits = struct.unpack_from('<HHIIHH', fmt)
    if tag == 0xfffe:
        require(len(fmt) == 40 and struct.unpack_from('<H', fmt, 16)[0] == 22
                and struct.unpack_from('<H', fmt, 18)[0] == 16
                and fmt[24:40] == bytes.fromhex('0100000000001000800000aa00389b71'),
                'The extensible PCM format is not signed PCM16.')
    else:
        require(tag == 1 and (len(fmt) == 16 or len(fmt) == 18 and fmt[16:] == b'\0\0'),
                'The recording is not ordinary PCM.')
    require(channels in (1, 2) and bits == 16 and align == channels * 2
            and 8000 <= rate <= 96000 and average == rate * align
            and len(payload) > 0 and len(payload) % align == 0, 'Invalid PCM16 geometry.')
    values = array('h', payload)
    if sys.byteorder != 'little':
        values.byteswap()
    return dict(sample_rate=rate, channels=channels, frames=len(payload) // align,
                sample_width=2, pcm_sha256=sha256(payload).hexdigest(), sha256=sha256(raw).hexdigest(),
                bytes=len(raw), nonzero_samples=sum(value != 0 for value in values),
                peak=max(abs(value) for value in values) / 32768), payload, values


def score_pcm(payload, *, rate=RATE, channels=1):
    from windows_nvda_player_smoke import match_tone_sequence
    values = array('h', payload)
    if sys.byteorder != 'little':
        values.byteswap()
    # The existing scorer uses bounded 40 ms windows. Decimation keeps exactly
    # the existing six frequencies and pace, with no rewritten threshold.
    step = max(1, rate // 8000)
    return match_tone_sequence([value / 32768 for value in values[::channels * step]],
                              rate / step, speed=1.0)


def verify_joined_take(path, receipt, first_segment=None):
    info, payload, _ = pcm16(path)
    require((info['sample_rate'], info['channels'], info['sample_width']) == (RATE, 1, 2)
            and info['nonzero_samples'] > 0, 'The actual take has no admitted nonzero PCM16.')
    audio = receipt['audio']
    require(info['sha256'] == audio['sha256'] and info['bytes'] == audio['size_bytes']
            and info['frames'] == audio['frames'] and receipt['completion'] == 'stopped',
            'The independently parsed recording differs from its stopped receipt.')
    parts, position = [], 0
    require(len(receipt['segments']) == 2, 'The actual pause/resume take must retain exactly two segments.')
    for index, row in enumerate(receipt['segments']):
        require(row['start_frame'] == position and row['frames'] >= SEGMENT_SECONDS * RATE
                and row['ended_by'] == ('paused' if index == 0 else 'stopped'),
                'The retained segment does not match the actual control sequence.')
        data = payload[position * 2:(position + row['frames']) * 2]
        require(sha256(data).hexdigest() == row['pcm_sha256'], 'A joined segment differs from its PCM receipt.')
        if index == 0 and first_segment is not None:
            require(data == first_segment, 'The resumed take changed the exact PCM observed while paused.')
        parts.append(dict(**row, tone_proof=score_pcm(data)))
        position += row['frames']
    require(position == info['frames'] and b''.join(payload[row['start_frame'] * 2:
            (row['start_frame'] + row['frames']) * 2] for row in receipt['segments']) == payload,
            'The joined PCM has missing, duplicated or extra retained frames.')
    return dict(status='PASS', independent_pcm=info, segments=parts, original_receipt=receipt)


def verify_master_sum(master_path, stem_paths):
    require(len(stem_paths) == 2, 'The qualification requires exactly two foreground stems.')
    master, _, mixed = pcm16(master_path)
    stems = [pcm16(path) for path in stem_paths]
    require(master['channels'] == 2 and master['nonzero_samples'] > 0, 'The master is not nonzero stereo PCM.')
    geometry = tuple(master[key] for key in ('sample_rate', 'channels', 'frames'))
    for info, _, _ in stems:
        require(tuple(info[key] for key in ('sample_rate', 'channels', 'frames')) == geometry
                and info['nonzero_samples'] > 0, 'Both foreground stems must be nonzero and match the master geometry.')
    factor = 10 ** (-3 / 20)
    left, right = stems[0][2], stems[1][2]
    peak_sum = max(abs(a + b) for a, b in zip(left, right)) / 32768
    require(peak_sum < .95, 'The existing mix limiter would be active for this qualification.')
    errors = [abs(actual - round((a + b) * factor)) for actual, a, b in zip(mixed, left, right)]
    require(max(errors) <= 1, 'The master differs from the sum of both stems under -3 dB by more than one PCM16 unit.')
    contributions = [sum(abs(actual - round(value * factor)) > 1 for actual, value in zip(mixed, other))
                     for other in (right, left)]
    require(all(count > 100 for count in contributions), 'Each stem must contribute independently to the master.')
    return dict(status='PASS', master=master, stems=[row[0] for row in stems],
                samples_checked=len(mixed), maximum_pcm16_error=max(errors), allowed_pcm16_error=1,
                gain_db=-3, gain_factor=factor, pre_master_peak_sum=peak_sum,
                safety_limiter_ceiling=.95, limiter_active=False, contribution_samples=contributions)


def directory_hashes(root):
    return {path.relative_to(root).as_posix(): digest_file(path)
            for path in sorted(Path(root).rglob('*')) if path.is_file()}


def edit_and_mix(take_path, project, ffmpeg, broker):
    from carr_library.audio.clips import ClipEditor
    from carr_library.audio.models import ProductionPlan
    from carr_library.audio.production import render_project
    project = Path(project)
    project.mkdir()
    original = digest_file(take_path)
    script = '[output format=wav sample_rate=24000 stems=true disk_budget_mb=128]\n[master-effect gain gain_db=-3]\n[duration 8.9]\n'
    editor = ClipEditor(script, project)
    added = editor.apply(dict(action='add', scene_id=editor.plan.scenes[0].id,
        source=take_path, source_sha256=original, values=dict(track='microphone', title='Actual captured take')))
    editor = ClipEditor(added['script'], project)
    edited = editor.apply(dict(action='edit', clip_id=added['clip_id'],
        values=dict(trim_start=.05, duration=8.9, gain_db=-6)))
    editor = ClipEditor(edited['script'], project)
    second = editor.apply(dict(action='add', scene_id=editor.plan.scenes[0].id,
        source=take_path, source_sha256=original,
        values=dict(track='sfx', trim_start=.05, duration=8.9, gain_db=-12, title='Second recorded foreground stem')))
    final = ClipEditor(second['script'], project)
    require(len(final.plan.scenes[0].clips) == 2 and not final.plan.synthesis_roles,
            'The actual recorded take must supply both foreground clips without generated speech.')
    first = next(clip for clip in final.plan.scenes[0].clips if clip.id == added['clip_id'])
    require((first.trim_start, first.duration, first.gain_db, first.track) == (.05, 8.9, -6, 'microphone'),
            'The ordinary ClipEditor did not preserve the explicit trim and gain edit.')
    require(digest_file(take_path) == original and all(digest_file(project / 'assets' / clip.asset) == original
            for clip in final.plan.scenes[0].clips), 'Clip editing changed the original or retained source PCM.')
    (project / 'project.script').write_text(second['script'], encoding='utf-8')
    save(project / 'plan.json', final.plan.to_dict())
    plan = ProductionPlan.from_dict(read_json(project / 'plan.json'))
    require(plan == final.plan, 'The saved typed production plan did not reopen exactly.')
    results, proofs = {}, {}
    for format in ('wav', 'mp3'):
        selected = replace(plan, output_format=format)
        result = render_project(selected, project, engine=None, ffmpeg=ffmpeg, broker=broker)
        output = Path(result['output'])
        root = output.parent
        require(result['status'] == 'complete' and result['sample_rate'] == RATE
                and result['frames'] == round(8.9 * RATE), 'The native production result has wrong geometry.')
        labels = result['stem_labels']
        require(set(labels.values()) == {'Clip track: sfx (pre-master)', 'Clip track: microphone (pre-master)'}
                and set(result['stem_names']) == set(labels), 'The production receipt omits or relabels a foreground stem.')
        proof = verify_master_sum(root / 'master.wav', [root / name for name in result['stem_names']])
        require(result['master_processing']['mix'] == 1
                and result['master_processing']['effects'] == [dict(kind='gain', parameters=[['gain_db', -3.0]], enabled=True)],
                'The master receipt does not identify the exact requested gain effect.')
        for item in result['files']:
            path = root / item['name']
            require(path.stat().st_size == item['size'] and digest_file(path) == item['sha256'],
                    'A production manifest file changed after publication.')
        before = directory_hashes(root)
        reopened = render_project(ProductionPlan.from_dict(selected.to_dict()), project,
                                  engine=None, ffmpeg=ffmpeg, broker=broker)
        require(reopened == result and directory_hashes(root) == before,
                'The ordinary completed-production reopen changed the saved output.')
        if format == 'mp3':
            decoded = project / 'decoded-export.wav'
            command = [str(ffmpeg), '-hide_banner', '-nostdin', '-loglevel', 'error', '-n',
                '-i', str(output), '-map', '0:a:0', '-c:a', 'pcm_s16le', str(decoded)]
            result_process = subprocess.run(command, capture_output=True, timeout=30, check=False)
            save(project / 'mp3-decode.json', dict(argv=command, returncode=result_process.returncode,
                stdout=result_process.stdout.decode('utf-8', 'replace'), stderr=result_process.stderr.decode('utf-8', 'replace')))
            require(result_process.returncode == 0, 'The actual exported MP3 could not be decoded.')
            info, data, _ = pcm16(decoded)
            require((info['sample_rate'], info['channels'], info['frames']) == (RATE, 2, result['frames'])
                    and info['nonzero_samples'] > 0, 'The MP3 does not reopen with the exact gapless geometry.')
            proof['mp3_decode'] = info
            proof['mp3_tone'] = score_pcm(data, channels=2)
        results[format], proofs[format] = result, proof
    require(proofs['wav']['master']['sha256'] == proofs['mp3']['master']['sha256'],
            'WAV and MP3 export plans changed the retained lossless master.')
    require(digest_file(take_path) == original, 'Production changed the original captured take.')
    return dict(status='PASS', original_sha256=original, clip_id=first.id, clip=asdict(first),
                plan=plan.to_dict(), project_script=second['script']), dict(status='PASS', results=results, proofs=proofs)


def git(*arguments):
    result = subprocess.run(['git', '--no-replace-objects', '-C', str(REPOSITORY), *arguments],
                            capture_output=True, timeout=30, check=True)
    require(len(result.stdout) <= 8 * 1024**2, 'Git source observation exceeds its bound.')
    return result.stdout.decode('utf-8', 'strict').strip()


def source_identity(expected):
    require(re.fullmatch('[0-9a-f]{40}', expected or '') is not None and git('rev-parse', 'HEAD') == expected,
            'The actual source HEAD differs from the exact selected commit.')
    git('diff', '--exit-code', 'HEAD', '--', 'carr-library/src', 'carr-library/scripts',
        'carr-library/bootstrap', 'carr-library/packaging', '.github/workflows')
    paths = git('ls-files', '-z', '--', 'carr-library/src', 'carr-library/scripts',
        'carr-library/bootstrap', 'carr-library/packaging', 'carr-library/pyproject.toml',
        '.github/workflows/res04-native-input-qualification.yml').split('\0')
    require(all(path in paths for path in QUALIFIER_PATHS), 'All four reviewed qualification files must be committed.')
    files = {path: digest_file(REPOSITORY / path) for path in paths if path}
    return dict(head=expected, tree=git('rev-parse', 'HEAD^{tree}'),
                application_tree=git('rev-parse', 'HEAD:carr-library/src'), tracked_sha256=files,
                qualifier_blobs={path: git('rev-parse', 'HEAD:' + path) for path in QUALIFIER_PATHS})


def permission_observation():
    import winreg
    rows = []
    for label, hive in (('HKCU', winreg.HKEY_CURRENT_USER), ('HKLM', winreg.HKEY_LOCAL_MACHINE)):
        path = r'SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone'
        try:
            with winreg.OpenKey(hive, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
                try:
                    value, kind = winreg.QueryValueEx(key, 'Value')
                    rows.append(dict(hive=label, path=path, status='OBSERVED', value=value, registry_type=kind))
                except FileNotFoundError:
                    rows.append(dict(hive=label, path=path, status='VALUE_ABSENT'))
        except FileNotFoundError:
            rows.append(dict(hive=label, path=path, status='KEY_ABSENT'))
    return dict(observations=rows, policy_changed=False, human_permission_decision='NOT_CLAIMED')


def admit_fixture(args):
    import windows_nvda_reader_smoke as support
    from carr_library.audio.runtime import verify_runtime
    require(sys.platform == 'win32' and os.environ.get('GITHUB_ACTIONS') == 'true'
            and os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted'
            and os.environ.get('RUNNER_OS') == 'Windows', 'Use only the owned disposable GitHub-hosted Windows fixture.')
    receipt = read_json(args.fixture_receipt)
    require(receipt.get('source_commit') == args.source_commit == os.environ.get('GITHUB_SHA')
            and receipt.get('run_id') == os.environ.get('GITHUB_RUN_ID')
            and receipt.get('run_attempt') == os.environ.get('GITHUB_RUN_ATTEMPT'),
            'The signed fixture belongs to another source or CI attempt.')
    support.validate_runtime_receipt(receipt)
    require(receipt['audio_endpoint']['schema'] == 2, 'Only the reviewed signed VB-CABLE fixture is admitted.')
    temporary = Path(os.environ['RUNNER_TEMP']).resolve(strict=True)
    support.validate_vbcable_files(receipt['audio_endpoint'], temporary,
        os.environ['ProgramFiles(x86)'], os.environ['SystemRoot'])
    support.validate_devcon_files(receipt, temporary, os.environ['ProgramFiles(x86)'])
    executable = Path(args.ffmpeg).resolve(strict=True)
    require(executable.name == 'ffmpeg.exe' and executable.is_relative_to(temporary),
            'Use the actual pinned FFmpeg prepared inside this owned runner attempt.')
    runtime = verify_runtime(executable.parent)
    return receipt, dict(ffmpeg=str(executable), sha256=digest_file(executable), manifest=runtime)


class CaptureTask:
    """The ordinary service and callbacks on one tracked actual capture worker."""
    def __init__(self, service, device_id):
        from carr_library.audio.recording import RecordingOptions
        self.cancel, self.pause, self.stop = threading.Event(), threading.Event(), threading.Event()
        self.progress, self.states, self.result, self.error = [], [], None, None
        self.lock = threading.Lock()
        def progress(seconds):
            with self.lock:
                require(len(self.progress) < 10000, 'Capture progress exceeds its finite event bound.')
                self.progress.append(dict(seconds=seconds, monotonic=time.monotonic()))
        def state(value):
            with self.lock:
                require(len(self.states) < 1024, 'Capture state events exceed their finite bound.')
                self.states.append(dict(**asdict(value), monotonic=time.monotonic()))
        def run():
            try:
                self.result = service.capture(device_id, title='D04 actual owned Windows input',
                    options=RecordingOptions(max_seconds=60, sample_rate=RATE, channels=1, max_bytes=MAX_PCM_BYTES),
                    stop_requested=self.stop.is_set, cancelled=self.cancel.is_set,
                    pause_requested=self.pause.is_set, progress=progress, state_changed=state)
            except BaseException as error:
                self.error = error
        self.thread = threading.Thread(target=run, name='res04-real-input', daemon=True)

    def snapshot(self):
        with self.lock:
            return dict(progress=list(self.progress), states=list(self.states),
                        worker_alive=self.thread.is_alive(), result=self.result,
                        error=None if self.error is None else exception_record(self.error))

    def wait(self, predicate, *, seconds=30):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self.error is not None:
                raise self.error
            if predicate(self.snapshot()):
                return
            require(self.thread.is_alive(), 'The real recording ended before the requested control boundary.')
            time.sleep(.025)
        raise TimeoutError('The real input did not reach its bounded control boundary.')

    def close(self):
        self.cancel.set()
        if self.thread.ident is not None:
            self.thread.join(20)
        require(not self.thread.is_alive(), 'The actual capture worker did not retire.')
        owner = getattr(self.error, 'cleanup_owner', None)
        if owner is not None:
            owner.close()
            require(owner.quiescent_event.wait(5), 'A retained native capture owner is still live.')
        reservation = getattr(self.error, 'recording_reservation', None)
        if reservation is not None:
            require(reservation.close() and not reservation.cleanup_error, 'A retained recording reservation did not close.')
        return dict(status='PASS', worker_retired=True)


def exception_record(error):
    return dict(type=type(error).__name__, message=str(error), notes=list(getattr(error, '__notes__', ())),
                traceback=''.join(traceback.format_exception(error)))


def cleanup_all(actions, primary=None):
    """Every owner is attempted; a later cleanup error never hides the first error."""
    records, errors = [], []
    for label, action in actions:
        try:
            records.append(dict(owner=label, status='PASS', result=action()))
        except BaseException as error:
            records.append(dict(owner=label, status='FAIL', error=exception_record(error)))
            errors.append(error)
    if primary is not None:
        for error in errors:
            primary.add_note('Cleanup also failed: ' + type(error).__name__ + ': ' + str(error))
    return records, primary if primary is not None else (errors[0] if errors else None)


def close_player(player):
    player.close()
    status = player.status()
    require(player.native is not None and status.state == 'closed'
            and not (player.native._thread and player.native._thread.is_alive()),
            'The real WinMM player has not released its worker and native device.')
    return asdict(status)


def close_loopback(capture):
    native = capture._capture
    if native is None:
        return dict(status='NOT_OPENED')
    if not capture._finished:
        capture.__exit__(None, None, None)
    require(native._thread is not None and not native._thread.is_alive(),
            'The independent WASAPI capture worker has not retired.')
    evidence = capture.evidence()
    require(evidence.get('cleanup') == 'OWNED_RESOURCES_CLOSED',
            'The independent WASAPI owner has not confirmed native resource cleanup.')
    return dict(status='PASS', worker_retired=True, cleanup=evidence['cleanup'])


def wait_player(player, predicate, seconds=10):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        status = player.status()
        require(status.state not in ('error', 'unavailable'), 'Real WavePlayer failed: ' + str(status.error))
        if predicate(status):
            return asdict(status)
        time.sleep(.025)
    raise TimeoutError('The actual WavePlayer did not reach its bounded playback state.')


def validate_no_leases(broker, recording_root=None):
    snapshot = broker.snapshot()
    require(snapshot['leases'] == [], 'The real resource broker still holds an admission lease.')
    if recording_root is not None:
        require(not list(recording_root.glob('.pending-*')), 'An unfinished recording stage remains.')
    return snapshot


def observe_output_binding(endpoint_id, report, key):
    """Keep the real topology and partial waveOut evidence even if admission fails."""
    import windows_nvda_player_smoke as tones
    import windows_render_endpoints as topology
    binding = report[key] = {}
    report[key + '_render_topology'] = topology.observe_endpoints()
    tones.observe_player_device(endpoint_id, receipt=binding)
    return binding


def new_report(commit):
    return dict(schema=1, kind='res04-native-input-qualification', status='FAIL', source_commit=commit,
        started_utc=datetime.now(timezone.utc).isoformat(), pid=os.getpid(),
        rows={key: dict(status='NOT_RUN') for key in ROWS},
        scope='Original D04-B ordinary native Windows input on an owned signed virtual audio fixture',
        native_input='NOT_RUN', physical_microphone='NOT_RUN', physical_listening='NOT_RUN',
        manual_operator='NOT_RUN', dry_monitoring='NOT_RUN', D04_C='OPEN',
        application_build='NOT_RUN', application_installation='NOT_RUN', nvda='NOT_RUN', cleanup_errors=[])


def run(args, report):
    import windows_capture_endpoints as inputs
    import windows_nvda_player_smoke as tones
    import windows_nvda_reader_smoke as support
    from carr_library.audio.capture_types import AudioCancelled
    from carr_library.audio.recording import RecordingService
    from carr_library.audio.player import WavePlayer
    from carr_library.operations import ResourceBroker
    report['source_before'] = source_identity(args.source_commit)
    report['application'] = support.application_identity('source', require_uninstalled=True)
    receipt, runtime = admit_fixture(args)
    report.update(fixture_receipt_sha256=digest_file(args.fixture_receipt), fixture=receipt, runtime=runtime,
                  microphone_policy=permission_observation())
    endpoint = support.selected_render_endpoint(receipt)
    root = args.report.parent / 'actual'
    root.mkdir()
    library = root / 'library'
    library.mkdir()
    broker = ResourceBroker.for_app(library)
    service = RecordingService(library, ffmpeg=args.ffmpeg, broker=broker)
    actions, tasks, primary, active_row = [], [], None, 'capture'
    try:
        report['rows'][active_row]['status'] = 'IN_PROGRESS'
        devices = service.devices()
        report['input_inventory'] = [asdict(device) for device in devices]
        observation = inputs.observe_capture_inputs()
        report['input_before'] = observation
        selected = inputs.select_input(devices, observation, receipt['audio_endpoint']['device_ids'][0])
        report['selected_input'] = selected
        observe_output_binding(endpoint['endpoint_id'], report, 'output_before')
        output_id = report['output_before']['selected']['index']
        stimulus = root / 'generated-six-tone-stimulus.wav'
        report['stimulus'] = tones.write_source(stimulus)
        player = WavePlayer()
        actions.append(('stimulus WavePlayer', lambda: close_player(player)))
        require(player.native is not None, 'The stimulus must use the actual native WavePlayer.')
        player.play(stimulus, device_id=output_id)
        report['stimulus_started'] = wait_player(player, lambda status: status.state == 'playing' and status.position_frames > 0)
        task = CaptureTask(service, selected['device']['id'])
        tasks.append(task)
        actions.insert(0, ('capture worker', task.close))
        task.thread.start()
        task.wait(lambda row: bool(row['progress']) and row['progress'][-1]['seconds'] >= SEGMENT_SECONDS)
        task.pause.set()
        task.wait(lambda row: bool(row['states']) and row['states'][-1]['state'] == 'paused')
        paused = task.snapshot()
        require(paused['states'][-1]['frames'] >= SEGMENT_SECONDS * RATE, 'Pause has no complete first retained segment.')
        parts = list(service.root.glob('.pending-recording-*/segment-*.wav'))
        require(len(parts) == 1, 'Pause must retire the sole real input segment before acknowledgement.')
        first_info, first_pcm, _ = pcm16(parts[0])
        first_hash = digest_file(parts[0])
        (root / 'first-segment-observed-paused.wav').write_bytes(parts[0].read_bytes())
        time.sleep(.6)
        stable = task.snapshot()
        require(stable['states'] == paused['states'] and stable['progress'] == paused['progress']
                and stable['worker_alive'] and digest_file(parts[0]) == first_hash
                and stable['states'][-1]['frames'] == first_info['frames'],
                'Paused wall time advanced PCM, progress or the actual input owner.')
        pause_frames = first_info['frames']
        task.pause.clear()
        task.wait(lambda row: row['states'][-1]['state'] == 'recording'
                  and sum(item['state'] == 'recording' for item in row['states']) == 2)
        task.wait(lambda row: row['progress'][-1]['seconds'] >= pause_frames / RATE + SEGMENT_SECONDS)
        task.stop.set()
        task.thread.join(25)
        require(not task.thread.is_alive(), 'Stop did not retire the actual capture worker.')
        if task.error is not None:
            raise task.error
        require(task.result is not None and task.result['completion'] == 'stopped', 'Stop did not publish an actual completed take.')
        take = Path(task.result['path'])
        report['rows']['capture'] = verify_joined_take(take, task.result, first_pcm)
        report['native_input'] = selected['device']['backend'].upper() + '_ACTUALLY_CAPTURED'
        events = task.snapshot()
        states = [row['state'] for row in events['states']]
        progress = [row['seconds'] for row in events['progress']]
        require([value for value in states if value in ('recording', 'paused')] == ['recording', 'paused', 'recording']
                and states[-1] == 'finalizing'
                and progress and all(type(value) in (int, float) and math.isfinite(value) for value in progress)
                and all(left <= right for left, right in zip(progress, progress[1:])),
                'The real recording/pause/resume state sequence is incomplete.')
        report['rows']['controls'] = dict(status='PASS', events=events, paused_before=paused,
            paused_after=stable, observed_pause_seconds=.6, paused_pcm_sha256=first_info['pcm_sha256'],
            terminal_state_source='actual published completion receipt', terminal_state=task.result['completion'])
        validate_no_leases(broker, service.root)
        active_row = 'cancel'
        report['rows'][active_row]['status'] = 'IN_PROGRESS'
        before = directory_hashes(service.root)
        saved = service.list()
        cancelled = CaptureTask(service, selected['device']['id'])
        tasks.append(cancelled)
        actions.insert(0, ('cancelled capture worker', cancelled.close))
        cancelled.thread.start()
        cancelled.wait(lambda row: bool(row['progress']) and row['progress'][-1]['seconds'] >= .3)
        cancelled.cancel.set()
        cancelled.thread.join(25)
        require(not cancelled.thread.is_alive() and isinstance(cancelled.error, AudioCancelled)
                and cancelled.result is None, 'The separate actual capture did not terminate with AudioCancelled.')
        require(directory_hashes(service.root) == before and service.list() == saved,
                'Cancel published a new take or changed the earlier WAV/receipt.')
        report['rows']['cancel'] = dict(status='PASS', events=cancelled.snapshot(),
            before_sha256=before, after_sha256=directory_hashes(service.root),
            broker=validate_no_leases(broker, service.root), new_take_published=False)
        player.stop()
        require(player.status().state == 'stopped', 'The stimulus player did not stop after the actual capture.')
        active_row = 'reopen'
        report['rows'][active_row]['status'] = 'IN_PROGRESS'
        reopened = RecordingService(library, ffmpeg=args.ffmpeg, broker=broker).get(task.result['id'])
        require(reopened == task.result and directory_hashes(service.root) == before, 'A fresh RecordingService did not reopen the exact take.')
        report['rows']['reopen'] = dict(status='PASS', receipt=reopened, sha256=before,
            independent_pcm=verify_joined_take(take, reopened, first_pcm)['independent_pcm'])
        save(args.report, report)
        active_row = 'edit'
        report['rows'][active_row]['status'] = 'IN_PROGRESS'
        report['rows']['edit'], report['rows']['mix_export'] = edit_and_mix(take, root / 'production', args.ffmpeg, broker)
        active_row = 'playback'
        report['rows'][active_row]['status'] = 'IN_PROGRESS'
        report['input_after'] = inputs.observe_capture_inputs()
        require(report['input_after'] == observation
                and inputs.select_input(service.devices(), report['input_after'],
                    receipt['audio_endpoint']['device_ids'][0]) == selected, 'The actual input binding changed after capture.')
        observe_output_binding(endpoint['endpoint_id'], report, 'output_after')
        require(report['output_after'] == report['output_before'], 'The native output binding changed before master playback.')
        master = Path(report['rows']['mix_export']['results']['wav']['output'])
        player_master = WavePlayer()
        actions.append(('master WavePlayer', lambda: close_player(player_master)))
        capture = support.create_render_capture(receipt, root / 'master-wasapi-loopback.wav')
        actions.append(('independent WASAPI loopback', lambda: close_loopback(capture)))
        playback_error = None
        try:
            with capture:
                player_master.play(master, device_id=output_id)
                started = wait_player(player_master, lambda status: status.state == 'playing' and status.position_frames > 0)
                completed = wait_player(player_master, lambda status: status.state == 'completed', seconds=15)
                require(completed['position_frames'] == completed['total_frames'] == round(8.9 * RATE),
                        'The real master player did not consume the exact exported frame range.')
                time.sleep(.2)
        except BaseException as error:
            playback_error = error
            raise
        finally:
            try:
                report['wasapi_capture'] = capture.evidence()
            except BaseException as evidence_error:
                report['wasapi_evidence_error'] = exception_record(evidence_error)
                if playback_error is None:
                    raise
                playback_error.add_note('WASAPI evidence read also failed: ' + str(evidence_error))
        samples, rate, descriptor = tones.captured_mono(capture.path, support)
        proof = tones.match_tone_sequence(samples, rate, speed=1.0)
        report['rows']['playback'] = dict(status='PASS', started=started, completed=completed,
            master_sha256=digest_file(master), wasapi=report['wasapi_capture'], tone_proof=proof,
            negotiated_format=descriptor, captured_sha256=digest_file(capture.path))
        admit_fixture(args)
        require(digest_file(args.fixture_receipt) == report['fixture_receipt_sha256']
                and digest_file(args.ffmpeg) == runtime['sha256'], 'An admitted fixture/runtime changed during actual execution.')
    except BaseException as error:
        primary = error
        if report['rows'][active_row]['status'] != 'PASS':
            report['rows'][active_row] = dict(status='FAIL', error=exception_record(error))
    finally:
        report['capture_tasks_before_cleanup'] = [task.snapshot() for task in tasks]
        actions.append(('ordinary resource broker', lambda: validate_no_leases(broker, service.root)))
        report['owner_cleanup'], primary = cleanup_all(actions, primary)
        report['capture_tasks_after_cleanup'] = [task.snapshot() for task in tasks]
        report['cleanup_errors'] = [row for row in report['owner_cleanup'] if row['status'] != 'PASS']
        if isinstance(primary, inputs.topology.InventoryCleanupPending):
            report['cleanup_errors'].append(dict(owner='native topology observer', status='FAIL',
                                                 error=exception_record(primary)))
        report['rows']['cleanup'] = dict(status='PENDING_FIXTURE_CLEANUP' if not report['cleanup_errors'] else 'FAIL',
                                        owners=report['owner_cleanup'])
        try:
            report['source_after'] = source_identity(args.source_commit)
            require(report['source_after'] == report['source_before'], 'The exact tracked source changed during qualification.')
            report['imported_module_sha256'] = support.module_origins('source', required_modules=(
                'carr_library.audio.recording', 'carr_library.audio.windows_recording',
                'carr_library.audio.clips', 'carr_library.audio.production', 'carr_library.audio.player',
                'carr_library.audio.playback', 'carr_library.operations.broker'))
            require(digest_file(args.ffmpeg) == runtime['sha256']
                    and digest_file(args.fixture_receipt) == report['fixture_receipt_sha256'],
                    'The exact runtime or signed fixture receipt changed by source postflight.')
            report['rows']['source'] = dict(status='PASS', head=args.source_commit,
                source_unchanged=True, runtime_sha256=digest_file(args.ffmpeg),
                fixture_unchanged=digest_file(args.fixture_receipt) == report['fixture_receipt_sha256'])
        except BaseException as error:
            report['rows']['source'] = dict(status='FAIL', error=exception_record(error))
            if primary is None:
                primary = error
            else:
                primary.add_note('Source postflight also failed: ' + str(error))
        if primary is not None:
            report['error'] = exception_record(primary)
        report['status'] = 'NATIVE_PASS_PENDING_FIXTURE_CLEANUP' if primary is None else 'FAIL'
        report['finished_native_utc'] = datetime.now(timezone.utc).isoformat()
        save(args.report, report)
    if primary is not None:
        raise primary


def finalize(args):
    report = read_json(args.report)
    primary = None
    try:
        require(report.get('source_commit') == args.source_commit and set(report.get('rows', {})) == set(ROWS),
                'The final native report belongs to another source or predicate set.')
        audio = read_json(args.audio_cleanup)
        before = report['fixture']['audio_endpoint']
        for key in ('run_id', 'run_attempt', 'work_directory', 'device_ids', 'preparation', 'initial_state',
                    'download', 'files', 'signatures', 'installed_driver', 'held_inputs_unchanged'):
            require(audio.get(key) == before.get(key), 'Signed fixture identity changed before cleanup: ' + key)
        journal = audio.get('loopback_registry')
        require(audio.get('cleanup') == 'PASS' and not audio.get('cleanup_errors')
                and type(journal) is dict and journal.get('cleanup') == 'PASS'
                and set(journal.get('cleanup_verified_absent', ())) == set(journal.get('created_keys', ()))
                and not journal.get('pending_key') and not journal.get('cleanup_error'),
                'The owned signed fixture or its owned registry changes did not clean up.')
        require(report['rows']['cleanup']['status'] == 'PENDING_FIXTURE_CLEANUP'
                and not report['cleanup_errors'], 'The actual input/playback owners failed cleanup.')
        report['rows']['cleanup'].update(status='PASS', fixture_cleanup=audio,
            cleanup_receipt_sha256=digest_file(args.audio_cleanup))
        require(source_identity(args.source_commit) == report['source_before'] == report['source_after'],
                'Final source differs from the native pre/post source identity.')
        contracts = read_json(args.contracts)
        require(contracts.get('status') == 'PASS' and contracts.get('tests', 0) > 0
                and all(contracts.get(key) == 0 for key in ('failures', 'errors', 'skipped', 'expected_failures', 'unexpected_successes'))
                and contracts.get('qualifier_sha256') == {path: report['source_before']['tracked_sha256'][path]
                                                        for path in QUALIFIER_PATHS},
                'Complete source contract results do not bind to the exact executed qualifier.')
        report['source_contracts'] = contracts
        require(report['status'] == 'NATIVE_PASS_PENDING_FIXTURE_CLEANUP'
                and all(report['rows'][key]['status'] == 'PASS' for key in ROWS),
                'Every frozen D04-B predicate must pass; an earlier native failure cannot be promoted.')
        report['status'] = 'PASS'
    except BaseException as error:
        primary = error
        report['status'] = 'FAIL'
        report['finalization_error'] = exception_record(error)
    report['finalized_utc'] = datetime.now(timezone.utc).isoformat()
    save(args.report, report)
    print(json.dumps(dict(status=report['status'], rows={key: value['status'] for key, value in report['rows'].items()},
                          source_commit=args.source_commit, report=str(args.report)), ensure_ascii=False), flush=True)
    if primary is not None:
        raise primary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--fixture-receipt', type=Path)
    parser.add_argument('--ffmpeg', type=Path)
    parser.add_argument('--finalize', action='store_true')
    parser.add_argument('--audio-cleanup', type=Path)
    parser.add_argument('--contracts', type=Path)
    args = parser.parse_args(argv)
    sys.path[:0] = [str(CHECKOUT / 'src'), str(CHECKOUT / 'scripts'), str(CHECKOUT)]
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode == 1,
            'Run the qualifier with the exact interpreter using -I -B -X utf8.')
    if args.finalize:
        require(args.audio_cleanup is not None and args.contracts is not None, 'Finalization requires actual cleanup and source contracts.')
        finalize(args)
        return 0
    require(args.fixture_receipt is not None and args.ffmpeg is not None, 'Actual input requires the signed fixture and pinned FFmpeg.')
    require(not args.report.exists(), 'Preserve every previous result; use a new report path.')
    report = new_report(args.source_commit)
    try:
        run(args, report)
    except BaseException as error:
        report['status'] = 'FAIL'
        report.setdefault('error', exception_record(error))
        save(args.report, report)
        print(json.dumps(dict(status='FAIL', error=report['error'], report=str(args.report)), ensure_ascii=False), flush=True)
        return 1
    print(json.dumps(dict(status=report['status'], rows={key: row['status'] for key, row in report['rows'].items()},
                          report=str(args.report)), ensure_ascii=False), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
