"""Actual profile handlers over the shared job owner; wx/audio boundaries named."""
from collections import deque
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.audio.cleanup import CleanupOwner
from carr_library.audio.engines import VoiceRegistry
from carr_library.audio.voice_profiles import ManagedVoiceEngine, VoiceProfileStore
from carr_library.ui import voice_profiles as ui
from carr_library.ui.transcription_dialog import TranscriptionSession
from tests.audio.voice_profile_fixtures import InstalledEngine, consent, prepared, wav
from tests.ui.test_transcription_dialog import Control, Frame


def view_fixture(tmp_path, *, store=None):
    root = store.library_root if store is not None else tmp_path / 'library'
    root.mkdir(exist_ok=True)
    frame, queue = Frame(root), deque()
    view = object.__new__(ui.VoiceProfilesDialog)
    view.frame, view.store = frame, store or VoiceProfileStore(root)
    view.rows, view.voices, view.registry = (), (), None
    view.revision, view.review, view._preview_epoch = 0, None, 0
    view._alive, view._cleanup_owner, view._content = True, None, None
    view._dialog_id = 501
    view.wx = SimpleNamespace(CallAfter=lambda callback, *args: queue.append((callback, args)),
        ID_OK=1, ID_YES=2, ID_CLOSE=3, YES_NO=4, NO_DEFAULT=8, ICON_WARNING=16,
        FD_SAVE=32, FD_OPEN=64, FD_FILE_MUST_EXIST=128)
    view.dialog = SimpleNamespace(IsModal=lambda: True, EndModal=Mock(), Destroy=Mock())
    view.player = SimpleNamespace(stop=Mock(), play=Mock(), close=Mock(), state='stopped')
    view.progress = SimpleNamespace(closed=False, media_action=Mock())
    view._unregister = Mock()
    keys = ('profiles', 'name', 'speaker', 'languages', 'authority', 'statement',
            'local', 'export_permission', 'listened', 'warnings', 'voices',
            'languages_listened', 'output_languages', 'password', 'details', 'status')
    view.fields = {key: Control('') for key in keys}
    view.list, view.voice_choice = view.fields['profiles'], view.fields['voices']
    view.details, view.status = view.fields['details'], view.fields['status']
    view.fields['authority'].SetSelection(0)
    for name in ('local', 'export_permission', 'listened', 'warnings', 'languages_listened'):
        view.fields[name].SetValue(False)
    view.buttons = {key: Control() for key in (
        'new', 'choose', 'record', 'preview', 'stop_preview', 'save', 'version',
        'voices', 'bind', 'export', 'import', 'revoke', 'delete', 'refresh', 'cancel', 'close')}
    view.session = TranscriptionSession(frame, dispatch=view.wx.CallAfter,
        changed=view.controls, report=view.report, close=view._finish_close)
    def pump():
        while queue:
            callback, args = queue.popleft()
            callback(*args)
    def finish():
        frame.finish()
        pump()
    return view, finish, pump


def ready_reference(view, path):
    view._reviewed(view.store.inspect_reference(path))
    view.fields['name'].SetValue('Named local reference Ω')
    view.fields['speaker'].SetValue('Synthetic speaker')
    view.fields['languages'].SetValue('uk, en')
    view.fields['statement'].SetValue(consent()['statement'])
    view.fields['local'].SetValue(True)
    view.fields['listened'].SetValue(True)
    view.fields['export_permission'].SetValue(True)


def selected_profile(view, saved):
    view.rows = (saved['profile'],)
    view.revision = saved['revision']
    view.list.SetItems(['Selected reviewed reference'])
    view.list.SetSelection(0)


def question(view, *, accepted):
    dialog = SimpleNamespace(ShowModal=lambda: view.wx.ID_YES if accepted else 0, Destroy=Mock())
    view.wx.MessageDialog = Mock(return_value=dialog)
    return dialog


def picker(view, path):
    dialog = SimpleNamespace(ShowModal=lambda: view.wx.ID_OK, GetPath=lambda: str(path), Destroy=Mock())
    view.wx.FileDialog = Mock(return_value=dialog)
    return dialog


def test_save_uses_real_storage_only_inside_the_existing_frame_worker(tmp_path):
    view, finish, pump = view_fixture(tmp_path)
    original = wav(tmp_path / 'original.wav')
    ready_reference(view, original)
    view.save_new()
    assert view.store.snapshot().profiles == () and view.session.busy
    assert len(view.frame.calls) == 1 and not view.buttons['save'].enabled
    finish()
    saved = view.store.snapshot()
    assert len(saved.profiles) == 1 and saved.profiles[0]['versions'][0]['name'] == 'Named local reference Ω'
    assert view.session.busy and len(view.frame.calls) == 2  # Explicit post-save refresh.
    finish()
    assert 'Reference profile saved.' in view.status.value
    assert 'generation remains not configured' in view.status.value
    assert not view.fields['local'].value and not view.fields['listened'].value
    assert view.review is None and not view.store.activation_path.exists() and original.is_file()


@pytest.mark.parametrize('missing', ['local', 'listened'])
def test_handler_cannot_replace_explicit_consent_or_listening_review(tmp_path, missing):
    view, finish, pump = view_fixture(tmp_path)
    ready_reference(view, wav(tmp_path / 'original.wav'))
    view.fields[missing].SetValue(False)
    view.save_new()
    finish()
    assert view.store.snapshot().profiles == () and not view.session.busy
    assert view.status.value and len(view.frame.calls) == 1 and not view.store.activation_path.exists()


def test_profile_selection_rechecks_real_bytes_and_clears_prior_review_authority(tmp_path):
    store, original, saved = prepared(tmp_path)
    view, finish, pump = view_fixture(tmp_path, store=store)
    selected_profile(view, saved)
    for name in ('local', 'listened', 'warnings', 'languages_listened'):
        view.fields[name].SetValue(True)
    view.selected()
    assert view.review is None and all(not view.fields[name].value
        for name in ('local', 'listened', 'warnings', 'languages_listened'))
    finish()
    assert view.review.sha256 == saved['profile']['versions'][0]['reference']['sha256']
    assert 'do not assess speaker identity' in view.details.value and view.fields['local'].value is False
    assert view.player.stop.call_count == 1 and original.is_file()


def test_installed_voice_review_uses_composed_registry_base_and_explicit_language_check(tmp_path, monkeypatch):
    store, original, saved = prepared(tmp_path)
    view, finish, pump = view_fixture(tmp_path, store=store)
    selected_profile(view, saved)
    view.selected()
    finish()
    assert view.review.sha256 == saved['profile']['versions'][0]['reference']['sha256']
    engine = InstalledEngine()
    engine.languages = (*engine.languages, 'ja')
    base = VoiceRegistry((engine,))
    composed = VoiceRegistry((engine, ManagedVoiceEngine(store, base)))
    monkeypatch.setattr(ui, 'configured_voice_registry', lambda root: composed)
    view.refresh_voices()
    finish()
    assert view.registry is base and [voice.id for voice in view.voices] == ['fixture:installed']
    view.voice_choice.SetSelection(0)
    view.fields['local'].SetValue(True)
    view.fields['listened'].SetValue(True)
    view.fields['output_languages'].SetValue('ja')
    view.bind_voice()
    finish()
    assert store._bindings() == {} and 'each selected output language' in view.status.value
    view.fields['languages_listened'].SetValue(True)
    view.bind_voice()
    finish()
    finish()
    assert store._bindings()[saved['profile']['id']]['voice_id'] == 'fixture:installed'
    assert store._bindings()[saved['profile']['id']]['languages'] == ['ja']
    assert 'Installed voice bound.' in view.status.value and 'Reload Studio' in view.status.value
    assert len(composed.voices()) == 2 and engine.calls == []


@pytest.mark.parametrize('action', ['revoke', 'delete', 'export'])
def test_sensitive_handlers_use_native_default_no_and_publish_nothing_on_decline(tmp_path, action):
    store, original, saved = prepared(tmp_path)
    view, finish, pump = view_fixture(tmp_path, store=store)
    selected_profile(view, saved)
    dialog = question(view, accepted=False)
    before = store.path.read_bytes()
    getattr(view, action)()
    style = view.wx.MessageDialog.call_args.args[-1]
    assert style & view.wx.NO_DEFAULT and style & view.wx.YES_NO
    dialog.Destroy.assert_called_once()
    assert view.frame.calls == [] and store.path.read_bytes() == before and original.is_file()


def test_accepted_revoke_is_durable_and_keeps_original_bytes(tmp_path):
    store, original, saved = prepared(tmp_path)
    view, finish, pump = view_fixture(tmp_path, store=store)
    selected_profile(view, saved)
    question(view, accepted=True)
    before = original.read_bytes()
    view.revoke()
    assert store.snapshot().profile(saved['profile']['id'])['state'] == 'prepared'
    finish()
    finish()
    assert store.snapshot().profile(saved['profile']['id'])['state'] == 'revoked'
    assert 'Voice use revoked.' in view.status.value and original.read_bytes() == before


def test_protected_handlers_clear_passphrase_and_use_actual_authenticated_exchange(tmp_path):
    store, original, saved = prepared(tmp_path)
    view, finish, pump = view_fixture(tmp_path, store=store)
    selected_profile(view, saved)
    question(view, accepted=True)
    exported = tmp_path / 'reviewed.carrvoice'
    picker(view, exported)
    view.fields['password'].SetValue('Explicit local fixture password Ω')
    view.export()
    assert view.fields['password'].value == '' and not exported.exists()
    finish()
    assert exported.is_file() and 'Protected reference exported:' in view.status.value
    recipient_dir = tmp_path / 'recipient'
    recipient_dir.mkdir()
    recipient, imported, pump_recipient = view_fixture(recipient_dir)
    picker(recipient, exported)
    recipient.fields['password'].SetValue('Explicit local fixture password Ω')
    recipient.import_protected()
    assert recipient.fields['password'].value == '' and recipient.store.snapshot().profiles == ()
    imported()
    imported()
    assert recipient.store.snapshot().profile(saved['profile']['id']) == saved['profile']
    assert recipient.store._bindings() == {} and not recipient.store.activation_path.exists()
    assert 'bind locally before use' in recipient.status.value


def test_global_cancel_and_changed_library_prevent_save_publication(tmp_path):
    view, finish, pump = view_fixture(tmp_path)
    ready_reference(view, wav(tmp_path / 'original.wav'))
    view.save_new()
    view.session.stop()
    view.frame.operation_progress.request_cancel.assert_called_once()
    finish()
    assert view.store.snapshot().profiles == () and view.status.value.startswith('Stopped.')
    view.frame.library = SimpleNamespace(root=tmp_path / 'other-library')
    before = len(view.frame.calls)
    view.save_new()
    assert len(view.frame.calls) == before and view.store.snapshot().profiles == ()


def test_reference_preview_waits_for_reverification_and_uses_existing_media_handoff(tmp_path):
    view, finish, pump = view_fixture(tmp_path)
    original = wav(tmp_path / 'original.wav')
    ready_reference(view, original)
    requests = []
    def media(action, *, alive, failed):
        request = SimpleNamespace(close=Mock(), action=action, alive=alive, failed=failed)
        requests.append(request)
        return request
    view.progress.media_action = media
    view.preview()
    view.player.play.assert_not_called()
    finish()
    assert len(requests) == 1 and requests[0].alive()
    requests[0].action()
    view.player.play.assert_called_once_with(original)
    view.stop_preview()
    requests[0].close.assert_called_once()
    assert not requests[0].alive()


def test_pending_reference_preview_keeps_status_readable_and_playback_stop_available(tmp_path):
    from carr_library.ui.operation_progress import OperationProgress
    from tests.ui.test_operation_progress import Control as ProgressControl, NativeBoundary, Notifications

    view, finish, pump = view_fixture(tmp_path)
    original = wav(tmp_path / 'original.wav')
    ready_reference(view, original)
    native = NativeBoundary()
    native.active = view.frame
    presenter = OperationProgress(view.frame, ProgressControl(), ProgressControl(),
        wx_module=native, notifications=Notifications(), start_timer=False)
    view.progress = presenter
    try:
        # Positive control through the real media handoff: a reviewed current
        # preview starts, so the stopped case cannot pass by disabling all sound.
        view.preview()
        finish()
        view.player.play.assert_called_once_with(original)
        view.preview()
        assert view.session.busy
        assert view.status.enabled and view.details.enabled
        assert view.buttons['stop_preview'].enabled and view.buttons['cancel'].enabled
        assert not view.fields['name'].enabled and not view.fields['local'].enabled
        assert not view.buttons['preview'].enabled and not view.buttons['save'].enabled
        stopped_before = view.player.stop.call_count
        view.stop_preview_clicked()
        assert view.player.stop.call_count == stopped_before + 1
        finish()
        # The late completed verification reaches ordinary OperationProgress;
        # its invalidated preview must never call the player again.
        view.player.play.assert_called_once_with(original)
        assert view._content.closed and not presenter._requests and not presenter._holds
        assert not view.session.busy and not view.session.cancel.is_set()
    finally:
        presenter.close()


def test_active_reference_can_stop_during_profile_refresh_without_cancelling_worker(tmp_path):
    view, finish, pump = view_fixture(tmp_path)
    ready_reference(view, wav(tmp_path / 'original.wav'))
    active = SimpleNamespace(close=Mock())
    view._content = active
    view.player.state = 'playing'
    view.refresh()
    assert view.session.busy and view.buttons['stop_preview'].enabled
    assert view.status.enabled and view.details.enabled
    view.stop_preview_clicked()
    active.close.assert_called_once()
    view.player.stop.assert_called_once()
    assert view.session.busy and not view.session.cancel.is_set()
    finish()
    assert not view.session.busy and view.status.enabled and view.details.enabled


def test_modal_close_keeps_same_native_cleanup_owner_until_confirmed_quiet(tmp_path, monkeypatch):
    view, finish, pump = view_fixture(tmp_path)
    quiet = [False]
    attempts = []
    def close_player():
        attempts.append(True)
        return quiet[0]
    view.player.close = close_player
    owners = []
    def retain(attempt, *, message, callbacks):
        assert attempt is close_player
        owner = CleanupOwner(attempt)
        for callback in callbacks:
            owner.add_quiescent_callback(callback)
        owners.append(owner)
        return SimpleNamespace(cleanup_owner=owner)
    monkeypatch.setattr(ui, 'pending_cleanup', retain)
    event = SimpleNamespace(CanVeto=lambda: True, Veto=Mock())
    unregistered = view._unregister
    view.close(event)
    event.Veto.assert_called_once()
    assert view.session.closed and len(owners) == 1 and view._cleanup_owner is owners[0]
    view.dialog.EndModal.assert_not_called()
    assert owners[0].close() is False
    unregistered.assert_not_called()
    quiet[0] = True
    assert owners[0].close() is True
    view.dialog.EndModal.assert_not_called()  # Native completion is dispatched to the GUI owner.
    pump()
    unregistered.assert_called_once()
    view.dialog.EndModal.assert_called_once_with(view.wx.ID_CLOSE)


def test_native_destroy_identity_cancels_late_worker_delivery_without_touching_child_events(tmp_path, monkeypatch):
    view, finish, pump = view_fixture(tmp_path)
    retained = Mock(return_value=SimpleNamespace(cleanup_owner=object()))
    monkeypatch.setattr(ui, 'pending_cleanup', retained)
    child = SimpleNamespace(GetId=lambda: view._dialog_id + 1, Skip=Mock())
    view.destroyed(child)
    assert view._alive and not view.session.closed
    view.refresh()
    before = view.status.value
    actual = SimpleNamespace(GetId=lambda: view._dialog_id, Skip=Mock())
    view.destroyed(actual)
    assert not view._alive and view.session.closed and view.session.stopped()
    finish()
    assert view.status.value == before and view.rows == ()
    assert retained.call_count == 1
    child.Skip.assert_called_once()
    actual.Skip.assert_called_once()


def test_native_stop_failure_is_reported_without_starting_another_preview(tmp_path):
    view, finish, pump = view_fixture(tmp_path)
    ready_reference(view, wav(tmp_path / 'original.wav'))
    original_review = view.review
    view.player.stop.side_effect = RuntimeError('Named native device is still stopping.')
    view.new_reference()
    assert view.review is original_review and 'still stopping' in view.status.value
    view.preview()
    assert view.frame.calls == [] and 'still stopping' in view.status.value
    view.stop_preview_clicked()
    assert 'still stopping' in view.status.value
