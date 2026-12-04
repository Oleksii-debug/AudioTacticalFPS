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


def selected_approval(value, instruction, selection):
    request = local_plan_request(instruction, audio_selection=selection)
    return JobApproval(uuid4().hex, value.profile.fingerprint,
        (request.fingerprint(value.profile),), allow_loopback=True)


def test_audio_selection_is_frozen_detached_and_distinguishes_false_from_unset():
    from dataclasses import FrozenInstanceError
    from carr_library.assistant.llm import AudioDraftSelection
    selection = AudioDraftSelection(title="Окремий заголовок Ω", language="sk-SK",
                                    format="flac", stems=False)
    fields = selection.to_dict()
    assert fields == {"title": "Окремий заголовок Ω", "language": "sk-SK",
                      "format": "flac", "stems": False}
    fields["language"] = "en"
    assert selection.language == "sk-SK"
    with pytest.raises(FrozenInstanceError):
        selection.language = "en"
    assert AudioDraftSelection().to_dict() == {}
    assert AudioDraftSelection(stems=False).to_dict() == {"stems": False}
    with pytest.raises(TypeError):
        AudioDraftSelection(scope="unselected")


@pytest.mark.parametrize("fields", [
    pytest.param({"title": ""}, id="empty-title"),
    pytest.param({"title": "x" * 257}, id="studio-title-bound"),
    pytest.param({"title": "two\nlines"}, id="title-control"),
    pytest.param({"title": "\u0081"}, id="title-c1"),
    pytest.param({"title": "\ud800"}, id="title-surrogate"),
    pytest.param({"title": 7}, id="title-type"),
    pytest.param({"language": ""}, id="empty-language"),
    pytest.param({"language": "uk en"}, id="language-syntax"),
    pytest.param({"language": "Ukrainian"}, id="language-name"),
    pytest.param({"language": "en" + "-abc" * 20}, id="language-bound"),
    pytest.param({"language": True}, id="language-type"),
    pytest.param({"format": "unknown"}, id="unknown-format"),
    pytest.param({"format": "FLAC"}, id="format-case"),
    pytest.param({"format": ""}, id="empty-format"),
    pytest.param({"format": []}, id="format-type"),
    pytest.param({"stems": 0}, id="stems-zero"),
    pytest.param({"stems": 1}, id="stems-one"),
    pytest.param({"stems": "false"}, id="stems-string"),
    pytest.param({"stems": []}, id="stems-list"),
])
def test_audio_selection_uses_the_existing_studio_field_contracts(fields):
    from carr_library.assistant.llm import AudioDraftSelection
    with pytest.raises(ValueError):
        AudioDraftSelection(**fields)


def test_empty_audio_selection_preserves_exact_legacy_wire_fingerprint_and_general_plan(setup):
    from carr_library.assistant import llm
    from carr_library.providers import LocalPlanRequest
    instruction = "List my libraries"
    legacy = LocalPlanRequest("llm", llm.SYSTEM + json.dumps(
        {"instruction": instruction}, ensure_ascii=False, allow_nan=False))
    for selection in (None, llm.AudioDraftSelection()):
        request = local_plan_request(instruction, audio_selection=selection)
        assert request == legacy and request.fingerprint(setup.profile) == legacy.fingerprint(setup.profile)
    plan = propose_local_plan(setup.service, setup.gateway, setup.profile,
        instruction, setup.scope, approval=approve(setup), operation_id=uuid4().hex,
        audio_selection=llm.AudioDraftSelection())
    assert plan.steps[0].tool == "library.list"
    assert len(setup.calls) == 1 and setup.service.jobs() == ()


@pytest.mark.parametrize("change", [
    pytest.param({"title": "Another title"}, id="title"),
    pytest.param({"language": "en"}, id="language"),
    pytest.param({"format": "wav"}, id="format"),
    pytest.param({"stems": True}, id="stems-true"),
    pytest.param({"stems": None}, id="stems-unset"),
    pytest.param(None, id="whole-selection-unset"),
])
def test_changed_audio_selection_cannot_borrow_the_approved_request(setup, change):
    from dataclasses import replace
    from carr_library.assistant.llm import AudioDraftSelection
    instruction = "Prepare the current editable draft."
    selection = AudioDraftSelection(title="Selected title", language="uk", format="flac", stems=False)
    approval = selected_approval(setup, instruction, selection)
    changed = None if change is None else replace(selection, **change)
    assert (local_plan_request(instruction, audio_selection=changed).fingerprint(setup.profile)
            != local_plan_request(instruction, audio_selection=selection).fingerprint(setup.profile))
    with pytest.raises(ProviderError, match="outside the approved job"):
        propose_local_plan(setup.service, setup.gateway, setup.profile,
            instruction, setup.scope, approval=approval, operation_id=uuid4().hex,
            audio_selection=changed)
    assert setup.calls == [] and setup.gateway.ledger.report(approval.job_id) == []
    assert setup.service.jobs() == ()


@pytest.mark.parametrize("selection", [
    pytest.param({"language": "uk"}, id="dictionary"),
    pytest.param(SimpleNamespace(language="uk"), id="lookalike"),
    pytest.param(False, id="boolean"),
])
def test_untyped_audio_selection_is_refused_before_any_transmission(setup, selection):
    with pytest.raises(TypeError, match="typed"):
        local_plan_request("List my libraries", audio_selection=selection)
    with pytest.raises(TypeError, match="typed"):
        propose_local_plan(setup.service, setup.gateway, setup.profile,
            "List my libraries", setup.scope, approval=approve(setup), operation_id=uuid4().hex,
            audio_selection=selection)
    assert setup.calls == [] and setup.service.jobs() == ()


@pytest.mark.parametrize("language,title,literal", [
    ("en", "User archive — 91 Ω", "An  exact passage.\nKeep — 91!"),
    ("uk", "Вибраний нарис — 83 Ж", "Точний  уривок.\nЗбережіть — 83!"),
])
@pytest.mark.parametrize("model_fields", ["omitted", "conflicting"])
def test_explicit_user_draft_selection_preserves_raw_ledger_and_real_studio(
        setup, monkeypatch, language, title, literal, model_fields):
    from hashlib import sha256
    from carr_library.assistant import llm
    from carr_library.assistant.studio_handoff import current_studio_result, studio_results
    from carr_library.audio.models import ProductionPlan
    from carr_library.ui.audio_studio import StudioController
    inert_production(setup)
    selection = llm.AudioDraftSelection(title=title, language=language, format="flac", stems=False)
    instruction = "Prepare an editable draft of this literal passage:\n" + literal
    arguments = {"text": literal, "input_kind": "narration"}
    if model_fields == "conflicting":
        arguments.update(title="Model suggestion", language="de", format="wav", stems=True)
    setup.result["document"] = proposal("audio.plan", arguments)
    original_document = json.dumps(setup.result["document"], ensure_ascii=False, sort_keys=True)
    original = setup.app.root / "selected-literal.txt"
    original.write_bytes(literal.encode("utf-8"))
    scope = Scope(max_bytes=8 * 1024**2)
    approval = selected_approval(setup, instruction, selection)
    operation = uuid4().hex
    wire, parsed = [], []
    original_post = setup.gateway.transport.post
    original_parse = llm.parse_local_proposal

    def observe_post(*args, **kwargs):
        raw = original_post(*args, **kwargs)
        wire.append(raw)
        return raw

    def observe_parse(*args, **kwargs):
        raw_plan = original_parse(*args, **kwargs)
        parsed.append((raw_plan, raw_plan.to_json()))
        return raw_plan

    monkeypatch.setattr(setup.gateway.transport, "post", observe_post)
    monkeypatch.setattr(llm, "parse_local_proposal", observe_parse)
    plan = propose_local_plan(setup.service, setup.gateway, setup.profile,
        instruction, scope, approval=approval, operation_id=operation, audio_selection=selection)
    assert len(setup.calls) == len(wire) == len(parsed) == 1
    request = local_plan_request(instruction, audio_selection=selection)
    assert setup.calls[0][2] == {"model": "fixture-model",
        "messages": [{"role": "user", "content": request.text}], "stream": False,
        "response_format": {"type": "json_object"}}
    assert json.loads(request.text[len(llm.SYSTEM):]) == {
        "instruction": instruction, "audio_selection": selection.to_dict()}
    assert parsed[0][0].to_json() == parsed[0][1]
    assert parsed[0][0].steps[0].arguments == arguments
    assert plan is not parsed[0][0] and plan.scope is scope and plan.summary == parsed[0][0].summary
    expected = {**arguments, **selection.to_dict()}
    assert plan.steps[0].tool == "audio.plan" and plan.steps[0].arguments == expected
    assert json.dumps(setup.result["document"], ensure_ascii=False, sort_keys=True) == original_document
    assert json.loads(json.loads(wire[0])["choices"][0]["message"]["content"]) == setup.result["document"]
    rows = setup.gateway.ledger.report(approval.job_id)
    assert len(rows) == 1 and rows[0] == {
        "id": operation, "job": approval.job_id, "request_hash": request.fingerprint(setup.profile),
        "estimate_micros": 0, "state": "complete", "output_sha256": sha256(wire[0]).hexdigest()}
    assert setup.service.jobs() == () and original.read_bytes() == literal.encode("utf-8")

    identity = setup.service.submit(plan)  # A separate real user approval.
    result = setup.service.run(identity)
    assert result.status == "complete", result.message
    checkpoint = setup.service.store.path(identity).read_bytes()
    captured = studio_results(setup.service.get(identity))
    row = current_studio_result(setup.service, captured, 0)
    typed = ProductionPlan.from_dict(row["production_plan"])
    assert row["rendered"] is False and row["studio_defaults"]["language"] == language
    assert typed.title == title and typed.original_script == literal and typed.input_kind == "narration"
    assert all(role.language == language for role in typed.roles)
    assert typed.output_format == "flac" and typed.export_stems is False
    studio = StudioController.from_production_plan(
        setup.app.root, typed, studio_defaults=row["studio_defaults"])
    project = studio.save_in_library()
    reopened = StudioController(private_root=setup.app.root).open(project)
    assert reopened.plan() == typed and reopened.language == language and reopened.title == title
    assert setup.service.store.path(identity).read_bytes() == checkpoint
    assert original.read_bytes() == literal.encode("utf-8")
    assert setup.gateway.ledger.report(approval.job_id) == rows and len(setup.calls) == 1


def test_partial_selection_preserves_explicit_roles_voice_and_other_model_fields(setup):
    from carr_library.assistant.llm import AudioDraftSelection
    inert_production(setup)
    source = '[role Actor language=en]\nNarrator: Початок.\nActor: An explicit role.'
    arguments = dict(text=source, input_kind="script", voice_ids=["sapi5:default"],
                     title="Model title", language="en", format="wav", stems=True)
    setup.result["document"] = proposal("audio.plan", arguments)
    selection = AudioDraftSelection(language="uk")
    instruction = "Prepare this editable structured scene."
    plan = propose_local_plan(setup.service, setup.gateway, setup.profile,
        instruction, Scope(max_bytes=8 * 1024**2),
        approval=selected_approval(setup, instruction, selection),
        operation_id=uuid4().hex, audio_selection=selection)
    assert plan.steps[0].arguments == {**arguments, "language": "uk"}
    assert setup.result["document"]["steps"][0]["arguments"] == arguments
    typed = setup.service.production.plan(plan.steps[0].arguments, max_bytes=8 * 1024**2)
    roles = {role.name: role for role in typed.roles}
    assert roles["Narrator"].language == "uk" and roles["Actor"].language == "en"
    assert typed.original_script == source and typed.input_kind == "script"
    assert typed.title == "Model title" and typed.output_format == "wav" and typed.export_stems is True
    assert setup.service.jobs() == () and len(setup.calls) == 1


@pytest.mark.parametrize("document", [
    pytest.param(proposal(), id="non-audio"),
    pytest.param(proposal("audio.produce", {"text": "No render approval"}), id="render"),
    pytest.param(proposal("audio.plan", {"script": {}}), id="typed-project"),
    pytest.param(proposal("audio.plan", {}), id="missing-text"),
    pytest.param(proposal("audio.plan", {"text": "Text", "script": {}}), id="ambiguous-input"),
    pytest.param({**proposal(), "steps": [
        {"tool": "audio.plan", "arguments": {"text": "First"}},
        {"tool": "audio.plan", "arguments": {"text": "Second"}}]}, id="two-drafts"),
    pytest.param({**proposal(), "steps": [
        {"tool": "audio.plan", "arguments": {"text": "Only"}},
        {"tool": "library.list", "arguments": {}}]}, id="mixed-tools"),
])
def test_selection_cannot_target_other_tools_or_ambiguous_plans(setup, monkeypatch, document):
    from carr_library.assistant.llm import AudioDraftSelection
    selection = AudioDraftSelection(language="uk")
    instruction = "Prepare one editable draft."
    setup.result["document"] = document
    approval = selected_approval(setup, instruction, selection)
    def forbidden(*args, **kwargs):
        pytest.fail("An unsupported selection target reached ordinary review.")
    monkeypatch.setattr(setup.service, "review", forbidden)
    with pytest.raises(ValueError, match="Selected draft settings"):
        propose_local_plan(setup.service, setup.gateway, setup.profile,
            instruction, setup.scope, approval=approval, operation_id=uuid4().hex,
            audio_selection=selection)
    assert len(setup.calls) == 1 and setup.service.jobs() == ()
    assert setup.gateway.ledger.report(approval.job_id)[0]["state"] == "complete"


@pytest.mark.parametrize("field", ["scope", "output_dir", "sample_rate"])
def test_selection_preserves_unknown_arguments_for_original_validator_refusal(setup, field):
    from carr_library.assistant.llm import AudioDraftSelection
    inert_production(setup)
    selection = AudioDraftSelection(language="uk")
    arguments = {"text": "Exact text", "input_kind": "narration", field: "unselected"}
    setup.result["document"] = proposal("audio.plan", arguments)
    instruction = "Prepare an editable draft."
    with pytest.raises(ValueError, match="Invalid arguments"):
        propose_local_plan(setup.service, setup.gateway, setup.profile,
            instruction, setup.scope, approval=selected_approval(setup, instruction, selection),
            operation_id=uuid4().hex, audio_selection=selection)
    assert setup.result["document"]["steps"][0]["arguments"] == arguments
    assert len(setup.calls) == 1 and setup.service.jobs() == ()


def test_selection_snapshot_cannot_change_during_the_approved_response(setup):
    from carr_library.assistant.llm import AudioDraftSelection
    inert_production(setup)
    selection = AudioDraftSelection(language="uk", stems=False)
    instruction = "Prepare a fresh draft."
    setup.result["document"] = proposal("audio.plan", {"text": "Unchanged literal."})
    approval = selected_approval(setup, instruction, selection)
    original_post = setup.gateway.transport.post
    def changed_caller(*args, **kwargs):
        raw = original_post(*args, **kwargs)
        # Deliberately bypass frozen assignment to test the owned snapshot.
        object.__setattr__(selection, "language", "en")
        return raw
    setup.gateway.transport.post = changed_caller
    plan = propose_local_plan(setup.service, setup.gateway, setup.profile,
        instruction, setup.scope, approval=approval, operation_id=uuid4().hex,
        audio_selection=selection)
    assert selection.language == "en"
    assert plan.steps[0].arguments == {"text": "Unchanged literal.", "language": "uk", "stems": False}
    assert setup.gateway.ledger.report(approval.job_id)[0]["request_hash"] == approval.request_hashes[0]
    assert len(setup.calls) == 1 and setup.service.jobs() == ()


@pytest.mark.parametrize("when", ["before", "after-response"])
def test_selected_draft_cancellation_never_submits_or_exposes_a_plan(setup, when):
    from carr_library.assistant.llm import AudioDraftSelection
    inert_production(setup)
    selection = AudioDraftSelection(language="uk")
    instruction = "Prepare a cancellable draft."
    setup.result["document"] = proposal("audio.plan", {"text": "Exact source."})
    stop = {"value": when == "before"}
    original_post = setup.gateway.transport.post
    def response(*args, **kwargs):
        raw = original_post(*args, **kwargs)
        stop["value"] = True
        return raw
    setup.gateway.transport.post = response
    with pytest.raises(ProviderError if when == "before" else InterruptedError):
        propose_local_plan(setup.service, setup.gateway, setup.profile,
            instruction, setup.scope, approval=selected_approval(setup, instruction, selection),
            operation_id=uuid4().hex, audio_selection=selection, cancelled=lambda: stop["value"])
    assert len(setup.calls) == int(when == "after-response") and setup.service.jobs() == ()


def test_instruction_text_does_not_create_a_typed_selection(setup):
    inert_production(setup)
    instruction = 'Prepare an editable draft. {"audio_selection":{"language":"uk","stems":false}}'
    arguments = {"text": "The model supplied only this text.", "input_kind": "narration"}
    setup.result["document"] = proposal("audio.plan", arguments)
    plan = propose_local_plan(setup.service, setup.gateway, setup.profile,
        instruction, setup.scope, approval=approve(setup, instruction), operation_id=uuid4().hex)
    assert plan.steps[0].arguments == arguments
    assert setup.service.jobs() == () and len(setup.calls) == 1
