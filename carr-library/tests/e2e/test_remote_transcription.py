"""Synthetic optional STT admission and retained-result lifecycle; no sockets."""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

from carr_library.application import LibraryApp
from carr_library import provider_stt as wire
from carr_library import remote_transcription as remote
from carr_library import remote_transcription_state as state
from carr_library.audio import jobs
from carr_library.providers import (BudgetLedger, JobApproval, ProfileStore,
    ProviderError, ProviderGateway, ProviderProfile, ProviderRequest)

SECRET = 'synthetic-STT-key-no-provider-account'
RESPONSE = wire.canonical({'language_code': 'uk', 'language_probability': 0.9,
    'text': 'Збережений текст.', 'words': [
        {'type': 'word', 'text': 'Збережений', 'start': 0.1, 'end': 0.5},
        {'type': 'spacing', 'text': ' ', 'start': 0.5, 'end': 0.5},
        {'type': 'word', 'text': 'текст.', 'start': 0.5, 'end': 1.0}],
    'audio_duration_secs': 1.5, 'transcription_id': 'synthetic-receipt'})


class Vault:
    def __init__(self):
        self.values, self.reads = {}, 0

    def put(self, reference, binding, secret):
        self.values[reference, binding] = secret

    def get(self, reference, binding):
        self.reads += 1
        return self.values[reference, binding]

    def delete(self, reference, binding):
        self.values.pop((reference, binding), None)


class Transport:
    def __init__(self):
        self.calls, self.output, self.error = [], RESPONSE, None

    def post(self, profile, route, payload, headers, **options):
        self.calls.append((profile, route, payload, dict(headers), options))
        if self.error:
            raise self.error
        return self.output


@pytest.fixture
def prepared(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Synthetic selected recording')
    source = tmp_path / 'only-selected-recording.wav'
    source.write_bytes(b'Owned synthetic recording bytes; no speech inference claim.')
    vault, transport = Vault(), Transport()
    profiles = ProfileStore(app.root / 'api-connections.json', vault)
    profile = profiles.save(ProviderProfile('stt', 'Reviewed STT account', wire.PROVIDER,
        wire.ENDPOINT, wire.MODEL, ('stt',)), secret=SECRET)
    ledger = BudgetLedger(app.root / 'api-operations.sqlite')
    gateway = ProviderGateway(ledger, vault=vault, transport=transport)
    service = remote.RemoteTranscriptionService(app.root, profiles=profiles, gateway=gateway)
    review = service.prepare(source, profile=profile, language='uk', title='Selected recording',
        estimate_micros=100, budget_micros=150, mode='APPROVED_REMOTE')
    return app, source, vault, transport, profiles, profile, service, review


def run(prepared):
    service, review = prepared[-2:]
    return service.run(review, approval=review.approval(confirmed=True))


def test_prepare_retains_only_selected_bytes_without_credential_lookup(prepared):
    app, source, vault, transport, _, _, service, review = prepared
    assert vault.reads == 0 and transport.calls == []
    assert review.audio_sha256 == sha256(source.read_bytes()).hexdigest()
    assert service.review(review.job_id) == review
    definition, request, digest = state.read_definition(app.root / state.DIRECTORY / review.job_id)
    assert request.audio == source.read_bytes()
    assert digest == review.definition_sha256
    assert 'credential_ref' not in definition['profile']
    assert SECRET not in wire.canonical(definition).decode()
    assert not {'approval', 'request_hashes', 'allow_loopback'} & definition.keys()


def test_one_exact_request_has_atomic_derivatives_and_bound_provenance(prepared):
    app, source, vault, transport, profiles, profile, service, review = prepared
    result = run(prepared)
    assert len(transport.calls) == vault.reads == 1
    sent_profile, route, payload, headers, _ = transport.calls[0]
    assert sent_profile == profile and route == wire.ROUTE
    assert source.read_bytes() in payload
    assert str(source).encode() not in payload and source.name.encode() not in payload
    assert headers['xi-api-key'] == SECRET
    assert headers['Content-Type'].startswith('multipart/form-data; boundary=')
    assert result['transcript']['text'] == 'Збережений текст.'
    assert result['receipt']['payload']['request_sha256'] == review.request_hash
    assert result['receipt']['payload']['raw_response_sha256'] == sha256(RESPONSE).hexdigest()
    assert result['receipt']['payload']['estimated_micros'] == 100
    assert result['send_authority'] is False
    assert service.gateway.ledger.report(review.job_id)[0]['state'] == 'complete'
    assert service.completed(review.job_id) == result
    assert run(prepared) == result
    assert len(transport.calls) == 1
    assert not list((app.root / state.DIRECTORY / review.job_id).glob('.stt-result-*'))


@pytest.mark.parametrize('field,value', [
    ('endpoint', 'https://other.invalid/v1'), ('endpoint', 'http://api.elevenlabs.io/v1'),
    ('endpoint', 'https://127.0.0.1/v1'), ('endpoint', 'https://api.elevenlabs.io/v2'),
    ('model', 'arbitrary-model'), ('capabilities', ('stt', 'tts')), ('local', True)])
def test_stt_profile_is_one_documented_fixed_adapter(prepared, field, value):
    with pytest.raises((ValueError, ProviderError)):
        replace(prepared[5], **{field: value})
    assert prepared[3].calls == []


def test_generic_text_request_cannot_impersonate_transcription():
    with pytest.raises(ProviderError):
        ProviderRequest('stt', 'A path or arbitrary text must not become audio.')


@pytest.mark.parametrize('change', ['recording', 'profile', 'language', 'budget', 'mode', 'currency'])
def test_approval_is_invalidated_by_each_reviewed_change(prepared, change):
    app, _, vault, transport, profiles, profile, service, review = prepared
    approval = review.approval(confirmed=True)
    if change == 'recording':
        (app.root / state.DIRECTORY / review.job_id / 'source.wav').write_bytes(b'Different recording.')
    elif change == 'profile':
        profiles.save(replace(profile, name='Changed after review'))
    else:
        review = replace(review, **{change: {'language': 'en', 'budget': 151,
            'mode': 'HYBRID', 'currency': 'EUR'}.get(change)}) if change != 'budget' else replace(review, budget_micros=151)
    with pytest.raises((ValueError, PermissionError, ProviderError)):
        service.run(review, approval=approval)
    assert vault.reads == 0 and transport.calls == []


def test_local_only_and_absent_confirmation_do_not_touch_vault_or_ledger(prepared):
    _, source, vault, transport, _, profile, service, _ = prepared
    with pytest.raises(PermissionError):
        prepared[-1].approval()
    review = service.prepare(source, profile=profile, estimate_micros=100, budget_micros=100)
    with pytest.raises(PermissionError, match='LOCAL ONLY'):
        service.run(review, approval=review.approval(confirmed=True))
    assert service.gateway.ledger.report(review.job_id) == []
    assert vault.reads == 0 and transport.calls == []


def test_stop_before_dispatch_preserves_prepared_data_and_has_no_send(prepared):
    _, _, vault, transport, _, _, service, review = prepared
    with pytest.raises(InterruptedError):
        service.run(review, approval=review.approval(confirmed=True), cancelled=lambda: True)
    assert service.review(review.job_id) == review
    assert service.gateway.ledger.report(review.job_id) == []
    assert vault.reads == 0 and transport.calls == []


def test_late_stop_preserves_accepted_result_without_another_request(prepared):
    _, _, _, transport, _, _, service, review = prepared
    stop = [False]
    original = transport.post
    def returned(*args, **kwargs):
        raw = original(*args, **kwargs)
        stop[0] = True
        return raw
    transport.post = returned
    result = service.run(review, approval=review.approval(confirmed=True), cancelled=lambda: stop[0])
    assert result['transcript']['text'] == 'Збережений текст.'
    assert len(transport.calls) == 1


@pytest.mark.parametrize('failure', ['timeout', 'malformed', 'secret', 'nested-secret'])
def test_sent_failure_is_uncertain_on_reopen_and_never_blindly_retried(prepared, failure):
    app, _, vault, transport, profiles, _, service, review = prepared
    if failure == 'timeout':
        transport.error = TimeoutError('Wire failure containing ' + SECRET)
    elif failure == 'malformed':
        transport.output = b'{"text":"partial"}'
    else:
        value = json.loads(RESPONSE)
        value['extra'] = SECRET if failure == 'secret' else ''.join('&#' + str(ord(c)) + ';' for c in SECRET)
        transport.output = wire.canonical(value)
    with pytest.raises(ProviderError) as raised:
        run(prepared)
    assert SECRET not in str(raised.value) and raised.value.__cause__ is None
    assert service.gateway.ledger.report(review.job_id)[0]['state'] == 'uncertain'
    reopened = remote.RemoteTranscriptionService(app.root, profiles=profiles,
        gateway=ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'), vault=vault, transport=transport))
    with pytest.raises(PermissionError):
        reopened.run(review, approval=review.approval(confirmed=True))
    assert len(transport.calls) == 1
    assert not (app.root / state.DIRECTORY / review.job_id / 'result').exists()


def test_lost_ledger_cannot_reauthorize_a_dispatched_recording(prepared):
    app, _, vault, transport, profiles, _, service, review = prepared
    transport.error = TimeoutError()
    with pytest.raises(ProviderError):
        run(prepared)
    (app.root / 'api-operations.sqlite').unlink()
    reopened = remote.RemoteTranscriptionService(app.root, profiles=profiles,
        gateway=ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'), vault=vault, transport=transport))
    with pytest.raises(PermissionError, match='already began dispatch'):
        reopened.run(review, approval=review.approval(confirmed=True))
    assert len(transport.calls) == 1


@pytest.mark.parametrize('name', ['provider-response.json', 'transcript.txt', 'transcript.json', 'receipt.json'])
def test_passive_verification_refuses_each_changed_result_and_never_sends(prepared, name):
    result = run(prepared)
    (Path(result['result_root']) / name).write_bytes(b'changed')
    with pytest.raises((ValueError, ProviderError)):
        prepared[-2].completed(prepared[-1].job_id)
    assert len(prepared[3].calls) == 1


def test_export_is_new_only_and_passive_even_after_profile_removal(prepared, tmp_path):
    result = run(prepared)
    _, _, vault, transport, profiles, profile, service, review = prepared
    profiles.remove(profile.id)
    destination = tmp_path / 'reviewed-export'
    exported = service.export(review.job_id, destination)
    assert exported['files'] == 4
    assert {p.name for p in destination.iterdir()} == set(state.RESULT_FILES)
    for path in destination.iterdir():
        assert path.read_bytes() == (Path(result['result_root']) / path.name).read_bytes()
    with pytest.raises(ValueError):
        service.export(review.job_id, destination)
    assert vault.reads == len(transport.calls) == 1


def test_atomic_publish_failure_keeps_received_data_without_rebilling(prepared, monkeypatch):
    original = jobs.publish_noreplace
    def published_then_failed(source, destination, **kwargs):
        original(source, destination, **kwargs)
        if Path(destination).name == 'result':
            raise OSError('Synthetic postpublication durability failure')
    monkeypatch.setattr(jobs, 'publish_noreplace', published_then_failed)
    with pytest.raises(remote.PublishedRemoteResultError):
        run(prepared)
    assert prepared[-2].completed(prepared[-1].job_id)['transcript']['text'] == 'Збережений текст.'
    assert len(prepared[3].calls) == 1


@pytest.mark.parametrize('kind', ['prepared', 'complete', 'empty'])
def test_complete_backup_roundtrip_restores_only_inert_transcription_data(prepared, tmp_path, kind):
    from carr_library.library_backup import create_backup, restore_backup, verify_backup
    app, _, vault, transport, _, _, service, review = prepared
    if kind == 'empty':
        transport.output = wire.canonical({'language_code': 'uk', 'language_probability': 0,
            'text': '', 'words': []})
    if kind != 'prepared':
        run(prepared)
    before = {path.relative_to(app.root).as_posix(): path.read_bytes() for path in state.state_paths(app.root)}
    folder = tmp_path / 'snapshot'
    digest = create_backup(app, folder)
    verify_backup(folder, digest)
    destination = restore_backup(folder, tmp_path / 'restored', digest)
    restored = remote.RemoteTranscriptionService(destination)
    state.validate_state_tree(None, destination)
    assert {path.relative_to(destination).as_posix(): path.read_bytes() for path in state.state_paths(destination)} == before
    assert not (destination / 'api-connections.json').exists()
    assert not (destination / 'api-operations.sqlite').exists()
    assert restored.jobs()[0]['historical'] is True
    if kind != 'prepared':
        assert restored.completed(review.job_id)['receipt'] == service.completed(review.job_id)['receipt']
        assert restored.completed(review.job_id)['send_authority'] is False
    with pytest.raises(PermissionError, match='moved or restored'):
        restored.run(review, approval=review.approval(confirmed=True))
    assert len(transport.calls) == (kind != 'prepared')


@pytest.mark.parametrize('suffix,audio,language', [('.exe', b'bytes', 'uk'), ('.wav', b'', 'uk'),
    ('.wav', bytearray(b'bytes'), 'uk'), ('.wav', b'bytes', 'UK'), ('.wav', b'bytes', 'uk-UA')])
def test_typed_input_rejects_unsupported_forms(suffix, audio, language):
    with pytest.raises(ValueError):
        wire.SpeechToTextRequest(audio, suffix, language)


@pytest.mark.parametrize('mutation', ['backwards', 'infinite', 'boolean', 'channel', 'too-short-duration', 'invalid-spacing'])
def test_response_validation_refuses_ambiguous_timing_and_channels(mutation):
    value = json.loads(RESPONSE)
    if mutation == 'backwards':
        value['words'][2]['start'] = 0
    elif mutation == 'infinite':
        with pytest.raises(ProviderError):
            wire.response(b'{"text":NaN}')
        return
    elif mutation == 'boolean':
        value['language_probability'] = True
    elif mutation == 'channel':
        value['words'][0]['channel_index'] = 1
    elif mutation == 'too-short-duration':
        value['audio_duration_secs'] = 0.1
    else:
        value['words'][1]['text'] = 'unreviewed token'
    with pytest.raises(ProviderError):
        wire.response(wire.canonical(value))


def test_hardlinked_or_symlink_input_never_enters_prepared_namespace(prepared, tmp_path):
    _, source, _, transport, _, profile, service, _ = prepared
    alias = tmp_path / 'alias.wav'
    os.link(source, alias)
    with pytest.raises(ValueError):
        service.prepare(alias, profile=profile, estimate_micros=100, budget_micros=100)
    assert transport.calls == []



@pytest.mark.parametrize('kind', ['prepared', 'complete'])
def test_passive_typed_job_survives_real_backup_merge_and_rebackup(prepared, tmp_path, monkeypatch, kind):
    from carr_library import backup_merge
    from carr_library.library_backup import create_backup, verify_backup
    app, _, vault, transport, _, _, service, review = prepared
    completed = run(prepared) if kind == 'complete' else None
    retained = {path.relative_to(app.root).as_posix(): path.read_bytes()
                for path in state.state_paths(app.root)}
    calls_before, keys_before = len(transport.calls), vault.reads
    attempts = []

    def no_dispatch(*args, **kwargs):
        attempts.append('provider-dispatch-or-key-read')
        raise AssertionError('Passive backup/merge/verification attempted a provider operation.')

    monkeypatch.setattr(ProviderGateway, 'perform', no_dispatch)
    monkeypatch.setattr(transport, 'post', no_dispatch)
    monkeypatch.setattr(vault, 'get', no_dispatch)
    first = tmp_path / 'stt-snapshot'
    first_sha = create_backup(app, first)
    verify_backup(first, first_sha)
    other = LibraryApp(tmp_path / 'independent-library')
    workspace = other.create_workspace('Independent source retained by the union')
    other.add_text(workspace, 'Other original', 'Independent immutable quotation.')
    second = tmp_path / 'other-snapshot'
    second_sha = create_backup(other, second)
    snapshots = [{path.relative_to(root).as_posix(): path.read_bytes()
                  for path in root.rglob('*') if path.is_file()}
                 for root in (first, second)]
    destination = tmp_path / 'merged-library'
    preview = backup_merge.preview_merge(first, first_sha, second, second_sha, destination)
    assert preview['blockers'] == preview['conflicts'] == []
    assert not destination.exists()
    receipt = backup_merge.merge_backups(first, first_sha, second, second_sha, destination,
        review_sha256=preview['review_sha256'], decisions={})
    assert receipt['verified'] and not receipt['execution_resumed'] and not receipt['credentials_copied']
    state.validate_state_tree(None, destination)
    assert {path.relative_to(destination).as_posix(): path.read_bytes()
            for path in state.state_paths(destination)} == retained
    merged = LibraryApp(destination)
    hit, = merged.search(workspace, 'immutable')
    original_hit, = other.search(workspace, 'immutable')
    assert (hit.revision, hit.quote, hit.citation) == (original_hit.revision, original_hit.quote, original_hit.citation)
    passive = remote.RemoteTranscriptionService(destination)
    assert passive.jobs()[0]['historical'] is True
    if completed is not None:
        assert passive.completed(review.job_id)['receipt'] == completed['receipt']
        assert passive.completed(review.job_id)['send_authority'] is False
    with pytest.raises(PermissionError, match='moved or restored'):
        passive.run(review, approval=review.approval(confirmed=True))
    for private in ('api-connections.json', 'api-operations.sqlite', 'api-task-reviews'):
        assert not (destination / private).exists()
    output = tmp_path / 'merged-snapshot'
    checksum = create_backup(merged, output)
    verify_backup(output, checksum)
    assert [{path.relative_to(root).as_posix(): path.read_bytes()
             for path in root.rglob('*') if path.is_file()}
            for root in (first, second)] == snapshots
    assert {path.relative_to(app.root).as_posix(): path.read_bytes()
            for path in state.state_paths(app.root)} == retained
    assert (len(transport.calls), vault.reads, attempts) == (calls_before, keys_before, [])
