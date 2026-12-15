"""Synthetic model-response admission and durable billing receipts; no network."""
import hashlib
import json
from types import SimpleNamespace

import pytest

from carr_library.providers import (BudgetLedger, JobApproval, ProviderError,
                                    ProviderGateway, ProviderProfile, ProviderRequest)

SECRET = 'synthetic-response-test-secret'


def response(message=None, **choice):
    return json.dumps({'choices': [{'message': message or {'content': 'Текст'},
                                    **choice}]}).encode()


def setup_gateway(tmp_path, raw, *, local=False):
    profile = ProviderProfile('writer', 'Writer', 'openai-compatible',
                              'http://127.0.0.1:8080/v1' if local else 'https://example.com/v1',
                              'test-model', ('llm',),
                              credential_ref=None if local else 'url-api-' + 'a' * 32,
                              local=local)
    request = ProviderRequest('llm', 'Synthetic text')
    approval = JobApproval('job', profile.fingerprint, (request.fingerprint(profile),),
                           budget_micros=0 if local else 10, max_calls=2,
                           mode='LOCAL_ONLY' if local else 'APPROVED_REMOTE', allow_loopback=local)
    ledger = BudgetLedger(tmp_path / 'ledger.sqlite')
    calls = []

    def post(*args, **kwargs):
        calls.append(True)
        return raw

    gateway = ProviderGateway(ledger, vault=SimpleNamespace(get=lambda *args: SECRET),
                              transport=SimpleNamespace(post=post))

    def perform(operation='op'):
        return gateway.perform(profile, request, approval=approval, operation_id=operation,
                               estimated_micros=0 if local else 5)

    return ledger, calls, perform


@pytest.mark.parametrize('raw', [
    b'{"choices":[{"message":{"content":"a","content":"b"}}]}',
    b'{"choices":[{"message":{"content":"a","tool_calls":[{}],"tool_calls":[]}}]}',
    b'{"choices":[{"message":{"content":"a"}}],"choices":[{"message":{"content":"b"}}]}',
    b'{"choices":[{"message":{"content":"a"}}],"usage":{"tokens":NaN}}',
    b'{"choices":[{"message":{"content":"a"}}],"usage":{"tokens":1e999}}',
    response().decode().encode('utf-16'),
    b'{"choices":[{"message":{"content":"\\ud800"}}]}',
    b'{"choices":[{"message":{"content":"\\u0000"}}]}',
    response({'content': 'text', 'function_call': {'name': 'synthetic'}}),
    response({'content': 'text', 'tool_calls': {}}),
    response({'content': 'text', 'tool_calls': False}),
    response({'content': 'text', 'role': 'tool'}),
    response(finish_reason='function_call'),
    response(finish_reason='tool_calls'),
    response(finish_reason='length'),
    response(finish_reason='content_filter'),
    response(finish_reason=None),
    response(finish_reason=''),
    response(finish_reason=0),
    response(finish_reason='future-unknown-reason'),
    b'{"choices":[{"message":{"content":"text"}},{"message":{"content":"second","tool_calls":[{}]}}]}',
    response({'content': SECRET}),
    response({'content': '\u0073' + SECRET[1:]}).replace(b'synthetic-response', b'\\u0073ynthetic-response'),
    response({'content': '&#115;' + SECRET[1:]}),
    json.dumps({'choices': [{'message': {'content': 'safe'}}], 'metadata': {SECRET: 'echo'}}).encode(),
    json.dumps({'choices': [{'message': {'content': 'safe'}}], 'metadata': {'echo': SECRET}}).encode(),
], ids=['duplicate-content', 'duplicate-tools', 'duplicate-choices', 'nan', 'overflow',
        'utf16', 'surrogate', 'nul', 'legacy-call', 'tool-map', 'tool-bool', 'role',
        'legacy-finish', 'tool-finish', 'length-finish', 'filtered-finish',
        'null-finish', 'empty-finish', 'numeric-finish', 'unknown-finish',
        'second-choice', 'secret', 'json-secret',
        'html-secret', 'secret-key', 'secret-metadata'])
def test_rejected_response_retains_uncertain_reservation(tmp_path, raw):
    ledger, calls, perform = setup_gateway(tmp_path, raw)
    with pytest.raises(ProviderError) as caught:
        perform()
    assert SECRET not in str(caught.value)
    row = BudgetLedger(ledger.path).report('job')[0]
    assert row['state'] == 'uncertain'
    assert row['estimate_micros'] == 5
    assert row['output_sha256'] is None
    with pytest.raises(ProviderError):
        perform('second')
    assert calls == [True]


@pytest.mark.parametrize('local,raw', [
    (False, response()),
    (False, response({'content': 'Текст 🎵', 'role': 'assistant', 'tool_calls': [], 'function_call': None}, finish_reason='stop')),
    (True, response({'content': SECRET})),
])
def test_valid_response_preserves_exact_bytes_and_receipt(tmp_path, local, raw):
    ledger, calls, perform = setup_gateway(tmp_path, raw, local=local)
    assert perform() == raw
    row = ledger.report('job')[0]
    assert row['state'] == 'complete'
    assert row['output_sha256'] == hashlib.sha256(raw).hexdigest()
    assert calls == [True]
