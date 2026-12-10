"""Opt-in synthetic Windows OmniVoice mixed-clause FULL reader qualification; no private audio upload."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import tempfile
import wave
import sys

from res01_omnivoice_acceptance import clean_source, register_preflight_profile, require, sha, select_runtime_pack
from res02_piper_reader_probe import ReaderAuthority, diagnostic_watchdog, phase

FIRST = 'We preserve the source text and choose an English voice for the following paragraph;'
SECOND = 'На березі річки стояв старовинний за́мок, а на дверях висів новий замо́к.'
TEXT = FIRST + ' ' + SECOND
RATE = 24000
MAX_WAV = 120 * RATE * 2 + 65536


def pcm_evidence(excerpt, expected, language, start):
    require(excerpt is not None, 'Expected one prepared reader utterance.')
    selected = excerpt.selection
    end = start + len(expected)
    require((selected.start, selected.end) == (start, end)
            and TEXT[start:end] == expected, 'Reader source selection changed.')
    digest = hashlib.sha256(expected.encode('utf-8')).hexdigest()
    require(excerpt.text_sha256 == digest and excerpt.language == language,
            'Reader changed text digest or selected language.')
    with excerpt.path.open('rb') as stream:
        raw = stream.read(MAX_WAV + 1)
    require(len(raw) <= MAX_WAV and hashlib.sha256(raw).hexdigest() == excerpt.sha256,
            'Reader PCM is unbounded or changed.')
    with wave.open(io.BytesIO(raw), 'rb') as audio:
        frames = audio.getnframes()
        require((audio.getframerate(), audio.getnchannels(), audio.getsampwidth(), audio.getcomptype())
                == (RATE, 1, 2, 'NONE') and 0 < frames <= RATE * 120,
                'Unexpected actual OmniVoice PCM geometry.')
        require(excerpt.frames == frames and excerpt.sample_rate == RATE,
                'PCM metadata is not exact.')
        samples = audio.readframes(frames)
    require(len(samples) == frames * 2 and any(samples), 'Actual PCM is incomplete or silent.')
    return {'language': language, 'start': start, 'end': end, 'text_sha256': digest,
            'pcm_sha256': excerpt.sha256, 'frames': frames, 'sample_rate': RATE}


def run(args):
    from carr_library import application, runtime_settings
    from carr_library.audio import engines, kx47_omnivoice as omni
    from carr_library.audio.model_manifest import local_path
    from carr_library.reader import language_routing, live_speech, reading_desk, reading_state
    from carr_library.extract import language_detection
    import importlib.util
    import importlib.metadata

    repo = Path(__file__).resolve().parents[2]
    require(sys.platform == 'win32' and clean_source(repo) == args.source_commit,
            'Require exact clean Windows product source.')
    source = repo / 'carr-library/src/carr_library'
    modules = ((application, 'application.py'), (runtime_settings, 'runtime_settings.py'),
               (engines, 'audio/engines.py'), (omni, 'audio/kx47_omnivoice.py'),
               (language_routing, 'reader/language_routing.py'),
               (language_detection, 'extract/language_detection.py'),
               (live_speech, 'reader/live_speech.py'), (reading_desk, 'reader/reading_desk.py'),
               (reading_state, 'reader/reading_state.py'))
    require(all(Path(module.__file__).resolve() == (source / name).resolve()
                for module, name in modules), 'Unexpected source import.')
    require(args.authorized_synthetic_noncommercial, 'Require the authorized synthetic fixture.')
    toolkit, reference, transcript_path = map(local_path, (args.toolkit, args.reference, args.transcript))
    ffmpeg = local_path(args.ffmpeg)
    output = local_path(args.output, must_exist=False)
    require(not output.is_relative_to(repo) and not output.is_relative_to(toolkit),
            'Choose a new private output outside source and toolkit.')
    with transcript_path.open('rb') as stream:
        raw_transcript = stream.read(16001)
    require(0 < len(raw_transcript) <= 16000, 'Reference transcript exceeds its bound.')
    transcript = omni.text(raw_transcript.decode('utf-8'), 'Exact reference transcript', maximum=4000).strip()
    require(bool(transcript) and reference.stat().st_size <= 2 * 1024**2, 'Invalid reference.')
    ref_sha = sha(reference)
    transcript_sha = hashlib.sha256(raw_transcript).hexdigest()
    languages = ('en', 'uk')
    phase('actual-runtime-admission')
    native, assets = select_runtime_pack(omni, 'CPU', toolkit, require_avx2_pack=True)
    runtime_sha = omni.digest(assets)
    with omni._runtime(toolkit, lambda: False, device='CPU', runtime_sha=runtime_sha) as (_, _, interpreter_sha, declared):
        require(set(languages) <= declared, 'Target language absent from pinned catalogue.')
        omni._reference(reference)
    require(sha(reference) == ref_sha and sha(transcript_path) == transcript_sha,
            'Reference changed during review.')
    output.mkdir(exist_ok=False)
    records = []
    with tempfile.TemporaryDirectory(prefix='res02-omni-reader-', dir=output.parent) as temp:
        scratch = Path(temp)
        phase('isolated-library-register')
        app = application.LibraryApp(scratch / 'library')
        profile = register_preflight_profile(omni, runtime_settings.EngineProfileStore(app.root),
            reference, transcript, toolkit, scratch / 'profile', languages=languages,
            device='CPU', reference_sha=ref_sha, interpreter_sha=interpreter_sha, runtime_sha=runtime_sha)
        engine_id = 'local-' + profile.id
        voice_id = engine_id + ':voice'

        def selected_registry():
            configured = runtime_settings.configured_voice_registry(app.root, ffmpeg=ffmpeg)
            selected = engines.VoiceRegistry((configured.engines[engine_id],))
            rows = selected.voices()
            require(len(rows) == 1 and rows[0].id == voice_id and tuple(rows[0].languages) == languages,
                    'Exact registered bilingual voice absent.')
            return selected

        registry = selected_registry()
        identity = registry.cache_identity(voice_id)
        limit = registry.segment_limit(voice_id)
        print(json.dumps({'phase': 'registered-avx2-contract', 'engine': identity.get('engine'),
                          'adapter': identity.get('adapter'), 'segment_limit': limit,
                          'cache_segment_limit': identity.get('segment_limit'),
                          'synthesis_steps': identity.get('synthesis_steps')}, ensure_ascii=False), flush=True)
        require(identity['engine'] == omni.ENGINE
                and identity.get('adapter') == 'kx47-omnivoice-5-avx2-quality'
                and type(limit) is int and limit == 200
                and type(identity.get('segment_limit')) is int and identity['segment_limit'] == limit
                and type(identity.get('synthesis_steps')) is int and identity['synthesis_steps'] == 16
                and identity.get('local_profile_id') == profile.id,
                'Unexpected actual registered AVX2 runtime contract.')
        require(len(FIRST) <= limit and len(SECOND) <= limit,
                'Fixture exceeds the independently checked AVX2 segment limit.')
        phase('import-and-bookmark')
        workspace = app.create_workspace('Synthetic bilingual OmniVoice reader')
        original = scratch / 'source.txt'
        raw = TEXT.encode('utf-8')
        original.write_bytes(raw)
        imported = app.import_file(workspace, original, title='Synthetic bilingual book',
                                   authors=('Synthetic Author',))
        require(imported['state'] == 'complete', 'Import failed.')
        retained = app.assets.resolve(imported['asset'])
        require(retained.read_bytes() == raw, 'Retained original differs.')
        desk = reading_desk.ReadingDesk(app, workspace, imported['edition'])
        page = desk.page(1)
        require(page.raw_text == TEXT and page.verified, 'Reader source is not exact and verified.')
        state = reading_state.ReadingState(app.root)
        bookmark = state.add_bookmark(page.location, 'Synthetic bookmark')
        en = live_speech.SpeechSettings(voice_id, 'en', volume=1)
        uk = live_speech.SpeechSettings(voice_id, 'uk', volume=1)
        authorities = []
        second_start = len(FIRST) + 1

        def session(settings=en, start=0, routes=(uk,), end=len(TEXT)):
            authority = ReaderAuthority(lambda: (app, desk, page))
            authorities.append(authority)
            authority.validate_source()
            return live_speech.SpeechSession(app.root, TEXT, settings,
                live_speech.SpeechSelection(start, end), location=page.location,
                registry=registry, guard=authority.guard, validate_source=authority.validate_source,
                checkpoint_source=authority.validate_source, temporary_parent=scratch,
                language_voices=routes, ffmpeg=ffmpeg)

        phase('real-full-clause-route')
        require(importlib.util.find_spec('langid') is None
                and importlib.metadata.version('py3langid') == '0.4.0'
                and importlib.metadata.version('numpy') == '2.3.5',
                'Require the qualified FULL fallback, not legacy LangID.')
        require(language_routing.mixed_language_prefix(TEXT) == (len(FIRST), 'en'),
                'Actual FULL model did not split the same-sentence English prefix.')
        require(language_routing.mixed_language_prefix(TEXT[second_start:]) is None,
                'The final monolingual clause must not be split.')
        require(language_routing.detect_language(FIRST) == 'en'
                and language_routing.detect_language(SECOND) == 'uk',
                'Actual local language model did not classify the exact utterances.')
        for name, settings, start, routes, expected in (
                ('missing_voice', live_speech.SpeechSettings(engine_id + ':missing', 'en', volume=1),
                 0, (), 'unavailable'),
                ('unsupported_language', live_speech.SpeechSettings(voice_id, 'ja', volume=1),
                 0, (), 'language'),
                ('unassigned_auto_route', en, second_start,
                 (live_speech.SpeechSettings(voice_id, 'ja', volume=1),), 'No automatic reading voice')):
            rejected = session(settings, start, routes)
            try:
                try:
                    rejected.render_next()
                except ValueError as exc:
                    require(expected.lower() in str(exc).lower(), 'Unexpected rejection status.')
                else:
                    raise AssertionError('Invalid route was accepted: ' + name)
                require(rejected.cursor == start and rejected.current is None
                        and not list(rejected.directory.glob('*.wav')),
                        'Rejected route advanced or emitted PCM.')
                records.append({'case': name, 'status': 'PASS'})
            finally:
                rejected.close()

        phase('actual-first-stop-retry')
        active = session()
        try:
            first = active.render_next()
            records.append(dict(case='first_stopped', **pcm_evidence(first, FIRST, 'en', 0)))
            require(active.pin_playback() == first, 'PCM pin failed.')
            active.check_playback()
            active.release(completed=False)
            require(active.cursor == 0 and not first.path.exists(), 'Stop changed cursor or retained PCM.')
            retry = active.render_next()
            records.append(dict(case='first_retry', **pcm_evidence(retry, FIRST, 'en', 0)))
            require(active.pin_playback() == retry, 'Retry PCM pin failed.')
            active.check_playback()
            active.release(completed=True)
            saved = active.checkpoint()
            require(saved['cursor'] == len(FIRST) and not retry.path.exists(), 'First cursor differs.')
        finally:
            active.close()

        phase('reopen-and-auto-switch')
        original.unlink()
        app = application.LibraryApp(app.root)
        registry = selected_registry()
        require(registry.cache_identity(voice_id) == identity, 'Registered runtime changed on reopening.')
        state = reading_state.ReadingState(app.root)
        desk = reading_desk.ReadingDesk(app, workspace, imported['edition'])
        require(desk.validate(state.resume(workspace, imported['edition'])) == page
                and state.bookmarks(workspace, imported['edition']) == (bookmark,),
                'Bookmark or page did not survive reopening.')
        positions = live_speech.SpeechPositionStore(app.root)
        require(positions.load(TEXT, page.location) == saved
                and positions.load(TEXT.replace('за́мок', 'замо́к'), page.location) is None,
                'Exact durable cursor authority failed.')
        active = session(start=saved['cursor'])
        try:
            second = active.render_next()
            records.append(dict(case='second_auto_after_reopen',
                                **pcm_evidence(second, SECOND, 'uk', second_start)))
            require(active.pin_playback() == second, 'Resumed PCM pin failed.')
            active.check_playback()
            active.release(completed=True)
            require(active.checkpoint()['cursor'] == len(TEXT), 'Final cursor differs.')
            require(active.render_next() is None and not second.path.exists(), 'End was not settled.')
        finally:
            active.close()

        phase('actual-explicit-language-selection')
        explicit = session(uk, second_start, ())
        try:
            utterance = explicit.render_next()
            records.append(dict(case='explicit_uk',
                                **pcm_evidence(utterance, SECOND, 'uk', second_start)))
            require(explicit.pin_playback() == utterance, 'Explicit PCM pin failed.')
            explicit.check_playback()
            explicit.release(completed=False)
            require(explicit.cursor == second_start and not utterance.path.exists(), 'Explicit Stop changed cursor.')
        finally:
            explicit.close()
        require(positions.load(TEXT, page.location)['cursor'] == len(TEXT)
                and retained.read_bytes() == raw, 'Final durable cursor or original changed.')
        checks = [authority.evidence() for authority in authorities]
        require(len(checks) == 6 and all(row['source_checks'] > 0 for row in checks),
                'Missing reader source authority evidence.')
    phase('final-runtime-and-source')
    require(clean_source(repo) == args.source_commit and sha(reference) == ref_sha
            and sha(transcript_path) == transcript_sha, 'Input identity changed.')
    with omni._runtime(toolkit, lambda: False, device='CPU', runtime_sha=runtime_sha) as (_, _, final_python, final_codes):
        require(final_python == interpreter_sha and final_codes == declared, 'Runtime changed.')
    receipt = {'schema': 'res02-omnivoice-mixed-reader-runtime/1', 'status': 'PASS',
        'source_commit': args.source_commit, 'source_sha256': {name: sha(Path(m.__file__)) for m, name in modules},
        'runtime_pack': native, 'runtime_sha256': runtime_sha, 'runtime_hashes': assets,
        'voice_identity': identity, 'voice_id': voice_id, 'languages': list(languages),
        'original_sha256': hashlib.sha256(TEXT.encode('utf-8')).hexdigest(), 'records': records,
        'classifier': 'py3langid 0.4.0 / numpy 2.3.5, verified FULL raw ranking',
        'mixed_same_sentence': True, 'expected_spans': [[0, len(FIRST), 'en'], [second_start, len(TEXT), 'uk']],
        'authority_checks': checks, 'bookmark': 'PASS', 'resume': 'PASS',
        'completion': 'explicit test acknowledgement, no device playback',
        'actual_inference': 'registered OmniVoice AVX2 CPU', 'reference_kind': 'synthetic English system speech',
        'noncommercial_diagnostic_only': True, 'private_audio_uploaded': False,
        'physical_playback': 'NOT_RUN', 'native_keyboard': 'NOT_RUN', 'nvda': 'NOT_RUN',
        'acoustic_stress': 'NOT_DECIDED', 'installed_desktop': 'NOT_RUN', 'distribution': 'NOT_CLEARED'}
    with (output / 'reader-evidence.json').open('x', encoding='utf-8') as stream:
        json.dump(receipt, stream, indent=2, ensure_ascii=False)
    print(json.dumps({'status': 'PASS', 'source_commit': args.source_commit,
                      'cases': len(records), 'real_pcm': 4}, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('toolkit', 'reference', 'transcript', 'ffmpeg', 'output'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--authorized-synthetic-noncommercial', action='store_true')
    with diagnostic_watchdog(120):
        run(parser.parse_args())


if __name__ == '__main__':
    main()
