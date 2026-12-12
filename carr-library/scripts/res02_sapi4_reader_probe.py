"""Owner-local SAPI 4 reader qualification; never installs or discovers voices.

Use a previously reviewed, machine-local SAPI 4 manifest and a synthetic
sample. The receipt is local only; it contains no voice files or paths.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

SAMPLES = {
    'en': ('The first chapter is ready.', 'The second chapter contains three books.'),
    'uk': ('На горі стоїть ста́рий за́мок.', 'На дверях висить нови́й замо́к.'),
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def pcm_receipt(excerpt, text, expected, language):
    start, end = excerpt.selection.start, excerpt.selection.end
    require(0 <= start < end <= len(text) and text[start:end] == expected, 'Wrong source range.')
    digest = hashlib.sha256(expected.encode('utf-8')).hexdigest()
    require(excerpt.text_sha256 == digest and excerpt.language == language, 'Wrong text or language.')
    with excerpt.path.open('rb') as stream:
        require(stream.seek(0, 2) <= 120 * 192000 * 4 + 65536, 'Excessive WAV bytes.')
        stream.seek(0)
        before = hashlib.file_digest(stream, 'sha256').hexdigest()
        require(before == excerpt.sha256, 'Wrong WAV digest.')
        stream.seek(0)
        with wave.open(stream, 'rb') as audio:
            frames, rate, channels = audio.getnframes(), audio.getframerate(), audio.getnchannels()
            require(audio.getsampwidth() == 2 and audio.getcomptype() == 'NONE'
                    and 1 <= channels <= 2 and 8000 <= rate <= 192000, 'Unsupported PCM geometry.')
            require(frames == excerpt.frames and rate == excerpt.sample_rate
                    and 0 < frames <= 120 * rate, 'Wrong or excessive PCM duration.')
            remaining, active = frames, False
            while remaining:
                count = min(remaining, 32768)
                data = audio.readframes(count)
                require(len(data) == count * channels * 2, 'Truncated PCM.')
                active = active or any(data)
                remaining -= count
            require(active, 'Silent PCM.')
        stream.seek(0)
        require(hashlib.file_digest(stream, 'sha256').hexdigest() == before, 'PCM changed.')
    return dict(start=start, end=end, language=language, text_sha256=digest,
                wav_sha256=before, frames=frames, sample_rate=rate, channels=channels)


def source_fingerprints(product, commit, files):
    """Bind imported source bytes to Git, independent of index visibility flags.

    Permit a normal CRLF checkout of LF source, but record its actual bytes.
    This is a local qualification check, not a sandbox for untrusted Python.
    """
    result = {}
    for file, name in files:
        require(Path(file).resolve(strict=True) == product / name, 'Wrong module: ' + name)
        try:
            committed = subprocess.check_output(
                ['git', '--no-replace-objects', 'cat-file', 'blob', commit + ':./' + name],
                cwd=product, timeout=10, stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError as exc:
            raise AssertionError('Untracked source: ' + name) from exc
        path = product / name
        require(path.stat().st_size <= 2 * len(committed), 'Source bytes differ: ' + name)
        actual = path.read_bytes()
        require(actual == committed or (b'\r\n' not in committed
                    and actual.replace(b'\r\n', b'\n') == committed), 'Source bytes differ: ' + name)
        result[name] = hashlib.sha256(actual).hexdigest()
    return result


def run(args):
    from carr_library import application, runtime_settings
    from carr_library.audio import engines, model_manifest, sapi4, sapi4_worker
    from carr_library.reader import live_speech, reading_desk, reading_state
    import res02_piper_reader_probe as piper_probe

    product = args.product.resolve(strict=True)
    commit = subprocess.check_output(['git', '--no-replace-objects', 'rev-parse', 'HEAD'],
                                     cwd=product, text=True, timeout=10).strip()
    require(commit == args.source_commit, 'Wrong source commit.')
    subprocess.run(['git', '--no-replace-objects', 'diff', '--exit-code', 'HEAD', '--', 'src',
                    'scripts/res02_sapi4_reader_probe.py', 'scripts/res02_piper_reader_probe.py'],
                   cwd=product, check=True, timeout=30, stdout=subprocess.DEVNULL)
    modules = ((application, 'application.py'), (runtime_settings, 'runtime_settings.py'),
               (engines, 'audio/engines.py'), (model_manifest, 'audio/model_manifest.py'),
               (sapi4, 'audio/sapi4.py'), (sapi4_worker, 'audio/sapi4_worker.py'),
               (live_speech, 'reader/live_speech.py'),
               (reading_desk, 'reader/reading_desk.py'), (reading_state, 'reader/reading_state.py'))
    files = [(module.__file__, 'src/carr_library/' + name) for module, name in modules]
    files.extend(((__file__, 'scripts/res02_sapi4_reader_probe.py'),
                  (piper_probe.__file__, 'scripts/res02_piper_reader_probe.py')))
    source_sha256 = source_fingerprints(product, commit, files)
    output = args.output.resolve()
    manifest_path = args.manifest.resolve(strict=True)
    require(not output.is_relative_to(product.parent) and not manifest_path.is_relative_to(product.parent),
            'Keep the machine-local manifest and receipt outside the checkout.')
    require(not args.output.exists() and not args.output.is_symlink() and output.parent.is_dir(),
            'Choose a new receipt path in an existing local directory.')
    manifest = model_manifest.LocalModelManifest.load(manifest_path, engine='sapi4')
    first, second = SAMPLES[args.language.lower().split('-')[0]]
    text = first + '\r\n' + second
    raw = text.encode('utf-8')
    cases = []
    with tempfile.TemporaryDirectory(prefix='res02-sapi4-reader-') as name:
        scratch = Path(name)
        app = application.LibraryApp(scratch / 'library')
        profile = runtime_settings.EngineProfileStore(app.root).register(
            manifest_path, name='Synthetic SAPI 4 qualification', expected_sha256=manifest.manifest_sha256)
        engine_id = 'local-' + profile.id

        def selected_registry():
            configured = runtime_settings.configured_voice_registry(app.root)
            return engines.VoiceRegistry((configured.engines[engine_id],))

        registry = selected_registry()
        voices = registry.voices()
        require(len(voices) == 1 and voices[0].available and args.language in voices[0].languages,
                'The exact reviewed voice does not declare the requested locale.')
        voice = voices[0]
        identity = registry.cache_identity(voice.id)
        settings = live_speech.SpeechSettings(voice.id, args.language, volume=1)
        workspace = app.create_workspace('Synthetic reader qualification')
        original = scratch / 'source.txt'
        original.write_bytes(raw)
        imported = app.import_file(workspace, original, title='Synthetic reader', authors=('Synthetic Author',))
        require(imported['state'] == 'complete', 'Import failed.')
        retained = app.assets.resolve(imported['asset'])
        desk = reading_desk.ReadingDesk(app, workspace, imported['edition'])
        page = desk.page(1)
        require(page.verified and page.raw_text == text and retained.read_bytes() == raw, 'Wrong original.')
        state = reading_state.ReadingState(app.root)
        bookmark = state.add_bookmark(page.location, 'Synthetic bookmark')

        def session_for(selected, start=0):
            authority = piper_probe.ReaderAuthority(lambda: (app, desk, page))
            authority.validate_source()
            return live_speech.SpeechSession(app.root, text, selected,
                live_speech.SpeechSelection(start, len(text)), location=page.location,
                registry=registry, guard=authority.guard, validate_source=authority.validate_source,
                checkpoint_source=authority.validate_source, temporary_parent=scratch)

        opposite = 'uk' if args.language.lower().startswith('en') else 'en'
        for label, rejected in (('missing_voice', live_speech.SpeechSettings(engine_id + ':missing', args.language, volume=1)),
                                ('unsupported_language', live_speech.SpeechSettings(voice.id, opposite, volume=1))):
            session = session_for(rejected)
            try:
                try:
                    session.render_next()
                except ValueError as exc:
                    require('voice' in str(exc).lower(), 'Unexpected refusal.')
                else:
                    raise AssertionError('Invalid route accepted.')
                require(session.cursor == 0 and session.current is None and not list(session.directory.glob('*.wav')),
                        'Refusal advanced or emitted PCM.')
                cases.append(dict(case=label, status='PASS'))
            finally:
                session.close()

        session = session_for(settings)
        try:
            stopped = session.render_next()
            cases.append(dict(case='first_stopped', **pcm_receipt(stopped, text, first, args.language)))
            require(session.pin_playback() == stopped, 'PCM pin failed.')
            session.check_playback()
            session.release(completed=False)
            require(session.cursor == 0 and not stopped.path.exists(), 'Stop advanced or retained PCM.')
            retry = session.render_next()
            cases.append(dict(case='first_retry', **pcm_receipt(retry, text, first, args.language)))
            require(session.pin_playback() == retry, 'Retry PCM pin failed.')
            session.check_playback()
            session.release(completed=True)
            saved = session.checkpoint()
            require(saved['cursor'] == len(first), 'Wrong checkpoint.')
        finally:
            session.close()
        original.unlink()
        app = application.LibraryApp(app.root)
        registry = selected_registry()
        require(registry.cache_identity(voice.id) == identity, 'Voice changed after reopen.')
        desk = reading_desk.ReadingDesk(app, workspace, imported['edition'])
        state = reading_state.ReadingState(app.root)
        require(desk.validate(state.resume(workspace, imported['edition'])) == page, 'Page did not resume.')
        require(state.bookmarks(workspace, imported['edition']) == (bookmark,), 'Bookmark did not persist.')
        positions = live_speech.SpeechPositionStore(app.root)
        require(positions.load(text, page.location) == saved, 'Cursor did not persist.')
        require(positions.load(text + ' Changed.', page.location) is None, 'Stale cursor accepted.')
        session = session_for(settings, saved['cursor'])
        try:
            resumed = session.render_next()
            cases.append(dict(case='second_after_reopen', **pcm_receipt(resumed, text, second, args.language)))
            require(session.pin_playback() == resumed, 'Resumed PCM pin failed.')
            session.check_playback()
            session.release(completed=True)
            require(session.checkpoint()['cursor'] == len(text) and session.render_next() is None,
                    'End of source was not settled.')
        finally:
            session.close()
        require(retained.read_bytes() == raw, 'Reader changed the retained original.')
    require(source_fingerprints(product, commit, files) == source_sha256, 'Source changed during qualification.')
    result = dict(schema='res02-sapi4-reader/1', status='PASS', source_commit=commit,
                  source_sha256=source_sha256, manifest_sha256=manifest.manifest_sha256, engine='sapi4',
                  voice_id=voice.id, voice_name=voice.name, language=args.language, records=cases,
                  original_sha256=hashlib.sha256(raw).hexdigest(), bookmark='PASS', resume='PASS',
                  actual_inference='SAPI 4 registered adapter', completion='explicit test acknowledgement',
                  physical_playback='NOT_RUN', native_keyboard='NOT_RUN', nvda='NOT_RUN',
                  listening='NOT_RUN', redistribution='NOT_CLEARED')
    with output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print(json.dumps(dict(status='PASS', cases=len(cases), source_commit=commit)))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--product', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--language', required=True, help='Exact reviewed en or uk locale')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--accept-direct-use', action='store_true', help='Permit direct synthesis by the reviewed local provider')
    args = parser.parse_args(argv)
    if not args.accept_direct_use:
        parser.error('Explicit direct-use permission is required.')
    if args.language.lower().split('-')[0] not in SAMPLES:
        parser.error('This probe covers only English and Ukrainian.')
    if sys.platform != 'win32':
        print(json.dumps(dict(status='NOT_RUN', reason='Native Windows required.')))
        return 77
    run(args)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
