"""Real filesystem checks; local fetcher uses the TUF transport interface only."""
import errno
import os
from pathlib import Path

import pytest
from carr_library.security import _files as files, updates


def fetch(path, maximum=300000, cancelled=lambda: False):
    return updates._local_fetcher(path.parent.parent, cancelled,
                                  max_target_bytes=maximum)._fetch('file:///targets/blob.zip')


@pytest.fixture
def target(tmp_path):
    p = tmp_path / 'targets' / 'blob.zip'
    p.parent.mkdir()
    return p


@pytest.mark.parametrize('size', [0, 1, 65535, 65536, 65537, 131072, 131073])
def test_exact_stream_and_read(target, size):
    payload = (bytes(range(256)) * (size // 256 + 1))[:size]
    target.write_bytes(payload)
    assert files.read_bytes(target, size) == payload
    assert b''.join(fetch(target, maximum=size)) == payload


@pytest.mark.parametrize('size', [1, 65536, 65537])
def test_admission_budget(target, size):
    target.write_bytes(b'a' * size)
    with pytest.raises(files.TrustError):
        files.read_bytes(target, size - 1)
    with pytest.raises(files.TrustError):
        list(fetch(target, maximum=size - 1))


@pytest.mark.parametrize('reader', ['trusted', 'fetch'])
@pytest.mark.parametrize('mutation', ['rewrite', 'replace'])
@pytest.mark.skipif(os.name != 'posix', reason='POSIX change-time mutation fixture')
def test_same_mtime_replacement_during_open(target, monkeypatch, reader, mutation):
    target.write_bytes(b'a' * 65537)
    before = target.stat()
    original_open = os.open
    def opening(path, flags, *args, **kwargs):
        if Path(path) == target:
            if mutation == 'replace':
                replacement = target.with_suffix('.new')
                replacement.write_bytes(b'b' * before.st_size)
                os.utime(replacement, ns=(before.st_atime_ns, before.st_mtime_ns))
                replacement.replace(target)
            else:
                target.write_bytes(b'b' * before.st_size)
                os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))
        return original_open(path, flags, *args, **kwargs)
    monkeypatch.setattr(os, 'open', opening)
    with pytest.raises(files.TrustError):
        files.read_bytes(target, 100000) if reader == 'trusted' else list(fetch(target))


@pytest.mark.parametrize('change', ['grow', 'truncate', 'replace', 'rewrite-restored-mtime'])
@pytest.mark.skipif(os.name != 'posix', reason='POSIX mutation fixture')
def test_no_further_blocks_after_mutation(target, change):
    target.write_bytes(b'a' * 131073)
    stream = fetch(target)
    try:
        assert next(stream) == b'a' * 65536
        before = target.stat()
        if change == 'grow':
            with target.open('ab') as out:
                out.write(b'b' * 65536)
        elif change == 'truncate':
            target.write_bytes(b'x')
        elif change == 'replace':
            replacement = target.with_suffix('.new')
            replacement.write_bytes(b'b' * before.st_size)
            replacement.replace(target)
        else:
            with target.open('r+b') as out:
                out.seek(65536)
                out.write(b'b' * 65536)
            os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))
        with pytest.raises(files.TrustError):
            next(stream)
    finally:
        stream.close()


@pytest.mark.parametrize('reader', ['trusted', 'fetch'])
@pytest.mark.skipif(os.name != 'posix', reason='POSIX FIFO test')
def test_fifo_substitution_has_nonblocking_open(target, monkeypatch, reader):
    target.write_bytes(b'old')
    original_open = os.open
    def opening(path, flags, *args, **kwargs):
        if Path(path) == target:
            target.unlink()
            os.mkfifo(target)
            # Fail instead of hanging the baseline indefinitely.
            assert flags & os.O_NONBLOCK, 'untrusted FIFO would block opening'
        return original_open(path, flags, *args, **kwargs)
    monkeypatch.setattr(os, 'open', opening)
    with pytest.raises(files.TrustError):
        files.read_bytes(target) if reader == 'trusted' else list(fetch(target))


@pytest.mark.parametrize('reader', ['trusted', 'fetch'])
def test_fdopen_failure_closes_descriptor(target, monkeypatch, reader):
    target.write_bytes(b'old')
    descriptors = []
    def fail(fd, *args, **kwargs):
        descriptors.append(fd)
        raise OSError(errno.EMFILE, 'synthetic stream creation failure')
    monkeypatch.setattr(os, 'fdopen', fail)
    try:
        with pytest.raises(OSError, match='synthetic stream'):
            files.read_bytes(target) if reader == 'trusted' else list(fetch(target))
        assert len(descriptors) == 1
        with pytest.raises(OSError) as exc:
            os.fstat(descriptors[0])
        assert exc.value.errno == errno.EBADF
    finally:
        for fd in descriptors:
            try:
                os.close(fd)
            except OSError:
                pass


@pytest.mark.parametrize('size', [0, 1, 65536, 65537])
def test_stop_and_retry_preserves_repository(target, size):
    payload = b'a' * size
    target.write_bytes(payload)
    state = {'stop': False}
    stream = fetch(target, cancelled=lambda: state['stop'])
    if size:
        assert next(stream) == payload[:65536]
    state['stop'] = True
    with pytest.raises(updates.UpdateCancelled):
        next(stream)
    assert target.read_bytes() == payload
    assert b''.join(fetch(target)) == payload


@pytest.mark.parametrize('existing', [False, True])
def test_failed_atomic_stream_creation_keeps_prior_state(tmp_path, monkeypatch, existing):
    destination = tmp_path / 'state.json'
    if existing:
        destination.write_bytes(b'old')
    original_fdopen = os.fdopen
    descriptors = []
    def fail(fd, mode, *args, **kwargs):
        if mode == 'wb':
            descriptors.append(fd)
            raise OSError(errno.EMFILE, 'synthetic write-stream failure')
        return original_fdopen(fd, mode, *args, **kwargs)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(os, 'fdopen', fail)
            with pytest.raises(OSError, match='synthetic write-stream'):
                files.atomic_write(destination, b'new')
        assert len(descriptors) == 1
        with pytest.raises(OSError) as exc:
            os.fstat(descriptors[0])
        assert exc.value.errno == errno.EBADF
        assert not list(tmp_path.glob('.trust-*'))
        assert destination.exists() == existing
        if existing:
            assert destination.read_bytes() == b'old'
        files.atomic_write(destination, b'retry')
        assert destination.read_bytes() == b'retry'
    finally:
        for fd in descriptors:
            try:
                os.close(fd)
            except OSError:
                pass
