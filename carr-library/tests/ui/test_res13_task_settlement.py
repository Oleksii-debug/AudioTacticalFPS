"""Task-window terminal delivery and worker admission use one request token."""
from threading import Event
from types import SimpleNamespace
import pytest
from carr_library.ui.operations_dialog import OperationsController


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
