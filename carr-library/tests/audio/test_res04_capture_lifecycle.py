"""Controlled input/output lifecycle, using exact WAV data; no native devices."""
from contextlib import contextmanager
from hashlib import sha256
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import recording as rec
from carr_library.audio import recording_monitor as monitor_module
from carr_library.audio import windows_recording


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
    # Inject after the WAV header closes, not after the outer immutable
    # reader closes (which now deliberately includes full PCM validation).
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
