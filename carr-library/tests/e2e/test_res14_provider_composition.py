"""Cross-contract provider scenarios: real local files/SQLite, synthetic vault and transport."""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import pytest
from carr_library.providers import (BudgetLedger, JobApproval, ProfileStore,
    ProviderError, ProviderGateway, ProviderProfile, ProviderRequest)

KEY_ONE = 'synthetic-integration-key-one'
KEY_TWO = 'synthetic-integration-key-two'
GOOD = b'{"choices":[{"message":{"content":"accepted"}}]}'


class Vault:
    def __init__(self):
        self.values = {}

    def put(self, ref, binding, secret):
        self.values[ref, binding] = secret

    def get(self, ref, binding):
        return self.values[ref, binding]

    def delete(self, ref, binding):
        self.values.pop((ref, binding), None)


def setup(tmp_path):
    vault = Vault()
    store = ProfileStore(tmp_path / 'profiles.json', vault)
    profile = ProviderProfile('writer', 'Synthetic', 'openai-compatible',
        'https://example.com/v1', 'test-model', ('llm',))
    saved = store.save(profile, secret=KEY_ONE)
    request = ProviderRequest('llm', 'Synthetic input')
    ledger = BudgetLedger(tmp_path / 'budget.sqlite')
    return vault, store, saved, request, ledger


def approval(profile, request, job='job'):
    return JobApproval(job, profile.fingerprint, (request.fingerprint(profile),),
        budget_micros=5, max_calls=1, mode='APPROVED_REMOTE')


def perform(gateway, profile, request, permit, operation='op'):
    return gateway.perform(profile, request, approval=permit, operation_id=operation,
        estimated_micros=5)


def test_rotated_profile_cannot_use_old_approval_or_old_key(tmp_path):
    vault, store, old, request, ledger = setup(tmp_path)
    rotated = store.save(old, secret=KEY_TWO)
    reopened, = ProfileStore(store.path, vault).profiles()
    assert reopened == rotated and old.fingerprint != rotated.fingerprint
    calls = []
    def post(profile, route, raw, headers, **options):
        calls.append(headers['Authorization'])
        return GOOD
    gateway = ProviderGateway(ledger, vault=vault, transport=SimpleNamespace(post=post))
    with pytest.raises(ProviderError):
        perform(gateway, reopened, request, approval(old, request))
    assert ledger.report('job') == []
    with pytest.raises(ProviderError):
        perform(gateway, old, request, approval(old, request))
    assert ledger.report('job')[0]['state'] == 'cancelled_before_send'
    assert calls == []
    assert perform(gateway, reopened, request, approval(reopened, request, 'new'), 'new') == GOOD
    assert calls == ['Bearer ' + KEY_TWO]
    assert ledger.report('new')[0]['output_sha256'] == hashlib.sha256(GOOD).hexdigest()
    assert KEY_ONE not in store.path.read_text() and KEY_TWO not in store.path.read_text()
    assert store.export_profiles()['profiles'][0]['credential_ref'] is None


@pytest.mark.parametrize('bad', ['secret', 'duplicate'])
def test_rejected_response_survives_profile_removal_and_ledger_reopen(tmp_path, bad):
    vault, store, saved, request, ledger = setup(tmp_path)
    raw = (json.dumps({'choices': [{'message': {'content': KEY_ONE}}]}).encode()
           if bad == 'secret' else b'{"choices":[{"message":{"content":"a","content":"b"}}]}')
    calls = []
    def post(*args, **kwargs):
        calls.append(True)
        return raw
    gateway = ProviderGateway(ledger, vault=vault, transport=SimpleNamespace(post=post))
    permit = approval(saved, request)
    with pytest.raises(ProviderError) as error:
        perform(gateway, saved, request, permit)
    assert KEY_ONE not in str(error.value)
    store.remove(saved.id)
    assert not vault.values and not store.profiles()
    reopened = BudgetLedger(ledger.path)
    row, = reopened.report('job')
    assert (row['state'], row['estimate_micros'], row['output_sha256']) == ('uncertain', 5, None)
    with pytest.raises(ProviderError):
        perform(ProviderGateway(reopened, vault=vault, transport=SimpleNamespace(post=post)),
                saved, request, permit, 'retry')
    assert calls == [True]


def test_active_dispatch_cannot_be_reconciled_while_profile_rotates(tmp_path):
    vault, store, saved, request, ledger = setup(tmp_path)
    entered, release = Event(), Event()
    calls = []
    def post(profile, route, raw, headers, **options):
        calls.append(headers['Authorization'])
        entered.set()
        assert release.wait(5)
        return GOOD
    gateway = ProviderGateway(ledger, vault=vault, transport=SimpleNamespace(post=post))
    permit = approval(saved, request)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(perform, gateway, saved, request, permit)
        try:
            assert entered.wait(5)
            rotated = store.save(saved, secret=KEY_TWO)
            assert rotated.fingerprint != saved.fingerprint
            other = BudgetLedger(ledger.path)
            with pytest.raises(ProviderError):
                other.reconcile_no_charge('op', confirmed=True)
            assert other.report('job')[0]['state'] == 'reserved'
        finally:
            release.set()
        assert future.result(timeout=5) == GOOD
    assert calls == ['Bearer ' + KEY_ONE]
    row, = BudgetLedger(ledger.path).report('job')
    assert row['state'] == 'complete' and row['output_sha256'] == hashlib.sha256(GOOD).hexdigest()
