"""Bounded WinMM UTF-16 strings; portable ABI fixtures, not physical devices."""
import ctypes
from dataclasses import replace

import pytest

from carr_library.audio import playback_devices as devices


@pytest.mark.parametrize('name', ['A', 'Навушники', 'A\u0100B', '音声', '😀'])
@pytest.mark.parametrize('padding', [b'\x00\xd8', b'\x00\xdc', b'\x00\xd8A\x00'])
def test_terminated_string_ignores_nontext_padding(name, padding):
    raw = (name + '\0').encode('utf-16-le') + padding
    assert devices._text(raw, 'fixture') == name


@pytest.mark.parametrize('raw', [b'A\x00', b'A\x00\x00', b'\x00\xd8\0\0',
                                 b'\x00\xdc\0\0', b'A\x00\x00\x01'])
def test_unterminated_odd_or_invalid_prefix_still_rejected(raw):
    with pytest.raises(RuntimeError):
        devices._text(raw, 'fixture')


def test_terminator_must_be_on_utf16_code_unit_boundary():
    assert devices._text('A\u0100B\0'.encode('utf-16-le'), 'fixture') == 'A\u0100B'


class Function:
    def __init__(self, callback):
        self.callback = callback

    def __call__(self, *args):
        return self.callback(*args)


class NativeFixture:
    def __init__(self, *, padding_name, padding_interface):
        self.padding_name = padding_name
        self.padding_interface = padding_interface
        self.waveOutGetNumDevs = Function(lambda: 1)
        self.waveOutGetDevCapsW = Function(self.caps)
        self.waveOutMessage = Function(self.message)
        self.calls = 0

    def caps(self, index, pointer, size):
        assert index == 0 and size == ctypes.sizeof(devices._Caps)
        value = ctypes.cast(pointer, ctypes.POINTER(devices._Caps)).contents
        value.manufacturer, value.product, value.driver, value.channels = 1, 2, 3, 2
        raw = 'Навушники\0'.encode('utf-16-le') + self.padding_name
        ctypes.memmove(ctypes.addressof(value) + devices._Caps.name.offset, raw, len(raw))
        return 0

    def message(self, handle, command, first, second):
        raw = 'opaque-interface\0'.encode('utf-16-le') + self.padding_interface
        if command == devices.DRV_QUERYDEVICEINTERFACESIZE:
            ctypes.cast(first, ctypes.POINTER(ctypes.c_uint32)).contents.value = len(raw)
        elif command == devices.DRV_QUERYDEVICEINTERFACE:
            assert second == len(raw)
            ctypes.memmove(first, raw, len(raw))
            self.calls += 1
        else:
            pytest.fail('Unexpected WinMM message')
        return 0


@pytest.mark.parametrize('name_padding,interface_padding', [
    (b'\x00\xd8', b''), (b'', b'\x00\xdc'), (b'\x00\xd8', b'\x00\xdc')])
def test_two_native_inventory_passes_and_explicit_rebind(monkeypatch, name_padding, interface_padding):
    native = NativeFixture(padding_name=name_padding, padding_interface=interface_padding)
    monkeypatch.setattr(devices, '_winmm', lambda: native)
    row, = devices.output_devices()
    assert row == devices.PlaybackDevice(0, 'Навушники', 'opaque-interface', 1, 2, 3, 2)
    assert devices.resolve_output(row) == row
    assert native.calls == 4
    with pytest.raises(RuntimeError, match='no fallback'):
        devices.resolve_output(replace(row, interface='missing'))
