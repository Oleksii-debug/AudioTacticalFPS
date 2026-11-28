"""Same-worker owner release for the existing single desktop executor.

Ordinary work retains ThreadPoolExecutor Future semantics. Only explicitly
registered, idempotent release callbacks run after queued work is cancelled.
A failed STA release stays on this worker until an explicit retry; it is never
moved to an audio cleanup thread or treated as completed native cleanup.
"""
from concurrent.futures import CancelledError, ThreadPoolExecutor
import threading


class DesktopCleanupPending(RuntimeError):
    """The existing worker still retains an unreleased native owner."""


class DesktopExecutor(ThreadPoolExecutor):
    def __init__(self):
        super().__init__(max_workers=1, thread_name_prefix='library')
        self._lifecycle_guard = threading.RLock()
        self._close_guard = threading.Lock()
        self._accepting_work = True
        self._cancel_queued_work = False
        self._submitted_futures = set()
        self._owner_finalizers = {}
        self._release_future = None
        self._release_retry = threading.Event()
        self._release_error = None
        self._release_observer = None

    def submit(self, fn, /, *args, **kwargs):
        with self._lifecycle_guard:
            if not self._accepting_work:
                raise RuntimeError('The desktop worker is closing.')
            future = super().submit(self._run_if_admitted, fn, args, kwargs)
            self._submitted_futures.add(future)
            future.add_done_callback(self._forget)
            return future

    def _run_if_admitted(self, fn, args, kwargs):
        with self._lifecycle_guard:
            if self._cancel_queued_work:
                raise CancelledError('The desktop closed before this work began.')
        return fn(*args, **kwargs)

    def _forget(self, future):
        with self._lifecycle_guard:
            self._submitted_futures.discard(future)

    def register_cleanup(self, callback):
        if not callable(callback):
            raise TypeError('A resource cleanup callback is required.')
        token = object()
        with self._lifecycle_guard:
            if not self._accepting_work:
                raise RuntimeError('The desktop worker is closing.')
            self._owner_finalizers[token] = callback
        def unregister():
            with self._lifecycle_guard:
                self._owner_finalizers.pop(token, None)
        return unregister

    @property
    def has_owners(self):
        with self._lifecycle_guard:
            return bool(self._owner_finalizers)

    @property
    def release_future(self):
        with self._lifecycle_guard:
            return self._release_future

    @property
    def cleanup_pending(self):
        with self._lifecycle_guard:
            return self._release_error is not None

    def observe_cleanup(self, callback):
        if callback is not None and not callable(callback):
            raise TypeError('Use a callable cleanup observer.')
        with self._lifecycle_guard:
            self._release_observer = callback

    @staticmethod
    def release_owner(callback):
        error = None
        for _ in range(3):
            try:
                if callback() is True:
                    return True
                error = RuntimeError('The native owner did not confirm release.')
            except BaseException as exc:
                error = exc
        raise DesktopCleanupPending(
            'Word resource release remains pending. Choose Retry close; no document change will be replayed.'
        ) from error

    def retry_cleanup(self):
        with self._lifecycle_guard:
            if self._release_future is None or self._release_future.done():
                return False
            if self._release_error is None:
                return False
            self._release_retry.set()
            return True

    def _release_on_worker(self):
        while True:
            self._release_retry.clear()
            with self._lifecycle_guard:
                owners = tuple(self._owner_finalizers.items())
                self._release_error = None
            failed = None
            for token, callback in owners:
                try:
                    self.release_owner(callback)
                except DesktopCleanupPending as exc:
                    failed = exc
                else:
                    with self._lifecycle_guard:
                        self._owner_finalizers.pop(token, None)
            with self._lifecycle_guard:
                if not self._owner_finalizers:
                    # Submit the normal sentinel only after all exact owners
                    # have returned True on this same worker.
                    super().shutdown(wait=False, cancel_futures=False)
                    return True
                self._release_error = failed or DesktopCleanupPending(
                    'A desktop native owner still needs release.')
                observer = self._release_observer
            if observer is not None:
                try:
                    observer()
                except BaseException:
                    pass
            # No timed/automatic retry. The native owner, proxies and thread
            # remain reachable; only an explicit Retry close resumes release.
            self._release_retry.wait()

    def shutdown(self, wait=True, *, cancel_futures=False):
        with self._close_guard:
            with self._lifecycle_guard:
                pending = tuple(self._submitted_futures)
                self._accepting_work = False
                self._cancel_queued_work = self._cancel_queued_work or cancel_futures
                future = self._release_future
            if cancel_futures:
                for item in pending:
                    item.cancel()
            if future is None:
                # Bypass ordinary-work admission for resource release only.
                future = super().submit(self._release_on_worker)
                with self._lifecycle_guard:
                    self._release_future = future
        if wait:
            future.result()
            super().shutdown(wait=True, cancel_futures=False)
