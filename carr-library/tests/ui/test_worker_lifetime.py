"""Actual single-worker cleanup, cancellation and explicit retry contracts."""
from concurrent.futures import CancelledError
import queue
import sys
import threading
from types import SimpleNamespace

import pytest

from carr_library.ui.worker_lifetime import DesktopExecutor, DesktopCleanupPending


def test_empty_executor_shutdown_is_idempotent_for_existing_native_finally_paths():
    executor = DesktopExecutor()
    assert executor.submit(lambda: 7).result(timeout=5) == 7
    executor.shutdown(wait=True, cancel_futures=True)
    executor.shutdown(wait=True, cancel_futures=True)
    assert executor.release_future.result() is True
    assert not executor.has_owners and not executor.cleanup_pending


def test_ordinary_queued_work_cancels_but_exact_owner_releases_after_active_call():
    executor = DesktopExecutor()
    entered, release, requested = (threading.Event() for _ in range(3))
    events = []
    def work():
        events.append(("work", threading.get_ident()))
        entered.set()
        assert release.wait(5)
        events.append(("returned", threading.get_ident()))
    def close():
        events.append(("release", threading.get_ident()))
        return True
    executor.register_cleanup(close)
    running = executor.submit(work)
    assert entered.wait(3)
    queued = executor.submit(lambda: events.append(("unexpected", threading.get_ident())))
    def shutdown():
        executor.shutdown(wait=False, cancel_futures=True)
        requested.set()
    caller = threading.Thread(target=shutdown)
    caller.start()
    try:
        assert requested.wait(3)
        assert not running.done() and not executor.release_future.done()
        assert executor.has_owners and queued.cancelled()
        release.set()
        running.result(timeout=5)
        assert executor.release_future.result(timeout=5) is True
    finally:
        release.set()
        caller.join(5)
        executor.shutdown(wait=True, cancel_futures=True)
    assert [kind for kind, _ in events] == ["work", "returned", "release"]
    assert len({owner for _, owner in events}) == 1


def test_false_or_failed_release_keeps_exact_sta_and_requires_explicit_retry():
    executor = DesktopExecutor()
    pending = threading.Event()
    allow, calls = threading.Event(), []
    def owner():
        calls.append(threading.get_ident())
        if not allow.is_set():
            raise OSError("Modeled completed native release refusal")
        return True
    executor.register_cleanup(owner)
    initial = executor.submit(threading.get_ident).result(timeout=5)
    executor.observe_cleanup(pending.set)
    try:
        executor.shutdown(wait=False, cancel_futures=True)
        assert pending.wait(5)
        assert len(calls) == 3 and set(calls) == {initial}
        assert executor.has_owners and executor.cleanup_pending
        assert not executor.release_future.done()
        with pytest.raises(RuntimeError, match="closing"):
            executor.submit(lambda: pytest.fail("New work must remain revoked."))
        # No automatic timer or thread can retry this completed error.
        assert not threading.Event().wait(.05)
        assert len(calls) == 3
        allow.set()
        assert executor.retry_cleanup() is True
        assert executor.release_future.result(timeout=5) is True
        assert calls == [initial] * 4
        assert not executor.has_owners and not executor.cleanup_pending
        assert executor.retry_cleanup() is False
    finally:
        allow.set()
        executor.retry_cleanup()
        executor.shutdown(wait=True, cancel_futures=True)


@pytest.mark.parametrize("failure", [False, RuntimeError("modeled"), KeyboardInterrupt(), SystemExit()])
def test_one_release_attempt_group_is_finite_and_does_not_invent_native_success(failure):
    calls = []
    def close():
        calls.append(threading.get_ident())
        if isinstance(failure, BaseException):
            raise failure
        return failure
    with pytest.raises(DesktopCleanupPending) as pending:
        DesktopExecutor.release_owner(close)
    assert len(calls) == 3 and len(set(calls)) == 1
    if isinstance(failure, BaseException):
        assert pending.value.__cause__ is failure
    else:
        assert isinstance(pending.value.__cause__, RuntimeError)


def test_shutdown_without_cancel_preserves_ordinary_queued_future_results():
    executor = DesktopExecutor()
    values = [executor.submit(lambda value=value: value) for value in range(4)]
    executor.shutdown(wait=True)
    assert [value.result() for value in values] == [0, 1, 2, 3]
    assert executor.release_future.result() is True


def test_normal_host_close_stays_retryable_without_blocking_gui_and_reuses_exact_owner(monkeypatch):
    from carr_library.ui.word_citations import defer_worker_close
    posted, notices, calls = queue.Queue(), [], []
    allowed, observed = threading.Event(), threading.Event()
    executor = DesktopExecutor()
    def close():
        calls.append(threading.get_ident())
        return allowed.is_set()
    executor.register_cleanup(close)
    owner_thread = executor.submit(threading.get_ident).result(timeout=5)
    gui = threading.get_ident()
    class Prompt:
        def __init__(self, *args):
            self.removed = False
        def SetOKLabel(self, label):
            assert threading.get_ident() == gui and label == "Retry close"
        def GetId(self):
            return 77
        def Bind(self, event, handler):
            self.handler = handler
        def ShowModal(self):
            assert executor.cleanup_pending and len(calls) == 3
            allowed.set()
            return 1
        def Destroy(self):
            self.removed = True
            self.handler(SimpleNamespace(GetId=lambda: 77, Skip=lambda: None))
    monkeypatch.setitem(sys.modules, "wx", SimpleNamespace(
        CallAfter=lambda callback: posted.put(callback), MessageDialog=Prompt,
        OK=1, CANCEL=2, CANCEL_DEFAULT=4, ICON_WARNING=8, EVT_WINDOW_DESTROY=9, ID_OK=1))
    frame = SimpleNamespace(executor=executor, cancel_event=threading.Event(), _closing=False,
        IsBeingDeleted=lambda: False,
        report=lambda value: notices.append((threading.get_ident(), value)),
        Close=lambda: observed.set())
    vetoes = []
    event = SimpleNamespace(CanVeto=lambda: True, Veto=lambda: vetoes.append(True))
    try:
        assert defer_worker_close(frame, event) is True
        posted.get(timeout=5)()
        assert executor.cleanup_pending and not observed.is_set()
        assert calls == [owner_thread] * 3
        assert defer_worker_close(frame, event) is True
        assert executor.release_future.result(timeout=5) is True
        while not observed.is_set():
            posted.get(timeout=5)()
        assert calls == [owner_thread] * 4
        assert len(vetoes) == 2 and frame.cancel_event.is_set()
        assert all(owner == gui for owner, _ in notices)
        assert defer_worker_close(frame, event) is False
    finally:
        allowed.set()
        executor.retry_cleanup()
        executor.shutdown(wait=True, cancel_futures=True)


def test_forced_destroy_does_not_claim_quiescence_or_block_the_native_event():
    from carr_library.ui.word_citations import defer_worker_close
    executor = DesktopExecutor()
    released = []
    executor.register_cleanup(lambda: released.append(threading.get_ident()) or True)
    frame = SimpleNamespace(executor=executor)
    event = SimpleNamespace(CanVeto=lambda: False,
        Veto=lambda: pytest.fail("A forced native Destroy cannot be vetoed."))
    try:
        assert defer_worker_close(frame, event) is False
        assert executor.has_owners and released == []
        executor.shutdown(wait=False, cancel_futures=True)
        assert executor.release_future.result(timeout=5) is True
        assert len(released) == 1
    finally:
        executor.shutdown(wait=True, cancel_futures=True)
