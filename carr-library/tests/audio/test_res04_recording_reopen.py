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


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('version', VERSIONS)
@pytest.mark.parametrize('channels', CHANNELS)
@pytest.mark.parametrize('target', ['receipt', 'pcm'])
@pytest.mark.parametrize('action', ['stop', 'clean'])
def test_reopen_settles_stop_after_outer_reader_exit(tmp_path, monkeypatch, rate, version, channels, target, action):
    from contextlib import contextmanager
    library = tmp_path / 'Бібліотека'
    library.mkdir()
    service, marker, output, receipt = fixture(library, version, rate, channels)
    before = (marker.read_bytes(), output.read_bytes())
    selected = marker if target == 'receipt' else output
    original = recording.verified_reader
    depth = 0
    stopped = False
    exits = []

    @contextmanager
    def reader(path, **kwargs):
        nonlocal depth, stopped
        chosen = Path(path) == selected
        if chosen:
            depth += 1
        try:
            with original(path, **kwargs) as stream:
                yield stream
        finally:
            if chosen:
                depth -= 1
        if chosen and depth == 0:
            exits.append(str(path))
            stopped = action == 'stop'

    monkeypatch.setattr(recording, 'verified_reader', reader)
    if action == 'stop':
        with pytest.raises(AudioCancelled, match='Recording verification cancelled'):
            service.get(IDENTITY, cancelled=lambda: stopped)
    else:
        assert service.get(IDENTITY, cancelled=lambda: stopped) == {**receipt, 'path': str(output)}
    assert exits == [str(selected)] and depth == 0
    assert (marker.read_bytes(), output.read_bytes()) == before
    monkeypatch.setattr(recording, 'verified_reader', original)
    assert service.get(IDENTITY) == {**receipt, 'path': str(output)}
    assert service.list() == ({**receipt, 'path': str(output)},)
    assert (marker.read_bytes(), output.read_bytes()) == before
