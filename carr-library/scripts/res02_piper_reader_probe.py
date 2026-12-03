"""Real registered Piper -> imported source -> durable reader resume (source only)."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import wave

FIRST = 'На горі стоїть ста́рий за́мок.'
SECOND = 'На дверях висить нови́й замо́к.'
TEXT = FIRST + '\r\n' + SECOND
MAX_PCM_BYTES = 120 * 22050 * 2 + 65536


STARTED = time.monotonic()


def phase(name):
    print(json.dumps({'phase': name, 'elapsed_seconds': round(time.monotonic() - STARTED, 3)}), flush=True)


def _stack_snapshot():
    """Use Python frame metadata, not the native fatal-error stack dumper."""
    lines = []
    for ident, frame in sys._current_frames().items():
        lines.append(f'Thread {ident}:')
        for _ in range(64):
            if frame is None:
                break
            lines.append(f'  {Path(frame.f_code.co_filename).name}:{frame.f_lineno} {frame.f_code.co_name}')
            frame = frame.f_back
    return '\n'.join(lines)


@contextmanager
def diagnostic_watchdog(seconds=90):
    """Best-effort Python stacks; the CI step owns the external hard deadline."""
    stopped = threading.Event()

    def report():
        while not stopped.wait(seconds):
            print(f'Timeout ({seconds}s) — diagnostic snapshot\n{_stack_snapshot()}',
                  file=sys.stderr, flush=True)

    worker = threading.Thread(target=report, name='reader-probe-watchdog', daemon=True)
    worker.start()
    try:
        yield
    finally:
        stopped.set()
        worker.join(timeout=2)


class ReaderAuthority:
    """Separate the isolated fixture's cheap scope check from source re-attestation.

    SpeechSession invokes guard even during every model-hash block and child
    process poll. Its separate validate_source/checkpoint_source callbacks own
    full retained-source validation at render, playback and durable boundaries.
    No production check is replaced or cached by this diagnostic fixture.
    """
    def __init__(self, current):
        self.current = current
        self.expected = tuple(current())
        self.guard_calls = 0
        self.source_checks = 0

    def guard(self):
        self.guard_calls += 1
        current = tuple(self.current())
        if len(current) != len(self.expected) or any(a is not b for a, b in zip(current, self.expected)):
            raise ValueError('Reader fixture scope changed.')

    def validate_source(self):
        self.guard()
        _, desk, page = self.expected
        self.source_checks += 1
        if desk.validate(page.location) != page:
            raise ValueError('Reader source changed.')
        self.guard()

    def evidence(self):
        return {'guard_calls': self.guard_calls, 'source_checks': self.source_checks}


def validate_reader_pcm(excerpt, text, expected, language, *, artifact=None):
    start, end = excerpt.selection.start, excerpt.selection.end
    if not 0 <= start < end <= len(text) or text[start:end] != expected:
        raise AssertionError('Reader returned a different source range.')
    if excerpt.language != language:
        raise AssertionError('Reader returned a different language.')
    if excerpt.text_sha256 != hashlib.sha256(expected.encode('utf-8')).hexdigest():
        raise AssertionError('Reader text digest mismatch.')
    with excerpt.path.open('rb') as stream:
        payload = stream.read(MAX_PCM_BYTES + 1)
    if len(payload) > MAX_PCM_BYTES:
        raise AssertionError('Reader PCM exceeds the evidence byte budget.')
    if hashlib.sha256(payload).hexdigest() != excerpt.sha256:
        raise AssertionError('Reader PCM digest mismatch.')
    with wave.open(io.BytesIO(payload), 'rb') as audio:
        frames = audio.getnframes()
        if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate(), audio.getcomptype()) != (1, 2, 22050, 'NONE'):
            raise AssertionError('Reader PCM format mismatch.')
        if excerpt.frames != frames or excerpt.sample_rate != 22050 or not 0 < frames <= 120 * 22050:
            raise AssertionError('Reader PCM metadata mismatch.')
        samples = audio.readframes(frames)
    if len(samples) != 2 * frames or not any(samples):
        raise AssertionError('Reader PCM is incomplete or silent.')
    if artifact is not None:
        with artifact.open('xb') as stream:
            stream.write(payload)
    return dict(start=start, end=end, language=language, text=expected,
                wav=artifact.name if artifact is not None else None,
                text_sha256=excerpt.text_sha256, wav_sha256=excerpt.sha256,
                frames=frames, sample_rate=22050)


def run(args):
    phase('imports')
    from carr_library import application, runtime_settings
    from carr_library.audio import engines, piper_module_worker
    from carr_library.audio.model_manifest import LocalModelManifest, digest_file
    from carr_library.reader import live_speech, reading_desk, reading_state
    from res02_piper_runtime_probe import require, write_json

    phase('source-identity')
    require(sys.platform == 'win32', 'Actual Windows runtime is required.')
    commit = subprocess.check_output(['git', '--no-replace-objects', '-c', 'protocol.allow=never',
                                      'rev-parse', 'HEAD'], cwd=args.product, text=True, timeout=10).strip()
    require(commit == args.source_commit, 'Wrong product checkout.')
    source = (args.product / 'src/carr_library').resolve(strict=True)
    modules = ((application, 'application.py'), (runtime_settings, 'runtime_settings.py'),
               (engines, 'audio/engines.py'), (piper_module_worker, 'audio/piper_module_worker.py'),
               (live_speech, 'reader/live_speech.py'), (reading_desk, 'reader/reading_desk.py'),
               (reading_state, 'reader/reading_state.py'))
    for module, name in modules:
        require(Path(module.__file__).resolve() == (source / name).resolve(strict=True),
                'Unexpected source import: ' + name)
    phase('manifest-before')
    manifest = LocalModelManifest.load(args.manifest, engine='piper')
    before = manifest.verify(require_complete=True, require_unlinked=True)
    provenance = json.loads((manifest.root / 'setup-provenance.json').read_text(encoding='utf-8'))
    require(provenance['revision'] == '0f820d155f56c1eff931a0089e248431b2194181', 'Wrong selected model revision.')
    args.output.mkdir(parents=True, exist_ok=False)
    records = []
    with tempfile.TemporaryDirectory(prefix='res02-piper-reader-') as scratch:
        scratch = Path(scratch)
        phase('library-create')
        app = application.LibraryApp(scratch / 'library')
        phase('profile-register')
        profile = runtime_settings.EngineProfileStore(app.root).register(
            args.manifest, name='Українські голоси Piper', expected_sha256=manifest.manifest_sha256)
        engine_id = 'local-' + profile.id

        def selected_registry():
            configured = runtime_settings.configured_voice_registry(app.root)
            # Use only the registered real adapter: another installed voice cannot substitute.
            return engines.VoiceRegistry((configured.engines[engine_id],))

        phase('registry-first')
        registry = selected_registry()
        phase('voice-inventory')
        voices = registry.voices()
        require(len(voices) == 3 and all(v.languages == ('uk',) for v in voices), 'Unexpected voice inventory.')
        voice = voices[0]
        phase('voice-identity')
        identity = registry.cache_identity(voice.id)
        settings = live_speech.SpeechSettings(voice.id, 'uk', volume=1)
        phase('workspace-create')
        workspace = app.create_workspace('Synthetic Ukrainian reader runtime')
        original = scratch / 'source.txt'
        raw = TEXT.encode('utf-8')
        original.write_bytes(raw)
        phase('source-import')
        imported = app.import_file(workspace, original, title='Контрольна книжка', authors=('Synthetic Author',))
        require(imported['state'] == 'complete', 'Import failed.')
        retained = app.assets.resolve(imported['asset'])
        require(retained.read_bytes() == raw, 'Retained original differs.')
        phase('page-and-bookmark')
        desk = reading_desk.ReadingDesk(app, workspace, imported['edition'])
        page = desk.page(1)
        require(page.raw_text == TEXT and page.verified, 'Reader source is not exact and verified.')
        state = reading_state.ReadingState(app.root)
        bookmark = state.add_bookmark(page.location, 'Контрольна закладка')

        authorities = []

        def new_session(selected, start=0):
            authority = ReaderAuthority(lambda: (app, desk, page))
            authorities.append(authority)
            authority.validate_source()
            return live_speech.SpeechSession(app.root, TEXT, selected,
                live_speech.SpeechSelection(start, len(TEXT)), location=page.location,
                registry=registry, guard=authority.guard, validate_source=authority.validate_source,
                checkpoint_source=authority.validate_source, temporary_parent=scratch)

        phase('invalid-routes')
        # Missing voice and unsupported language must not advance or publish PCM.
        for label, rejected in (('missing_voice', live_speech.SpeechSettings(engine_id + ':missing', 'uk', volume=1)),
                                ('unsupported_language', live_speech.SpeechSettings(voice.id, 'en', volume=1))):
            phase('invalid-route-session')
            session = new_session(rejected)
            try:
                try:
                    session.render_next()
                except ValueError as exc:
                    require('voice' in str(exc).lower() and ('unavailable' in str(exc).lower() or 'language' in str(exc).lower()),
                            'Unexpected rejection: ' + str(exc))
                else:
                    raise AssertionError('Invalid reader route was accepted: ' + label)
                require(session.cursor == 0 and session.current is None and not list(session.directory.glob('*.wav')),
                        'Rejected reader route advanced or emitted PCM.')
                records.append(dict(case=label, status='PASS'))
            finally:
                session.close()

        session = new_session(settings)
        try:
            phase('first-render')
            first = session.render_next()
            records.append(dict(case='first_stopped', **validate_reader_pcm(
                first, TEXT, FIRST, 'uk', artifact=args.output / 'first_stopped.wav')))
            phase('first-pin-and-stop')
            require(session.pin_playback() == first, 'PCM pin failed.')
            session.check_playback()
            session.release(completed=False)
            require(session.cursor == 0 and not first.path.exists(), 'Stop advanced or retained unplayed PCM.')
            phase('retry-render')
            retry = session.render_next()
            records.append(dict(case='first_retry', **validate_reader_pcm(
                retry, TEXT, FIRST, 'uk', artifact=args.output / 'first_retry.wav')))
            phase('retry-pin-and-checkpoint')
            require(session.pin_playback() == retry, 'Retry PCM pin failed.')
            session.check_playback()
            session.release(completed=True)  # Test acknowledgement, not physical playback.
            saved = session.checkpoint()
            require(saved['cursor'] == len(FIRST) and not retry.path.exists(), 'First checkpoint is not exact.')
        finally:
            session.close()

        phase('library-reopen')
        original.unlink()
        app = application.LibraryApp(app.root)
        registry = selected_registry()
        phase('reopened-voice-identity')
        require(registry.cache_identity(voice.id) == identity, 'Registered voice changed on reopening.')
        phase('resume-validation')
        state = reading_state.ReadingState(app.root)
        desk = reading_desk.ReadingDesk(app, workspace, imported['edition'])
        require(desk.validate(state.resume(workspace, imported['edition'])) == page, 'Reading page did not resume.')
        require(state.bookmarks(workspace, imported['edition']) == (bookmark,), 'Bookmark did not persist.')
        positions = live_speech.SpeechPositionStore(app.root)
        require(positions.load(TEXT, page.location) == saved, 'Speech cursor did not persist.')
        require(positions.load(TEXT.replace('за́мок', 'замо́к'), page.location) is None, 'Changed source resumed stale cursor.')
        session = new_session(settings, saved['cursor'])
        try:
            phase('resumed-render')
            second = session.render_next()
            records.append(dict(case='second_after_reopen', **validate_reader_pcm(
                second, TEXT, SECOND, 'uk', artifact=args.output / 'second_after_reopen.wav')))
            phase('resumed-pin-and-checkpoint')
            require(session.pin_playback() == second, 'Resumed PCM pin failed.')
            session.check_playback()
            session.release(completed=True)
            require(session.checkpoint()['cursor'] == len(TEXT), 'Final cursor is not exact.')
            require(session.render_next() is None and not second.path.exists(), 'End of source was not settled.')
        finally:
            session.close()
        phase('final-source-check')
        authority_evidence = [authority.evidence() for authority in authorities]
        require(len(authority_evidence) == 4 and all(row['source_checks'] > 0 for row in authority_evidence),
                'Missing reader source authority evidence.')
        require(positions.load(TEXT, page.location)['cursor'] == len(TEXT), 'Final durable cursor mismatch.')
        require(retained.read_bytes() == raw, 'Reader changed the retained original.')
    phase('manifest-after')
    after = manifest.verify(require_complete=True, require_unlinked=True)
    require(before == after, 'Runtime inventory changed.')
    result = dict(schema='res02-piper-reader-runtime/1', status='PASS', source_commit=commit,
                  source_sha256={name: digest_file(Path(module.__file__)) for module, name in modules},
                  helper_sha256=digest_file(Path(__file__)), runtime_manifest_sha256=manifest.manifest_sha256,
                  voice_id=voice.id, voice_identity=identity, language='uk', records=records, authority_checks=authority_evidence,
                  original_sha256=hashlib.sha256(raw).hexdigest(), bookmark='PASS', resume='PASS',
                  completion='explicit test acknowledgement', actual_inference='Piper registered adapter',
                  physical_playback='NOT_RUN', native_keyboard='NOT_RUN', nvda='NOT_RUN',
                  acoustic_stress='NOT_DECIDED', installed_desktop='NOT_RUN', distribution='NOT_CLEARED')
    phase('publish-evidence')
    write_json(args.output / 'reader-evidence.json', result)
    print(json.dumps(dict(status='PASS', source_commit=commit, cases=len(records)), ensure_ascii=False))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--product', required=True, type=Path)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args(argv)
    with diagnostic_watchdog():
        run(args)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
