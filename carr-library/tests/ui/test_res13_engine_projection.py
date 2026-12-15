"""Synthetic UI admission regression for the existing native local-engine dialog."""
import importlib.util
import os
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

# Standalone replay uses the verified, unmodified method slice from the exact
# GitHub source. The repository test imports the real production module.
if os.environ.get('RES13_ENGINE_SOURCE'):
    spec = importlib.util.spec_from_file_location('engine_settings_fragment', os.environ['RES13_ENGINE_SOURCE'])
    ui = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ui)
    ui.MUSIC_ENGINES = ('fluidsynth',)
    ui.profile_reference = lambda profile: 'profiles/' + profile.id + '.json'
    ui._error_text = str
else:
    from carr_library.ui import engine_settings as ui


class Control:
    def __init__(self, value='', selection=-1):
        self.value, self.selection, self.enabled, self.items = value, selection, True, []
        self.faults, self.hooks = set(), {}

    def _after(self, method):
        if method in self.hooks:
            self.hooks[method]()
        if method in self.faults:
            raise RuntimeError('synthetic ' + method)

    def GetValue(self):
        value = self.value
        self._after('GetValue')
        return value

    def ChangeValue(self, value):
        self.value = value
        self._after('ChangeValue')

    def GetSelection(self):
        return self.selection

    def SetSelection(self, index):
        self.selection = index
        self._after('SetSelection')

    def SetItems(self, items):
        self.items = list(items)
        self._after('SetItems')

    def SetInsertionPoint(self, index):
        pass

    def HasFocus(self):
        return False

    def Enable(self, value):
        self.enabled = value
        self._after('Enable')


def row(name='Previous', engine='piper'):
    return SimpleNamespace(id=name, name=name, engine=engine,
                           manifest_path='/synthetic/' + name + '.json',
                           manifest_sha256='a' * 64, enabled=True)


def reviewed(name='New manifest'):
    return SimpleNamespace(manifest=SimpleNamespace(model_id=name, path='/synthetic/new.json',
                           manifest_sha256='b' * 64), description=lambda: 'Reviewed synthetic license')


@pytest.fixture
def view():
    v = object.__new__(ui.EngineSettingsDialog)
    v.profiles, v.reviewed = (row(),), reviewed('Previous review')
    v.session = SimpleNamespace(busy=False, closed=False, close_requested=False,
                                generation=0, current=Mock(return_value=True),
                                submit=Mock(return_value=True), stopped=Mock(return_value=False))
    v.list, v.name, v.details, v.status = Control(selection=0), Control('old name'), Control('old detail'), Control()
    v.list.items = ['Previous — piper — enabled']
    v.buttons = {k: Control() for k in ('choose', 'register', 'review', 'toggle', 'remove', 'refresh', 'references', 'sapi4', 'close')}
    v.store = SimpleNamespace(snapshot=Mock(return_value=SimpleNamespace(profiles=(row('Replacement'),), legacy=False)),
                              inspect=Mock(), register=Mock(), review=Mock(), set_enabled=Mock(), remove=Mock())
    v.dialog = object()
    v.picker = SimpleNamespace(ShowModal=Mock(return_value=1), GetPath=Mock(return_value='/synthetic/new.json'), Destroy=Mock())
    v.wx = SimpleNamespace(FileDialog=Mock(return_value=v.picker), FD_OPEN=2, FD_FILE_MUST_EXIST=4, ID_OK=1)
    return v


def assert_rows_disabled(v):
    for key in ('register', 'review', 'toggle', 'remove'):
        assert not v.buttons[key].enabled, key
    for action in (v.review, v.toggle, v.remove, v.register):
        action()
    v.session.submit.assert_not_called()


@pytest.mark.parametrize('point', ['snapshot', 'list.SetItems', 'list.SetSelection', 'name.ChangeValue', 'details.ChangeValue'])
def test_failed_refresh_never_admits_old_or_partially_replaced_rows(view, point):
    if point == 'snapshot':
        view.store.snapshot.side_effect = RuntimeError('synthetic snapshot')
    else:
        field, operation = point.split('.')
        getattr(view, field).faults.add(operation)
    view.refresh()
    assert view.profiles == () and view.reviewed is None
    assert 'synthetic' in view.status.value
    assert_rows_disabled(view)
    view.store.snapshot.side_effect = None
    for control in (view.list, view.name, view.details):
        control.faults.clear()
    view.refresh()
    assert [r.name for r in view.profiles] == ['Replacement']
    assert view.list.selection == -1 and view.details.value == '' and view.name.value == ''
    view.list.SetSelection(0)
    view.selected()
    assert view.name.value == 'Replacement'
    view.toggle()
    call = view.session.submit.call_args
    call.args[1]()
    assert view.store.set_enabled.call_args.args == ('Replacement', False)


@pytest.mark.parametrize('phase', ['snapshot', 'list.SetItems', 'list.SetSelection', 'name.ChangeValue', 'details.ChangeValue'])
def test_context_change_during_refresh_never_publishes_rows(view, phase):
    def stale():
        view.session.current.return_value = False
    if phase == 'snapshot':
        def snapshot():
            stale()
            return SimpleNamespace(profiles=(row('Replacement'),), legacy=False)
        view.store.snapshot.side_effect = snapshot
    else:
        field, operation = phase.split('.')
        getattr(view, field).hooks[operation] = stale
    view.refresh()
    assert view.profiles == () and view.reviewed is None
    assert_rows_disabled(view)


@pytest.mark.parametrize('field,operation', [('list', 'SetItems'), ('list', 'SetSelection'), ('name', 'ChangeValue'), ('details', 'ChangeValue')])
def test_synchronous_native_events_during_refresh_cannot_admit_mutations(view, field, operation):
    def reenter():
        view.selected()
        view.toggle()
        view.review()
        view.remove()
        view.register()
    getattr(view, field).hooks[operation] = reenter
    view.refresh()
    view.session.submit.assert_not_called()
    assert view.list.selection == -1 and view.name.value == '' and view.details.value == ''
    assert [r.name for r in view.profiles] == ['Replacement']


@pytest.mark.parametrize('selection', [-1, 1, 100])
def test_invalid_selection_clears_previous_details_and_registration(view, selection):
    view.list.selection = selection
    view.selected()
    assert view.name.value == '' and view.details.value == '' and view.reviewed is None
    assert_rows_disabled(view)


@pytest.mark.parametrize('field', ['name', 'details'])
def test_partial_selected_details_fail_closed(view, field):
    getattr(view, field).faults.add('ChangeValue')
    view.selected()
    assert view.profiles == () and view.reviewed is None
    assert_rows_disabled(view)


@pytest.mark.parametrize('point', ['list.SetSelection', 'name.ChangeValue', 'details.ChangeValue', 'description'])
def test_failed_review_projection_cannot_authorize_registration(view, point):
    receipt = reviewed()
    if point == 'description':
        receipt.description = Mock(side_effect=RuntimeError('synthetic description'))
    else:
        field, operation = point.split('.')
        getattr(view, field).faults.add(operation)
    with pytest.raises(RuntimeError):
        view._reviewed(receipt)
    assert view.reviewed is None
    assert_rows_disabled(view)


def test_successful_review_is_displayed_before_authorization(view):
    receipt = reviewed()
    observed = []
    for field in (view.name, view.details):
        field.hooks['ChangeValue'] = lambda: observed.append(view.reviewed)
    view._reviewed(receipt)
    assert observed == [None, None]
    assert view.reviewed is receipt and view.buttons['register'].enabled
    assert view.list.selection == -1 and not view.buttons['remove'].enabled
    assert receipt.manifest.path in view.details.value and 'Reviewed synthetic license' in view.details.value
    view.register()
    call = view.session.submit.call_args
    call.args[1]()
    view.store.register.assert_called_once_with(receipt.manifest.path, name=receipt.manifest.model_id,
        expected_sha256=receipt.manifest.manifest_sha256, cancelled=view.session.stopped)


@pytest.mark.parametrize('reason', ['busy', 'closed', 'closing', 'stale'])
@pytest.mark.parametrize('action', ['refresh', 'selected', 'choose', 'register', 'review', 'toggle', 'remove'])
def test_unavailable_dialog_rejects_programmatic_commands(view, reason, action):
    if reason == 'busy':
        view.session.busy = True
    elif reason == 'closed':
        view.session.closed = True
        view.session.current.return_value = False
    elif reason == 'closing':
        view.session.close_requested = True
    else:
        view.session.current.return_value = False
    receipt, rows = view.reviewed, view.profiles
    getattr(view, action)()
    view.session.submit.assert_not_called()
    view.wx.FileDialog.assert_not_called()
    view.store.snapshot.assert_not_called()
    assert view.reviewed is receipt and view.profiles is rows


@pytest.mark.parametrize('phase', ['ShowModal', 'GetPath'])
@pytest.mark.parametrize('reason', ['busy', 'closing', 'stale', 'generation', 'profiles', 'review', 'selection'])
def test_modal_manifest_consent_is_bound_to_original_context(view, phase, reason):
    def change():
        if reason == 'busy':
            view.session.busy = True
        elif reason == 'closing':
            view.session.close_requested = True
        elif reason == 'stale':
            view.session.current.return_value = False
        elif reason == 'generation':
            view.session.generation += 1
        elif reason == 'profiles':
            view.profiles = (row('Another'),)
        elif reason == 'review':
            view.reviewed = reviewed('Another review')
        else:
            view.list.selection = -1
        return 1 if phase == 'ShowModal' else '/synthetic/new.json'
    getattr(view.picker, phase).side_effect = change
    view.choose()
    view.session.submit.assert_not_called()
    view.picker.Destroy.assert_called_once()


def test_cancelled_picker_preserves_existing_review(view):
    receipt = view.reviewed
    view.picker.ShowModal.return_value = 0
    view.choose()
    assert view.reviewed is receipt
    view.session.submit.assert_not_called()
    view.picker.GetPath.assert_not_called()
    view.picker.Destroy.assert_called_once()


def test_valid_picker_submits_exact_path_and_withdraws_old_authority(view):
    view.choose()
    assert view.reviewed is None and not view.buttons['register'].enabled
    view.picker.Destroy.assert_called_once()
    call = view.session.submit.call_args
    call.args[1]()
    view.store.inspect.assert_called_once_with('/synthetic/new.json', cancelled=view.session.stopped)


@pytest.mark.parametrize('change', ['closing', 'stale', 'review'])
def test_register_revalidates_review_after_reading_name(view, change):
    def reenter():
        if change == 'closing':
            view.session.close_requested = True
        elif change == 'stale':
            view.session.current.return_value = False
        else:
            view.reviewed = reviewed('Different')
    view.name.hooks['GetValue'] = reenter
    view.register()
    view.session.submit.assert_not_called()


def test_valid_selected_details_preserve_manifest_identity(view):
    view.selected()
    assert view.reviewed is None
    assert view.name.value == 'Previous'
    assert '/synthetic/Previous.json' in view.details.value
    assert 'a' * 64 in view.details.value
    assert view.buttons['review'].enabled and view.buttons['remove'].enabled
