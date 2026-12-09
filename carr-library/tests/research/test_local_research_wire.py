"""Research decoder constraints preserve existing approval and refusal boundaries."""
from dataclasses import asdict, replace
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from carr_library.providers import (BudgetLedger, JobApproval, LocalPlanRequest,
    LocalResearchRequest, ProviderError, ProviderGateway, ProviderProfile,
    ProviderRequest, _digest)
from carr_library.research.local_answers import _parse


@pytest.fixture
def context(tmp_path):
    profile = ProviderProfile('local-test', 'Local test', 'openai-compatible',
        'http://127.0.0.1:8080/v1', 'test-model', ('llm',), local=True)
    state = SimpleNamespace(calls=[], unsupported=False)
    class Transport:
        def post(self, selected, route, payload, headers, **options):
            state.calls.append((selected, route, json.loads(payload), headers))
            if state.unsupported:
                raise ProviderError('This server does not support structured research output.')
            return b'{"choices":[{"finish_reason":"stop","message":{"content":"{}"}}]}'
    ledger = BudgetLedger(tmp_path / 'ledger.sqlite')
    return SimpleNamespace(profile=profile, state=state, ledger=ledger,
        gateway=ProviderGateway(ledger, transport=Transport()))


def grant(profile, request, **options):
    return JobApproval(uuid4().hex, profile.fingerprint, (request.fingerprint(profile),),
                       **{'allow_loopback': True, **options})


def call(c, request, *, approval=None, profile=None, estimate=0):
    profile = profile or c.profile
    return c.gateway.perform(profile, request,
        approval=approval or grant(profile, request), operation_id=uuid4().hex,
        estimated_micros=estimate)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_wire_requires_full_shape_and_selected_sources_and_language(context, language):
    c = context
    request = LocalResearchRequest('llm', 'Only authenticated synthetic excerpts.',
                                  language=language, source_keys=('E1', 'E2'))
    call(c, request)
    assert len(c.state.calls) == 1
    _, route, payload, headers = c.state.calls[0]
    assert route == '/chat/completions' and not headers
    assert payload['stream'] is False
    assert payload['messages'] == [{'role': 'user', 'content': request.text}]
    response = payload['response_format']
    assert response['type'] == 'json_schema' and response['json_schema']['strict'] is True
    schema = response['json_schema']['schema']
    assert set(schema['required']) == {'schema', 'status', 'reason', 'claims'}
    assert schema['additionalProperties'] is False
    assert schema['properties']['reason']['enum'] == ['', request.abstention_reason]
    assert ('Надані' in request.abstention_reason) == (language == 'uk')
    claim = schema['properties']['claims']['items']
    assert claim['additionalProperties'] is False
    assert set(claim['required']) == {'text', 'evidence'}
    assert claim['properties']['evidence']['items']['enum'] == ['E1', 'E2']


def test_existing_generic_and_plan_approvals_and_wire_remain_identical(context):
    c = context
    for request in (ProviderRequest('llm', 'Example'), LocalPlanRequest('llm', 'Example')):
        expected = _digest({'profile': c.profile.fingerprint, 'request': asdict(request)})
        assert request.fingerprint(c.profile) == expected
        call(c, request)
    assert 'response_format' not in c.state.calls[0][2]
    assert c.state.calls[1][2]['response_format'] == {'type': 'json_object'}


def test_approval_binds_language_keys_exact_schema_and_request_type(context):
    c = context
    request = LocalResearchRequest('llm', 'Example', source_keys=('E1',))
    original = request.fingerprint(c.profile)
    assert original == _digest({'profile': c.profile.fingerprint, 'request': asdict(request),
                               'response_schema': request.response_schema})
    approval = grant(c.profile, request)
    for changed in (replace(request, language='uk'), replace(request, source_keys=('E1', 'E2')),
                    LocalPlanRequest('llm', request.text), ProviderRequest('llm', request.text)):
        assert changed.fingerprint(c.profile) != original
        with pytest.raises(ProviderError, match='outside the approved job'):
            call(c, changed, approval=approval)
    schema = request.response_schema
    schema['required'].remove('reason')
    schema['properties']['claims']['items']['properties']['evidence']['items']['enum'].append('E99')
    assert request.fingerprint(c.profile) == original
    assert not c.state.calls and not c.ledger.report(approval.job_id)


@pytest.mark.parametrize('options,estimate', [
    ({'allow_loopback': False}, 0), ({'mode': 'HYBRID'}, 0),
    ({'budget_micros': 1}, 0), ({'max_calls': 2}, 0), ({}, 1), ({}, False),
])
def test_research_remains_exactly_one_zero_cost_local_call(context, options, estimate):
    c = context
    request = LocalResearchRequest('llm', 'Example', source_keys=('E1',))
    approval = grant(c.profile, request, **options)
    with pytest.raises(ProviderError, match='one JSON-object proposal'):
        call(c, request, approval=approval, estimate=estimate)
    assert not c.state.calls and not c.ledger.report(approval.job_id)


def test_research_cannot_use_an_approved_remote_provider(context):
    c = context
    remote = ProviderProfile('remote-test', 'Remote', 'openai-compatible',
        'https://example.invalid/v1', 'test-model', ('llm',))
    request = LocalResearchRequest('llm', 'Example', source_keys=('E1',))
    approval = grant(remote, request, mode='APPROVED_REMOTE')
    with pytest.raises(ProviderError, match='one JSON-object proposal'):
        call(c, request, profile=remote, approval=approval)
    assert not c.state.calls and not c.ledger.report(approval.job_id)


@pytest.mark.parametrize('options', [
    {'source_keys': ()}, {'source_keys': ['E1']}, {'source_keys': ('E2',)},
    {'source_keys': ('E1', 'E1')}, {'source_keys': ('E1', 2)},
    {'source_keys': tuple(f'E{i}' for i in range(1, 34))},
    {'language': 'sk'}, {'language': None}, {'response_format': 'json_object'},
])
def test_schema_has_bounded_immutable_app_supplied_inputs(options):
    with pytest.raises(ProviderError):
        LocalResearchRequest('llm', 'Example', **{'source_keys': ('E1',), **options})


def test_unsupported_schema_is_one_failure_without_unconstrained_retry(context):
    c = context
    c.state.unsupported = True
    request = LocalResearchRequest('llm', 'Example', source_keys=('E1',))
    with pytest.raises(ProviderError, match='Provider operation did not complete') as failure:
        call(c, request)
    assert 'does not support' not in str(failure.value)
    assert failure.value.__cause__ is None
    assert len(c.state.calls) == 1
    assert c.state.calls[0][2]['response_format']['type'] == 'json_schema'


def test_existing_research_parser_still_rejects_missing_reason_and_unknown_sources():
    selected = SimpleNamespace(sources=(SimpleNamespace(key='E1'),))
    missing = {'schema': 'carr-research-draft/1', 'status': 'answer',
               'claims': [{'text': 'A synthetic supported fact.', 'evidence': ['E1']}]}
    with pytest.raises(ValueError, match='exact research schema'):
        _parse(json.dumps(missing), selected)
    unknown = {**missing, 'reason': '',
               'claims': [{'text': 'A synthetic supported fact.', 'evidence': ['E99']}]}
    with pytest.raises(ValueError):
        _parse(json.dumps(unknown), selected)
