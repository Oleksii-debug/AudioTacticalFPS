"""The Windows metadata fallback must retain its primary validation failure."""
import errno
import os
import stat
from types import SimpleNamespace

import pytest

from carr_library.operations import _state


@pytest.mark.parametrize('fault', ['stat', 'cancel', 'type', 'reparse', 'close', 'none'])
def test_resource_metadata_descriptor_closes_once(tmp_path, monkeypatch, fault):
    path = tmp_path / 'resource.json'
    path.write_bytes(b'{"synthetic": true}')
    descriptor = os.open(path, os.O_RDONLY)
    actual = os.fstat(descriptor)
    primary = (KeyboardInterrupt('stop metadata validation') if fault == 'cancel'
               else OSError(errno.EIO, 'metadata query failed'))
    secondary = OSError(errno.ENOSPC, 'injected close error after descriptor release')
    closed = []

    def fstat(fd):
        assert fd == descriptor
        if fault in ('stat', 'cancel'):
            raise primary
        if fault in ('type', 'reparse'):
            return SimpleNamespace(st_mode=stat.S_IFDIR if fault == 'type' else stat.S_IFREG,
                                   st_file_attributes=0x400 if fault == 'reparse' else 0)
        return actual

    def close(fd):
        assert fd == descriptor
        closed.append(fd)
        os.close(fd)
        if fault != 'none':
            raise secondary

    # Exercise the actual production Windows zero-identity fallback on both
    # runners, without changing global sys.platform or replacing real I/O.
    monkeypatch.setattr(_state, 'sys', SimpleNamespace(platform='win32'))
    monkeypatch.setattr(_state, 'os', SimpleNamespace(fstat=fstat, close=close))
    monkeypatch.setattr(_state.jobs, 'regular_file', lambda _: SimpleNamespace(
        st_dev=0, st_ino=0, st_nlink=0))
    monkeypatch.setattr(_state.jobs, '_windows_descriptor', lambda p, access: descriptor)
    try:
        if fault == 'none':
            assert _state.regular(path) == actual
        elif fault in ('type', 'reparse'):
            with pytest.raises(ValueError, match='without reparse points') as caught:
                _state.regular(path)
            assert any('close also failed' in note for note in caught.value.__notes__)
        else:
            expected = secondary if fault == 'close' else primary
            with pytest.raises(type(expected)) as caught:
                _state.regular(path)
            assert caught.value is expected
            if fault != 'close':
                assert any('close also failed' in note for note in expected.__notes__)
        assert closed == [descriptor]
        with pytest.raises(OSError) as invalid:
            os.fstat(descriptor)
        assert invalid.value.errno == errno.EBADF
        assert path.read_bytes() == b'{"synthetic": true}'
    finally:
        if not closed:
            os.close(descriptor)
