"""Explicit PCM microphone capture using the Windows multimedia API."""
import ctypes as C
from collections import deque
from pathlib import Path
import shutil
import time
import wave

from .capture_types import AudioBudget, AudioCancelled, AudioError, AudioUnavailable
from .cleanup import pending_cleanup
from .playback import HANDLE, U16, U32, UPTR, _WAVEFORMATEX, _WAVEHDR
from .playback_devices import (DRV_QUERYDEVICEINTERFACE, DRV_QUERYDEVICEINTERFACESIZE,
                               MAX_DEVICES, MAX_INTERFACE_BYTES, _text)

_DONE = 0x00000001
_SYSTEM32 = 0x00000800
_BUFFER_COUNT = 4


class MicrophoneOpenError(AudioUnavailable):
    """The selected WinMM input could not open; the OS diagnostic is preserved."""


class _InputCaps(C.Structure):
    _fields_ = [('manufacturer', U16), ('product', U16), ('version', U32),
                ('name', U16 * 32), ('formats', U32), ('channels', U16),
                ('reserved', U16)]


def _api():
    dll = C.WinDLL('winmm.dll', winmode=_SYSTEM32)
    header = [HANDLE, C.POINTER(_WAVEHDR), U32]
    signatures = {
        'waveInGetNumDevs': [],
        'waveInGetDevCapsW': [UPTR, C.POINTER(_InputCaps), U32],
        'waveInMessage': [HANDLE, U32, UPTR, UPTR],
        'waveInOpen': [C.POINTER(HANDLE), U32, C.POINTER(_WAVEFORMATEX), UPTR, UPTR, U32],
        'waveInGetID': [HANDLE, C.POINTER(U32)],
        'waveInPrepareHeader': header,
        'waveInAddBuffer': header,
        'waveInUnprepareHeader': header,
        'waveInStart': [HANDLE],
        'waveInReset': [HANDLE],
        'waveInClose': [HANDLE],
        'waveInGetErrorTextW': [U32, C.c_wchar_p, U32],
    }
    for name, arguments in signatures.items():
        operation = getattr(dll, name)
        operation.argtypes, operation.restype = arguments, U32
    return dll


def runtime_path():
    get_directory = C.WinDLL('kernel32.dll', winmode=_SYSTEM32).GetSystemDirectoryW
    get_directory.argtypes, get_directory.restype = [C.c_wchar_p, U32], U32
    directory = C.create_unicode_buffer(32768)
    if not 0 < get_directory(directory, len(directory)) < len(directory):
        raise AudioUnavailable('The Windows multimedia runtime directory is unavailable.')
    return Path(directory.value) / 'winmm.dll'


def _check(dll, code, operation, error=AudioError):
    if code:
        description = C.create_unicode_buffer(256)
        dll.waveInGetErrorTextW(code, description, len(description))
        raise error(f'{operation} failed ({code}): {description.value or "Windows audio device error."}')


def _identity(dll, index):
    size = U32()
    _check(dll, dll.waveInMessage(index, DRV_QUERYDEVICEINTERFACESIZE, C.addressof(size), 0),
           'Windows microphone identification', AudioUnavailable)
    if size.value == 0:
        return ''
    if size.value > MAX_INTERFACE_BYTES or size.value % 2:
        raise AudioUnavailable('Windows returned an invalid microphone interface size.')
    buffer = C.create_string_buffer(size.value)
    _check(dll, dll.waveInMessage(index, DRV_QUERYDEVICEINTERFACE,
           C.addressof(buffer), size.value), 'Windows microphone identification', AudioUnavailable)
    return _text(buffer.raw, 'microphone interface')


def _devices(dll, cancelled):
    count = dll.waveInGetNumDevs()
    if count > MAX_DEVICES:
        raise AudioUnavailable('The Windows microphone inventory exceeds its device allowance.')
    devices = {}
    for index in range(count):
        if cancelled():
            raise AudioCancelled('Microphone discovery cancelled.')
        caps = _InputCaps()
        _check(dll, dll.waveInGetDevCapsW(index, C.byref(caps), C.sizeof(caps)),
               'Windows microphone inspection', AudioUnavailable)
        interface = _identity(dll, index)
        if interface:
            if interface in devices:
                raise AudioUnavailable('Windows returned ambiguous microphone identities.')
            devices[interface] = (index, _text(bytes(caps.name), 'microphone name'))
    if cancelled():
        raise AudioCancelled('Microphone discovery cancelled.')
    if dll.waveInGetNumDevs() != count:
        raise AudioUnavailable('The Windows microphone inventory changed. Refresh devices.')
    return devices


def input_devices(*, cancelled):
    """Inspect interfaces without opening a microphone."""
    return tuple((interface, name) for interface, (_, name) in _devices(_api(), cancelled).items())


class _Input:
    def __init__(self, dll):
        self.dll = dll
        self.handle = HANDLE()
        self.headers = {}
        self.reset_confirmed = False

    def open(self, index, interface, rate, channels):
        width = channels * 2
        pcm = _WAVEFORMATEX(1, channels, rate, rate * width, width, 16, 0)
        dll = self.dll
        _check(dll, dll.waveInOpen(C.byref(self.handle), index, C.byref(pcm), 0, 0, 0),
               'Opening the selected Windows microphone', MicrophoneOpenError)
        actual = U32()
        _check(dll, dll.waveInGetID(self.handle, C.byref(actual)), 'Verifying the opened Windows microphone')
        if actual.value != index or _identity(dll, actual.value) != interface:
            raise AudioUnavailable('The opened microphone differs from the selected Windows interface.')
        for _ in range(_BUFFER_COUNT):
            data = C.create_string_buffer(max(1, rate // 20) * width)
            header = _WAVEHDR(data=C.addressof(data), length=len(data))
            _check(dll, dll.waveInPrepareHeader(self.handle, C.byref(header), C.sizeof(header)),
                   'Preparing a Windows microphone buffer')
            self.headers[id(header)] = (header, data)
            self.queue(header)

    def queue(self, header):
        header.recorded = 0
        _check(self.dll, self.dll.waveInAddBuffer(self.handle, C.byref(header), C.sizeof(header)),
               'Queuing a Windows microphone buffer')

    def reset(self):
        if self.handle and not self.reset_confirmed:
            _check(self.dll, self.dll.waveInReset(self.handle), 'Stopping the Windows microphone')
            self.reset_confirmed = True

    def close(self):
        if self.handle:
            self.reset()
            for key, (header, _) in tuple(self.headers.items()):
                _check(self.dll, self.dll.waveInUnprepareHeader(self.handle, C.byref(header), C.sizeof(header)),
                       'Releasing a Windows microphone buffer')
                del self.headers[key]
            _check(self.dll, self.dll.waveInClose(self.handle), 'Closing the Windows microphone')
            self.handle = HANDLE()


def capture_pcm(interface, path, *, rate, channels, max_frames, timeout, stopped, cancelled, progress):
    """Write one bounded PCM segment and verify release before acknowledging stop."""
    dll = _api()
    device = _devices(dll, cancelled).get(interface)
    if device is None:
        raise AudioUnavailable('The selected Windows microphone is no longer present. Refresh devices.')
    source = _Input(dll)
    width, written = channels * 2, 0
    deadline = time.monotonic() + timeout
    target = Path(path)
    reserve = AudioBudget().reserve_disk_bytes

    def check_disk_space(additional_bytes):
        # Native capture has no FFmpeg watchdog. Keep the same free-space
        # reserve while other applications can consume the admitted volume.
        if shutil.disk_usage(target.parent).free < reserve + additional_bytes:
            raise AudioError('The Windows microphone stopped to preserve its disk reserve.')

    try:
        with target.open('xb') as stream, wave.open(stream, 'wb') as writer:
            writer.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
            if cancelled():
                raise AudioCancelled('Recording cancelled before opening the microphone.')
            if stopped():
                return
            check_disk_space(44)
            source.open(device[0], interface, rate, channels)
            if cancelled():
                raise AudioCancelled('Recording cancelled before starting the microphone.')
            if stopped():
                return
            _check(dll, dll.waveInStart(source.handle), 'Starting the selected Windows microphone')
            queue = deque(header for header, _ in source.headers.values())
            stopping = False
            while written < max_frames and queue:
                if cancelled():
                    raise AudioCancelled('Recording cancelled; unfinished segments discarded.')
                if time.monotonic() >= deadline:
                    raise AudioError('The Windows microphone exceeded its capture deadline.')
                if not stopping and stopped():
                    stopping = True
                    source.reset()  # Return all buffers including the final partial one.
                header = queue[0]
                if not header.flags & _DONE:
                    if stopping:
                        raise AudioError('Windows did not return the microphone buffer after stop.')
                    time.sleep(.01)
                    continue
                queue.popleft()
                if header.recorded > header.length or header.recorded % width:
                    raise AudioError('Windows returned an invalid PCM buffer length.')
                count = min(header.recorded // width, max_frames - written)
                if count:
                    # wave writes its PCM header with the first sample block.
                    # Stop drains queued input through this same bounded path.
                    check_disk_space(count * width + (44 if not written else 0))
                    writer.writeframes(C.string_at(header.data, count * width))
                    stream.flush()
                    written += count
                    progress(written / rate)
                if not stopping and written < max_frames:
                    source.queue(header)
                    queue.append(header)
    finally:
        try:
            source.close()
        except (Exception, KeyboardInterrupt, SystemExit) as error:
            raise pending_cleanup(source.close, message='Windows microphone cleanup is pending; its admission remains reserved.') from error
