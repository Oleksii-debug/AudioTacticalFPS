"""Actual pinned portable NVDA Liblouis; installed discovery and physical display NOT_RUN."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import struct
import sys

import pytest

from carr_library.reader import braille_export

FIXTURES = [
    ('en-ueb-g1.ctb', 'hello world', '⠓⠑⠇⠇⠕⠀⠺⠕⠗⠇⠙'),
    ('en-ueb-g2.ctb', 'the and', '⠮⠀⠯'),
    ('uk.utb', 'Привіт світе!', '⠏⠗⠊⠺⠽⠞⠀⠎⠺⠽⠞⠑⠖'),
    ('sk-g1.ctb', 'Dobrý deň!', '⠠⠙⠕⠃⠗⠯⠀⠙⠑⠫⠖'),
]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope='module')
def runtime():
    assert sys.platform == 'win32' and struct.calcsize('P') == 8
    root = Path(os.environ['RES13_PORTABLE']).resolve(strict=True)
    binary = root / 'liblouis.dll'
    tables = root / 'louis' / 'tables'
    # Observe the actual machine identity, not a synthetic ABI stand-in.
    with binary.open('rb') as stream:
        assert stream.read(2) == b'MZ'
        stream.seek(0x3c)
        offset = struct.unpack('<I', stream.read(4))[0]
        stream.seek(offset)
        assert stream.read(4) == b'PE\x00\x00'
        machine = struct.unpack('<H', stream.read(2))[0]
    print('Liblouis PE machine:', hex(machine), 'Python pointer bytes:', struct.calcsize('P'))
    assert machine == 0x8664, 'Official portable Liblouis is not x64'
    library = ctypes.WinDLL(str(binary), winmode=0x0900)
    library.lou_version.argtypes = []
    library.lou_version.restype = ctypes.c_char_p
    version = library.lou_version().decode('ascii')
    library.lou_charSize.argtypes = []
    library.lou_charSize.restype = ctypes.c_int
    width = library.lou_charSize()
    inventory = {p.relative_to(tables).as_posix(): digest(p)
                 for p in sorted(tables.rglob('*')) if p.is_file()}
    assert inventory and all(table in inventory for table, _, _ in FIXTURES)
    result = dict(version=version, unicode_width=width, machine=hex(machine),
                  dll_sha256=digest(binary), tables=inventory,
                  installed_discovery='NOT_RUN', physical_display='NOT_RUN', nvda_speech='NOT_RUN')
    evidence = Path(os.environ['RES13_EVIDENCE'])
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / 'liblouis-runtime.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps({**result, 'tables': {table: inventory[table] for table, _, _ in FIXTURES}}, ensure_ascii=True))
    return binary, tables


@pytest.fixture(autouse=True)
def portable_discovery(monkeypatch, runtime):
    # Only the path resolver is replaced. The product translator, native DLL,
    # input validation, file reader, cancellation and publication are untouched.
    monkeypatch.setattr(braille_export, '_installed_runtime', lambda: runtime)


@pytest.mark.parametrize('table,text,expected', FIXTURES)
def test_real_portable_translation_and_publication(tmp_path, table, text, expected):
    original = tmp_path / 'джерело.txt'
    original.write_bytes((text + '\r\n\r\n' + text + '\n').encode('utf-8'))
    before = digest(original)
    private = tmp_path / 'private'
    private.mkdir()
    target = tmp_path / 'результат.txt'
    result = braille_export.export_reading_file(original, target, table=table, private_root=private)
    assert result.path == target and result.cleanup_warning is None
    assert target.read_bytes() == (expected + '\n\n' + expected + '\n').encode('utf-8')
    assert digest(original) == before
    assert braille_export.translate_text(text, table) == expected
    print(json.dumps(dict(table=table, reference_cells=[hex(ord(c)) for c in expected],
                          output_sha256=digest(target), source_sha256=before), ensure_ascii=True))


@pytest.mark.parametrize('table,text,expected', FIXTURES)
def test_real_portable_preserves_existing_destination(tmp_path, table, text, expected):
    original = tmp_path / 'source.txt'
    original.write_text(text, encoding='utf-8')
    before = digest(original)
    private = tmp_path / 'private'
    private.mkdir()
    target = tmp_path / 'existing.txt'
    target.write_bytes(b'untouched')
    with pytest.raises(FileExistsError):
        braille_export.export_reading_file(original, target, table=table, private_root=private)
    assert target.read_bytes() == b'untouched'
    assert digest(original) == before
