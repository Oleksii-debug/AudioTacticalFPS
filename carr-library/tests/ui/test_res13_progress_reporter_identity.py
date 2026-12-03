"""Deterministic interleavings at native progress observer boundaries."""
from contextlib import contextmanager
from types import SimpleNamespace
import pytest
from carr_library.ui import operation_progress as op


class Reporter:
    def __init__(self, identity, state='running'):
        self.identity = identity
        self.state = state
        self.calls = []
        self.on_identity = self.on_event = None

    @property
    def operation_id(self):
        if self.on_identity:
            callback, self.on_identity = self.on_identity, None
            callback()
        return self.identity

    @property
    def event(self):
        if self.on_event:
            callback, self.on_event = self.on_event, None
            callback()
        return SimpleNamespace(terminal=self.state in ('failed', 'complete', 'cancelled'),
                               state=self.state, unit='items', total=10)

    def record(self, action, *args, **kwargs):
        self.calls.append((action, args, kwargs))
        return self.identity

    def update(self, **kw): return self.record('update', **kw)
    def fail(self, error): return self.record('fail', error)
    def cancel(self, message): return self.record('cancel', message)
    def pause(self, message): return self.record('pause', message)
    def resume(self): return self.record('resume')
    def finish_result(self, result, **kw): return self.record('finish', result, **kw)

    @contextmanager
    def bind(self):
        self.record('bind')
        yield self


def presenter(state='running'):
    p = object.__new__(op.OperationProgress)
    p.library = object()
    p.frame = SimpleNamespace(library=p.library)
    p.closed = False
    p.reporter = Reporter('old', state)
    return p


ACTIONS = ('update', 'finish_result', 'fail', 'cancel', 'pause', 'resume', 'succeed', 'bind')


def invoke(p, action, token):
    if action == 'bind':
        with p.bind(token) as result:
            return result
    if action == 'update':
        return p.update(3, total=12, phase='phase', message='message', unit='items', token=token)
    if action == 'finish_result':
        return p.finish_result({'state': 'complete'}, cancelled=True, token=token)
    if action == 'fail':
        return p.fail('failure', token=token)
    return getattr(p, action)(token=token)


@pytest.fixture(autouse=True)
def receipt_boundary(monkeypatch):
    monkeypatch.setattr(op, 'finish_result', lambda reporter, result, **kw: reporter.finish_result(result, **kw))


@pytest.mark.parametrize('action,at', [(action, at) for action in ACTIONS
                                       for at in ('identity', 'event')
                                       if (action, at) != ('bind', 'event')])
@pytest.mark.parametrize('change', ['operation', 'library', 'clear', 'close'])
def test_admitted_observer_never_mutates_replacement(action, change, at):
    p = presenter('paused' if action == 'resume' else 'running')
    old = p.reporter
    new = Reporter('new', old.state)
    def switch():
        if change == 'library':
            p.library = p.frame.library = object()
        if change == 'close':
            p.closed = True
        p.reporter = None if change == 'clear' else new
    setattr(old, 'on_' + at, switch)
    result = invoke(p, action, 'old')
    assert not new.calls
    assert len(old.calls) == 1
    assert result is old if action == 'bind' else result == 'old'
    if action == 'update':
        assert old.calls[0][2]['total_changed_reason']
        assert old.calls[0][2]['total'] == 12


@pytest.mark.parametrize('action', ACTIONS)
@pytest.mark.parametrize('invalid', ['token', 'scope', 'closed', 'missing'])
def test_already_stale_observer_is_rejected(action, invalid):
    p = presenter('paused' if action == 'resume' else 'running')
    old = p.reporter
    if invalid == 'scope': p.frame.library = object()
    if invalid == 'closed': p.closed = True
    if invalid == 'missing': p.reporter = None
    assert invoke(p, action, 'other' if invalid == 'token' else 'old') is None
    assert not old.calls


@pytest.mark.parametrize('action', ACTIONS)
@pytest.mark.parametrize('token', ['old', None])
def test_valid_observer_keeps_existing_route(action, token):
    p = presenter('paused' if action == 'resume' else 'running')
    old = p.reporter
    result = invoke(p, action, token)
    assert len(old.calls) == 1
    assert result is old if action == 'bind' else result == 'old'


@pytest.mark.parametrize('change', ['replace', 'clear', 'close'])
def test_cancel_request_does_not_target_new_reporter(change):
    p = presenter()
    old = p.reporter
    new = Reporter('new')
    def switch():
        p.reporter = None if change == 'clear' else new
        if change == 'close': p.closed = True
    old.on_event = switch
    p.request_cancel()
    assert not new.calls and len(old.calls) == 1
    assert old.calls[0][2]['phase'].startswith('Stopping;')


@pytest.mark.parametrize('token', ['old', None])
def test_bind_never_reads_progress_event(token):
    p = presenter()
    old = p.reporter
    def forbidden():
        pytest.fail('bind unexpectedly reads the progress event')
    old.on_event = forbidden
    assert invoke(p, 'bind', token) is old
    assert old.calls == [('bind', (), {})]
    assert old.on_event is forbidden
