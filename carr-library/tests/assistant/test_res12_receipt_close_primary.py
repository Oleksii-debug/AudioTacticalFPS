"""Close errors must not overwrite cancellation or rejected backup input."""
import errno
import os

import pytest

from carr_library.assistant import backup_receipt as receipt


@pytest.mark.parametrize('primary', ['cancel', 'admission', 'wrapper', 'none'])
@pytest.mark.parametrize('cleanup', ['descriptor', 'stream', 'both'])
def test_close_preserves_primary(tmp_path, monkeypatch, primary, cleanup):
    path = tmp_path / 'receipt.bin'
    path.write_bytes(b'validated bytes')
    stamp = receipt._stamp(path.stat())
    real_open, real_close, real_wrap = os.open, os.close, os.fdopen
    handles, closed, streams = [], [], []

    def opened(target, flags, *args, **kwargs):
        fd = real_open(target, flags, *args, **kwargs)
        if target == path:
            handles.append(fd)
        return fd

    def close(fd):
        if fd not in handles:
            return real_close(fd)
        closed.append(fd)
        real_close(fd)
        if cleanup in ('descriptor', 'both'):
            raise OSError(errno.EIO, 'synthetic descriptor close failure')

    class Stream:
        def __init__(self, stream):
            self.stream = stream

        def close(self):
            streams.append(True)
            self.stream.close()
            if cleanup in ('stream', 'both'):
                raise OSError(errno.EIO, 'synthetic stream close failure')

    def wrap(fd, *args, **kwargs):
        if fd not in handles:
            return real_wrap(fd, *args, **kwargs)
        if primary == 'wrapper':
            raise OSError(errno.ENOMEM, 'synthetic wrapper failure')
        return Stream(real_wrap(fd, *args, **kwargs))

    monkeypatch.setattr(receipt.os, 'open', opened)
    monkeypatch.setattr(receipt.os, 'close', close)
    monkeypatch.setattr(receipt.os, 'fdopen', wrap)
    if primary == 'admission':
        stamp = (*stamp[:-1], stamp[-1] + 1)

    error_type = {'cancel': InterruptedError, 'admission': ValueError,
                  'wrapper': OSError, 'none': OSError}[primary]
    if primary in ('admission', 'wrapper') and cleanup == 'stream':
        # No stream is admitted; the primary failure remains sufficient.
        pass
    with pytest.raises(error_type) as caught:
        with receipt._open_pinned(path, stamp):
            if primary == 'cancel':
                raise InterruptedError('synthetic Stop')
            if primary in ('admission', 'wrapper'):
                pytest.fail('A rejected descriptor was admitted')
    if primary == 'cancel':
        assert str(caught.value) == 'synthetic Stop'
    elif primary == 'admission':
        assert 'changed during verification' in str(caught.value)
    elif primary == 'wrapper':
        assert caught.value.errno == errno.ENOMEM
    else:
        assert caught.value.errno == errno.EIO

    notes = getattr(caught.value, '__notes__', [])
    admitted = primary in ('cancel', 'none')
    if primary != 'none':
        assert any('descriptor close also failed' in n for n in notes) == (
            cleanup in ('descriptor', 'both'))
        assert any('stream close also failed' in n for n in notes) == (
            admitted and cleanup in ('stream', 'both'))
    elif cleanup == 'both':
        assert 'stream close failure' in str(caught.value)
        assert any('descriptor close also failed' in n for n in notes)
    assert len(handles) == 1 and closed == handles
    assert len(streams) == int(admitted)
    with pytest.raises(OSError) as missing:
        os.fstat(handles[0])
    assert missing.value.errno == errno.EBADF
    assert path.read_bytes() == b'validated bytes'
