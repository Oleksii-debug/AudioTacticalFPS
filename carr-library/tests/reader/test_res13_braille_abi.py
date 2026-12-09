"""Synthetic ctypes boundary checks, not installed Liblouis or tactile acceptance."""
import ctypes
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.reader import braille_export as module


class Function:
    def __init__(self, callback):
        self.callback = callback

    def __call__(self, *args):
        return self.callback(*args)


def fake_library(monkeypatch, width, *, result=1, consumed=None, used=None,
                 output=(0x2801, 0x2800, 0x28ff)):
    calls = []

    def translate(table, raw, count, cells, out_length, typeform, spacing, mode):
        count = ctypes.cast(count, ctypes.POINTER(ctypes.c_int))
        out_length = ctypes.cast(out_length, ctypes.POINTER(ctypes.c_int))
        capacity = out_length[0]
        calls.append(('translate', table, tuple(raw), count[0], capacity,
                      typeform, spacing, mode))
        for index, cell in enumerate(output):
            cells[index] = cell
        if consumed is not None:
            count[0] = consumed
        out_length[0] = len(output) if used is None else used
        return result

    dll = SimpleNamespace(lou_charSize=Function(lambda: width),
                          lou_free=Function(lambda: calls.append(('free',))),
                          lou_translateString=Function(translate))

    def load(path, *, winmode):
        calls.append(('load', path, winmode))
        return dll

    monkeypatch.setattr(module.ctypes, 'WinDLL', load, raising=False)
    return dll, calls


@pytest.mark.parametrize('width, expected_units', [
    (2, (0x0416, 0xd83d, 0xde00, 0x0061)),
    (4, (0x0416, 0x1f600, 0x0061)),
])
def test_unicode_abi_counts_code_units_and_uses_explicit_table(monkeypatch, width, expected_units):
    dll, calls = fake_library(monkeypatch, width)
    table = Path('таблиці') / 'uk.utb'
    translator = module._Liblouis(Path('liblouis.dll'), table)
    assert translator.line('Ж😀a', 1) == '⠁⠀⣿'
    assert calls == [('load', 'liblouis.dll', 0x0900),
                     ('translate', str(table).encode('utf-8'), expected_units,
                      len(expected_units), 256, None, None, 68)]
    unit = ctypes.c_uint16 if width == 2 else ctypes.c_uint32
    length = ctypes.POINTER(ctypes.c_int)
    assert dll.lou_translateString.argtypes == [ctypes.c_char_p, ctypes.POINTER(unit),
        length, ctypes.POINTER(unit), length, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
    assert dll.lou_translateString.restype is ctypes.c_int


@pytest.mark.parametrize('width', [2, 4])
@pytest.mark.parametrize('override', [
    {'result': 0}, {'result': -1}, {'consumed': 0}, {'consumed': 4},
    {'used': 0}, {'used': -1}, {'used': 257},
])
def test_incomplete_or_impossible_native_result_rejected(monkeypatch, width, override):
    _, calls = fake_library(monkeypatch, width, **override)
    translator = module._Liblouis('liblouis.dll', 'uk.utb')
    with pytest.raises(ValueError, match='complete input line 17'):
        translator.line('abc', 17)
    assert calls[-1][0] == 'translate'


@pytest.mark.parametrize('width', [2, 4])
@pytest.mark.parametrize('cell', [0, 0x41, 0x27ff, 0x2900])
def test_non_braille_output_rejected(monkeypatch, width, cell):
    fake_library(monkeypatch, width, output=(0x2801, cell))
    translator = module._Liblouis('liblouis.dll', 'uk.utb')
    with pytest.raises(ValueError, match='invalid Braille cell on line 9'):
        translator.line('abc', 9)


@pytest.mark.parametrize('width', [0, 1, 8])
def test_unsupported_native_unicode_width_rejected(monkeypatch, width):
    _, calls = fake_library(monkeypatch, width)
    with pytest.raises(ValueError, match='unsupported Unicode width'):
        module._Liblouis('liblouis.dll', 'uk.utb')
    assert calls == [('load', 'liblouis.dll', 0x0900)]


@pytest.mark.parametrize('width', [2, 4])
def test_empty_and_overlong_lines_do_not_call_native_translate(monkeypatch, width):
    _, calls = fake_library(monkeypatch, width)
    translator = module._Liblouis('liblouis.dll', 'uk.utb')
    monkeypatch.setattr(module, 'MAX_LINE_CHARACTERS', 3)
    assert translator.line('', 1) == ''
    with pytest.raises(ValueError, match='line 2 exceeds'):
        translator.line('abcd', 2)
    assert calls == [('load', 'liblouis.dll', 0x0900)]
    assert translator.line('abc', 3) == '⠁⠀⣿'


@pytest.mark.parametrize('width', [2, 4])
def test_native_failure_frees_cache_and_releases_lock(monkeypatch, width):
    _, calls = fake_library(monkeypatch, width, result=0)
    monkeypatch.setattr(module, '_installed_runtime', lambda: (Path('liblouis.dll'), Path('tables')))
    monkeypatch.setattr(module, 'regular_file', lambda path: None)
    with pytest.raises(ValueError, match='complete input line 2'):
        module.translate_text('\nabc', 'uk.utb')
    assert [call[0] for call in calls] == ['load', 'translate', 'free']
    assert not module._TRANSLATOR.locked()
