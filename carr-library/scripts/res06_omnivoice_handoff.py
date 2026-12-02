"""Opt-in RES-06 handoff for a previously registered local OmniVoice profile.

Use an isolated RES-01 test library, never the owner's everyday library.
No model download, LLM inference, network service, upload or native GUI test.
The proposal is a labelled synthetic JSON fixture; --execute-render is explicit.
"""
import argparse
import json
import os
import re
from pathlib import Path

from res01_omnivoice_acceptance import (
    CASES, clean_source, require, script_for, sha, verify_render,
    verify_requested_timeline,
)

BUDGET = 512 * 1024**2


def prepare_handoff(app, registry, ffmpeg, voice, languages, output):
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
    reviewed = service.review(parse_local_proposal(wire, scope))
    # Refusal is represented by discarding this review without submitting it.
    require(service.store.identities() == before and not list(agent.iterdir())
            and not list(manual.iterdir()), 'Review performed an operation.')
    reviewed = service.review(parse_local_proposal(wire, scope))
    require(service.store.identities() == before, 'Second review submitted a job.')
    job = service.submit(reviewed)
    report = service.run(job)
    require(report.status == 'complete', report.message)
    row = current_studio_result(service, studio_results(service.get(job)), 0)
    require(row['rendered'] is False and not list(agent.iterdir())
            and not list(manual.iterdir()), 'Plan handoff rendered audio.')
    plan = ProductionPlan.from_dict(row['production_plan'])
    studio = StudioController.from_production_plan(
        app.root, plan, studio_defaults=row.get('studio_defaults'))
    require(studio.plan() == plan and studio.script == original, 'Studio changed the reviewed plan.')
    studio.configure(output_dir=manual, ffmpeg=ffmpeg)
    require(studio.edit_script(edited), 'Studio rejected the explicit edit.')
    saved = studio.save(output / 'project.json')
    saved_sha = sha(saved)
    reopened = StudioController(private_root=app.root, registry=registry, ffmpeg=ffmpeg).open(saved)
    edited_plan = reopened.plan()
    require(edited_plan == studio.plan() and reopened.result is None, 'Reopen changed the edited plan.')
    require(edited_plan.original_script == edited and sha(source) == source_sha,
            'Edited or original source changed.')
    require(current_studio_result(service, studio_results(service.get(job)), 0) == row,
            'Studio edit mutated the original proposal.')
    return reopened, service, scope, job, row, source, source_sha, saved, saved_sha


def render_checked(handoff, voice, languages):
    from carr_library.assistant import Plan, Step
    from carr_library.assistant.studio_handoff import current_studio_result, studio_results
    studio, service, scope, job, row, source, source_sha, saved, saved_sha = handoff
    plan = studio.plan()
    try:
        studio.render(cancelled=lambda: True)
    except InterruptedError:
        pass
    else:
        raise ValueError('Cancelled render completed.')
    require(studio.result is None and not list(scope.output_root.iterdir()), 'Cancellation published output.')
    result = studio.render()
    expected = [CASES[languages[0]][0], CASES[languages[1]][1]]
    stem_label = 'Narrator (pre-master)' if plan.render_schema_version >= 3 else 'Narrator'
    verify_render(result, expected, stem_label=stem_label)
    verify_requested_timeline(result, plan)
    require(result['engines']['Narrator']['voice'] == voice, 'Studio rendered a different profile.')
    direct = service.review(Plan(scope, (Step('audio.produce', {'script': plan.to_dict()}),)))
    require(not list(scope.output_root.iterdir()), 'Direct review rendered audio.')
    direct_report = service.run(service.submit(direct))
    require(direct_report.status == 'complete', direct_report.message)
    actual = direct_report.results[0]
    master = Path(actual['output'])
    manifest = json.loads((master.parent / 'complete.json').read_text(encoding='utf-8'))
    direct_result = {**manifest, 'output': str(master)}
    verify_render(direct_result, expected, stem_label=stem_label)
    verify_requested_timeline(direct_result, plan)
    require(actual['source_sha256'] == result['source_sha256'] == plan.source_sha256,
            'Typed and manual production source identities differ.')
    require(manifest['engines']['Narrator'] == result['engines']['Narrator'],
            'Typed and manual production selected different profile identities.')
    require(sha(source) == source_sha and sha(saved) == saved_sha
            and current_studio_result(service, studio_results(service.get(job)), 0) == row,
            'Rendering mutated the source, saved project or approved proposal.')
    # Neural synthesis can be stochastic; do not demand identical waveform bytes.
    return {'handoff': 'PASS', 'cancelled_render': 'PASS', 'manual_render': 'PASS',
            'direct_render': 'PASS', 'profile_identity_parity': 'PASS',
            'source_identity_parity': 'PASS', 'manual_frames': result['frames'],
            'direct_frames': manifest['frames'], 'waveform_parity': 'NOT_REQUIRED'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('library', 'ffmpeg', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--profile', required=True, help='Exact registered profile ID in the isolated library')
    parser.add_argument('--languages', nargs=2, choices=tuple(CASES), default=('uk', 'en'))
    parser.add_argument('--reference-language', required=True)
    for name in ('isolated-library', 'authorized', 'personal-noncommercial',
                 'reference-is-monolingual', 'execute-render'):
        parser.add_argument('--' + name, action='store_true')
    args = parser.parse_args()
    require(os.name == 'nt', 'Use the reviewed local Windows OmniVoice runtime.')
    require(args.isolated_library and args.authorized and args.personal_noncommercial
            and args.reference_is_monolingual, 'Explicit isolated-library, consent and terms attestations required.')
    require(re.fullmatch(r'[a-z]{2,3}(?:-[a-z0-9]{2,8})*', args.reference_language)
            and len(set(args.languages)) == 2
            and any(lang != args.reference_language for lang in args.languages),
            'Choose two target languages, at least one absent from the reference.')
    from carr_library.application import LibraryApp
    from carr_library.audio.engines import VoiceRegistry
    from carr_library.audio.kx47_omnivoice import ENGINE, OmniVoiceEngine
    from carr_library.runtime_settings import EngineProfileStore

    repo = Path(__file__).resolve().parents[2]
    import carr_library
    require(Path(carr_library.__file__).resolve().is_relative_to(repo / 'carr-library' / 'src'),
            'Use the exact source checkout.')
    source_sha = clean_source(repo)
    require(all(not str(p).startswith(('\\\\', '//')) for p in (args.library, args.ffmpeg, args.output)),
            'Network paths are not permitted.')
    private, binary, output = args.library.resolve(strict=True), args.ffmpeg.resolve(strict=True), args.output.resolve()
    require(private.is_dir() and binary.is_file() and not output.exists()
            and not output.is_relative_to(private) and not private.is_relative_to(output)
            and not private.is_relative_to(repo) and not repo.is_relative_to(private)
            and not output.is_relative_to(repo)
            and not repo.is_relative_to(output), 'Choose a new isolated local output outside the checkout and library.')
    store = EngineProfileStore(private)
    profile = store.snapshot().profile(args.profile)
    require(profile.enabled and profile.engine == ENGINE, 'Choose an enabled reviewed OmniVoice profile.')
    engine = OmniVoiceEngine(store, profile)
    registry = VoiceRegistry([engine])  # No fallback to a different engine or voice.
    voices = registry.voices(refresh=True)
    require(len(voices) == 1 and voices[0].id == engine.voice_id
            and set(args.languages) <= set(voices[0].languages), 'Profile does not declare both languages.')
    initial_identity = registry.cache_identity(engine.voice_id)
    binary_sha = sha(binary)
    output.mkdir()
    handoff = prepare_handoff(LibraryApp(private), registry, binary, engine.voice_id, args.languages, output)
    receipt = {'source_sha': source_sha, 'engine': ENGINE, 'profile_manifest_sha256': profile.manifest_sha256,
               'ffmpeg_sha256': binary_sha, 'target_languages': args.languages, 'reference_language': args.reference_language,
               'proposal': 'SYNTHETIC_JSON', 'model_planning': 'NOT_RUN', 'handoff': 'PASS',
               'manual_render': 'NOT_RUN', 'direct_render': 'NOT_RUN', 'listening': 'NOT_RUN',
               'native_keyboard': 'NOT_RUN', 'NVDA': 'NOT_RUN', 'distribution_clearance': 'NOT_RUN'}
    if args.execute_render:
        receipt.update(render_checked(handoff, engine.voice_id, args.languages))
    require(registry.cache_identity(engine.voice_id) == initial_identity
            and sha(binary) == binary_sha and clean_source(repo) == source_sha, 'Runtime or checkout changed.')
    with (output / 'acceptance.json').open('x', encoding='utf-8') as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print('PASS: local typed handoff. Receipt:', output / 'acceptance.json')


if __name__ == '__main__':
    main()
