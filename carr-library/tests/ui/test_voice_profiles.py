"""Voice UI handlers bind current reviewed identities and own worker lifetimes."""
from collections import deque
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest

from carr_library.ui import voice_profiles as ui
from carr_library.ui.transcription_v43_dialog import TranscriptionSession
from tests.ui.test_transcription_v43_dialog import Control, Frame


class Label(Control):
    SetLabel = Control.SetValue


def reference(*, identity='a' * 32, digest='b' * 64):
    return {'id': identity, 'name': 'Explicit speaker reference', 'document_sha256': digest,
        'revision': 1, 'state': 'active', 'status': 'PREPARED_REFERENCE',
        'runtime_admission': 'NOT_CHECKED', 'package_binding': None, 'inspection': None,
        'audio': {'sha256': 'c' * 64, 'sample_rate': 16000, 'channels': 1,
                  'duration_seconds': 1.0},
        'consent': {'speaker': 'Explicit speaker', 'authority': 'self',
            'rights_basis': 'Synthetic explicitly asserted permission',
            'uses': ['prepare', 'synthesize', 'export'], 'issued_utc': '2026-01-01T00:00:00Z',
            'expires_utc': None, 'attested': True}}


def package():
    return {'engine': 'holos', 'id': 'sample-voice', 'version': '1.0.0',
            'manifest_sha256': 'd' * 64}


def profile():
    return SimpleNamespace(id='e' * 32, engine='dordiai-voices',
                           name='Reviewed local runtime', enabled=True)


def fixture(tmp_path):
    frame, queue = Frame(tmp_path), deque()
    view = object.__new__(ui.VoiceProfilesDialog)
    view.frame = frame
    view.references = SimpleNamespace(**{name: Mock() for name in (
        'list', 'get', 'prepare_import', 'prepare_recording', 'review', 'preview',
        'renew_consent', 'request_revocation', 'delete_reference')})
    view.packages = SimpleNamespace(**{name: Mock() for name in (
        'inspect', 'list', 'install', 'activate', 'deactivate', 'delete', 'export', 'review', 'readmit')})
    view.profile_store = SimpleNamespace(snapshot=Mock(return_value=SimpleNamespace(profiles=(profile(),))))
    view.rows, view.profiles = (reference(),), (profile(),)
    view.installed = ({'package': package(), 'name': 'Prepared sample', 'state': 'active'},)
    view.source = view.inspected = view.runtime_review = None
    view.wx = SimpleNamespace(CallAfter=lambda callback, *args: queue.append((callback, args)))
    for name in ('reference_list', 'name', 'speaker', 'authority', 'rights', 'expiry',
                 'no_expiry', 'attest', 'threshold', 'minimum', 'profile', 'package_list',
                 'protected', 'runtime_name', 'reference_details', 'package_details',
                 'runtime_details', 'status'):
        setattr(view, name, Control(''))
    view.source_label = Label('')
    view.uses = {key: Control(True) for key in ('prepare', 'synthesize', 'export')}
    view.editors = (view.reference_list, view.name, view.speaker, view.authority, view.attest,
                    view.profile, view.package_list)
    view.buttons = {key: Control() for key in (
        'refresh', 'import', 'record', 'prepare', 'review', 'preview', 'renew', 'revoke',
        'delete_reference', 'engines', 'list_packages', 'inspect', 'install', 'activate',
        'deactivate', 'delete_package', 'export', 'review_runtime', 'readmit', 'stop', 'close')}
    view.reference_list.SetSelection(0)
    view.profile.SetSelection(0)
    view.package_list.SetSelection(0)
    view.threshold.SetValue('-45')
    view.minimum.SetValue('0.5')
    view.session = TranscriptionSession(frame, dispatch=view.wx.CallAfter,
        changed=view.controls, report=view.report, close=Mock())
    view.reference_selected()
    view.runtime_name.SetValue(profile().name)
    def pump():
        while queue:
            callback, args = queue.popleft()
            callback(*args)
    def finish():
        frame.finish()
        pump()
    return view, finish, pump


def test_reference_change_clears_previous_consent_attestation_and_package_approvals(tmp_path):
    view, _, _ = fixture(tmp_path)
    view.rows += (reference(identity='f' * 32, digest='1' * 64),)
    view.source = ('import', tmp_path / 'old.wav')
    view.attest.SetValue(True)
    view.inspected, view.runtime_review = object(), object()
    view.reference_list.SetSelection(1)
    view.reference_selected()
    assert view.source is view.inspected is view.runtime_review is None
    assert view.attest.GetValue() is False
    assert not view.buttons['install'].enabled and not view.buttons['readmit'].enabled
    assert '1' * 64 in view.reference_details.GetValue()
    assert 'NOT_CHECKED' in view.reference_details.GetValue()


def test_profile_change_drops_old_package_inventory_and_readmission_authority(tmp_path):
    view, _, _ = fixture(tmp_path)
    view.inspected, view.runtime_review = object(), object()
    view.profile_selected()
    assert view.installed == () and view.package_list.items == []
    assert view.inspected is view.runtime_review is None
    assert not view.buttons['activate'].enabled and not view.buttons['readmit'].enabled


@pytest.mark.parametrize('change', ['authority', 'attestation', 'expiry', 'prepare-use'])
def test_missing_explicit_consent_choice_cannot_start_preparation(tmp_path, change):
    view, _, _ = fixture(tmp_path)
    view.source = ('import', tmp_path / 'selected.wav')
    view.attest.SetValue(True)
    if change == 'authority':
        view.authority.SetSelection(-1)
    elif change == 'attestation':
        view.attest.SetValue(False)
    elif change == 'expiry':
        view.no_expiry.SetValue(False)
        view.expiry.SetValue('')
    else:
        view.uses['prepare'].SetValue(False)
    view.prepare()
    assert not view.frame.calls and not view.session.busy
    view.references.prepare_import.assert_not_called()


def test_recording_preparation_passes_verified_id_and_current_consent_to_owned_worker(tmp_path):
    view, finish, _ = fixture(tmp_path)
    selected_id = '2' * 32
    view._set_source('recording', selected_id)
    assert view.attest.GetValue() is False
    view.attest.SetValue(True)
    view.references.prepare_recording.return_value = reference(identity='3' * 32, digest='4' * 64)
    view.prepare()
    view.references.prepare_recording.assert_not_called()
    assert view.session.busy and not view.buttons['prepare'].enabled
    finish()
    call = view.references.prepare_recording.call_args
    assert call.args == (selected_id,)
    assert call.kwargs['name'] == 'Explicit speaker reference'
    assert call.kwargs['consent']['attested'] is True
    assert call.kwargs['consent']['uses'] == ['prepare', 'synthesize', 'export']
    assert call.kwargs['threshold_dbfs'] == -45 and call.kwargs['minimum_seconds'] == .5
    assert call.kwargs['cancelled'] == view.session.stopped
    assert 'PREPARED_REFERENCE' in view.status.GetValue()
    assert view.attest.GetValue() is False
    view.references.prepare_import.assert_not_called()


def test_reference_preview_uses_held_service_identity_and_reports_unavailable_truthfully(tmp_path):
    view, finish, _ = fixture(tmp_path)
    view.references.preview.return_value = {'status': 'UNAVAILABLE'}
    view.preview()
    view.references.preview.assert_not_called()
    finish()
    call = view.references.preview.call_args
    assert call.args == ('a' * 32,)
    assert call.kwargs['expected_sha256'] == 'b' * 64
    assert call.kwargs['cancelled'] == view.session.stopped
    assert call.kwargs['progress_hub'] is None
    assert 'UNAVAILABLE' in view.status.GetValue()
    assert 'COMPLETED' not in view.status.GetValue()
    view.references.get.assert_not_called()


def test_reference_recheck_binds_the_saved_document_and_keeps_measurement_only_status(tmp_path):
    view, finish, _ = fixture(tmp_path)
    view.references.review.return_value = dict(reference(), inspection_is_saved=False)
    view.review()
    finish()
    call = view.references.review.call_args
    assert call.args == ('a' * 32,)
    assert call.kwargs['expected_sha256'] == 'b' * 64
    assert call.kwargs['threshold_dbfs'] == -45 and call.kwargs['minimum_seconds'] == .5
    assert 'receipt is unchanged' in view.status.GetValue()


def test_close_waits_for_reference_playback_and_cancellation_to_settle(tmp_path):
    view, finish, _ = fixture(tmp_path)
    def play(*args, **kwargs):
        assert kwargs['cancelled']()
        return {'status': 'CANCELLED'}
    view.references.preview.side_effect = play
    view.preview()
    event = SimpleNamespace(CanVeto=lambda: True, Veto=Mock())
    view.close(event)
    event.Veto.assert_called_once()
    assert view.session.busy and not view.session.closed
    finish()
    assert view.session.closed and not view.session.busy
    view.session.close_dialog.assert_called_once()
    assert 'Reference playback: CANCELLED' not in view.status.GetValue()


def test_library_change_before_worker_refuses_old_reference_service(tmp_path):
    view, finish, _ = fixture(tmp_path)
    view.preview()
    view.frame.library = SimpleNamespace(root=tmp_path / 'other-library')
    finish()
    view.references.preview.assert_not_called()
    assert view.session.closed
    view.session.close_dialog.assert_called_once()


def test_install_uses_exact_inspected_source_and_reference_without_automatic_readmission(tmp_path):
    view, finish, _ = fixture(tmp_path)
    source = tmp_path / 'prepared.zip'
    review = {'package': package(), 'source_sha256': '5' * 64, 'protected': False}
    view.inspected = (profile().id, source, review)
    view.packages.install.return_value = {'status': 'WAITING_RUNTIME_REVIEW'}
    view.refresh = Mock()
    view.install()
    view.packages.install.assert_not_called()
    finish()
    view.packages.install.assert_called_once_with(profile().id, 'a' * 32,
        expected_reference_sha256='b' * 64, source=source,
        expected_source_sha256='5' * 64, package=package(), passphrase=None,
        cancelled=view.session.stopped)
    view.packages.readmit.assert_not_called()
    assert view.inspected is None
    assert 'WAITING_RUNTIME_REVIEW' in view.status.GetValue()
    assert view.refresh.call_count == 1


def test_inspection_for_a_different_runtime_cannot_install(tmp_path):
    view, _, _ = fixture(tmp_path)
    view.inspected = ('6' * 32, tmp_path / 'prepared.zip',
                      {'package': package(), 'source_sha256': '5' * 64, 'protected': False})
    view.install()
    assert not view.frame.calls
    view.packages.install.assert_not_called()


def test_protected_install_prompts_again_and_never_puts_secret_in_status(tmp_path):
    view, finish, _ = fixture(tmp_path)
    source = tmp_path / 'transfer.carrvoice'
    view.inspected = (profile().id, source,
        {'package': package(), 'source_sha256': '5' * 64, 'protected': True})
    view._secret = Mock(return_value='PRIVATE synthetic passphrase')
    view.packages.install.return_value = {'status': 'INCOMPLETE_RETAINED'}
    view.refresh = Mock()
    view.install()
    view._secret.assert_called_once_with()
    finish()
    assert view.packages.install.call_args.kwargs['passphrase'] == 'PRIVATE synthetic passphrase'
    assert 'PRIVATE' not in view.status.GetValue()
    assert 'INCOMPLETE_RETAINED' in view.status.GetValue()
    view.packages.readmit.assert_not_called()


def test_pending_revocation_routes_to_owner_deactivation_with_current_reference_revision(tmp_path):
    view, finish, _ = fixture(tmp_path)
    view.rows = (dict(reference(digest='7' * 64), status='REVOCATION_PENDING',
                      state='revocation_pending'),)
    view.packages.deactivate.return_value = {'status': 'WAITING_RUNTIME_REVIEW'}
    view.refresh = Mock()
    view.deactivate()
    finish()
    view.packages.deactivate.assert_called_once_with(profile().id, 'a' * 32,
        expected_reference_sha256='7' * 64, package=package(), cancelled=view.session.stopped)
    view.references.delete_reference.assert_not_called()
    view.packages.readmit.assert_not_called()


@pytest.mark.parametrize('approve', [False, True])
def test_readmission_is_separate_explicit_approval_of_both_exact_proposal_hashes(tmp_path, approve):
    view, finish, _ = fixture(tmp_path)
    proposal = {'inventory_sha256': '8' * 64, 'proposed_manifest_sha256': '9' * 64}
    view.runtime_review = (profile().id, proposal)
    view._confirm = Mock(return_value=approve)
    view.packages.readmit.return_value = {'status': 'READMITTED'}
    view.refresh = Mock()
    view.readmit()
    assert '8' * 64 in view._confirm.call_args.args[1]
    assert '9' * 64 in view._confirm.call_args.args[1]
    if not approve:
        assert not view.frame.calls
        view.packages.readmit.assert_not_called()
    else:
        view.packages.readmit.assert_not_called()
        finish()
        view.packages.readmit.assert_called_once_with(profile().id,
            expected_inventory_sha256='8' * 64, expected_manifest_sha256='9' * 64,
            name=profile().name, cancelled=view.session.stopped)
        assert view.runtime_review is None and view.refresh.call_count == 1


def test_missing_runtime_proposal_cannot_readmit(tmp_path):
    view, _, _ = fixture(tmp_path)
    view.readmit()
    assert not view.frame.calls
    view.packages.readmit.assert_not_called()


def test_delete_reference_needs_explicit_approval_and_does_not_delete_original_input(tmp_path):
    view, finish, _ = fixture(tmp_path)
    view.rows = (dict(reference(), status='REVOKED', state='revoked'),)
    view._confirm = Mock(return_value=True)
    deleted = dict(reference(digest='0' * 64), status='DELETED', state='deleted',
                   consent=None, inspection=None, name='Deleted reference')
    view.references.delete_reference.return_value = deleted
    view.delete_reference()
    assert 'earlier backups are separate copies' in view._confirm.call_args.args[1]
    finish()
    view.references.delete_reference.assert_called_once_with('a' * 32,
        expected_sha256='b' * 64, cancelled=view.session.stopped)
    view.packages.delete.assert_not_called()
    assert 'DELETED' in view.status.GetValue()


def test_package_deletion_confirmation_describes_all_owner_versions(tmp_path):
    view, finish, _ = fixture(tmp_path)
    view._confirm = Mock(return_value=False)
    view.delete_package()
    assert 'all its retained installed versions' in view._confirm.call_args.args[1]
    assert not view.frame.calls
    view.packages.delete.assert_not_called()


def test_failed_mutation_does_not_report_readmission_or_delete_reference(tmp_path):
    view, finish, _ = fixture(tmp_path)
    view.packages.activate.side_effect = ValueError('The selected package revision changed.')
    view.activate()
    finish()
    assert 'changed' in view.status.GetValue()
    assert 'readmitted' not in view.status.GetValue()
    view.packages.readmit.assert_not_called()
    view.references.delete_reference.assert_not_called()


def test_voice_profile_menu_is_semantic_idempotent_and_never_starts_runtime_on_install(monkeypatch):
    from carr_library.ui import keyboard_settings
    menu = SimpleNamespace(items=[])
    def append(identifier, caption):
        item = SimpleNamespace(identifier=100 + len(menu.items), caption=caption)
        menu.items.append(item)
        return item
    menu.Append = append
    frame = SimpleNamespace(menu_bar=SimpleNamespace(GetMenuCount=lambda: 1,
        GetMenuLabel=lambda index: '&Audio', GetMenu=lambda index: menu), Bind=Mock())
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(ID_ANY=-1, EVT_MENU=object()))
    registered, show = Mock(), Mock()
    monkeypatch.setattr(keyboard_settings, 'register_menu_command', registered)
    monkeypatch.setattr(ui, 'show_voice_profiles', show)
    action = ui.install_voice_profile_actions(frame)
    assert ui.install_voice_profile_actions(frame) is action
    assert len(menu.items) == registered.call_count == 1
    assert registered.call_args.args[1].command_id == 'audio.voice-profiles'
    show.assert_not_called()
    action()
    show.assert_called_once_with(frame)


def test_busy_application_cannot_open_another_voice_profile_worker(monkeypatch):
    constructor = Mock()
    monkeypatch.setattr(ui, 'VoiceProfilesDialog', constructor)
    frame = SimpleNamespace(working=True, _closing=False, report=Mock())
    assert ui.show_voice_profiles(frame) is None
    constructor.assert_not_called()
    frame.report.assert_called_once()


def test_retained_preview_cleanup_keeps_worker_and_close_pending_until_exact_owner_confirms(tmp_path):
    from threading import Event, Thread
    from carr_library.audio.cleanup import AudioCleanupPending, CleanupOwner
    view, _, pump = fixture(tmp_path)
    attempted, release = Event(), Event()
    def close_owned():
        attempted.set()
        return release.is_set()
    owner = CleanupOwner(close_owned)
    pending = AudioCleanupPending('Exact selected preview owner remains live.', cleanup_owner=owner)
    view.references.preview.side_effect = pending
    view.preview()
    view.close()
    worker = Thread(target=view.frame.finish)
    worker.start()
    try:
        assert attempted.wait(5)
        assert not owner.quiescent and view.session.busy and not view.session.closed
        assert worker.is_alive()
        release.set()
        worker.join(5)
        assert not worker.is_alive() and owner.quiescent
        pump()
        assert view.session.closed and not view.session.busy
        view.references.preview.assert_called_once()
    finally:
        release.set()
        worker.join(5)


@pytest.mark.parametrize('interrupted', [False, True])
def test_committed_reference_result_updates_current_revision_with_review_warning(tmp_path, interrupted):
    from carr_library.audio.voice_references import VoiceReferenceCommittedError
    view, finish, _ = fixture(tmp_path)
    saved = reference(digest='6' * 64)
    if interrupted:
        error = KeyboardInterrupt()
        error.committed_result = saved
    else:
        error = VoiceReferenceCommittedError('The renewal was saved before cleanup failed.', saved)
    view.attest.SetValue(True)
    view.references.renew_consent.side_effect = error
    view.renew()
    finish()
    assert view.rows[0]['document_sha256'] == '6' * 64
    assert 'needs review' in view.status.GetValue()
    assert 'No operation was retried' in view.status.GetValue()
    assert ('Cancellation was observed' in view.status.GetValue()) is interrupted
    assert view.attest.GetValue() is False
    view.references.renew_consent.assert_called_once()


def test_typed_committed_package_receipt_is_preserved_without_automatic_readmission(tmp_path):
    view, finish, _ = fixture(tmp_path)
    error = RuntimeError('A later retained-stage close failed.')
    error.result = SimpleNamespace(to_dict=lambda: {'status': 'WAITING_RUNTIME_REVIEW',
                                                   'action': 'activate'})
    view.packages.activate.side_effect = error
    view.refresh = Mock()
    view.activate()
    finish()
    assert 'WAITING_RUNTIME_REVIEW' in view.status.GetValue()
    assert 'needs review' in view.status.GetValue()
    view.refresh.assert_called_once()
    view.packages.readmit.assert_not_called()
    view.packages.activate.assert_called_once()


def test_factual_clipping_boolean_is_not_presented_as_a_sample_count():
    value = reference()
    value['inspection'] = {'peak': {'peak': 1.0, 'clipped': True},
        'silence': {'interval_count': 1, 'retained_interval_count': 1}, 'warnings': []}
    description = ui.reference_description(value)
    assert 'clipping threshold reached: yes' in description
    assert 'clipped samples' not in description


@pytest.mark.parametrize('cancelled', [False, True])
def test_committed_warning_pauses_actual_progress_instead_of_announcing_verified_completion(cancelled):
    from carr_library.audio.voice_operation import CommittedVoiceOutcome
    from carr_library.progress import ProgressHub, finish_result
    reporter = ProgressHub().start('Saved voice change requiring review', total=1)
    reporter.update(completed=1)
    outcome = CommittedVoiceOutcome({'status': 'WAITING_RUNTIME_REVIEW'}, cancelled=cancelled)
    assert outcome.status == 'review_required'
    finish_result(reporter, outcome, cancelled=cancelled)
    assert reporter.event.state == 'paused'
    assert reporter.event.percent != 100
