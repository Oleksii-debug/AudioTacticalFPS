"""Constrained decoding is a local wire request, not execution authority."""
import json
from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant import AssistantService, Scope
from carr_library.assistant.llm import (
    SYSTEM, PlanNeedsInput, local_plan_request, parse_local_proposal, propose_local_plan,
)
from carr_library.audio.models import Line, Pause
from carr_library.audio.production import parse_script
from carr_library.providers import (
    BudgetLedger, JobApproval, LocalPlanRequest, ProviderError,
    ProviderGateway, ProviderProfile, ProviderRequest, _digest,
)


@pytest.fixture
def context(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    service = AssistantService(app)
    profile = ProviderProfile('local-test', 'Local test', 'openai-compatible',
        'http://127.0.0.1:8080/v1', 'test-model', ('llm',), local=True)
    state = SimpleNamespace(calls=[], failure=False,
        content='{"schema":"carr-assistant-plan/1","summary":"Review","steps":[{"tool":"library.list","arguments":{}}]}')
    class Transport:
        def post(self, selected, route, body, headers, **options):
            state.calls.append((selected, route, json.loads(body), headers))
            if state.failure:
                raise ProviderError('Server rejected JSON response format')
            return json.dumps({'choices':[{'message':{'content':state.content},
                                            'finish_reason':'stop'}]}).encode()
    ledger = BudgetLedger(app.root / 'api-operations.sqlite')
    gateway = ProviderGateway(ledger, transport=Transport())
    return SimpleNamespace(app=app, service=service, profile=profile, state=state,
                           gateway=gateway, ledger=ledger)


def approval(profile, request, **options):
    return JobApproval(uuid4().hex, profile.fingerprint,
        (request.fingerprint(profile),), **{'allow_loopback':True, **options})


def test_local_plan_requests_json_and_remains_unapproved(context):
    c = context
    goal = 'List my libraries'
    request = local_plan_request(goal)
    assert type(request) is LocalPlanRequest
    grant = approval(c.profile, request)
    scope = Scope()
    plan = propose_local_plan(c.service, c.gateway, c.profile, goal, scope,
        approval=grant, operation_id=uuid4().hex)
    assert plan.scope is scope
    assert plan.steps[0].tool == 'library.list'
    _, route, payload, headers = c.state.calls[0]
    assert route == '/chat/completions' and not headers
    assert payload['response_format'] == {'type':'json_object'}
    assert payload['stream'] is False
    assert json.loads(payload['messages'][0]['content'][len(SYSTEM):]) == {'instruction':goal}
    assert len(c.state.calls) == 1 and c.service.jobs() == ()


def test_generic_request_hash_and_payload_unchanged(context):
    c = context
    generic = ProviderRequest('llm', 'List my libraries')
    expected = _digest({'profile':c.profile.fingerprint, 'request':{
        'capability':'llm', 'text':'List my libraries', 'voice':None, 'duration_seconds':None}})
    assert generic.fingerprint(c.profile) == expected
    grant = approval(c.profile, generic)
    c.gateway.perform(c.profile, generic, approval=grant,
                      operation_id=uuid4().hex, estimated_micros=0)
    assert 'response_format' not in c.state.calls[0][2]


def test_generic_approval_cannot_authorize_constrained_request(context):
    c = context
    constrained = local_plan_request('List my libraries')
    generic = ProviderRequest('llm', constrained.text)
    assert constrained.fingerprint(c.profile) != generic.fingerprint(c.profile)
    grant = approval(c.profile, generic)
    with pytest.raises(ProviderError, match='outside the approved job'):
        c.gateway.perform(c.profile, constrained, approval=grant,
                          operation_id=uuid4().hex, estimated_micros=0)
    assert not c.state.calls and not c.ledger.report(grant.job_id)


@pytest.mark.parametrize('options,estimate', [
    ({'allow_loopback':False},0), ({'mode':'HYBRID'},0),
    ({'budget_micros':1},0), ({'max_calls':2},0), ({},1), ({},False),
])
def test_constrained_request_requires_exact_zero_cost_single_local_call(context, options, estimate):
    c = context
    request = local_plan_request('List my libraries')
    grant = approval(c.profile, request, **options)
    with pytest.raises(ProviderError, match='one JSON-object proposal'):
        c.gateway.perform(c.profile, request, approval=grant,
                          operation_id=uuid4().hex, estimated_micros=estimate)
    assert not c.state.calls and not c.ledger.report(grant.job_id)


def test_constrained_request_cannot_be_sent_remote_even_with_remote_approval(context):
    c = context
    remote = ProviderProfile('remote-test','Remote test','openai-compatible',
        'https://example.invalid/v1','test-model',('llm',))
    request = local_plan_request('List my libraries')
    grant = approval(remote, request, mode='APPROVED_REMOTE')
    with pytest.raises(ProviderError, match='one JSON-object proposal'):
        c.gateway.perform(remote, request, approval=grant,
                          operation_id=uuid4().hex, estimated_micros=0)
    assert not c.state.calls and not c.ledger.report(grant.job_id)


@pytest.mark.parametrize('bad_format', ['text','json_schema',None])
def test_format_cannot_be_replaced(bad_format):
    with pytest.raises(ProviderError, match='JSON-object'):
        replace(local_plan_request('List libraries'), response_format=bad_format)


def test_unsupported_format_never_retries_unconstrained(context):
    c = context
    goal = 'List my libraries'
    grant = approval(c.profile, local_plan_request(goal))
    c.state.failure = True
    with pytest.raises(ProviderError):
        propose_local_plan(c.service, c.gateway, c.profile, goal, Scope(),
            approval=grant, operation_id=uuid4().hex)
    assert len(c.state.calls) == 1
    assert c.state.calls[0][2]['response_format'] == {'type':'json_object'}
    assert c.service.jobs() == ()


def test_exact_malformed_real_model_response_is_not_repaired(context):
    c = context
    # Public synthetic fixture from Actions run 46881602153, missing step brace.
    c.state.content = r'{"schema":"carr-assistant-plan/1","summary":"Editable narration","steps":[{"tool":"audio.plan","arguments":{"text":"[output format=wav sample_rate=24000 stems=true]\n[role Alice language=en pan=left]\n[role Bob language=en pan=right]\n[music mood=calm tempo=90 gain=0.1 seed=7]\n[delivery profile=question]\nAlice: Is it ready?\n[pause 0.25]\n[language en]\nBob: It is ready.\n[clip \"bed.wav\" start=0 duration=0.2 gain_db=-18 track=ambience]","input_kind":"script"}]}'
    goal = 'Prepare the selected scene'
    grant = approval(c.profile, local_plan_request(goal))
    with pytest.raises(ValueError, match='valid bounded JSON'):
        propose_local_plan(c.service, c.gateway, c.profile, goal, Scope(),
            approval=grant, operation_id=uuid4().hex)
    assert len(c.state.calls) == 1 and c.service.jobs() == ()


def test_complete_structured_example_has_exact_voice_ids_clip_and_closed_json():
    raw, = [line.split(': ',1)[1] for line in SYSTEM.splitlines()
            if line.startswith('Complete structured JSON example: ')]
    scope = Scope()
    proposal = parse_local_proposal(raw, scope)
    assert proposal.scope is scope and len(proposal.steps) == 1
    step, = proposal.steps
    assert step.tool == 'audio.plan' and step.arguments['input_kind'] == 'script'
    plan = parse_script(step.arguments['text'])
    scene, = plan.scenes
    active = {event.role for event in scene.events if isinstance(event, Line)}
    assert [(r.name,r.voice,r.pan) for r in plan.roles if r.name in active] == [
        ('Guide','demo:voice-a',-1),('Guest','demo:voice-b',1)]
    a,pause,b = scene.events
    assert isinstance(pause,Pause) and pause.seconds == .25
    assert a.text == 'Example question?' and b.text == 'Example answer.'
    clip, = scene.clips
    assert (clip.asset,clip.start,clip.duration,clip.gain_db,clip.track) == ('example.wav',0,.2,-18,'ambience')
    assert plan.original_script == step.arguments['text']


def test_clarification_example_asks_for_specific_input_without_authority():
    raw, = [line.split(': ',1)[1] for line in SYSTEM.splitlines()
            if line.startswith('For example: {"schema":')]
    assert json.loads(raw)['steps'] == []
    with pytest.raises(PlanNeedsInput, match='Which local voice ID'):
        parse_local_proposal(raw, Scope())
