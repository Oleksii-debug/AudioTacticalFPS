"""Real selected-source Qwen handoff for the existing public full-episode gate.

The model is allowed to propose only opening an editable draft. The authored
script never crosses the model wire. An independent manual Studio project is
saved first and checked again after rendering and recovery. No human/NVDA
verdict is implied by these automated operator actions.
"""
from __future__ import annotations

import hashlib
import json
from uuid import uuid4

from qualify_local_director_piper import (
    ENDPOINT, MODEL_ID, OneLocalRequest, require,
)
from qualify_piper_studio import sha


class SelectedSourceRequest(OneLocalRequest):
    def __init__(self, profile, source):
        super().__init__(profile)
        self.source = source

    def post(self, profile, route, payload, headers, **options):
        request = json.loads(payload)
        messages = request.get('messages')
        require(isinstance(messages, list), 'Missing actual model messages.')
        wire = json.dumps(messages, ensure_ascii=False)
        require(hashlib.sha256(self.source.encode('utf-8')).hexdigest() in wire,
                'The actual wire is not bound to the selected source.')
        # Check both complete decoded text and individual authored dialogue lines.
        # The public fixture contains distinctive complete lines, not merely a title.
        for line in self.source.splitlines():
            if line.startswith(('Lada: ', 'Mykyta: ', 'Narrator: ')):
                require(line not in wire and line.split(': ', 1)[1] not in wire,
                        'Authored dialogue leaked into selected-source model wire.')
        require(json.dumps(self.source, ensure_ascii=False)[1:-1] not in wire,
                'The selected source leaked into model messages.')
        return super().post(profile, route, payload, headers, **options)


def open_directed_episode(manual, *, root, library, registry, ffmpeg, audio,
                          language, report, cancelled=lambda: False):
    from carr_library.application import LibraryApp
    from carr_library.assistant import AssistantService, Scope
    from carr_library.assistant.llm import (
        AudioDraftSelection, local_plan_request, propose_local_plan,
    )
    from carr_library.assistant.production import LocalProduction
    from carr_library.assistant.studio_handoff import current_studio_result, studio_results
    from carr_library.audio.models import ProductionPlan
    from carr_library.providers import BudgetLedger, JobApproval, ProfileStore, ProviderGateway, ProviderProfile
    from carr_library.ui.audio_studio import StudioController

    source = manual.script
    manual_plan = manual.plan()
    manual_output = root / 'manual-unrendered-audio'
    manual_output.mkdir()
    manual.configure(output_dir=manual_output)
    manual_file = manual.save(root / 'manual-reference.json')
    manual_sha = sha(manual_file)
    manual_id = manual.project_id
    before_calls = tuple(registry.calls)

    app = LibraryApp(library)
    provider = ProviderProfile('public-qwen', 'Pinned public Qwen', 'openai-compatible',
                               ENDPOINT, MODEL_ID, ('llm',), local=True)
    profiles = ProfileStore(app.root / 'api-connections.json')
    profiles.save(provider)
    output = root / 'assistant-output'
    output.mkdir()
    scope = Scope(output_root=output, max_bytes=manual_plan.disk_budget_bytes)
    production = LocalProduction(app.root, registry=registry, ffmpeg=ffmpeg, cancelled=cancelled)
    service = AssistantService(app, production=production, validation_cancelled=cancelled)
    require(not service.store.identities(), 'Expected a fresh assistant job store.')
    selection = AudioDraftSelection(title=manual_plan.title, language=language)
    instruction = ('Open the exact caller-selected local Studio script as one editable audio.plan. '
                   'Do not render, change text, invent voices or assets, or add any tool.')
    request = local_plan_request(instruction, audio_selection=selection, selected_script=source)
    request_hash = request.fingerprint(provider)
    operation = uuid4().hex
    ledger = BudgetLedger(app.root / 'api-operations.sqlite')
    approval = JobApproval(operation, provider.fingerprint, (request_hash,), allow_loopback=True)
    transport = SelectedSourceRequest(provider, source)
    gateway = ProviderGateway(ledger, transport=transport)
    report.update(status='RUNNING', model=MODEL_ID, endpoint=ENDPOINT,
                  source_sha256=hashlib.sha256(source.encode('utf-8')).hexdigest(),
                  manual_project_sha256=manual_sha, request_sha256=request_hash,
                  human_review='NOT_RUN', physical_keyboard='NOT_RUN')
    try:
        reviewed = propose_local_plan(service, gateway, provider, instruction, scope,
            approval=approval, operation_id=operation, cancelled=cancelled,
            profile_store=profiles, audio_selection=selection, selected_script=source)
    finally:
        report.update(model_calls=len(transport.calls), transport=transport.calls,
                      ledger_records=ledger.report(operation))
    expected = {'text': source, 'input_kind': 'script',
                'title': manual_plan.title, 'language': language}
    def exact(plan):
        require(plan.scope == scope and len(plan.steps) == 1
                and plan.steps[0].tool == 'audio.plan'
                and dict(plan.steps[0].arguments) == expected,
                'The real proposal changed the selected source or its authorized settings.')
    exact(reviewed)
    records = ledger.report(operation)
    require(len(records) == len(transport.calls) == 1 and records[0]['state'] == 'complete'
            and records[0]['estimate_micros'] == 0
            and records[0]['request_hash'] == request_hash
            and records[0]['output_sha256'] == transport.calls[0]['response_sha256'],
            'The real proposal is not bound to its single zero-cost local response.')
    # Refusal branch: until explicit submission, there is no job or output.
    require(not service.store.identities() and not list(output.iterdir())
            and tuple(registry.calls) == before_calls and sha(manual_file) == manual_sha,
            'Unsubmitted review changed the source project or performed production.')
    reviewed = service.review(reviewed, cancelled=cancelled)
    exact(reviewed)
    require(not service.store.identities() and not list(output.iterdir())
            and tuple(registry.calls) == before_calls, 'Re-review started a job.')
    job = service.submit(reviewed)
    result = service.run(job, cancelled=cancelled)
    require(result.status == 'complete', result.message)
    snapshot = studio_results(service.get(job))
    row = current_studio_result(service, snapshot, 0)
    require(row['rendered'] is False and not list(output.iterdir())
            and tuple(registry.calls) == before_calls, 'Editable handoff synthesized audio.')
    typed = ProductionPlan.from_dict(row['production_plan'])
    # A mismatch is a hard failure; record field names, not source contents.
    if typed != manual_plan:
        left, right = typed.to_dict(), manual_plan.to_dict()
        report['manual_parity_mismatch_fields'] = sorted(
            key for key in left.keys() | right.keys() if left.get(key) != right.get(key))
        raise ValueError('Manual and agent typed production plans differ: ' +
                         ', '.join(report['manual_parity_mismatch_fields']))
    studio = StudioController.from_production_plan(app.root, typed, studio_defaults=row.get('studio_defaults'))
    require(studio.project_id != manual_id and studio.script == source and studio.plan() == typed,
            'The director did not create an independent, equivalent editable project.')
    studio.configure(output_dir=audio, ffmpeg=ffmpeg)

    def verify_retained():
        require(sha(manual_file) == manual_sha and not list(manual_output.iterdir())
                and not list(output.iterdir()) and current_studio_result(service, snapshot, 0) == row,
                'Subsequent Studio operations mutated the manual source or approved proposal.')
        report['retained_source_and_proposal'] = 'PASS'

    verify_retained()
    report.update(status='PASS', estimated_micros=0, manual_typed_parity='PASS',
                  no_execution_before_submit='PASS', distinct_editable_project='PASS',
                  no_automatic_render='PASS', source_not_transmitted='PASS',
                  job_id=str(job))
    return studio, verify_retained
