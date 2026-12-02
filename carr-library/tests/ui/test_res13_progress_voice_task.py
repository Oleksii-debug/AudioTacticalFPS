"""Exercise the actual queued voice-task method with deterministic Futures."""
from concurrent.futures import Future
from threading import Event
from types import SimpleNamespace

import pytest
from carr_library.ui import operation_progress as op


class Executor:
    def __init__(self): self.queued = []
    def submit(self, callback):
        future = Future()
        self.queued.append((callback, future))
        return future
    def run(self):
        callback, future = self.queued.pop(0)
        if future.set_running_or_notify_cancel():
            try:
                value = callback()
            except BaseException as exc:
                future.set_exception(exc)
            else:
                future.set_result(value)


class Harness:
    voice_task = op.OperationProgress.voice_task

    def __init__(self):
        self.closed = False
        self.library = object()
        self.frame = SimpleNamespace(library=self.library, _closing=False)
        self._voice_cancel = Event()
        self._voice_executor = Executor()
        self.now = 10
        self.clock = lambda: self.now
        self.queue = []
        self.wx = SimpleNamespace(CallAfter=self.queue.append)
        self.active = True
        self.invocations, self.done, self.failed = [], [], []

    @property
    def scope_current(self):
        return not self.closed and self.library is self.frame.library

    def action(self, cancelled):
        self.invocations.append(cancelled())
        return 'voice'

    def start(self):
        return self.voice_task(self.action, self.done.append, self.failed.append, alive=lambda: self.active)

    def deliver(self):
        while self.queue:
            self.queue.pop(0)()


@pytest.mark.parametrize('state', ['closed', 'closing', 'scope', 'inactive'])
@pytest.mark.parametrize('executor_exists', [True, False])
def test_dead_context_does_not_allocate_or_submit(monkeypatch, state, executor_exists):
    h = Harness()
    if state == 'closed': h.closed = True
    elif state == 'closing': h.frame._closing = True
    elif state == 'scope': h.frame.library = object()
    elif state == 'inactive': h.active = False
    existing = h._voice_executor
    if not executor_exists: h._voice_executor = None
    allocations = []
    monkeypatch.setattr(op, 'ThreadPoolExecutor', lambda **kw: allocations.append(kw) or Executor())
    with pytest.raises(ValueError):
        h.start()
    assert not allocations and not existing.queued
    assert h._voice_executor is (existing if executor_exists else None)


@pytest.mark.parametrize('reason', ['local-stop', 'root-stop', 'deadline', 'past-deadline'])
def test_cancelled_queued_request_never_calls_discovery(reason):
    h = Harness()
    future = h.start()
    if reason == 'local-stop': future.cancel_operation()
    elif reason == 'root-stop': h._voice_cancel.set()
    elif reason == 'deadline': h.now = 30
    elif reason == 'past-deadline': h.now = 31
    h._voice_executor.run()
    h.deliver()
    assert not h.invocations and not h.done
    if reason.endswith('deadline'):
        assert len(h.failed) == 1 and isinstance(h.failed[0], TimeoutError)
    else:
        assert not h.failed and isinstance(future.exception(), InterruptedError)


@pytest.mark.parametrize('state', ['closed', 'closing', 'scope', 'inactive', 'local-stop', 'root-stop'])
@pytest.mark.parametrize('outcome', ['success', 'failure'])
def test_queued_ui_callback_is_suppressed_after_context_ends(state, outcome):
    h = Harness()
    if outcome == 'failure':
        def fail(cancelled): raise OSError('synthetic discovery error')
        h.action = fail
    future = h.start()
    h._voice_executor.run()
    assert len(h.queue) == 1
    if state == 'closed': h.closed = True
    elif state == 'closing': h.frame._closing = True
    elif state == 'scope': h.frame.library = object()
    elif state == 'inactive': h.active = False
    elif state == 'local-stop': future.cancel_operation()
    elif state == 'root-stop': h._voice_cancel.set()
    h.deliver()
    assert not h.done and not h.failed


@pytest.mark.parametrize('when', [10, 29.999, 30, 31])
@pytest.mark.parametrize('outcome', ['success', 'failure'])
def test_deadline_is_checked_at_ui_delivery(when, outcome):
    h = Harness()
    if outcome == 'failure':
        def fail(cancelled): raise OSError('synthetic discovery error')
        h.action = fail
    h.start()
    h._voice_executor.run()
    h.now = when
    h.deliver()
    if when >= 30 and outcome == 'success':
        assert not h.done and len(h.failed) == 1 and isinstance(h.failed[0], TimeoutError)
    elif outcome == 'success':
        assert h.done == ['voice'] and not h.failed
    else:
        assert not h.done and len(h.failed) == 1 and isinstance(h.failed[0], OSError)


def test_future_cancel_before_start_is_silent_when_local_cancel_requested():
    h = Harness()
    future = h.start()
    future.cancel_operation()
    assert future.cancel()
    h._voice_executor.run()
    h.deliver()
    assert not h.invocations and not h.done and not h.failed


def test_successful_request_is_delivered_once_to_ui_queue():
    h = Harness()
    future = h.start()
    assert not h.done and not future.done()
    h._voice_executor.run()
    assert h.invocations == [False] and not h.done and future.result() == 'voice'
    h.deliver()
    assert h.done == ['voice'] and not h.failed
