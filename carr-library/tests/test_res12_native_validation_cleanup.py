"""Native descriptor ownership on interrupted or failed validation."""
import errno
import os

import pytest

from carr_library.operations import _locks
from carr_library.operations.models import ResourceStateError


def _assert_reusable(lock):
    assert not lock.held
    assert lock.lock._context.lock_file_fd is None
    assert lock.lock.lock_counter == 0
    assert lock.path.read_bytes() == b''
    other = _locks.NativeLock(lock.path, retain_path=True)
    assert other.acquire()
    other.release()


@pytest.mark.parametrize('phase', ['acquire', 'release'])
@pytest.mark.parametrize('observer', ['regular', 'fstat'])
def test_interrupted_native_validation_detaches(tmp_path, monkeypatch, phase, observer):
    lock = _locks.NativeLock(tmp_path / 'native.lock', retain_path=True)
    if phase == 'release':
        assert lock.acquire()
    owner = _locks if observer == 'regular' else os
    original = getattr(owner, observer)
    primary = KeyboardInterrupt('interrupted native validation')
    calls = []

    def interrupted(value, *args, **kwargs):
        relevant = (value == lock.path if observer == 'regular'
                    else value == lock.lock._context.lock_file_fd)
        if relevant and lock.held:
            calls.append(value)
            raise primary
        return original(value, *args, **kwargs)

    try:
        with monkeypatch.context() as m:
            m.setattr(owner, observer, interrupted)
            with pytest.raises(KeyboardInterrupt) as caught:
                getattr(lock, phase)()
            assert caught.value is primary
            assert len(calls) == 1
        _assert_reusable(lock)
    finally:
        if lock.held:
            lock._close_only()


@pytest.mark.parametrize('phase', ['acquire', 'release'])
def test_validation_error_survives_close_error(tmp_path, monkeypatch, phase):
    lock = _locks.NativeLock(tmp_path / 'native.lock', retain_path=True)
    if phase == 'release':
        assert lock.acquire()
    original_regular = _locks.regular
    original_close = os.close
    primary = OSError(errno.EIO, 'metadata I/O failure')
    closed = []
    descriptor = None

    def fail_metadata(value, *args, **kwargs):
        nonlocal descriptor
        if value == lock.path and lock.held:
            descriptor = lock.lock._context.lock_file_fd
            raise primary
        return original_regular(value, *args, **kwargs)

    def close_then_fail(fd):
        if fd == descriptor:
            closed.append(fd)
            original_close(fd)
            raise OSError(errno.EIO, 'injected close error after descriptor release')
        return original_close(fd)

    try:
        with monkeypatch.context() as m:
            m.setattr(_locks, 'regular', fail_metadata)
            m.setattr(os, 'close', close_then_fail)
            with pytest.raises(ResourceStateError) as caught:
                getattr(lock, phase)()
            if phase == 'acquire':
                assert caught.value.__cause__ is primary
            assert any('close also failed' in note
                       for note in getattr(caught.value, '__notes__', ()))
            assert closed == [descriptor]
            assert not lock.held
            lock.release()  # No second close of an ambiguous descriptor.
            assert closed == [descriptor]
        _assert_reusable(lock)
    finally:
        if lock.held:
            lock._close_only()


def test_backend_exception_after_native_acquisition_detaches(tmp_path, monkeypatch):
    lock = _locks.NativeLock(tmp_path / 'native.lock', retain_path=True)
    original = lock.lock.acquire
    primary = RuntimeError('backend interrupted after opening descriptor')

    def acquire_then_fail(*args, **kwargs):
        original(*args, **kwargs)
        assert lock.held
        raise primary

    try:
        with monkeypatch.context() as m:
            m.setattr(lock.lock, 'acquire', acquire_then_fail)
            with pytest.raises(RuntimeError) as caught:
                lock.acquire()
            assert caught.value is primary
        _assert_reusable(lock)
    finally:
        if lock.held:
            lock._close_only()


def test_native_contention_keeps_original_owner(tmp_path):
    lock = _locks.NativeLock(tmp_path / 'native.lock', retain_path=True)
    contender = _locks.NativeLock(lock.path, retain_path=True)
    assert lock.acquire()
    try:
        assert not contender.acquire()
        assert lock.held
        assert not contender.held
    finally:
        lock.release()
    assert contender.acquire()
    contender.release()
