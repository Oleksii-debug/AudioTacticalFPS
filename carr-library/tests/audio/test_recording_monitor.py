"""WinMM ownership contract and real file taps; native qualification is separate."""
import ctypes as C
from dataclasses import replace
from pathlib import Path
import wave

import pytest

from carr_library.audio.capture_types import AudioCancelled, AudioError
from carr_library.audio import playback
from carr_library.audio.playback import PlaybackError, PlaybackUnavailable
from carr_library.audio import recording_monitor as monitor
from carr_library.audio.playback_devices import PlaybackDevice


DEVICE = PlaybackDevice(2, 'Explicit output', 'opaque-interface', 1, 2, 3, 2)


class WinMM:
    def __init__(self):
        self.calls, self.headers = [], []
        self.failure, self.actual_id = None, DEVICE.index
    def waveOutGetNumDevs(self): return 3
    def waveOutPause(self, handle):
        self.calls.append(('pause',)); return 0
    def waveOutRestart(self, handle):
        self.calls.append(('resume',)); return 0
    def waveOutGetErrorTextW(self, code, target, count): return 0
    def waveOutGetDevCapsW(self, index, pointer, length):
        caps = C.cast(pointer, C.POINTER(playback._WAVEOUTCAPSW)).contents
        caps.channels = 2
        raw = (DEVICE.name + '\0').encode('utf-16-le')
        C.memmove(C.addressof(caps) + playback._WAVEOUTCAPSW.name.offset, raw, len(raw))
        return 0
    def waveOutOpen(self, output, index, fmt, callback, instance, flags):
        value = C.cast(fmt, C.POINTER(playback._WAVEFORMATEX)).contents
        self.calls.append(('open', index, flags, value.rate, value.channels, value.align))
        assert callback == instance == 0
        if self.failure == ('query' if flags else 'open'):
            return 7
        if not flags:
            C.cast(output, C.POINTER(playback.HANDLE)).contents.value = 1234
        return 0
    def waveOutGetID(self, handle, result):
        assert handle.value == 1234
        C.cast(result, C.POINTER(playback.U32)).contents.value = self.actual_id
        return 0
    def waveOutPrepareHeader(self, handle, pointer, size):
        value = C.cast(pointer, C.POINTER(playback._WAVEHDR)).contents
        self.calls.append(('prepare', value.data, value.length))
        assert size == C.sizeof(playback._WAVEHDR)
        if self.failure == 'prepare': return 1
        self.headers.append(value)
        value.flags |= 2
        return 0
    def waveOutWrite(self, handle, pointer, size):
        value = C.cast(pointer, C.POINTER(playback._WAVEHDR)).contents
        self.calls.append(('write', value.data, C.string_at(value.data, value.length)))
        if self.failure == 'write': return 2
        value.flags |= 16
        return 0
    def waveOutUnprepareHeader(self, handle, pointer, size):
        value = C.cast(pointer, C.POINTER(playback._WAVEHDR)).contents
        self.calls.append(('unprepare', value.data))
        if self.failure == 'unprepare': return 33
        assert not value.flags & 16 or value.flags & 1
        value.flags &= ~2
        # The real driver no longer owns this WAVEHDR after successful unprepare.
        # ctypes.cast(...).contents is a non-owning view of caller memory;
        # retaining it here would make reset/close touch freed native storage.
        address = C.addressof(value)
        active = [header for header in self.headers if C.addressof(header) != address]
        assert len(active) == len(self.headers) - 1
        self.headers[:] = active
        return 0
    def waveOutReset(self, handle):
        self.calls.append(('reset',))
        if self.failure == 'reset': return 9
        for header in self.headers:
            header.flags |= 1
        return 0
    def waveOutClose(self, handle):
        self.calls.append(('close',))
        if self.failure == 'close': return 33
        assert all(not header.flags & 2 for header in self.headers)
        self.headers.clear()
        return 0


@pytest.fixture
def native(monkeypatch):
    library = WinMM()
    monkeypatch.setattr(playback, '_api', lambda: library)
    monkeypatch.setattr(monitor, 'resolve_output', lambda selected, **kwargs: selected)
    monkeypatch.setattr(playback, '_UNRELEASED_DEVICES', [])
    yield library
    # Every test must either acknowledge its own retained handle or explicitly
    # inspect a failed-close latch before making this controlled retry succeed.
    library.failure = None
    for owner in tuple(playback._UNRELEASED_DEVICES):
        owner.close()
    assert not playback._UNRELEASED_DEVICES


def test_monitor_reuses_actual_backend_abi_and_opens_only_selected_output(native):
    assert C.sizeof(playback._WAVEFORMATEX) == 18
    assert C.sizeof(playback._WAVEHDR) == (48 if C.sizeof(C.c_void_p) == 8 else 32)
    owner = monitor.DryMonitor()
    assert native.calls == []
    owner.open(24000, 1, DEVICE)
    assert native.calls == [('open', 2, 0, 24000, 1, 2), ('pause',)]
    assert isinstance(owner.backend, playback._WinMMBackend)
    owner.close()
    assert native.calls[-2:] == [('reset',), ('close',)] and owner.backend is None

def test_four_native_buffers_bound_latency_and_release_only_after_done_and_unprepare(native):
    owner = monitor.DryMonitor()
    owner.open(24000, 1, DEVICE)
    data = b'\x12\x34' * 1200
    assert all(owner.submit(data) for _ in range(4))
    saved = tuple(owner.pending)
    assert not owner.submit(data) and len(native.headers) == 4
    assert sum(token.header.length for token in saved) == 9600  # 200 ms, mono PCM16.
    owner.poll()
    assert tuple(owner.pending) == saved and not any(call[0] == 'unprepare' for call in native.calls)
    saved[0].header.flags |= 1
    owner.poll()
    assert tuple(owner.pending) == saved[1:]
    assert native.calls[-1] == ('unprepare', saved[0].header.data)
    assert [C.addressof(h) for h in native.headers] == [C.addressof(t.header) for t in saved[1:]]
    # Keep the retired token alive here so a stale peer registration is a safe,
    # deterministic assertion failure rather than a dangling-pointer crash.
    saved[0].header.flags = 0
    assert owner.submit(data) and len(owner.pending) == 4
    owner.close()
    assert owner.backend is None and not owner.pending
    assert saved[0].header.flags == 0 and not native.headers


@pytest.mark.parametrize('failure', ['prepare', 'write'])
def test_partial_submission_failure_keeps_exact_pcm_memory_until_acknowledged_close(native, failure):
    owner = monitor.DryMonitor()
    owner.open(24000, 1, DEVICE)
    native.failure = failure
    try:
        with pytest.raises(PlaybackError):
            owner.submit(b'\x01\x02' * 20)
        if failure == 'write':
            assert len(owner.backend.buffers) == 1
            token = owner.backend.buffers[0]
            assert C.string_at(token.header.data, token.header.length) == b'\x01\x02' * 20
        else:
            assert owner.backend.buffers == []
    finally:
        native.failure = None
        owner.close()
    assert owner.backend is None and not owner.pending

@pytest.mark.parametrize('failure', ['reset', 'unprepare', 'close'])
def test_unconfirmed_native_cleanup_retains_authority_and_prevents_new_monitor(native, failure):
    owner = monitor.DryMonitor()
    owner.open(24000, 1, DEVICE)
    owner.submit(b'\x01\x02' * 20)
    backend = owner.backend
    native.failure = failure
    with pytest.raises(PlaybackError):
        owner.close()
    assert backend.handle.value == 1234 and playback._UNRELEASED_DEVICES == [backend]
    if failure != 'close':
        assert len(backend.buffers) == 1
        assert C.string_at(backend.buffers[0].header.data, 4) == b'\x01\x02\x01\x02'
    before = list(native.calls)
    with pytest.raises(PlaybackUnavailable, match='earlier audio buffer'):
        monitor.DryMonitor().open(24000, 1, DEVICE)
    assert native.calls == before
    native.failure = None
    owner.close()
    assert not backend.handle.value and owner.backend is None
    assert not owner.pending and not playback._UNRELEASED_DEVICES
    reopened = monitor.DryMonitor()
    reopened.open(24000, 1, DEVICE)
    reopened.close()

def test_selected_output_displacement_during_open_closes_without_submitting(native, monkeypatch):
    calls = []
    def resolve(device, **kwargs):
        calls.append(device)
        return device if len(calls) == 1 else replace(device, index=3)
    monkeypatch.setattr(monitor, 'resolve_output', resolve)
    owner = monitor.DryMonitor()
    with pytest.raises(AudioError, match='changed while opening'):
        owner.open(24000, 1, DEVICE)
    assert owner.backend is None and not native.headers
    assert native.calls[-2:] == [('reset',), ('close',)]


def test_cancellation_after_native_open_confirms_close_before_returning(native):
    owner = monitor.DryMonitor()
    with pytest.raises(AudioCancelled):
        owner.open(24000, 1, DEVICE, cancelled=lambda: bool(getattr(getattr(owner.backend, 'handle', None), 'value', 0)))
    assert owner.backend is None and not native.headers
    assert native.calls[-2:] == [('reset',), ('close',)]


def test_cancellation_before_native_open_has_no_output_side_effect(native):
    with pytest.raises(AudioCancelled):
        monitor.DryMonitor().open(24000, 1, DEVICE, cancelled=lambda: True)
    assert native.calls == []


@pytest.mark.parametrize('data', [b'', b'\x00', b'\x00' * 2402, bytearray(b'\x00\x00')],
                         ids=['empty','partial-frame','oversized-block','mutable-buffer'])
def test_monitor_refuses_partial_or_oversized_frames_before_native_buffer_allocation(native, data):
    owner = monitor.DryMonitor()
    owner.open(24000, 1, DEVICE)
    try:
        with pytest.raises(ValueError, match='bounded block'):
            owner.submit(data)
        assert not native.headers
    finally:
        owner.close()


class Sink:
    def __init__(self): self.blocks = []
    def submit(self, value):
        self.blocks.append(value)
        return True


def test_real_growing_pcm_tap_reads_only_bounded_tail_without_changing_capture(tmp_path):
    path, sink = tmp_path / 'capture.wav', Sink()
    first = bytes(range(256)) * 100  # 12,800 mono frames.
    next_block = b'\x98\x76' * 1200
    with path.open('wb') as output, wave.open(output, 'wb') as writer:
        writer.setparams((1, 2, 24000, 0, 'NONE', 'PCM'))
        # Match FFmpeg's unknown-length streaming header: monitoring must not
        # allocate according to this declared frame count.
        writer.setnframes(2**30)
        writer.writeframesraw(first)
        output.flush()
        tap = monitor.RecordingMonitorTap(path, 24000, 1, 48000, sink)
        tap.poll()
        assert len(sink.blocks) == 4 and b''.join(sink.blocks) == first[-9600:]
        assert tap.submitted_frames == 4800 and tap.dropped_frames == 8000
        writer.writeframesraw(next_block)
        output.flush()
        tap.poll()
        assert sink.blocks[-1] == next_block and tap.submitted_frames == 6000
        tap.close()
    with wave.open(str(path), 'rb') as reader:
        assert reader.readframes(reader.getnframes()) == first + next_block


def test_growing_pcm_identity_replacement_is_refused_before_more_output(tmp_path):
    path, sink = tmp_path / 'capture.wav', Sink()
    with wave.open(str(path), 'wb') as writer:
        writer.setparams((1, 2, 24000, 0, 'NONE', 'PCM'))
        writer.writeframes(b'\x01\x02' * 100)
    tap = monitor.RecordingMonitorTap(path, 24000, 1, 24000, sink)
    tap.poll()
    # Replacing an open target is a platform-specific primitive. Changing the
    # tap's path to another actual file exercises its same-inode requirement on
    # both systems without claiming Windows MoveFileEx allows open replacement.
    other = tmp_path / 'other.wav'
    other.write_bytes(path.read_bytes())
    tap.path = other
    try:
        with pytest.raises(AudioError, match='changed during monitoring'):
            tap.poll()
        assert len(sink.blocks) == 1
    finally:
        tap.close()


def test_invalid_partial_header_closes_reader_and_does_not_submit(tmp_path):
    path, sink = tmp_path / 'capture.wav', Sink()
    path.write_bytes(b'RIFF')
    tap = monitor.RecordingMonitorTap(path, 24000, 1, 24000, sink)
    tap.poll()
    assert sink.blocks == []
    tap.close()
    assert tap.stream is None
    path.unlink()  # No lingering reader handle, including on Windows.


def test_output_identity_tracks_opaque_selection_not_transient_ordinal():
    assert monitor.output_identity(DEVICE) == monitor.output_identity(replace(DEVICE, index=7))
    assert monitor.output_identity(DEVICE) != monitor.output_identity(replace(DEVICE, interface='replacement'))


def test_finalized_growing_header_updates_frame_limit_without_repeating_previous_pcm(tmp_path):
    path, sink = tmp_path / 'capture.wav', Sink()
    with path.open('wb') as output, wave.open(output, 'wb') as writer:
        writer.setparams((1, 2, 24000, 0, 'NONE', 'PCM'))
        writer.writeframes(b'\x01\x02' * 100)
        output.flush()
        tap = monitor.RecordingMonitorTap(path, 24000, 1, 24000, sink)
        try:
            tap.poll()
            writer.writeframes(b'\x03\x04' * 80)
            output.flush()
            tap.poll()
            assert b''.join(sink.blocks) == b'\x01\x02' * 100 + b'\x03\x04' * 80
            assert tap.submitted_frames == 180 and tap.dropped_frames == 0
        finally:
            tap.close()


def test_malformed_monitor_header_is_bounded_and_never_opens_another_input(tmp_path):
    import struct
    path, sink = tmp_path / 'capture.wav', Sink()
    path.write_bytes(b'RIFF' + struct.pack('<I', 0xffffffff) + b'WAVE'
                     + b'JUNK' + struct.pack('<I', 65536))
    tap = monitor.RecordingMonitorTap(path, 24000, 1, 24000, sink)
    try:
        with pytest.raises(AudioError, match='bounded allowance'):
            tap.poll()
        assert sink.blocks == []
    finally:
        tap.close()


@pytest.mark.parametrize('rate', [16000, 24000, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('streaming', [False, True], ids=['finite', 'streaming'])
def test_combined_monitor_queue_and_growing_pcm_exact_frames(tmp_path, native, rate, channels, streaming):
    """Real file tap plus the actual bounded WinMM owner, controlled native ABI."""
    import struct

    path = tmp_path / 'growing.wav'
    block = rate * 50 // 1000
    width = channels * 2
    first, second, third = 6 * block + 3, block + 1, 2 * block + 2
    total = first + second + third + 1
    # Distinct signed samples in each channel make misalignment, repeated
    # frames, channel swaps and stale reads observable.
    pcm = b''.join(struct.pack('<' + 'h' * channels,
        *((n * 17 + c * 8191) % 65536 - 32768 for c in range(channels)))
        for n in range(total))

    def header(unknown):
        return struct.pack('<4sI4s4sIHHIIHH4sI', b'RIFF',
            0xffffffff if unknown else 36 + len(pcm), b'WAVE', b'fmt ', 16,
            1, channels, rate, rate * width, width, 16, b'data',
            0xffffffff if unknown else len(pcm))

    def frames(start, stop):
        return pcm[start * width:stop * width]

    def writes():
        return [call[2] for call in native.calls if call[0] == 'write']

    def append(output, data):
        output.write(data)
        output.flush()

    owner = monitor.DryMonitor()
    owner.open(rate, channels, DEVICE)
    tap = monitor.RecordingMonitorTap(path, rate, channels, total, owner)
    try:
        with path.open('w+b') as output:
            append(output, header(streaming) + frames(0, first))
            tap.poll()
            assert len(owner.pending) == 4
            assert writes() == [frames(first - (4 - i) * block,
                                       first - (3 - i) * block) for i in range(4)]
            assert (tap.position, tap.submitted_frames, tap.dropped_frames) == (
                first, 4 * block, first - 4 * block)
            # All four native buffers are still owned: new frames must be
            # dropped from the monitor, not from the source recording.
            append(output, frames(first, first + second))
            tap.poll()
            assert len(writes()) == 4 and len(owner.pending) == 4
            assert (tap.position, tap.submitted_frames, tap.dropped_frames) == (
                first + second, 4 * block, first + second - 4 * block)
            # Release exactly two completed buffers and accept two new blocks.
            for token in tuple(owner.pending)[:2]:
                token.header.flags |= 1
            start = first + second
            append(output, frames(start, start + third))
            tap.poll()
            assert writes()[-2:] == [frames(start, start + block),
                                     frames(start + block, start + 2 * block)]
            assert len(writes()) == 6 and len(owner.pending) == 4
            assert (tap.position, tap.submitted_frames, tap.dropped_frames) == (
                total - 1, 6 * block, total - 1 - 6 * block)
            # An incomplete sample frame must not advance any cursor.
            append(output, frames(total - 1, total)[:-1])
            tap.poll()
            assert tap.position == total - 1 and len(writes()) == 6
            # Finish the last frame and settle the streaming header, after
            # freeing only one native slot.
            owner.pending[0].header.flags |= 1
            append(output, pcm[-1:])
            output.seek(0)
            append(output, header(False))
            tap.poll()
            assert writes()[-1] == frames(total - 1, total)
            assert len(writes()) == 7 and len(owner.pending) == 4
            assert (tap.position, tap.submitted_frames, tap.dropped_frames) == (
                total, 6 * block + 1, total - 6 * block - 1)
            tap.poll()
            assert len(writes()) == 7
    finally:
        try:
            tap.close()
        finally:
            owner.close()

    assert owner.backend is None and not owner.pending
    assert path.read_bytes() == header(False) + pcm
    assert len([call for call in native.calls if call[0] == 'open']) == 1
    with wave.open(str(path), 'rb') as reader:
        assert (reader.getframerate(), reader.getnchannels(), reader.getnframes()) == (
            rate, channels, total)
        assert reader.readframes(total) == pcm

@pytest.mark.parametrize('startup', ['changed', 'cancelled'])
@pytest.mark.parametrize('cleanup', ['reset', 'close'])
def test_monitor_open_preserves_primary_error_and_retries_exact_owner(native, monkeypatch, startup, cleanup):
    owner = monitor.DryMonitor()
    resolutions = []

    def resolve(device, **kwargs):
        resolutions.append(device)
        if len(resolutions) == 2:
            native.failure = cleanup
            if startup == 'changed':
                return replace(device, index=3)
        return device

    monkeypatch.setattr(monitor, 'resolve_output', resolve)
    expected = AudioCancelled if startup == 'cancelled' else AudioError
    message = 'cancelled while opening' if startup == 'cancelled' else 'changed while opening'
    backend = None
    try:
        with pytest.raises(expected, match=message) as caught:
            owner.open(24000, 1, DEVICE,
                       cancelled=lambda: startup == 'cancelled' and len(resolutions) >= 2)
        assert type(caught.value) is expected
        assert isinstance(caught.value.__cause__, PlaybackError)
        backend = owner.backend
        assert backend.handle.value == 1234
        assert playback._UNRELEASED_DEVICES == [backend]
        assert owner.device is None and not owner.started and not owner.pending
        assert not native.headers
        assert len(resolutions) == 2
        before = list(native.calls)
        with pytest.raises(AudioError, match='already owned'):
            owner.open(24000, 1, DEVICE)
        assert native.calls == before
    finally:
        native.failure = None
        owner.close()
    assert backend is not None and not backend.handle.value
    assert owner.backend is None and not playback._UNRELEASED_DEVICES
    monkeypatch.setattr(monitor, 'resolve_output', lambda selected, **kwargs: selected)
    owner.open(24000, 1, DEVICE)
    try:
        assert owner.device == DEVICE
        assert owner.submit(b'\x11\x22' * 20)
        assert [call[2] for call in native.calls if call[0] == 'write'] == [b'\x11\x22' * 20]
    finally:
        owner.close()
    assert not native.headers and not playback._UNRELEASED_DEVICES



@pytest.mark.parametrize('control', [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_monitor_open_propagates_process_control_from_cleanup(native, monkeypatch, control):
    owner = monitor.DryMonitor()
    resolutions = []

    def resolve(device, **kwargs):
        resolutions.append(device)
        if len(resolutions) == 2:
            return replace(device, index=3)
        return device

    monkeypatch.setattr(monitor, 'resolve_output', resolve)
    with monkeypatch.context() as patch:
        def interrupted_close(backend):
            raise control('injected process-control during native cleanup')

        patch.setattr(playback._WinMMBackend, 'close', interrupted_close)
        with pytest.raises(control, match='injected process-control'):
            owner.open(24000, 1, DEVICE)

    backend = owner.backend
    assert backend is not None and backend.handle.value == 1234
    assert playback._UNRELEASED_DEVICES == [backend]
    owner.close()
    assert owner.backend is None and not playback._UNRELEASED_DEVICES


@pytest.mark.parametrize('control', [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_monitor_tap_propagates_process_control_from_reader_cleanup(tmp_path, monkeypatch, control):
    path, sink = tmp_path / 'capture.wav', Sink()
    with wave.open(str(path), 'wb') as writer:
        writer.setparams((1, 2, 24000, 0, 'NONE', 'PCM'))
        writer.writeframes(b'\\x01\\x02' * 100)
    original = path.read_bytes()

    class Reader:
        def __init__(self):
            self.closed = False

        def fileno(self):
            raise OSError('injected descriptor failure')

        def close(self):
            if not self.closed:
                self.closed = True
                raise control('injected process-control during reader cleanup')

    reader = Reader()
    tap = monitor.RecordingMonitorTap(path, 24000, 1, 24000, sink)
    monkeypatch.setattr(monitor, '_open_json_file', lambda selected: reader)
    try:
        with pytest.raises(control, match='injected process-control'):
            tap.poll()
        assert tap.stream is reader and reader.closed
        assert tap.identity is None
        assert sink.blocks == []
        assert path.read_bytes() == original
    finally:
        tap.close()
    assert tap.stream is None
    assert path.read_bytes() == original
