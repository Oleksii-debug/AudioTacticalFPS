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

    def IsThisEnabled(self):
        return self.enabled

    def IsEnabled(self):
        return self.enabled and (self.parent is None or self.parent.IsEnabled())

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


@pytest.mark.parametrize('book_enabled', [False, True])
@pytest.mark.parametrize('outcome', ['success', 'failure', 'cancel', 'submit-failure'])
def test_modal_job_preserves_intrinsic_control_state_without_enabling_owner(frame, book_enabled, outcome):
    """Exercise real run_job/Future settlement with wx's documented ancestor semantics."""
    value, queued, future, _, done, failed = frame
    menus, enabled = setup(value, 15, False)
    modal_owner = Control(True)
    value.choice = Control(True, modal_owner)
    value.book = Control(book_enabled, modal_owner)
    value.cancel_button = Control(False, modal_owner)
    note = Control(True, value.book)
    note.value = 'Незбережена нотатка & exact source'
    original_note = note.value
    modal_owner.Disable()
    assert value.choice.IsThisEnabled() and not value.choice.IsEnabled()
    assert value.book.IsThisEnabled() is book_enabled and not note.IsEnabled()
    error = (InterruptedError('cancelled') if outcome == 'cancel'
             else OSError('synthetic failure'))
    if outcome == 'submit-failure':
        def reject(operation):
            raise error
        value.executor.submit = reject
    value.run_job('Modal search operation', lambda: 'exact result', done.append, failed.append)
    if outcome != 'submit-failure':
        assert value.working and value.busy
        assert not value.choice.IsThisEnabled() and not value.book.IsThisEnabled()
        assert value.cancel_button.IsThisEnabled() and not value.cancel_button.IsEnabled()
        if outcome == 'cancel':
            value.cancel_event.set()
        if outcome == 'success':
            future.set_result('exact result')
        else:
            future.set_exception(error)
        queued.pop()()
    assert not value.working and not value.busy
    assert not modal_owner.IsThisEnabled()
    assert value.choice.IsThisEnabled()
    assert value.book.IsThisEnabled() is book_enabled
    assert not value.cancel_button.IsThisEnabled()
    assert not value.choice.IsEnabled() and not note.IsEnabled()
    modal_owner.Enable()
    assert value.choice.IsEnabled() and note.IsEnabled() is book_enabled
    assert value.menu_bar.enabled == dict(zip(menus, enabled))
    assert note.value == original_note
    assert done == (['exact result'] if outcome == 'success' else [])
    assert failed == ([] if outcome == 'success' else [error])


@pytest.mark.parametrize('outcome', ['success', 'failure', 'cancel', 'submit-failure'])
def test_real_search_action_can_return_to_unsaved_note_after_modal_job(frame, monkeypatch, outcome):
    """Actual Search Center action + desktop job; native dialog/control behavior is modeled."""
    import sys
    from carr_library.ui import federated_search

    value, queued, future, _, done, failed = frame
    setup(value, 15, False)
    owner = Control(True)
    value.choice = Control(True, owner)
    value.book = Control(True, owner)
    value.cancel_button = Control(False, owner)
    actual_focus = []

    class Editor(Control):
        def SetValue(self, value):
            self.value = value

        def SetFocus(self):
            # Native disabled descendants cannot accept focus.
            if self.IsEnabled():
                actual_focus[:] = [self]

    note = Editor(True, value.book)
    note.value = 'Original unsaved research — not committed'
    value.status = Editor(True, owner)
    value.library = SimpleNamespace(workspaces=lambda: ('retained-library',))
    value.active = ('retained-library', 'retained-topic')
    original_library, original_scope, original_note = value.library, value.active, note.value
    actual_focus[:] = [note]
    monkeypatch.setitem(sys.modules, 'wx',
                        SimpleNamespace(Window=SimpleNamespace(FindFocus=lambda: actual_focus[0])))
    error = InterruptedError('cancelled') if outcome == 'cancel' else OSError('synthetic failure')

    class Modal:
        def __init__(self, actual_frame, libraries):
            assert actual_frame is value and libraries == ('retained-library',)

        def show(self):
            owner.Disable()
            actual_focus[:] = [self]
            if outcome == 'submit-failure':
                def reject(operation):
                    raise error
                value.executor.submit = reject
            value.run_job('Search result operation', lambda: 'exact result', done.append, failed.append)
            if outcome != 'submit-failure':
                if outcome == 'cancel':
                    value.cancel_event.set()
                if outcome == 'success':
                    future.set_result('exact result')
                else:
                    future.set_exception(error)
                queued.pop()()
            # This models normal modal return: the parent is re-enabled,
            # but explicitly disabled children remain disabled in wxMSW.
            owner.Enable()
            actual_focus[:] = [owner]

    monkeypatch.setattr(federated_search, 'NativeSearchCenter', Modal)
    federated_search.FederatedSearchActions(value).open()
    assert actual_focus == [note]
    assert value.library is original_library and value.active == original_scope
    assert note.value == original_note
    assert value.choice.IsEnabled() and value.book.IsEnabled()
    assert not value.cancel_button.IsThisEnabled() and not value.working and not value.busy
    assert done == (['exact result'] if outcome == 'success' else [])
    assert failed == ([] if outcome == 'success' else [error])
