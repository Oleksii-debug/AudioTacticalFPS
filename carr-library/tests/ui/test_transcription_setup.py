"""Native setup result and lifetime contracts; no ASR execution is simulated."""
from types import MethodType, SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.transcription_receipt import DEFAULT_SETTINGS
from carr_library.ui import transcription_dialog as dialog
from carr_library.ui import transcription_setup as ui


class Field:
    def __init__(self, value=''):
        self.value = value
    def ChangeValue(self, value):
        self.value = value


@pytest.fixture
def view(monkeypatch):
    result = SimpleNamespace(
        frame=SimpleNamespace(ui_language='uk'),
        session=SimpleNamespace(guard=Mock(), busy=False, close_requested=False),
        current_job=None, runtime_profile=('previous', 'identity'),
        manifest_path='previous.json', manifest=Field('previous.json'),
        runtime_identity=Field('old'), fields={}, sources=('selected.wav',),
        controls=Mock(), report=Mock(), start=Mock())
    result._t = MethodType(dialog.TranscriptionDialog._t, result)
    result.applied = []
    monkeypatch.setattr(dialog, 'settings_from_controls',
        lambda fields: dict(DEFAULT_SETTINGS, language='uk'))
    monkeypatch.setattr(dialog, 'apply_settings',
        lambda fields, values: result.applied.append(values))
    return result


def prepared():
    return dict(status='PREPARED_NOT_EXECUTED',
        manifest='private/installation/local-model.json', manifest_sha256='a' * 64,
        model='tiny', receipt='private/transcription-setup.json', name='Private Whisper')


def test_prepared_manifest_is_selected_without_start_or_input_mutation(view):
    assert ui.apply_prepared_runtime(view, prepared()) is True
    assert view.manifest_path == view.manifest.value == prepared()['manifest']
    assert view.runtime_identity.value == 'a' * 64 and view.runtime_profile is None
    assert view.sources == ('selected.wav',)
    assert view.applied == [dict(DEFAULT_SETTINGS, language='uk', model='tiny',
                                device='cpu', compute_type='int8', task='transcribe')]
    view.start.assert_not_called()
    view.controls.assert_called_once()
    assert 'Розпізнавання ще не запускалося' in view.report.call_args[0][0]


@pytest.mark.parametrize('condition', ['busy', 'closing', 'retained-job'])
def test_late_preparation_cannot_replace_retained_or_closing_view(view, condition):
    if condition == 'busy':
        view.session.busy = True
    elif condition == 'closing':
        view.session.close_requested = True
    else:
        view.current_job = 'retained'
    assert ui.apply_prepared_runtime(view, prepared()) is False
    assert view.manifest_path == view.manifest.value == 'previous.json'
    assert view.applied == [] and view.sources == ('selected.wav',)
    view.start.assert_not_called()


def test_bad_preparation_status_is_not_selected(view):
    with pytest.raises(ValueError):
        ui.apply_prepared_runtime(view, dict(prepared(), status='FAIL'))
    assert view.manifest_path == 'previous.json'


def test_changed_owner_root_is_checked_before_selection(view):
    view.session.guard.side_effect = InterruptedError('Changed library')
    with pytest.raises(InterruptedError):
        ui.apply_prepared_runtime(view, prepared())
    assert view.manifest_path == 'previous.json'


def test_existing_dialog_entrypoint_reports_setup_error_without_start(view, monkeypatch):
    monkeypatch.setattr(ui, 'show_setup', Mock(side_effect=ValueError('Exact source required')))
    dialog.TranscriptionDialog.setup_runtime(view)
    view.report.assert_called_once_with('Exact source required')
    view.start.assert_not_called()


def test_setup_caption_follows_the_existing_ui_language():
    assert ui.setup_label(SimpleNamespace(ui_language='uk')) == 'Підготувати наданий Whisper...'
    assert ui.setup_label(SimpleNamespace(ui_language='en')) == 'Prepare supplied Whisper...'


def test_retained_view_never_opens_setup_controls(view):
    view.current_job = 'retained'
    ui.show_setup(view)
    assert view.manifest_path == 'previous.json'
