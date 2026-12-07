"""Headless exact DesktopFrame methods; no physical Windows or NVDA evidence."""
import ast
from concurrent.futures import Future
from contextlib import nullcontext
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest


class Control:
    def __init__(self, enabled):
        self.enabled = enabled

    def IsEnabled(self):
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


@pytest.mark.parametrize('parent_enabled', [True, False])
@pytest.mark.parametrize('mask', range(8))
def test_modal_parent_does_not_change_intrinsic_job_control_state(parent_enabled, mask):
    from carr_library.ui.job_control_state import JobControlState

    class ModalControl(Control):
        def IsEnabled(self):
            return owner.enabled and self.enabled

        def IsThisEnabled(self):
            return self.enabled

    keys = ('choice', 'book', 'cancel_button')
    original = tuple(bool(mask & (1 << index)) for index in range(3))
    menus = (object(), object())
    owner = SimpleNamespace(enabled=parent_enabled, menu_bar=Bar(menus, (True, False)))
    for key, enabled in zip(keys, original):
        setattr(owner, key, ModalControl(enabled))
    snapshot = JobControlState(owner)
    snapshot.lock(owner, keep_help=False)
    assert tuple(getattr(owner, key).IsThisEnabled() for key in keys) == (False, False, True)
    snapshot.restore(owner)
    assert tuple(getattr(owner, key).IsThisEnabled() for key in keys) == original
    assert owner.menu_bar.enabled == dict(zip(menus, (True, False)))
    owner.enabled = True
    assert tuple(getattr(owner, key).IsEnabled() for key in keys) == original
