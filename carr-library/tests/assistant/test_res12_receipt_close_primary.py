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

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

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


@pytest.mark.parametrize('phase,primary', [
    (phase, primary) for phase in (1, 2, 3)
    for primary in ('cancel', 'timeout', 'reject', 'none')
] + [(1, 'callback'), (2, 'callback')])
def test_directory_scan_close_preserves_primary(tmp_path, monkeypatch, phase, primary):
    from hashlib import sha256
    root = tmp_path / 'backup'
    root.mkdir()
    payload = b'backup manifest'
    (root / 'manifest.json').write_bytes(payload)
    expected = sha256(payload).hexdigest()
    real_scan = os.scandir
    scans, closed = [], []
    primary_error = {
        'cancel': InterruptedError('synthetic scan Stop'),
        'timeout': TimeoutError('synthetic scan timeout'),
        'reject': ValueError('synthetic scan rejection'),
        'none': None,
        'callback': None,
    }[primary]

    class Scan:
        def __init__(self, stream, index):
            self.stream = stream
            self.index = index

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

        def __iter__(self):
            return self

        def __next__(self):
            if self.index == phase and primary_error is not None:
                raise primary_error
            return next(self.stream)

        def close(self):
            closed.append(self.index)
            self.stream.close()
            if self.index == phase:
                raise OSError(errno.EIO, 'synthetic directory close failure')

    def scan(path):
        stream = real_scan(path)
        if path != root:
            return stream
        scans.append(len(scans) + 1)
        return Scan(stream, scans[-1])

    def cancelled():
        return primary == 'callback' and phase in scans and phase not in closed

    with monkeypatch.context() as patch:
        patch.setattr(receipt.os, 'scandir', scan)
        error_type = (InterruptedError if primary == 'callback' else
                      type(primary_error) if primary_error is not None else
                      OSError if phase == 1 else ValueError)
        with pytest.raises(error_type) as caught:
            receipt.capture_backup_receipt(root, expected, max_bytes=1024, max_files=4,
                                           cancelled=cancelled)
    if primary_error is not None or primary == 'callback':
        if primary == 'callback':
            assert str(caught.value) == 'Backup verification was cancelled.'
        else:
            assert caught.value is primary_error
        assert any('directory scanner close also failed' in note
                   for note in getattr(caught.value, '__notes__', []))
    elif phase == 1:
        assert caught.value.errno == errno.EIO
    else:
        assert 'changed during verification' in str(caught.value)
    assert scans == closed == list(range(1, phase + 1))
    assert (root / 'manifest.json').read_bytes() == payload
    recovered = receipt.capture_backup_receipt(root, expected, max_bytes=1024, max_files=4)
    assert recovered.manifest_sha256 == expected
    assert recovered.files == 1
    assert receipt.verify_backup_receipt(root, recovered, max_bytes=1024, max_files=4) == recovered
