"""Exercise the complete WinMM input owner with a deterministic ctypes API.

This verifies the production buffer/stop/publication route on any host; it is
not physical-device or native Windows qualification.
"""
import ctypes as C
from hashlib import sha256
from types import SimpleNamespace
import wave

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import recording, windows_recording as native
from carr_library.audio.capture_types import AudioCleanupPending, AudioError, AudioUnavailable
from carr_library.library_backup import restore_backup


INTERFACE = 'synthetic-selected-input-interface'


class InputAPI:
    """A bounded FIFO source; Reset returns all queued, partially filled buffers."""
    def __init__(self, payload, *, displaced=False, malformed=False):
        self.payload, self.position = payload, 0
        self.prepared, self.queued, self.calls = {}, [], []
        self.started, self.closed, self.failure = False, False, None
        self.displaced, self.malformed = displaced, malformed

    def waveInGetNumDevs(self):
        return 1

    def waveInGetDevCapsW(self, index, pointer, size):
        assert index == 0 and size == C.sizeof(native._InputCaps)
        caps = C.cast(pointer, C.POINTER(native._InputCaps)).contents
        caps.channels = 2
        name = 'Synthetic input\0'.encode('utf-16-le')
        C.memmove(C.addressof(caps) + native._InputCaps.name.offset, name, len(name))
        return 0

    def waveInMessage(self, index, message, target, size):
        text = ('displaced' if self.displaced and self.prepared else INTERFACE)
        data = (text + '\0').encode('utf-16-le')
        if message == native.DRV_QUERYDEVICEINTERFACESIZE:
            C.cast(target, C.POINTER(native.U32)).contents.value = len(data)
        else:
            assert message == native.DRV_QUERYDEVICEINTERFACE and size == len(data)
            C.memmove(target, data, len(data))
        return 0

    def waveInGetErrorTextW(self, code, target, count):
        return 0

    def waveInOpen(self, output, index, fmt, callback, instance, flags):
        value = C.cast(fmt, C.POINTER(native._WAVEFORMATEX)).contents
        assert (index, callback, instance, flags) == (0, 0, 0, 0)
        assert (value.format, value.bits, value.align) == (1, 16, value.channels * 2)
        self.calls.append('open')
        C.cast(output, C.POINTER(native.HANDLE)).contents.value = 1234
        return 0

    def waveInGetID(self, handle, pointer):
        assert handle.value == 1234
        C.cast(pointer, C.POINTER(native.U32)).contents.value = 1 if self.displaced else 0
        return 0

    def waveInPrepareHeader(self, handle, pointer, size):
        header = C.cast(pointer, C.POINTER(native._WAVEHDR)).contents
        assert size == C.sizeof(native._WAVEHDR) and handle.value == 1234
        assert header.length > 0
        header.flags |= 2
        self.prepared[C.addressof(header)] = header
        self.calls.append('prepare')
        return 0

    def fill(self, header):
        data = self.payload[self.position:self.position + header.length]
        self.position += len(data)
        C.memmove(header.data, data, len(data))
        header.recorded = len(data)
        if self.malformed:
            header.recorded = header.length + 2
        header.flags = (header.flags | 1) & ~16

    def waveInAddBuffer(self, handle, pointer, size):
        header = C.cast(pointer, C.POINTER(native._WAVEHDR)).contents
        assert header.flags & 2
        self.queued = [item for item in self.queued if C.addressof(item) != C.addressof(header)]
        self.queued.append(header)
        header.flags = (header.flags | 16) & ~1
        if self.started:
            self.fill(header)
        return 0

    def waveInStart(self, handle):
        self.calls.append('start')
        self.started = True
        for header in self.queued:
            self.fill(header)
        return 0

    def waveInReset(self, handle):
        self.calls.append('reset')
        if self.failure == 'reset':
            return 33
        self.started = False
        for header in self.queued:
            header.flags = (header.flags | 1) & ~16
        return 0

    def waveInUnprepareHeader(self, handle, pointer, size):
        header = C.cast(pointer, C.POINTER(native._WAVEHDR)).contents
        self.calls.append('unprepare')
        if self.failure == 'unprepare':
            return 33
        assert not header.flags & 16
        header.flags &= ~2
        del self.prepared[C.addressof(header)]
        return 0

    def waveInClose(self, handle):
        self.calls.append('close')
        if self.failure == 'close':
            return 33
        assert not self.prepared
        self.queued.clear()
        self.closed = True
        return 0


def pcm(path):
    with wave.open(str(path), 'rb') as reader:
        return reader.getparams(), reader.readframes(reader.getnframes())


def capture(tmp_path, monkeypatch, api, *, frames, channels=1, stopped=lambda: False, progress=lambda value: None):
    monkeypatch.setattr(native, '_api', lambda: api)
    target = tmp_path / 'take.wav'
    native.capture_pcm(INTERFACE, target, rate=16000, channels=channels,
        max_frames=frames, timeout=5, stopped=stopped, cancelled=lambda: False, progress=progress)
    return target


@pytest.mark.parametrize('channels', [1, 2])
def test_native_duration_limit_retains_exact_pcm_then_releases_all_buffers(tmp_path, monkeypatch, channels):
    assert C.sizeof(native._InputCaps) == 80
    frames = 2017
    payload = bytes((i * 31) % 256 for i in range(5000 * channels * 2))
    api = InputAPI(payload)
    target = capture(tmp_path, monkeypatch, api, frames=frames, channels=channels)
    info, data = pcm(target)
    assert (info.nframes, info.nchannels, info.sampwidth, info.framerate) == (frames, channels, 2, 16000)
    assert data == payload[:frames * channels * 2]
    assert api.closed and not api.prepared
    assert api.calls[-6:] == ['reset', *['unprepare'] * 4, 'close']


@pytest.mark.parametrize('channels', [1, 2])
def test_native_stop_drains_the_final_partial_buffer_without_padding(tmp_path, monkeypatch, channels):
    frames = 3 * 800 + 17
    payload = bytes((i * 17) % 256 for i in range(frames * channels * 2))
    api, progress = InputAPI(payload), []
    target = capture(tmp_path, monkeypatch, api, frames=16000, channels=channels,
                     stopped=lambda: bool(progress), progress=progress.append)
    info, data = pcm(target)
    assert info.nframes == frames and data == payload
    assert progress == [800 / 16000, 1600 / 16000, 2400 / 16000, frames / 16000]
    assert api.calls.count('reset') == 1 and api.closed


@pytest.mark.parametrize('failure', ['reset', 'unprepare', 'close'])
def test_native_failed_cleanup_retains_buffers_until_confirmed_retry(tmp_path, monkeypatch, failure):
    api = InputAPI(b'\x11\x22' * 16000)
    api.failure = failure
    owner = None
    try:
        with pytest.raises(AudioCleanupPending) as error:
            capture(tmp_path, monkeypatch, api, frames=100)
        owner = error.value.cleanup_owner
        assert not api.closed and not owner.quiescent
        assert bool(api.prepared) is (failure != 'close')
    finally:
        api.failure = None
        if owner is not None:
            owner.close()
            assert owner.quiescent_event.wait(3)
    assert api.closed and not api.prepared


def test_native_displaced_device_never_starts_or_queues_audio(tmp_path, monkeypatch):
    api = InputAPI(b'\x11\x22' * 100, displaced=True)
    with pytest.raises(AudioUnavailable, match='differs'):
        capture(tmp_path, monkeypatch, api, frames=100)
    assert 'prepare' not in api.calls and 'start' not in api.calls
    assert api.closed


def test_native_invalid_buffer_length_is_not_published_as_pcm(tmp_path, monkeypatch):
    api = InputAPI(b'\x11\x22' * 100, malformed=True)
    with pytest.raises(AudioError, match='invalid PCM'):
        capture(tmp_path, monkeypatch, api, frames=100)
    assert api.closed and not api.prepared
    assert pcm(tmp_path / 'take.wav')[0].nframes == 0


def disk_space(monkeypatch, free):
    """Change available capacity without filling or reserving the real volume."""
    state = SimpleNamespace(free=free)
    monkeypatch.setattr(recording.shutil, 'disk_usage', lambda path: state)
    return state


@pytest.mark.parametrize('channels', [1, 2])
def test_native_low_disk_never_opens_the_microphone(tmp_path, monkeypatch, channels):
    reserve = recording.AudioBudget().reserve_disk_bytes
    disk_space(monkeypatch, reserve - 1)
    api = InputAPI(b'\x11\x22' * 16000 * channels)
    with pytest.raises(AudioError, match='disk reserve'):
        capture(tmp_path, monkeypatch, api, frames=16000, channels=channels)
    assert api.calls == [] and not api.prepared
    assert pcm(tmp_path / 'take.wav')[0].nframes == 0


@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('stop_after_first', [False, True])
def test_native_disk_reserve_stops_before_another_pcm_write(
        tmp_path, monkeypatch, channels, stop_after_first):
    reserve = recording.AudioBudget().reserve_disk_bytes
    capacity = disk_space(monkeypatch, reserve + 1024**2)
    api = InputAPI(bytes((i * 13) % 256 for i in range(16000 * channels * 2)))
    reported = []

    def progress(seconds):
        reported.append(seconds)
        capacity.free = reserve - 1

    with pytest.raises(AudioError, match='disk reserve'):
        capture(tmp_path, monkeypatch, api, frames=16000, channels=channels,
                stopped=lambda: stop_after_first and bool(reported), progress=progress)
    info, data = pcm(tmp_path / 'take.wav')
    assert info.nframes == 800 and data == api.payload[:800 * channels * 2]
    assert reported == [800 / 16000]
    assert api.closed and not api.prepared
    assert api.calls.count('reset') == 1


@pytest.mark.parametrize('channels', [1, 2])
def test_native_next_pcm_buffer_must_fit_above_disk_reserve(tmp_path, monkeypatch, channels):
    reserve = recording.AudioBudget().reserve_disk_bytes
    disk_space(monkeypatch, reserve + 44 + 800 * channels * 2 - 1)
    api = InputAPI(b'\x11\x22' * 16000 * channels)
    with pytest.raises(AudioError, match='disk reserve'):
        capture(tmp_path, monkeypatch, api, frames=16000, channels=channels)
    assert pcm(tmp_path / 'take.wav')[0].nframes == 0
    assert api.closed and not api.prepared


@pytest.mark.parametrize('channels', [1, 2])
def test_native_exact_next_pcm_buffer_disk_boundary_is_admitted(tmp_path, monkeypatch, channels):
    reserve = recording.AudioBudget().reserve_disk_bytes
    frames = 800
    disk_space(monkeypatch, reserve + 44 + frames * channels * 2)
    api = InputAPI(b'\x11\x22' * frames * channels)
    target = capture(tmp_path, monkeypatch, api, frames=frames, channels=channels)
    info, data = pcm(target)
    assert info.nframes == frames and data == api.payload
    assert api.closed and not api.prepared


@pytest.mark.parametrize('channels', [1, 2])
def test_native_disk_failure_publishes_no_recording_and_allows_a_new_take(
        tmp_path, monkeypatch, channels):
    reserve = recording.AudioBudget().reserve_disk_bytes
    capacity = disk_space(monkeypatch, 2 * 1024**3)
    payload = b'\x11\x22' * 16000 * channels
    api = InputAPI(payload)
    monkeypatch.setattr(native, '_api', lambda: api)
    runtime = tmp_path / 'fixture-winmm.dll'
    runtime.write_bytes(b'Synthetic Windows input runtime identity')
    monkeypatch.setattr(native, 'runtime_path', lambda: runtime)
    app = LibraryApp(tmp_path / 'library')
    service = recording.RecordingService(app.root)
    identity = sha256(('winmm:' + INTERFACE).encode()).hexdigest()
    service._devices = {identity: recording.RecordingDevice(identity, 'Synthetic input', INTERFACE, 'winmm')}
    service._engine_hash = sha256(runtime.read_bytes()).hexdigest()
    options = recording.RecordingOptions(max_seconds=1, sample_rate=16000, channels=channels)
    progress = []

    def consume_disk(seconds):
        progress.append(seconds)
        capacity.free = reserve - 1

    with pytest.raises(AudioError, match='Windows microphone.*disk reserve'):
        service.capture(identity, options=options, progress=consume_disk)
    assert progress == [800 / 16000]
    assert api.closed and not api.prepared
    assert not list(service.root.glob('*.json')) and not list(service.root.glob('*.wav'))
    assert not list(service.root.glob('.pending-recording-*'))

    capacity.free = 2 * 1024**3
    api = InputAPI(payload)
    result = service.capture(identity, options=options)
    assert result['completion'] == 'duration-limit'
    assert result['audio']['frames'] == 16000 and pcm(result['path'])[1] == payload
    assert service.get(result['id']) == result
    assert api.closed and not api.prepared


def test_complete_native_service_recording_survives_backup_without_device_authority(tmp_path, monkeypatch):
    payload = bytes((i * 29) % 256 for i in range(16000 * 4))
    api = InputAPI(payload)
    monkeypatch.setattr(native, '_api', lambda: api)
    runtime = tmp_path / 'fixture-winmm.dll'
    runtime.write_bytes(b'Synthetic Windows input runtime identity')
    monkeypatch.setattr(native, 'runtime_path', lambda: runtime)
    app = LibraryApp(tmp_path / 'library')
    service = recording.RecordingService(app.root)
    identity = sha256(('winmm:' + INTERFACE).encode()).hexdigest()
    service._devices = {identity: recording.RecordingDevice(identity, 'Synthetic input', INTERFACE, 'winmm')}
    service._engine_hash = sha256(runtime.read_bytes()).hexdigest()
    result = service.capture(identity,
        options=recording.RecordingOptions(max_seconds=1, sample_rate=16000, channels=2))
    assert result['schema'] == 'carr-recording/3' and result['completion'] == 'duration-limit'
    assert result['audio']['frames'] == 16000 and pcm(result['path'])[1] == payload
    assert result['segments'][0]['pcm_sha256'] == sha256(payload).hexdigest()
    assert service.get(result['id']) == result and api.closed
    before_calls = tuple(api.calls)
    backup, restored = tmp_path / 'backup', tmp_path / 'restored'
    manifest = app.backup(backup)
    restore_backup(backup, restored, expected_manifest_sha256=manifest)
    recovered = recording.RecordingService(restored)
    value = recovered.get(result['id'])
    assert value['audio'] == result['audio'] and pcm(value['path'])[1] == payload
    assert recovered._devices == {} and tuple(api.calls) == before_calls
