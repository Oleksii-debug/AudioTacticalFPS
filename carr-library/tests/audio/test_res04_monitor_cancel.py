"""Cancellation at the live PCM reader's irreversible output boundary."""
import wave
import pytest
from carr_library.audio import recording_monitor as monitor
from carr_library.audio.capture_types import AudioCancelled, AudioError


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


@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('mode', ['stop-short', 'stop-full', 'short-only', 'full-only'])
def test_pcm_read_settlement_before_classification_or_identity(tmp_path, monkeypatch, channels, mode):
    path, sink = tmp_path / 'record.wav', Sink()
    payload = capture(path, 100, channels)
    initial = path.read_bytes()
    original_open = monitor._open_json_file
    active = True
    identity_checks = []
    pcm_reads = []

    class Reader:
        def __init__(self, raw):
            self.raw = raw

        def __getattr__(self, name):
            return getattr(self.raw, name)

        def read(self, size):
            data = self.raw.read(size)
            if size == len(payload):
                pcm_reads.append(size)
                if active and mode.startswith('stop'):
                    sink.cancelled = True
                if active and mode in ('stop-short', 'short-only'):
                    return data[:-2]
            return data

    monkeypatch.setattr(monitor, '_open_json_file', lambda p: Reader(original_open(p)))
    tap = monitor.RecordingMonitorTap(path, 24000, channels, 24000, sink)
    same = tap._same

    def traced_same():
        identity_checks.append(sink.cancelled)
        return same()

    monkeypatch.setattr(tap, '_same', traced_same)
    try:
        expected = (AudioCancelled if mode.startswith('stop') else
                    AudioError if mode == 'short-only' else None)
        if expected is None:
            tap.poll(cancelled=lambda: sink.cancelled)
        else:
            with pytest.raises(expected) as error:
                tap.poll(cancelled=lambda: sink.cancelled)
            assert type(error.value) is expected
            assert not sink.blocks
            assert (tap.position, tap.submitted_frames, tap.dropped_frames) == (0, 0, 0)
        assert pcm_reads == [len(payload)]
        assert not any(identity_checks)
        assert path.read_bytes() == initial
    finally:
        tap.close()
    if expected is not None:
        active = False
        sink.cancelled = False
        # Explicit retry through a fresh reader of the same retained file.
        tap = monitor.RecordingMonitorTap(path, 24000, channels, 24000, sink)
        try:
            tap.poll(cancelled=lambda: sink.cancelled)
            tap.poll(cancelled=lambda: sink.cancelled)
            assert (tap.position, tap.submitted_frames, tap.dropped_frames) == (100, 100, 0)
        finally:
            tap.close()
    else:
        assert (tap.position, tap.submitted_frames, tap.dropped_frames) == (100, 100, 0)
    assert sink.blocks == [payload]
    assert path.read_bytes() == initial


@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('mode', ['valid', 'bad-riff', 'bad-format', 'short', 'io-error'])
@pytest.mark.parametrize('stop', [False, True])
def test_header_read_settlement_before_format_classification(tmp_path, monkeypatch, channels, mode, stop):
    path, sink = tmp_path / 'record.wav', Sink()
    payload = capture(path, 100, channels)
    initial = path.read_bytes()
    original_open = monitor._open_json_file
    inject = True

    class Reader:
        def __init__(self, raw):
            self.raw = raw

        def __getattr__(self, name):
            return getattr(self.raw, name)

        def read(self, size):
            data = self.raw.read(size)
            if inject and size == monitor._MAX_HEADER_BYTES:
                sink.cancelled = stop
                if mode == 'bad-riff':
                    return b'FAIL' + data[4:]
                if mode == 'bad-format':
                    return data[:22] + b'\x03\x00' + data[24:]
                if mode == 'short':
                    return data[:4]
                if mode == 'io-error':
                    raise OSError('real read failure')
            return data

    monkeypatch.setattr(monitor, '_open_json_file', lambda p: Reader(original_open(p)))
    tap = monitor.RecordingMonitorTap(path, 24000, channels, 24000, sink)
    expected = (OSError if mode == 'io-error' else
                AudioCancelled if stop else
                AudioError if mode.startswith('bad') else None)
    try:
        if expected is None:
            tap.poll(cancelled=lambda: sink.cancelled)
        else:
            with pytest.raises(expected) as error:
                tap.poll(cancelled=lambda: sink.cancelled)
            assert type(error.value) is expected
        if mode == 'valid' and not stop:
            assert sink.blocks == [payload]
            assert (tap.position, tap.submitted_frames, tap.dropped_frames) == (100, 100, 0)
        else:
            assert not sink.blocks
            assert (tap.position, tap.submitted_frames, tap.dropped_frames) == (0, 0, 0)
        assert path.read_bytes() == initial
        inject = False
        sink.cancelled = False
        # A clean retry on the same retained capture neither rewrites nor
        # duplicates previously accepted frames.
        tap.poll(cancelled=lambda: sink.cancelled)
        tap.poll(cancelled=lambda: sink.cancelled)
        assert sink.blocks == [payload]
        assert (tap.position, tap.submitted_frames, tap.dropped_frames) == (100, 100, 0)
        assert path.read_bytes() == initial
    finally:
        tap.close()


@pytest.mark.parametrize('channels', [1, 2])
def test_stop_during_pcm_read_oserror_wins_and_retries(tmp_path, monkeypatch, channels):
    path, sink = tmp_path / 'record.wav', Sink()
    payload = capture(path, 100, channels)
    initial = path.read_bytes()
    original_open = monitor._open_json_file
    failure = OSError('injected PCM read failure during Stop')
    failed = False

    class Reader:
        def __init__(self, raw):
            self.raw = raw

        def __getattr__(self, name):
            return getattr(self.raw, name)

        def read(self, size):
            nonlocal failed
            if size == len(payload) and not failed:
                failed = True
                sink.cancelled = True
                raise failure
            return self.raw.read(size)

    monkeypatch.setattr(monitor, '_open_json_file', lambda p: Reader(original_open(p)))
    tap = monitor.RecordingMonitorTap(path, 24000, channels, 24000, sink)
    try:
        with pytest.raises(AudioCancelled) as caught:
            tap.poll(cancelled=lambda: sink.cancelled)
        assert caught.value.__cause__ is failure
        assert any(
            'PCM read also failed: OSError' in note
            for note in getattr(caught.value, '__notes__', ())
        )
        assert not sink.blocks
        assert (tap.position, tap.submitted_frames, tap.dropped_frames) == (0, 0, 0)
        assert path.read_bytes() == initial
    finally:
        tap.close()

    # Stop did not consume the retained PCM; a fresh reader can retry it once.
    sink.cancelled = False
    tap = monitor.RecordingMonitorTap(path, 24000, channels, 24000, sink)
    try:
        tap.poll(cancelled=lambda: sink.cancelled)
        tap.poll(cancelled=lambda: sink.cancelled)
        assert sink.blocks == [payload]
        assert (tap.position, tap.submitted_frames, tap.dropped_frames) == (100, 100, 0)
    finally:
        tap.close()
    assert path.read_bytes() == initial


@pytest.mark.parametrize('channels', [1, 2])
def test_pcm_read_oserror_without_stop_preserves_original_exception_and_retries(
    tmp_path, monkeypatch, channels
):
    path, sink = tmp_path / 'record.wav', Sink()
    payload = capture(path, 100, channels)
    initial = path.read_bytes()
    original_open = monitor._open_json_file
    failure = OSError('injected PCM read failure without Stop')
    failed = False

    class Reader:
        def __init__(self, raw):
            self.raw = raw

        def __getattr__(self, name):
            return getattr(self.raw, name)

        def read(self, size):
            nonlocal failed
            if size == len(payload) and not failed:
                failed = True
                raise failure
            return self.raw.read(size)

    monkeypatch.setattr(monitor, '_open_json_file', lambda p: Reader(original_open(p)))
    tap = monitor.RecordingMonitorTap(path, 24000, channels, 24000, sink)
    try:
        with pytest.raises(OSError) as caught:
            tap.poll(cancelled=lambda: sink.cancelled)
        assert caught.value is failure
        assert not sink.blocks
        assert (tap.position, tap.submitted_frames, tap.dropped_frames) == (0, 0, 0)
        assert path.read_bytes() == initial
    finally:
        tap.close()

    tap = monitor.RecordingMonitorTap(path, 24000, channels, 24000, sink)
    try:
        tap.poll(cancelled=lambda: sink.cancelled)
        assert sink.blocks == [payload]
        assert (tap.position, tap.submitted_frames, tap.dropped_frames) == (100, 100, 0)
    finally:
        tap.close()
    assert path.read_bytes() == initial


@pytest.mark.parametrize('error_type', [KeyboardInterrupt, SystemExit])
def test_pcm_read_process_control_exceptions_are_not_reclassified_as_stop(
    tmp_path, monkeypatch, error_type
):
    path, sink = tmp_path / 'record.wav', Sink()
    payload = capture(path, 100, 1)
    initial = path.read_bytes()
    original_open = monitor._open_json_file
    failure = error_type('injected process-control exception during PCM read')

    class Reader:
        def __init__(self, raw):
            self.raw = raw

        def __getattr__(self, name):
            return getattr(self.raw, name)

        def read(self, size):
            if size == len(payload):
                sink.cancelled = True
                raise failure
            return self.raw.read(size)

    monkeypatch.setattr(monitor, '_open_json_file', lambda p: Reader(original_open(p)))
    tap = monitor.RecordingMonitorTap(path, 24000, 1, 24000, sink)
    try:
        with pytest.raises(error_type) as caught:
            tap.poll(cancelled=lambda: sink.cancelled)
        assert caught.value is failure
        assert not sink.blocks
        assert (tap.position, tap.submitted_frames, tap.dropped_frames) == (0, 0, 0)
        assert path.read_bytes() == initial
    finally:
        tap.close()
