"""Incoming recording control assertions on the retained current capture owner.

Actual FFmpeg supplies synthetic PCM. No physical microphone, output device or
acoustic monitoring quality is qualified by these tests.
"""
from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
import wave

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import playback, recording
from carr_library.audio.cleanup import AudioCleanupPending, CleanupOwner
from carr_library.audio.recording import AudioCancelled
from carr_library.library_backup import restore_backup
from carr_library.operations import ResourceBroker
from tests.audio.test_recording_pause import capture, paused_capture
from tests.audio.test_recording_monitor import monitored


def pcm(path):
    with wave.open(str(path), 'rb') as stream:
        return stream.readframes(stream.getnframes())


def test_actual_pause_retains_exact_quiescent_part_bytes_and_monotone_progress(capture, monkeypatch):
    real_run, parts, active, progress = recording.run_process, [], [False], []
    pause, requested = threading.Event(), [False]
    def run(command, **options):
        assert not active[0], 'Two capture families overlapped.'
        active[0] = True
        try:
            result = real_run(command, **options)
            parts.append(pcm(Path(options['cwd']) / 'part.wav'))
            return result
        finally:
            active[0] = False
    def observed(seconds):
        progress.append(seconds)
        if not requested[0] and seconds >= .15:
            requested[0] = True
            pause.set()
    errors = []
    def changed(state, seconds):
        if state == 'paused':
            try:
                assert not active[0] and len(parts) == 1
                before = tuple(parts)
                time.sleep(.06)
                assert tuple(parts) == before
            except Exception as error:
                errors.append(error)
            finally:
                pause.clear()
    monkeypatch.setattr(recording, 'run_process', run)
    result = capture.service.capture(capture.device.id, options=capture.options,
        pause_requested=pause.is_set, state_changed=changed, progress=observed)
    assert not errors and len(parts) == 2 and not active[0]
    assert pcm(result['path']) == b''.join(parts)
    assert progress == sorted(progress)
    assert result['audio']['frames'] == sum(len(part) // 2 for part in parts)
    assert result['capture']['parts'] == [
        {'frames': len(part) // 2, 'pcm_sha256': sha256(part).hexdigest()} for part in parts]
    assert capture.service.get(result['id']) == result


def test_cancelled_paused_take_preserves_existing_original_bytes(capture):
    original = capture.service.capture(capture.device.id, options=capture.options)
    before = Path(original['path']).read_bytes()
    stopped = threading.Event()
    with pytest.raises(AudioCancelled):
        paused_capture(capture, cancel=stopped,
            on_pause=lambda pause, seconds: stopped.set())
    assert Path(original['path']).read_bytes() == before
    assert capture.service.list() == (original,)
    assert not list(capture.service.root.glob('.pending-*'))


def test_initial_pause_timeout_never_opens_input_or_publishes_empty_audio(capture, monkeypatch):
    monkeypatch.setattr(recording, 'MAX_PAUSED_SECONDS', .02)
    paused_at = []
    def changed(state, seconds):
        if state == 'paused':
            paused_at.append(time.monotonic())
            assert seconds == 0
    with pytest.raises(AudioCancelled, match='No audio was captured'):
        capture.service.capture(capture.device.id, options=capture.options,
            pause_requested=lambda: True, state_changed=changed)
    assert paused_at and time.monotonic() - paused_at[0] < 1
    assert not capture.calls and not list(capture.service.root.glob('*.wav'))
    assert not list(capture.service.root.glob('.pending-*'))


def test_default_capture_never_opens_output_and_keeps_exact_current_receipt_variants(capture, monkeypatch):
    monkeypatch.setattr(capture.service, '_new_monitor',
        lambda: pytest.fail('Default recording opened a monitor.'))
    controlled = capture.service.capture(capture.device.id, options=capture.options,
        pause_requested=lambda: False)
    assert controlled['schema'] == 'carr-recording/3' and 'capture' in controlled
    assert 'monitor' not in controlled
    ordinary = capture.service.capture(capture.device.id, options=capture.options)
    assert ordinary['schema'] == 'carr-recording/1'
    assert not {'capture', 'segments', 'monitor', 'monitoring'} & ordinary.keys()
    assert capture.service.get(controlled['id']) == controlled
    assert capture.service.get(ordinary['id']) == ordinary


@pytest.mark.parametrize('restore', [False, True], ids=['changed-bytes', 'change-and-restore'])
def test_actual_child_cannot_replace_part_after_held_pcm_hash(capture, monkeypatch, restore):
    actual, attempts = capture.service._pcm_digest, []
    def checked(path, cancelled, *, allow_empty=False):
        digest = actual(path, cancelled, allow_empty=allow_empty)
        if Path(path).name == 'part.wav' and not attempts:
            code = (
                "import os,sys; from pathlib import Path\n"
                "p=Path(sys.argv[1]); before=p.stat(); data=p.read_bytes()\n"
                "try:\n"
                " with p.open('r+b') as f:\n"
                "  f.seek(len(data)-1); f.write(bytes([data[-1]^1])); f.flush(); os.fsync(f.fileno())\n"
                "  if sys.argv[2]=='restore':\n"
                "   f.seek(len(data)-1); f.write(data[-1:]); f.flush(); os.fsync(f.fileno())\n"
                " if sys.argv[2]=='restore': os.utime(p,ns=(before.st_atime_ns,before.st_mtime_ns))\n"
                " print('changed')\n"
                "except PermissionError: print('blocked')\n")
            child = subprocess.run([sys.executable, '-I', '-B', '-c', code,
                str(path), 'restore' if restore else 'keep'], capture_output=True, check=True, timeout=10)
            attempts.append(child.stdout.strip())
        return digest
    monkeypatch.setattr(capture.service, '_pcm_digest', checked)
    if os.name == 'nt':
        result = capture.service.capture(capture.device.id, options=capture.options,
            pause_requested=lambda: False)
        assert attempts == [b'blocked']
        assert capture.service.get(result['id']) == result
    else:
        with pytest.raises((ValueError, RuntimeError), match='changed'):
            capture.service.capture(capture.device.id, options=capture.options,
                pause_requested=lambda: False)
        assert attempts == [b'changed']
        assert not list(capture.service.root.glob('*.wav'))
        assert not list(capture.service.root.glob('*.json'))
    assert len(capture.calls) == 1 and not capture.calls[0]['active']
    assert not list(capture.service.root.glob('.pending-*'))


def test_input_and_output_pending_owners_both_hold_current_stage_and_admission(monitored, monkeypatch):
    input_quiet, output_quiet = threading.Event(), threading.Event()
    child = CleanupOwner(input_quiet.is_set)
    class Output:
        @property
        def monitor_quiescent(self):
            return output_quiet.is_set()
        def start_monitor(self, **options):
            assert options['device_id'] == 3
            return SimpleNamespace(device_name='Synthetic monitor output')
        def stop(self):
            if not output_quiet.is_set():
                raise playback.PlaybackError('Actual output shutdown remains pending.')
        def confirm_monitor_shutdown(self):
            return output_quiet.is_set()
    monkeypatch.setattr(monitored.service, '_new_monitor', Output)
    def pending(command, **options):
        path = Path(options['cwd']) / 'part.wav'
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((1, 2, 24000, 0, 'NONE', 'PCM'))
            stream.writeframes(b'\0\0' * 100)
        raise AudioCleanupPending('Input family remains owned.', cleanup_owner=child)
    monkeypatch.setattr(recording, 'run_process', pending)
    owner = reservation = None
    try:
        with pytest.raises(AudioCleanupPending) as failure:
            monitored.service.capture(monitored.device.id, options=monitored.options,
                pause_requested=lambda: False, monitor=True, monitor_device_id=3)
        owner, reservation = failure.value.cleanup_owner, failure.value.recording_reservation
        assert owner is not child and not owner.quiescent
        input_quiet.set()
        assert child.close()
        owner.close()
        assert child.quiescent and not owner.quiescent
        assert reservation.runtime_context is not None and reservation.directory.is_dir()
        assert reservation.lease is not None and recording._CAPTURE.locked()
        assert not list(monitored.service.root.glob('*.json'))
        output_quiet.set()
        owner.close()
        assert owner.quiescent_event.wait(5)
        assert reservation.close()
    finally:
        input_quiet.set()
        output_quiet.set()
        child.close()
        if owner is not None:
            owner.close()
            assert owner.quiescent_event.wait(5)
            assert reservation.close()
    assert not recording._CAPTURE.locked()
    assert not list(monitored.service.root.glob('.pending-*'))
    assert ResourceBroker.for_app(monitored.app.root).snapshot()['leases'] == []


def test_recording_studio_reference_cannot_reseal_a_different_part_hash(capture, monkeypatch):
    from carr_library.audio import backup
    from carr_library.audio.jobs import read_json
    from carr_library.operations._state import atomic_json
    from carr_library.ui.recording_dialog import create_recording_project
    result = capture.service.capture(capture.device.id, options=capture.options,
        pause_requested=lambda: False)
    controller = create_recording_project(capture.app.root, result['id'], title='Retained paused take')
    value = read_json(controller.project_path)
    value['source_reference']['receipt']['capture']['parts'][0]['pcm_sha256'] = '0' * 64
    atomic_json(controller.project_path, value, replace=True)
    with pytest.raises(ValueError, match='PCM|part|recording'):
        backup.input_assets(controller.project_path, controller.output_dir)
    assert capture.service.get(result['id']) == result


def test_crash_segment_bytes_roundtrip_passively_and_unadmitted_segment_refuses_backup(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    stage = app.root / 'state' / 'studio' / 'recordings' / '.pending-recording-abcdefgh'
    stage.mkdir(parents=True)
    (stage / 'segment-000.wav').write_bytes(b'partial-owned-pcm')
    (stage / 'segment-127.wav').write_bytes(b'')
    archive, restored = tmp_path / 'snapshot', tmp_path / 'restored'
    digest = app.backup(archive)
    restore_backup(archive, restored, expected_manifest_sha256=digest)
    relative = stage.relative_to(app.root)
    assert (restored / relative / 'segment-000.wav').read_bytes() == b'partial-owned-pcm'
    assert (restored / relative / 'segment-127.wav').read_bytes() == b''
    assert {path.name for path in recording.unverified_recording_files(restored)} == {
        'segment-000.wav', 'segment-127.wav'}
    (restored / relative / 'segment-128.wav').write_bytes(b'not-admitted')
    with pytest.raises(ValueError, match='unsupported'):
        LibraryApp(restored).backup(tmp_path / 'rejected')


@pytest.mark.parametrize('name,accepted', [
    ('capture.wav', True), ('segment-000.wav', True), ('segment-127.wav', True),
    ('segment-128.wav', False), ('segment-0.wav', False), ('segment-999.wav', False),
    ('../segment-000.wav', False), ('segment-000.wav.exe', False),
], ids=['joined', 'first', 'last', 'overflow', 'short', 'oversized', 'parent', 'suffix'])
def test_only_bounded_owned_segment_stage_names_reach_the_single_backup_owner(name, accepted):
    from carr_library import recording_backup
    relative = 'state/studio/recordings/.pending-recording-abcdefgh/' + name
    assert recording.is_recording_stage_name(name) is accepted
    assert recording_backup.is_state_path(relative) is accepted
