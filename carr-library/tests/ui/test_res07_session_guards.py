"""Synthetic event-order tests; no wx, physical keyboard or inference required."""
from collections import deque
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from carr_library.ui.transcription_dialog import TranscriptionSession


@pytest.fixture
def harness(tmp_path):
    queue, reports = deque(), []
    frame = SimpleNamespace(library=SimpleNamespace(root=tmp_path),
                            cancel_event=Event(), working=False,
                            operation_progress=SimpleNamespace(request_cancel=Mock()))
    def run_job(title, operation, *, done, failed, **options):
        frame.pending = operation, done, failed
        frame.working = True
        return True
    frame.run_job = run_job
    session = TranscriptionSession(frame, dispatch=lambda fn, *args: queue.append((fn, args)),
                                  changed=Mock(), report=reports.append, close=Mock(), request_stop=Mock())
    def pump():
        while queue:
            fn, args = queue.popleft()
            fn(*args)
    return session, frame, reports, pump


@pytest.mark.parametrize('first,second', [('done','done'), ('done','failed'), ('failed','done'), ('failed','failed')])
def test_terminal_callback_is_delivered_once(harness, first, second):
    s, f, reports, pump = harness
    complete = Mock()
    assert s.submit('Read', lambda: 'ok', complete, kind='verify')
    operation, done, failed = f.pending
    operation()
    pump()  # worker settles before the main frame callback
    f.working = False
    callbacks = {'done': lambda: done('ok'), 'failed': lambda: failed(ValueError('test error'))}
    callbacks[first]()
    snapshot = (complete.call_count, list(reports), s.changed.call_count)
    callbacks[second]()
    assert (complete.call_count, reports, s.changed.call_count) == snapshot
    assert complete.call_count == (first == 'done')


@pytest.mark.parametrize('decline', ['false', 'no-working'])
def test_refused_submission_cannot_publish_late_completion(harness, decline):
    s, f, reports, pump = harness
    real = f.run_job
    def reject(*args, **kwargs):
        real(*args, **kwargs)
        f.working = False
        return False if decline == 'false' else None
    f.run_job = reject
    work, complete = Mock(), Mock()
    assert not s.submit('Read', work, complete, kind='verify')
    operation, done, failed = f.pending
    snapshot = list(reports)
    done('late')
    failed(ValueError('late'))
    complete.assert_not_called()
    assert reports == snapshot
    assert not s.busy


@pytest.mark.parametrize('decline', ['false', 'no-working', 'exception'])
def test_refused_submission_cannot_execute_late_work(harness, decline):
    s, f, reports, pump = harness
    real = f.run_job
    def reject(*args, **kwargs):
        real(*args, **kwargs)
        f.working = False
        if decline == 'exception':
            raise RuntimeError('executor refused')
        return False if decline == 'false' else None
    f.run_job = reject
    work = Mock()
    assert not s.submit('Read', work, Mock(), kind='verify')
    with pytest.raises(InterruptedError):
        f.pending[0]()
    work.assert_not_called()
    pump()
    assert not s.busy


@pytest.mark.parametrize('cancel', ['local', 'global', 'close'])
def test_cancelled_before_worker_entry_never_invokes_operation(harness, cancel):
    s, f, reports, pump = harness
    work = Mock()
    assert s.submit('Read', work, Mock(), kind='verify')
    if cancel == 'local':
        s.stop()
    elif cancel == 'global':
        f.cancel_event.set()
    else:
        assert not s.request_close()
    with pytest.raises(InterruptedError):
        f.pending[0]()
    work.assert_not_called()
    pump()
    assert s.closed == (cancel == 'close')


def test_previous_worker_cannot_execute_under_new_generation(harness):
    s, f, reports, pump = harness
    first, second = Mock(), Mock()
    assert s.submit('First', first, Mock(), kind='verify')
    stale = f.pending[0]
    stale()
    pump()
    f.working = False
    f.pending[1]('ok')
    assert s.submit('Second', second, Mock(), kind='verify')
    with pytest.raises(InterruptedError):
        stale()
    first.assert_called_once()
    second.assert_not_called()
    pump()
    assert s.busy and not s.operation_finished


@pytest.mark.parametrize('action', ['stop', 'close'])
def test_no_stop_signal_after_worker_already_settled(harness, action):
    s, f, reports, pump = harness
    assert s.submit('Read', lambda: 'ok', Mock(), kind='run')
    f.pending[0]()
    pump()
    assert s.busy and s.operation_finished
    if action == 'stop':
        s.stop()
    else:
        assert s.request_close()
    s.request_stop.assert_not_called()
    f.operation_progress.request_cancel.assert_not_called()


def test_close_after_stop_does_not_send_duplicate_stop(harness):
    s, f, reports, pump = harness
    assert s.submit('Read', Mock(), Mock(), kind='run')
    s.stop()
    assert not s.request_close()
    s.request_stop.assert_called_once()
    f.operation_progress.request_cancel.assert_called_once()


def test_stop_error_remains_in_visible_status(harness):
    s, f, reports, pump = harness
    assert s.submit('Read', Mock(), Mock(), kind='run')
    s.request_stop.side_effect = ValueError('worker flag unavailable')
    s.stop()
    assert s.cancel.is_set()
    f.operation_progress.request_cancel.assert_called_once()
    assert 'worker flag unavailable' in reports[-1]
    assert 'waiting' in reports[-1]


def test_completed_result_still_delivered_when_stop_arrives_after_worker_settles(harness):
    s, f, reports, pump = harness
    complete = Mock()
    assert s.submit('Read', lambda: 'verified', complete, kind='run')
    value = f.pending[0]()
    pump()
    s.stop()
    f.working = False
    f.pending[1](value)
    complete.assert_called_once_with('verified')


@pytest.mark.parametrize('phase', ['controls', 'status'])
@pytest.mark.parametrize('action', ['stop', 'close', 'library', 'shared'])
def test_reentrant_admission_retires_before_dispatch(harness, phase, action):
    s, f, reports, pump = harness
    work, complete = Mock(), Mock()
    def retire():
        if action == 'stop':
            s.stop()
        elif action == 'close':
            assert not s.request_close()
        elif action == 'library':
            f.library = SimpleNamespace(root=f.library.root)
        else:
            f.working = True

    if phase == 'controls':
        def changed():
            if s.changed.call_count == 1:
                retire()
        s.changed.side_effect = changed
    else:
        s.announce_admission = True
        def report(message):
            reports.append(message)
            if message == 'First':
                retire()
        s.report = report
    assert not s.submit('First', work, complete, kind='verify')
    assert not hasattr(f, 'pending')
    assert not s.busy and s.operation_finished
    assert s.closed == (action in ('close', 'library'))
    work.assert_not_called()
    complete.assert_not_called()
    if not s.closed:
        assert 'did not start' in reports[-1]
        f.working = False
        assert s.submit('Retry', work, complete, kind='verify')
        value = f.pending[0]()
        pump()
        f.working = False
        f.pending[1](value)
        complete.assert_called_once_with(value)


@pytest.mark.parametrize('outcome', ['success', 'error'])
@pytest.mark.parametrize('action', ['new', 'close', 'library'])
def test_reentrant_settlement_never_delivers_retired_result(harness, outcome, action):
    s, f, reports, pump = harness
    first, second = Mock(), Mock()
    s.announce_admission = True
    assert s.submit('First', lambda: 'old', first, kind='verify')
    operation, done, failed = f.pending
    operation()
    pump()
    f.working = False
    def changed():
        if s.changed.call_count != 2:
            return
        if action == 'new':
            assert s.submit('Second', lambda: 'new', second, kind='verify')
        elif action == 'close':
            assert s.request_close()
        else:
            f.library = SimpleNamespace(root=f.library.root)
    s.changed.side_effect = changed
    if outcome == 'success':
        done('old')
    else:
        failed(ValueError('old failure'))
    first.assert_not_called()
    assert 'old failure' not in reports
    if action == 'new':
        assert s.busy and reports[-1] == 'Second'
        value = f.pending[0]()
        pump()
        f.working = False
        f.pending[1](value)
        second.assert_called_once_with('new')
    else:
        assert s.closed and not s.busy


def test_reentrant_refusal_preserves_new_generation(harness):
    s, f, reports, pump = harness
    normal = f.run_job
    f.run_job = Mock(return_value=False)
    s.announce_admission = True
    second = Mock()
    def changed():
        if s.changed.call_count == 2:
            f.run_job = normal
            assert s.submit('Second', lambda: 'new', second, kind='verify')
    s.changed.side_effect = changed
    assert not s.submit('First', Mock(), Mock(), kind='verify')
    assert s.busy and reports[-1] == 'Second'
    value = f.pending[0]()
    pump()
    f.working = False
    f.pending[1](value)
    second.assert_called_once_with('new')
