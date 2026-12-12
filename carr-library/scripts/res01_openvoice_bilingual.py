"""Opt-in source-host OpenVoice en/uk scene probe; local reviewed assets only."""
import argparse
import json
from pathlib import Path
import time


PROGRAMME_TITLE = 'OpenVoice bilingual probe'


def choose_carrier(rows, profile_id, language, *, speaker_id=None, manifest_sha256=None):
    """Select an explicit speaker, or require an unambiguous single carrier."""
    engine = 'local-' + profile_id
    candidates = [row for row in rows if row.engine == engine
                  and row.id.startswith(engine + ':') and row.available
                  and any(code.casefold().replace('_', '-').split('-')[0] == language
                          for code in row.languages)]
    if speaker_id is not None:
        if type(speaker_id) is not int or not 0 <= speaker_id < 4096:
            raise ValueError(f'Invalid explicit Piper speaker ID for {language}.')
        if (type(manifest_sha256) is not str or len(manifest_sha256) != 64
                or any(c not in '0123456789abcdef' for c in manifest_sha256)):
            raise ValueError('An exact reviewed Piper manifest digest is required.')
        expected = f'{engine}:{manifest_sha256[:24]}:speaker:{speaker_id}'
        candidates = [row for row in candidates if row.id == expected]
        if len(candidates) != 1:
            raise ValueError(f'Explicit Piper speaker {speaker_id} is unavailable for {language}.')
    elif len(candidates) != 1:
        raise ValueError(f'Choose a reviewed single-voice Piper pack for {language}, or specify --piper-{language}-speaker.')
    return candidates[0].id


def run(args):
    from res01_omnivoice_acceptance import (CASES, CountingRegistry, clean_source,
        measure_scene_signal, require, script_for, sha, verify_scene_render)
    from carr_library.audio import kx47_named_voice as named
    from carr_library.audio import kx47_voice_profile as direct
    from carr_library.audio.model_manifest import LocalModelManifest, local_path
    from carr_library.audio.production import render_project, speech_segments
    from carr_library.operations import ResourceBroker
    from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry
    from carr_library.ui.audio_studio import StudioController

    require(args.authorized and args.reference_is_monolingual and args.personal_noncommercial,
            'Explicit reference consent, source language and model terms are required.')
    require(args.reference_language in ('en', 'uk'), 'Choose en or uk as the monolingual reference language.')
    languages = ('en', 'uk') if args.reference_language == 'en' else ('uk', 'en')
    repo = Path(__file__).resolve().parents[2]
    require(Path(named.__file__).resolve().is_relative_to(repo / 'carr-library' / 'src'),
            'Use the source package from this checkout, not an installed copy.')
    source_sha = clean_source(repo)
    toolkit, reference, ffmpeg = (local_path(path) for path in (args.toolkit, args.reference, args.ffmpeg))
    piper = {lang: local_path(getattr(args, 'piper_' + lang)) for lang in languages}
    require(len(set(piper.values())) == 2, 'Choose two distinct reviewed Piper manifests.')
    manifests = {lang: LocalModelManifest.load(path, engine='piper') for lang, path in piper.items()}
    requested_speakers = {lang: getattr(args, 'piper_' + lang + '_speaker', None) for lang in languages}
    for lang, speaker in requested_speakers.items():
        if speaker is not None:
            require(type(speaker) is int and 0 <= speaker < 4096,
                    f'Invalid explicit Piper speaker ID for {lang}.')
            require(speaker in manifests[lang].settings.get('speaker_ids', ()),
                    f'Explicit Piper speaker {speaker} is not admitted by the reviewed {lang} manifest.')
    output = local_path(args.output, must_exist=False)
    protected = [repo, toolkit, reference.parent, ffmpeg.parent, *(m.root for m in manifests.values())]
    require(not any(output.is_relative_to(path) or path.is_relative_to(output) for path in protected),
            'Choose a new private output folder separate from checkout and input installations.')
    require(reference.suffix.casefold() == '.wav' and reference.is_file(), 'Choose a local WAV.')
    require(0 < reference.stat().st_size <= 64 * 1024**2, 'Reference exceeds the 64 MiB probe budget.')
    reference_sha, ffmpeg_sha = sha(reference), sha(ffmpeg)
    # Use the existing reviewed PCM/container admission, not a second decoder.
    geometry = direct._read_wav(reference, minimum=3, maximum=30, fingerprint=True)
    runtime = direct.openvoice_transfer_identity(toolkit)
    require(sha(reference) == reference_sha, 'Reference changed during admission.')
    output.mkdir(exist_ok=False)
    snapshot = output / 'reference.wav'
    _, copied_sha = direct._copy_input(reference, snapshot, maximum=64 * 1024**2, cancelled=lambda: False)
    require(copied_sha == reference_sha and sha(snapshot) == reference_sha,
            'Private reference snapshot differs from the preflight reference.')
    library, project = output / 'library', output / 'scene'
    library.mkdir(); project.mkdir(); (project / 'assets').mkdir()
    store = EngineProfileStore(library)
    profiles = {lang: store.register(piper[lang], name='Probe Piper ' + lang,
        expected_sha256=manifests[lang].manifest_sha256) for lang in languages}
    registry = configured_voice_registry(library, ffmpeg=ffmpeg)
    rows = registry.voices()
    carriers = {lang: choose_carrier(rows, profiles[lang].id, lang,
        speaker_id=requested_speakers[lang], manifest_sha256=manifests[lang].manifest_sha256) for lang in languages}
    carrier_ids = {lang: registry.cache_identity(carriers[lang]) for lang in languages}
    for lang, speaker in requested_speakers.items():
        if speaker is not None:
            identity = carrier_ids[lang]
            require(type(identity.get('speaker_id')) is int and identity['speaker_id'] == speaker
                    and identity.get('manifest_sha256') == manifests[lang].manifest_sha256
                    and identity.get('local_profile_id') == profiles[lang].id,
                    f'Reviewed Piper speaker identity changed for {lang}.')
    require(clean_source(repo) == source_sha and sha(reference) == reference_sha and sha(ffmpeg) == ffmpeg_sha,
            'Source or input changed during preflight.')
    base = dict(source_sha=source_sha, engine=named.ENGINE, reference_language_attested=args.reference_language,
                reference_sha256=reference_sha, reference_pcm_geometry=list(geometry[:4]),
                ffmpeg_sha256=ffmpeg_sha, runtime=runtime,
                carrier_manifest_sha256={lang: manifests[lang].manifest_sha256 for lang in languages},
                carrier_ids=carriers, carrier_identity=carrier_ids,
                carrier_speaker_ids={lang: carrier_ids[lang].get('speaker_id') for lang in languages},
                declared_languages=list(languages))

    def receipt(filename, value):
        with (output / filename).open('x', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write('\n')

    receipt('preflight.json', {**base, 'status': 'PREFLIGHT_PASS', 'rendered_languages': [], 'inference': 'NOT_RUN'})
    if args.preflight_only:
        print('PREFLIGHT_PASS: reviewed installed runtime and carriers; inference NOT_RUN.')
        return
    start = time.monotonic()
    manifest_path, intended = named.prepare_named_voice(None, toolkit, output / 'profile',
        name='OpenVoice bilingual probe', registry=registry, authorized=True, carriers=carriers,
        recordings=[snapshot], return_manifest_sha=True)
    manifest = LocalModelManifest.load(manifest_path, engine=named.ENGINE, expected_sha256=intended)
    require(manifest.settings['runtime'] == runtime and sha(reference) == reference_sha
            and sha(snapshot) == reference_sha,
            'Enrollment differs from the preflight reference or runtime.')
    for lang in languages:
        require(manifest.settings['carriers'][lang] == {'voice': carriers[lang],
                'sha256': named.digest(carrier_ids[lang])}, 'Enrollment carrier differs from preflight.')
    profile = store.register(manifest_path, expected_sha256=intended)
    voice = 'local-' + profile.id + ':voice'

    def reopened():
        current = configured_voice_registry(library, ffmpeg=ffmpeg)
        rows = [row for row in current.voices() if row.id == voice and row.available]
        require(len(rows) == 1 and set(rows[0].languages) == set(languages), 'Profile did not reopen with both languages.')
        return CountingRegistry(current)

    registry = reopened()
    studio = StudioController(private_root=library, ffmpeg=ffmpeg)
    script = script_for(voice, languages, extended=args.extended)
    studio.new(script, title=PROGRAMME_TITLE, input_kind='script')
    saved = studio.save(project / 'project.json')
    studio.open(saved)
    broker = ResourceBroker.for_app(library)

    def render(**kwargs):
        return render_project(studio.plan(), project, engine=registry, ffmpeg=ffmpeg, broker=broker, **kwargs)

    # Reuse the OmniVoice checkpoint contract through the ordinary product renderer.
    from res01_omnivoice_acceptance import cancel_after_first_chapter
    cancel_after_first_chapter(render, registry, project, (voice, languages[0], CASES[languages[0]][0]))
    studio = StudioController(private_root=library, ffmpeg=ffmpeg)
    studio.open(saved)
    registry = reopened()
    expected = [CASES[lang][0] for lang in languages]
    if args.extended:
        expected.append(' '.join(f'{i}. {CASES[languages[1]][0]}' for i in range(1, 41)))
    first = render()
    old = verify_scene_render(first, expected, studio.plan(), ffmpeg, project, expected_title=PROGRAMME_TITLE)
    initial_signal_diagnostics = measure_scene_signal(first)
    calls = [(voice, languages[1], CASES[languages[1]][0])]
    if args.extended:
        calls.extend((voice, languages[1], piece) for piece in speech_segments(expected[2], registry.segment_limit(voice)))
    require(registry.calls == calls, 'Unexpected resumed voice, language or exact segment text.')
    resume_calls = len(registry.calls)
    first_calls = 1 + resume_calls
    studio = StudioController(private_root=library, ffmpeg=ffmpeg)
    studio.open(saved)
    registry = reopened()
    studio.edit_script(script_for(voice, languages, edited=True, extended=args.extended))
    studio.save(); studio.open(saved)
    expected[1] = CASES[languages[1]][1]
    second = render()
    new = verify_scene_render(second, expected, studio.plan(), ffmpeg, project, expected_title=PROGRAMME_TITLE)
    require(registry.calls == [(voice, languages[1], expected[1])], 'Edit must synthesize exactly the edited line.')
    require(old[1] != new[1] and all(a == b for i, (a, b) in enumerate(zip(old, new)) if i != 1),
            'Selective PCM reuse failed.')
    replay = render()
    require(verify_scene_render(replay, expected, studio.plan(), ffmpeg, project, expected_title=PROGRAMME_TITLE) == new
            and replay['run_key'] == second['run_key'] and len(registry.calls) == 1,
            'Exact replay did not use the verified completed render.')
    require(studio.draft.source_text == script and clean_source(repo) == source_sha
            and sha(reference) == reference_sha and sha(snapshot) == reference_sha and sha(ffmpeg) == ffmpeg_sha
            and all(registry.cache_identity(carriers[lang]) == carrier_ids[lang] for lang in languages)
            and direct.openvoice_transfer_identity(toolkit) == runtime,
            'Original source or reviewed inputs changed during acceptance.')
    receipt('acceptance.json', {**base, 'status': 'PASS', 'inference': 'EXECUTED',
        'rendered_languages': list(languages), 'profile_manifest_sha256': intended,
        'profile_reopened': True, 'checkpoint_cancelled': True, 'first_chapter_calls': 1,
        'resume_calls': resume_calls, 'first_render_calls': first_calls, 'edited_calls': 1,
        'exact_replay_calls': 0, 'extended': args.extended, 'frames': second['frames'],
        'initial_frames': first['frames'], 'initial_signal_diagnostics': initial_signal_diagnostics,
        'signal_diagnostics': measure_scene_signal(second), 'elapsed_seconds': round(time.monotonic()-start, 3),
        'listening_quality': 'NOT_RUN', 'network_isolation': 'NOT_RUN', 'native_keyboard': 'NOT_RUN',
        'NVDA': 'NOT_RUN', 'LoRA': 'NOT_RUN', 'distribution_clearance': 'NOT_RUN'})
    print('PASS: local OpenVoice bilingual scene and selective rerender; listening and NVDA NOT_RUN.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('toolkit', 'reference', 'ffmpeg', 'output', 'piper-en', 'piper-uk'):
        parser.add_argument('--' + name, type=Path, required=True)
    for lang in ('en', 'uk'):
        parser.add_argument('--piper-' + lang + '-speaker', type=int,
                            help='Explicit admitted Piper speaker ID for a multi-speaker manifest.')
    parser.add_argument('--reference-language', choices=('en', 'uk'), required=True)
    for flag in ('authorized', 'reference-is-monolingual', 'personal-noncommercial', 'extended', 'preflight-only'):
        parser.add_argument('--' + flag, action='store_true')
    run(parser.parse_args())


if __name__ == '__main__':
    main()
