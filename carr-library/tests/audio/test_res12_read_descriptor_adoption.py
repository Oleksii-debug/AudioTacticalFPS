"""Reader descriptor transfer must preserve the initial failure and close once."""
import errno
import os
import stat
from types import SimpleNamespace

import pytest

from carr_library.audio import jobs


class _OSProxy:
    def __init__(self, **overrides):
        self.__dict__.update(overrides)

    def __getattr__(self, name):
        return getattr(os, name)


def _assert_closed(path, descriptors, closed):
    assert len(descriptors) == 1
    assert closed == descriptors
    with pytest.raises(OSError) as exc:
        os.fstat(descriptors[0])
    assert exc.value.errno == errno.EBADF
    assert path.read_bytes() == b'fixture'


@pytest.mark.skipif(os.name == 'nt', reason='POSIX descriptor open path')
@pytest.mark.parametrize('fault', ['stat', 'type', 'fdopen', 'cancel', 'none'])
def test_posix_descriptor_transfer(tmp_path, monkeypatch, fault):
    path = tmp_path / 'fixture.bin'
    path.write_bytes(b'fixture')
    primary = KeyboardInterrupt('cancel transfer') if fault == 'cancel' else OSError(errno.EIO, 'primary reader failure')
    secondary = OSError(errno.ENOSPC, 'secondary close failure')
    descriptors, closed = [], []

    def open_file(p, flags):
        fd = os.open(p, flags)
        descriptors.append(fd)
        return fd

    def checked(fd):
        if fault == 'stat':
            raise primary
        if fault == 'type':
            return SimpleNamespace(st_mode=stat.S_IFDIR)
        return os.fstat(fd)

    def adopt(fd, mode):
        if fault in ('fdopen', 'cancel'):
            raise primary
        return os.fdopen(fd, mode)

    def close(fd):
        closed.append(fd)
        os.close(fd)
        raise secondary

    monkeypatch.setattr(jobs, 'os', _OSProxy(open=open_file, fstat=checked, fdopen=adopt, close=close))
    try:
        if fault == 'none':
            with jobs._open_posix_regular(path) as stream:
                assert stream.read() == b'fixture'
            assert not closed
        elif fault == 'type':
            with pytest.raises(ValueError, match='regular local audio') as exc:
                jobs._open_posix_regular(path)
            assert any('close also failed' in note for note in exc.value.__notes__)
            _assert_closed(path, descriptors, closed)
        else:
            with pytest.raises(type(primary)) as exc:
                jobs._open_posix_regular(path)
            assert exc.value is primary
            assert any('close also failed' in note for note in primary.__notes__)
            _assert_closed(path, descriptors, closed)
    finally:
        if fault != 'none' and descriptors and not closed:
            os.close(descriptors[0])


@pytest.mark.parametrize('entry', ['_open_json_file', '_open_payload_file'])
@pytest.mark.parametrize('fault', ['fdopen', 'cancel', 'none'])
def test_windows_reader_descriptor_transfer(tmp_path, monkeypatch, entry, fault):
    path = tmp_path / 'fixture.bin'
    path.write_bytes(b'fixture')
    primary = KeyboardInterrupt('cancel transfer') if fault == 'cancel' else OSError(errno.EIO, 'primary reader failure')
    secondary = OSError(errno.ENOSPC, 'secondary close failure')
    descriptors, closed = [], []

    def native_open(p, access, **kwargs):
        assert access == 0x80000000
        assert kwargs.get('share', 0x7) == (0x1 if entry == '_open_payload_file' else 0x7)
        fd = os.open(p, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
        descriptors.append(fd)
        return fd

    def adopt(fd, mode):
        if fault != 'none':
            raise primary
        return os.fdopen(fd, mode)

    def close(fd):
        closed.append(fd)
        os.close(fd)
        raise secondary

    # Exercise the actual production Windows dispatch branch on either host;
    # the native acquisition itself is simulated with a real local descriptor.
    monkeypatch.setattr(jobs, '_windows_descriptor', native_open)
    monkeypatch.setattr(jobs, 'os', _OSProxy(name='nt', fdopen=adopt, close=close))
    try:
        if fault == 'none':
            with getattr(jobs, entry)(path) as stream:
                assert stream.read() == b'fixture'
            assert not closed
        else:
            with pytest.raises(type(primary)) as exc:
                getattr(jobs, entry)(path)
            assert exc.value is primary
            assert any('close also failed' in note for note in primary.__notes__)
            _assert_closed(path, descriptors, closed)
    finally:
        if fault != 'none' and descriptors and not closed:
            os.close(descriptors[0])


@pytest.mark.skipif(os.name != 'nt', reason='Requires the actual Windows CreateFileW and CRT descriptor')
@pytest.mark.parametrize('fault', ['setup', 'cancel', 'none'])
def test_actual_windows_native_descriptor_setup(tmp_path, monkeypatch, fault):
    path = tmp_path / 'fixture.bin'
    path.write_bytes(b'fixture')
    primary = KeyboardInterrupt('cancel setup') if fault == 'cancel' else OSError(errno.EIO, 'primary setup failure')
    secondary = OSError(errno.ENOSPC, 'secondary close failure')
    descriptors, closed = [], []

    def setup(fd, inheritable):
        descriptors.append(fd)
        assert inheritable is False
        if fault != 'none':
            raise primary
        os.set_inheritable(fd, inheritable)

    def close(fd):
        closed.append(fd)
        os.close(fd)
        raise secondary

    monkeypatch.setattr(jobs, 'os', _OSProxy(set_inheritable=setup, close=close))
    try:
        if fault == 'none':
            fd = jobs._windows_descriptor(path, 0x80000000)
            try:
                assert not os.get_inheritable(fd)
                assert os.read(fd, 7) == b'fixture'
            finally:
                os.close(fd)
            assert not closed
        else:
            with pytest.raises(type(primary)) as exc:
                jobs._windows_descriptor(path, 0x80000000)
            assert exc.value is primary
            assert any('close also failed' in note for note in primary.__notes__)
            _assert_closed(path, descriptors, closed)
    finally:
        if fault != 'none' and descriptors and not closed:
            os.close(descriptors[0])
