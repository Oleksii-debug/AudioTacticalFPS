"""Explicit CLI routing, identities, private secrets and the real reference lifecycle."""
from datetime import datetime, timezone
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import wave

import pytest

from carr_library import voice_profiles_cli as cli
from carr_library.audio import voice_references, voice_package_maintenance


def package():
    return {'engine': 'holos', 'id': 'sample-voice', 'version': '1.0.0',
            'manifest_sha256': 'd' * 64}


def consent():
    return {'speaker': 'Synthetic speaker', 'authority': 'self',
        'rights_basis': 'Synthetic explicit speaker assertion for this local test',
        'uses': ['prepare', 'synthesize', 'export'],
        'issued_utc': '2020-01-01T00:00:00Z', 'expires_utc': None, 'attested': False}


def write_json(path, document):
    path.write_text(json.dumps(document), encoding='utf-8')
    return path


@pytest.fixture
def state(tmp_path, monkeypatch):
    from carr_library import native_runtime
    root = tmp_path / 'library'
    root.mkdir()
    references = SimpleNamespace(**{name: Mock(return_value={'status': 'OBSERVED'}) for name in (
        'list', 'get', 'review', 'preview', 'prepare_import', 'prepare_recording',
        'renew_consent', 'request_revocation', 'delete_reference')})
    packages = SimpleNamespace(**{name: Mock(return_value={'status': 'WAITING_RUNTIME_REVIEW'}) for name in (
        'inspect', 'list', 'review', 'readmit', 'install', 'activate', 'deactivate', 'delete', 'export')})
    native = SimpleNamespace(close=Mock())
    monkeypatch.setattr(native_runtime, 'activate_bundled_runtime', Mock(return_value=native))
    reference_factory, package_factory = Mock(return_value=references), Mock(return_value=packages)
    monkeypatch.setattr(voice_references, 'VoiceReferenceService', reference_factory)
    monkeypatch.setattr(voice_package_maintenance, 'VoicePackageService', package_factory)
    return SimpleNamespace(root=root, references=references, packages=packages, native=native,
        reference_factory=reference_factory, package_factory=package_factory,
        argv=['--data-dir', str(root)])


def test_main_entrypoint_routes_voice_profiles_with_the_existing_trust_context(state, monkeypatch):
    from carr_library import __main__ as entrypoint
    routed = Mock(return_value=19)
    monkeypatch.setattr(cli, 'main', routed)
    controller = object()
    assert entrypoint.main(['voice-profiles', *state.argv, 'list'], trust_controller=controller) == 19
    routed.assert_called_once_with([*state.argv, 'list'], trust_controller=controller)


@pytest.mark.parametrize('command,extra,expected', [
    ('get', [], {'verify_audio': True}),
    ('review', ['--reference-sha256', 'b' * 64, '--threshold-dbfs', '-45', '--minimum-seconds', '.5'],
        {'expected_sha256': 'b' * 64, 'threshold_dbfs': -45.0, 'minimum_seconds': .5}),
    ('preview', ['--reference-sha256', 'b' * 64], {'expected_sha256': 'b' * 64}),
])
def test_reference_commands_route_current_identity_and_close_native_lifetime(state, capsys, command, extra, expected):
    assert cli.main([*state.argv, command, 'a' * 32, *extra]) == 0
    call = getattr(state.references, command).call_args
    assert call.args == ('a' * 32,)
    assert all(call.kwargs[key] == value for key, value in expected.items())
    if command == 'preview':
        assert call.kwargs['cancelled']() is False
    assert json.loads(capsys.readouterr().out)['status'] == 'OBSERVED'
    state.native.close.assert_called_once()


@pytest.mark.parametrize('command,source', [('prepare-import', 'selected.wav'),
                                           ('prepare-recording', 'a' * 32)])
def test_prepare_requires_current_attestation_and_explicit_measurements(state, tmp_path, capsys, command, source):
    document = write_json(tmp_path / 'consent.json', consent())
    assert cli.main([*state.argv, command, source, '--name', 'Explicit reference',
        '--consent', str(document), '--attest', '--threshold-dbfs', '-48',
        '--minimum-seconds', '.75']) == 0
    method = state.references.prepare_import if command == 'prepare-import' else state.references.prepare_recording
    call = method.call_args
    assert call.args == ((Path(source) if command == 'prepare-import' else source),)
    assert call.kwargs['consent'] == dict(consent(), attested=True)
    assert call.kwargs['threshold_dbfs'] == -48 and call.kwargs['minimum_seconds'] == .75
    assert call.kwargs['name'] == 'Explicit reference'
    assert json.loads(capsys.readouterr().out)['status'] == 'OBSERVED'


def test_missing_attestation_fails_argument_parsing_before_native_or_service(state, tmp_path):
    document = write_json(tmp_path / 'consent.json', consent())
    with pytest.raises(SystemExit) as error:
        cli.main([*state.argv, 'prepare-recording', 'a' * 32, '--name', 'Reference',
            '--consent', str(document), '--threshold-dbfs', '-48', '--minimum-seconds', '.75'])
    assert error.value.code == 2
    state.reference_factory.assert_not_called()
    state.native.close.assert_not_called()


def test_renewal_carries_new_assertion_and_exact_prior_document_hash(state, tmp_path, capsys):
    document = write_json(tmp_path / 'consent.json', consent())
    assert cli.main([*state.argv, 'renew-consent', 'a' * 32, '--reference-sha256', 'b' * 64,
                     '--consent', str(document), '--attest']) == 0
    state.references.renew_consent.assert_called_once_with('a' * 32,
        expected_sha256='b' * 64, consent=dict(consent(), attested=True))
    assert json.loads(capsys.readouterr().out)['status'] == 'OBSERVED'


def test_revocation_records_explicit_reason_without_claiming_completion(state, capsys):
    state.references.request_revocation.return_value = {'status': 'REVOCATION_PENDING'}
    assert cli.main([*state.argv, 'request-revocation', 'a' * 32,
        '--reference-sha256', 'b' * 64, '--reason', 'Speaker withdrew this permission']) == 0
    state.references.request_revocation.assert_called_once_with('a' * 32,
        expected_sha256='b' * 64, reason='Speaker withdrew this permission')
    assert json.loads(capsys.readouterr().out)['status'] == 'REVOCATION_PENDING'
    state.packages.deactivate.assert_not_called()


@pytest.mark.parametrize('command', ['activate-package', 'deactivate-package', 'delete-package'])
def test_existing_version_commands_accept_one_exact_listed_identity(state, tmp_path, capsys, command):
    reviewed = write_json(tmp_path / 'identity.json', package())
    extra = ['--approve-delete'] if command == 'delete-package' else []
    assert cli.main([*state.argv, command, '--profile', 'e' * 32, '--reference', 'a' * 32,
        '--reference-sha256', 'b' * 64, '--package-review', str(reviewed), *extra]) == 0
    method = getattr(state.packages, command.removesuffix('-package'))
    method.assert_called_once_with('e' * 32, 'a' * 32,
        expected_reference_sha256='b' * 64, package=package())
    assert json.loads(capsys.readouterr().out)['status'] == 'WAITING_RUNTIME_REVIEW'
    state.packages.readmit.assert_not_called()


def test_install_requires_source_inspection_in_addition_to_package_identity(state, tmp_path, capsys):
    reviewed = write_json(tmp_path / 'identity.json', package())
    assert cli.main([*state.argv, 'install-package', 'selected.zip', '--profile', 'e' * 32,
        '--reference', 'a' * 32, '--reference-sha256', 'b' * 64,
        '--package-review', str(reviewed)]) == 1
    state.packages.install.assert_not_called()
    captured = capsys.readouterr()
    assert captured.out == '' and 'could not complete' in captured.err


def test_protected_install_uses_reviewed_source_hash_and_private_prompt(state, tmp_path, monkeypatch, capsys):
    reviewed = write_json(tmp_path / 'inspection.json', {
        'status': 'PREPARED_PACKAGE_INSPECTED', 'package': package(),
        'source_sha256': '5' * 64, 'protected': True})
    prompt = Mock(return_value='PRIVATE synthetic secret')
    monkeypatch.setattr(cli, 'getpass', prompt)
    assert cli.main([*state.argv, 'install-package', 'selected.carrvoice', '--profile', 'e' * 32,
        '--reference', 'a' * 32, '--reference-sha256', 'b' * 64,
        '--package-review', str(reviewed)]) == 0
    state.packages.install.assert_called_once_with('e' * 32, 'a' * 32,
        source=Path('selected.carrvoice'), expected_source_sha256='5' * 64,
        passphrase='PRIVATE synthetic secret', expected_reference_sha256='b' * 64, package=package())
    prompt.assert_called_once()
    captured = capsys.readouterr()
    assert 'PRIVATE' not in captured.out + captured.err
    state.packages.readmit.assert_not_called()


def test_export_is_always_protected_and_confirms_the_private_secret(state, tmp_path, monkeypatch, capsys):
    reviewed = write_json(tmp_path / 'identity.json', {'package': package(), 'state': 'active'})
    prompt = Mock(side_effect=['PRIVATE passphrase', 'PRIVATE passphrase'])
    monkeypatch.setattr(cli, 'getpass', prompt)
    assert cli.main([*state.argv, 'export-package', 'new-transfer.carrvoice', '--profile', 'e' * 32,
        '--reference', 'a' * 32, '--reference-sha256', 'b' * 64,
        '--package-review', str(reviewed)]) == 0
    state.packages.export.assert_called_once_with('e' * 32, 'a' * 32,
        destination=Path('new-transfer.carrvoice'), passphrase='PRIVATE passphrase',
        expected_reference_sha256='b' * 64, package=package())
    assert prompt.call_count == 2
    captured = capsys.readouterr()
    assert 'PRIVATE' not in captured.out + captured.err


def test_mismatched_export_secret_never_reaches_package_store(state, tmp_path, monkeypatch, capsys):
    reviewed = write_json(tmp_path / 'identity.json', package())
    monkeypatch.setattr(cli, 'getpass', Mock(side_effect=['PRIVATE first', 'PRIVATE second']))
    assert cli.main([*state.argv, 'export-package', 'new-transfer.carrvoice', '--profile', 'e' * 32,
        '--reference', 'a' * 32, '--reference-sha256', 'b' * 64,
        '--package-review', str(reviewed)]) == 1
    state.packages.export.assert_not_called()
    captured = capsys.readouterr()
    assert captured.out == '' and 'PRIVATE' not in captured.err


def test_readmission_routes_both_exact_hashes_and_requires_approval_flag(state, tmp_path, capsys):
    review = write_json(tmp_path / 'runtime-review.json', {
        'inventory_sha256': '8' * 64, 'proposed_manifest_sha256': '9' * 64})
    argv = [*state.argv, 'readmit-runtime', '--profile', 'e' * 32, '--review', str(review),
            '--name', 'Reviewed runtime']
    with pytest.raises(SystemExit) as error:
        cli.main(argv)
    assert error.value.code == 2
    state.packages.readmit.assert_not_called()
    capsys.readouterr()
    assert cli.main([*argv, '--approve']) == 0
    state.packages.readmit.assert_called_once_with('e' * 32,
        expected_inventory_sha256='8' * 64, expected_manifest_sha256='9' * 64, name='Reviewed runtime')


@pytest.mark.parametrize('failure,code', [(ValueError('PRIVATE path and secret'), 1),
                                        (KeyboardInterrupt(), 130), (InterruptedError(), 130)])
def test_failed_or_cancelled_work_closes_native_and_does_not_expose_diagnostics(state, capsys, failure, code):
    state.references.list.side_effect = failure
    assert cli.main([*state.argv, 'list']) == code
    state.native.close.assert_called_once()
    captured = capsys.readouterr()
    assert captured.out == '' and 'PRIVATE' not in captured.err
    assert captured.err


def test_committed_reference_receipt_survives_later_cleanup_failure(state, capsys):
    error = RuntimeError('PRIVATE cleanup diagnostic')
    error.result = {'id': 'a' * 32, 'document_sha256': 'b' * 64, 'status': 'REVOCATION_PENDING'}
    state.references.list.side_effect = error
    assert cli.main([*state.argv, 'list']) == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {'status': 'REVIEW_REQUIRED', 'committed_result': error.result}
    assert 'PRIVATE' not in captured.err
    state.native.close.assert_called_once()


def test_real_cli_reference_roundtrip_preserves_original_and_requires_completed_revocation(tmp_path, monkeypatch, capsys):
    from carr_library.application import LibraryApp
    from carr_library import native_runtime
    app = LibraryApp(tmp_path / 'real-library')
    monkeypatch.setattr(native_runtime, 'activate_bundled_runtime', lambda: None)
    monkeypatch.setattr(voice_package_maintenance, 'VoicePackageService', lambda root: object())
    original = tmp_path / 'speaker.wav'
    with wave.open(str(original), 'wb') as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(8000)
        target.writeframes(b'\x00\x00' * 8000)
    original_bytes = original.read_bytes()
    grant = write_json(tmp_path / 'grant.json', consent())
    argv = ['--data-dir', str(app.root)]
    assert cli.main([*argv, 'prepare-import', str(original), '--name', 'Explicit synthetic reference',
        '--consent', str(grant), '--attest', '--threshold-dbfs', '-45', '--minimum-seconds', '.5']) == 0
    created = json.loads(capsys.readouterr().out)
    assert created['status'] == 'PREPARED_REFERENCE'
    assert created['cloning_quality'] == 'NOT_QUALIFIED'
    assert created['runtime_admission'] == 'NOT_CHECKED'
    assert created['audio']['frames'] == 8000
    assert cli.main([*argv, 'delete-reference', created['id'],
        '--reference-sha256', created['document_sha256'], '--approve-delete']) == 1
    capsys.readouterr()
    assert original.read_bytes() == original_bytes
    assert cli.main([*argv, 'request-revocation', created['id'],
        '--reference-sha256', created['document_sha256'], '--reason', 'Synthetic user withdrawal']) == 0
    revoked = json.loads(capsys.readouterr().out)
    assert revoked['status'] == 'REVOKED'
    assert cli.main([*argv, 'delete-reference', revoked['id'],
        '--reference-sha256', revoked['document_sha256'], '--approve-delete']) == 0
    deleted = json.loads(capsys.readouterr().out)
    assert deleted['status'] == 'DELETED' and deleted['consent'] is None and deleted['path'] is None
    assert not Path(created['path']).exists()
    assert original.read_bytes() == original_bytes


def test_retained_cleanup_settles_before_cli_native_scope_closes(state, capsys):
    from threading import Event, Thread
    from carr_library.audio.cleanup import AudioCleanupPending, CleanupOwner
    entered, release = Event(), Event()
    def attempt():
        entered.set()
        return release.is_set()
    owner = CleanupOwner(attempt)
    pending = AudioCleanupPending('Retained exact owner.', cleanup_owner=owner)
    failure = RuntimeError('PRIVATE wrapped pending owner')
    failure.__cause__ = pending
    state.references.list.side_effect = failure
    results = []
    worker = Thread(target=lambda: results.append(cli.main([*state.argv, 'list'])))
    worker.start()
    try:
        assert entered.wait(5)
        state.native.close.assert_not_called()
        assert worker.is_alive() and not owner.quiescent
        release.set()
        worker.join(5)
        assert not worker.is_alive() and owner.quiescent and results == [1]
        state.native.close.assert_called_once()
        captured = capsys.readouterr()
        assert captured.out == '' and 'PRIVATE' not in captured.err
    finally:
        release.set()
        worker.join(5)


@pytest.mark.parametrize('typed', [False, True])
def test_interruption_preserves_observed_committed_dict_or_typed_receipt(state, capsys, typed):
    observed = {'status': 'REVOCATION_PENDING', 'reference_sha256': 'b' * 64}
    error = KeyboardInterrupt()
    error.committed_result = SimpleNamespace(to_dict=lambda: observed) if typed else observed
    state.references.list.side_effect = error
    assert cli.main([*state.argv, 'list']) == 130
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {'status': 'REVIEW_REQUIRED', 'committed_result': observed}
    state.native.close.assert_called_once()


def test_native_scope_close_failure_keeps_the_observed_mutation_receipt(state, capsys):
    observed = {'status': 'REVOCATION_PENDING', 'id': 'a' * 32}
    state.references.request_revocation.return_value = observed
    state.native.close.side_effect = RuntimeError('PRIVATE native scope diagnostic')
    assert cli.main([*state.argv, 'request-revocation', 'a' * 32,
        '--reference-sha256', 'b' * 64, '--reason', 'Explicit withdrawal']) == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {'status': 'REVIEW_REQUIRED', 'committed_result': observed}
    assert 'PRIVATE' not in captured.err
    state.references.request_revocation.assert_called_once()


def test_complete_runtime_review_above_old_four_mib_limit_round_trips_through_cli(state, tmp_path, capsys):
    proposal = {'inventory_sha256': '8' * 64, 'proposed_manifest_sha256': '9' * 64,
                'proposed_manifest': {'retained_review_text': 'x' * (4 * 1024 * 1024 + 1024)}}
    state.packages.review.return_value = proposal
    assert cli.main([*state.argv, 'review-runtime', '--profile', 'e' * 32]) == 0
    printed = capsys.readouterr().out
    assert len(printed.encode('utf-8')) > 4 * 1024 * 1024
    saved = tmp_path / 'complete-review.json'
    saved.write_text(printed, encoding='utf-8')
    assert cli.main([*state.argv, 'readmit-runtime', '--profile', 'e' * 32,
        '--review', str(saved), '--name', 'Reviewed runtime', '--approve']) == 0
    state.packages.readmit.assert_called_once_with('e' * 32,
        expected_inventory_sha256='8' * 64, expected_manifest_sha256='9' * 64,
        name='Reviewed runtime')
