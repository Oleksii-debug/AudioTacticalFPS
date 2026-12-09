"""Controlled optional audio contracts; no live vendor, credentials or audio quality claim.

Each public synthetic request crosses the real profile, approval and durable
ledger boundaries. Only the transport and credential store are in memory.
"""
from dataclasses import replace
from hashlib import sha256
import json
import socket

import pytest

from carr_library.providers import (BudgetLedger, JobApproval, ProfileStore,
    ProviderError, ProviderGateway, ProviderProfile, ProviderRequest)


MODES = ('tts', 'music', 'sound_effects')
AUDIO = b'ID3-public-synthetic-contract-fixture-not-audio-quality-evidence'


class Vault:
    def __init__(self):
        self.values, self.reads = {}, []

    def put(self, reference, binding, secret):
        self.values[reference, binding] = secret

    def get(self, reference, binding):
        self.reads.append((reference, binding))
        return self.values[reference, binding]

    def delete(self, reference, binding):
        self.values.pop((reference, binding), None)


class ControlledTransport:
    def __init__(self):
        self.calls, self.error = [], None

    def post(self, profile, route, payload, headers, **options):
        self.calls.append((profile.id, profile.endpoint, route,
                           json.loads(payload), dict(headers)))
        if self.error is not None:
            raise self.error
        return AUDIO


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        pytest.fail('A controlled optional-mode test attempted a real network operation.')
    monkeypatch.setattr(socket, 'getaddrinfo', refuse)
    monkeypatch.setattr(socket, 'create_connection', refuse)


@pytest.fixture(params=MODES)
def route(tmp_path, request):
    mode = request.param
    vault, transport = Vault(), ControlledTransport()
    store = ProfileStore(tmp_path / 'profiles.json', vault)
    profile = store.save(ProviderProfile('account-one', 'Synthetic audio account',
        'elevenlabs', 'https://api.elevenlabs.io/v1', 'controlled-' + mode,
        (mode,)), secret='public-synthetic-account-one')
    task = ProviderRequest(mode, 'Public synthetic audio task.',
        voice='synthetic-voice' if mode == 'tts' else None,
        duration_seconds=10 if mode != 'tts' else None)
    ledger = BudgetLedger(tmp_path / 'ledger.sqlite')
    gateway = ProviderGateway(ledger, vault=vault, transport=transport)
    return store, vault, transport, profile, task, ledger, gateway


def permit(profile, task, job='reviewed-job'):
    return JobApproval(job, profile.fingerprint, (task.fingerprint(profile),),
        budget_micros=7, max_calls=1, mode='APPROVED_REMOTE')


def perform(gateway, profile, task, approval, operation='operation', estimate=7):
    return gateway.perform(profile, task, approval=approval,
        operation_id=operation, estimated_micros=estimate)


def expected_wire(profile, task):
    # These are the app's three declared adapter contracts. Real vendor account,
    # model availability, inference, billing and sound quality are not exercised.
    return {
        'tts': ('/text-to-speech/synthetic-voice',
                {'text': task.text, 'model_id': profile.model}),
        'music': ('/music', {'prompt': task.text, 'model_id': profile.model,
                           'music_length_ms': 10000, 'force_instrumental': True}),
        'sound_effects': ('/sound-generation',
            {'text': task.text, 'model_id': profile.model, 'duration_seconds': 10}),
    }[task.capability]


def test_each_audio_mode_routes_exact_reviewed_task_and_account_key(route):
    store, vault, transport, first, task, ledger, gateway = route
    second = store.save(replace(first, id='account-two', credential_ref=None),
                        secret='public-synthetic-account-two')
    for index, profile in enumerate((first, second), 1):
        job = 'reviewed-account-' + str(index)
        assert perform(gateway, profile, task, permit(profile, task, job),
                       operation='operation-' + str(index)) == AUDIO
        path, body = expected_wire(profile, task)
        assert transport.calls[-1] == (profile.id, 'https://api.elevenlabs.io/v1',
            path, body, {'xi-api-key': 'public-synthetic-account-' + ('one' if index == 1 else 'two')})
        row, = BudgetLedger(ledger.path).report(job)
        assert (row['state'], row['estimate_micros'], row['output_sha256']) == (
            'complete', 7, sha256(AUDIO).hexdigest())
    assert len(transport.calls) == 2
    assert vault.reads == [(first.credential_ref, first.credential_binding),
                           (second.credential_ref, second.credential_binding)]
    for key in ('public-synthetic-account-one', 'public-synthetic-account-two'):
        assert key not in store.path.read_text()
        assert key not in json.dumps(ledger.report('reviewed-account-1'))
        assert key not in json.dumps(store.export_profiles())


@pytest.mark.parametrize('case', ['local-only', 'changed-text', 'changed-model',
                                  'changed-voice-or-duration', 'unknown-cost'])
def test_each_audio_mode_refuses_unapproved_scope_before_credentials_or_transport(route, case):
    _, vault, transport, profile, task, ledger, gateway = route
    approval, estimate = permit(profile, task), 7
    if case == 'local-only':
        approval = replace(approval, mode='LOCAL_ONLY')
    elif case == 'changed-text':
        task = replace(task, text='Different unreviewed synthetic content.')
    elif case == 'changed-model':
        profile = replace(profile, model='different-controlled-model')
    elif case == 'changed-voice-or-duration':
        task = (replace(task, voice='different-synthetic-voice') if task.capability == 'tts'
                else replace(task, duration_seconds=11))
    else:
        estimate = None
    with pytest.raises(ProviderError):
        perform(gateway, profile, task, approval, estimate=estimate)
    assert vault.reads == []
    assert transport.calls == []
    assert BudgetLedger(ledger.path).report(approval.job_id) == []


def test_each_audio_mode_keeps_uncertain_charge_and_forbids_replay_after_reopen(route):
    _, vault, transport, profile, task, ledger, gateway = route
    approval = permit(profile, task)
    transport.error = TimeoutError('public-synthetic-account-one')
    with pytest.raises(ProviderError) as error:
        perform(gateway, profile, task, approval)
    assert 'public-synthetic-account-one' not in str(error.value)
    assert error.value.__suppress_context__
    reopened = BudgetLedger(ledger.path)
    row, = reopened.report(approval.job_id)
    assert (row['state'], row['estimate_micros'], row['output_sha256']) == ('uncertain', 7, None)
    restored_gateway = ProviderGateway(reopened, vault=vault, transport=transport)
    for identity in ('operation', 'new-operation'):
        with pytest.raises(ProviderError):
            perform(restored_gateway, profile, task, approval, operation=identity)
    assert len(transport.calls) == 1
    assert vault.reads == [(profile.credential_ref, profile.credential_binding)]
