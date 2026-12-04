"""Constrained decoding is a local wire request, not execution authority."""
import json
from dataclasses import asdict, FrozenInstanceError, replace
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
    assert type(payload['temperature']) is int and payload['temperature'] == 0
    assert payload == {'model': c.profile.model,
        'messages': [{'role': 'user', 'content': request.text}], 'stream': False,
        'response_format': {'type': 'json_object'}, 'temperature': 0}
    assert json.loads(payload['messages'][0]['content'][len(SYSTEM):]) == {
        'instruction_lines': [[1, goal]]}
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
    assert c.state.calls[0][2] == {'model': c.profile.model,
        'messages': [{'role': 'user', 'content': generic.text}], 'stream': False}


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


@pytest.mark.parametrize('rate,stems,fmt', [(24000, True, 'wav'), (48000, False, 'flac'), (24000, False, 'mp3')])
def test_complete_scene_example_output_can_be_explicitly_selected(rate, stems, fmt):
    raw, = [line.split(': ', 1)[1] for line in SYSTEM.splitlines()
            if line.startswith('Complete structured JSON example: ')]
    doc = json.loads(raw)
    original = doc['steps'][0]['arguments']['text']
    assert original.splitlines()[0] == '[output format=wav sample_rate=24000 stems=true]'
    doc['steps'][0]['arguments']['text'] = original.replace(
        original.splitlines()[0], f'[output format={fmt} sample_rate={rate} stems={str(stems).lower()}]', 1)
    step, = parse_local_proposal(json.dumps(doc), Scope()).steps
    plan = parse_script(step.arguments['text'])
    assert (plan.output_format, plan.sample_rate, plan.export_stems) == (fmt, rate, stems)
    scene, = plan.scenes
    assert (scene.music.mood, scene.music.tempo, scene.music.gain, scene.music.seed) == ('calm', 90, .1, 7)
    a, pause, b = scene.events
    assert a.delivery.profile == 'question' and b.delivery.profile == 'statement'
    assert isinstance(pause, Pause) and pause.seconds == .25


@pytest.mark.parametrize('lang,first,second,mood,delivery,with_clip', [
    ('en', 'Is it ready?', 'It is ready.', 'calm', 'question', True),
    ('uk', 'Їжак і ґедзь.', 'Ready.', 'suspense', 'ironic', False),
])
def test_real_json_mode_omissions_are_visible_and_never_silently_repaired(lang, first, second, mood, delivery, with_clip):
    # Synthetic response shape observed in Actions run 46891354362.
    script = (f'[role Alice language={lang} pan=left]\n[role Bob language=en pan=right]\n'
              f'[music mood={mood} tempo=90 gain=0.1 seed=7]\n[delivery profile={delivery}]\n'
              f'Alice: {first}\n[pause 0.25]\n[delivery profile=statement]\nBob: {second}')
    if with_clip:
        script += '\n[clip "bed.wav" start=0 duration=0.2 gain_db=-18 track=ambience]'
    raw = json.dumps({'schema': 'carr-assistant-plan/1', 'summary': 'Editable scene',
                      'steps': [{'tool': 'audio.plan', 'arguments': {'text': script, 'input_kind': 'script'}}]})
    step, = parse_local_proposal(raw, Scope()).steps
    assert step.arguments['text'] == script
    plan = parse_script(step.arguments['text'])
    assert plan.sample_rate == 48000  # Requested 24000 was missing; not a qualified scene.
    assert plan.original_script == script
    if with_clip:
        active = {e.role for e in plan.scenes[0].events if isinstance(e, Line)}
        assert [r.voice for r in plan.roles if r.name in active] == ['sapi5:default'] * 2
        assert plan.scenes[0].clips[0].asset == 'bed.wav'


def test_editable_narration_does_not_require_voice_selection():
    assert 'Plain narration with no selected voice is complete' in SYSTEM
    assert 'a later Studio voice choice is not missing input' in SYSTEM
    assert 'leave voice_ids absent and do not ask for a voice ID' in SYSTEM


def test_unselected_voice_example_is_not_the_selected_voice_example():
    assert 'ONLY for roles with NO selected voice IDs' in SYSTEM
    assert 'if IDs are selected, use the complete JSON example below instead' in SYSTEM
    assert 'A role with a selected ID must not use the default voice' in SYSTEM


def test_actual_selected_clip_replay_preserves_omission_without_claiming_success():
    # Actions 46902728639: syntactically valid but explicit role IDs omitted.
    script = ('[output format=wav sample_rate=24000 stems=true]\n'
              '[role Alice language=en pan=left]\n[role Bob language=en pan=right]\n'
              '[music mood=calm tempo=90 gain=0.1 seed=7]\n[delivery profile=question]\n'
              'Alice: Is it ready?\n[pause 0.25]\n[delivery profile=statement]\n'
              'Bob: It is ready.\n[clip "bed.wav" start=0 duration=0.2 gain_db=-18 track=ambience]')
    raw = json.dumps({'schema':'carr-assistant-plan/1','summary':'Editable scene',
                      'steps':[{'tool':'audio.plan','arguments':{'text':script,'input_kind':'script'}}]})
    step, = parse_local_proposal(raw, Scope()).steps
    plan = parse_script(step.arguments['text'])
    active = {e.role for e in plan.scenes[0].events if isinstance(e, Line)}
    assert [r.voice for r in plan.roles if r.name in active] == ['sapi5:default'] * 2
    assert plan.sample_rate == 24000 and plan.original_script == script
    assert plan.scenes[0].clips[0].asset == 'bed.wav'


def test_actual_unnecessary_voice_question_remains_non_executable(context):
    # Actions 46902728639: model asked for a voice on an editable literal draft.
    c = context
    goal = 'Prepare editable narration: A  quiet evening — no rain.'
    c.state.content = json.dumps({'schema':'carr-assistant-plan/1',
        'summary':'Which local voice ID should I use?', 'steps':[]})
    grant = approval(c.profile, local_plan_request(goal))
    with pytest.raises(PlanNeedsInput, match='Which local voice ID'):
        propose_local_plan(c.service, c.gateway, c.profile, goal, Scope(),
            approval=grant, operation_id=uuid4().hex)
    assert c.service.jobs() == () and len(c.state.calls) == 1


class ZeroTemperature(int):
    """An integer subclass must not silently widen the fixed wire contract."""


@pytest.mark.parametrize('bad_temperature', [
    pytest.param(False, id='bool-false'),
    pytest.param(True, id='bool-true'),
    pytest.param(0.0, id='float-zero'),
    pytest.param(-0.0, id='float-negative-zero'),
    pytest.param(0.5, id='fraction'),
    pytest.param(-1, id='negative-integer'),
    pytest.param(1, id='positive-integer'),
    pytest.param(None, id='null'),
    pytest.param('0', id='text'),
    pytest.param(b'0', id='bytes'),
    pytest.param([], id='list'),
    pytest.param({}, id='mapping'),
    pytest.param(float('nan'), id='nan'),
    pytest.param(float('inf'), id='positive-infinity'),
    pytest.param(float('-inf'), id='negative-infinity'),
    pytest.param(ZeroTemperature(0), id='integer-subclass'),
])
def test_planning_temperature_is_fixed_without_type_coercion(bad_temperature):
    with pytest.raises(ProviderError, match='fixed integer-zero temperature'):
        replace(local_plan_request('List libraries'), temperature=bad_temperature)


def test_temperature_is_bound_and_an_old_format_only_approval_is_refused(context):
    c = context
    request = local_plan_request('List libraries')
    expected = {'capability': 'llm', 'text': request.text, 'voice': None,
                'duration_seconds': None, 'response_format': 'json_object',
                'temperature': 0}
    assert type(request.temperature) is int and request.temperature == 0
    assert asdict(request) == expected
    assert request.fingerprint(c.profile) == _digest({
        'profile': c.profile.fingerprint, 'request': expected})
    old_request = {key: value for key, value in expected.items() if key != 'temperature'}
    old_hash = _digest({'profile': c.profile.fingerprint, 'request': old_request})
    assert old_hash != request.fingerprint(c.profile)
    grant = JobApproval(uuid4().hex, c.profile.fingerprint, (old_hash,),
                        allow_loopback=True)
    with pytest.raises(ProviderError, match='outside the approved job'):
        c.gateway.perform(c.profile, request, approval=grant,
                          operation_id=uuid4().hex, estimated_micros=0)
    assert c.state.calls == [] and c.ledger.report(grant.job_id) == []


def test_temperature_mutation_cannot_reuse_an_approved_request(context):
    c = context
    request = local_plan_request('List libraries')
    grant = approval(c.profile, request)
    with pytest.raises(FrozenInstanceError):
        request.temperature = 1
    # Even a forced mutation of a frozen Python object changes the approval hash.
    object.__setattr__(request, 'temperature', 1)
    with pytest.raises(ProviderError, match='outside the approved job'):
        c.gateway.perform(c.profile, request, approval=grant,
                          operation_id=uuid4().hex, estimated_micros=0)
    assert c.state.calls == [] and c.ledger.report(grant.job_id) == []


def test_uncertain_fixed_sampling_request_has_one_post_and_no_replay(context):
    c = context
    request = local_plan_request('List libraries')
    grant = approval(c.profile, request)
    operation = uuid4().hex
    c.state.failure = True
    with pytest.raises(ProviderError):
        c.gateway.perform(c.profile, request, approval=grant,
                          operation_id=operation, estimated_micros=0)
    row, = c.ledger.report(grant.job_id)
    assert row['state'] == 'uncertain' and row['request_hash'] == request.fingerprint(c.profile)
    assert row['estimate_micros'] == 0 and row['output_sha256'] is None
    assert len(c.state.calls) == 1
    wire = c.state.calls[0][2]
    assert type(wire['temperature']) is int and wire['temperature'] == 0
    assert wire['response_format'] == {'type': 'json_object'}
    with pytest.raises(ProviderError, match='already recorded'):
        c.gateway.perform(c.profile, request, approval=grant,
                          operation_id=operation, estimated_micros=0)
    assert len(c.state.calls) == 1 and c.service.jobs() == ()
