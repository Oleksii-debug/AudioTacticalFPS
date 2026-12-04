"""Deterministic cancellation at retained PCM boundaries; no hardware capture."""
from contextlib import contextmanager
from hashlib import sha256
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import recording as rec
from carr_library.audio import recording_monitor as monitor_module
from carr_library.audio import windows_recording


def sample(tmp_path, channels=1, frames=101):
    path = tmp_path / 'segment.wav'
    data = bytes(range(202)) * channels
    assert frames == 101
    with wave.open(str(path), 'wb') as writer:
        writer.setparams((channels, 2, 16000, 0, 'NONE', 'PCM'))
        writer.writeframes(data)
    opts = rec.RecordingOptions(max_seconds=1, sample_rate=16000, channels=channels)
    audio = rec.RecordingService._audio(path, opts, lambda: False)
    return path, data, opts, audio


def receipt(audio, opts, data, version):
    value = dict(schema='carr-recording/' + str(version), id='a'*32,
        filename='a'*32 + '.wav', title='Synthetic', created='2026-01-01T00:00:00+00:00',
        source=dict(kind='microphone', backend='winmm' if version == 3 else 'dshow',
                    device_id='b'*64, name='Synthetic'), audio=audio,
        limits=dict(max_seconds=opts.max_seconds, sample_rate=opts.sample_rate,
                    channels=opts.channels, max_bytes=opts.max_bytes), completion='stopped')
    value['runtime_sha256' if version == 3 else 'ffmpeg_sha256'] = 'c'*64
    if version != 1:
        value.update(segments=[dict(start_frame=0, frames=audio['frames'],
                     pcm_sha256=sha256(data).hexdigest(), ended_by='stopped')],
                     monitoring=dict(enabled=False, output_identity=None, submitted_frames=0, dropped_frames=0),
                     timeline=rec._FRAME_NOTICE)
    return value


@pytest.mark.parametrize('version', [1, 2, 3])
def test_verify_pre_cancel(tmp_path, monkeypatch, version):
    path, data, opts, audio = sample(tmp_path)
    val = receipt(audio, opts, data, version)
    def forbidden(*args, **kwargs):
        pytest.fail('Cancelled verification entered receipt validation')
    monkeypatch.setattr(rec, 'validate_recording_receipt', forbidden)
    with pytest.raises(rec.AudioCancelled):
        rec.verify_recording_segments(path, val, cancelled=lambda: True)


@pytest.mark.parametrize('version', [1, 2, 3])
def test_verify_cancel_after_receipt(tmp_path, monkeypatch, version):
    path, data, opts, audio = sample(tmp_path)
    val = receipt(audio, opts, data, version)
    state = SimpleNamespace(cancelled=False)
    original = rec.validate_recording_receipt
    def validate(*args, **kwargs):
        result = original(*args, **kwargs)
        state.cancelled = True
        return result
    def forbidden(*args, **kwargs):
        pytest.fail('Cancelled verification opened PCM')
    monkeypatch.setattr(rec, 'validate_recording_receipt', validate)
    monkeypatch.setattr(rec, 'verified_reader', forbidden)
    with pytest.raises(rec.AudioCancelled):
        rec.verify_recording_segments(path, val, cancelled=lambda: state.cancelled)


def cancel_on_reader_exit(monkeypatch, state):
    original = rec.verified_reader
    @contextmanager
    def reader(*args, **kwargs):
        with original(*args, **kwargs) as stream:
            yield stream
        state.cancelled = True
    monkeypatch.setattr(rec, 'verified_reader', reader)


@pytest.mark.parametrize('version', [2, 3])
def test_verify_cancel_after_reader(tmp_path, monkeypatch, version):
    path, data, opts, audio = sample(tmp_path, channels=2)
    state = SimpleNamespace(cancelled=False)
    cancel_on_reader_exit(monkeypatch, state)
    with pytest.raises(rec.AudioCancelled):
        rec.verify_recording_segments(path, receipt(audio, opts, data, version),
                                      cancelled=lambda: state.cancelled)


def test_assembly_pre_cancel_no_stage(tmp_path):
    path, data, opts, audio = sample(tmp_path)
    staged = tmp_path / 'capture.wav'
    with pytest.raises(rec.AudioCancelled):
        rec.RecordingService._join_segments([(path, audio, 'stopped')], staged, opts, lambda: True)
    assert not staged.exists()
    assert sha256(path.read_bytes()).hexdigest() == audio['sha256']


def test_assembly_cancel_before_second_reader(tmp_path, monkeypatch):
    path, data, opts, audio = sample(tmp_path)
    state = SimpleNamespace(cancelled=False)
    original = rec.verified_reader
    entries = []
    @contextmanager
    def reader(*args, **kwargs):
        entries.append(args[0])
        with original(*args, **kwargs) as stream:
            yield stream
        state.cancelled = True
    monkeypatch.setattr(rec, 'verified_reader', reader)
    with pytest.raises(rec.AudioCancelled):
        rec.RecordingService._join_segments([(path, audio, 'paused'), (path, audio, 'stopped')],
            tmp_path/'capture.wav', opts, lambda: state.cancelled)
    assert entries == [path]


def test_assembly_cancel_during_fsync(tmp_path, monkeypatch):
    path, data, opts, audio = sample(tmp_path)
    state = SimpleNamespace(cancelled=False)
    original = rec.os.fsync
    def fsync(fd):
        original(fd)
        state.cancelled = True
    monkeypatch.setattr(rec.os, 'fsync', fsync)
    with pytest.raises(rec.AudioCancelled):
        rec.RecordingService._join_segments([(path, audio, 'stopped')], tmp_path/'capture.wav',
                                           opts, lambda: state.cancelled)
    assert sha256(path.read_bytes()).hexdigest() == audio['sha256']


def test_audio_cancel_after_reader(tmp_path, monkeypatch):
    path, data, opts, audio = sample(tmp_path)
    state = SimpleNamespace(cancelled=False)
    cancel_on_reader_exit(monkeypatch, state)
    with pytest.raises(rec.AudioCancelled):
        rec.RecordingService._audio(path, opts, lambda: state.cancelled)


@pytest.mark.parametrize('channels', [1, 2])
def test_unchanged_two_segment_pcm(tmp_path, channels):
    path, data, opts, audio = sample(tmp_path, channels=channels)
    staged = tmp_path/'capture.wav'
    ranges = rec.RecordingService._join_segments([(path, audio, 'paused'), (path, audio, 'stopped')],
                                                staged, opts, lambda: False)
    assert [r['start_frame'] for r in ranges] == [0, 101]
    assert [r['frames'] for r in ranges] == [101, 101]
    assert all(r['pcm_sha256'] == sha256(data).hexdigest() for r in ranges)
    with wave.open(str(staged), 'rb') as reader:
        assert reader.getnframes() == 202
        assert reader.getnchannels() == channels
        assert reader.readframes(202) == data + data
    result = rec.RecordingService._audio(staged, opts, lambda: False)
    value = receipt(result, opts, data+data, 3)
    value['segments'] = ranges
    rec.verify_recording_segments(staged, value)
    assert sha256(path.read_bytes()).hexdigest() == audio['sha256']


@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('request_at_open', ['stop', 'cancel', 'pause', None])
def test_monitor_admission_and_resume(tmp_path, monkeypatch, channels, request_at_open):
    flags = SimpleNamespace(stop=False, cancel=False, pause=False)
    events, opened, closed, captured, progress = [], [], [], [], []
    service = object.__new__(rec.RecordingService)
    service._engine_hash = 'runtime'
    service._validate_root = lambda: None
    options = rec.RecordingOptions(max_seconds=1, sample_rate=16000, channels=channels)
    device = SimpleNamespace(backend='winmm', alternative='synthetic-input')
    output = object()
    payload = bytes(range(202)) * channels

    class Monitor:
        def open(self, rate, count, selected, *, cancelled):
            assert not (flags.stop or flags.cancel or flags.pause), 'monitor opened after control request'
            opened.append((rate, count, selected))
        def close(self):
            closed.append('monitor')

    class Tap:
        submitted_frames = dropped_frames = 0
        def __init__(self, path, rate, count, remaining, monitor):
            assert remaining == 16000
        def poll(self, *, cancelled):
            pass
        def close(self):
            closed.append('tap')

    def capture(identity, path, *, rate, channels, max_frames, timeout, stopped, cancelled, progress):
        assert not flags.pause and not flags.stop and not flags.cancel
        captured.append(identity)
        with wave.open(str(path), 'wb') as writer:
            writer.setparams((channels, 2, rate, 0, 'NONE', 'PCM'))
            writer.writeframes(payload)
        progress(101 / rate)
        flags.stop = True
        assert stopped()

    def notice(state):
        events.append(state.state)
        if state.state == 'opening' and events.count('opening') == 1 and request_at_open:
            setattr(flags, request_at_open, True)
        if state.state == 'paused':
            flags.pause = False

    monkeypatch.setattr(monitor_module, 'DryMonitor', Monitor)
    monkeypatch.setattr(monitor_module, 'RecordingMonitorTap', Tap)
    monkeypatch.setattr(monitor_module, 'output_identity', lambda value: 'synthetic-output')
    monkeypatch.setattr(windows_recording, 'capture_pcm', capture)
    staged = tmp_path / 'capture.wav'
    def run():
        return service._capture_segments(device, staged, options, lambda: flags.stop,
            lambda: flags.cancel, progress.append, lambda: flags.pause, notice, output,
            'runtime', lambda path, cancelled: 'runtime')
    if request_at_open in ('stop', 'cancel'):
        with pytest.raises(rec.AudioCancelled):
            run()
        assert not opened and not closed and not captured and not staged.exists()
        return
    completion, extra = run()
    assert completion == 'stopped'
    assert opened == [(16000, channels, output)]
    assert closed == ['tap', 'monitor'] and captured == ['synthetic-input']
    assert events[-2:] == ['recording', 'finalizing']
    if request_at_open == 'pause':
        assert events[:3] == ['opening', 'paused', 'opening']
    assert extra['segments'] == [dict(start_frame=0, frames=101,
        pcm_sha256=sha256(payload).hexdigest(), ended_by='stopped')]
    with wave.open(str(staged), 'rb') as reader:
        assert reader.getnframes() == 101 and reader.getnchannels() == channels
        assert reader.readframes(101) == payload
    assert progress == sorted(progress)


@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('frames', [0, 101])
def test_cancel_after_segment_header_before_accounting(tmp_path, monkeypatch, channels, frames):
    flags = SimpleNamespace(cancel=False)
    service = object.__new__(rec.RecordingService)
    service._engine_hash = 'runtime'
    service._validate_root = lambda: None
    options = rec.RecordingOptions(max_seconds=1, sample_rate=16000, channels=channels)
    device = SimpleNamespace(backend='winmm', alternative='synthetic-input')
    progress, audio_calls = [], []
    original_open = wave.open
    @contextmanager
    def reader(path, mode=None):
        with original_open(path, mode) as stream:
            yield stream
        if mode == 'rb':
            flags.cancel = True
    def capture(identity, path, *, rate, channels, **kwargs):
        with wave.open(str(path), 'wb') as writer:
            writer.setparams((channels, 2, rate, 0, 'NONE', 'PCM'))
            writer.writeframes(b'\x11\x22' * channels * frames)
    def audio(*args):
        audio_calls.append(args)
        raise rec.AudioCancelled('late PCM verification')
    monkeypatch.setattr(rec.wave, 'open', reader)
    monkeypatch.setattr(windows_recording, 'capture_pcm', capture)
    monkeypatch.setattr(service, '_audio', audio)
    staged = tmp_path / 'capture.wav'
    with pytest.raises(rec.AudioCancelled):
        service._capture_segments(device, staged, options, lambda: False, lambda: flags.cancel,
            progress.append, lambda: False, None, None, 'runtime', lambda path, cancelled: 'runtime')
    assert not audio_calls and not progress and not staged.exists()
    assert (tmp_path / 'segment-000.wav').exists()
