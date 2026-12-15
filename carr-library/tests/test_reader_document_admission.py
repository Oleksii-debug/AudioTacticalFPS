"""Reader document admission: real local files and deterministic replacement boundaries."""
import errno
import os
from pathlib import Path

import pytest
from carr_library.reader import narration_text as reader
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
    original_open, original_fdopen = reader.open_snapshot_descriptor, os.fdopen
    admitted = set()
    streams = []
    attempted = []
    denied = []

    def mutate():
        attempted.append(operation)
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

    def mutate_during_read():
        try:
            mutate()
        except OSError as exc:
            # Windows may deny writes/replacement while an admitted handle is open.
            if os.name != 'nt' or not (
                    getattr(exc, 'winerror', None) in (5, 32, 33)
                    or (getattr(exc, 'winerror', None) is None
                        and exc.errno in (errno.EACCES, errno.EPERM))):
                raise
            denied.append((getattr(exc, 'winerror', None), exc.errno))

    class Reader:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            self.stream.__enter__()
            return self

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

        def fileno(self):
            return self.stream.fileno()

        def read(self, size):
            data = self.stream.read(size)
            mutate_during_read()
            return data

    def changed_open(name, flags, *args, **kwargs):
        selected = name == path
        if selected and boundary == 'before_open':
            mutate_during_read()
        descriptor = original_open(name, flags, *args, **kwargs)
        if selected:
            admitted.add(descriptor)
        return descriptor

    def changed_fdopen(descriptor, *args, **kwargs):
        stream = original_fdopen(descriptor, *args, **kwargs)
        if descriptor in admitted:
            admitted.remove(descriptor)
            streams.append(stream)
            if boundary == 'during_read':
                return Reader(stream)
        return stream

    monkeypatch.setattr(reader, 'open_snapshot_descriptor', changed_open)
    monkeypatch.setattr(os, 'fdopen', changed_fdopen)
    try:
        actual = read_document(path, byte_budget=64)
    except (ValueError, OSError):
        actual = None
    assert attempted == [operation], 'The intended mutation boundary was not reached.'
    assert len(streams) == 1 and streams[0].closed
    if os.name == 'nt':
        assert denied, 'Windows snapshot handle permitted a concurrent write or replacement.'
    if denied:
        assert path.read_bytes() == b'original'
        assert actual == b'original'
    else:
        assert actual is None, 'A changed source was admitted.'
        assert path.read_bytes() != b'original', 'The fixture did not change the source.'


def test_existing_writer_admission_and_release(tmp_path):
    path = tmp_path / 'book.txt'
    path.write_bytes(b'original')
    with path.open('r+b') as writer:
        if os.name == 'nt':
            with pytest.raises(ValueError, match='could not be opened safely'):
                read_document(path)
        else:
            assert read_document(path) == b'original'
        assert not writer.closed
    assert read_document(path) == b'original'


def test_snapshot_descriptor_releases_after_read(tmp_path):
    path = tmp_path / 'book.txt'
    path.write_bytes(b'original')
    assert read_document(path) == b'original'
    path.write_bytes(b'changed!')
    assert read_document(path) == b'changed!'
    path.unlink()
    assert not path.exists()


def test_two_readers_do_not_require_exclusive_read_access(tmp_path):
    path = tmp_path / 'book.txt'
    path.write_bytes(b'original')
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0)
    descriptor = reader.open_snapshot_descriptor(path, flags)
    try:
        assert read_document(path) == b'original'
        assert os.read(descriptor, 8) == b'original'
    finally:
        os.close(descriptor)

def test_selection_guard_releases_after_rejected_document(tmp_path):
    path = tmp_path / 'book.txt'
    path.write_bytes(b'original')
    # The guard is already acquired when this second path stat is evaluated.
    from carr_library import native_file_metadata as native
    with pytest.raises(RuntimeError, match='synthetic admission failure'):
        with native.snapshot_selection(path):
            raise RuntimeError('synthetic admission failure')
    path.write_bytes(b'changed!')
    assert read_document(path) == b'changed!'
    path.unlink()


@pytest.mark.parametrize('boundary', ['transfer', 'read'])
@pytest.mark.parametrize('secondary', [False, True, KeyboardInterrupt, SystemExit, GeneratorExit])
def test_document_retains_primary_failure_through_owned_cleanup(tmp_path, monkeypatch, boundary, secondary):
    path = tmp_path / 'Книга.txt'
    payload = 'Україна\r\nEnglish\nза́мок'.encode('utf-8')
    path.write_bytes(payload)
    primary = InterruptedError('primary document interruption')
    close_fault = (OSError('secondary document cleanup') if type(secondary) is bool
                   else secondary('secondary document cleanup'))
    original_open, original_fdopen, original_close = reader.open_snapshot_descriptor, os.fdopen, os.close
    descriptors, streams, settlements = [], [], []

    def selected_open(name, flags):
        fd = original_open(name, flags)
        descriptors.append(fd)
        return fd

    def selected_close(fd):
        original_close(fd)
        if boundary == 'transfer' and fd in descriptors:
            settlements.append(fd)
            if secondary:
                raise close_fault

    class FaultingReader:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.stream.close()
            settlements.append(self.stream)
            if secondary:
                raise close_fault

        def fileno(self):
            return self.stream.fileno()

        def read(self, size):
            raise primary

    def selected_fdopen(fd, *args, **kwargs):
        if fd not in descriptors:
            return original_fdopen(fd, *args, **kwargs)
        if boundary == 'transfer':
            raise primary
        stream = original_fdopen(fd, *args, **kwargs)
        streams.append(stream)
        return FaultingReader(stream)

    with monkeypatch.context() as faults:
        faults.setattr(reader, 'open_snapshot_descriptor', selected_open)
        faults.setattr(os, 'fdopen', selected_fdopen)
        faults.setattr(os, 'close', selected_close)
        with pytest.raises(InterruptedError if type(secondary) is bool else secondary) as caught:
            read_document(path)
    assert caught.value is (primary if type(secondary) is bool else close_fault)
    assert len(descriptors) == len(settlements) == 1
    if boundary == 'read':
        assert len(streams) == 1 and streams[0].closed
    else:
        with pytest.raises(OSError):
            os.fstat(descriptors[0])
    if secondary is True:
        assert len(primary.__notes__) == 1 and 'cleanup failure' in primary.__notes__[0]
    assert path.read_bytes() == payload
    assert read_document(path) == payload


def test_document_standalone_close_failure_is_not_success(tmp_path, monkeypatch):
    path = tmp_path / 'Книга.txt'
    payload = b'unchanged source'
    path.write_bytes(payload)
    failure = OSError('standalone document close failure')
    original_fdopen = os.fdopen
    streams = []

    class Reader:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.stream.close()
            raise failure

        def fileno(self):
            return self.stream.fileno()

        def read(self, size):
            return self.stream.read(size)

    def wrap(fd, *args, **kwargs):
        stream = original_fdopen(fd, *args, **kwargs)
        streams.append(stream)
        return Reader(stream)

    with monkeypatch.context() as faults:
        faults.setattr(os, 'fdopen', wrap)
        with pytest.raises(OSError) as caught:
            read_document(path)
    assert caught.value is failure
    assert len(streams) == 1 and streams[0].closed
    assert read_document(path) == path.read_bytes() == payload
