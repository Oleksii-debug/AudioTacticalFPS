"""Actual Windows short-parent spelling through the production JSON writer.

This module is selected only by the native Windows gate. No path, filesystem,
publication, or Win32 function is replaced by a test double.
"""
import ctypes
import json
import os
from pathlib import Path
import sys
import tempfile

import pytest

from carr_library.audio import jobs


@pytest.fixture
def short_parent():
    assert sys.platform == 'win32', 'This gate requires actual Windows paths.'
    native = ctypes.WinDLL('kernel32', use_last_error=True).GetShortPathNameW
    native.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
    native.restype = ctypes.c_uint
    # The existing Windows user-profile volume retains real 8.3 aliases;
    # unrelated runner work volumes can legitimately have them disabled.
    temporary_root = jobs.checked_directory(Path(os.environ['LOCALAPPDATA']) / 'Temp', create=True)
    with tempfile.TemporaryDirectory(prefix='Resonance JSON path ', dir=temporary_root) as temporary:
        canonical = Path(temporary).resolve(strict=True)
        buffer = ctypes.create_unicode_buffer(32768)
        size = native(str(canonical), buffer, len(buffer))
        assert 0 < size < len(buffer), 'GetShortPathNameW must return one complete native path.'
        requested = Path(buffer.value)
        assert requested != canonical, 'The fixture must exercise an actual distinct 8.3 spelling.'
        assert os.path.samefile(requested, canonical)
        assert jobs.checked_directory(requested) == canonical
        print(json.dumps({'requested_parent': str(requested),
                          'canonical_parent': str(canonical),
                          'same_native_directory': True}, ensure_ascii=False))
        yield requested, canonical
        assert not list(canonical.glob('.checkpoint-*')), 'An owned JSON stage was left behind.'


@pytest.mark.parametrize('case', ['new', 'replace', 'create-only', 'create-only-existing'])
def test_real_short_parent_retains_publication_contract(short_parent, case):
    requested, canonical = short_parent
    target = requested / 'checkpoint.json'
    actual = canonical / target.name
    previous = jobs._json_bytes({'previous': 'Збережений стан'})
    value = {'title': 'Резонанс — звичайне збереження', 'revision': 2}
    if case in ('replace', 'create-only-existing'):
        actual.write_bytes(previous)
    if case == 'create-only-existing':
        with pytest.raises(FileExistsError):
            jobs.atomic_json(target, value, create_only=True)
        assert target.read_bytes() == actual.read_bytes() == previous
    else:
        jobs.atomic_json(target, value, create_only=case == 'create-only')
        assert target.read_bytes() == actual.read_bytes() == jobs._json_bytes(value)
        assert jobs.read_json(target) == value
    assert os.path.samefile(target, actual)
