"""Bibliography and custom CSL paths retain the selected regular-file identity."""
import errno
import os
from pathlib import Path

import pytest

from carr_library.research import bibliography_file as files


@pytest.mark.parametrize('label', ['bibliography', 'CSL style'])
@pytest.mark.parametrize('raw', [
    'source.ris/', 'source.ris/.', 'source.ris\\', 'source.ris\\.',
    'source.ris.', 'source.ris ', 'folder./source.ris', 'folder /source.ris',
    'folder/.. /source.ris', r'C:\folder.\source.ris',
])
def test_ambiguous_path_rejected_before_io(raw, label, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('ambiguous path inspected')
    monkeypatch.setattr(Path, 'lstat', forbidden)
    with pytest.raises(ValueError):
        files.read_local_metadata_file(raw, max_bytes=1024, label=label,
                                       size_message='too large')


@pytest.mark.parametrize('name', ['Джерела.ris', 'Výskum.csl', 'a.b.c', 'folder name'])
def test_exact_regular_file(tmp_path, name):
    path = tmp_path / name
    data = 'Українська\r\nEnglish'.encode()
    path.write_bytes(data)
    assert files.read_bibliography_file(path) == data
    assert path.read_bytes() == data


def test_explicit_parent_component_still_works(tmp_path):
    folder = tmp_path / 'folder'
    folder.mkdir()
    path = tmp_path / 'source.ris'
    path.write_bytes(b'original')
    assert files.read_bibliography_file(folder / '..' / path.name) == b'original'


@pytest.mark.parametrize('error_type', [OSError, MemoryError, KeyboardInterrupt])
def test_wrapper_failure_releases_descriptor(tmp_path, monkeypatch, error_type):
    path = tmp_path / 'source.ris'
    path.write_bytes(b'original')
    opened = []
    error = error_type('wrapper construction failed')

    def fail(descriptor, *args, **kwargs):
        opened.append(descriptor)
        raise error

    monkeypatch.setattr(files.os, 'fdopen', fail)
    try:
        with pytest.raises(error_type) as caught:
            files.read_bibliography_file(path)
        assert caught.value is error
        assert len(opened) == 1
        with pytest.raises(OSError) as closed:
            os.fstat(opened[0])
        assert closed.value.errno == errno.EBADF
        assert path.read_bytes() == b'original'
    finally:
        # Avoid leaking baseline descriptors when this regression fails.
        for descriptor in opened:
            try:
                os.close(descriptor)
            except OSError as exc:
                if exc.errno != errno.EBADF:
                    raise
