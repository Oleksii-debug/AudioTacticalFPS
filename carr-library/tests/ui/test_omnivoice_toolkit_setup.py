"""Native dialog boundaries over the actual toolkit copier and shared resource owner."""
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.audio import omnivoice_avx2_contract as contract
from carr_library.audio.jobs import RenderCancelled
from carr_library.operations import ResourceBroker, ResourceLimits
from carr_library.runtime_settings import EngineProfileStore
from carr_library.ui import omnivoice_toolkit_dialog as ui
from carr_library.ui.audio_studio import AudioStudioDialog
from tests.packaging.test_prepare_omnivoice_avx2_toolkit import inputs


def view_fixture(tmp_path, inputs, monkeypatch, *, language='en', stop_at=None):
    root = tmp_path / 'workspace' / 'library'
    root.mkdir(parents=True)
    broker = ResourceBroker.for_app(root, limits=ResourceLimits(
        cpu_slots=2, memory_bytes=64 * 1024**2, min_free_disk_bytes=0))
    choices = SimpleNamespace(folder=inputs[3].name, parent=inputs[3].parent)
    dialogs, captions, queued, messages = [], [], [], []
    file_number = [0]

    def picker(kind, path, result):
        value = SimpleNamespace(ShowModal=Mock(return_value=result),
            GetPath=Mock(return_value=str(path)), Destroy=Mock())
        dialogs.append((kind, value))
        return value

    def file_dialog(parent, title, **options):
        index = file_number[0]
        file_number[0] += 1
        kind = 'file' + str(index)
        captions.append((kind, title, options))
        return picker(kind, inputs[index], 0 if stop_at == kind else 1)

    def fields(parent, title, rows, explanation=''):
        captions.append(('fields', title, (rows, explanation)))
        return None if stop_at == 'fields' else {'folder': choices.folder}

    def directory_dialog(parent, title, **options):
        captions.append(('parent', title, options))
        return picker('parent', choices.parent, 0 if stop_at == 'parent' else 1)

    def question_dialog(parent, question, title, style):
        captions.append(('consent', question, (title, style)))
        return picker('consent', '', 0 if stop_at == 'consent' else 2)

    wx = SimpleNamespace(ID_OK=1, ID_YES=2, FD_OPEN=4, FD_FILE_MUST_EXIST=8,
        DD_DIR_MUST_EXIST=16, YES_NO=32, NO_DEFAULT=64, ICON_QUESTION=128,
        FileDialog=Mock(side_effect=file_dialog), DirDialog=Mock(side_effect=directory_dialog),
        MessageDialog=Mock(side_effect=question_dialog))
    studio = SimpleNamespace(busy=False, closed=False, wx=wx, dialog=object(),
        parent=SimpleNamespace(ui_language=language), cancelled=Event(),
        controller=SimpleNamespace(private_root=root,
            _resource_broker=Mock(return_value=broker)), _error=Mock())
    def enqueue(label, work, done):
        queued.append(SimpleNamespace(label=label, work=work, done=done))
        return True
    studio._run = enqueue
    studio._message = lambda message, focus=False: messages.append((message, focus))
    monkeypatch.setattr(ui.NativeDialogs, 'fields', lambda self, *a, **k: fields(*a, **k))
    return SimpleNamespace(studio=studio, root=root, broker=broker, choices=choices,
        dialogs=dialogs, captions=captions, queued=queued, messages=messages)


def assert_closed(view):
    for kind, dialog in view.dialogs:
        dialog.Destroy.assert_called_once()


def assert_unpublished(inputs):
    assert not inputs[3].exists()
    assert not list(inputs[3].parent.glob('.omnivoice-toolkit-*'))


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_route_queues_real_copy_under_one_live_broker_lease(inputs, tmp_path, monkeypatch, language):
    view = view_fixture(tmp_path, inputs, monkeypatch, language=language)
    actual_prepare = ui.setup.prepare
    observations = []
    def prepare(*args, **kwargs):
        state = view.broker.snapshot()
        assert len(state['leases']) == 1
        request = state['leases'][0]['request']
        assert request['cpu_slots'] == 1
        assert request['memory_bytes'] == view.broker.limits.memory_bytes
        assert request['disk_bytes'] == ui.setup.required_disk_bytes()
        assert request['disk_path'] == str(inputs[3].parent)
        assert kwargs['personal_noncommercial'] is True
        assert kwargs['cancelled']() is False
        observations.append(state)
        return actual_prepare(*args, **kwargs)
    monkeypatch.setattr(ui.setup, 'prepare', prepare)
    assert ui.show_toolkit_setup(view.studio) is True
    assert len(view.queued) == 1 and observations == []
    assert_unpublished(inputs)
    assert view.queued[0].label == 'Preparing local OmniVoice files'
    receipt = view.queued[0].work()
    assert len(observations) == 1
    assert view.broker.snapshot()['leases'] == []
    assert receipt['status'] == 'LOCAL_TOOLKIT_PREPARED'
    assert receipt['native_execution'] == receipt['profile_registration'] == 'NOT_RUN'
    for name, data in inputs[4].items():
        assert (inputs[3] / name).read_bytes() == data
    assert {path.relative_to(inputs[3]).as_posix() for path in inputs[3].rglob('*')
            if path.is_file()} == set(inputs[4]) | {contract.TOOLKIT_MANIFEST}
    store = EngineProfileStore(view.root)
    assert not store.path.exists()
    assert store.snapshot().profiles == ()
    view.queued[0].done(receipt)
    assert len(view.messages) == 1 and view.messages[0][1] is True
    assert str(inputs[3]) in view.messages[0][0]
    expected = ('Виберіть наданий архів рушія OmniVoice' if language == 'uk'
                else 'Choose the supplied OmniVoice runtime archive')
    assert view.captions[0][1] == expected
    assert ('Локальні файли OmniVoice підготовлено.' if language == 'uk'
            else 'Local OmniVoice files are ready.') in view.messages[0][0]
    assert_closed(view)


@pytest.mark.parametrize('stage', ['file0', 'file1', 'file2', 'fields', 'parent', 'consent'])
def test_each_native_cancel_returns_without_any_background_copy(inputs, tmp_path, monkeypatch, stage):
    view = view_fixture(tmp_path, inputs, monkeypatch, stop_at=stage)
    prepare = Mock(side_effect=AssertionError('Cancelled dialog dispatched copying.'))
    monkeypatch.setattr(ui.setup, 'prepare', prepare)
    ui.show_toolkit_setup(view.studio)
    assert view.queued == view.messages == []
    prepare.assert_not_called()
    view.studio.controller._resource_broker.assert_not_called()
    assert_unpublished(inputs)
    assert_closed(view)
    if stage == 'consent':
        assert view.studio.wx.MessageDialog.call_args.args[-1] & view.studio.wx.NO_DEFAULT


@pytest.mark.parametrize('state', ['busy', 'closed'])
def test_busy_or_closed_studio_does_not_open_a_native_picker(inputs, tmp_path, monkeypatch, state):
    view = view_fixture(tmp_path, inputs, monkeypatch)
    setattr(view.studio, state, True)
    ui.show_toolkit_setup(view.studio)
    assert view.dialogs == view.captions == view.queued == []


@pytest.mark.parametrize('change', ['selection', 'directory'])
def test_queued_job_rechecks_original_library_before_resource_or_copy(inputs, tmp_path, monkeypatch, change):
    view = view_fixture(tmp_path, inputs, monkeypatch)
    ui.show_toolkit_setup(view.studio)
    if change == 'selection':
        other = tmp_path / 'other-library'
        other.mkdir()
        view.studio.controller.private_root = other
    else:
        view.root.rename(view.root.with_name('original-library'))
        view.root.mkdir()
    prepare = Mock(side_effect=AssertionError('Changed library dispatched copying.'))
    monkeypatch.setattr(ui.setup, 'prepare', prepare)
    with pytest.raises(ValueError, match='library.*changed|library directory changed'):
        view.queued[0].work()
    prepare.assert_not_called()
    view.studio.controller._resource_broker.assert_not_called()
    assert_unpublished(inputs)
    assert_closed(view)


def test_stop_after_actual_archive_validation_cleans_stage_and_releases_lease(inputs, tmp_path, monkeypatch):
    view = view_fixture(tmp_path, inputs, monkeypatch)
    extract = ui.setup._extract
    def stop_after_archive(*args, **kwargs):
        value = extract(*args, **kwargs)
        assert len(view.broker.snapshot()['leases']) == 1
        view.studio.cancelled.set()
        return value
    monkeypatch.setattr(ui.setup, '_extract', stop_after_archive)
    ui.show_toolkit_setup(view.studio)
    with pytest.raises(RenderCancelled):
        view.queued[0].work()
    assert_unpublished(inputs)
    assert view.broker.snapshot()['leases'] == []
    assert view.messages == []
    assert_closed(view)


def test_library_switch_during_actual_copy_cannot_publish_to_a_stale_job(inputs, tmp_path, monkeypatch):
    view = view_fixture(tmp_path, inputs, monkeypatch)
    other = tmp_path / 'other-library'
    other.mkdir()
    extract = ui.setup._extract
    def change_after_archive(*args, **kwargs):
        value = extract(*args, **kwargs)
        view.studio.controller.private_root = other
        return value
    monkeypatch.setattr(ui.setup, '_extract', change_after_archive)
    ui.show_toolkit_setup(view.studio)
    with pytest.raises(ValueError, match='selected library changed'):
        view.queued[0].work()
    assert_unpublished(inputs)
    assert view.broker.snapshot()['leases'] == []
    assert view.messages == []


@pytest.mark.parametrize('relationship', ['same', 'inside', 'ancestor'])
def test_toolkit_destination_must_be_separate_from_selected_library(inputs, tmp_path, monkeypatch, relationship):
    view = view_fixture(tmp_path, inputs, monkeypatch)
    destination = (view.root if relationship == 'same' else
        view.root / 'nested-toolkit' if relationship == 'inside' else view.root.parent)
    view.choices.folder = destination.name
    view.choices.parent = destination.parent
    before = sorted(path.relative_to(view.root).as_posix() for path in view.root.rglob('*'))
    with pytest.raises(ValueError, match='separate from the library'):
        ui.show_toolkit_setup(view.studio)
    assert sorted(path.relative_to(view.root).as_posix() for path in view.root.rglob('*')) == before
    assert view.queued == []
    view.studio.wx.MessageDialog.assert_not_called()
    view.studio.controller._resource_broker.assert_not_called()
    assert_closed(view)


def test_existing_studio_menu_dispatches_setup_without_an_existing_kx47_root(inputs, tmp_path, monkeypatch):
    from carr_library.ui import speech_preparation
    view = view_fixture(tmp_path, inputs, monkeypatch, language='uk')
    mode = SimpleNamespace(ShowModal=Mock(return_value=view.studio.wx.ID_OK),
        GetSelection=Mock(return_value=5), Destroy=Mock())
    view.studio.wx.SingleChoiceDialog = Mock(return_value=mode)
    show = Mock()
    monkeypatch.setattr(ui, 'show_toolkit_setup', show)
    monkeypatch.setattr(speech_preparation, 'choose_kx47_installation',
        Mock(side_effect=AssertionError('New setup asked for an already prepared installation.')))
    AudioStudioDialog.kx47_voice(view.studio)
    show.assert_called_once_with(view.studio)
    mode.Destroy.assert_called_once()
    choices = view.studio.wx.SingleChoiceDialog.call_args.args[-1]
    assert len(choices) == 6
    assert choices[5] == 'Налаштувати локальний OmniVoice із наданих файлів'
    view.studio._error.assert_not_called()


def change_during_modal(view, monkeypatch, stage, change):
    """Dispatch a genuine owner change from the modal event-loop boundary."""
    if stage == 'fields':
        original = ui.NativeDialogs.fields
        def changed_fields(*args, **kwargs):
            value = original(*args, **kwargs)
            change()
            return value
        monkeypatch.setattr(ui.NativeDialogs, 'fields', changed_fields)
        return
    attribute = ('FileDialog' if stage.startswith('file') else
                 'DirDialog' if stage == 'parent' else 'MessageDialog')
    factory = getattr(view.studio.wx, attribute)
    original = factory.side_effect
    def changed_picker(*args, **kwargs):
        dialog = original(*args, **kwargs)
        if view.dialogs[-1][0] == stage:
            result = dialog.ShowModal.return_value
            def modal():
                change()
                return result
            dialog.ShowModal.side_effect = modal
        return dialog
    factory.side_effect = changed_picker


@pytest.mark.parametrize('stage', ['file0', 'file1', 'file2', 'fields', 'parent', 'consent'])
def test_modal_controller_replacement_cannot_rebind_toolkit_authority(inputs, tmp_path, monkeypatch, stage):
    view = view_fixture(tmp_path, inputs, monkeypatch)
    original = view.studio.controller
    replacement = SimpleNamespace(private_root=original.private_root,
                                  _resource_broker=Mock(return_value=view.broker))
    change_during_modal(view, monkeypatch, stage,
                        lambda: setattr(view.studio, 'controller', replacement))
    ui.show_toolkit_setup(view.studio)
    assert view.queued == view.messages == []
    original._resource_broker.assert_not_called()
    replacement._resource_broker.assert_not_called()
    assert_unpublished(inputs)
    assert_closed(view)


@pytest.mark.parametrize('change', ['window', 'job', 'closed', 'closing', 'cancel'])
def test_modal_lifecycle_change_never_queues_copy(inputs, tmp_path, monkeypatch, change):
    view = view_fixture(tmp_path, inputs, monkeypatch)
    def changed():
        if change == 'cancel':
            view.studio.cancelled.set()
        else:
            attribute, value = {
                'window': ('dialog', object()), 'job': ('_job_token', object()),
                'closed': ('closed', True), 'closing': ('close_pending', True),
            }[change]
            setattr(view.studio, attribute, value)
    change_during_modal(view, monkeypatch, 'consent', changed)
    ui.show_toolkit_setup(view.studio)
    assert view.queued == view.messages == []
    view.studio.controller._resource_broker.assert_not_called()
    assert_unpublished(inputs)
    assert_closed(view)


def test_queued_copy_rejects_replaced_controller_even_at_same_library(inputs, tmp_path, monkeypatch):
    view = view_fixture(tmp_path, inputs, monkeypatch)
    original = view.studio.controller
    ui.show_toolkit_setup(view.studio)
    replacement = SimpleNamespace(private_root=original.private_root,
                                  _resource_broker=Mock(return_value=view.broker))
    view.studio.controller = replacement
    with pytest.raises(ValueError, match='selected library changed'):
        view.queued[0].work()
    original._resource_broker.assert_not_called()
    replacement._resource_broker.assert_not_called()
    assert_unpublished(inputs)


def test_completed_toolkit_is_retained_without_announcing_into_replaced_owner(inputs, tmp_path, monkeypatch):
    view = view_fixture(tmp_path, inputs, monkeypatch)
    ui.show_toolkit_setup(view.studio)
    receipt = view.queued[0].work()
    before = {path.relative_to(inputs[3]).as_posix(): path.read_bytes()
              for path in inputs[3].rglob('*') if path.is_file()}
    view.studio.controller = SimpleNamespace(private_root=view.root,
        _resource_broker=Mock(return_value=view.broker))
    with pytest.raises(ValueError, match='selected library changed'):
        view.queued[0].done(receipt)
    assert view.messages == []
    assert {path.relative_to(inputs[3]).as_posix(): path.read_bytes()
            for path in inputs[3].rglob('*') if path.is_file()} == before
