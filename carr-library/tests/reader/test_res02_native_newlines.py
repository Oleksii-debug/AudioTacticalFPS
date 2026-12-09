"""Exact native-position contracts, emulated without wx or NVDA."""
import importlib.util
import os
import pytest

if os.environ.get('RES02_OFFSET_FRAGMENT'):
    spec = importlib.util.spec_from_file_location('offsets', os.environ['RES02_OFFSET_FRAGMENT'])
    ui = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ui)
else:
    from carr_library.ui import live_reading as ui


class NativeText:
    def __init__(self, value, units):
        self.value = value
        self.units = units
        self.selection = (0, 0)

    def GetLastPosition(self):
        return self.length(self.value)

    def length(self, value):
        return len(value) if self.units == 'characters' else len(value.encode('utf-16-le')) // 2

    def GetRange(self, first, last):
        if self.units == 'characters':
            return self.value[first:last]
        return self.value.encode('utf-16-le')[2 * first:2 * last].decode('utf-16-le')

    def GetValue(self):
        return self.value

    def GetSelection(self):
        return self.selection


@pytest.mark.parametrize('units', ['characters', 'utf16'])
@pytest.mark.parametrize('source_break', ['\n', '\r', '\r\n'])
def test_exact_after_newline_never_splits_crlf(units, source_break):
    source = 'Я😀' + source_break + '🦉'
    control = NativeText('Я😀\r\n🦉', units)
    pos = ui.native_offset(control, source, len('Я😀' + source_break))
    assert pos == control.length('Я😀\r\n')


@pytest.mark.parametrize('units', ['characters', 'utf16'])
@pytest.mark.parametrize('endpoint', ['start', 'end'])
def test_reject_selection_inside_crlf(units, endpoint):
    source = 'Я😀\n🦉'
    control = NativeText('Я😀\r\n🦉', units)
    split = control.length('Я😀\r')
    control.selection = (split, control.GetLastPosition()) if endpoint == 'start' else (0, split)
    with pytest.raises(ValueError, match='splits a newline'):
        ui.selected_source_offsets(control, source)


@pytest.mark.parametrize('units', ['characters', 'utf16'])
@pytest.mark.parametrize('newline', ['\n', '\r', '\r\n'])
def test_round_trip_adjacent_newlines_and_supplementary_characters(units, newline):
    source = 'Я😀\n\n🦉\n'
    control = NativeText(source.replace('\n', newline), units)
    for offset in range(len(source) + 1):
        position = ui.native_offset(control, source, offset)
        assert position == control.length(source[:offset].replace('\n', newline))
        control.selection = (position, position)
        assert ui.selected_source_offsets(control, source) == (offset, offset)
