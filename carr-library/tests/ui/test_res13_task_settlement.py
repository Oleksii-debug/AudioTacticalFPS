"""Task-view source lifecycle regressions with a controlled host executor."""
import ast
import os
from pathlib import Path
from threading import Event
import threading
from types import SimpleNamespace as NS

import pytest


class ResourceCancelled(RuntimeError): pass
class ResourceTimeout(RuntimeError): pass
class ResourceConflict(RuntimeError): pass


@pytest.fixture
def view_factory(tmp_path):
    root = Path(__file__).resolve().parents[2]
    path = Path(os.environ.get('RES13_TASK_SOURCE', str(root / 'src/carr_library/ui/operations_dialog.py')))
    tree = ast.parse(path.read_text(encoding='utf-8'))
    funcs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))
             and n.name in {'_error_text', 'OperationsController'}]
    env = dict(Path=Path, threading=threading, ResourceCancelled=ResourceCancelled,
               ResourceTimeout=ResourceTimeout, ResourceConflict=ResourceConflict,
               _services=None, _dispatch=None)
    exec(compile(ast.Module(body=funcs, type_ignores=[]), str(path), 'exec'), env)

    def make(mode='queued'):
        frame = NS(library=NS(root=tmp_path), _closing=False, working=False, cancel_event=Event())
        events, changes, callbacks = [], [], []
        def host(title, operation, done, failed, **kwargs):
            callbacks.append((operation, done, failed))
            if mode == 'false': return False
            if mode == 'none': return None
            if mode in ('sync-error', 'sync-error-false'):
                failed(ResourceConflict('PRIVATE path'))
                return False if mode.endswith('false') else None
            if mode == 'exception': raise OSError('PRIVATE path')
            frame.working = True
            return True if mode == 'queued' else None
        frame.run_job = host
        view = env['OperationsController'](frame, changed=lambda focus=False: changes.append(focus),
                                          dispatch=lambda fn, token: events.append((fn, token)))
        return view, frame, events, changes, callbacks, env['_error_text']
    return make


@pytest.mark.parametrize('error,fragment', [
    (ResourceTimeout, 'coordinator is busy'), (ResourceConflict, 'conflict with active reservations'),
    (InterruptedError, 'was cancelled'), (ResourceCancelled, 'was cancelled'),
    (RuntimeError, 'could not complete'), (OSError, 'could not complete'),
    (ValueError, 'could not complete')])
@pytest.mark.parametrize('host_mode', ['queued', 'queued-none'])
@pytest.mark.parametrize('settle_first', [False, True])
def test_worker_error_category_survives_redacted_roundtrip(view_factory, error, fragment, host_mode, settle_first):
    view, frame, events, changes, callbacks, error_text = view_factory(host_mode)
    def work(): raise error('PRIVATE /library/file')
    assert view._job('Loading tasks and allowances', work, lambda result: pytest.fail('unexpected success'))
    operation, done, failed = callbacks[0]
    with pytest.raises(RuntimeError if error not in (InterruptedError, ResourceCancelled) else InterruptedError) as raised:
        operation()
    assert 'PRIVATE' not in str(raised.value) and fragment in str(raised.value)
    frame.working = False
    if settle_first:
        for fn, token in events: fn(token)
    failed(raised.value)
    if not settle_first:
        for fn, token in events: fn(token)
    assert fragment in view.status and 'PRIVATE' not in view.status
    assert not view.busy and view.operation_finished and view._token is None


@pytest.mark.parametrize('terminal', ['success', 'failure'])
@pytest.mark.parametrize('later', ['success', 'failure', 'settled'])
@pytest.mark.parametrize('settle_first', [False, True])
@pytest.mark.parametrize('host_mode', ['queued', 'queued-none'])
def test_terminal_is_consumed_once(view_factory, terminal, later, settle_first, host_mode):
    view, frame, events, changes, callbacks, _ = view_factory(host_mode)
    delivered = []
    assert view._job('job', lambda: 'durable', lambda value: delivered.append(value))
    token = view._token
    operation, done, failed = callbacks[0]
    value = operation()
    frame.working = False
    if settle_first:
        for fn, identity in events: fn(identity)
    if terminal == 'success': done(value)
    else: failed(ResourceTimeout('PRIVATE'))
    expected = list(delivered), list(changes), view.status
    if later == 'success': done('stale')
    elif later == 'failure': failed(ValueError('stale'))
    else: view._settled(token)
    assert (delivered, changes, view.status) == expected
    assert view._token is None and not view.busy


@pytest.mark.parametrize('mode', ['false', 'none', 'exception', 'sync-error', 'sync-error-false'])
@pytest.mark.parametrize('late', ['done', 'failed', 'work', 'settled'])
def test_refused_or_failed_start_rejects_late_callbacks(view_factory, mode, late):
    view, frame, events, changes, callbacks, _ = view_factory(mode)
    delivered = []
    assert view._job('job', lambda: delivered.append('executed'), delivered.append) is False
    before = list(changes), view.status
    operation, done, failed = callbacks[0]
    if late == 'done': done('late')
    elif late == 'failed': failed(ValueError('late'))
    elif late == 'work':
        with pytest.raises(InterruptedError): operation()
    else:
        for fn, token in events: fn(token)
    assert delivered == [] and (changes, view.status) == before
    assert view._token is None and not view.busy
    if mode.startswith('sync-error'): assert 'conflict with active reservations' in view.status


@pytest.mark.parametrize('mode', ['false', 'none', 'exception', 'sync-error', 'sync-error-false'])
def test_old_worker_cannot_execute_after_new_job_clears_stop(view_factory, mode):
    view, frame, events, changes, callbacks, _ = view_factory(mode)
    executed = []
    assert not view._job('old', lambda: executed.append('old'), lambda _: None)
    old_work = callbacks[0][0]
    def new_host(title, operation, done, failed, **kwargs):
        frame.working = True
        callbacks.append((operation, done, failed))
        return True
    frame.run_job = new_host
    assert view._job('new', lambda: executed.append('new'), lambda _: None)
    token = view._token
    with pytest.raises(InterruptedError): old_work()
    assert executed == [] and view._token is token and view.busy
    callbacks[-1][0]()
    assert executed == ['new']
