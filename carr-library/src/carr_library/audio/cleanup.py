"""Retained ownership when a native audio process cannot yet confirm shutdown.

Only the owner retries native cleanup. Callers may retain their admission and
staging leases until its plain completion event or callback confirms quiescence.
Retries use a daemon, so an uncertain child never blocks interpreter shutdown.
"""
from __future__ import annotations

from contextlib import contextmanager
import os
from shutil import rmtree
import stat
from tempfile import mkdtemp
import threading

from .capture_types import AudioCleanupPending

_RETAINED = set()
_PRIVATE_RETAINED = set()
_RETAINED_LOCK = threading.Lock()


class PrivateScratchDirectory:
    """Explicitly owned scratch; never delete a replaced directory on retry."""

    def __init__(self, *, prefix, dir):
        parent = os.path.abspath(dir)
        self._parent_identity = self._identity(parent)
        self.name = mkdtemp(prefix=prefix, dir=parent)
        self._stage_identity = self._identity(self.name)
        self._cleaned = False

    @staticmethod
    def _identity(path):
        info = os.lstat(path)
        if (not stat.S_ISDIR(info.st_mode) or not info.st_ino
                or getattr(info, 'st_file_attributes', 0)
                & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0)):
            raise OSError('Private scratch directory identity is unavailable.')
        return info.st_dev, info.st_ino

    def cleanup(self):
        if self._cleaned:
            return
        if (self._identity(os.path.dirname(self.name)) != self._parent_identity
                or self._identity(self.name) != self._stage_identity):
            raise OSError('Private scratch directory identity changed.')
        rmtree(self.name)
        self._cleaned = True


class CleanupOwner:
    """A serialized, retryable cleanup attempt with a side-effect-free status."""

    def __init__(self, attempt):
        if not callable(attempt):
            raise TypeError('Cleanup requires a callable owned-resource attempt.')
        self._attempt = attempt
        self._attempt_lock = threading.Lock()
        self._callback_lock = threading.Lock()
        self._callbacks = []
        self._private_lock = threading.Lock()
        self._private_attempt_lock = threading.Lock()
        self._private_stages = []
        self.quiescent_event = threading.Event()
        self.last_error = None

    @property
    def quiescent(self):
        return self.quiescent_event.is_set()

    @staticmethod
    def _notify(callback):
        try:
            callback()
        except Exception:
            # A consumer's failed notification cannot undo native shutdown.
            pass

    def add_quiescent_callback(self, callback):
        if not callable(callback):
            raise TypeError('A quiescence notification must be callable.')
        with self._callback_lock:
            ready = self.quiescent
            if not ready:
                self._callbacks.append(callback)
        if ready:
            self._notify(callback)

    @property
    def private_cleanup_pending(self):
        """Independent of the truthful native quiescence result."""
        with self._private_lock:
            return bool(self._private_stages)

    def retain_private_stage(self, stage):
        if not isinstance(stage, PrivateScratchDirectory):
            raise TypeError('Private scratch requires explicit directory ownership.')
        with self._private_lock:
            if stage in self._private_stages:
                return
            self._private_stages.append(stage)
            with _RETAINED_LOCK:
                _PRIVATE_RETAINED.add(self)
        self.add_quiescent_callback(lambda: self._settle_private_stage(stage))

    def _settle_private_stage(self, stage):
        with self._private_attempt_lock:
            with self._private_lock:
                if stage not in self._private_stages:
                    return
                # Nested KX-47 operations transfer inner scratch first. Do not
                # remove it indirectly through the parent while it is pending.
                prefix = os.path.normcase(stage.name) + os.sep
                if any(other is not stage and os.path.normcase(other.name).startswith(prefix)
                       for other in self._private_stages):
                    return
            try:
                stage.cleanup()
            except Exception:
                # Preserve the owned stage, not a path-bearing exception.
                return
            with self._private_lock:
                self._private_stages.remove(stage)
                if not self._private_stages:
                    with _RETAINED_LOCK:
                        _PRIVATE_RETAINED.discard(self)

    def retry_private_cleanup(self):
        """Explicit bounded retry; never retry the native process or notifications."""
        if not self.quiescent:
            return False
        with self._private_lock:
            stages = sorted(self._private_stages, key=lambda stage: len(stage.name), reverse=True)
        for stage in stages:
            self._settle_private_stage(stage)
        return not self.private_cleanup_pending

    def close(self):
        """Attempt once, without overlapping native waits; return confirmed status."""
        if self.quiescent:
            return True
        if not self._attempt_lock.acquire(blocking=False):
            return self.quiescent
        callbacks = ()
        try:
            if self.quiescent:
                return True
            try:
                if self._attempt() is False:
                    return False
            except Exception as exc:
                self.last_error = exc
                return False
            with self._callback_lock:
                self.quiescent_event.set()
                callbacks, self._callbacks = tuple(self._callbacks), []
            with _RETAINED_LOCK:
                _RETAINED.discard(self)
        finally:
            self._attempt_lock.release()
        for callback in callbacks:
            self._notify(callback)
        return True

    def _retry(self):
        while not self.close():
            self.quiescent_event.wait(.25)


def retry_retained_private_cleanup():
    """Retry retained scratch only; return the number of owners still pending."""
    with _RETAINED_LOCK:
        owners = tuple(_PRIVATE_RETAINED)
    for owner in owners:
        owner.retry_private_cleanup()
    with _RETAINED_LOCK:
        return len(_PRIVATE_RETAINED)


def pending_cleanup(attempt, *, message, callbacks=()):
    """Keep a failed native owner strongly reachable and return its public error."""
    owner = CleanupOwner(attempt)
    for callback in callbacks:
        owner.add_quiescent_callback(callback)
    with _RETAINED_LOCK:
        _RETAINED.add(owner)
    worker = threading.Thread(target=owner._retry, name='audio-cleanup', daemon=True)
    try:
        worker.start()
    except Exception as exc:
        # Retain the owner even if thread admission fails. Its public close()
        # remains available for a bounded explicit retry.
        owner.last_error = exc
    return AudioCleanupPending(message, cleanup_owner=owner)


@contextmanager
def retained_state_lock(root, name='state'):
    """Transfer this exact lock to a pending owner until native cleanup finishes."""
    from filelock import FileLock, Timeout
    from ..operations._state import local_path, regular
    root = local_path(root)
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = root / ('.' + name + '.lock')
    if os.path.lexists(path):
        regular(path)
    lock = FileLock(path, timeout=0, mode=0o600, thread_local=False)
    try:
        lock.acquire()
    except Timeout:
        raise RuntimeError('This project is already being changed by another operation.') from None
    transferred = False
    try:
        yield
    except AudioCleanupPending as exc:
        transferred = True
        exc.cleanup_owner.add_quiescent_callback(lock.release)
        raise
    finally:
        if not transferred:
            lock.release()
