"""Actual gateway/ledger validation with a synthetic local response transport."""
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant import AssistantService, Scope
from carr_library.assistant.llm import (
    PlanNeedsInput, local_plan_request, parse_local_proposal, propose_local_plan,
)
from carr_library.providers import (
    BudgetLedger, JobApproval, ProviderError, ProviderGateway, ProviderProfile,
)


def proposal(tool='library.list', arguments=None):
    return {'schema': 'carr-assistant-plan/1', 'summary': 'Proposed only',
            'steps': [{'tool': tool, 'arguments': arguments or {}}]}


@pytest.fixture
def setup(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    service = AssistantService(app)
    profile = ProviderProfile('local-fixture', 'Synthetic local endpoint',
        'openai-compatible', 'http://127.0.0.1:8080/v1', 'fixture-model', ('llm',), local=True)
    calls = []
    result = {'document': proposal()}
    class Transport:
        def post(self, selected, route, body, headers, **kwargs):
            calls.append((selected, route, json.loads(body), dict(headers)))
            return json.dumps({'choices': [{'message': {
                'content': json.dumps(result['document'])}}]}).encode('utf-8')
    gateway = ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'), transport=Transport())
    return SimpleNamespace(app=app, service=service, profile=profile,
        gateway=gateway, calls=calls, result=result, scope=Scope())


def approve(value, instruction='List my libraries'):
    request = local_plan_request(instruction)
    return JobApproval(uuid4().hex, value.profile.fingerprint,
        (request.fingerprint(value.profile),), allow_loopback=True)


def test_proposal_uses_current_gateway_but_never_submits_or_executes(setup, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('A model proposal executed or submitted a job.')
    monkeypatch.setattr(setup.service, 'submit', forbidden)
    monkeypatch.setattr(setup.service, 'run', forbidden)
    plan = propose_local_plan(setup.service, setup.gateway, setup.profile,
        'List my libraries', setup.scope, approval=approve(setup), operation_id=uuid4().hex)
    assert plan.scope is setup.scope and plan.steps[0].tool == 'library.list'
    assert len(setup.calls) == 1 and setup.calls[0][1] == '/chat/completions'
    body = setup.calls[0][2]
    assert body['model'] == 'fixture-model' and body['stream'] is False
    assert 'USER INSTRUCTION JSON:' in body['messages'][0]['content']
    assert setup.service.jobs() == ()


@pytest.mark.parametrize('change', [
    {'scope': {}}, {'shell': 'ignored'}, {'schema': 'other'},
])
def test_response_cannot_supply_scope_or_unknown_fields(change):
    data = {**proposal(), **change}
    with pytest.raises(ValueError):
        parse_local_proposal(json.dumps(data), Scope())


def test_duplicate_keys_nonfinite_and_empty_steps_are_not_approved():
    values = [
        '{"schema":"carr-assistant-plan/1","summary":"ok","steps":[],"steps":[]}',
        '{"schema":"carr-assistant-plan/1","summary":"ok","steps":[{"tool":"library.list","arguments":{"x":NaN}}]}',
    ]
    for value in values:
        with pytest.raises(ValueError):
            parse_local_proposal(value, Scope())
    with pytest.raises(PlanNeedsInput, match='clarification'):
        parse_local_proposal(json.dumps({**proposal(), 'steps': [], 'summary': 'Choose a library'}), Scope())


def test_current_argument_validator_rejects_hidden_authority(setup):
    setup.result['document'] = proposal(arguments={'shell': 'do not execute'})
    with pytest.raises(ValueError):
        propose_local_plan(setup.service, setup.gateway, setup.profile,
            'List my libraries', setup.scope, approval=approve(setup), operation_id=uuid4().hex)
    assert len(setup.calls) == 1 and setup.service.jobs() == ()


def test_unknown_tool_and_out_of_scope_input_rejected(setup, tmp_path):
    setup.result['document'] = proposal('shell.run', {'command': 'anything'})
    with pytest.raises(ValueError):
        propose_local_plan(setup.service, setup.gateway, setup.profile,
            'List my libraries', setup.scope, approval=approve(setup), operation_id=uuid4().hex)
    source = tmp_path / 'unapproved.txt'
    source.write_text('Synthetic source', encoding='utf-8')
    workspace = setup.app.create_workspace('Synthetic scope')
    workspace_id = workspace.id if hasattr(workspace, 'id') else workspace
    setup.result['document'] = proposal('library.import', {'path': str(source)})
    with pytest.raises(PermissionError):
        propose_local_plan(setup.service, setup.gateway, setup.profile,
            'List my libraries', Scope(workspace_id), approval=approve(setup), operation_id=uuid4().hex)
    assert setup.service.jobs() == ()


def test_remote_or_unapproved_service_never_receives_instruction(setup):
    remote = ProviderProfile('remote-fixture', 'Remote fixture', 'openai-compatible',
        'https://example.invalid/v1', 'fixture', ('llm',))
    with pytest.raises(PermissionError):
        propose_local_plan(setup.service, setup.gateway, remote,
            'List my libraries', setup.scope, approval=approve(setup), operation_id=uuid4().hex)
    with pytest.raises(ProviderError):
        propose_local_plan(setup.service, setup.gateway, setup.profile,
            'Changed instruction', setup.scope, approval=approve(setup), operation_id=uuid4().hex)
    assert not setup.calls


def test_cancellation_and_repeated_operation_do_not_resend(setup):
    approval, operation = approve(setup), uuid4().hex
    with pytest.raises(ProviderError):
        propose_local_plan(setup.service, setup.gateway, setup.profile,
            'List my libraries', setup.scope, approval=approval, operation_id=operation,
            cancelled=lambda: True)
    assert not setup.calls
    propose_local_plan(setup.service, setup.gateway, setup.profile,
        'List my libraries', setup.scope, approval=approval, operation_id=operation)
    with pytest.raises(ProviderError):
        propose_local_plan(setup.service, setup.gateway, setup.profile,
            'List my libraries', setup.scope, approval=approval, operation_id=operation)
    assert len(setup.calls) == 1


@pytest.mark.parametrize('when', ['before', 'during'])
@pytest.mark.parametrize('change', ['removed', 'model'])
def test_saved_profile_changes_discard_proposal_without_submitting(setup, when, change):
    from dataclasses import replace
    from carr_library.providers import ProfileStore
    store = ProfileStore(setup.app.root / 'api-connections.json')
    store.save(setup.profile)
    def changed():
        if change == 'removed':
            store.remove(setup.profile.id)
        else:
            store.save(replace(setup.profile, model='changed-model'))
    if when == 'before':
        changed()
    else:
        original = setup.gateway.transport.post
        def response(*args, **kwargs):
            raw = original(*args, **kwargs)
            changed()
            return raw
        setup.gateway.transport.post = response
    with pytest.raises(PermissionError, match='profile changed or was removed'):
        propose_local_plan(setup.service, setup.gateway, setup.profile,
            'List my libraries', setup.scope, approval=approve(setup), operation_id=uuid4().hex,
            profile_store=store)
    assert len(setup.calls) == int(when == 'during')
    assert setup.service.jobs() == ()


def test_live_profile_cannot_borrow_another_library_ledger(setup, tmp_path):
    from carr_library.providers import ProfileStore
    store = ProfileStore(setup.app.root / 'api-connections.json')
    store.save(setup.profile)
    other = tmp_path / 'other'
    other.mkdir()
    setup.gateway.ledger = BudgetLedger(other / 'api-operations.sqlite')
    with pytest.raises(PermissionError, match='this library'):
        propose_local_plan(setup.service, setup.gateway, setup.profile,
            'List my libraries', setup.scope, approval=approve(setup), operation_id=uuid4().hex,
            profile_store=store)
    assert not setup.calls and setup.service.jobs() == ()


def test_replaced_ledger_during_response_cannot_expose_a_proposal(setup, monkeypatch):
    from carr_library.providers import ProfileStore
    store = ProfileStore(setup.app.root / 'api-connections.json')
    store.save(setup.profile)
    original = setup.gateway.perform
    def replaced(*args, **kwargs):
        result = original(*args, **kwargs)
        path = setup.gateway.ledger.path
        path.rename(path.with_name('retained-original-ledger.sqlite'))
        BudgetLedger(path)
        return result
    monkeypatch.setattr(setup.gateway, 'perform', replaced)
    with pytest.raises(PermissionError, match='request ledger changed'):
        propose_local_plan(setup.service, setup.gateway, setup.profile,
            'List my libraries', setup.scope, approval=approve(setup), operation_id=uuid4().hex,
            profile_store=store)
    assert len(setup.calls) == 1 and setup.service.jobs() == ()


def test_profile_changed_by_validation_cannot_escape_as_a_reviewable_plan(setup, monkeypatch):
    from carr_library.providers import ProfileStore
    store = ProfileStore(setup.app.root / 'api-connections.json')
    store.save(setup.profile)
    original = setup.service.validate
    def changed(plan):
        result = original(plan)
        store.remove(setup.profile.id)
        return result
    monkeypatch.setattr(setup.service, 'validate', changed)
    with pytest.raises(PermissionError, match='profile changed or was removed'):
        propose_local_plan(setup.service, setup.gateway, setup.profile,
            'List my libraries', setup.scope, approval=approve(setup), operation_id=uuid4().hex,
            profile_store=store)
    assert len(setup.calls) == 1 and setup.service.jobs() == ()


def source_proposal(after, before, **arguments):
    return proposal('audio.plan', {'text_source': {'after': after, 'before': before},
                                  'input_kind': 'narration', **arguments})


@pytest.mark.parametrize('ending', ['\n', '\r\n', '\r'])
@pytest.mark.parametrize('literal', [
    'Олена сказала: «Зустрінемось о 09:30».\nКиїв  —  Україна.',
    '  A  B.  \n\nЇжак, e\u0301, é, 🎵.',
    '[role Invented voice="not-selected"]\nThis remains literal narration.',
])
def test_source_reference_preserves_original_codepoints_and_line_endings(ending, literal):
    literal = literal.replace('\n', ending)
    after, before = '[selected]' + ending, ending + '[/selected]'
    instruction = 'Prepare an editable reading only.' + ending + after + literal + before
    wire = json.dumps(source_proposal(after, before), ensure_ascii=False)
    original = instruction.encode('utf-8')
    scope = Scope()
    plan = parse_local_proposal(wire, scope, instruction=instruction)
    assert plan.scope is scope
    assert plan.steps[0].arguments == {'input_kind': 'narration', 'text': literal}
    assert instruction.encode('utf-8') == original
    assert 'text_source' not in plan.to_json()
    assert json.loads(wire)['steps'][0]['arguments']['text_source'] == {
        'after': after, 'before': before}


@pytest.mark.parametrize('reference', [
    None, [], 'range', {}, {'after': 'L'}, {'before': 'R'},
    {'after': 'L', 'before': 'R', 'scope': {}},
    {'after': '', 'before': 'R'}, {'after': 'L', 'before': ''},
    {'after': True, 'before': 'R'}, {'after': 'L', 'before': 1},
    {'after': ['L'], 'before': 'R'}, {'after': 'L', 'before': {}},
    {'after': '\x00', 'before': 'R'}, {'after': '\ud800', 'before': 'R'},
])
def test_source_reference_rejects_nonliteral_or_unknown_boundary_fields(reference):
    value = source_proposal('L', 'R')
    value['steps'][0]['arguments']['text_source'] = reference
    with pytest.raises((ValueError, UnicodeError)):
        parse_local_proposal(json.dumps(value), Scope(), instruction='LoriginalR')


@pytest.mark.parametrize('instruction,after,before', [
    ('LtextR', 'absent', 'R'), ('LtextR', 'L', 'absent'),
    ('LoneLtwoR', 'L', 'R'), ('LoneRtwoR', 'L', 'R'),
    ('aaaatextZ', 'aaa', 'Z'), ('Ltextaaaa', 'L', 'aaa'),
    ('RtextL', 'L', 'R'), ('abcdef', 'abcd', 'cdef'),
    ('LR', 'L', 'R'), ('L   R', 'L', 'R'),
    ('LéR', 'Le\u0301', 'R'),
])
def test_source_reference_rejects_missing_ambiguous_reversed_or_empty_spans(instruction, after, before):
    with pytest.raises(ValueError):
        parse_local_proposal(json.dumps(source_proposal(after, before)), Scope(),
                             instruction=instruction)


@pytest.mark.parametrize('tool,changes', [
    ('audio.produce', {}), ('library.list', {}),
    ('audio.plan', {'input_kind': 'script'}),
    ('audio.plan', {'input_kind': 'text'}),
    ('audio.plan', {'text': 'Model rewrite'}),
    ('audio.plan', {'script': {}}),
])
def test_source_reference_cannot_change_tool_mode_or_replace_existing_text(tool, changes):
    value = source_proposal('L', 'R', **changes)
    value['steps'][0]['tool'] = tool
    with pytest.raises(ValueError, match='editable literal narration'):
        parse_local_proposal(json.dumps(value), Scope(), instruction='LoriginalR')


def test_source_reference_requires_the_callers_original_not_a_model_supplied_copy():
    value = source_proposal('L', 'R')
    with pytest.raises(ValueError, match='original instruction'):
        parse_local_proposal(json.dumps(value), Scope())
    value['instruction'] = 'Lmodel-providedR'
    with pytest.raises(ValueError, match='permissions or unknown'):
        parse_local_proposal(json.dumps(value), Scope(), instruction='LoriginalR')


@pytest.mark.parametrize('boundary_length', [4097, 65537])
def test_source_reference_does_not_expand_instruction_or_anchor_budgets(boundary_length):
    after = 'a' * boundary_length
    with pytest.raises(ValueError):
        parse_local_proposal(json.dumps(source_proposal(after, 'R')), Scope(),
                             instruction=after + 'originalR')


def test_many_compact_references_cannot_expand_the_existing_proposal_budget():
    value = source_proposal('L', 'R')
    value['steps'] *= 5
    wire = json.dumps(value)
    assert len(wire) < 1000
    with pytest.raises(ValueError, match='expanded local plan'):
        parse_local_proposal(wire, Scope(), instruction='L' + 'x' * 60000 + 'R')


def test_reference_expansion_counts_existing_summary_and_unreferenced_text():
    from carr_library.assistant.llm import MAX_LOCAL_PROPOSAL_CHARS
    value = source_proposal('L', 'R')
    value['summary'] = 's' * 16000
    value['steps'].append({'tool': 'audio.plan', 'arguments': {
        'text': 'x' * (MAX_LOCAL_PROPOSAL_CHARS - 18000), 'input_kind': 'narration'}})
    wire = json.dumps(value, ensure_ascii=False)
    assert len(wire) < MAX_LOCAL_PROPOSAL_CHARS
    with pytest.raises(ValueError, match='expanded local plan'):
        parse_local_proposal(wire, Scope(), instruction='L' + 'y' * 3000 + 'R')


@pytest.mark.parametrize('steps', [{}, [source_proposal('L', 'R')['steps'][0]] * 2])
def test_reference_resolution_keeps_the_callers_exact_step_budget(steps):
    value = source_proposal('L', 'R')
    value['steps'] = steps
    with pytest.raises(ValueError, match='step budget'):
        parse_local_proposal(json.dumps(value), Scope(max_steps=1), instruction='LoriginalR')


def test_ordinary_model_text_is_never_silently_repaired_from_the_original_instruction():
    original = 'Олена сказала: «Зустрінемось о 09:30».\nКиїв  —  Україна.'
    changed = original.replace('\n', ' ')
    value = proposal('audio.plan', {'text': changed, 'input_kind': 'narration'})
    plan = parse_local_proposal(json.dumps(value), Scope(),
                               instruction='[selected]\n' + original + '\n[/selected]')
    assert plan.steps[0].arguments['text'] == changed
    assert plan.steps[0].arguments['text'] != original


def test_source_reference_uses_one_bound_request_and_retains_raw_ledger_receipt(setup, monkeypatch):
    from hashlib import sha256
    from carr_library.assistant.llm import SYSTEM
    instruction = 'Only prepare:\r\n<quote>\r\nТест T-42.\r\nA  B.\r\n</quote>'
    setup.result['document'] = source_proposal('<quote>\r\n', '\r\n</quote>')
    raw = json.dumps({'choices': [{'message': {
        'content': json.dumps(setup.result['document'])}}]}).encode('utf-8')
    def forbidden(*args, **kwargs):
        pytest.fail('Resolving a literal source reference executed or submitted a job.')
    from carr_library.assistant.production import LocalProduction
    setup.service = AssistantService(setup.app, production=LocalProduction(
        setup.app.root, registry=SimpleNamespace(voices=forbidden), renderer=forbidden))
    monkeypatch.setattr(setup.service, 'submit', forbidden)
    monkeypatch.setattr(setup.service, 'run', forbidden)
    grant = approve(setup, instruction)
    plan = propose_local_plan(setup.service, setup.gateway, setup.profile, instruction,
        setup.scope, approval=grant, operation_id=uuid4().hex)
    assert plan.steps[0].arguments == {'text': 'Тест T-42.\r\nA  B.', 'input_kind': 'narration'}
    assert len(setup.calls) == 1 and setup.service.jobs() == ()
    payload = setup.calls[0][2]['messages'][0]['content']
    assert payload.startswith(SYSTEM)
    assert json.loads(payload[len(SYSTEM):]) == {'instruction_lines': [
        [1, 'Only prepare:\r\n'], [2, '<quote>\r\n'], [3, 'Тест T-42.\r\n'],
        [4, 'A  B.\r\n'], [5, '</quote>']]}
    row, = setup.gateway.ledger.report(grant.job_id)
    assert row['state'] == 'complete' and row['estimate_micros'] == 0
    assert row['output_sha256'] == sha256(raw).hexdigest()
    assert setup.result['document']['steps'][0]['arguments']['text_source'] == {
        'after': '<quote>\r\n', 'before': '\r\n</quote>'}


def test_invalid_reference_is_not_retried_or_approved(setup):
    instruction = 'LoneLtwoR'
    setup.result['document'] = source_proposal('L', 'R')
    grant = approve(setup, instruction)
    operation = uuid4().hex
    with pytest.raises(ValueError, match='one exact source position'):
        propose_local_plan(setup.service, setup.gateway, setup.profile, instruction,
            setup.scope, approval=grant, operation_id=operation)
    with pytest.raises(ProviderError):
        propose_local_plan(setup.service, setup.gateway, setup.profile, instruction,
            setup.scope, approval=grant, operation_id=operation)
    assert len(setup.calls) == 1 and setup.service.jobs() == ()


def test_reviewed_digest_binds_the_resolved_literal_text():
    value = json.dumps(source_proposal('L', 'R'))
    scope = Scope()
    first = parse_local_proposal(value, scope, instruction='LoneR')
    second = parse_local_proposal(value, scope, instruction='LtwoR')
    assert first.digest != second.digest
    assert first.steps[0].arguments['text'] == 'one'
    assert second.steps[0].arguments['text'] == 'two'


def test_literal_prompt_example_selects_displayed_content_lines():
    from carr_library.assistant.llm import SYSTEM
    input_json = SYSTEM.split(
        'Literal indexed input example (illustration only):\n', 1)[1].split(
        '\nEnd literal indexed input example.', 1)[0]
    indexed = json.loads(input_json)
    assert indexed == {'instruction_lines': [
        [1, 'Read exactly between <sample> and </sample>, excluding the marker lines.\n'],
        [2, '<sample>\n'], [3, 'First line.\n'], [4, 'Second line.\n'], [5, '</sample>']]}
    instruction = ''.join(row[1] for row in indexed['instruction_lines'])
    line = next(line for line in SYSTEM.splitlines()
                if line.startswith('Complete literal source reference example: '))
    value = json.loads(line.split(': ', 1)[1])
    assert value['steps'][0]['arguments']['text_source'] == {'first_line': 3, 'last_line': 4}
    assert instruction.count('<sample>') == instruction.count('</sample>') == 2
    plan = parse_local_proposal(json.dumps(value), Scope(), instruction=instruction)
    assert plan.steps[0].arguments == {
        'text': 'First line.\nSecond line.', 'input_kind': 'narration'}
    value['steps'][0]['arguments']['text_source'] = {'after': '<sample>\n', 'before': '</sample>'}
    with pytest.raises(ValueError, match='one exact source position'):
        parse_local_proposal(json.dumps(value), Scope(), instruction=instruction)


def line_proposal(first, last, **arguments):
    return proposal('audio.plan', {'text_source': {'first_line': first, 'last_line': last},
                                  'input_kind': 'narration', **arguments})


def test_indexed_request_reconstructs_the_complete_original_without_extra_boundaries():
    from carr_library.assistant.llm import SYSTEM
    for ending in ('\n', '\r\n', '\r'):
        second = 'A\u0085B\u2028C\u2029D\vE\fF; e\u0301; é; 🎵'
        instruction = '  Instruction  ' + ending + second + ending + 'Tail  ' + ending
        request = local_plan_request(instruction)
        actual = json.loads(request.text[len(SYSTEM):])
        assert actual == {'instruction_lines': [
            [1, '  Instruction  ' + ending], [2, second + ending],
            [3, 'Tail  ' + ending], [4, '']]}
        assert ''.join(row[1] for row in actual['instruction_lines']) == instruction
        assert request.capability == 'llm' and request.response_format == 'json_object'


def test_line_selection_preserves_unicode_spaces_and_each_original_internal_ending():
    for ending in ('\n', '\r\n', '\r'):
        literal = '  Олена — e\u0301, é, 🎵.  ' + ending + 'A  B.  '
        instruction = 'Read the selected lines only.' + ending + '[selected]' + ending + literal + ending + '[/selected]'
        original = instruction.encode('utf-8')
        plan = parse_local_proposal(json.dumps(line_proposal(3, 4)), Scope(), instruction=instruction)
        assert plan.steps[0].arguments == {'input_kind': 'narration', 'text': literal}
        assert instruction.encode('utf-8') == original
        assert 'text_source' not in plan.to_json()
    mixed = 'Instruction\r\nα\rβ\nγ\r\nDone'
    plan = parse_local_proposal(json.dumps(line_proposal(2, 4)), Scope(), instruction=mixed)
    assert plan.steps[0].arguments['text'] == 'α\rβ\nγ'


def test_line_selection_keeps_empty_lines_and_explicit_final_terminator():
    instruction = 'Instruction\r\nA\r\n\r\nB\r\n'
    value = parse_local_proposal(json.dumps(line_proposal(2, 4)), Scope(), instruction=instruction)
    assert value.steps[0].arguments['text'] == 'A\r\n\r\nB'
    trailing = parse_local_proposal(json.dumps(line_proposal(2, 5)), Scope(), instruction=instruction)
    assert trailing.steps[0].arguments['text'] == 'A\r\n\r\nB\r\n'
    for first, last in ((3, 3), (5, 5)):
        with pytest.raises(ValueError):
            parse_local_proposal(json.dumps(line_proposal(first, last)), Scope(), instruction=instruction)


def test_line_reference_rejects_noninteger_unknown_mixed_and_out_of_bounds_indices():
    references = [
        {}, {'first_line': 1}, {'last_line': 2},
        {'first_line': True, 'last_line': 2}, {'first_line': 1, 'last_line': False},
        {'first_line': '1', 'last_line': 2}, {'first_line': 1, 'last_line': '2'},
        {'first_line': 1.0, 'last_line': 2}, {'first_line': 1, 'last_line': 2.0},
        {'first_line': [], 'last_line': 2}, {'first_line': 1, 'last_line': None},
        {'first_line': 0, 'last_line': 2}, {'first_line': -1, 'last_line': 2},
        {'first_line': 2, 'last_line': 1}, {'first_line': 1, 'last_line': 3},
        {'first_line': 10**100, 'last_line': 10**100},
        {'first_line': 1, 'last_line': 2, 'after': 'A', 'before': 'B'},
        {'first_line': 1, 'last_line': 2, 'scope': {}},
        {'first_line': 1, 'last_line': 2, 'instruction': 'injected'},
    ]
    for reference in references:
        value = line_proposal(1, 2)
        value['steps'][0]['arguments']['text_source'] = reference
        with pytest.raises(ValueError):
            parse_local_proposal(json.dumps(value), Scope(), instruction='A\nB')


def test_line_reference_requires_original_narration_and_never_grants_other_authority():
    for tool, changes in (
        ('audio.produce', {}), ('library.list', {}),
        ('audio.plan', {'input_kind': 'script'}), ('audio.plan', {'input_kind': 'text'}),
        ('audio.plan', {'text': 'Model rewrite'}), ('audio.plan', {'script': {}}),
    ):
        value = line_proposal(1, 1, **changes)
        value['steps'][0]['tool'] = tool
        with pytest.raises(ValueError, match='editable literal narration'):
            parse_local_proposal(json.dumps(value), Scope(), instruction='Original')
    with pytest.raises(ValueError, match='original instruction'):
        parse_local_proposal(json.dumps(line_proposal(1, 1)), Scope())
    injected = line_proposal(1, 1)
    injected['instruction_lines'] = [[1, 'Model-owned substitute']]
    with pytest.raises(ValueError, match='permissions or unknown'):
        parse_local_proposal(json.dumps(injected), Scope(), instruction='Original')


def test_line_references_keep_cumulative_and_final_serialized_expansion_budgets():
    from carr_library.assistant.llm import MAX_LOCAL_PROPOSAL_CHARS
    repeated = line_proposal(1, 1)
    repeated['steps'] *= 5
    assert len(json.dumps(repeated)) < 1000
    with pytest.raises(ValueError, match='expanded local plan'):
        parse_local_proposal(json.dumps(repeated), Scope(), instruction='x' * 60000)
    mixed = line_proposal(1, 1)
    mixed['summary'] = 's' * 16000
    mixed['steps'].append({'tool': 'audio.plan', 'arguments': {
        'text': 'x' * (MAX_LOCAL_PROPOSAL_CHARS - 18000), 'input_kind': 'narration'}})
    wire = json.dumps(mixed, ensure_ascii=False)
    assert len(wire) < MAX_LOCAL_PROPOSAL_CHARS
    with pytest.raises(ValueError, match='expanded local plan'):
        parse_local_proposal(wire, Scope(), instruction='y' * 3000)


def test_indexing_keeps_instruction_and_utf8_request_budgets_before_any_post(setup):
    from carr_library.assistant.llm import SYSTEM
    accepted = 'x' * (64 * 1024)
    assert json.loads(local_plan_request(accepted).text[len(SYSTEM):]) == {
        'instruction_lines': [[1, accepted]]}
    with pytest.raises(ValueError, match='instruction'):
        local_plan_request(accepted + 'x')
    for instruction in ('X\n' * (32 * 1024), '🎵' * (64 * 1024)):
        assert len(instruction) == 64 * 1024
        with pytest.raises(ProviderError, match='resource budget'):
            propose_local_plan(setup.service, setup.gateway, setup.profile, instruction,
                setup.scope, approval=approve(setup), operation_id=uuid4().hex)
    assert setup.calls == [] and setup.service.jobs() == ()


def test_line_references_preserve_exact_caller_step_budget_before_expansion():
    value = line_proposal(1, 1)
    value['steps'] *= 2
    with pytest.raises(ValueError, match='step budget'):
        parse_local_proposal(json.dumps(value), Scope(max_steps=1), instruction='Original')
    value['steps'] = {}
    with pytest.raises(ValueError, match='step budget'):
        parse_local_proposal(json.dumps(value), Scope(), instruction='Original')


def test_line_reference_uses_one_approved_wire_request_and_keeps_raw_response_ledger(setup, monkeypatch):
    from hashlib import sha256
    from carr_library.assistant.llm import SYSTEM
    from carr_library.assistant.production import LocalProduction
    instruction = 'Read:\r\n[passage]\r\nТест T-42.\r\nA  B.\r\n[/passage]'
    setup.result['document'] = line_proposal(3, 4)
    raw = json.dumps({'choices': [{'message': {
        'content': json.dumps(setup.result['document'])}}]}).encode('utf-8')
    def forbidden(*args, **kwargs):
        pytest.fail('A source-line proposal executed or submitted a job.')
    setup.service = AssistantService(setup.app, production=LocalProduction(
        setup.app.root, registry=SimpleNamespace(voices=forbidden), renderer=forbidden))
    monkeypatch.setattr(setup.service, 'submit', forbidden)
    monkeypatch.setattr(setup.service, 'run', forbidden)
    grant = approve(setup, instruction)
    plan = propose_local_plan(setup.service, setup.gateway, setup.profile, instruction,
        setup.scope, approval=grant, operation_id=uuid4().hex)
    assert plan.steps[0].arguments == {'text': 'Тест T-42.\r\nA  B.', 'input_kind': 'narration'}
    assert len(setup.calls) == 1 and setup.service.jobs() == ()
    payload = setup.calls[0][2]['messages'][0]['content']
    assert payload == local_plan_request(instruction).text
    assert json.loads(payload[len(SYSTEM):]) == {'instruction_lines': [
        [1, 'Read:\r\n'], [2, '[passage]\r\n'], [3, 'Тест T-42.\r\n'],
        [4, 'A  B.\r\n'], [5, '[/passage]']]}
    row, = setup.gateway.ledger.report(grant.job_id)
    assert row['state'] == 'complete' and row['estimate_micros'] == 0
    assert row['output_sha256'] == sha256(raw).hexdigest()
    assert setup.result['document']['steps'][0]['arguments']['text_source'] == {
        'first_line': 3, 'last_line': 4}


def test_changed_indexed_source_or_precancel_cannot_transmit_with_old_approval(setup):
    original = 'Read:\nOriginal'
    grant = approve(setup, original)
    for changed in ('Read:\nChanged', 'Read:\r\nOriginal'):
        with pytest.raises(ProviderError):
            propose_local_plan(setup.service, setup.gateway, setup.profile, changed,
                setup.scope, approval=grant, operation_id=uuid4().hex)
    with pytest.raises(ProviderError, match='cancelled'):
        propose_local_plan(setup.service, setup.gateway, setup.profile, original,
            setup.scope, approval=grant, operation_id=uuid4().hex, cancelled=lambda: True)
    assert setup.calls == [] and setup.service.jobs() == ()


def test_invalid_line_reference_is_not_retried_rewritten_or_approved(setup):
    instruction = 'Read:\nOriginal'
    setup.result['document'] = line_proposal(2, 3)
    grant, operation = approve(setup, instruction), uuid4().hex
    with pytest.raises(ValueError, match='ordered source range'):
        propose_local_plan(setup.service, setup.gateway, setup.profile, instruction,
            setup.scope, approval=grant, operation_id=operation)
    with pytest.raises(ProviderError):
        propose_local_plan(setup.service, setup.gateway, setup.profile, instruction,
            setup.scope, approval=grant, operation_id=operation)
    assert len(setup.calls) == 1 and setup.service.jobs() == ()


def test_line_reference_digest_binds_exact_selected_codepoints_and_not_line_labels():
    wire = json.dumps(line_proposal(2, 2))
    scope = Scope()
    decomposed = parse_local_proposal(wire, scope, instruction='Read:\ne\u0301  🎵')
    composed = parse_local_proposal(wire, scope, instruction='Read:\né  🎵')
    assert decomposed.steps[0].arguments['text'] == 'e\u0301  🎵'
    assert composed.steps[0].arguments['text'] == 'é  🎵'
    assert decomposed.digest != composed.digest
    assert decomposed.scope is scope and composed.scope is scope
