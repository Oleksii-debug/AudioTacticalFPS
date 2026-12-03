"""Late POSIX lock substitution must never mutate foreign bytes or mode."""
import errno
import os
from pathlib import Path
import stat

import pytest

from carr_library.operations import _locks
from carr_library.operations.models import ResourceStateError

pytestmark = pytest.mark.skipif(os.name == 'nt', reason='POSIX FileLock truncating-open regression')


@pytest.mark.parametrize('kind', ['regular', 'hardlink', 'symlink', 'fifo'])
def test_late_foreign_leaf(tmp_path, monkeypatch, kind):
    target = tmp_path / 'gate.lock'
    foreign = tmp_path / 'foreign'
    payload = b'FOREIGN CONTENT MUST SURVIVE\n'
    foreign.write_bytes(payload)
    foreign.chmod(0o644)
    lock = _locks.NativeLock(target)
    original = _locks._unheld_path
    inserted = False

    def observe(path, **kwargs):
        nonlocal inserted, foreign
        admitted = original(path, **kwargs)
        if kwargs.get('require_empty') and not inserted:
            inserted = True
            if kind == 'regular':
                foreign.rename(target)
                foreign = target
            elif kind == 'hardlink':
                os.link(foreign, target)
            elif kind == 'symlink':
                target.symlink_to(foreign)
            else:
                os.mkfifo(target)
        return admitted

    monkeypatch.setattr(_locks, '_unheld_path', observe)
    try:
        with pytest.raises((ResourceStateError, OSError)):
            lock.acquire()
        assert inserted and not lock.held
        assert foreign.read_bytes() == payload
        assert stat.S_IMODE(foreign.stat().st_mode) == 0o644
        assert os.path.lexists(target)
    finally:
        # Never let a failing negative control unlink a foreign replacement.
        lock._close_only()


def test_contention_and_reacquire(tmp_path):
    target = tmp_path / 'gate.lock'
    first, second = _locks.NativeLock(target), _locks.NativeLock(target)
    assert first.acquire()
    before = os.fstat(first.lock._context.lock_file_fd)
    try:
        assert not second.acquire()
        assert first.held and not second.held
        assert target.read_bytes() == b''
    finally:
        first.release()
    assert target.read_bytes() == b''
    after = target.stat()
    assert (after.st_dev, after.st_ino) == (before.st_dev, before.st_ino)
    assert second.acquire()
    try:
        assert not first.acquire()
        assert second.held and not first.held
        held = os.fstat(second.lock._context.lock_file_fd)
        assert (held.st_dev, held.st_ino) == (before.st_dev, before.st_ino)
    finally:
        second.release()
    final = target.stat()
    assert (final.st_dev, final.st_ino) == (before.st_dev, before.st_ino)
    assert target.read_bytes() == b''


def test_existing_empty_mode_preserved(tmp_path):
    target = tmp_path / 'gate.lock'
    target.touch()
    target.chmod(0o644)
    lock = _locks.NativeLock(target)
    assert lock.acquire()
    try:
        assert stat.S_IMODE(target.stat().st_mode) == 0o644
    finally:
        lock.release()


def test_unsupported_native_lock_does_not_unlink(tmp_path, monkeypatch):
    import fcntl
    target = tmp_path / 'gate.lock'
    target.touch()
    lock = _locks.NativeLock(target)
    original = fcntl.flock

    def unavailable(*_):
        raise OSError(errno.ENOSYS, 'synthetic native lock unavailable')

    monkeypatch.setattr(fcntl, 'flock', unavailable)
    with pytest.raises(OSError) as exc:
        lock.acquire()
    assert exc.value.errno == errno.ENOSYS
    assert not lock.held and target.exists()
    monkeypatch.setattr(fcntl, 'flock', original)
    assert lock.acquire()
    lock.release()
