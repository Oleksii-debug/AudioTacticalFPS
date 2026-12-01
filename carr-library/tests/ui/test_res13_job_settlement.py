"""Headless terminal-event regressions; no native accessibility claims."""
from concurrent.futures import Future

import pytest

from test_res13_job_control_state import frame, setup


@pytest.mark.parametrize('mask', range(16))
@pytest.mark.parametrize('outcome', ['success', 'failure', 'cancelled'])
@pytest.mark.parametrize('progress', [False, True])
def test_library_replacement_releases_only_active_job(frame, mask, outcome, progress):
    value, queued, future, reports, done, failed = frame
    menus, enabled = setup(value, mask, progress)
    value.run_job('Job', lambda: 'old', done.append, failed.append)
    value.library = object()
    if progress:
        calls = []
        value.operation_progress.finish_result = lambda *a, **k: calls.append('finish')
        value.operation_progress.fail = lambda *a, **k: calls.append('fail')
        value.operation_progress.cancel = lambda *a, **k: calls.append('cancel')
    before = reports[:]
    settle(future, outcome)
    callback = queued.pop()
    callback()
    assert not value.working and not value.busy
    assert value._job_control_state is None
    assert value.menu_bar.enabled == dict(zip(menus, enabled))
    assert value.choice.enabled == enabled[0] and value.book.enabled == enabled[2]
    assert not value.cancel_button.enabled
    assert reports == before and not done and not failed
    if progress:
        assert calls == []
    second = Future()
    value.executor.submit = lambda operation: second
    value.run_job('New', lambda: 'new', done.append, failed.append)
    callback()
    assert value.working and not done and not failed
    second.set_result('new')
    queued.pop()()
    assert not value.working and done == ['new'] and not failed


def settle(future, outcome):
    if outcome == 'success':
        future.set_result('result')
    elif outcome == 'cancelled':
        future.set_exception(InterruptedError('stopped'))
    else:
        future.set_exception(OSError('failed'))


@pytest.mark.parametrize('mask', range(16))
@pytest.mark.parametrize('outcome', ['success', 'failure', 'cancelled'])
@pytest.mark.parametrize('failure_site', ['menu_lookup', 'menu_enable', 'bar_count'])
def test_destroyed_native_menu_does_not_mask_terminal_result(frame, mask, outcome, failure_site):
    value, queued, future, reports, done, failed = frame
    menus, enabled = setup(value, mask, False)
    value.run_job('Job', lambda: 'result', done.append, failed.append)
    bar = value.menu_bar
    lookup, enable, count = bar.GetMenu, bar.EnableTop, bar.GetMenuCount
    def get_menu(i):
        if i == 1:
            raise RuntimeError('native menu destroyed')
        return lookup(i)
    def enable_menu(i, state):
        if i == 1:
            raise RuntimeError('native menu destroyed')
        return enable(i, state)
    def get_count():
        raise RuntimeError('native bar destroyed')
    if failure_site == 'menu_lookup':
        bar.GetMenu = get_menu
    elif failure_site == 'menu_enable':
        bar.EnableTop = enable_menu
    else:
        bar.GetMenuCount = get_count
    settle(future, outcome)
    queued.pop()()
    assert not value.working and not value.busy
    assert value.choice.enabled == enabled[0] and value.book.enabled == enabled[2]
    assert not value.cancel_button.enabled
    if failure_site != 'bar_count':
        for i in (0, 2, 3):
            assert bar.enabled[menus[i]] == enabled[i]
    if outcome == 'success':
        assert done == ['result'] and not failed
    else:
        assert not done and failed == [future.exception()]


def test_submission_failure_preserves_original_exception_when_menu_destroyed(frame):
    value, _, _, _, done, failed = frame
    menus, enabled = setup(value, 15, False)
    error = OSError('executor rejected')
    def submit(operation):
        def destroyed():
            raise RuntimeError('native menu bar destroyed')
        value.menu_bar.GetMenuCount = destroyed
        raise error
    value.executor.submit = submit
    assert value.run_job('Job', lambda: None, done.append, failed.append) is None
    assert not value.working and not value.busy and failed == [error] and not done


def test_cancel_state_captured_before_controls_release(frame):
    value, queued, future, _, done, failed = frame
    setup(value, 15, True)
    observed = []
    value.operation_progress.finish_result = lambda result, **kw: observed.append(kw['cancelled'])
    value.run_job('Job', lambda: 'result', done.append, failed.append)
    value.cancel_event.set()
    # Model a synchronous native observer changing cancellation state during restore.
    disable = value.cancel_button.Disable
    def changed():
        disable()
        value.cancel_event.clear()
    value.cancel_button.Disable = changed
    future.set_result('result')
    queued.pop()()
    assert observed == [True] and done == ['result'] and not failed
