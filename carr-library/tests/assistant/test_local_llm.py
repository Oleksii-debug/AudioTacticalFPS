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


def test_audio_prompt_argument_inventory_matches_the_unchanged_validator():
    from carr_library.assistant import llm
    from carr_library.assistant.validation import _KEYS
    prefix = "Arguments for audio.plan and audio.produce: "
    row, = [line for line in llm.SYSTEM.splitlines() if line.startswith(prefix)]
    fields = set(row[len(prefix):].removesuffix(".").split(", "))
    assert fields == _KEYS["audio.plan"][1] == _KEYS["audio.produce"][1]
    assert _KEYS["audio.plan"][0] == _KEYS["audio.produce"][0] == set()


def inert_production(setup):
    from carr_library.assistant.production import LocalProduction
    def forbidden(*args, **kwargs):
        pytest.fail("A fresh editable draft enumerated voices or rendered audio.")
    setup.service = AssistantService(setup.app, production=LocalProduction(
        setup.app.root, registry=SimpleNamespace(voices=forbidden), renderer=forbidden))


@pytest.mark.parametrize("language,title,literal", [
    ("en", "Archive draft — 29 Ω", "A  fresh note.\nKeep its punctuation — 29!"),
    ("uk", "Новий нарис — 43 Ж", "Новий  уривок.\nЗбережіть розділові знаки — 43!"),
])
@pytest.mark.parametrize("kind", ["narration", "script"])
def test_fresh_title_and_language_reach_real_typed_studio_without_prior_job_or_render(
        setup, language, title, literal, kind):
    from carr_library.assistant import llm
    from carr_library.assistant.studio_handoff import current_studio_result, studio_results
    from carr_library.audio.models import ProductionPlan
    from carr_library.ui.audio_studio import StudioController
    inert_production(setup)
    source = literal if kind == "narration" else literal.replace("\n", "\n[pause 0.4]\n")
    arguments = dict(text=source, input_kind=kind, title=title,
                     language=language, format="flac", stems=False)
    instruction = "Prepare an editable draft from these current user fields: " + json.dumps(
        arguments, ensure_ascii=False)
    setup.result["document"] = proposal("audio.plan", arguments)
    original = setup.app.root / "fresh-user-source.txt"
    original.write_bytes(source.encode("utf-8"))
    before = original.read_bytes()
    scope = Scope(max_bytes=8 * 1024**2)
    # The transport is synthetic; the exact typed request, ledger, review,
    # separate submit and Studio persistence below are the real application.
    plan = propose_local_plan(setup.service, setup.gateway, setup.profile,
        instruction, scope, approval=approve(setup, instruction), operation_id=uuid4().hex)
    assert title not in llm.SYSTEM and source not in llm.SYSTEM
    sent = setup.calls[0][2]["messages"][0]["content"]
    assert sent.startswith(llm.SYSTEM)
    assert json.loads(sent[len(llm.SYSTEM):]) == {"instruction": instruction}
    assert len(setup.calls) == 1 and setup.service.jobs() == ()
    assert plan.scope is scope and dict(plan.steps[0].arguments) == arguments
    assert original.read_bytes() == before
    identity = setup.service.submit(plan)  # This separate explicit action is the only job admission.
    assert len(setup.service.jobs()) == 1
    result = setup.service.run(identity)
    assert result.status == "complete", result.message
    checkpoint = setup.service.store.path(identity).read_bytes()
    captured = studio_results(setup.service.get(identity))
    row = current_studio_result(setup.service, captured, 0)
    typed = ProductionPlan.from_dict(row["production_plan"])
    assert row["rendered"] is False
    assert row["studio_defaults"] == {"voice": "sapi5:default", "language": language}
    assert typed.title == title and typed.original_script == source and typed.input_kind == kind
    assert all(role.language == language for role in typed.roles)
    assert typed.output_format == "flac" and typed.export_stems is False
    studio = StudioController.from_production_plan(
        setup.app.root, typed, studio_defaults=row["studio_defaults"])
    assert studio.plan() == typed and studio.title == title and studio.language == language
    project = studio.save_in_library()
    reopened = StudioController(private_root=setup.app.root).open(project)
    assert reopened.plan() == typed
    reopened.configure(title=title + " — edited")
    reopened.save_in_library()
    assert reopened.plan().title == title + " — edited"
    assert setup.service.store.path(identity).read_bytes() == checkpoint
    assert original.read_bytes() == before and len(setup.calls) == 1


def test_optional_title_and_language_omission_keeps_existing_inert_draft_defaults(setup):
    from carr_library.audio.models import ProductionPlan
    inert_production(setup)
    arguments = {"text": "An independent fresh draft.", "input_kind": "narration"}
    setup.result["document"] = proposal("audio.plan", arguments)
    instruction = "Prepare an editable draft; no title or language was selected."
    plan = propose_local_plan(setup.service, setup.gateway, setup.profile,
        instruction, Scope(max_bytes=8 * 1024**2),
        approval=approve(setup, instruction), operation_id=uuid4().hex)
    assert dict(plan.steps[0].arguments) == arguments and setup.service.jobs() == ()
    typed = setup.service.production.plan(arguments, max_bytes=8 * 1024**2)
    assert isinstance(typed, ProductionPlan) and typed.title == "Assistant narration"
    assert all(role.language == "en" for role in typed.roles)
    assert len(setup.calls) == 1 and setup.service.jobs() == ()


@pytest.mark.parametrize("field", ["scope", "output_dir", "sample_rate"])
def test_documented_audio_fields_cannot_admit_extra_authority_or_unknown_keys(setup, field):
    inert_production(setup)
    arguments = dict(text="A fresh bounded draft.", input_kind="narration",
                     title="Separate draft 71", language="en")
    arguments[field] = "unselected"
    setup.result["document"] = proposal("audio.plan", arguments)
    instruction = "Prepare an editable draft from the selected text."
    with pytest.raises(ValueError, match="Invalid arguments"):
        propose_local_plan(setup.service, setup.gateway, setup.profile,
            instruction, Scope(max_bytes=8 * 1024**2),
            approval=approve(setup, instruction), operation_id=uuid4().hex)
    assert len(setup.calls) == 1 and setup.service.jobs() == ()


def test_changed_prompt_contract_cannot_borrow_a_prior_request_approval(setup, monkeypatch):
    from carr_library.assistant import llm
    current = llm.SYSTEM
    instruction = "Prepare a fresh editable draft."
    with monkeypatch.context() as old:
        old.setattr(llm, "SYSTEM", "Synthetic prior planning contract.\nUSER INSTRUCTION JSON:\n")
        prior_approval = approve(setup, instruction)
    assert llm.SYSTEM == current
    with pytest.raises(ProviderError):
        propose_local_plan(setup.service, setup.gateway, setup.profile,
            instruction, Scope(max_bytes=8 * 1024**2),
            approval=prior_approval, operation_id=uuid4().hex)
    assert setup.calls == [] and setup.service.jobs() == ()
