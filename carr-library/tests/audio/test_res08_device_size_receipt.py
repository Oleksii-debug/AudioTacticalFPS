"""Synthetic WinMM size-query receipt; a successful status is not a write."""
import ctypes

import pytest

from carr_library.audio import playback_devices as devices


class Function:
    def __init__(self, callback):
        self.callback = callback

    def __call__(self, *args):
        return self.callback(*args)


class NativeFixture:
    def __init__(self, size_bytes):
        self.size_bytes = size_bytes
        self.interface_calls = 0
        self.waveOutGetNumDevs = Function(lambda: 1)
        self.waveOutGetDevCapsW = Function(self.caps)
        self.waveOutMessage = Function(self.message)

    def caps(self, index, pointer, size):
        row = ctypes.cast(pointer, ctypes.POINTER(devices._Caps)).contents
        row.manufacturer, row.product, row.driver, row.channels = 1, 2, 3, 2
        raw = 'Навушники\0'.encode('utf-16-le')
        ctypes.memmove(ctypes.addressof(row) + devices._Caps.name.offset, raw, len(raw))
        return 0

    def message(self, handle, command, first, second):
        if command == devices.DRV_QUERYDEVICEINTERFACESIZE:
            if self.size_bytes:
                ctypes.memmove(first, self.size_bytes, len(self.size_bytes))
        elif command == devices.DRV_QUERYDEVICEINTERFACE:
            self.interface_calls += 1
            raw = 'i\0'.encode('utf-16-le')
            assert second == len(raw)
            ctypes.memmove(first, raw, len(raw))
        else:
            pytest.fail('Unexpected WinMM message')
        return 0


@pytest.mark.parametrize('size_bytes', [b'', b'\x00', b'\x00\x00', b'\x00\x00\x00',
                                         b'\x04', b'\x04\x00', b'\x04\x00\x00'])
def test_success_with_unwritten_or_short_size_is_not_inventory(monkeypatch, size_bytes):
    native = NativeFixture(size_bytes)
    monkeypatch.setattr(devices, '_winmm', lambda: native)
    with pytest.raises(RuntimeError, match='interface size'):
        devices.output_devices()
    assert native.interface_calls == 0


@pytest.mark.parametrize('size,expected,selectable,calls', [(0, '', False, 0), (4, 'i', True, 2)])
def test_explicit_dword_size_preserves_supported_choices(monkeypatch, size, expected, selectable, calls):
    native = NativeFixture(size.to_bytes(4, 'little'))
    monkeypatch.setattr(devices, '_winmm', lambda: native)
    row, = devices.output_devices()
    assert row.interface == expected
    assert row.selectable is selectable
    assert native.interface_calls == calls
