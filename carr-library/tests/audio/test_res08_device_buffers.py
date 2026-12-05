"""Synthetic WinMM admission regressions; no device is opened."""
import ctypes

import pytest

from carr_library.audio import playback_devices as devices


class Function:
    def __init__(self, callback):
        self.callback = callback

    def __call__(self, *args):
        return self.callback(*args)


class NativeFixture:
    def __init__(self, name, interface, declared=64):
        self.name, self.interface, self.declared = name, interface, declared
        self.waveOutGetNumDevs = Function(lambda: 1)
        self.waveOutGetDevCapsW = Function(self.caps)
        self.waveOutMessage = Function(self.message)

    def caps(self, index, pointer, size):
        value = ctypes.cast(pointer, ctypes.POINTER(devices._Caps)).contents
        value.manufacturer, value.product, value.driver, value.channels = 1, 2, 3, 2
        ctypes.memmove(ctypes.addressof(value) + devices._Caps.name.offset,
                       self.name, len(self.name))
        return 0

    def message(self, handle, command, first, second):
        if command == devices.DRV_QUERYDEVICEINTERFACESIZE:
            ctypes.cast(first, ctypes.POINTER(ctypes.c_uint32)).contents.value = self.declared
        else:
            assert command == devices.DRV_QUERYDEVICEINTERFACE
            assert second == self.declared
            ctypes.memmove(first, self.interface, len(self.interface))
        return 0


@pytest.mark.parametrize('name', ['A', 'Навушники', '音声', '😀'])
def test_success_without_written_name_terminator_rejected(monkeypatch, name):
    native = NativeFixture(name.encode('utf-16-le'), b'i\0\0\0')
    monkeypatch.setattr(devices, '_winmm', lambda: native)
    with pytest.raises(RuntimeError, match='unterminated playback device name'):
        devices.output_devices()


@pytest.mark.parametrize('interface', ['A', 'opaque-interface', '音声', '😀'])
def test_success_without_written_interface_terminator_rejected(monkeypatch, interface):
    native = NativeFixture(b'A\0\0\0', interface.encode('utf-16-le'))
    monkeypatch.setattr(devices, '_winmm', lambda: native)
    with pytest.raises(RuntimeError, match='unterminated playback interface'):
        devices.output_devices()


@pytest.mark.parametrize('name,interface', [('A', 'i'), ('Навушники', '音声'), ('😀', '😀')])
def test_real_terminators_allow_unwritten_tail(monkeypatch, name, interface):
    native = NativeFixture((name + '\0').encode('utf-16-le'),
                           (interface + '\0').encode('utf-16-le'))
    monkeypatch.setattr(devices, '_winmm', lambda: native)
    row, = devices.output_devices()
    assert (row.name, row.interface) == (name, interface)
    assert devices.resolve_output(row) == row


def test_late_cancel_rebind_does_not_return_device(monkeypatch):
    device = devices.PlaybackDevice(0, 'A', 'i', 1, 2, 3, 2)
    flag = False

    def inventory(*, cancelled):
        nonlocal flag
        assert not cancelled()
        flag = True
        return (device,)

    monkeypatch.setattr(devices, 'output_devices', inventory)
    with pytest.raises(InterruptedError, match='cancelled'):
        devices.resolve_output(device, cancelled=lambda: flag)
