"""Local-engine actions keep a usable focus before native controls are disabled."""
from collections import deque
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui.engine_settings import EngineSettingsDialog
from carr_library.ui.transcription_dialog import TranscriptionSession
from tests.ui.test_res13_engine_projection import Control, reviewed, row
from tests.ui.test_transcription_dialog import Frame


class FocusControl(Control):
    def __init__(self, owner, name, *, value='', selection=-1):
        super().__init__(value=value, selection=selection)
        self.owner, self.name = owner, name

    def HasFocus(self):
        return self.owner.focus is self

    def SetFocus(self):
        assert self.enabled, f'Cannot focus disabled {self.name}.'
        self.owner.focus = self

    def Enable(self, value):
        if not value:
            assert not self.HasFocus(), f'Focused {self.name} was disabled before handoff.'
        super().Enable(value)


def engine_dialog(tmp_path):
    view = EngineSettingsDialog.__new__(EngineSettingsDialog)
    view.frame, queue = Frame(tmp_path), deque()
    view.frame.ui_language = 'en'
    view.focus = None
    profile, receipt = row(), reviewed()
    view.profiles, view.reviewed = (profile,), receipt
    for key in ('list', 'name', 'details', 'status'):
        setattr(view, key, FocusControl(view, key))
    view.list.SetSelection(0)
    view.name.ChangeValue('Explicit profile name')
    view.details.ChangeValue('Exact manifest and license')
    view.buttons = {key: FocusControl(view, key) for key in (
        'choose', 'register', 'review', 'toggle', 'remove', 'refresh', 'references', 'sapi4', 'close')}
    view.store = SimpleNamespace(
        snapshot=Mock(return_value=SimpleNamespace(profiles=(profile,), legacy=False)),
        inspect=Mock(return_value=receipt), register=Mock(return_value=profile),
        review=Mock(return_value=receipt), set_enabled=Mock(), remove=Mock())
    picker = SimpleNamespace(ShowModal=lambda: 1, GetPath=lambda: '/synthetic/manifest.json', Destroy=Mock())
    view.wx = SimpleNamespace(FileDialog=lambda *args, **kwargs: picker, ID_OK=1,
                              FD_OPEN=2, FD_FILE_MUST_EXIST=4)
    view.dialog = object()
    view.session = TranscriptionSession(view.frame,
        dispatch=lambda callback, *args: queue.append((callback, args)),
        changed=view.controls, report=view.report, close=Mock())
    view.controls()

    def finish():
        view.frame.finish()
        while queue:
            callback, args = queue.popleft()
            callback(*args)

    return view, finish


@pytest.mark.parametrize('focused', [
    'list', 'name', 'choose', 'register', 'review', 'toggle', 'remove', 'refresh', 'references', 'sapi4',
])
def test_busy_transition_moves_focus_before_disabling_current_action(tmp_path, focused):
    view, _ = engine_dialog(tmp_path)
    control = view.buttons.get(focused, getattr(view, focused, None))
    control.SetFocus()
    profiles, receipt = view.profiles, view.reviewed
    view.session.busy = True
    view.controls()
    assert view.focus is view.status
    assert not control.enabled and view.buttons['close'].enabled
    assert view.profiles is profiles and view.reviewed is receipt
    assert view.name.value == 'Explicit profile name'
    assert view.details.value == 'Exact manifest and license'


@pytest.mark.parametrize('focused', ['details', 'status', 'close'])
def test_busy_and_completion_preserve_a_control_that_remains_usable(tmp_path, focused):
    view, _ = engine_dialog(tmp_path)
    control = view.buttons.get(focused, getattr(view, focused, None))
    control.SetFocus()
    view.session.busy = True
    view.controls()
    assert view.focus is control
    view.session.busy = False
    view.controls()
    assert view.focus is control


@pytest.mark.parametrize('focused', ['register', 'review', 'toggle', 'remove'])
def test_withdrawn_idle_selection_returns_focus_to_enabled_profile_list(tmp_path, focused):
    view, _ = engine_dialog(tmp_path)
    view.buttons[focused].SetFocus()
    view.reviewed, view.profiles = None, ()
    view.list.SetSelection(-1)
    view.controls()
    assert view.focus is view.list and view.list.enabled
    assert not view.buttons[focused].enabled


@pytest.mark.parametrize('reason', ['closing', 'stale', 'projecting'])
def test_unavailable_context_does_not_leave_focus_on_an_inactive_action(tmp_path, reason):
    view, _ = engine_dialog(tmp_path)
    view.buttons['choose'].SetFocus()
    if reason == 'closing':
        view.session.close_requested = True
    elif reason == 'stale':
        view.frame.library = SimpleNamespace(root=tmp_path)
    else:
        view._projecting = True
    view.controls()
    assert view.focus is view.status
    assert not view.buttons['choose'].enabled
    assert view.buttons['close'].enabled


@pytest.mark.parametrize('action', ['choose', 'register', 'review', 'toggle', 'remove'])
def test_existing_handler_and_supervised_worker_keep_focus_and_exact_inputs(tmp_path, action):
    view, finish = engine_dialog(tmp_path)
    receipt, profile = view.reviewed, view.profiles[0]
    view.buttons[action].SetFocus()
    getattr(view, action)()
    assert view.session.busy and view.focus is view.status
    assert all(not button.enabled for key, button in view.buttons.items() if key != 'close')
    finish()
    assert not view.session.busy and view.focus is view.status
    if action == 'register':
        view.store.register.assert_called_once_with(receipt.manifest.path,
            name='Explicit profile name', expected_sha256=receipt.manifest.manifest_sha256,
            cancelled=view.session.stopped)
    elif action == 'choose':
        view.store.inspect.assert_called_once_with('/synthetic/manifest.json', cancelled=view.session.stopped)
        assert view.reviewed is receipt
    elif action == 'review':
        view.store.review.assert_called_once_with(profile.id, cancelled=view.session.stopped)
        assert view.reviewed is receipt
    elif action == 'toggle':
        view.store.set_enabled.assert_called_once_with(profile.id, False, cancelled=view.session.stopped)
    else:
        view.store.remove.assert_called_once_with(profile.id)


def test_worker_failure_retains_the_review_without_reclaiming_status_focus(tmp_path):
    view, finish = engine_dialog(tmp_path)
    receipt = view.reviewed
    view.store.register.side_effect = ValueError('The local model manifest has changed.')
    view.buttons['register'].SetFocus()
    view.register()
    finish()
    assert view.focus is view.status and not view.session.busy
    assert view.reviewed is receipt and view.buttons['register'].enabled
    assert view.status.value == 'The local model manifest has changed.'


def test_closed_dialog_never_queries_or_changes_controls(tmp_path):
    view, _ = engine_dialog(tmp_path)
    view.session.closed = True
    view.list.GetSelection = Mock(side_effect=AssertionError('Destroyed control accessed'))
    view.controls()
    view.list.GetSelection.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('field', ['list', 'details', 'status'])
def test_visible_label_is_created_immediately_before_its_named_native_field(monkeypatch, language, field):
    from tests.ui import test_res13_engine_locale as fixtures
    widgets = []
    original = fixtures.Widget.__init__
    def record(widget, *args, **kwargs):
        original(widget, *args, **kwargs)
        widgets.append(widget)
    monkeypatch.setattr(fixtures.Widget, '__init__', record)
    frame, store, _ = fixtures.make_native(monkeypatch, language)
    view = EngineSettingsDialog(frame, store=store)
    control = getattr(view, field)
    previous = widgets[widgets.index(control) - 1]
    assert previous.options.get('label') == control.name
    assert previous is getattr(view, field + '_label')
