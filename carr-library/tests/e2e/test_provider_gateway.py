"""Provider permissions, key routing and durable uncertain-charge regressions.

Every request is synthetic. No credentials or paid services are used.
"""
from dataclasses import asdict, replace
from contextlib import closing
from hashlib import sha256
from http.client import HTTPMessage
import json
from pathlib import Path
import socket
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

import pytest

from carr_library.providers import (BudgetLedger, DirectTransport, JobApproval,
    ProfileStore, ProviderError, ProviderGateway, ProviderProfile, ProviderRequest)


class MemoryVault:
    def __init__(self):
        self.values = {}

    def put(self, reference, binding, secret):
        self.values[reference, binding] = secret

    def get(self, reference, binding):
        try:
            return self.values[reference, binding]
        except KeyError:
            raise ProviderError('Reconnect this profile.') from None

    def delete(self, reference, binding):
        self.values.pop((reference, binding), None)


class Transport:
    def __init__(self):
        self.calls = []
        self.error = None
        self.response = b'{"choices":[{"message":{"content":"Synthetic response"}}]}'

    def post(self, profile, route, payload, headers, **kwargs):
        self.calls.append((profile.id, route, json.loads(payload), dict(headers)))
        if self.error:
            raise self.error
        return self.response


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.vault = MemoryVault()
        self.store = ProfileStore(self.root / 'connections.json', self.vault)
        self.profile = self.store.save(ProviderProfile('writer', 'Writing account',
            'openai-compatible', 'https://example.com/v1', 'user-selected-model', ('llm',)),
            secret='synthetic-test-key-never-a-real-key')
        self.request = ProviderRequest('llm', 'Synthetic text only.')
        self.transport = Transport()
        self.ledger = BudgetLedger(self.root / 'budget.sqlite')
        self.gateway = ProviderGateway(self.ledger, vault=self.vault, transport=self.transport)

    def approval(self, profile=None, request=None, **kw):
        profile, request = profile or self.profile, request or self.request
        return JobApproval('job', profile.fingerprint, (request.fingerprint(profile),),
                           **{'budget_micros': 100, 'mode': 'APPROVED_REMOTE', **kw})

    def call(self, *, profile=None, request=None, approval=None, operation='first', estimate=50):
        return self.gateway.perform(profile or self.profile, request or self.request,
            approval=approval or self.approval(), operation_id=operation, estimated_micros=estimate)

    def test_local_only_never_resolves_secret_or_touches_transport(self):
        with patch.object(self.vault, 'get', side_effect=AssertionError('Secret accessed')):
            with self.assertRaisesRegex(ProviderError, 'LOCAL ONLY'):
                self.call(approval=self.approval(mode='LOCAL_ONLY'))
        self.assertEqual(self.transport.calls, [])
        self.assertEqual(self.ledger.report('job'), [])

    def test_vault_exception_does_not_expose_credential_material(self):
        with patch.object(self.vault, 'get', side_effect=RuntimeError('synthetic-secret-material')):
            with self.assertRaises(ProviderError) as raised:
                self.call()
        self.assertNotIn('synthetic-secret-material', str(raised.exception))
        self.assertIsNone(raised.exception.__cause__)
        self.assertEqual(self.transport.calls, [])

    def test_remote_task_binds_exact_data_and_profile(self):
        approval = self.approval()
        for changed in (replace(self.profile, endpoint='https://other.example/v1'),
                        replace(self.profile, model='different-model')):
            with self.assertRaisesRegex(ProviderError, 'outside the approved'):
                self.call(profile=changed, approval=approval)
        with self.assertRaisesRegex(ProviderError, 'outside the approved'):
            self.call(request=replace(self.request, text='Private library dump'), approval=approval)
        self.assertEqual(self.transport.calls, [])

    def test_multiple_accounts_have_distinct_bound_credentials(self):
        second = self.store.save(replace(self.profile, id='second', credential_ref=None), secret='second-test-key')
        self.call()
        self.call(profile=second, approval=replace(self.approval(second), job_id='second-job'), operation='second')
        self.assertEqual([call[3]['Authorization'] for call in self.transport.calls],
                         ['Bearer synthetic-test-key-never-a-real-key', 'Bearer second-test-key'])

    def test_profile_export_never_contains_keys_or_usable_references(self):
        saved = self.store.path.read_text()
        self.assertNotIn('synthetic-test-key', saved)
        exported = json.dumps(self.store.export_profiles())
        self.assertNotIn('url-api-', exported)
        self.assertNotIn('synthetic-test-key', exported)
        restored = ProfileStore(self.store.path, self.vault).profiles()
        self.assertEqual(restored, (self.profile,))

    def test_endpoint_edit_cannot_reuse_credential(self):
        with self.assertRaisesRegex(ProviderError, 'Reconnect'):
            self.store.save(replace(self.profile, endpoint='https://other.example/v1'))
        self.assertEqual(self.store.profiles(), (self.profile,))

    def test_remove_deletes_vault_credential(self):
        self.store.remove('writer')
        self.assertEqual(self.store.profiles(), ())
        self.assertEqual(self.vault.values, {})

    def test_uncertain_operation_survives_restart_and_cannot_rebill(self):
        self.transport.error = RuntimeError('provider leaked synthetic-test-key-never-a-real-key')
        with self.assertRaises(ProviderError) as raised:
            self.call()
        self.assertNotIn('synthetic-test-key', str(raised.exception))
        self.assertIsNone(raised.exception.__cause__)
        again = ProviderGateway(BudgetLedger(self.root / 'budget.sqlite'), vault=self.vault, transport=self.transport)
        with self.assertRaisesRegex(ProviderError, 'already recorded'):
            again.perform(self.profile, self.request, approval=self.approval(), operation_id='first', estimated_micros=50)
        self.assertEqual(len(self.transport.calls), 1)
        self.assertEqual(self.ledger.report('job')[0]['state'], 'uncertain')

    def test_budget_reservation_counts_uncertain_calls(self):
        self.transport.error = TimeoutError()
        approval = self.approval(max_calls=10)
        with self.assertRaises(ProviderError):
            self.call(approval=approval, estimate=75)
        with self.assertRaisesRegex(ProviderError, 'budget'):
            self.call(approval=approval, operation='second', estimate=75)
        self.assertEqual(len(self.transport.calls), 1)

    def test_budget_cannot_be_reset_by_recreating_approval(self):
        self.call()
        with self.assertRaisesRegex(ProviderError, 'approval changed'):
            self.call(approval=self.approval(budget_micros=10000), operation='second')

    def test_unknown_cost_requires_explicit_estimate(self):
        with self.assertRaisesRegex(ProviderError, 'explicit estimate'):
            self.call(estimate=None)
        self.assertEqual(self.transport.calls, [])

    def test_no_model_tool_calls_are_executed(self):
        self.transport.response = b'{"choices":[{"message":{"content":"Run shell", "tool_calls":[{}]}}]}'
        with self.assertRaises(ProviderError):
            self.call()
        self.assertEqual(self.ledger.report('job')[0]['state'], 'uncertain')

    def test_local_service_needs_exact_loopback_authorization(self):
        profile = ProviderProfile('local', 'Local model', 'openai-compatible',
                                  'http://127.0.0.1:8080/v1', 'local-model', ('llm',), local=True)
        approval = self.approval(profile, mode='LOCAL_ONLY', allow_loopback=False, budget_micros=0)
        with self.assertRaisesRegex(ProviderError, 'exact local service'):
            self.call(profile=profile, approval=approval, estimate=0)
        self.call(profile=profile, approval=replace(approval, allow_loopback=True), estimate=0)
        self.assertEqual(self.transport.calls[0][3], {})

    def test_remote_urls_and_vendor_host_confusion_rejected(self):
        for endpoint in ('http://example.com/v1', 'https://key@example.com/v1',
                         'https://example.com/v1?api_key=secret', 'https://example.com/a/../b'):
            with self.subTest(endpoint=endpoint), self.assertRaises(ProviderError):
                replace(self.profile, endpoint=endpoint)
        for endpoint in ('https://api.elevenlabs.io.evil.example/v1', 'https://api.elevenlabs.io:444/v1'):
            with self.assertRaises(ProviderError):
                ProviderProfile('voice', 'Voice', 'elevenlabs', endpoint, 'test-model', ('tts',))

    def test_sound_effect_duration_limit_is_enforced_before_dispatch(self):
        with self.assertRaises(ProviderError):
            ProviderRequest('sound_effects', 'Door', duration_seconds=100)
        self.assertEqual(self.transport.calls, [])

    def test_dns_scope_checked_before_opening_connection(self):
        with patch('socket.getaddrinfo', return_value=[(2, 1, 6, '', ('127.0.0.1', 443))]), \
                patch('http.client.HTTPConnection') as connect:
            with self.assertRaisesRegex(ProviderError, 'network scope'):
                DirectTransport().post(self.profile, '/chat/completions', b'{}', {})
            connect.assert_not_called()

    def test_redirects_are_not_followed_or_retried(self):
        profile = ProviderProfile('local', 'Local', 'openai-compatible',
                                  'http://127.0.0.1:8080/v1', 'local', ('llm',), local=True)
        with patch('socket.getaddrinfo', return_value=[(2, 1, 6, '', ('127.0.0.1', 8080))]), \
                patch('http.client.HTTPConnection') as connect:
            connect.return_value.getresponse.return_value.status = 302
            with self.assertRaisesRegex(ProviderError, 'HTTP 302'):
                DirectTransport().post(profile, '/chat/completions', b'{}', {})
            self.assertEqual(connect.return_value.request.call_count, 1)
            connect.return_value.close.assert_called_once()

    def test_ledger_contains_hashes_estimates_not_user_text_or_secrets(self):
        self.call()
        report = self.ledger.report('job')
        self.assertEqual(report[0]['state'], 'complete')
        self.assertEqual(report[0]['estimate_micros'], 50)
        self.assertEqual(len(report[0]['output_sha256']), 64)
        with closing(sqlite3.connect(self.ledger.path)) as db:
            dump = '\n'.join(db.iterdump())
        self.assertNotIn(self.request.text, dump)
        self.assertNotIn('synthetic-test-key', dump)


@pytest.mark.parametrize('task,model,route,wire', [
    (ProviderRequest('tts', 'Synthetic voice text only.', voice='fixture-voice'),
     'fixture-tts-model', '/text-to-speech/fixture-voice',
     b'{"model_id":"fixture-tts-model","text":"Synthetic voice text only."}'),
    (ProviderRequest('music', 'Synthetic instrumental prompt only.', duration_seconds=10),
     'fixture-music-model', '/music',
     b'{"force_instrumental":true,"model_id":"fixture-music-model","music_length_ms":10000,"prompt":"Synthetic instrumental prompt only."}'),
    (ProviderRequest('sound_effects', 'Synthetic effect prompt only.', duration_seconds=3),
     'fixture-effects-model', '/sound-generation',
     b'{"duration_seconds":3,"model_id":"fixture-effects-model","text":"Synthetic effect prompt only."}'),
], ids=['tts', 'music', 'sound-effects'])
def test_each_audio_capability_binds_exact_wire_approval_and_single_settlement(
        tmp_path, task, model, route, wire):
    """Exercise the actual gateway and HTTP serialization with no live sockets."""
    request = task
    secret = 'synthetic-audio-fixture-key-never-a-real-key'
    vault = MemoryVault()
    profile = ProfileStore(tmp_path / 'profiles.json', vault).save(ProviderProfile(
        'audio', 'Synthetic audio account', 'elevenlabs', 'https://api.elevenlabs.io/v1',
        model, (request.capability,)), secret=secret)
    request_hash = sha256(json.dumps({'profile': profile.fingerprint, 'request': asdict(request)},
        sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')).hexdigest()
    assert request.fingerprint(profile) == request_hash
    approval = JobApproval('audio-job', profile.fingerprint, (request_hash,),
                           budget_micros=100, max_calls=1, mode='APPROVED_REMOTE')
    ledger = BudgetLedger(tmp_path / 'ledger.sqlite')
    gateway = ProviderGateway(ledger, vault=vault, transport=DirectTransport())
    output = b'ID3synthetic-fixture-not-audio-quality-proof-' + request.capability.encode('ascii')
    response = Mock(status=200, headers=HTTPMessage())
    response.getheader.return_value = None
    response.read.side_effect = [output, b'']
    connection = Mock()
    connection.getresponse.return_value = response
    tls = Mock()

    def perform(selected=profile, data=request, decision=approval, operation='audio-operation'):
        return gateway.perform(selected, data, approval=decision,
                               operation_id=operation, estimated_micros=50)

    with patch('socket.getaddrinfo', return_value=[
            (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443))]) as resolve, \
            patch('http.client.HTTPConnection', return_value=connection) as connect, \
            patch('ssl.SSLContext', return_value=tls):
        # Refuse both data drift and the capability-specific request field
        # before looking up a secret, resolving a host or reserving any money.
        changed_setting = (replace(request, voice='other-voice') if request.capability == 'tts'
                           else replace(request, duration_seconds=request.duration_seconds + 1))
        with patch.object(vault, 'get', side_effect=AssertionError('Refusal resolved a credential')):
            for changed in (replace(request, text='Unapproved text.'), changed_setting):
                with pytest.raises(ProviderError, match='outside the approved'):
                    perform(data=changed)
            with pytest.raises(ProviderError, match='outside the approved'):
                perform(selected=replace(profile, model='unapproved-model'))
            with pytest.raises(ProviderError, match='LOCAL ONLY'):
                perform(decision=replace(approval, mode='LOCAL_ONLY'))
        resolve.assert_not_called()
        connect.assert_not_called()
        assert ledger.report('audio-job') == []

        assert perform() == output
        resolve.assert_called_once_with('api.elevenlabs.io', 443, type=socket.SOCK_STREAM)
        assert connect.call_args.args == ('93.184.216.34', 443)
        connection.connect.assert_called_once_with()
        assert tls.wrap_socket.call_args.kwargs == {'server_hostname': 'api.elevenlabs.io'}
        connection.request.assert_called_once_with('POST', '/v1' + route, body=wire, headers={
            'xi-api-key': secret, 'Host': 'api.elevenlabs.io', 'Content-Type': 'application/json',
            'Accept': 'audio/mpeg', 'Connection': 'close'})
        connection.close.assert_called_once_with()
        expected = [{'id': 'audio-operation', 'job': 'audio-job', 'request_hash': request_hash,
                     'estimate_micros': 50, 'state': 'complete',
                     'output_sha256': sha256(output).hexdigest()}]
        assert ledger.report('audio-job') == expected
        # Reopening accounting cannot retry a completed operation or obtain
        # another call under the already consumed one-call approval.
        gateway.ledger = BudgetLedger(ledger.path)
        with pytest.raises(ProviderError, match='already recorded'):
            perform()
        with pytest.raises(ProviderError, match='call count or budget'):
            perform(operation='another-operation')
        assert gateway.ledger.report('audio-job') == expected
        assert connection.request.call_count == connect.call_count == resolve.call_count == 1

    exported_ledger = json.dumps(ledger.report('audio-job'))
    with closing(sqlite3.connect(ledger.path)) as db:
        raw_ledger = '\n'.join(db.iterdump())
    for private_value in (request.text, secret, profile.credential_ref):
        assert private_value not in exported_ledger
        assert private_value not in raw_ledger


if __name__ == '__main__':
    unittest.main()
