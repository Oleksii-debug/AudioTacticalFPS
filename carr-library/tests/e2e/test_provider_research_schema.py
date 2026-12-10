"""One approved local schema request; synthetic transport, never model inference."""
from dataclasses import FrozenInstanceError, asdict, replace
from hashlib import sha256
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from carr_library.providers import (BudgetLedger, JobApproval, LocalPlanRequest,
    LocalResearchRequest, MAX_LOCAL_RESEARCH_SCHEMA, MAX_LOCAL_RESEARCH_SYSTEM,
    ProviderError, ProviderGateway, ProviderProfile, ProviderRequest)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False)


SCHEMA = {'type': 'object', 'properties': {'decision': {'enum': ['answer', 'abstain']}},
          'required': ['decision'], 'additionalProperties': False}


def request(**changes):
    fields = dict(system_text='Use only the supplied excerpts. Return the requested JSON.',
                  response_schema=canonical(SCHEMA))
    fields.update(changes)
    return LocalResearchRequest('llm', canonical({'question': 'Which procedure is recorded?',
        'sources': [{'id': 'E1', 'text': 'A synthetic source excerpt.'}]}), **fields)


@pytest.fixture
def context(tmp_path):
    profile = ProviderProfile('local-test', 'Local test', 'openai-compatible',
        'http://127.0.0.1:8080/v1', 'test-model', ('llm',), local=True)
    state = SimpleNamespace(calls=[], failure=False)

    class Transport:
        def post(self, selected, route, payload, headers, **options):
            state.calls.append((selected, route, json.loads(payload), dict(headers)))
            if state.failure:
                raise ProviderError('Synthetic server rejected constrained decoding')
            return b'{"choices":[{"message":{"content":"{}"},"finish_reason":"stop"}]}'

    ledger = BudgetLedger(tmp_path / 'ledger.sqlite')
    return SimpleNamespace(profile=profile, state=state, ledger=ledger,
        gateway=ProviderGateway(ledger, transport=Transport()))


def approval(profile, selected, **changes):
    return JobApproval(uuid4().hex, profile.fingerprint,
        (selected.fingerprint(profile),), **{'allow_loopback': True, **changes})


def perform(context, selected, *, grant=None, operation=None, **options):
    return context.gateway.perform(context.profile, selected,
        approval=grant or approval(context.profile, selected),
        operation_id=operation or uuid4().hex, estimated_micros=0, **options)


def test_research_wire_separates_protocol_data_and_transports_the_exact_schema(context):
    selected = request()
    grant = approval(context.profile, selected)
    perform(context, selected, grant=grant)
    actual_profile, route, wire, headers = context.state.calls[0]
    assert actual_profile == context.profile and route == '/chat/completions' and headers == {}
    assert wire == {'model': 'test-model', 'stream': False,
        'messages': [{'role': 'system', 'content': selected.system_text},
                     {'role': 'user', 'content': selected.text}],
        'response_format': {'type': 'json_object', 'schema': SCHEMA}, 'max_tokens': 1536}
    assert len(context.state.calls) == 1
    assert context.ledger.report(grant.job_id)[0]['state'] == 'complete'
    original_hash = selected.fingerprint(context.profile)
    wire['response_format']['schema']['properties']['decision']['enum'].append('changed')
    assert selected.response_schema == canonical(SCHEMA)
    assert selected.fingerprint(context.profile) == original_hash
    with pytest.raises(FrozenInstanceError):
        selected.system_text = 'Changed after approval'


def test_default_output_budget_is_immutable_and_in_the_exact_approval_fingerprint(context):
    selected = request()
    assert selected.max_output_tokens == 1536
    fields = asdict(selected)
    assert fields['max_output_tokens'] == 1536
    expected = sha256(canonical({'profile': context.profile.fingerprint,
                                 'request': fields}).encode()).hexdigest()
    assert selected.fingerprint(context.profile) == expected
    with pytest.raises(FrozenInstanceError):
        selected.max_output_tokens = 2048


@pytest.mark.parametrize('tokens', [64, 65, 1536, 2048])
def test_approved_output_budget_is_sent_exactly_once_on_the_typed_research_wire(context, tokens):
    selected = request(max_output_tokens=tokens)
    grant = approval(context.profile, selected)
    perform(context, selected, grant=grant)
    assert len(context.state.calls) == 1
    assert context.state.calls[0][2]['max_tokens'] == tokens
    assert context.ledger.report(grant.job_id)[0]['state'] == 'complete'


@pytest.mark.parametrize('tokens', [
    None, True, False, '1536', 1536.0, float('nan'), float('inf'), float('-inf'),
    [], {}, -1, 0, 63, 2049, 10**100,
])
def test_output_budget_rejects_noninteger_nonfinite_and_out_of_range_values(tokens):
    with pytest.raises(ProviderError, match='output budget'):
        request(max_output_tokens=tokens)


def test_existing_planner_fields_fingerprint_and_single_user_wire_are_unchanged(context):
    selected = LocalPlanRequest('llm', 'List the selected library.')
    old_fields = {'capability': 'llm', 'text': 'List the selected library.',
                  'voice': None, 'duration_seconds': None, 'response_format': 'json_object'}
    assert asdict(selected) == old_fields
    expected = sha256(canonical({'profile': context.profile.fingerprint,
                                 'request': old_fields}).encode()).hexdigest()
    assert selected.fingerprint(context.profile) == expected
    perform(context, selected)
    assert context.state.calls[0][2] == {'model': 'test-model', 'stream': False,
        'messages': [{'role': 'user', 'content': selected.text}],
        'response_format': {'type': 'json_object'}}


def test_generic_request_fields_fingerprint_and_wire_have_no_research_output_budget(context):
    selected = ProviderRequest('llm', 'An ordinary approved task.')
    old_fields = {'capability': 'llm', 'text': selected.text, 'voice': None,
                  'duration_seconds': None}
    assert asdict(selected) == old_fields
    expected = sha256(canonical({'profile': context.profile.fingerprint,
                                 'request': old_fields}).encode()).hexdigest()
    assert selected.fingerprint(context.profile) == expected
    perform(context, selected)
    assert context.state.calls[0][2] == {'model': 'test-model', 'stream': False,
        'messages': [{'role': 'user', 'content': selected.text}]}


@pytest.mark.parametrize('changed_field', ['system_text', 'text', 'response_schema', 'output_budget', 'legacy_type'])
def test_approval_cannot_authorize_changed_protocol_data_schema_or_request_type(context, changed_field):
    original = request()
    grant = approval(context.profile, original)
    if changed_field == 'legacy_type':
        changed = LocalPlanRequest('llm', original.text)
    elif changed_field == 'response_schema':
        changed = replace(original, response_schema=canonical({**SCHEMA, 'description': 'Changed protocol'}))
    elif changed_field == 'output_budget':
        changed = replace(original, max_output_tokens=1024)
    else:
        changed = replace(original, **{changed_field: getattr(original, changed_field) + ' Changed.'})
    assert changed.fingerprint(context.profile) != original.fingerprint(context.profile)
    with pytest.raises(ProviderError, match='outside the approved job'):
        perform(context, changed, grant=grant)
    assert context.state.calls == [] and context.ledger.report(grant.job_id) == []


@pytest.mark.parametrize('bad_schema', [
    {}, None, '', '{}', '[]', 'true', '"object"',
    '{"type":"object","type":"array"}',
    '{"properties":{"item":{"type":"string","type":"integer"}},"type":"object"}',
    '{"type": "object"}',
    '{"maximum":NaN,"type":"number"}',
    '{"maximum":Infinity,"type":"number"}',
    '{"minimum":-Infinity,"type":"number"}',
    '{"maximum":1e9999,"type":"number"}',
    '{"description":"\ud800","type":"object"}',
    canonical({'$ref': 'https://example.invalid/schema'}),
    canonical({'type': 'object', 'properties': {'item': {'$ref': '#/definitions/item'}}}),
    canonical({'$schema': 'https://example.invalid/meta-schema', 'type': 'object'}),
])
def test_schema_requires_one_canonical_finite_reference_free_immutable_object(bad_schema):
    with pytest.raises(ProviderError, match='canonical JSON schema'):
        request(response_schema=bad_schema)


@pytest.mark.parametrize('bad_system', [None, {}, '', ' \n\t', 'protocol\x00tail', '\ud800'])
def test_system_protocol_is_nonempty_immutable_text_without_nul_or_invalid_unicode(bad_system):
    with pytest.raises(ProviderError, match='system protocol'):
        request(system_text=bad_system)


def test_system_and_schema_limits_count_utf8_bytes_not_only_characters():
    system = 'ї' * (MAX_LOCAL_RESEARCH_SYSTEM // 2)
    request(system_text=system)
    with pytest.raises(ProviderError, match='system protocol'):
        request(system_text=system + 'ї')
    base = canonical({'description': '', 'type': 'object'})
    padding = MAX_LOCAL_RESEARCH_SCHEMA - len(base.encode())
    schema = canonical({'description': 'ї' * (padding // 2) + 'x' * (padding % 2), 'type': 'object'})
    assert len(schema.encode()) == MAX_LOCAL_RESEARCH_SCHEMA
    request(response_schema=schema)
    with pytest.raises(ProviderError, match='canonical JSON schema'):
        request(response_schema=canonical({'description': json.loads(schema)['description'] + 'ї',
                                          'type': 'object'}))


@pytest.mark.parametrize('options', [
    {'mode': 'APPROVED_REMOTE'}, {'mode': 'HYBRID'}, {'allow_loopback': False},
    {'max_calls': 2}, {'budget_micros': 1},
])
def test_research_keeps_exact_single_call_zero_spend_local_only_authority(context, options):
    selected = request()
    grant = approval(context.profile, selected, **options)
    with pytest.raises(ProviderError, match='one JSON-object proposal'):
        perform(context, selected, grant=grant)
    assert context.state.calls == [] and context.ledger.report(grant.job_id) == []


def test_research_does_not_send_schema_or_sources_to_a_remote_profile(context):
    selected = request()
    context.profile = replace(context.profile, endpoint='https://example.invalid/v1', local=False)
    grant = approval(context.profile, selected, mode='APPROVED_REMOTE', allow_loopback=False)
    with pytest.raises(ProviderError, match='one JSON-object proposal'):
        perform(context, selected, grant=grant)
    assert context.state.calls == [] and context.ledger.report(grant.job_id) == []


def test_server_format_rejection_is_uncertain_without_unconstrained_fallback_or_retry(context):
    selected = request()
    grant, operation = approval(context.profile, selected), uuid4().hex
    context.state.failure = True
    with pytest.raises(ProviderError):
        perform(context, selected, grant=grant, operation=operation)
    assert context.ledger.report(grant.job_id)[0]['state'] == 'uncertain'
    with pytest.raises(ProviderError, match='already recorded'):
        perform(context, selected, grant=grant, operation=operation)
    assert len(context.state.calls) == 1
    assert context.state.calls[0][2]['response_format'] == {'type': 'json_object', 'schema': SCHEMA}


def test_stop_before_dispatch_does_not_create_a_reservation_or_call(context):
    selected = request()
    grant = approval(context.profile, selected)
    with pytest.raises(ProviderError, match='cancelled'):
        perform(context, selected, grant=grant, cancelled=lambda: True)
    assert context.state.calls == [] and context.ledger.report(grant.job_id) == []


def test_full_serialized_wire_budget_includes_system_and_schema(context):
    # Each input is within its own UTF-8 limit, but JSON escaping expands data.
    selected = replace(request(system_text='S' * MAX_LOCAL_RESEARCH_SYSTEM),
                       text='A' + '\n' * (256 * 1024 - 1))
    grant = approval(context.profile, selected)
    with pytest.raises(ProviderError, match='Request exceeds its resource budget'):
        perform(context, selected, grant=grant)
    assert context.state.calls == [] and context.ledger.report(grant.job_id) == []
