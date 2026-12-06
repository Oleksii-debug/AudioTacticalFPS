"""Synthetic creative-planning qualification; never a production renderer.

The caller must provide an isolated library, two actual selected voice IDs and
one already configured local model. The authored goal is not a Studio script.
The oracle never repairs model output. A clip is deliberately not imported:
manual/agent rendering must not start. Listening and NVDA are separate gates.
"""
import json
import re
from hashlib import sha256
from uuid import uuid4


ASSET = 'res06-greenhouse-ambience.wav'
BUDGET = 512 * 1024**2


def require(condition, message):
    if not condition:
        raise ValueError(message)


def goal(uk_voice, en_voice):
    require(uk_voice != en_voice and all(isinstance(v, str) and v.strip()
            for v in (uk_voice, en_voice)), 'Select two different voice IDs.')
    return (
        'Invent an original short bilingual dialogue about discovering a forgotten greenhouse. '
        'Return only one editable audio.plan, input_kind script, never render. '
        'One scene, WAV 24000 Hz, stems true. '
        f'Role Guide: exact voice ID {json.dumps(uk_voice, ensure_ascii=False)}, Ukrainian (uk), left pan. '
        f'Role Guest: exact voice ID {json.dumps(en_voice, ensure_ascii=False)}, English (en), right pan. '
        'Guide asks one original Ukrainian question, delivery question; '
        'then an explicit 0.25 second pause; Guest gives one original English answer, delivery statement. '
        'Use procedural calm chapter music, tempo 90, gain 0.1, seed 7. '
        f'The only selected clip filename is {ASSET}; place it at 0 seconds, '
        'duration 0.2 seconds, gain -18 dB, track ambience. '
        'The clip will be imported manually later. No other clips, takes, sounds, effects or tools. '
        'Do not copy the example dialogue. Both spoken lines at most 160 characters.'
    )


def validate_scene(data, uk_voice, en_voice):
    """Independent fixture oracle on the ordinary ProductionPlan.to_dict()."""
    require(data['input_kind'] == 'script' and data['output_format'] == 'wav'
            and data['sample_rate'] == 24000 and data['export_stems'] is True,
            'Creative fixture changed the output settings.')
    require(not data.get('master_effects') and data.get('master_mix', 1) == 1
            and not data.get('markers'), 'Unexpected master processing or markers.')
    # The ordinary parser retains its unused, default Narrator role. It must
    # never acquire a spoken event or substitute either requested voice.
    expected = {'Narrator': ('sapi5:default', 'en', 0),
                'Guide': (uk_voice, 'uk', -1), 'Guest': (en_voice, 'en', 1)}
    require(len(data['roles']) == 3, 'Expected two speaking roles and the parser default.')
    require({r['name']: (r['voice'], r['language'], r['pan']) for r in data['roles']} == expected,
            'Creative fixture changed a selected voice, language, pan or role.')
    require(all((r['rate'], r['pitch'], r['volume']) == (0, 0, 1) and not r['effects']
                for r in data['roles']), 'Unexpected role controls.')
    require(len(data['scenes']) == 1, 'Expected exactly one scene.')
    scene = data['scenes'][0]
    require(scene.get('minimum_duration', 0) == 0 and len(scene['events']) == 3,
            'Unexpected scene duration or events.')
    first, pause, last = scene['events']
    require(pause['kind'] == 'pause' and pause['seconds'] == 0.25,
            'The explicit pause is missing or changed.')
    lines = []
    for event, role, language, delivery in ((first, 'Guide', 'uk', 'question'),
                                             (last, 'Guest', 'en', 'statement')):
        require(event['kind'] == 'line' and event['role'] == role and not event['literal']
                and event.get('selected_take') is None and event.get('language', language) == language,
                'Unexpected spoken event, take or language override.')
        cue = event.get('delivery') or {}
        require(cue.get('profile') == delivery and all(cue.get(k) is None for k in
                ('tempo', 'pitch', 'gain', 'pause_after')), 'Missing or changed delivery profile.')
        spoken = event['text']
        require(isinstance(spoken, str) and 0 < len(spoken.strip()) <= 160
                and spoken.strip().casefold() not in {'example question?', 'example answer.',
                                                     'ви готові?', 'ready.'},
                'Missing, excessive or copied example dialogue.')
        lines.append(spoken)
    require(lines[0] != lines[1] and '?' in lines[0]
            and re.search(r'[А-Яа-яІіЇїЄєҐґ]', lines[0]) and re.search(r'[A-Za-z]', lines[1]),
            'The requested question and bilingual script signals are missing.')
    music = scene.get('music') or {}
    require((music.get('mood'), music.get('tempo'), music.get('gain'), music.get('seed'),
             music.get('engine'), music.get('model_manifest'), music.get('direction'))
            == ('calm', 90, 0.1, 7, 'procedural', None, None), 'Missing or changed music cue.')
    require(len(scene.get('clips', ())) == 1, 'Expected one selected clip.')
    clip = scene['clips'][0]
    require((clip['asset'], clip['start'], clip['duration'], clip['gain_db'], clip['track'],
             clip['pan'], clip['trim_start'], clip['fade_in'], clip['fade_out'])
            == (ASSET, 0, 0.2, -18, 'ambience', 0, 0, 0, 0), 'Missing or changed selected clip.')
    return tuple(lines)


def declared_language(voice, language):
    return any(item.casefold().split('-', 1)[0] == language for item in voice.languages)


def run_creative(app, registry, ffmpeg, uk_voice, en_voice, output, profile_id, checkpoint):
    """One actual model request, inert decline, explicit synthetic edit and reopen.

    This is a test operator's approval of a fixed synthetic scenario only. No
    audio.produce job may be submitted. Return evidence, not a release verdict.
    """
    from carr_library.assistant import AssistantService, Plan, Scope
    from carr_library.assistant.llm import local_plan_request, propose_local_plan
    from carr_library.assistant.production import LocalProduction
    from carr_library.assistant.studio_handoff import current_studio_result, studio_results
    from carr_library.audio.models import ProductionPlan
    from carr_library.providers import BudgetLedger, JobApproval, ProfileStore, ProviderGateway
    from carr_library.ui.audio_studio import StudioController

    instruction = goal(uk_voice, en_voice)
    inventory = {v.id: v for v in registry.voices(refresh=True)}
    require(uk_voice in inventory and declared_language(inventory[uk_voice], 'uk')
            and en_voice in inventory and declared_language(inventory[en_voice], 'en'),
            'Select actual local voices with the declared target languages.')
    output.mkdir()
    agent = output / 'agent'
    agent.mkdir()
    source = output / 'goal.txt'
    payload = instruction.encode('utf-8')
    source.write_bytes(payload)
    source_hash = sha256(payload).hexdigest()
    producer = LocalProduction(app.root, registry=registry, ffmpeg=ffmpeg)
    service = AssistantService(app, production=producer)
    scope = Scope(output_root=agent, max_bytes=BUDGET)
    store = ProfileStore(app.root / 'api-connections.json')
    profile = next((p for p in store.profiles() if p.id == profile_id), None)
    require(profile is not None and profile.local and profile.capabilities == ('llm',)
            and profile.provider == 'openai-compatible' and profile.credential_ref is None,
            'Select an existing credential-free loopback model.')
    request_hash = local_plan_request(instruction).fingerprint(profile)
    operation = uuid4().hex
    ledger = BudgetLedger(app.root / 'api-operations.sqlite')
    approval = JobApproval(operation, profile.fingerprint, (request_hash,), allow_loopback=True)
    before = service.store.identities()
    reviewed = propose_local_plan(service, ProviderGateway(ledger), profile, instruction, scope,
                                  approval=approval, operation_id=operation, profile_store=store)
    rows = ledger.report(operation)
    require(len(rows) == 1 and rows[0]['state'] == 'complete' and rows[0]['estimate_micros'] == 0
            and rows[0]['request_hash'] == request_hash and re.fullmatch(r'[0-9a-f]{64}', rows[0]['output_sha256'] or ''),
            'Incomplete local model receipt.')
    require(service.store.identities() == before and not list(agent.iterdir()), 'Proposal submitted a job.')
    checkpoint('CREATIVE_MODEL_REVIEWED', {'model': profile.model, 'model_request_sha256': request_hash,
               'model_response_sha256': rows[0]['output_sha256'], 'goal_sha256': source_hash,
               'model_call_count': 1, 'model_estimate_micros': 0,
               'model_draft': [{'tool': step.tool, 'arguments': step.arguments} for step in reviewed.steps]})
    require(reviewed.scope == scope and len(reviewed.steps) == 1 and reviewed.steps[0].tool == 'audio.plan',
            'Expected one inert editable operation.')
    args = reviewed.steps[0].arguments
    require(set(args) <= {'text', 'input_kind', 'title'} and args.get('input_kind') == 'script',
            'Unexpected creative plan arguments.')
    plan, _ = producer.editable_plan(args, max_bytes=BUDGET)
    lines = validate_scene(plan.to_dict(), uk_voice, en_voice)
    checkpoint('CREATIVE_TYPED_FIXTURE_PASS', {'reviewed_plan': plan.to_dict(), 'semantic_quality': 'NOT_RUN'})
    # Decline the first review by doing nothing; re-review without a second model call.
    reviewed = service.review(reviewed)
    require(service.store.identities() == before and not list(agent.iterdir()), 'Review performed an operation.')
    forbidden = Plan.from_dict({'schema': 'carr-assistant-plan/1', 'summary': 'Unstaged clip negative control',
                               'steps': [{'tool': 'audio.produce', 'arguments': args}]}, scope=scope)
    try:
        service.review(forbidden)
    except ValueError as exc:
        require('import its local assets' in str(exc), 'Wrong missing-asset refusal.')
    else:
        raise ValueError('Direct render admitted an unstaged clip.')
    require(service.store.identities() == before and not list(agent.iterdir()), 'Refused render performed an operation.')
    checkpoint('UNSTAGED_CLIP_REFUSED', {'declined_review': 'PASS', 'direct_render_admission': 'REFUSED'})
    job = service.submit(reviewed)
    report = service.run(job)
    require(report.status == 'complete', report.message)
    row = current_studio_result(service, studio_results(service.get(job)), 0)
    require(row['rendered'] is False and not list(agent.iterdir()), 'Editable handoff rendered audio.')
    plan = ProductionPlan.from_dict(row['production_plan'])
    require(validate_scene(plan.to_dict(), uk_voice, en_voice) == lines, 'Handoff changed the reviewed scene.')
    studio = StudioController.from_production_plan(app.root, plan, studio_defaults=row.get('studio_defaults'))
    require(studio.plan() == plan, 'Studio changed the reviewed scene.')
    original_script = studio.script
    require(original_script.count(lines[1]) == 1, 'The edit target is ambiguous.')
    replacement = 'The greenhouse has one more secret.'
    require(lines[1] != replacement and studio.edit_script(original_script.replace(lines[1], replacement, 1)),
            'The explicit script edit did not change the draft.')
    saved = studio.save(output / 'edited-project.json')
    reopened = StudioController(private_root=app.root, registry=registry, ffmpeg=ffmpeg).open(saved)
    require(reopened.plan() == studio.plan() and reopened.result is None
            and validate_scene(reopened.plan().to_dict(), uk_voice, en_voice) == (lines[0], replacement),
            'Reopen changed the explicit edit.')
    require(source.read_bytes() == payload and sha256(source.read_bytes()).hexdigest() == source_hash
            and current_studio_result(service, studio_results(service.get(job)), 0) == row
            and not list(agent.iterdir()), 'The original goal or reviewed draft changed.')
    checkpoint('CREATIVE_EDITABLE_REOPEN_PASS', {'edited_project_sha256': sha256(saved.read_bytes()).hexdigest(),
               'creative_planning': 'PASS', 'manual_render': 'NOT_RUN', 'direct_render': 'NOT_RUN',
               'listening': 'NOT_RUN', 'native_keyboard': 'NOT_RUN', 'NVDA': 'NOT_RUN'})
