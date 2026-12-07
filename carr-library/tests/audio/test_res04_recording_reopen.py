"""Reopen all recording receipt versions as one retained PCM/metadata pair."""
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import wave

import pytest
from carr_library.audio import recording
from carr_library.audio.capture_types import AudioCancelled

RATES = (16000, 24000, 44100, 48000)
VERSIONS = (1, 2, 3)
CHANNELS = (1, 2)
IDENTITY = 'a' * 32


def fixture(root, version, rate, channels):
    service = recording.RecordingService(root)
    options = recording.RecordingOptions(max_seconds=1, sample_rate=rate, channels=channels)
    output = service.root / (IDENTITY + '.wav')
    marker = service.root / (IDENTITY + '.json')
    frames = 257
    first = struct.pack('<h', 1234) * channels * 17
    second = struct.pack('<h', -2345) * channels * (frames - 17)
    with wave.open(str(output), 'wb') as stream:
        stream.setparams((channels, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(first + second)
    audio = dict(sha256=sha256(output.read_bytes()).hexdigest(), size_bytes=output.stat().st_size,
                 sample_rate=rate, channels=channels, frames=frames, sample_width=2,
                 duration_seconds=frames / rate)
    receipt = {'schema': f'carr-recording/{version}', 'id': IDENTITY, 'filename': output.name,
               'title': 'Recording test', 'created': '2026-01-01T00:00:00+00:00',
               'source': dict(kind='microphone', backend='winmm' if version == 3 else 'dshow',
                              device_id='b' * 64, name='Synthetic device'),
               'runtime_sha256' if version == 3 else 'ffmpeg_sha256': 'c' * 64,
               'audio': audio, 'limits': asdict(options), 'completion': 'stopped'}
    if version > 1:
        receipt.update(segments=[dict(start_frame=0, frames=17, pcm_sha256=sha256(first).hexdigest(), ended_by='paused'),
                                 dict(start_frame=17, frames=frames-17, pcm_sha256=sha256(second).hexdigest(), ended_by='stopped')],
                       monitoring=dict(enabled=False, output_identity=None, submitted_frames=0, dropped_frames=0),
                       timeline=recording._FRAME_NOTICE)
    marker.write_text(json.dumps(receipt), encoding='utf-8')
    return service, marker, output, receipt


def mutate(path, mode):
    before = path.stat()
    data = path.read_bytes()
    if path.suffix == '.json':
        changed = data.replace(b'Recording test', b'Recording fake')
    else:
        changed = data[:-1] + bytes([data[-1] ^ 1])
    assert len(changed) == len(data) and changed != data
    try:
        if mode == 'replace':
            stage = path.with_suffix('.tmp')
            stage.write_bytes(changed)
            os.utime(stage, ns=(before.st_atime_ns, before.st_mtime_ns))
            os.replace(stage, path)
        else:
            path.write_bytes(changed)
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    except PermissionError:
        # Windows immutable readers may refuse the write/rename outright.
        return False
    return True


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('version', VERSIONS)
@pytest.mark.parametrize('channels', CHANNELS)
@pytest.mark.parametrize('target', ['receipt', 'pcm'])
@pytest.mark.parametrize('mode', ['overwrite', 'replace'])
def test_reopen_settles_receipt_and_pcm(tmp_path, monkeypatch, rate, version, channels, target, mode):
    service, marker, output, receipt = fixture(tmp_path, version, rate, channels)
    path = marker if target == 'receipt' else output
    original = recording.verify_recording_segments
    attempted = []
    def verify_then_mutate(*args, **kwargs):
        original(*args, **kwargs)
        attempted.append(mutate(path, mode))
    monkeypatch.setattr(recording, 'verify_recording_segments', verify_then_mutate)
    rejected = False
    try:
        result = service.get(IDENTITY)
    except (RuntimeError, ValueError, OSError):
        rejected = True
    assert len(attempted) == 1
    assert rejected or attempted == [False], 'Reopen acknowledged a changed recording or receipt'
    if not rejected:
        assert result == {**receipt, 'path': str(output)}


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('version', VERSIONS)
@pytest.mark.parametrize('channels', CHANNELS)
def test_clean_recording_reopens(tmp_path, rate, version, channels):
    service, marker, output, receipt = fixture(tmp_path, version, rate, channels)
    before = (marker.read_bytes(), output.read_bytes())
    assert service.get(IDENTITY) == {**receipt, 'path': str(output)}
    assert (marker.read_bytes(), output.read_bytes()) == before


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('version', VERSIONS)
@pytest.mark.parametrize('channels', CHANNELS)
def test_late_cancel_reopen(tmp_path, monkeypatch, rate, version, channels):
    service, marker, output, _ = fixture(tmp_path, version, rate, channels)
    before = (marker.read_bytes(), output.read_bytes())
    original = recording.verify_recording_segments
    stopped = False
    def verify_then_cancel(*args, **kwargs):
        nonlocal stopped
        original(*args, **kwargs)
        stopped = True
    monkeypatch.setattr(recording, 'verify_recording_segments', verify_then_cancel)
    with pytest.raises(AudioCancelled):
        service.get(IDENTITY, cancelled=lambda: stopped)
    assert stopped and (marker.read_bytes(), output.read_bytes()) == before


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('version', VERSIONS)
@pytest.mark.parametrize('channels', CHANNELS)
@pytest.mark.parametrize('stop', [False, True])
def test_list_last_receipt(tmp_path, monkeypatch, rate, version, channels, stop):
    service, marker, output, receipt = fixture(tmp_path, version, rate, channels)
    before = (marker.read_bytes(), output.read_bytes())
    original = service._receipt
    completed = []
    def read_then_stop(identity):
        result = original(identity)
        completed.append(identity)
        return result
    monkeypatch.setattr(service, '_receipt', read_then_stop)
    def no_pcm(*args, **kwargs):
        pytest.fail('Listing must not read or activate saved PCM')
    monkeypatch.setattr(service, '_audio', no_pcm)
    if stop:
        with pytest.raises(AudioCancelled, match='Recording list cancelled'):
            service.list(cancelled=lambda: bool(completed))
    else:
        assert service.list() == ({**receipt, 'path': str(output)},)
    assert completed == [IDENTITY]
    assert (marker.read_bytes(), output.read_bytes()) == before


@pytest.mark.parametrize('stop', [False, True])
def test_empty_recording_list_stop(tmp_path, stop):
    service = recording.RecordingService(tmp_path)
    if stop:
        with pytest.raises(AudioCancelled, match='Recording list cancelled'):
            service.list(cancelled=lambda: True)
    else:
        assert service.list() == ()


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('version', VERSIONS)
@pytest.mark.parametrize('channels', CHANNELS)
def test_list_rejects_replaced_recording_root(tmp_path, monkeypatch, rate, version, channels):
    service, marker, output, _ = fixture(tmp_path, version, rate, channels)
    before = (marker.read_bytes(), output.read_bytes())
    original = service._receipt
    displaced = service.root.with_name('recordings-displaced')
    def read_then_replace(identity):
        result = original(identity)
        service.root.rename(displaced)
        service.root.mkdir()
        return result
    monkeypatch.setattr(service, '_receipt', read_then_replace)
    with pytest.raises(ValueError, match='recording library changed'):
        service.list()
    assert not list(service.root.iterdir())
    assert ((displaced / marker.name).read_bytes(),
            (displaced / output.name).read_bytes()) == before


def test_empty_list_rejects_replaced_recording_root(tmp_path):
    service = recording.RecordingService(tmp_path)
    displaced = service.root.with_name('recordings-displaced')
    polls = 0
    def replace_before_return():
        nonlocal polls
        polls += 1
        if polls == 2:
            service.root.rename(displaced)
            service.root.mkdir()
        return False
    with pytest.raises(ValueError, match='recording library changed'):
        service.list(cancelled=replace_before_return)
    assert displaced.is_dir() and not list(displaced.iterdir())
    assert service.root.is_dir() and not list(service.root.iterdir())


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('channels', CHANNELS)
@pytest.mark.parametrize('action', ['overwrite', 'replace', 'stop', 'clean'])
def test_pcm_final_poll_settles_reader(tmp_path, monkeypatch, rate, channels, action):
    service, marker, output, receipt = fixture(tmp_path, 3, rate, channels)
    options = recording.RecordingOptions(**receipt['limits'])
    before = (marker.read_bytes(), output.read_bytes())
    original = recording._digest
    ready = False
    attempted = []

    def digest_then_poll(*args, **kwargs):
        nonlocal ready
        digest = original(*args, **kwargs)
        ready = True
        return digest

    monkeypatch.setattr(recording, '_digest', digest_then_poll)

    def final_poll():
        if not ready:
            return False
        assert not attempted, 'Unexpected additional final PCM poll'
        attempted.append(mutate(output, action) if action in ('overwrite', 'replace') else action)
        return action == 'stop'

    if action == 'stop':
        with pytest.raises(AudioCancelled, match='Recording PCM verification cancelled'):
            service._audio(output, options, final_poll)
        assert attempted == ['stop']
    elif action == 'clean':
        assert service._audio(output, options, final_poll) == receipt['audio']
        assert attempted == ['clean']
    else:
        rejected = False
        try:
            result = service._audio(output, options, final_poll)
        except (RuntimeError, ValueError, OSError):
            rejected = True
        assert len(attempted) == 1
        assert rejected or attempted == [False], 'PCM verification acknowledged changed bytes'
        if not rejected:
            assert result == receipt['audio']
    assert marker.read_bytes() == before[0]
    if action in ('stop', 'clean') or attempted == [False]:
        assert output.read_bytes() == before[1]


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('channels', CHANNELS)
@pytest.mark.parametrize('action', ['overwrite', 'clean'])
def test_pcm_final_poll_rejects_aliased_metadata(tmp_path, monkeypatch, rate, channels, action):
    from carr_library.audio import jobs
    from carr_library import native_file_metadata
    service, marker, output, receipt = fixture(tmp_path, 3, rate, channels)
    options = recording.RecordingOptions(**receipt['limits'])
    before = (marker.read_bytes(), output.read_bytes())

    # Model indistinguishable timestamps while retaining actual file reads.
    def same_metadata(info):
        return (info.st_dev, info.st_ino, info.st_size, 0, 0)
    monkeypatch.setattr(recording, 'file_identity', same_metadata)
    monkeypatch.setattr(jobs, 'file_identity', same_metadata)
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 7)
    original = recording._digest
    ready = False
    attempted = []

    def digest_then_poll(*args, **kwargs):
        nonlocal ready
        digest = original(*args, **kwargs)
        ready = True
        return digest

    monkeypatch.setattr(recording, '_digest', digest_then_poll)

    def final_poll():
        if ready:
            assert not attempted, 'Unexpected additional final PCM poll'
            attempted.append(action)
            if action == 'overwrite':
                output.write_bytes(before[1][:-1] + bytes([before[1][-1] ^ 1]))
        return False

    if action == 'overwrite':
        with pytest.raises(RuntimeError, match='changed'):
            service._audio(output, options, final_poll)
        assert output.read_bytes() != before[1]
    else:
        assert service._audio(output, options, final_poll) == receipt['audio']
        assert output.read_bytes() == before[1]
    assert attempted == [action]
    assert marker.read_bytes() == before[0]


# CI-only large-file diagnostics. Do not merge this resource-heavy matrix
# into the ordinary unit suite. All files are generated and deleted locally.
def _dense_pcm_probe(path, seconds):
    import math
    rate = 48000
    pulse = b''.join(struct.pack('<hh',
        int(5000 * math.sin(2 * math.pi * 440 * i / rate)),
        int(3000 * math.sin(2 * math.pi * 660 * i / rate))) for i in range(rate))
    with path.open('wb') as stream:
        with wave.open(stream, 'wb') as writer:
            writer.setparams((2, 2, rate, 0, 'NONE', 'not compressed'))
            for _ in range(seconds):
                writer.writeframesraw(pulse)
        stream.flush()
        os.fsync(stream.fileno())
    assert path.stat().st_size == seconds * rate * 4 + 44
    return recording.RecordingOptions(max_seconds=seconds, sample_rate=rate,
                                      channels=2, max_bytes=2 * 1024**3)


@pytest.mark.parametrize('seconds', [10, 300, 1800, 11184])
def test_res04_dense_pcm_native_budget(tmp_path, monkeypatch, capsys, seconds):
    import hashlib
    import platform
    import shutil
    import time
    path = tmp_path / 'dense.wav'
    size = seconds * 48000 * 4 + 44
    assert shutil.disk_usage(tmp_path).free > size + 64 * 1024**2
    try:
        options = _dense_pcm_probe(path, seconds)
        actual_hash = recording.sha256_file
        measured = []
        def timed_hash(*args, **kwargs):
            start = time.perf_counter()
            digest = actual_hash(*args, **kwargs)
            measured.append((time.perf_counter() - start, digest))
            return digest
        monkeypatch.setattr(recording, 'sha256_file', timed_hash)
        start = time.perf_counter()
        result = recording.RecordingService._audio(path, options, lambda: False)
        elapsed = time.perf_counter() - start
        with path.open('rb') as stream:
            independent = hashlib.file_digest(stream, 'sha256').hexdigest()
        assert len(measured) == 2
        assert measured[0][1] == measured[1][1] == independent == result['sha256']
        assert result == dict(sha256=independent, size_bytes=size,
                              sample_rate=48000, channels=2, frames=seconds * 48000,
                              sample_width=2, duration_seconds=float(seconds))
        with capsys.disabled():
            print('RES04_PCM_NATIVE_BUDGET ' + json.dumps(dict(
                platform=platform.platform(), seconds=seconds, bytes=size,
                frames=result['frames'], first_hash_s=measured[0][0],
                final_hash_s=measured[1][0], total_s=elapsed,
                sha256=independent, cache='not explicitly flushed', status='PASS')),
                flush=True)
    finally:
        path.unlink(missing_ok=True)
    assert not path.exists()


@pytest.mark.parametrize('boundary', ['first_hash', 'final_hash'])
def test_res04_pcm_cancel_boundary_observation(tmp_path, monkeypatch, capsys, boundary):
    import time
    import threading
    path = tmp_path / 'cancel.wav'
    try:
        options = _dense_pcm_probe(path, 300)
        original = recording.sha256_file
        calls, polls, event = [], [], threading.Event()
        requested = None
        def cancelled():
            nonlocal requested
            if calls and calls[-1] == 1 and boundary == 'first_hash':
                polls.append(1)
                # First internal check, then before the first block, then
                # before the next block: actual bounded read is underway.
                if len(polls) == 3:
                    requested = time.perf_counter()
                    event.set()
            return event.is_set()
        def observed_hash(*args, **kwargs):
            nonlocal requested
            calls.append(len(calls) + 1)
            if calls[-1] == 2 and boundary == 'final_hash':
                # Signal a newly pending cancellation just as the real
                # settlement read starts; no physical key press is simulated.
                requested = time.perf_counter()
                event.set()
            return original(*args, **kwargs)
        monkeypatch.setattr(recording, 'sha256_file', observed_hash)
        try:
            result = recording.RecordingService._audio(path, options, cancelled)
        except AudioCancelled:
            outcome = 'CANCELLED'
        else:
            assert result['frames'] == 300 * 48000
            outcome = 'RETURNED_VERIFIED_PCM'
        assert requested is not None and event.is_set()
        elapsed = time.perf_counter() - requested
        if boundary == 'first_hash':
            assert outcome == 'CANCELLED' and calls == [1]
        else:
            assert calls == [1, 2]
        with capsys.disabled():
            print('RES04_PCM_CANCEL_OBSERVATION ' + json.dumps(dict(
                boundary=boundary, outcome=outcome, seconds_after_signal=elapsed,
                cancellation_acceptance=('PASS' if outcome == 'CANCELLED'
                                         else 'NOT_ACCEPTED_AT_THIS_BOUNDARY'),
                physical_keyboard='NOT_RUN')), flush=True)
    finally:
        path.unlink(missing_ok=True)
    assert not path.exists()
