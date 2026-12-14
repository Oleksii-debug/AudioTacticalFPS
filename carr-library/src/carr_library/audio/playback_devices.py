"""Explicit Windows waveOut identities for the existing WinMM audio backend.

Uses installed winmm only. Interface names are opaque device identities, not
paths to open. They are session choices, never restored hardware authority.
"""
import ctypes
from dataclasses import dataclass
import os
import threading
import time

IS_WINDOWS = os.name == 'nt'
MAX_DEVICES = 128
MAX_INTERFACE_BYTES = 64 * 1024
MAX_ENUMERATION_SECONDS = 2.0
_INVENTORY_LOCK = threading.Lock()
# Reviewed Microsoft SDK mmddk.h at b07213e28bcc48221c155024f9c5e0e1a92c6497.
DRV_QUERYDEVICEINTERFACE = 0x0800 + 12
DRV_QUERYDEVICEINTERFACESIZE = 0x0800 + 13


class _Caps(ctypes.Structure):
    # Explicit UTF-16 and DWORD widths also allow ABI tests on POSIX hosts.
    _fields_ = [('manufacturer', ctypes.c_uint16), ('product', ctypes.c_uint16),
                ('driver', ctypes.c_uint32), ('name', ctypes.c_uint16 * 32),
                ('formats', ctypes.c_uint32), ('channels', ctypes.c_uint16),
                ('reserved', ctypes.c_uint16), ('support', ctypes.c_uint32)]


@dataclass(frozen=True)
class PlaybackDevice:
    index: int
    name: str
    interface: str
    manufacturer: int
    product: int
    driver: int
    channels: int

    def __post_init__(self):
        if type(self.index) is not int or not 0 <= self.index < MAX_DEVICES:
            raise ValueError('Invalid enumerated playback device index.')
        if (type(self.name) is not str or not self.name or len(self.name) > 32
                or any(ord(char) < 32 for char in self.name)):
            raise ValueError('Invalid enumerated playback device name.')
        if (type(self.interface) is not str or len(self.interface) > MAX_INTERFACE_BYTES // 2
                or any(ord(char) < 32 for char in self.interface)):
            raise ValueError('Invalid enumerated playback interface identity.')
        try:
            self.name.encode('utf-8')
            self.interface.encode('utf-8')
        except UnicodeError as exc:
            raise ValueError('Invalid Unicode playback device identity.') from exc
        for value, maximum in ((self.manufacturer, 65535), (self.product, 65535),
                               (self.driver, 2**32 - 1), (self.channels, 65535)):
            if type(value) is not int or not 0 <= value <= maximum:
                raise ValueError('Invalid enumerated playback device capabilities.')

    @property
    def identity(self):
        return (self.interface, self.name, self.manufacturer, self.product, self.driver, self.channels)

    @property
    def selectable(self):
        return bool(self.interface)


def _text(raw, label):
    # WinMM exposes a NUL-terminated UTF-16 string in a bounded buffer.
    # Only complete, aligned code units preceding its terminator are text.
    if len(raw) % 2:
        raise RuntimeError(f'Windows returned an invalid {label}. Reload devices.')
    end = next((i for i in range(0, len(raw), 2)
                if raw[i:i + 2] == b'\0\0'), None)
    if end is None:
        raise RuntimeError(f'Windows returned an unterminated {label}. Reload devices.')
    try:
        return raw[:end].decode('utf-16-le', 'strict')
    except UnicodeError as exc:
        raise RuntimeError(f'Windows returned an invalid {label}. Reload devices.') from exc


def output_interface(library, device_id, *, cancelled=lambda: False):
    """Read an opaque interface identity using an enumerated waveOut device ID."""
    if type(device_id) is not int or not 0 <= device_id < MAX_DEVICES:
        raise ValueError('Invalid enumerated playback device index.')

    def check():
        if cancelled():
            raise InterruptedError('Playback output verification was cancelled.')

    # waveOutMessage takes a device ID cast to HWAVEOUT, not an open HWAVEOUT handle.
    message = library.waveOutMessage
    size = ctypes.c_uint32(0xffffffff)
    check()
    status = message(ctypes.c_void_p(device_id), DRV_QUERYDEVICEINTERFACESIZE,
                     ctypes.addressof(size), 0)
    check()
    if status != 0:
        raise RuntimeError('Windows could not inspect the selected playback output.')
    if size.value < 2 or size.value > MAX_INTERFACE_BYTES or size.value % 2:
        raise RuntimeError('Windows returned an invalid opened playback interface size.')
    buffer = ctypes.create_string_buffer(size.value)
    ctypes.memset(ctypes.addressof(buffer), 0xff, size.value)
    check()
    status = message(ctypes.c_void_p(device_id), DRV_QUERYDEVICEINTERFACE,
                     ctypes.addressof(buffer), size.value)
    check()
    if status != 0:
        raise RuntimeError('Windows could not read the selected playback output identity.')
    interface = _text(buffer.raw, 'opened playback interface')
    if not interface:
        raise RuntimeError('Windows returned an empty playback interface identity.')
    return interface


def _winmm():
    if not IS_WINDOWS:
        raise RuntimeError('Explicit monitoring output selection requires Windows; no default output was selected.')
    # System32 only; do not load a namesake DLL from an application/data folder.
    return ctypes.WinDLL('winmm.dll', winmode=0x0800)


def _inventory(library, *, check=lambda: None):
    count = library.waveOutGetNumDevs
    count.argtypes, count.restype = [], ctypes.c_uint
    caps = library.waveOutGetDevCapsW
    caps.argtypes = [ctypes.c_size_t, ctypes.POINTER(_Caps), ctypes.c_uint]
    caps.restype = ctypes.c_uint
    message = library.waveOutMessage
    message.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_size_t]
    message.restype = ctypes.c_uint
    check()
    total = count()
    check()
    if type(total) is not int or not 0 <= total <= MAX_DEVICES:
        raise RuntimeError('The playback device inventory exceeds its bound.')
    result = []
    for index in range(total):
        check()
        value = _Caps()
        # Do not let zero-initialized memory supply a missing driver terminator.
        ctypes.memset(ctypes.addressof(value) + _Caps.name.offset, 0xff, 64)
        status = caps(index, ctypes.byref(value), ctypes.sizeof(value))
        check()
        if status != 0:
            raise RuntimeError('A playback device changed or could not be inspected. Reload devices.')
        name = _text(bytes(value.name), 'playback device name')
        # Zero is a valid explicit size, not evidence that the driver wrote it.
        size = ctypes.c_uint32(0xffffffff)
        check()
        status = message(ctypes.c_void_p(index), DRV_QUERYDEVICEINTERFACESIZE, ctypes.addressof(size), 0)
        check()
        if status != 0:
            raise RuntimeError('Windows could not identify a playback device. Reload devices.')
        interface = ''
        if size.value:
            if size.value < 2 or size.value > MAX_INTERFACE_BYTES or size.value % 2:
                raise RuntimeError('Windows returned an invalid playback interface size.')
            buffer = ctypes.create_string_buffer(size.value)
            ctypes.memset(ctypes.addressof(buffer), 0xff, size.value)
            check()
            status = message(ctypes.c_void_p(index), DRV_QUERYDEVICEINTERFACE,
                             ctypes.addressof(buffer), size.value)
            check()
            if status != 0:
                raise RuntimeError('A playback device changed during identification. Reload devices.')
            interface = _text(buffer.raw, 'playback interface')
        result.append(PlaybackDevice(index, name, interface, value.manufacturer,
                                     value.product, value.driver, value.channels))
    check()
    final_total = count()
    check()
    if final_total != total:
        raise RuntimeError('The playback device inventory changed. Reload devices.')
    identities = [row.interface for row in result if row.selectable]
    if len(set(identities)) != len(identities):
        raise RuntimeError('Windows returned ambiguous playback device identities.')
    return tuple(result)


def output_devices(*, cancelled=lambda: False, timeout_seconds=MAX_ENUMERATION_SECONDS):
    """Enumerate twice without opening audio; cancellation is checked between OS calls.

    WinMM has no cancellation handle for these synchronous queries. The deadline
    prevents another query or a late result, but cannot interrupt an OS call.
    A process-wide nonblocking lock prevents a second dialog from starting a
    concurrent native enumeration while an earlier driver call is still running.
    """
    if (type(timeout_seconds) not in (int, float)
            or not 0 < timeout_seconds <= MAX_ENUMERATION_SECONDS):
        raise ValueError('Choose a playback inventory budget of at most two seconds.')
    deadline = time.monotonic() + timeout_seconds
    def check():
        if cancelled():
            raise InterruptedError('Playback output discovery was cancelled.')
        if time.monotonic() >= deadline:
            raise TimeoutError('Playback output discovery exceeded its time budget. Reload devices.')
    check()
    if not _INVENTORY_LOCK.acquire(blocking=False):
        raise TimeoutError('Playback output discovery is already running. Reload devices.')
    try:
        check()
        library = _winmm()
        first = _inventory(library, check=check)
        second = _inventory(library, check=check)
        check()
        if first != second:
            raise RuntimeError('The playback devices changed while being listed. Reload devices.')
        return first
    finally:
        _INVENTORY_LOCK.release()


def resolve_output(device, *, cancelled=lambda: False):
    """Rebind an explicitly selected interface after index changes, never by name."""
    if not isinstance(device, PlaybackDevice) or not device.selectable:
        raise ValueError('Choose an enumerated output with a stable device identity.')
    found = [row for row in output_devices(cancelled=cancelled) if row.identity == device.identity]
    if cancelled():
        raise InterruptedError('Playback output discovery was cancelled.')
    if len(found) != 1:
        raise RuntimeError('The selected playback output is unavailable or changed. Choose an output explicitly; no fallback was used.')
    return found[0]
