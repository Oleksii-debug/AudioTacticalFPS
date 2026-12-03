"""Reuse the pinned native filelock implementation; never fall back to soft locks."""
from importlib.metadata import version
import errno
import os
from pathlib import Path
import stat
import sys
import threading
import weakref

from filelock import FileLock, Timeout, UnixFileLock, WindowsFileLock
from ..audio.jobs import checked_directory, _close_stage_resource, _windows_descriptor
from ..audio.paths import filename_component
from ._state import local_path, regular
from .models import ResourceStateError


_GUARD = threading.RLock()
_LOCKS = weakref.WeakSet()


def _after_fork():
    # flock belongs to an open file description. Unlocking an inherited lock
    # would unlock the parent's reservation too. Close only the child's copies.
    # This accesses the reviewed, exactly pinned filelock 3.29 context, not a
    # PID-reaping heuristic or a replacement locking implementation.
    first_error = None
    try:
        for item in tuple(_LOCKS):
            try:
                item._close_only()
            except OSError as exc:
                # Still detach every inherited context and release our guard.
                # An ambiguous descriptor must never be closed a second time.
                if first_error is None:
                    first_error = exc
    finally:
        _LOCKS.clear()
        _GUARD.release()
    if first_error is not None:
        raise first_error


if hasattr(os, 'register_at_fork'):
    os.register_at_fork(before=_GUARD.acquire, after_in_parent=_GUARD.release, after_in_child=_after_fork)


def _leaf_present(path):
    """Only an absent leaf is benign; denied metadata must stop admission."""
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _unheld_path(value, *, require_empty=False):
    """A released Windows lock may disappear before our native acquisition.

    Absence of the unowned leaf is benign; a recreated leaf is revalidated.
    Its existing parent and every present replacement still pass the normal
    local-file checks. Repeated changes fail after bounded observations; the
    acquired descriptor is compared with the path again before admission.
    """
    path = Path(value).expanduser().absolute()
    filename_component(path.name)
    for _ in range(3):
        try:
            # Windows realpath validates a stripped extended prefix with a
            # second native lookup. A disappearing unowned leaf can keep that
            # prefix, so resolve only its existing, fully checked parent.
            parent = checked_directory(local_path(path.parent, exists=True))
            checked = parent / path.name
            if _leaf_present(checked):
                info = regular(checked)
                if require_empty and info.st_size != 0:
                    raise ResourceStateError('A resource lock path contains unexpected data; native acquisition refused.')
            return checked
        except FileNotFoundError:
            parent = checked_directory(local_path(path.parent, exists=True))
            checked = parent / path.name
            if not _leaf_present(checked):
                return checked
            # Another contender recreated the unowned leaf. Revalidate its
            # current type, aliases and parent instead of rethrowing an old
            # missing-file observation or accepting an unchecked replacement.
    raise ResourceStateError('A resource lock path kept changing before native acquisition.')


class _NonTruncatingUnixFileLock(UnixFileLock):
    """Keep the pinned FileLock context/release protocol, but never truncate on open."""

    _existing_only = False

    def _acquire(self):
        import fcntl

        flags = os.O_RDWR | os.O_NONBLOCK | os.O_NOFOLLOW
        if not self._existing_only:
            flags |= os.O_CREAT
        try:
            fd = os.open(self.lock_file, flags, 0o600)
        except FileNotFoundError:
            if self._existing_only:
                raise
            if Path(self.lock_file).parent.is_dir():
                return  # A concurrent native release may have removed the leaf.
            raise
        retained = False
        with _close_stage_resource(fd, label='Native resource lock descriptor',
                                   close=lambda item: None if retained else os.close(item)):
            info = os.fstat(fd)
            if info.st_nlink == 0:
                return
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size != 0:
                raise ResourceStateError('A resource lock must be an empty, unaliased regular file.')
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                    return
                raise  # Never fall back to a soft lock or remove an unchecked path.
            info = os.fstat(fd)
            if info.st_nlink == 0:
                return
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size != 0:
                raise ResourceStateError('A resource lock changed during native admission.')
            self._context.lock_file_fd = fd
            retained = True


class _ExistingUnixFileLock(_NonTruncatingUnixFileLock):
    """Probe an existing legacy inode without recreating a missing lock."""

    _existing_only = True


class _ExistingWindowsFileLock(WindowsFileLock):
    """Use the pinned native byte-range lock on an OPEN_EXISTING handle."""

    def _acquire(self):
        import msvcrt

        try:
            # The shared helper opens the leaf without following reparse
            # points. Do not grant delete sharing or create a missing leaf.
            fd = _windows_descriptor(Path(self.lock_file), 0xC0000000, share=0x3)
        except OSError as exc:
            if exc.errno == errno.EACCES:
                return
            raise
        retained = False
        with _close_stage_resource(fd, label='Existing native lock descriptor',
                                   close=lambda item: None if retained else os.close(item)):
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_size != 0 or getattr(info, 'st_file_attributes', 0) & 0x400):
                raise ResourceStateError('A resource lock must be an empty, unaliased regular file.')
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                if exc.errno == errno.EACCES:
                    return
                raise
            self._context.lock_file_fd = fd
            retained = True


class NativeLock:
    def __init__(self, path, *, retain_path=False, existing_only=False):
        expected = WindowsFileLock if sys.platform == 'win32' else UnixFileLock
        if version('filelock') != '3.29.0' or FileLock is not expected:
            raise ResourceStateError('The reviewed native file locking backend is unavailable.')
        if existing_only and not retain_path:
            raise ValueError('An existing-only native probe must retain its path.')
        self.path = _unheld_path(path)
        self._retain_path = retain_path
        if existing_only:
            self.expected = _ExistingWindowsFileLock if sys.platform == 'win32' else _ExistingUnixFileLock
        else:
            self.expected = expected if sys.platform == 'win32' else _NonTruncatingUnixFileLock
        self.pid = os.getpid()
        with _GUARD:
            self.lock = self.expected(self.path, mode=0o600, thread_local=False)
            _LOCKS.add(self)

    def acquire(self):
        if self.pid != os.getpid():
            raise ResourceStateError('A resource lock cannot be reused in a forked child.')
        with _GUARD:
            # Preflight rejects existing foreign data; the POSIX adapter also
            # validates its non-truncating descriptor after the open boundary.
            _unheld_path(self.path, require_empty=True)
            try:
                try:
                    self.lock.acquire(timeout=0)
                except Timeout:
                    return False
                if type(self.lock) is not self.expected:
                    raise ResourceStateError('The selected filesystem has no supported native file locks.')
                try:
                    info, held = regular(self.path), os.fstat(self.lock._context.lock_file_fd)
                except (OSError, ValueError) as exc:
                    raise ResourceStateError('A native resource lock could not be validated.') from exc
                if (info.st_dev, info.st_ino) != (held.st_dev, held.st_ino):
                    raise ResourceStateError('A native resource lock was replaced during admission.')
                if info.st_size != 0 or held.st_size != 0:
                    raise ResourceStateError('A native resource lock contains unexpected data.')
            except BaseException:
                # Validation can be interrupted after the OS lock is held.
                # Preserve the primary error even if closing also fails; never
                # invoke a pathname-based release on an unvalidated leaf.
                with _close_stage_resource(self, label='Native admission descriptor',
                                           close=lambda item: item._close_only()):
                    raise
            return True

    def _close_only(self):
        context = self.lock._context
        descriptor = context.lock_file_fd
        # Never retain an ambiguous descriptor after close reports an error.
        # The OS may already have freed (and reused) its numeric value.
        context.lock_file_fd = None
        context.lock_counter = 0
        if descriptor is not None:
            os.close(descriptor)

    def release(self):
        if self.pid != os.getpid():
            raise ResourceStateError('A child process cannot release its parent reservation.')
        with _GUARD:
            if not self.lock.is_locked:
                return
            try:
                try:
                    info, held = regular(self.path), os.fstat(self.lock._context.lock_file_fd)
                    unchanged = ((info.st_dev, info.st_ino) == (held.st_dev, held.st_ino)
                                 and info.st_size == held.st_size == 0)
                except (OSError, ValueError) as exc:
                    raise ResourceStateError('A resource lock changed; its old descriptor was closed safely.') from exc
                if not unchanged:
                    raise ResourceStateError('A resource lock changed; its old descriptor was closed safely.')
            except BaseException:
                with _close_stage_resource(self, label='Native release descriptor',
                                           close=lambda item: item._close_only()):
                    raise
            if self._retain_path:
                # A fixed admission gate does not need pathname cleanup. Closing
                # its native descriptor releases ownership without an unlink race.
                self._close_only()
            else:
                self.lock.release(force=True)

    @property
    def held(self):
        return self.pid == os.getpid() and self.lock.is_locked
