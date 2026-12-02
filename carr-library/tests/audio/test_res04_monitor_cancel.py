"""Cancellation at the live PCM reader's irreversible output boundary."""
import wave
import pytest
from carr_library.audio import recording_monitor as monitor
from carr_library.audio.capture_types import AudioCancelled


class Sink:
    def __init__(self):
        self.blocks = []
        self.cancelled = False
        self.accept = True
        self.cancel_on_submit = False

    def submit(self, data):
        self.blocks.append(data)
        if self.cancel_on_submit:
            self.cancelled = True
        return self.accept


def capture(path, frames, channels):
    payload = b'\x11\x22' * frames * channels
    with wave.open(str(path), 'wb') as writer:
        writer.setparams((channels, 2, 24000, 0, 'NONE', 'PCM'))
        writer.writeframes(payload)
    return payload


@pytest.mark.parametrize('exists', [True, False])
def test_cancel_during_initial_stat_before_open(tmp_path, monkeypatch, exists):
    path, sink = tmp_path / 'record.wav', Sink()
    if exists:
        capture(path, 40, 1)
    original = monitor.regular
    def regular(path):
        sink.cancelled = True
        return original(path)
    monkeypatch.setattr(monitor, 'regular', regular)
    tap = monitor.RecordingMonitorTap(path, 24000, 1, 24000, sink)
    try:
        with pytest.raises(AudioCancelled):
            tap.poll(cancelled=lambda: sink.cancelled)
        assert tap.stream is None and not sink.blocks
    finally:
        tap.close()


@pytest.mark.parametrize('frames,channels', [(0, 1), (100, 1), (12000, 2)])
def test_cancel_after_header_without_changing_counters(tmp_path, monkeypatch, frames, channels):
    path, sink = tmp_path / 'record.wav', Sink()
    capture(path, frames, channels)
    original = monitor._capture_header
    def header(*args):
        result = original(*args)
        sink.cancelled = True
        return result
    monkeypatch.setattr(monitor, '_capture_header', header)
    tap = monitor.RecordingMonitorTap(path, 24000, channels, 24000, sink)
    try:
        with pytest.raises(AudioCancelled):
            tap.poll(cancelled=lambda: sink.cancelled)
        assert (tap.position, tap.submitted_frames, tap.dropped_frames) == (0, 0, 0)
        assert not sink.blocks
    finally:
        tap.close()


def test_cancel_after_incomplete_header(tmp_path, monkeypatch):
    path, sink = tmp_path / 'record.wav', Sink()
    path.write_bytes(b'RIFF')
    original = monitor._capture_header
    def header(*args):
        result = original(*args)
        sink.cancelled = True
        return result
    monkeypatch.setattr(monitor, '_capture_header', header)
    tap = monitor.RecordingMonitorTap(path, 24000, 1, 24000, sink)
    try:
        with pytest.raises(AudioCancelled):
            tap.poll(cancelled=lambda: sink.cancelled)
        assert not sink.blocks
    finally:
        tap.close()


@pytest.mark.parametrize('channels', [1, 2])
def test_cancel_after_identity_check_before_native_submission(tmp_path, monkeypatch, channels):
    path, sink = tmp_path / 'record.wav', Sink()
    payload = capture(path, 100, channels)
    initial = path.read_bytes()
    tap = monitor.RecordingMonitorTap(path, 24000, channels, 24000, sink)
    original = tap._same
    count = 0
    def same():
        nonlocal count
        result = original()
        count += 1
        if count == 2:
            sink.cancelled = True
        return result
    monkeypatch.setattr(tap, '_same', same)
    try:
        with pytest.raises(AudioCancelled):
            tap.poll(cancelled=lambda: sink.cancelled)
        assert not sink.blocks and tap.position == 0
        sink.cancelled = False
        tap.poll(cancelled=lambda: sink.cancelled)
        assert sink.blocks == [payload] and tap.submitted_frames == 100
        assert path.read_bytes() == initial
    finally:
        tap.close()


@pytest.mark.parametrize('accept', [True, False])
@pytest.mark.parametrize('channels', [1, 2])
def test_cancel_during_last_submission_keeps_exact_accounting(tmp_path, accept, channels):
    path, sink = tmp_path / 'record.wav', Sink()
    payload = capture(path, 100, channels)
    initial = path.read_bytes()
    sink.accept, sink.cancel_on_submit = accept, True
    tap = monitor.RecordingMonitorTap(path, 24000, channels, 24000, sink)
    try:
        with pytest.raises(AudioCancelled):
            tap.poll(cancelled=lambda: sink.cancelled)
        assert tap.position == 100
        assert (tap.submitted_frames, tap.dropped_frames) == ((100, 0) if accept else (0, 100))
        sink.cancelled = sink.cancel_on_submit = False
        tap.poll(cancelled=lambda: sink.cancelled)
        assert sink.blocks == [payload] and path.read_bytes() == initial
    finally:
        tap.close()


@pytest.mark.parametrize('channels', [1, 2])
def test_ordinary_poll_still_bounds_backlog(tmp_path, channels):
    path, sink = tmp_path / 'record.wav', Sink()
    payload = capture(path, 10000, channels)
    initial = path.read_bytes()
    tap = monitor.RecordingMonitorTap(path, 24000, channels, 24000, sink)
    try:
        tap.poll()
        tap.poll()
        assert len(sink.blocks) == 4
        assert b''.join(sink.blocks) == payload[-4800 * channels * 2:]
        assert (tap.position, tap.submitted_frames, tap.dropped_frames) == (10000, 4800, 5200)
        assert path.read_bytes() == initial
    finally:
        tap.close()
