"""Verify same-size corruption cannot become an accepted exported copy."""
import errno
import hashlib
import os

import pytest
from carr_library.audio import jobs

BLOCK = 1024 * 1024


def payload(size):
    return (bytes(range(251)) * ((size + 250) // 251))[:size]


@pytest.mark.parametrize('size', [1, 257, BLOCK, BLOCK + 17, 2 * BLOCK + 19])
@pytest.mark.parametrize('position', ['first', 'middle', 'last'])
@pytest.mark.parametrize('phase', ['before-fsync', 'after-fsync'])
def test_same_size_corruption_is_never_published(tmp_path, monkeypatch, size, position, phase):
    source, target = tmp_path / 'original', tmp_path / 'output'
    data = payload(size)
    source.write_bytes(data)
    real_fsync = os.fsync
    changed = False
    offset = {'first': 0, 'middle': size // 2, 'last': size - 1}[position]

    def corrupt(fd):
        nonlocal changed
        if changed:
            return real_fsync(fd)
        changed = True
        if phase == 'after-fsync':
            real_fsync(fd)
        os.lseek(fd, offset, os.SEEK_SET)
        os.write(fd, bytes([data[offset] ^ 0xff]))
        if phase == 'before-fsync':
            real_fsync(fd)

    monkeypatch.setattr(os, 'fsync', corrupt)
    with pytest.raises(ValueError, match='Publication copy digest changed'):
        jobs.publish_new(source, target)
    assert changed
    assert source.read_bytes() == data
    assert not target.exists()
    assert not list(tmp_path.glob('.publish-*'))


@pytest.mark.parametrize('size', [0, 1, 257, BLOCK - 1, BLOCK, BLOCK + 1, 2 * BLOCK + 19])
def test_verified_copy_keeps_exact_bytes(tmp_path, size):
    source, target = tmp_path / 'original', tmp_path / 'output'
    data = payload(size)
    source.write_bytes(data)
    jobs.publish_new(source, target)
    assert target.read_bytes() == data
    assert hashlib.sha256(target.read_bytes()).digest() == hashlib.sha256(data).digest()
    assert not os.path.samefile(source, target)
    target.write_bytes(b'changed later')
    assert source.read_bytes() == data
    assert not list(tmp_path.glob('.publish-*'))


@pytest.mark.parametrize('stop_at', [1, 2, 3, 4, 5])
def test_cancellation_in_digest_readback(tmp_path, monkeypatch, stop_at):
    source, target = tmp_path / 'original', tmp_path / 'output'
    data = payload(2 * BLOCK + 19)
    source.write_bytes(data)
    real_hash = jobs.sha256_file
    hashing = False
    checks = 0

    def cancelled():
        nonlocal checks
        if not hashing:
            return False
        checks += 1
        return checks == stop_at

    def readback(path, **kwargs):
        nonlocal hashing
        assert path.name.startswith('.publish-')
        assert kwargs['expected_identity'] == jobs.file_identity(path.lstat())
        hashing = True
        try:
            return real_hash(path, **kwargs)
        finally:
            hashing = False

    monkeypatch.setattr(jobs, 'sha256_file', readback)
    with pytest.raises(jobs.RenderCancelled):
        jobs.publish_new(source, target, cancelled=cancelled)
    assert checks == stop_at
    assert source.read_bytes() == data
    assert not target.exists()
    assert not list(tmp_path.glob('.publish-*'))


@pytest.mark.parametrize('error', [errno.ENOSPC, errno.EIO])
def test_flush_failure_leaves_source_and_retry(tmp_path, monkeypatch, error):
    source, target = tmp_path / 'original', tmp_path / 'output'
    data = payload(BLOCK + 17)
    source.write_bytes(data)
    real_fsync = os.fsync

    def fail(_fd):
        raise OSError(error, 'synthetic write failure')

    monkeypatch.setattr(os, 'fsync', fail)
    with pytest.raises(OSError) as exc:
        jobs.publish_new(source, target)
    assert exc.value.errno == error
    assert source.read_bytes() == data
    assert not target.exists()
    assert not list(tmp_path.glob('.publish-*'))
    monkeypatch.setattr(os, 'fsync', real_fsync)
    jobs.publish_new(source, target)
    assert target.read_bytes() == data
