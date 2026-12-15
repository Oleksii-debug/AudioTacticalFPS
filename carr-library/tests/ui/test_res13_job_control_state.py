"""Headless exact DesktopFrame methods; no physical Windows or NVDA evidence."""
import ast
from concurrent.futures import Future
from contextlib import nullcontext
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest


class Control:
    def __init__(self, enabled, parent=None):
        self.enabled = enabled
        self.parent = parent

    def IsEnabled(self):
        return self.enabled and (self.parent is None or self.parent.IsEnabled())

    def IsThisEnabled(self):
        return self.enabled

    def Enable(self):
        self.enabled = True

    def Disable(self):
        self.enabled = False


class Bar:
    def __init__(self, menus, enabled):
        self.menus = list(menus)
        self.enabled = dict(zip(menus, enabled))

    def GetMenuCount(self):
        return len(self.menus)

    def GetMenu(self, index):
        return self.menus[index]

    def IsEnabledTop(self, index):
        return self.enabled[self.menus[index]]

    def EnableTop(self, index, enabled):
        self.enabled[self.menus[index]] = enabled

    def FindMenu(self, label):
        return 1


@pytest.fixture
def frame(monkeypatch):
    import carr_library.ui
    source = Path(carr_library.ui.__file__).parent / 'desktop_app.py' if carr_library.ui.__file__ else Path(next(iter(carr_library.ui.__path__))) / 'desktop_app.py'
    parsed = ast.parse(source.read_text(encoding='utf-8'))
    desktop = next(n for n in parsed.body if isinstance(n, ast.ClassDef) and n.name == 'DesktopFrame')
    queued = []
    env = dict(__package__='carr_library.ui', wx=SimpleNamespace(CallAfter=queued.append))
    desktop.bases, desktop.keywords = [], []
    desktop.body = [n for n in desktop.body if isinstance(n, ast.FunctionDef)
                    and n.name in {'run_job', '_finish_job_controls'}]
    exec(compile(ast.Module(body=[desktop], type_ignores=[]), str(source), 'exec'), env)
    value = env['DesktopFrame']()
    value.working = value.busy = value._closing = False
    value.cancel_event = Event()
    value.library = object()
    reports, done, failed = [], [], []
    value.report = reports.append
    future = Future()
    value.executor = SimpleNamespace(submit=lambda operation: future)
    return value, queued, future, reports, done, failed


def setup(value, mask, progress):
    menus = tuple(object() for _ in range(4))
    enabled = tuple(bool(mask & (1 << i)) for i in range(4))
    value.menu_bar = Bar(menus, enabled)
    value._canonical_menu_labels = tuple((m, title, ()) for m, title in zip(menus, ('&Library', '&Help', '&Research', '&Audio')))
    value._help_menu_index = 1  # stale after a reorder
    value.choice = Control(enabled[0])
    value.book = Control(enabled[2])
    value.cancel_button = Control(False)
    if progress:
        value.operation_progress = SimpleNamespace(
            start=lambda *a, **k: SimpleNamespace(token='job'), bind=lambda token: nullcontext(),
            finish_result=lambda *a, **k: SimpleNamespace(text='Complete'),
            tick=lambda: None, fail=lambda *a, **k: None, cancel=lambda *a, **k: None)
    return menus, enabled


@pytest.mark.parametrize('mask', range(16))
@pytest.mark.parametrize('order', [(0, 1, 2, 3), (1, 0, 2, 3), (3, 2, 0, 1), (2, 3, 1, 0)])
@pytest.mark.parametrize('progress', [False, True])
@pytest.mark.parametrize('outcome', ['success', 'failure'])
def test_job_preserves_enabled_state_by_native_identity(frame, mask, order, progress, outcome):
    value, queued, future, reports, done, failed = frame
    menus, enabled = setup(value, mask, progress)
    value.menu_bar.menus = [menus[i] for i in order]
    value.run_job('Job', lambda: 'result', done.append, failed.append)
    assert value.working and value.busy
    assert not value.choice.enabled and not value.book.enabled and value.cancel_button.enabled
    assert value.menu_bar.enabled == {m: progress and i == 1 and enabled[i] for i, m in enumerate(menus)}
    value.menu_bar.menus.reverse()
    if outcome == 'success':
        future.set_result('result')
    else:
        error = OSError('synthetic failure')
        future.set_exception(error)
    queued.pop()()
    assert not value.working and not value.busy
    assert value.menu_bar.enabled == dict(zip(menus, enabled))
    assert value.choice.enabled == enabled[0] and value.book.enabled == enabled[2]
    assert not value.cancel_button.enabled
    assert done == (['result'] if outcome == 'success' else [])
    assert failed == ([error] if outcome == 'failure' else [])


def test_replaced_menu_and_control_are_not_enabled_by_old_job(frame):
    value, queued, future, _, done, failed = frame
    menus, enabled = setup(value, 15, False)
    value.run_job('Job', lambda: 'result', done.append, failed.append)
    new_menu = object()
    value.menu_bar.menus[0] = new_menu
    value.menu_bar.enabled[new_menu] = False
    value.book = Control(False)
    future.set_result('result')
    queued.pop()()
    assert not value.menu_bar.enabled[new_menu] and not value.book.enabled
    assert done == ['result']


def test_duplicate_terminal_event_cannot_settle_next_job(frame):
    value, queued, future, _, done, failed = frame
    setup(value, 15, False)
    value.run_job('First', lambda: 'first', done.append, failed.append)
    future.set_result('first')
    callback = queued.pop()
    callback()
    second = Future()
    value.executor.submit = lambda operation: second
    value.run_job('Second', lambda: 'second', done.append, failed.append)
    callback()
    assert value.working and done == ['first']
    second.set_result('second')
    queued.pop()()
    assert not value.working and done == ['first', 'second']


def test_submit_error_restores_disabled_controls_and_menu(frame):
    value, _, _, _, done, failed = frame
    menus, enabled = setup(value, 2, True)
    error = RuntimeError('executor unavailable')
    def reject(operation):
        raise error
    value.executor.submit = reject
    value.run_job('Job', lambda: None, done.append, failed.append)
    assert not value.working and not value.busy
    assert value.menu_bar.enabled == dict(zip(menus, enabled))
    assert not value.choice.enabled and not value.book.enabled and not value.cancel_button.enabled
    assert failed == [error] and not done


@pytest.mark.parametrize('mask', [0, 1, 4, 5])
@pytest.mark.parametrize('outcome', ['success', 'failure', 'submit_error'])
def test_modal_parent_does_not_latch_intrinsically_enabled_controls(frame, mask, outcome):
    value, queued, future, _, done, failed = frame
    menus, enabled = setup(value, mask, True)
    modal_owner = Control(False)
    controls = (value.choice, value.book, value.cancel_button)
    for control in controls:
        control.parent = modal_owner
    note = Control(True, parent=value.book)
    original = (enabled[0], enabled[2], False)
    assert tuple(control.IsThisEnabled() for control in controls) == original
    assert not any(control.IsEnabled() for control in controls)
    assert note.IsThisEnabled() and not note.IsEnabled()

    error = OSError('synthetic modal job failure')
    if outcome == 'submit_error':
        def reject(operation):
            raise error
        value.executor.submit = reject
    value.run_job('Modal job', lambda: 'result', done.append, failed.append)
    if outcome == 'submit_error':
        assert not queued
    else:
        assert value.working and value.busy
        assert not value.choice.IsThisEnabled() and not value.book.IsThisEnabled()
        assert value.cancel_button.IsThisEnabled()
        if outcome == 'success':
            future.set_result('result')
        else:
            future.set_exception(error)
        queued.pop()()

    # Finishing the job must restore each own flag while the modal ancestor
    # remains disabled. A previously disabled control must stay disabled.
    assert not value.working and not value.busy
    assert not modal_owner.IsThisEnabled()
    assert tuple(control.IsThisEnabled() for control in controls) == original
    assert not any(control.IsEnabled() for control in controls)
    assert value.menu_bar.enabled == dict(zip(menus, enabled))
    assert done == (['result'] if outcome == 'success' else [])
    assert failed == ([] if outcome == 'success' else [error])

    # Modal exit re-enables the parent; the notebook's unchanged own flag
    # determines whether its still-enabled editor can receive focus again.
    modal_owner.Enable()
    assert tuple(control.IsEnabled() for control in controls) == original
    assert note.IsThisEnabled()
    assert note.IsEnabled() == enabled[2]


class LegacyEnabledControl:
    """Control adapter with an effective enabled flag but no intrinsic accessor."""

    def __init__(self, enabled):
        self.enabled = enabled

    def IsEnabled(self):
        return self.enabled

    def Enable(self):
        self.enabled = True

    def Disable(self):
        self.enabled = False


class IntrinsicEnabledControl(LegacyEnabledControl):
    def IsEnabled(self):
        return False

    def IsThisEnabled(self):
        return self.enabled


@pytest.mark.parametrize('kind', [LegacyEnabledControl, IntrinsicEnabledControl])
@pytest.mark.parametrize('mask', range(4))
def test_control_state_legacy_and_intrinsic_accessors(kind, mask):
    from carr_library.ui.job_control_state import JobControlState

    expected = (bool(mask & 1), bool(mask & 2), False)
    controls = tuple(kind(value) for value in expected)
    owner = SimpleNamespace(menu_bar=Bar((), ()), choice=controls[0],
                            book=controls[1], cancel_button=controls[2])
    state = JobControlState(owner)
    state.lock(owner, keep_help=False)
    assert tuple(control.enabled for control in controls) == (False, False, True)
    state.restore(owner)
    assert tuple(control.enabled for control in controls) == expected


@pytest.mark.parametrize('fault', ['reorder_first', 'replace_last', 'reenable_last'])
def test_menu_admission_reentry_refuses_submit_and_allows_retry(frame, fault):
    value, queued, future, _, done, failed = frame
    menus, _ = setup(value, 15, True)
    bar = value.menu_bar
    foreign = object()
    submitted, writes = [], []
    original = bar.EnableTop

    def submit(operation):
        submitted.append(operation)
        return future

    def enable(index, enabled):
        writes.append(bar.GetMenu(index))
        original(index, enabled)
        if len(writes) != (1 if fault == 'reorder_first' else 4):
            return
        if fault == 'reorder_first':
            bar.menus.reverse()
        elif fault == 'replace_last':
            bar.menus[3] = foreign
            bar.enabled[foreign] = True
        else:
            bar.enabled[menus[0]] = True

    value.executor.submit = submit
    bar.EnableTop = enable
    value.run_job('Job', lambda: 'result', done.append, failed.append)
    assert not submitted and not queued and not done
    assert len(failed) == 1 and isinstance(failed[0], RuntimeError)
    assert 'Desktop menu changed' in str(failed[0])
    assert not value.working and not value.busy and value._job_control_state is None
    assert value.choice.enabled and value.book.enabled and not value.cancel_button.enabled
    assert all(bar.enabled[menu] for menu in bar.menus)
    if fault == 'replace_last':
        assert foreign not in writes

    bar.EnableTop = original
    value.run_job('Retry', lambda: 'result', done.append, failed.append)
    assert len(submitted) == 1 and value.working and value.busy
    assert all(bar.enabled[menu] == (menu is menus[1]) for menu in bar.menus)
    future.set_result('result')
    queued.pop()()
    assert done == ['result'] and len(failed) == 1
    assert not value.working and not value.busy
    assert all(bar.enabled[menu] for menu in bar.menus)


@pytest.mark.parametrize('mask', [15, 9])
@pytest.mark.parametrize('outcome', ['success', 'failure'])
def test_terminal_menu_restore_tracks_identity_during_enable_callback(frame, mask, outcome):
    value, queued, future, _, done, failed = frame
    menus, enabled = setup(value, mask, False)
    bar = value.menu_bar
    value.run_job('Job', lambda: 'result', done.append, failed.append)
    original = bar.EnableTop
    writes = []

    def enable(index, state):
        writes.append(bar.GetMenu(index))
        original(index, state)
        if len(writes) == 1:
            bar.menus.reverse()

    bar.EnableTop = enable
    error = OSError('original service error')
    if outcome == 'success':
        future.set_result('result')
    else:
        future.set_exception(error)
    queued.pop()()
    assert bar.enabled == dict(zip(menus, enabled))
    assert value.choice.enabled == enabled[0] and value.book.enabled == enabled[2]
    assert not value.cancel_button.enabled and not value.working and not value.busy
    assert done == (['result'] if outcome == 'success' else [])
    assert failed == ([error] if outcome == 'failure' else [])


@pytest.mark.parametrize('boundary', ['control', 'menu'])
@pytest.mark.parametrize('outcome', ['success', 'failure', 'submit_error'])
def test_job_restoration_keeps_admission_closed_until_controls_settle(frame, boundary, outcome):
    value, queued, future, reports, done, failed = frame
    menus, enabled = setup(value, 15, False)
    bar = value.menu_bar
    error = OSError('original service failure')
    retry_future = Future()
    attempted, nested_done, nested_failed, submitted = [], [], [], []
    nested_result = []

    def submit(operation):
        submitted.append(operation)
        if len(submitted) == 1:
            if outcome == 'submit_error':
                raise error
            return future
        return retry_future

    value.executor.submit = submit
    control_enable, menu_enable = value.choice.Enable, bar.EnableTop

    def attempt_nested():
        if attempted:
            return
        attempted.append((value.working, value.busy))
        nested_result.append(value.run_job('Nested', lambda: 'nested', nested_done.append,
                                           nested_failed.append))

    def enable_control():
        control_enable()
        attempt_nested()

    def enable_menu(index, state):
        menu_enable(index, state)
        if state:
            attempt_nested()

    # Both callbacks are invoked by restoration, not the initial lock:
    # choice is disabled on entry and every top menu is disabled on entry.
    if boundary == 'control':
        value.choice.Enable = enable_control
    else:
        bar.EnableTop = enable_menu

    value.run_job('Original', lambda: 'original', done.append, failed.append)
    if outcome != 'submit_error':
        if outcome == 'success':
            future.set_result('original')
        else:
            future.set_exception(error)
        queued.pop()()

    assert attempted == [(True, True)]
    assert nested_result == [None] and len(submitted) == 1
    assert nested_done == nested_failed == [] and not queued
    assert value._job_control_state is None and not value.working and not value.busy
    assert bar.enabled == dict(zip(menus, enabled))
    assert value.choice.enabled and value.book.enabled and not value.cancel_button.enabled
    assert done == (['original'] if outcome == 'success' else [])
    assert failed == ([] if outcome == 'success' else [error])

    # Once restoration settles the same ordinary entry must admit a fresh job.
    value.choice.Enable, bar.EnableTop = control_enable, menu_enable
    assert value.run_job('Retry', lambda: 'retry', done.append, failed.append) is retry_future
    assert len(submitted) == 2 and value.working and value.busy
    assert not value.choice.enabled and not value.book.enabled and value.cancel_button.enabled
    assert not any(bar.enabled.values())
    retry_future.set_result('retry')
    queued.pop()()
    assert done == (['original', 'retry'] if outcome == 'success' else ['retry'])
    assert failed == ([] if outcome == 'success' else [error])
    assert bar.enabled == dict(zip(menus, enabled))
    assert value._job_control_state is None and not value.working and not value.busy


def test_duplicate_terminal_callback_during_restore_does_not_deliver_twice(frame):
    value, queued, future, _, done, failed = frame
    menus, enabled = setup(value, 15, False)
    value.run_job('Original', lambda: 'original', done.append, failed.append)
    future.set_result('original')
    terminal = queued.pop()
    original = value.menu_bar.EnableTop
    attempts = []

    def enable(index, state):
        original(index, state)
        if not attempts:
            attempts.append(True)
            terminal()

    value.menu_bar.EnableTop = enable
    terminal()
    assert done == ['original'] and not failed
    assert value.menu_bar.enabled == dict(zip(menus, enabled))
    assert value._job_control_state is None and not value.working and not value.busy


def test_success_callback_may_admit_next_job_after_restoration(frame):
    value, queued, future, _, done, failed = frame
    menus, enabled = setup(value, 15, False)
    retry_future = Future()
    futures = iter((future, retry_future))
    value.executor.submit = lambda operation: next(futures)

    def complete(result):
        done.append(result)
        assert not value.working and not value.busy and value._job_control_state is None
        assert value.menu_bar.enabled == dict(zip(menus, enabled))
        assert value.run_job('Next', lambda: 'next', done.append, failed.append) is retry_future

    value.run_job('Original', lambda: 'original', complete, failed.append)
    future.set_result('original')
    queued.pop()()
    assert done == ['original'] and value.working and value.busy
    retry_future.set_result('next')
    queued.pop()()
    assert done == ['original', 'next'] and not failed
    assert value.menu_bar.enabled == dict(zip(menus, enabled))
    assert not value.working and not value.busy
