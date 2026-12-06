"""Opt-in RES-06 handoff for a registered local OmniVoice or OpenVoice profile.

Use an isolated RES-01 test library, never the owner's everyday library.
No model download, external service, upload or native GUI test.
Both engine routes remain isolated noncommercial diagnostics; distribution rights
for the actual model, carriers, dependencies and reference are separate.
Default: labelled synthetic JSON. Optional: one approved local model request.
Only an exact synthetic fixture is eligible for the automated test handoff.
--execute-render is explicit; human review and listening remain separate.
"""
import argparse
import json
import os
import re
from pathlib import Path

from res01_omnivoice_acceptance import (
    CASES, clean_source, require, script_for as voice_script_for, sha, verify_render,
    verify_requested_timeline,
)

BUDGET = 512 * 1024**2


def script_for(voice, languages, *, edited=False, extended=False):
    """Use the shared fixture with the quoted role ID required by the LLM prompt."""
    source = voice_script_for(voice, languages, edited=edited, extended=extended)
    return source.replace(f'voice={voice} language=', f'voice="{voice}" language=', 1)


def fixture_instruction(original):
    """Request exact transfer, not rewriting or inventing a new scene."""
    # A model can copy every visible character but omit the terminal LF.
    # Give the JSON suffix and decoded length explicitly; never repair its response.
    ending = (' The closing quote of arguments.text must immediately follow the '
              'JSON escape \\n (U+000A), not the final spoken character.'
              if original.endswith('\n') else '')
    return ('Create one editable Audio Studio draft using audio.plan. '
            'Set arguments.input_kind to "script" and arguments.text to the decoded '
            'JSON string below. The supplied Studio script already contains its exact '
            'output, role, quoted voice ID, chapter and language directives. '
            'Copy it character for character, including any final newline. '
            'Do not reconstruct, reformat, translate or add directives. '
            'Do not add voice_ids or language: the named role declares both. '
            'Do not render or add steps. The only required arguments are text and '
            'input_kind; title is optional. '
            f'The decoded arguments.text must contain exactly {len(original)} Unicode code points.'
            + ending + ' Exact script JSON: '
            + json.dumps(original, ensure_ascii=False))


def validate_exact_fixture(reviewed, scope, original, voice, languages):
    """Test oracle only: reject any unexpected model operation before submission."""
    from carr_library.assistant import Plan

    require(isinstance(reviewed, Plan) and reviewed.scope == scope
            and len(reviewed.steps) == 1 and reviewed.steps[0].tool == 'audio.plan',
            'Expected one editable audio.plan in the selected scope.')
    args = reviewed.steps[0].arguments
    require(set(args) <= {'text', 'input_kind', 'title', 'voice_ids', 'language'},
            'Model supplied unsupported fixture arguments.')
    require(args.get('input_kind') == 'script', 'Model changed the fixture input kind.')
    actual = args.get('text')
    require(isinstance(actual, str), 'Model did not return fixture text.')
    if actual != original:
        # Keep the mismatch diagnosable without logging model text, voice IDs
        # or other content. The exact equality gate remains unchanged.
        first = next((i for i, (a, b) in enumerate(zip(original, actual)) if a != b),
                     min(len(original), len(actual)))
        raise ValueError(f'Model changed the exact fixture: first differing character '
                         f'{first}; expected length {len(original)}, got {len(actual)}; '
                         f'final newline present: {actual.endswith(chr(10))}.')
    require(args.get('voice_ids', [voice]) == [voice]
            and args.get('language', languages[0]) == languages[0],
            'Model substituted the selected voice or default language.')
    return reviewed


def validate_fixture_plan(plan, voice, languages, *, expected_title, edited=False):
    """Independently bind the parsed draft to the authorized dry fixture."""
    from carr_library.audio.models import Line

    require(plan.original_script == script_for(voice, languages, edited=edited)
            and plan.input_kind == 'script' and plan.output_format == 'mp3'
            and plan.sample_rate == 24000 and plan.export_stems is True
            and plan.title == expected_title and plan.disk_budget_bytes == BUDGET,
            'Typed plan changed the fixture source or output settings.')
    require(len(plan.roles) == 1 and len(plan.scenes) == 2,
            'Typed plan changed the fixture roles or scenes.')
    role = plan.roles[0]
    require(role.name == 'Narrator' and role.voice == voice and role.language == languages[0]
            and (role.pan, role.rate, role.pitch, role.volume) == (0, 0, 0, 1)
            and not role.effects and not plan.master_effects and plan.master_mix == 1
            and not plan.markers, 'Typed plan changed the fixture voice or processing.')
    expected = (CASES[languages[0]][0], CASES[languages[1]][int(edited)])
    for scene, language, spoken, title in zip(plan.scenes, (None, languages[1]), expected,
            ('First chapter', 'Second chapter'), strict=True):
        require(scene.title == title and len(scene.events) == 1 and not scene.clips
                and scene.music is None and scene.minimum_duration == 0,
                'Typed plan changed the dry fixture scene.')
        line = scene.events[0]
        require(isinstance(line, Line) and line.role == role.name and line.text == spoken
                and line.language == language and not line.literal
                and line.selected_take is None and line.delivery is None,
                'Typed plan changed the fixture dialogue, language or delivery.')
    return plan


def review_local_fixture(service, scope, original, voice, languages, profile_id):
    """Use the ordinary loopback gateway, never a fixture response or fallback."""
    from uuid import uuid4
    from carr_library.assistant.llm import local_plan_request, propose_local_plan
    from carr_library.providers import BudgetLedger, JobApproval, ProfileStore, ProviderGateway

    store = ProfileStore(service.app.root / 'api-connections.json')
    profile = next((p for p in store.profiles() if p.id == profile_id), None)
    require(profile is not None and profile.local and profile.provider == 'openai-compatible'
            and profile.capabilities == ('llm',) and profile.credential_ref is None,
            'Select an existing credential-free local LLM profile in the isolated library.')
    instruction = fixture_instruction(original)
    request_hash = local_plan_request(instruction).fingerprint(profile)
    identity = uuid4().hex
    ledger = BudgetLedger(service.app.root / 'api-operations.sqlite')
    approval = JobApproval(identity, profile.fingerprint, (request_hash,), allow_loopback=True)
    before = service.store.identities()
    reviewed = propose_local_plan(service, ProviderGateway(ledger), profile, instruction, scope,
                                  approval=approval, operation_id=identity, profile_store=store)
    require(service.store.identities() == before, 'Local proposal created an assistant job.')
    validate_exact_fixture(reviewed, scope, original, voice, languages)
    rows = ledger.report(identity)
    require(len(rows) == 1 and rows[0]['state'] == 'complete'
            and rows[0]['estimate_micros'] == 0 and rows[0]['request_hash'] == request_hash
            and re.fullmatch(r'[0-9a-f]{64}', rows[0]['output_sha256'] or ''),
            'Local model receipt is incomplete.')
    return reviewed, {'proposal': 'LOCAL_ENDPOINT', 'model_planning': 'ENDPOINT_PASS',
                      'selected_model': profile.model, 'model_profile_fingerprint': profile.fingerprint,
                      'model_request_sha256': request_hash, 'model_response_sha256': rows[0]['output_sha256'],
                      'model_runtime_identity': 'NOT_VERIFIED', 'model_generation_parameters': 'NOT_VERIFIED',
                      'model_call_count': 1, 'model_estimate_micros': 0}


def prepare_handoff(app, registry, ffmpeg, voice, languages, output, *,
                    local_model_profile=None, proposal_receipt=None):
    from carr_library.assistant import AssistantService, Scope
    from carr_library.assistant.llm import parse_local_proposal
    from carr_library.assistant.production import LocalProduction
    from carr_library.assistant.studio_handoff import current_studio_result, studio_results
    from carr_library.audio.models import ProductionPlan
    from carr_library.ui.audio_studio import StudioController

    languages = tuple(languages)
    require(len(languages) == 2 and len(set(languages)) == 2
            and set(languages) <= CASES.keys(), 'Choose two different fixture languages.')
    require(re.fullmatch(r'local-[a-f0-9]{32}:voice', voice), 'Choose an exact local profile voice.')
    manual, agent = output / 'studio', output / 'agent'
    manual.mkdir()
    agent.mkdir()
    original = script_for(voice, languages)
    edited = script_for(voice, languages, edited=True)
    source = output / 'synthetic-source.txt'
    source.write_text(original, encoding='utf-8')
    source_sha = sha(source)
    producer = LocalProduction(app.root, registry=registry, ffmpeg=ffmpeg)
    service = AssistantService(app, production=producer)
    scope = Scope(output_root=agent, max_bytes=BUDGET)
    before = service.store.identities()
    proposal = {'schema': 'carr-assistant-plan/1',
                'summary': 'Synthetic local profile handoff; not LLM inference',
                'steps': [{'tool': 'audio.plan',
                           'arguments': {'text': original, 'input_kind': 'script',
                                         'title': 'Local profile handoff'}}]}
    wire = json.dumps(proposal, ensure_ascii=False)
    if local_model_profile is None:
        reviewed = service.review(parse_local_proposal(wire, scope))
        receipt = {'proposal': 'SYNTHETIC_JSON', 'model_planning': 'NOT_RUN'}
    else:
        reviewed, receipt = review_local_fixture(
            service, scope, original, voice, languages, local_model_profile)
    # This fixture is preauthorized by the test operator, not by the model.
    # A declined review creates no job. Re-review the same plan, not a second model call.
    require(service.store.identities() == before and not list(agent.iterdir())
            and not list(manual.iterdir()), 'Review performed an operation.')
    reviewed = service.review(reviewed)
    validate_exact_fixture(reviewed, scope, original, voice, languages)
    if proposal_receipt is not None:
        proposal_receipt.update(receipt)
    require(service.store.identities() == before, 'Second review submitted a job.')
    job = service.submit(reviewed)
    report = service.run(job)
    require(report.status == 'complete', report.message)
    row = current_studio_result(service, studio_results(service.get(job)), 0)
    require(row['rendered'] is False and not list(agent.iterdir())
            and not list(manual.iterdir()), 'Plan handoff rendered audio.')
    # Bind metadata to the reviewed operation, not the returned production plan.
    expected_title = reviewed.steps[0].arguments.get('title', 'Assistant narration')
    plan = validate_fixture_plan(ProductionPlan.from_dict(row['production_plan']), voice, languages,
                                 expected_title=expected_title)
    studio = StudioController.from_production_plan(
        app.root, plan, studio_defaults=row.get('studio_defaults'))
    require(studio.plan() == plan and studio.script == original, 'Studio changed the reviewed plan.')
    studio.configure(output_dir=manual, ffmpeg=ffmpeg)
    require(studio.edit_script(edited), 'Studio rejected the explicit edit.')
    saved = studio.save(output / 'project.json')
    saved_sha = sha(saved)
    reopened = StudioController(private_root=app.root, registry=registry, ffmpeg=ffmpeg).open(saved)
    edited_plan = validate_fixture_plan(reopened.plan(), voice, languages,
                                        expected_title=expected_title, edited=True)
    require(edited_plan == studio.plan() and reopened.result is None, 'Reopen changed the edited plan.')
    require(edited_plan.original_script == edited and sha(source) == source_sha,
            'Edited or original source changed.')
    require(current_studio_result(service, studio_results(service.get(job)), 0) == row,
            'Studio edit mutated the original proposal.')
    return reopened, service, scope, job, row, source, source_sha, saved, saved_sha


def verify_direct_receipt(actual, scope, plan):
    """Independently bind the assistant journal to the shared renderer receipt."""
    from math import isfinite
    from carr_library.audio.jobs import verified_reader
    from carr_library.audio.models import digest

    raw = Path(actual['output'])
    master = raw.resolve(strict=True)
    require(not raw.is_symlink() and raw == master and master.is_file()
            and master.is_relative_to(scope.output_root.resolve(strict=True))
            and master.name == 'master.mp3',
            'Direct output escaped its approved destination or changed format.')
    with verified_reader(master.parent / 'complete.json') as stream:
        manifest = json.load(stream)
    duration, marker_duration = actual['duration_seconds'], manifest['duration_seconds']
    try:
        duration_ok = (type(duration) in (float, int) and isfinite(duration) and duration > 0
                       and type(marker_duration) in (float, int) and duration == marker_duration)
    except OverflowError:
        duration_ok = False
    require(duration_ok, 'Direct job and shared renderer disagree on duration.')
    require(manifest['status'] == 'complete' and manifest['output_name'] == master.name
            and actual['run_key'] == manifest['run_key']
            and actual['input_kind'] == manifest['input_kind'] == plan.input_kind
            and actual['source_sha256'] == manifest['source_sha256'] == plan.source_sha256
            and manifest['plan_sha256'] == digest(plan.to_dict()),
            'Direct job and shared renderer disagree on reviewed plan or output identity.')
    files, artifacts = manifest['files'], actual['artifacts']
    require(isinstance(files, list) and isinstance(artifacts, list) and bool(files)
            and all(isinstance(item, dict) and type(item.get('size')) is int
                    and item['size'] > 0 for item in files + artifacts),
            'Invalid direct renderer receipt inventory.')
    expected = {(str(master.parent / item['name']), item['size'], item['sha256'])
                for item in files}
    observed = {(item['path'], item['size'], item['sha256']) for item in artifacts}
    require(expected == observed and len(expected) == len(artifacts) == len(files),
            'Direct job did not retain the complete renderer receipt.')
    return {**manifest, 'output': str(master)}



def verify_direct_job_receipt(actual, scope, plan, job_id):
    """Bind the receipt to this submitted one-step job, not another render."""
    from uuid import NAMESPACE_URL, uuid5

    require(isinstance(job_id, str) and re.fullmatch(r'[0-9a-f]{32}', job_id),
            'Direct job has no valid submitted identity.')
    operation = uuid5(NAMESPACE_URL, 'carr-assistant:' + job_id + ':0').hex
    require(isinstance(actual, dict) and actual.get('operation_id') == operation,
            'Direct job receipt belongs to a different operation.')
    key = actual.get('run_key')
    require(isinstance(key, str) and re.fullmatch(r'[0-9a-f]{64}', key),
            'Direct job has no valid renderer run key.')
    expected = (scope.output_root.resolve(strict=True) / ('audio-' + operation)
                / 'renders' / key / 'master.mp3')
    raw = actual.get('output')
    require(isinstance(raw, str) and Path(raw) == expected,
            'Direct job output is not in its exact operation and run directory.')
    return verify_direct_receipt(actual, scope, plan)


def verify_profile_identity(result, expected):
    """The renderer retains the registry cache identity, not a generic voice key."""
    require(isinstance(expected, dict) and bool(expected),
            'Selected profile has no verified identity.')
    identities = result.get('engines')
    require(isinstance(identities, dict) and identities == {'Narrator': expected},
            'Rendered profile identity differs from the selected registry.')


def render_checked(handoff, voice, languages):
    from carr_library.assistant import Plan, Step
    from carr_library.assistant.studio_handoff import current_studio_result, studio_results
    studio, service, scope, job, row, source, source_sha, saved, saved_sha = handoff
    # The retained result was already independently bound to the reviewed title.
    plan = validate_fixture_plan(studio.plan(), voice, languages,
                                 expected_title=row['production_plan']['title'], edited=True)
    require(studio.output_dir is not None and not list(studio.output_dir.iterdir())
            and not list(scope.output_root.iterdir()), 'Render destinations are not empty.')
    try:
        studio.render(cancelled=lambda: True)
    except InterruptedError:
        pass
    else:
        raise ValueError('Cancelled render completed.')
    require(studio.result is None and not list(scope.output_root.iterdir())
            and not list(studio.output_dir.iterdir()), 'Cancellation published output.')
    require(sha(source) == source_sha and sha(saved) == saved_sha
            and current_studio_result(service, studio_results(service.get(job)), 0) == row,
            'Cancellation mutated the source, saved project or approved proposal.')
    expected_identity = dict(studio.registry.cache_identity(voice))
    require(bool(expected_identity), 'Selected profile has no verified identity.')
    result = studio.render()
    expected = [CASES[languages[0]][0], CASES[languages[1]][1]]
    stem_label = 'Narrator (pre-master)' if plan.render_schema_version >= 3 else 'Narrator'
    verify_render(result, expected, stem_label=stem_label)
    verify_requested_timeline(result, plan)
    verify_profile_identity(result, expected_identity)
    before = service.store.identities()
    direct = service.review(Plan(scope, (Step('audio.produce', {'script': plan.to_dict()}),)))
    typed = service.production.plan(dict(direct.steps[0].arguments), max_bytes=scope.max_bytes)
    require(typed == plan and service.store.identities() == before
            and not list(scope.output_root.iterdir()), 'Direct review changed or executed the typed plan.')
    direct_job = service.submit(direct)
    require(not list(scope.output_root.iterdir()), 'Direct submission rendered audio.')
    direct_report = service.run(direct_job)
    require(direct_report.status == 'complete' and direct_report.completed == direct_report.total == 1
            and len(direct_report.results) == 1, 'Direct production failed: ' + direct_report.message)
    actual = direct_report.results[0]
    direct_result = verify_direct_job_receipt(actual, scope, plan, direct_job)
    verify_render(direct_result, expected, stem_label=stem_label)
    verify_requested_timeline(direct_result, plan)
    persisted = service.get(direct_job)
    require(persisted.status == 'complete' and persisted.results == direct_report.results,
            'Direct completed receipt did not survive reopen.')
    require(actual['source_sha256'] == result['source_sha256'] == plan.source_sha256,
            'Typed and manual production source identities differ.')
    verify_profile_identity(direct_result, expected_identity)
    require(studio.registry.cache_identity(voice) == expected_identity,
            'Selected profile identity changed during production.')
    require(sha(source) == source_sha and sha(saved) == saved_sha
            and current_studio_result(service, studio_results(service.get(job)), 0) == row,
            'Rendering mutated the source, saved project or approved proposal.')
    # Neural synthesis can be stochastic; do not demand identical waveform bytes.
    return {'handoff': 'PASS', 'cancelled_render': 'PASS', 'manual_render': 'PASS',
            'direct_render': 'PASS', 'profile_identity_parity': 'PASS',
            'source_identity_parity': 'PASS', 'manual_frames': result['frames'],
            'direct_frames': direct_result['frames'], 'journal_receipt_parity': 'PASS',
            'waveform_parity': 'NOT_REQUIRED'}



def admit_handoff_paths(library, ffmpeg, output, repo):
    """Admit explicit local paths before resolving aliases or opening a profile."""
    from carr_library.audio.jobs import checked_directory, regular_file
    from carr_library.audio.model_manifest import local_path

    private = local_path(library)
    binary = local_path(ffmpeg)
    output = local_path(output, must_exist=False)
    require(private.is_dir() and binary.is_file() and not output.exists()
            and not output.is_relative_to(private) and not private.is_relative_to(output)
            and not private.is_relative_to(repo) and not repo.is_relative_to(private)
            and not output.is_relative_to(repo)
            and not repo.is_relative_to(output), 'Choose a new isolated local output outside the checkout and library.')
    # Also reject mapped network drives via the shared audio directory boundary.
    # No directory is created and no model/profile content is opened here.
    checked_directory(private)
    regular_file(binary)
    checked_directory(output.parent)
    return private, binary, output

def select_registered_voice(private, binary, profile_id, engine_name, languages):
    """Select one concrete named engine; never let a carrier become the narrator."""
    from carr_library.audio.engines import VoiceRegistry
    from carr_library.audio.kx47_omnivoice import ENGINE as OMNI, OmniVoiceEngine
    from carr_library.audio.kx47_named_voice import ENGINE as OPEN, NamedOpenVoiceEngine
    from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry

    require(engine_name in (OMNI, OPEN), 'Choose a supported registered cloning engine.')
    require(isinstance(profile_id, str) and re.fullmatch(r'[0-9a-f]{32}', profile_id),
            'Choose an exact registered profile identity.')
    store = EngineProfileStore(private)
    profile = store.snapshot().profile(profile_id)
    require(profile.id == profile_id and profile.enabled is True and profile.engine == engine_name,
            'Choose an enabled reviewed profile for the selected cloning engine.')
    engine_id = 'local-' + profile_id
    voice_id = engine_id + ':voice'
    if engine_name == OMNI:
        engine = OmniVoiceEngine(store, profile)
    else:
        # Reuse the normal carrier discovery and the named OpenVoice adapter.
        # The outer production registry must expose only this named clone.
        configured = configured_voice_registry(private, ffmpeg=binary)
        engine = configured.engines.get(engine_id)
        require(isinstance(engine, NamedOpenVoiceEngine),
                'The selected OpenVoice registration is not available.')
    require(engine.id == engine_id and engine.voice_id == voice_id and engine.profile_id == profile_id,
            'The selected cloning engine changed its voice identity.')
    registry = VoiceRegistry([engine])
    voices = registry.voices(refresh=True)
    require(len(voices) == 1 and voices[0].id == voice_id and voices[0].available is True
            and set(languages) <= set(voices[0].languages), 'Profile does not declare both languages.')
    identity = registry.cache_identity(voice_id)
    require(isinstance(identity, dict) and identity.get('engine') == engine_name
            and identity.get('local_profile_id') == profile_id
            and identity.get('manifest_sha256') == profile.manifest_sha256,
            'The selected cloning profile changed during admission.')
    return profile, registry, voice_id, identity


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('library', 'ffmpeg', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--profile', required=True, help='Exact registered profile ID in the isolated library')
    parser.add_argument('--voice-engine', choices=('kx47-omnivoice', 'kx47-openvoice'),
                        default='kx47-omnivoice', help='Exact registered cloning engine; default preserves OmniVoice')
    parser.add_argument('--languages', nargs=2, choices=tuple(CASES), default=('uk', 'en'))
    parser.add_argument('--reference-language', required=True)
    for name in ('isolated-library', 'authorized', 'personal-noncommercial',
                 'reference-is-monolingual', 'execute-render'):
        parser.add_argument('--' + name, action='store_true')
    parser.add_argument('--local-model-profile', help='Saved credential-free local LLM profile ID')
    parser.add_argument('--authorize-local-proposal', action='store_true',
                        help='Permit one zero-cost loopback request containing the synthetic script and local voice ID')
    args = parser.parse_args()
    require(bool(args.local_model_profile) == args.authorize_local_proposal,
            'Select a local model and explicitly authorize its one request together.')
    require(os.name == 'nt', 'Use the reviewed local Windows cloning runtime.')
    require(args.isolated_library and args.authorized and args.personal_noncommercial
            and args.reference_is_monolingual, 'Explicit isolated-library, consent and terms attestations required.')
    require(re.fullmatch(r'[a-z]{2,3}(?:-[a-z0-9]{2,8})*', args.reference_language)
            and len(set(args.languages)) == 2
            and any(lang != args.reference_language for lang in args.languages),
            'Choose two target languages, at least one absent from the reference.')
    from carr_library.application import LibraryApp

    repo = Path(__file__).resolve().parents[2]
    import carr_library
    require(Path(carr_library.__file__).resolve().is_relative_to(repo / 'carr-library' / 'src'),
            'Use the exact source checkout.')
    source_sha = clean_source(repo)
    private, binary, output = admit_handoff_paths(args.library, args.ffmpeg, args.output, repo)
    profile, registry, voice_id, initial_identity = select_registered_voice(
        private, binary, args.profile, args.voice_engine, args.languages)
    binary_sha = sha(binary)
    output.mkdir()
    proposal_receipt = {}
    handoff = prepare_handoff(LibraryApp(private), registry, binary, voice_id, args.languages, output,
                              local_model_profile=args.local_model_profile, proposal_receipt=proposal_receipt)
    receipt = {'source_sha': source_sha, 'engine': args.voice_engine, 'profile_manifest_sha256': profile.manifest_sha256,
               'ffmpeg_sha256': binary_sha, 'target_languages': args.languages, 'reference_language': args.reference_language,
               **proposal_receipt, 'handoff': 'PASS', 'human_review': 'NOT_RUN',
               'manual_render': 'NOT_RUN', 'direct_render': 'NOT_RUN', 'listening': 'NOT_RUN',
               'native_keyboard': 'NOT_RUN', 'NVDA': 'NOT_RUN', 'distribution_clearance': 'NOT_RUN'}
    if args.execute_render:
        receipt.update(render_checked(handoff, voice_id, args.languages))
    require(registry.cache_identity(voice_id) == initial_identity
            and sha(binary) == binary_sha and clean_source(repo) == source_sha, 'Runtime or checkout changed.')
    with (output / 'acceptance.json').open('x', encoding='utf-8') as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print('PASS: local typed handoff. Receipt:', output / 'acceptance.json')


if __name__ == '__main__':
    main()
