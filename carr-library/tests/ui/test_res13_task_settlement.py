"""Task-window terminal delivery and worker admission use one request token."""
from threading import Event
from types import SimpleNamespace
import pytest
from carr_library.ui.operations_dialog import OperationsController
from carr_library.operations.models import ResourceTimeout


class Controller(OperationsController):
    """Control only host delivery; run the product's actual settlement methods."""
    def __init__(self):
        self.closed = self.busy = self.close_pending = self.operation_finished = False
        self._token = None
        self._stop = Event()
        self.status = 'initial'
        self.changes = []
        self.pending = []
        self.calls = []
        self.valid = True
        self.admit = True
        self.frame = SimpleNamespace(working=False, run_job=self.run_job)

    def current(self):
        return self.valid and not self.closed

    def guard(self):
        if not self.current():
            raise InterruptedError('changed')

    def cancelled(self):
        return self._stop.is_set() or not self.current()

    def report(self, text, *, focus=False):
        self.status = text
        self.changed(focus)

    def changed(self, focus):
        self.changes.append(focus)

    def dispatch(self, f, *a):
        f(*a)

    def run_job(self, title, work, done, failed, **kwargs):
        self.pending.append((work, done, failed))
        self.frame.working = self.admit
        return self.admit

    def request(self):
        return self._job('Request', lambda: self.calls.append('work') or 'ok',
                         lambda result: self.calls.append(result))


@pytest.mark.parametrize('first', ['done', 'failed'])
@pytest.mark.parametrize('second', ['done', 'failed'])
def test_duplicate_terminal(first, second):
    c = Controller()
    assert c.request()
    work, done, failed = c.pending[0]
    result = work()
    c.frame.working = False

    def deliver(kind):
        done(result) if kind == 'done' else failed(RuntimeError('private'))

    deliver(first)
    snapshot = (c.status, list(c.changes), list(c.calls))
    deliver(second)
    assert (c.status, c.changes, c.calls) == snapshot


@pytest.mark.parametrize('terminal', ['done', 'failed'])
def test_refused_callback_is_stale(terminal):
    c = Controller()
    c.admit = False
    assert not c.request()
    _, done, failed = c.pending[0]
    snapshot = (c.status, list(c.changes), list(c.calls))
    done('late') if terminal == 'done' else failed(RuntimeError('late'))
    assert (c.status, c.changes, c.calls) == snapshot


@pytest.mark.parametrize('reason', ['close', 'changed'])
def test_independent_settlement_is_single(reason):
    c = Controller()
    assert c.request()
    _, done, failed = c.pending[0]
    if reason == 'close':
        c.close_pending = True
    else:
        c.valid = False
    c._settled(c._token)
    snapshot = (c.status, list(c.changes), list(c.calls))
    done('late')
    failed(RuntimeError('late'))
    assert (c.status, c.changes, c.calls) == snapshot
    assert c.close_pending and not c.busy


def test_refused_worker_cannot_run_after_new_admission():
    c = Controller()
    c.admit = False
    assert not c.request()
    stale = c.pending[0][0]
    c.admit = True
    assert c.request()
    with pytest.raises(InterruptedError):
        stale()
    assert c.calls == [] and c.busy
    work, done, _ = c.pending[1]
    result = work()
    c.frame.working = False
    done(result)
    assert c.calls == ['work', 'ok'] and not c.busy


def test_normal_worker_settles_before_callback():
    c = Controller()
    assert c.request()
    work, done, _ = c.pending[0]
    result = work()
    assert c.operation_finished and c.busy
    c.frame.working = False
    done(result)
    assert c.calls == ['work', 'ok'] and not c.busy


def test_refused_old_request_cannot_cancel_reentrant_successor():
    c = Controller()
    def first_host(title, work, done, failed, **kwargs):
        c.frame.working = False
        done('first')
        c.frame.run_job = c.run_job
        assert c.request()
        return False
    c.frame.run_job = first_host
    assert not c.request()
    assert c.busy and not c._stop.is_set()
    work, done, _ = c.pending[0]
    assert c.calls == ['first']
    result = work()
    c.frame.working = False
    done(result)
    assert c.calls == ['first', 'work', 'ok'] and not c.busy


# Carry the original #752 presentation regressions into the real current module.
@pytest.fixture
def view_factory(tmp_path):
    def make(mode='queued'):
        frame = SimpleNamespace(library=SimpleNamespace(root=tmp_path), _closing=False,
                                working=False, cancel_event=Event())
        events, changes, callbacks = [], [], []
        def host(title, operation, done, failed, **kwargs):
            callbacks.append((operation, done, failed))
            frame.working = True
            return True if mode == 'queued' else None
        frame.run_job = host
        view = OperationsController(frame, changed=lambda focus=False: changes.append(focus),
                                    dispatch=lambda fn, token: events.append((fn, token)))
        return view, frame, events, changes, callbacks
    return make


@pytest.mark.parametrize('error', [RuntimeError, ValueError, ReferenceError])
@pytest.mark.parametrize('host_mode', ['queued', 'queued-none'])
def test_failed_start_presentation_releases_token(view_factory, error, host_mode):
    view, frame, events, changes, callbacks = view_factory(host_mode)
    executed = []
    def dead_observer(focus=False):
        raise error('PRIVATE native presentation')
    view.changed = dead_observer
    assert view._job('first', lambda: executed.append('first'), lambda _: None) is False
    assert callbacks == [] and executed == [] and not view.busy
    assert view.operation_finished and view._token is None and view._stop.is_set()
    assert view.status == 'The task-view request did not start.'
    view.changed = lambda focus=False: changes.append(focus)
    assert view._job('second', lambda: executed.append('second'), lambda _: None)
    callbacks[-1][0]()
    assert executed == ['second']


@pytest.mark.parametrize('action', ['close', 'dispose', 'library', 'frame-close'])
@pytest.mark.parametrize('host_mode', ['queued', 'queued-none'])
def test_start_observer_cannot_admit_work_after_view_changes(view_factory, action, host_mode):
    view, frame, events, changes, callbacks = view_factory(host_mode)
    executed = []
    def close_once(focus=False):
        view.changed = lambda focus=False: changes.append(focus)
        if action == 'close': view.close()
        elif action == 'dispose': view.dispose()
        elif action == 'library': frame.library = SimpleNamespace(root=frame.library.root / 'other')
        else: frame._closing = True
    view.changed = close_once
    assert view._job('job', lambda: executed.append('unsafe'), lambda _: None) is False
    assert callbacks == [] and executed == []
    assert view._token is None and not view.busy and view.operation_finished
    assert view._stop.is_set() and view.close_pending


@pytest.mark.parametrize('error', [RuntimeError, ValueError, ReferenceError])
@pytest.mark.parametrize('terminal', ['success', 'failure', 'done-error'])
@pytest.mark.parametrize('settle_first', [False, True])
@pytest.mark.parametrize('host_mode', ['queued', 'queued-none'])
def test_terminal_observer_failure_does_not_change_receipt(view_factory, error, terminal, settle_first, host_mode):
    view, frame, events, changes, callbacks = view_factory(host_mode)
    received = []
    def accept(value):
        received.append(value)
        if terminal == 'done-error': raise ValueError('PRIVATE observer')
        view.status = 'Durable result received.'
    assert view._job('job', lambda: 'receipt', accept)
    operation, done, failed = callbacks[0]
    result = operation()
    frame.working = False
    def dead_observer(focus=False):
        raise error('PRIVATE presentation')
    view.changed = dead_observer
    if settle_first:
        for fn, token in events: fn(token)
    if terminal == 'failure': failed(ResourceTimeout('PRIVATE'))
    else: done(result)
    if not settle_first:
        for fn, token in events: fn(token)
    assert received == ([] if terminal == 'failure' else ['receipt'])
    expected = {'success': 'Durable result received.', 'failure': 'The resource coordinator is busy.',
                'done-error': 'The request returned; refresh'}[terminal]
    assert view.status.startswith(expected) and 'PRIVATE' not in view.status
    assert view._token is None and not view.busy and view.operation_finished
    view.changed = lambda focus=False: changes.append(focus)
    assert view._job('next', lambda: 'next', received.append)


@pytest.mark.parametrize('reason', ['close', 'stale'])
@pytest.mark.parametrize('error', [RuntimeError, ValueError, ReferenceError])
@pytest.mark.parametrize('settle_first', [False, True])
def test_closure_settlement_survives_observer_failure(view_factory, reason, error, settle_first):
    view, frame, events, changes, callbacks = view_factory()
    received = []
    assert view._job('job', lambda: 'receipt', received.append)
    operation, done, failed = callbacks[0]
    value = operation()
    if reason == 'close': assert not view.close()
    else: frame.library = SimpleNamespace(root=frame.library.root / 'other')
    frame.working = False
    def dead_observer(focus=False):
        raise error('PRIVATE presentation')
    view.changed = dead_observer
    if settle_first:
        for fn, token in events: fn(token)
    done(value)
    if not settle_first:
        for fn, token in events: fn(token)
    assert received == [] and view.close_pending and not view.busy
    assert view.operation_finished and view._token is None
    assert view.close()


@pytest.mark.parametrize('mode', ['queued', 'queued-none'])
def test_closed_request_does_not_reopen(view_factory, mode):
    view, frame, events, changes, callbacks = view_factory(mode)
    assert view.close()
    assert view._job('job', lambda: 'receipt', lambda _: None) is False
    assert callbacks == [] and view._stop.is_set()
