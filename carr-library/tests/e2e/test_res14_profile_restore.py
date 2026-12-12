"""Secret-free profile restoration through real files, SQLite and local HTTP.

The loopback peer is an explicitly controlled protocol fixture, not a model or
an external provider. This checks restored consent and persistence, not language
quality, a real remote account, or native Windows Vault acceptance.
"""
from dataclasses import asdict, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread

import pytest

from carr_library import providers
from carr_library.providers import (BudgetLedger, JobApproval, ProfileStore,
    ProviderError, ProviderGateway, ProviderProfile, ProviderRequest)


class Vault:
    def __init__(self):
        self.values = {}
        self.calls = []

    def put(self, ref, binding, secret):
        self.calls.append(('put', ref, binding))
        self.values[ref, binding] = secret

    def get(self, ref, binding):
        self.calls.append(('get', ref, binding))
        return self.values[ref, binding]

    def delete(self, ref, binding):
        self.calls.append(('delete', ref, binding))
        self.values.pop((ref, binding), None)


def store_at(root, vault=None):
    root.mkdir()
    return ProfileStore(root / 'api-connections.json', vault)


def local_profile(identity='local', endpoint='http://127.0.0.1:8080/v1'):
    return ProviderProfile(identity, 'Локальна модель — {name}', 'openai-compatible',
        endpoint, 'reviewed-local-model', ('llm',), local=True)


def exported(path, profiles):
    path.write_text(json.dumps({'version': 1, 'profiles': [asdict(p) for p in profiles]},
                              ensure_ascii=False), encoding='utf-8')
    return path


@pytest.fixture
def local_peer():
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            data = self.rfile.read(int(self.headers['Content-Length']))
            requests.append((self.path, dict(self.headers), json.loads(data)))
            raw = b'{"choices":[{"message":{"content":"controlled local output"}}]}'
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    worker = Thread(target=server.serve_forever, kwargs={'poll_interval': .02}, daemon=True)
    worker.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}/v1', requests
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)
        assert not worker.is_alive()


def test_export_restore_keeps_accounts_but_requires_fresh_task_approval(tmp_path, local_peer):
    endpoint, requests = local_peer
    vault = Vault()
    source = store_at(tmp_path / 'source', vault)
    original_local = source.save(local_profile(endpoint=endpoint))
    original_remote = source.save(ProviderProfile('remote', 'Remote account', 'openai-compatible',
        'https://example.com/v1', 'account-model', ('llm',)), secret='synthetic-key-for-source-only')
    export = tmp_path / 'connections.json'
    export.write_text(json.dumps(source.export_profiles(), ensure_ascii=False), encoding='utf-8')
    original_export = export.read_bytes()
    destination = store_at(tmp_path / 'restored', vault)
    existing = destination.save(replace(original_remote, credential_ref=None),
                                secret='synthetic-key-for-destination-only')
    old_vault = dict(vault.values)
    old_calls = list(vault.calls)
    before = destination.path.read_bytes()

    reviewed = destination.preview_import(export)
    assert destination.path.read_bytes() == before
    assert vault.values == old_vault and vault.calls == old_calls and not requests
    # Confirmation uses the already reviewed immutable snapshot, not edited file bytes.
    exported(export, [local_profile(endpoint='http://127.0.0.1:1/v1')])
    imported_local, imported_remote = destination.import_profiles(reviewed, approved=True)
    assert imported_local.endpoint == endpoint
    assert {p.id for p in (imported_local, imported_remote)}.isdisjoint(
        {p.id for p in (original_local, original_remote, existing)})
    assert imported_local.credential_ref is None and imported_remote.credential_ref is None
    assert destination.profiles() == (existing, imported_local, imported_remote)
    assert ProfileStore(destination.path, vault).profiles() == destination.profiles()
    assert vault.values == old_vault and vault.calls == old_calls and not requests
    assert b'synthetic-key' not in original_export
    assert original_remote.credential_ref.encode() not in original_export
    assert not (destination.path.parent / 'api-operations.sqlite').exists()

    request = ProviderRequest('llm', 'Explicitly approved public fixture.')
    ledger = BudgetLedger(destination.path.parent / 'api-operations.sqlite')
    gateway = ProviderGateway(ledger, vault=vault)
    previous_approval = JobApproval('old-job', original_local.fingerprint,
        (request.fingerprint(original_local),), budget_micros=0, allow_loopback=True)
    with pytest.raises(ProviderError):
        gateway.perform(imported_local, request, approval=previous_approval,
                        operation_id='old-op', estimated_micros=0)
    assert not requests and ledger.report('old-job') == []

    disconnected = JobApproval('remote-job', imported_remote.fingerprint,
        (request.fingerprint(imported_remote),), budget_micros=0, mode='APPROVED_REMOTE')
    with pytest.raises(ProviderError):
        gateway.perform(imported_remote, request, approval=disconnected,
                        operation_id='remote-op', estimated_micros=0)
    assert not requests and vault.values == old_vault and vault.calls == old_calls
    assert ledger.report('remote-job')[0]['state'] == 'cancelled_before_send'

    current = JobApproval('new-job', imported_local.fingerprint,
        (request.fingerprint(imported_local),), budget_micros=0, allow_loopback=True)
    raw = gateway.perform(imported_local, request, approval=current,
                          operation_id='new-op', estimated_micros=0)
    assert json.loads(raw)['choices'][0]['message']['content'] == 'controlled local output'
    assert len(requests) == 1 and requests[0][0] == '/v1/chat/completions'
    assert requests[0][2]['messages'] == [{'role': 'user', 'content': request.text}]
    assert 'Authorization' not in requests[0][1]
    reopened = BudgetLedger(ledger.path)
    assert reopened.report('new-job')[0]['state'] == 'complete'
    with pytest.raises(ProviderError):
        ProviderGateway(reopened, vault=vault).perform(imported_local, request,
            approval=current, operation_id='new-op', estimated_micros=0)
    assert len(requests) == 1


@pytest.mark.parametrize(('provider', 'endpoint', 'model', 'capability', 'local'), [
    ('openai-compatible', 'https://api.openai.com/v1', 'whisper-1', 'transcription', False),
    ('openai-compatible', 'http://127.0.0.1:8080/v1', 'reviewed-local-asr', 'transcription', True),
    ('elevenlabs', 'https://api.elevenlabs.io/v1', 'instant-voice-cloning', 'voice_cloning', False),
])
def test_audio_account_export_import_preserves_capability_without_credentials_or_authority(
        tmp_path, provider, endpoint, model, capability, local):
    vault = Vault()
    source = store_at(tmp_path / 'source', vault)
    accounts = tuple(source.save(ProviderProfile(f'account-{number}', f'Audio account {number}',
        provider, endpoint, model, (capability,), local=local),
        secret=None if local else f'synthetic-audio-account-{number}-key')
        for number in (1, 2))
    export = tmp_path / 'audio-profiles.json'
    export.write_text(json.dumps(source.export_profiles()), encoding='utf-8')
    exported_bytes = export.read_bytes()
    assert b'synthetic-audio-account-' not in exported_bytes
    assert all(account.credential_ref is None or account.credential_ref.encode() not in exported_bytes
               for account in accounts)
    before_calls, before_keys = list(vault.calls), dict(vault.values)
    destination = store_at(tmp_path / 'destination', vault)

    reviewed = destination.preview_import(export)
    imported = destination.import_profiles(reviewed, approved=True)

    assert len(imported) == 2 and len({account.id for account in imported}) == 2
    assert {account.id for account in imported}.isdisjoint(account.id for account in accounts)
    for original, restored in zip(accounts, imported, strict=True):
        assert (restored.name, restored.provider, restored.endpoint, restored.model,
                restored.capabilities, restored.local) == (
            original.name, provider, endpoint, model, (capability,), local)
        assert restored.credential_ref is None and restored.fingerprint != original.fingerprint
    assert ProfileStore(destination.path, vault).profiles() == imported
    assert vault.calls == before_calls and vault.values == before_keys
    assert not (destination.path.parent / 'api-operations.sqlite').exists()


@pytest.mark.parametrize('decision', [False, None, 1, 'yes'])
def test_unconfirmed_import_leaves_destination_unchanged(tmp_path, decision):
    destination = store_at(tmp_path / 'destination')
    original = destination.save(local_profile())
    before = destination.path.read_bytes()
    reviewed = destination.preview_import(exported(tmp_path / 'export.json', [local_profile('incoming')]))
    with pytest.raises(ProviderError):
        destination.import_profiles(reviewed, approved=decision)
    assert destination.path.read_bytes() == before and destination.profiles() == (original,)


@pytest.mark.parametrize('case', ['credential', 'duplicate', 'unknown-field', 'invalid-second', 'empty', 'version'])
def test_invalid_export_is_rejected_without_partial_profile_import(tmp_path, case):
    destination = store_at(tmp_path / 'destination')
    original = destination.save(local_profile())
    before = destination.path.read_bytes()
    record = asdict(local_profile('incoming'))
    record['capabilities'] = list(record['capabilities'])
    data = {'version': 1, 'profiles': [record]}
    if case == 'credential':
        record['credential_ref'] = 'url-api-' + '1' * 32
    elif case == 'duplicate':
        data['profiles'].append(dict(record))
    elif case == 'unknown-field':
        record['api_key'] = 'synthetic-only'
    elif case == 'invalid-second':
        data['profiles'].append({**record, 'id': 'second', 'capabilities': []})
    elif case == 'empty':
        data['profiles'] = []
    else:
        data['version'] = True
    export = tmp_path / 'export.json'
    export.write_text(json.dumps(data), encoding='utf-8')
    with pytest.raises(ProviderError):
        destination.preview_import(export)
    assert destination.path.read_bytes() == before and destination.profiles() == (original,)


def test_profile_import_uses_one_atomic_publication_and_keeps_vault_on_failure(tmp_path, monkeypatch):
    vault = Vault()
    destination = store_at(tmp_path / 'destination', vault)
    original = destination.save(ProviderProfile('connected', 'Connected account', 'openai-compatible',
        'https://example.com/v1', 'account-model', ('llm',)), secret='synthetic-existing-key')
    before, keys, calls = destination.path.read_bytes(), dict(vault.values), list(vault.calls)
    reviewed = destination.preview_import(exported(tmp_path / 'export.json',
        [local_profile('first'), local_profile('second')]))
    publications = []
    def failed(path, data):
        publications.append(data)
        raise ProviderError('Connection settings could not be saved securely.')
    monkeypatch.setattr(providers, '_atomic_json', failed)
    with pytest.raises(ProviderError):
        destination.import_profiles(reviewed, approved=True)
    assert len(publications) == 1 and len(publications[0]['profiles']) == 3
    assert destination.path.read_bytes() == before and destination.profiles() == (original,)
    assert vault.values == keys and vault.calls == calls


def test_repeated_import_adds_new_unapproved_copies_without_replacing_existing(tmp_path):
    destination = store_at(tmp_path / 'destination')
    reviewed = destination.preview_import(exported(tmp_path / 'export.json', [local_profile()]))
    first, = destination.import_profiles(reviewed, approved=True)
    second, = destination.import_profiles(reviewed, approved=True)
    assert first.id != second.id and first.fingerprint != second.fingerprint
    assert first.credential_ref is None and second.credential_ref is None
    assert destination.profiles() == (first, second)


def test_postpublication_sync_failure_retains_the_visible_import_for_review(tmp_path, monkeypatch):
    from carr_library.security import _files

    destination = store_at(tmp_path / 'destination')
    original = destination.save(local_profile('existing'))
    reviewed = destination.preview_import(exported(tmp_path / 'export.json', [local_profile()]))
    def failed_sync(path):
        raise OSError('synthetic directory sync failure')
    monkeypatch.setattr(_files, 'sync_directory', failed_sync)
    added, = destination.import_profiles(reviewed, approved=True)
    assert ProfileStore(destination.path).profiles() == (original, added)
    assert destination.warning == ('Imported profiles are visible, but directory synchronization failed. '
                                   'Reopen connection settings before repeating the import.')


def test_profile_import_size_budget_applies_before_publication(tmp_path):
    destination = store_at(tmp_path / 'destination')
    original = destination.save(local_profile())
    before = destination.path.read_bytes()
    reviewed = tuple(local_profile(str(i), endpoint='http://127.0.0.1:8080/v1') for i in range(2500))
    with pytest.raises(ProviderError):
        destination.import_profiles(reviewed, approved=True)
    assert destination.path.read_bytes() == before and destination.profiles() == (original,)
