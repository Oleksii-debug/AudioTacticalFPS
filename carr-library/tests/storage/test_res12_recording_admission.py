"""Native recording/backup admission; synthetic PCM only, no device access."""
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import wave

import pytest

from carr_library.audio import recording_backup as rb
from carr_library.audio.recording import RecordingOptions, RecordingService
from carr_library.operations._locks import NativeLock


def namespace(root):
    directory = root / rb.DIRECTORY
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def assert_available(directory):
    owner = NativeLock(directory / '.recording.lock')
    assert owner.acquire()
    owner.release()


@pytest.mark.parametrize('operation', ['inventory', 'guard', 'validate'])
def test_cancelled_before_any_path_lookup(tmp_path, monkeypatch, operation):
    def forbidden(*args, **kwargs):
        pytest.fail('A cancelled operation accessed a path')
    monkeypatch.setattr(rb, 'local_path', forbidden)
    with pytest.raises(InterruptedError):
        if operation == 'inventory':
            rb.state_paths(tmp_path, cancelled=lambda: True)
        elif operation == 'validate':
            rb.validate_state_tree(None, tmp_path, cancelled=lambda: True)
        else:
            with rb.snapshot_guard(tmp_path, cancelled=lambda: True):
                pytest.fail('Cancelled guard yielded')


@pytest.mark.parametrize('payload', [b'\x00', b'X', b'\xff', b'foreign bytes'])
@pytest.mark.parametrize('operation', ['guard', 'inventory', 'validate'])
def test_foreign_lock_bytes_are_never_admitted_or_removed(tmp_path, operation, payload):
    directory = namespace(tmp_path)
    lock = directory / '.recording.lock'
    lock.write_bytes(payload)
    try:
        if operation == 'inventory':
            rb.state_paths(tmp_path)
        elif operation == 'validate':
            rb.validate_state_tree(None, tmp_path)
        else:
            with rb.snapshot_guard(tmp_path):
                pass
    except (ValueError, RuntimeError):
        rejected = True
    else:
        rejected = False
    assert lock.is_file(), 'foreign lock file disappeared'
    assert lock.read_bytes() == payload, 'foreign lock bytes changed'
    assert rejected, 'foreign lock data was accepted'


@pytest.mark.parametrize('with_empty_file', [False, True])
def test_snapshot_and_capture_use_same_native_lock(tmp_path, with_empty_file):
    directory = namespace(tmp_path)
    path = directory / '.recording.lock'
    if with_empty_file:
        path.touch()
    owner = NativeLock(path)
    assert owner.acquire()
    try:
        with pytest.raises(RuntimeError, match='active'):
            with rb.snapshot_guard(tmp_path):
                pytest.fail('Active capture admitted into backup')
    finally:
        owner.release()
    with rb.snapshot_guard(tmp_path):
        contender = NativeLock(path)
        assert not contender.acquire()
    assert_available(directory)


def test_replaced_recording_directory_refused_before_guard_handoff(tmp_path, monkeypatch):
    directory = namespace(tmp_path)
    old = directory.with_name('old-recordings')
    original = directory / ('a' * 32 + '.wav')
    original.write_bytes(b'original')
    actual = rb.regular
    replaced = False
    def swap_after_stat(path, *, directory=False):
        nonlocal replaced
        info = actual(path, directory=directory)
        if directory and not replaced and Path(path) == original.parent:
            replaced = True
            original.parent.rename(old)
            original.parent.mkdir()
            (original.parent / original.name).write_bytes(b'replacement')
        return info
    monkeypatch.setattr(rb, 'regular', swap_after_stat)
    with pytest.raises(ValueError, match='changed'):
        with rb.snapshot_guard(tmp_path):
            pytest.fail('Guard yielded for a different directory identity')
    assert replaced
    assert (old / original.name).read_bytes() == b'original'
    assert original.read_bytes() == b'replacement'
    assert_available(directory)


@pytest.mark.skipif(os.name == 'nt', reason='POSIX permits writing an advisory lock leaf')
@pytest.mark.parametrize('change', ['same-inode-write', 'replaced-leaf'])
def test_foreign_bytes_arriving_under_guard_are_preserved(tmp_path, change):
    directory = namespace(tmp_path)
    path = directory / '.recording.lock'
    moved = directory / 'old-lock'
    with pytest.raises(RuntimeError, match='changed'):
        with rb.snapshot_guard(tmp_path):
            if change == 'replaced-leaf':
                path.rename(moved)
            path.write_bytes(b'foreign replacement')
    assert path.read_bytes() == b'foreign replacement'
    path.unlink()
    assert_available(directory)


@pytest.mark.parametrize('phase', ['cancel-after-metadata', 'caller-cancel', 'caller-error'])
def test_abort_releases_guard_without_touching_originals(tmp_path, monkeypatch, phase):
    directory = namespace(tmp_path)
    path = directory / ('a' * 32 + '.wav')
    path.write_bytes(b'inert original')
    cancelled = threading.Event()
    if phase == 'cancel-after-metadata':
        actual = rb.regular
        def stop_after_stat(path, *, directory=False):
            info = actual(path, directory=directory)
            if directory:
                cancelled.set()
            return info
        monkeypatch.setattr(rb, 'regular', stop_after_stat)
    failure = OSError if phase == 'caller-error' else InterruptedError
    with pytest.raises(failure):
        with rb.snapshot_guard(tmp_path, cancelled=cancelled.is_set):
            assert phase != 'cancel-after-metadata'
            if phase == 'caller-error':
                raise OSError('synthetic ENOSPC')
            cancelled.set()
            rb.state_paths(tmp_path, cancelled=cancelled.is_set)
    assert path.read_bytes() == b'inert original'
    assert_available(directory)


@pytest.mark.skipif(not hasattr(os, 'fork'), reason='POSIX fork descriptor inheritance')
def test_abrupt_snapshot_exit_does_not_leave_lock_in_forked_child(tmp_path):
    directory = namespace(tmp_path)
    ready, stop, done = (tmp_path / name for name in ('ready', 'stop', 'done'))
    code = '''import os, sys, time
from pathlib import Path
from carr_library.audio.recording_backup import snapshot_guard
root, ready, stop, done = map(Path, sys.argv[1:])
with snapshot_guard(root):
    pid = os.fork()
    if pid == 0:
        ready.write_text(str(os.getpid()))
        deadline = time.monotonic() + 10
        while not stop.exists() and time.monotonic() < deadline:
            time.sleep(.02)
        done.touch()
        os._exit(0)
    deadline = time.monotonic() + 5
    while not ready.exists() and time.monotonic() < deadline:
        time.sleep(.02)
    os._exit(79 if ready.exists() else 78)
'''
    env = dict(os.environ)
    package_root = str(Path(rb.__file__).resolve().parents[2])
    env['PYTHONPATH'] = package_root + os.pathsep + env.get('PYTHONPATH', '')
    try:
        result = subprocess.run([sys.executable, '-c', code, str(tmp_path), str(ready), str(stop), str(done)],
                                env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
        assert result.returncode == 79 and ready.exists()
        assert not done.exists(), 'Child must still be alive when testing recovery'
        assert_available(directory)
    finally:
        stop.touch()
        deadline = time.monotonic() + 3
        while ready.exists() and not done.exists() and time.monotonic() < deadline:
            time.sleep(.02)


def make_receipt(directory, schema, rate, channels):
    identity = 'a' * 32
    path = directory / (identity + '.wav')
    frame_count = 64
    pcm = bytes(range(2 * channels * frame_count)) if channels == 1 else bytes(range(256))
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(channels)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(pcm)
    options = RecordingOptions(max_seconds=1, sample_rate=rate, channels=channels)
    value = {'schema': 'carr-recording/' + str(schema), 'id': identity, 'filename': path.name,
             'title': 'Синтетичний запис', 'created': '2026-11-27T10:00:00+00:00',
             'source': {'kind': 'microphone', 'backend': 'winmm' if schema == 3 else 'dshow',
                        'device_id': 'b' * 64, 'name': 'Synthetic; never opened'},
             'runtime_sha256' if schema == 3 else 'ffmpeg_sha256': 'c' * 64,
             'completion': 'stopped', 'audio': RecordingService._audio(path, options, lambda: False),
             'limits': asdict(options)}
    if schema != 1:
        split = 32 * channels * 2
        value.update(segments=[{'start_frame': 0, 'frames': 32, 'pcm_sha256': sha256(pcm[:split]).hexdigest(),
                                'ended_by': 'paused'},
                               {'start_frame': 32, 'frames': 32, 'pcm_sha256': sha256(pcm[split:]).hexdigest(),
                                'ended_by': 'stopped'}],
                     monitoring={'enabled': False, 'output_identity': None, 'submitted_frames': 0,
                                 'dropped_frames': 0},
                     timeline='Retained PCM frames only; paused wall time is omitted. Review joins before use.')
    receipt = path.with_suffix('.json')
    receipt.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    return path, receipt, value


@pytest.mark.parametrize('schema', [1, 2, 3])
@pytest.mark.parametrize('rate', [16000, 24000, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('fault', ['none', 'missing-original', 'same-size-pcm-change', 'forged-device',
                                   'wrong-identity', 'wrong-pcm-format'])
def test_recording_receipts_survive_independent_tree_copy_without_authority(tmp_path, monkeypatch,
                                                                    schema, rate, channels, fault):
    source = tmp_path / 'джерело'
    directory = namespace(source)
    wav, receipt, data = make_receipt(directory, schema, rate, channels)
    stage = directory / '.pending-recording-abcdefgh'
    stage.mkdir()
    (stage / 'capture.wav').write_bytes(b'')
    (stage / 'segment-000.wav').write_bytes(b'inert unfinished PCM')
    def forbidden(*args, **kwargs):
        pytest.fail('Backup attempted native microphone or runtime access')
    monkeypatch.setattr(RecordingService, '_runtime', forbidden, raising=False)
    monkeypatch.setattr(RecordingService, 'devices', forbidden, raising=False)
    destination = tmp_path / 'відновлення'
    destination.mkdir()
    with rb.snapshot_guard(source):
        rb.validate_state_tree(None, source)
        files = rb.state_paths(source)
        assert len(files) == 4
        expected = {p.relative_to(source): sha256(p.read_bytes()).hexdigest() for p in files}
        for file in files:
            target = destination / file.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, target)
    received = destination / wav.relative_to(source)
    saved = destination / receipt.relative_to(source)
    assert not (received.parent / '.recording.lock').exists()
    assert {p.relative_to(destination): sha256(p.read_bytes()).hexdigest()
            for p in rb.state_paths(destination)} == expected
    if fault == 'missing-original':
        received.unlink()
    elif fault == 'same-size-pcm-change':
        raw = bytearray(received.read_bytes())
        raw[-1] ^= 0x80
        received.write_bytes(raw)
    elif fault == 'forged-device':
        data['source']['backend'] = 'network'
        saved.write_text(json.dumps(data), encoding='utf-8')
    elif fault == 'wrong-identity':
        data['id'] = 'd' * 32
        saved.write_text(json.dumps(data), encoding='utf-8')
    elif fault == 'wrong-pcm-format':
        data['audio']['channels'] = 3 - channels
        saved.write_text(json.dumps(data), encoding='utf-8')
    if fault == 'none':
        rb.validate_state_tree(None, destination)
    else:
        with pytest.raises(ValueError):
            rb.validate_state_tree(None, destination)
    assert {p.relative_to(source): sha256(p.read_bytes()).hexdigest()
            for p in rb.state_paths(source)} == expected


@pytest.mark.parametrize('name', ['segment-128.wav', 'segment-00.wav', 'outside.txt', 'manifest.json'])
def test_unregistered_crash_stage_file_is_rejected(tmp_path, name):
    directory = namespace(tmp_path)
    stage = directory / '.pending-recording-abcdefgh'
    stage.mkdir()
    (stage / name).write_bytes(b'opaque')
    with pytest.raises(ValueError):
        rb.state_paths(tmp_path)


@pytest.mark.parametrize('limit', ['MAX_FILES', 'MAX_SNAPSHOT_BYTES'])
def test_pending_stage_budget_is_enforced(tmp_path, monkeypatch, limit):
    directory = namespace(tmp_path)
    stage = directory / '.pending-recording-abcdefgh'
    stage.mkdir()
    (stage / 'capture.wav').write_bytes(b'abc')
    (stage / 'segment-000.wav').write_bytes(b'def')
    monkeypatch.setattr(rb, limit, 1)
    with pytest.raises(ValueError, match='allowance'):
        rb.state_paths(tmp_path)


@pytest.mark.parametrize('schema', [2, 3])
@pytest.mark.parametrize('rate', [16000, 24000, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('fault', ['segment-hash', 'segment-gap', 'inactive-monitor-with-authority'])
def test_controlled_recording_receipts_reject_inconsistent_segment_or_monitor_state(tmp_path, schema,
                                                                                     rate, channels, fault):
    directory = namespace(tmp_path)
    wav, receipt, data = make_receipt(directory, schema, rate, channels)
    original_hash = sha256(wav.read_bytes()).hexdigest()
    rb.validate_state_tree(None, tmp_path)
    if fault == 'segment-hash':
        data['segments'][1]['pcm_sha256'] = '0' * 64
    elif fault == 'segment-gap':
        data['segments'][1]['start_frame'] += 1
    else:
        data['monitoring']['output_identity'] = 'a' * 64
    receipt.write_text(json.dumps(data), encoding='utf-8')
    with pytest.raises(ValueError):
        rb.validate_state_tree(None, tmp_path)
    assert sha256(wav.read_bytes()).hexdigest() == original_hash
