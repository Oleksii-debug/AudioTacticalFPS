"""Real retained lock admission: preserve foreign bytes and reject aliases.

The POSIX O_TRUNC regression has its own existing native suite. These cases
exercise both pinned WindowsFileLock and non-truncating POSIX paths, including
the existing-only recovery probe, without relying on Windows symlink privilege.
"""
import hashlib
import os

import pytest

from carr_library.operations import _locks
from carr_library.operations.models import ResourceStateError


@pytest.mark.parametrize('existing_only', [False, True])
@pytest.mark.parametrize('kind', ['regular', 'hardlink', 'empty-hardlink'])
def test_retained_native_admission_preserves_late_foreign_leaf(
        tmp_path, monkeypatch, existing_only, kind):
    target = tmp_path / 'retained.lock'
    foreign = tmp_path / 'foreign.dat'
    parked = tmp_path / 'original.lock'
    payload = b'' if kind == 'empty-hardlink' else b'FOREIGN CONTENT MUST SURVIVE\n'
    foreign.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    if existing_only:
        target.touch()
    lock = _locks.NativeLock(target, retain_path=True, existing_only=existing_only)
    original = _locks._unheld_path
    inserted = False

    def observe(path, **kwargs):
        nonlocal inserted
        checked = original(path, **kwargs)
        if kwargs.get('require_empty') and not inserted:
            if existing_only:
                target.rename(parked)
            if kind == 'regular':
                foreign.rename(target)
            else:
                os.link(foreign, target)
            inserted = True
        return checked

    monkeypatch.setattr(_locks, '_unheld_path', observe)
    try:
        # A foreign regular file or alias is an invalid resource record,
        # not ordinary contention. Preserve the actual file and its bytes.
        with pytest.raises((ResourceStateError, ValueError, OSError)):
            lock.acquire()
        assert inserted and not lock.held
        assert target.is_file()
        assert hashlib.sha256(target.read_bytes()).hexdigest() == digest
        if kind != 'regular':
            assert os.path.samefile(target, foreign)
            assert hashlib.sha256(foreign.read_bytes()).hexdigest() == digest
        if existing_only:
            assert parked.is_file() and parked.read_bytes() == b''
        # Rejection must clear the pinned backend's descriptor/counter so
        # the same object can safely acquire a newly admitted empty leaf.
        assert lock.lock._context.lock_file_fd is None
        assert lock.lock._context.lock_counter == 0
        target.unlink()
        target.touch()
        assert lock.acquire()
        lock.release()
        assert not lock.held and target.is_file()
        assert target.read_bytes() == b''
        if kind != 'regular':
            assert hashlib.sha256(foreign.read_bytes()).hexdigest() == digest
    finally:
        # A failed negative control must never unlink foreign data.
        lock._close_only()
