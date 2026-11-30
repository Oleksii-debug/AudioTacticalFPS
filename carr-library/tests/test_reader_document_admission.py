"""Reader document admission: real local files and deterministic replacement boundaries."""
from contextlib import contextmanager
import os
from pathlib import Path

import pytest
from carr_library.reader.narration_text import read_document


@pytest.mark.parametrize('budget', [True, 0, -1, 1.0, '10'])
def test_invalid_budget(tmp_path, budget):
    with pytest.raises(ValueError):
        read_document(tmp_path / 'not-opened', byte_budget=budget)


@pytest.mark.parametrize('payload', [b'', 'Україна\r\nEnglish\nза́мок'.encode('utf-8'), b'a' * 4096])
@pytest.mark.parametrize('budget', [4096, 10**100])
def test_small_file_with_large_budget(tmp_path, payload, budget):
    path = tmp_path / 'Книга.txt'
    path.write_bytes(payload)
    assert read_document(path, byte_budget=budget) == payload


def test_oversize(tmp_path):
    path = tmp_path / 'Книга.txt'
    path.write_bytes(b'12345')
    with pytest.raises(ValueError):
        read_document(path, byte_budget=4)


def test_hardlink_rejected(tmp_path):
    path = tmp_path / 'Книга.txt'
    path.write_bytes(b'original')
    try:
        os.link(path, tmp_path / 'alias')
    except OSError:
        pytest.skip('Hardlinks unavailable on this filesystem')
    with pytest.raises(ValueError):
        read_document(path)


@pytest.mark.parametrize('operation', ['replace', 'truncate', 'grow', 'rewrite'])
@pytest.mark.parametrize('boundary', ['before_open', 'during_read'])
def test_changed_document_rejected(tmp_path, monkeypatch, operation, boundary):
    path = tmp_path / 'Книга.txt'
    path.write_bytes(b'original')
    replacement = tmp_path / 'replacement.txt'
    replacement.write_bytes(b'changed!')
    original_open = Path.open

    def mutate():
        if operation == 'replace':
            os.replace(replacement, path)
        elif operation == 'truncate':
            path.write_bytes(b'short')
        elif operation == 'grow':
            path.write_bytes(b'longer than original')
        else:
            info = path.stat()
            path.write_bytes(b'changed!')
            os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))

    class Reader:
        def __init__(self, stream):
            self.stream = stream

        def fileno(self):
            return self.stream.fileno()

        def read(self, size):
            data = self.stream.read(size)
            if boundary == 'during_read':
                mutate()
            return data

    @contextmanager
    def changed_open(self, *args, **kwargs):
        if self == path and args == ('rb',):
            if boundary == 'before_open':
                mutate()
            with original_open(self, *args, **kwargs) as stream:
                yield Reader(stream)
        else:
            with original_open(self, *args, **kwargs) as stream:
                yield stream

    monkeypatch.setattr(Path, 'open', changed_open)
    with pytest.raises((ValueError, OSError)):
        read_document(path, byte_budget=64)
