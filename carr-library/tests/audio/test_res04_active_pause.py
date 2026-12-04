"""Exercise active pause/stop/cancel across exact synthetic retained segments."""
from hashlib import sha256
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import recording as rec
from carr_library.audio import recording_monitor as monitor_module
from carr_library.audio import windows_recording


@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('decision', ['resume', 'stop', 'cancel'])
@pytest.mark.parametrize('initial_frames', [0, 101])
def test_active_pause_lifecycle(tmp_path, monkeypatch, channels, decision, initial_frames):
    flags = SimpleNamespace(pause=False, stop=False, cancel=False)
    service = object.__new__(rec.RecordingService)
    service._engine_hash = 'runtime'
    service._validate_root = lambda: None
    options = rec.RecordingOptions(max_seconds=1, sample_rate=16000, channels=channels)
    device = SimpleNamespace(backend='winmm', alternative='stable-input')
    output = object()
    payloads = [b'\x11\x22' * channels * initial_frames, b'\x33\x44' * channels * 77]
    events, progress, opens, captures, closes = [], [], [], [], []
    active = set()

    class Monitor:
        def open(self, rate, count, selected, *, cancelled):
            assert not active and not flags.pause and not flags.stop and not flags.cancel
            assert (rate, count, selected) == (16000, channels, output)
            active.add('monitor')
            opens.append(selected)
        def close(self):
            assert active == {'monitor'}
            active.remove('monitor')
            closes.append('monitor')

    class Tap:
        def __init__(self, path, rate, count, remaining, monitor):
            assert active == {'monitor'}
            self.path = path
            self.submitted_frames = self.dropped_frames = 0
            active.add('tap')
        def poll(self, *, cancelled):
            if self.path.exists():
                with wave.open(str(self.path), 'rb') as reader:
                    frames = reader.getnframes()
                self.dropped_frames = min(3, frames)
                self.submitted_frames = frames - self.dropped_frames
        def close(self):
            active.remove('tap')
            closes.append('tap')

    def capture(identity, path, *, rate, channels, max_frames, timeout, stopped, cancelled, progress):
        index = len(captures)
        assert active == {'monitor', 'tap'} and identity == 'stable-input'
        assert max_frames == 16000 - (initial_frames if index else 0)
        captures.append(identity)
        active.add('input')
        data = payloads[index]
        with wave.open(str(path), 'wb') as writer:
            writer.setparams((channels, 2, rate, 0, 'NONE', 'PCM'))
            writer.writeframes(data)
        progress(len(data) / (channels * 2 * rate))
        if index == 0:
            flags.pause = True
        else:
            flags.stop = True
        assert stopped()
        active.remove('input')

    def notice(state):
        events.append(state)
        if state.state == 'paused':
            # Pause acknowledgment occurs only after both input and output are closed.
            assert not active
            assert state.frames == initial_frames
            if decision == 'resume':
                flags.pause = False
            elif decision == 'stop':
                flags.stop = True
            else:
                flags.cancel = True

    monkeypatch.setattr(monitor_module, 'DryMonitor', Monitor)
    monkeypatch.setattr(monitor_module, 'RecordingMonitorTap', Tap)
    monkeypatch.setattr(monitor_module, 'output_identity', lambda value: 'd' * 64)
    monkeypatch.setattr(windows_recording, 'capture_pcm', capture)
    staged = tmp_path / 'capture.wav'

    def run():
        return service._capture_segments(device, staged, options, lambda: flags.stop,
            lambda: flags.cancel, progress.append, lambda: flags.pause, notice, output,
            'runtime', lambda path, cancelled: 'runtime')

    if decision == 'cancel' or (decision == 'stop' and not initial_frames):
        with pytest.raises(rec.AudioCancelled):
            run()
        assert not staged.exists()
        expected = 1
    else:
        completion, extra = run()
        assert completion == 'stopped'
        selected = payloads if decision == 'resume' else payloads[:1]
        selected = [data for data in selected if data]
        frames = [len(data) // (2 * channels) for data in selected]
        expected = 2 if decision == 'resume' else 1
        expected_ranges = []
        position = 0
        for index, (data, count) in enumerate(zip(selected, frames)):
            reason = 'stopped' if decision == 'resume' and index == len(selected) - 1 else 'paused'
            expected_ranges.append(dict(start_frame=position, frames=count,
                pcm_sha256=sha256(data).hexdigest(), ended_by=reason))
            position += count
        assert extra['segments'] == expected_ranges
        assert extra['monitoring'] == dict(enabled=True, output_identity='d' * 64,
            submitted_frames=sum(count - min(3, count) for count in frames),
            dropped_frames=sum(min(3, count) for count in frames))
        with wave.open(str(staged), 'rb') as reader:
            assert reader.getnframes() == sum(frames)
            assert reader.getnchannels() == channels
            assert reader.readframes(sum(frames)) == b''.join(selected)
        assert events[-1].state == 'finalizing'
    assert len(captures) == len(opens) == expected
    assert closes == ['tap', 'monitor'] * expected
    assert not active and progress == sorted(progress)
    states = [event.state for event in events]
    assert states[:4] == ['opening', 'recording', 'pausing', 'paused']
    if decision == 'resume':
        assert states[4:] == ['opening', 'recording', 'finalizing']
