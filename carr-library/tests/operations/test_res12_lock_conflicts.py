"""Exercise native lock boundaries without starting a heavy engine or installing the app."""
import errno
import os
import subprocess
import sys

import pytest
from carr_library.operations._locks import NativeLock
from carr_library.operations.models import ResourceStateError


@pytest.mark.parametrize('name', ['.admission.lock', 'a' * 32 + '.lock'])
@pytest.mark.parametrize('timing', ['existing', 'after_construction'])
def test_nonempty_leaf_refused_without_native_open(tmp_path, monkeypatch, name, timing):
    path = tmp_path / name
    payload = 'Сторонній файл'.encode()
    if timing == 'existing':
        path.write_bytes(payload)
    lock = NativeLock(path)
    if timing == 'after_construction':
        path.write_bytes(payload)
    # Use the actual backend if it is mistakenly reached: on Linux it will
    # truncate the data. Record admission independently of the expected error.
    calls = []
    native = lock.lock.acquire
    def acquire(*args, **kwargs):
        calls.append(True)
        return native(*args, **kwargs)
    monkeypatch.setattr(lock.lock, 'acquire', acquire)
    try:
        with pytest.raises(ResourceStateError, match='unexpected data'):
            lock.acquire()
        assert calls == []
        assert not lock.held
        assert path.read_bytes() == payload
    finally:
        if lock.held:
            lock.release()


def test_foreign_payload_recovery_requires_explicit_removal(tmp_path):
    path = tmp_path / '.admission.lock'
    payload = b'not an empty lock'
    path.write_bytes(payload)
    for _ in range(2):
        lock = NativeLock(path)
        try:
            with pytest.raises(ResourceStateError):
                lock.acquire()
            assert path.read_bytes() == payload
        finally:
            if lock.held:
                lock.release()
    # Explicit operator recovery, not an automatic overwrite or deletion.
    path.unlink()
    lock = NativeLock(path)
    assert lock.acquire()
    lock.release()
    assert not lock.held


@pytest.mark.skipif(sys.platform == 'win32', reason='Linux native descriptor mutation evidence; Windows separately qualified')
def test_payload_added_during_native_admission_is_preserved(tmp_path, monkeypatch):
    path = tmp_path / '.admission.lock'
    lock = NativeLock(path)
    native = lock.lock.acquire
    payload = b'payload appeared after native lock acquisition'
    def acquire(*args, **kwargs):
        result = native(*args, **kwargs)
        os.write(lock.lock._context.lock_file_fd, payload)
        return result
    monkeypatch.setattr(lock.lock, 'acquire', acquire)
    try:
        with pytest.raises(ResourceStateError, match='unexpected data'):
            lock.acquire()
        assert not lock.held
        assert path.read_bytes() == payload
    finally:
        if lock.held:
            lock.release()


@pytest.mark.skipif(sys.platform == 'win32', reason='Linux native descriptor mutation evidence; Windows separately qualified')
def test_payload_added_while_held_is_not_unlinked_on_release(tmp_path):
    path = tmp_path / '.admission.lock'
    lock = NativeLock(path)
    assert lock.acquire()
    payload = b'payload written to the held inode'
    os.write(lock.lock._context.lock_file_fd, payload)
    with pytest.raises(ResourceStateError, match='changed'):
        lock.release()
    assert not lock.held
    assert path.read_bytes() == payload


def test_close_error_cannot_leave_ambiguous_descriptor_in_context(tmp_path, monkeypatch):
    path = tmp_path / '.admission.lock'
    lock = NativeLock(path)
    assert lock.acquire()
    context = lock.lock._context
    fd = context.lock_file_fd
    native_close = os.close
    def close_then_error(selected):
        native_close(selected)
        if selected == fd:
            raise OSError(errno.EIO, 'fixture: close reported error after descriptor freed')
    try:
        with monkeypatch.context() as fault:
            fault.setattr(os, 'close', close_then_error)
            with pytest.raises(OSError, match='fixture'):
                lock._close_only()
        with pytest.raises(OSError):
            os.fstat(fd)
        assert context.lock_file_fd is None
        assert context.lock_counter == 0
        assert not lock.held
    finally:
        # The baseline retains a stale descriptor; do not allow its destructor
        # to close an unrelated descriptor later in the test process.
        context.lock_file_fd = None
        context.lock_counter = 0


@pytest.mark.parametrize('existing', [False, True])
def test_empty_lock_native_contention_then_release(tmp_path, existing):
    path = tmp_path / '.admission.lock'
    if existing:
        path.touch()
    first, second = NativeLock(path), NativeLock(path)
    assert first.acquire()
    try:
        assert not second.acquire()
        assert first.held and not second.held
        # Windows byte-range locks can deny an independent content read
        # even for an empty file. Verify the held inode and length instead.
        leaf = path.lstat()
        held = os.fstat(first.lock._context.lock_file_fd)
        assert (leaf.st_dev, leaf.st_ino) == (held.st_dev, held.st_ino)
        assert leaf.st_size == held.st_size == 0
        if sys.platform != 'win32':
            assert path.read_bytes() == b''
    finally:
        first.release()
    if path.exists():  # Windows filelock may remove the empty leaf.
        assert path.read_bytes() == b''
    assert second.acquire()
    try:
        assert path.lstat().st_size == os.fstat(second.lock._context.lock_file_fd).st_size == 0
    finally:
        second.release()
    assert not first.held and not second.held


@pytest.mark.skipif(sys.platform == 'win32', reason='POSIX child death and lock ownership evidence')
@pytest.mark.usefixtures('source_child_path')
def test_process_crash_releases_empty_native_lock(tmp_path):
    path = tmp_path / '.admission.lock'
    script = ('import os,sys; from carr_library.operations._locks import NativeLock; '
              'lock=NativeLock(sys.argv[1]); assert lock.acquire(); os._exit(37)')
    result = subprocess.run([sys.executable, '-c', script, str(path)], timeout=15)
    assert result.returncode == 37
    assert path.read_bytes() == b''
    lock = NativeLock(path)
    assert lock.acquire()
    lock.release()
    assert not lock.held


def test_recreated_leaf_with_foreign_payload_is_not_admitted(tmp_path, monkeypatch):
    from carr_library.operations import _locks
    path = tmp_path / '.admission.lock'
    path.touch()
    lock = NativeLock(path)
    original = _locks.regular
    payload = b'foreign bytes in newly created lock path'
    replaced = []
    def regular(selected):
        if selected == path and not replaced:
            path.unlink()
            try:
                return original(selected)
            except FileNotFoundError:
                path.write_bytes(payload)
                replaced.append(True)
                raise
        return original(selected)
    monkeypatch.setattr(_locks, 'regular', regular)
    try:
        with pytest.raises(ResourceStateError, match='unexpected data'):
            lock.acquire()
        assert replaced == [True]
        assert not lock.held and path.read_bytes() == payload
    finally:
        if lock.held:
            lock.release()


@pytest.mark.skipif(sys.platform == 'win32' or not hasattr(os, 'fork'), reason='POSIX fork evidence')
@pytest.mark.usefixtures('source_child_path')
def test_fork_close_error_does_not_strand_other_inherited_contexts_or_guard(tmp_path):
    # Isolate real process fork, signal, and file descriptors from pytest.
    script = r'''
import errno, os, sys, threading
from pathlib import Path
from carr_library.operations._locks import NativeLock
root = Path(sys.argv[1])
locks = [NativeLock(root / name) for name in ('one.lock', 'two.lock')]
assert all(lock.acquire() for lock in locks)
real_close = os.close
fds = {lock.lock._context.lock_file_fd for lock in locks}
parent = os.getpid()
failed = []
def close(fd):
    real_close(fd)
    if os.getpid() != parent and fd in fds and not failed:
        failed.append(fd)
        raise OSError(errno.EIO, 'fixture: close reported error after freeing inherited fd')
os.close = close
pid = os.fork()
if pid == 0:
    os.close = real_close
    cleared = all(lock.lock._context.lock_file_fd is None and lock.lock._context.lock_counter == 0 for lock in locks)
    detached = True
    for fd in fds:
        try:
            os.fstat(fd)
        except OSError:
            continue
        detached = False
    result = []
    def work():
        other = NativeLock(root / 'third.lock')
        result.append(other.acquire())
        other.release()
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(1.0)
    os._exit(0 if cleared and detached and result == [True] and not thread.is_alive() else 81)
os.close = real_close
_, status = os.waitpid(pid, 0)
assert all(lock.held for lock in locks), 'parent reservation was lost'
# Verify native contention, not just the parent object's local flag.
assert not NativeLock(root / 'one.lock').acquire()
assert not NativeLock(root / 'two.lock').acquire()
for lock in locks:
    lock.release()
sys.exit(os.waitstatus_to_exitcode(status))
'''
    result = subprocess.run([sys.executable, '-c', script, str(tmp_path)],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('bad_leaf', ['directory', 'symlink', 'hardlink'])
def test_existing_alias_refusal_preserves_target(tmp_path, bad_leaf):
    path = tmp_path / '.admission.lock'
    target = tmp_path / 'outside'
    target.write_bytes(b'preserve target')
    if bad_leaf == 'directory':
        path.mkdir()
    elif bad_leaf == 'symlink':
        try:
            path.symlink_to(target)
        except (OSError, NotImplementedError):
            pytest.skip('Creating a symlink is unavailable')
    else:
        try:
            os.link(target, path)
        except (OSError, NotImplementedError):
            pytest.skip('Creating a hardlink is unavailable')
    with pytest.raises(ValueError):
        NativeLock(path)
    assert target.read_bytes() == b'preserve target'
