"""Reader document admission: real local files and deterministic replacement boundaries."""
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
    original_open, original_fdopen = os.open, os.fdopen
    descriptors, streams, mutations = [], [], []

    def mutate():
        mutations.append(operation)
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

        def __enter__(self):
            self.stream.__enter__()
            return self

        def __exit__(self, *exc):
            return self.stream.__exit__(*exc)

        def fileno(self):
            return self.stream.fileno()

        def read(self, size):
            data = self.stream.read(size)
            if boundary == 'during_read':
                mutate()
            return data

    def changed_open(selected, flags, *args, **kwargs):
        if Path(selected) == path:
            if boundary == 'before_open':
                mutate()
            descriptor = original_open(selected, flags, *args, **kwargs)
            descriptors.append(descriptor)
            return descriptor
        return original_open(selected, flags, *args, **kwargs)

    def changed_fdopen(descriptor, *args, **kwargs):
        stream = original_fdopen(descriptor, *args, **kwargs)
        if descriptor in descriptors:
            streams.append(stream)
            return Reader(stream)
        return stream

    monkeypatch.setattr(os, 'open', changed_open)
    monkeypatch.setattr(os, 'fdopen', changed_fdopen)
    with pytest.raises((ValueError, OSError)):
        read_document(path, byte_budget=64)
    assert mutations == [operation]
    assert len(streams) == 1 and streams[0].closed
