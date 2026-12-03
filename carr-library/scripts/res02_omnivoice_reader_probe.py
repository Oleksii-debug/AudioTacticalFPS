"""Source-only OmniVoice reader qualification with an owned public Piper reference.

No input recording, saved voice profile, installed application, or hardware
playback is accepted. The exact native KX-47 package must already be available.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha1, sha256
import importlib.metadata as metadata
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import wave

PRODUCT_COMMIT = '151c05e14ad5a0a75da7a3286c5ba9804e9cb3e1'
PRODUCT_TREE = '8c323afbca5249e9065c9db45b605db93c450c3b'
PRODUCT_SOURCE = '40a55a68e9c79778dbc0ba639e64a004b87e3378'
FIRST = 'На горі стоїть ста́рий за́мок.'
SECOND = 'На дверях висить нови́й замо́к.'
TEXT = FIRST + '\r\n' + SECOND
REFERENCE_TEXT = 'Українська мова звучить у нашій бібліотеці. Сьогодні ми читаємо нову книжку.'
SAMPLE_RATE = 24000
MAX_PCM_BYTES = 120 * SAMPLE_RATE * 2 + 65536
EXECUTABLE_PATHS = ('src', 'bootstrap', 'packaging', 'scripts', 'tests', 'pyproject.toml')


def require(value, message):
    if not value:
        raise AssertionError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def save(path, value):
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def git(root, *arguments):
    return subprocess.check_output(
        ['git', '--no-replace-objects', '-C', str(root), *arguments],
        text=True, encoding='utf-8', timeout=30).strip()


def source_identity(root, commit, *, product=False):
    require(bool(re.fullmatch('[0-9a-f]{40}', commit)), 'Use an immutable source commit.')
    require(git(root, 'rev-parse', 'HEAD') == commit, 'The selected checkout changed.')
    tree = git(root, 'rev-parse', 'HEAD^{tree}')
    if product:
        require((commit, tree) == (PRODUCT_COMMIT, PRODUCT_TREE), 'Wrong selected product source.')
        require(git(root, 'rev-parse', 'HEAD:carr-library/src') == PRODUCT_SOURCE,
                'The selected product implementation changed.')
    require(not git(root, 'status', '--porcelain=v1', '--untracked-files=all', '--ignored',
                    '--', *('carr-library/' + name for name in EXECUTABLE_PATHS)),
            'Executable source contains changed or extra files.')
    require(not list(metadata.distributions(name='universal-research-library')),
            'The application distribution must remain uninstalled.')
    return dict(commit=commit, tree=tree, clean=True, application_installed=False)


def checked_source(root, path):
    path = path.resolve(strict=True)
    relative = path.relative_to(root).as_posix()
    raw = path.read_bytes()
    blob = sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()
    require(git(root, 'rev-parse', 'HEAD:' + relative) == blob,
            'Loaded source bytes differ from the selected commit: ' + relative)
    return digest(raw)


def loaded_origins(product):
    result = {}
    roots = {'carr_library': product / 'carr-library/src/carr_library',
             'bootstrap': product / 'carr-library/bootstrap'}
    for name, module in tuple(sys.modules.items()):
        package = next((p for p in roots if name == p or name.startswith(p + '.')), None)
        if package is None:
            continue
        filename = getattr(module, '__file__', None)
        if filename is None:
            expected = roots[package].joinpath(*name.split('.')[1:]).resolve(strict=True)
            paths = tuple(Path(p).resolve(strict=True) for p in getattr(module, '__path__', ()))
            require(paths == (expected,), 'A namespace package is outside the exact product.')
            require(git(product, 'cat-file', '-t', 'HEAD:' + expected.relative_to(product).as_posix()) == 'tree',
                    'A namespace is outside the committed source inventory.')
            result[name] = dict(namespace=expected.relative_to(product).as_posix())
        else:
            path = Path(filename).resolve(strict=True)
            require(path.is_relative_to(roots[package]), 'An installed or foreign application module was loaded.')
            result[name] = dict(path=path.relative_to(product).as_posix(),
                                sha256=checked_source(product, path))
    return result


def pcm_snapshot(path, sample_rate, *, minimum_seconds=0, maximum_seconds=120):
    """One bounded byte snapshot supplies both PCM checks and the saved digest."""
    require(path.is_file() and not path.is_symlink(), 'PCM must be an owned regular file.')
    with path.open('rb') as stream:
        raw = stream.read(MAX_PCM_BYTES + 1)
    require(0 < len(raw) <= MAX_PCM_BYTES, 'PCM exceeded its evidence byte allowance.')
    with wave.open(io.BytesIO(raw), 'rb') as audio:
        frames = audio.getnframes()
        require((audio.getnchannels(), audio.getsampwidth(), audio.getframerate(), audio.getcomptype())
                == (1, 2, sample_rate, 'NONE'), 'PCM geometry differs from the selected voice.')
        require(0 < frames and minimum_seconds * sample_rate <= frames <= maximum_seconds * sample_rate,
                'PCM duration is outside the explicit test allowance.')
        samples = audio.readframes(frames)
    require(len(samples) == frames * 2 and any(samples), 'PCM is incomplete or digitally silent.')
    return raw, dict(sha256=digest(raw), bytes=len(raw), frames=frames, sample_rate=sample_rate)


def retain_excerpt(excerpt, expected, target):
    require(excerpt is not None, 'The reader returned no utterance.')
    start, end = excerpt.selection.start, excerpt.selection.end
    require(0 <= start < end <= len(TEXT) and TEXT[start:end] == expected,
            'The reader changed the selected original range.')
    require(excerpt.language == 'uk' and excerpt.text_sha256 == digest(expected.encode('utf-8')),
            'The reader changed the original text or language.')
    raw, observed = pcm_snapshot(excerpt.path, SAMPLE_RATE)
    require(excerpt.sha256 == observed['sha256'] and excerpt.frames == observed['frames']
            and excerpt.sample_rate == SAMPLE_RATE, 'The reader PCM receipt differs from its bytes.')
    with target.open('xb') as stream:
        stream.write(raw)
    return dict(start=start, end=end, text=expected, language='uk', text_sha256=excerpt.text_sha256,
                wav=target.name, **observed)


@contextmanager
def owned_session(session):
    failure = None
    try:
        yield session
    except BaseException as error:
        failure = error
        raise
    finally:
        try:
            session.close()
        except BaseException as error:
            if failure is None:
                raise
            failure.add_note('Reader session cleanup also failed: ' + str(error))



@contextmanager
def owned_workspace(parent):
    temporary = TemporaryDirectory(prefix='res02-public-omni-reader-', dir=parent)
    failure = None
    try:
        yield Path(temporary.name).resolve(strict=True)
    except BaseException as error:
        failure = error
        raise
    finally:
        try:
            temporary.cleanup()
        except BaseException as error:
            if failure is None:
                raise
            failure.add_note('Owned public reader workspace cleanup also failed: ' + str(error))

def reader_scenario(app, scratch, output, registry_factory, voice_id, *, check=lambda: None):
    """Use the real reader/state APIs; the CLI supplies only its registered OmniVoice."""
    from carr_library import application
    from carr_library.reader import live_speech, reading_desk, reading_state

    raw = TEXT.encode('utf-8')
    intake = scratch / 'source.txt'
    intake.write_bytes(raw)
    workspace = app.create_workspace('Public synthetic OmniVoice reader qualification')
    imported = app.import_file(workspace, intake, title='Контрольна книжка',
                               authors=('Synthetic public fixture',))
    require(imported['state'] == 'complete', 'The public source did not import.')
    retained = app.assets.resolve(imported['asset'])
    require(retained.read_bytes() == raw, 'The retained original changed during import.')
    desk = reading_desk.ReadingDesk(app, workspace, imported['edition'])
    page = desk.page(1)
    require(page.raw_text == TEXT and page.verified, 'The reader did not open the exact verified source.')
    state = reading_state.ReadingState(app.root)
    bookmark = state.add_bookmark(page.location, 'Контрольна закладка')
    registry = registry_factory(app)
    voices = registry.voices()
    require(len(voices) == 1 and voices[0].id == voice_id and voices[0].languages == ('uk',),
            'The reader must use only the explicitly registered Ukrainian voice.')
    identity = registry.cache_identity(voice_id)
    settings = live_speech.SpeechSettings(voice_id, 'uk', volume=1)

    def current_source():
        check()
        require(desk.validate(page.location) == page, 'The selected reader source changed.')

    def session(selected=settings, start=0):
        return live_speech.SpeechSession(app.root, TEXT, selected,
            live_speech.SpeechSelection(start, len(TEXT)), location=page.location,
            registry=registry, guard=current_source, validate_source=current_source,
            temporary_parent=scratch)

    controls, records = [], []
    for label, rejected in (
            ('missing_voice', live_speech.SpeechSettings(voice_id + ':missing', 'uk', volume=1)),
            ('unsupported_language', live_speech.SpeechSettings(voice_id, 'en', volume=1))):
        with owned_session(session(rejected)) as current:
            try:
                current.render_next()
            except ValueError as error:
                require('voice' in str(error).lower()
                        and ('unavailable' in str(error).lower() or 'language' in str(error).lower()),
                        'The invalid route failed for an unrelated reason.')
            else:
                raise AssertionError('An invalid reader route was accepted: ' + label)
            require(current.cursor == 0 and current.current is None
                    and not list(current.directory.glob('*.wav')),
                    'An invalid reader route advanced or produced PCM.')
        require(not current.directory.exists(), 'A rejected session retained its temporary directory.')
        controls.append(label)

    with owned_session(session()) as current:
        first = current.render_next()
        records.append(dict(case='first_stopped', **retain_excerpt(
            first, FIRST, output / 'first_stopped.wav')))
        require(current.pin_playback() == first, 'The first PCM could not be pinned.')
        current.check_playback()
        current.release(completed=False)
        require(current.cursor == 0 and not first.path.exists(), 'Stop advanced the cursor or retained PCM.')
        retry = current.render_next()
        records.append(dict(case='first_retry', **retain_excerpt(
            retry, FIRST, output / 'first_retry.wav')))
        require(current.pin_playback() == retry, 'The retry PCM could not be pinned.')
        current.check_playback()
        current.release(completed=True)  # Explicit test acknowledgement, never physical playback.
        saved = current.checkpoint()
        require(saved['cursor'] == len(FIRST) and not retry.path.exists(), 'The first checkpoint changed.')
    require(not current.directory.exists(), 'The first session retained its temporary directory.')
    intake.unlink()
    app = application.LibraryApp(app.root)
    registry = registry_factory(app)
    require(registry.cache_identity(voice_id) == identity, 'The registered voice changed after reopening.')
    state = reading_state.ReadingState(app.root)
    desk = reading_desk.ReadingDesk(app, workspace, imported['edition'])
    require(desk.validate(state.resume(workspace, imported['edition'])) == page, 'The reading location did not resume.')
    require(state.bookmarks(workspace, imported['edition']) == (bookmark,), 'The bookmark did not persist.')
    positions = live_speech.SpeechPositionStore(app.root)
    require(positions.load(TEXT, page.location) == saved, 'The saved speech cursor changed.')
    changed = TEXT.replace('за́мок', 'замо́к')
    require(changed != TEXT and positions.load(changed, page.location) is None,
            'A changed source adopted the old speech cursor.')
    before = tuple(scratch.iterdir())
    try:
        unexpected = live_speech.SpeechSession(app.root, changed, settings,
            live_speech.SpeechSelection(0, len(changed)), location=page.location,
            registry=registry, temporary_parent=scratch)
    except ValueError as error:
        require('immutable source location' in str(error), 'Changed source failed for an unrelated reason.')
    else:
        unexpected.close()
        raise AssertionError('Changed text was accepted against the original source identity.')
    require(set(scratch.iterdir()) == set(before), 'Changed-source rejection created temporary PCM state.')
    controls.append('changed_source')

    with owned_session(session(start=saved['cursor'])) as current:
        second = current.render_next()
        records.append(dict(case='second_after_reopen', **retain_excerpt(
            second, SECOND, output / 'second_after_reopen.wav')))
        require(current.pin_playback() == second, 'The resumed PCM could not be pinned.')
        current.check_playback()
        current.release(completed=True)
        require(current.checkpoint()['cursor'] == len(TEXT), 'The final speech cursor is not exact.')
        require(current.render_next() is None and not second.path.exists(), 'End of source did not settle.')
    require(not current.directory.exists(), 'The final session retained its temporary directory.')
    require(positions.load(TEXT, page.location)['cursor'] == len(TEXT), 'The durable final cursor differs.')
    require(retained.read_bytes() == raw, 'Reading changed the retained original source bytes.')
    check()
    return dict(records=records, rejected=controls, voice_id=voice_id, voice_identity=identity,
                original_sha256=digest(raw), bookmark='PASS', resume='PASS',
                final_cursor=len(TEXT), temporary_sessions_removed=True,
                completion='explicit test acknowledgement', physical_playback='NOT_RUN')


def checked_process(command, **kwargs):
    from carr_library.audio.capture_process import run_process, wait_for_cleanup
    from carr_library.audio.capture_types import AudioCleanupPending
    try:
        return run_process(command, owned_tree=True, **kwargs)
    except AudioCleanupPending as error:
        try:
            wait_for_cleanup(error)
        except BaseException as secondary:
            error.add_note('Owned child cleanup wait also reported: ' + str(secondary))
        raise


def public_piper_voice(registry, engine_id, manifest):
    """Admit all three voices of this exact registered public Piper manifest."""
    voices = registry.voices()
    prefix = engine_id + ':' + manifest.manifest_sha256[:24] + ':speaker:'
    require([voice.id for voice in voices] == [prefix + str(i) for i in range(3)]
            and all(voice.engine == engine_id and voice.languages == ('uk',) for voice in voices),
            'Unexpected public Piper speaker inventory.')
    return voices[0]


def public_reference(app, work, output, product, ffmpeg, ffmpeg_sha, check):
    from carr_library.audio import engines
    from carr_library.audio.capture_types import AudioBudget
    from carr_library.audio.ffmpeg import exact_resample_filters
    from carr_library.audio.jobs import verified_reader
    from carr_library.audio.model_manifest import LocalModelManifest, digest_file
    from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry

    setup_path = product / 'carr-library/packaging/setup_local_piper.py'
    setup_sha = checked_source(product, setup_path)
    spec = importlib.util.spec_from_file_location('res02_existing_public_piper_setup', setup_path)
    setup = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(setup)
    prepared = setup.prepare(work / 'public-piper')
    manifest = LocalModelManifest.load(Path(prepared['manifest']), engine='piper',
                                      expected_sha256=prepared['manifest_sha256'])
    before = manifest.verify(require_complete=True, require_unlinked=True, cancelled=check)
    raw_provenance = (manifest.root / 'setup-provenance.json').read_bytes()
    provenance = json.loads(raw_provenance)
    require(manifest.revision == setup.MODEL_REVISION
            and provenance['piper_wheel_sha256'] == setup.PIPER_SHA256
            and provenance['revision'] == setup.MODEL_REVISION,
            'The public reference model differs from the existing pinned setup.')
    for name, (size, checksum, _) in setup.MODEL_ASSETS.items():
        require(dict(manifest.files).get('voices/' + name) == checksum
                and (manifest.root / 'voices' / name).stat().st_size == size,
                'The public reference model asset changed.')
    profile = EngineProfileStore(app.root).register(manifest.path, name='Public synthetic reference only',
                                                  expected_sha256=manifest.manifest_sha256)
    engine_id = 'local-' + profile.id
    configured = configured_voice_registry(app.root)
    registry = engines.VoiceRegistry((configured.engines[engine_id],))
    voice = public_piper_voice(registry, engine_id, manifest)
    identity = registry.cache_identity(voice.id)
    original = output / 'public_piper_reference_22050.wav'
    started = monotonic()
    registry.synthesize(REFERENCE_TEXT, original, voice=voice.id, language='uk', volume=1, cancelled=check)
    raw, original_info = pcm_snapshot(original, 22050, minimum_seconds=3, maximum_seconds=30)
    require(registry.cache_identity(voice.id) == identity, 'The public reference voice changed during synthesis.')
    target = output / 'public_piper_reference_24000.wav'
    expected_frames = round(original_info['frames'] * SAMPLE_RATE / 22050)
    with verified_reader(ffmpeg):
        require(digest_file(ffmpeg, cancelled=check) == ffmpeg_sha, 'The explicitly selected FFmpeg changed.')
        checked_process([str(ffmpeg), '-nostdin', '-hide_banner', '-loglevel', 'error',
            '-protocol_whitelist', 'file', '-i', str(original), '-map', '0:a:0',
            '-af', ','.join(exact_resample_filters(22050, original_info['frames'], SAMPLE_RATE, expected_frames)),
            '-ac', '1', '-ar', str(SAMPLE_RATE), '-c:a', 'pcm_s16le', '-map_metadata', '-1',
            '-f', 'wav', '-n', str(target)],
            budget=AudioBudget(timeout=60, max_output_bytes=2 * 1024**2, max_log_bytes=1024**2,
                               reserve_disk_bytes=64 * 1024**2),
            watch=(target,), cancelled=check)
        require(digest_file(ffmpeg, cancelled=check) == ffmpeg_sha, 'FFmpeg changed while converting the reference.')
    converted, converted_info = pcm_snapshot(target, SAMPLE_RATE, minimum_seconds=3, maximum_seconds=30)
    require(converted_info['frames'] == expected_frames, 'Reference conversion changed its exact frame allowance.')
    require(original.read_bytes() == raw, 'The original generated Piper reference changed.')
    require(manifest.verify(require_complete=True, require_unlinked=True, cancelled=check) == before,
            'The complete public Piper runtime changed.')
    with (output / 'public_reference.txt').open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(REFERENCE_TEXT)
    with (output / 'public-piper-manifest.json').open('xb') as stream:
        stream.write(manifest.path.read_bytes())
    with (output / 'public-piper-provenance.json').open('xb') as stream:
        stream.write(raw_provenance)
    receipt = dict(source='existing pinned public Ukrainian Piper setup', setup_sha256=setup_sha,
        transcript=REFERENCE_TEXT, transcript_sha256=digest(REFERENCE_TEXT.encode('utf-8')),
        voice_id=voice.id, voice_identity=identity, model_revision=setup.MODEL_REVISION,
        manifest_sha256=manifest.manifest_sha256, native_inference='Piper registered adapter',
        original=original_info, converted=converted_info, ffmpeg_sha256=ffmpeg_sha,
        seconds=round(monotonic() - started, 3), private_recording_input=False, listening='NOT_RUN')
    save(output / 'public-reference.json', receipt)
    return target, receipt


def finish_report(output, report, failure=None):
    try:
        files, total = {}, 0
        for path in sorted(output.iterdir()):
            require(path.is_file() and not path.is_symlink(), 'Unexpected reader evidence entry.')
            raw = path.read_bytes()
            total += len(raw)
            require(len(files) < 32 and total <= 64 * 1024**2, 'Reader evidence exceeded its byte allowance.')
            files[path.name] = dict(bytes=len(raw), sha256=digest(raw))
        report['files'] = files
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note('Evidence inventory also failed: ' + str(error))
    if failure is not None:
        report['status'] = 'FAIL'
        report['error'] = dict(type=type(failure).__name__, message=str(failure),
                               notes=getattr(failure, '__notes__', []))
    try:
        save(output / 'reader-evidence.json', report)
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note('Reader evidence publication also failed: ' + str(error))
    if failure is not None:
        raise failure


def run(args, product, control):
    from carr_library import application
    from carr_library.audio import engines, kx47_omnivoice as omni
    from carr_library.audio.jobs import checked_directory
    from carr_library.audio.model_manifest import LocalModelManifest, local_path
    from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry
    import res01_omnivoice_acceptance as existing

    require(sys.platform == 'win32' and struct.calcsize('P') == 8 and sys.version_info[:2] == (3, 11),
            'The real reader probe requires Windows x64 CPython 3.11.')
    require(args.allow_public_reference and args.personal_noncommercial,
            'Explicit public-reference preparation and the existing model terms are required.')
    require(omni._DEVICE.fullmatch(args.device), 'Choose CPU or an explicit Vulkan device.')
    require(re.fullmatch('[0-9a-f]{64}', args.ffmpeg_sha256), 'Bind the selected FFmpeg to its actual SHA256.')
    toolkit = local_path(args.toolkit)
    ffmpeg = local_path(args.ffmpeg)
    work_parent = checked_directory(local_path(args.work_parent))
    for item in (toolkit, ffmpeg):
        require(not any(item.is_relative_to(root) or root.is_relative_to(item)
                        for root in (product, control, args.output)),
                'Runtime inputs must be separate from source and evidence.')
    args.output.mkdir(parents=True, exist_ok=False)
    report = dict(schema='res02-omnivoice-reader-source/1', status='FAIL',
        product_commit=PRODUCT_COMMIT, product_tree=PRODUCT_TREE, product_source_tree=PRODUCT_SOURCE,
        control_commit=args.control_commit, python=sys.version, platform=sys.platform,
        cooperative_deadline_seconds=args.timeout,
        private_recording_input=False, native_keyboard='NOT_RUN', physical_playback='NOT_RUN',
        nvda='NOT_RUN', listening='NOT_RUN', acoustic_stress='NOT_DECIDED',
        application_build='NOT_RUN', installed_application='NOT_RUN', distribution='NOT_CLEARED')
    failure, started = None, monotonic()
    def check():
        if monotonic() - started > args.timeout:
            raise TimeoutError('The explicit reader qualification deadline expired.')
        return False
    try:
        report['profile_registration_helper_sha256'] = checked_source(product, Path(existing.__file__))
        # Refuse unavailable/unmatched native assets before preparing the public reference.
        with omni._runtime(toolkit, check) as (_, _, interpreter_sha, languages):
            require('uk' in languages, 'The exact toolkit does not declare Ukrainian.')
        report['toolkit'] = dict(runtime_hashes=dict(omni._ASSETS), interpreter_sha256=interpreter_sha,
                                 device_requested=args.device, actual_device='NOT_INDEPENDENTLY_MEASURED')
        save(args.output / 'native-preflight.json', report['toolkit'])
        with owned_workspace(work_parent) as work:
            require(not any(work.is_relative_to(root) or root.is_relative_to(work)
                            for root in (product, control, toolkit, args.output)),
                    'Owned work must be separate from source, runtime and evidence.')
            app = application.LibraryApp(work / 'library')
            reference, receipt = public_reference(app, work, args.output, product, ffmpeg,
                                                  args.ffmpeg_sha256, check)
            report['reference'] = receipt
            profile = existing.register_preflight_profile(omni, EngineProfileStore(app.root),
                reference, REFERENCE_TEXT, toolkit, work / 'omni-profile', languages=('uk',),
                device=args.device, reference_sha=receipt['converted']['sha256'],
                interpreter_sha=interpreter_sha)
            manifest = LocalModelManifest.load(work / 'omni-profile/manifest.json', engine=omni.ENGINE,
                                              expected_sha256=profile.manifest_sha256)
            before = manifest.verify(require_complete=True, require_unlinked=True, cancelled=check)
            engine_id, voice_id = 'local-' + profile.id, 'local-' + profile.id + ':voice'
            def selected_registry(current):
                configured = configured_voice_registry(current.root)
                engine = configured.engines[engine_id]
                require(type(engine) is omni.OmniVoiceEngine, 'The selected engine is not the exact OmniVoice adapter.')
                return engines.VoiceRegistry((engine,))
            report['reader'] = reader_scenario(app, work, args.output, selected_registry, voice_id, check=check)
            require(manifest.verify(require_complete=True, require_unlinked=True, cancelled=check) == before,
                    'The generated OmniVoice profile changed.')
            require(digest(reference.read_bytes()) == receipt['converted']['sha256'],
                    'The generated public reference changed.')
            with omni._runtime(toolkit, check, interpreter_sha=interpreter_sha):
                pass
            report['profile_manifest_sha256'] = profile.manifest_sha256
        require(not work.exists(), 'The owned reader workspace did not settle.')
        report['module_origins'] = loaded_origins(product)
        source_identity(product, PRODUCT_COMMIT, product=True)
        source_identity(control, args.control_commit)
        report['actual_inference'] = 'three reader utterances through the registered pinned OmniVoice adapter'
        report['status'] = 'APPLICATION_PATH_PASS'
    except BaseException as error:
        failure = error
    report['seconds'] = round(monotonic() - started, 3)
    finish_report(args.output, report, failure)
    print(json.dumps(dict(status=report['status'], product_commit=PRODUCT_COMMIT,
                         reader_utterances=len(report['reader']['records'])), ensure_ascii=True))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product', type=Path, required=True, help='Separate immutable product repository checkout.')
    parser.add_argument('--control-commit', required=True)
    parser.add_argument('--toolkit', type=Path, required=True, help='Existing exact KX-47 package; never downloaded here.')
    parser.add_argument('--ffmpeg', type=Path, required=True)
    parser.add_argument('--ffmpeg-sha256', required=True)
    parser.add_argument('--work-parent', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--device', required=True)
    parser.add_argument('--allow-public-reference', action='store_true')
    parser.add_argument('--personal-noncommercial', action='store_true')
    parser.add_argument('--timeout', type=int, default=3600)
    args = parser.parse_args(argv)
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            'Invoke the source reader probe with -I -B -X utf8.')
    require(120 <= args.timeout <= 7200, 'Choose a bounded 120–7200 second deadline.')
    product = args.product.resolve(strict=True)
    control = Path(__file__).resolve().parents[2]
    args.output = args.output.resolve()
    require(product != control and not any(args.output.is_relative_to(root) or root.is_relative_to(args.output)
                                           for root in (product, control)),
            'Use separate product, control and evidence directories.')
    source_identity(product, PRODUCT_COMMIT, product=True)
    source_identity(control, args.control_commit)
    checked_source(control, Path(__file__))
    for name in ('carr_library', 'bootstrap'):
        require(name not in sys.modules and importlib.util.find_spec(name) is None,
                'An ambient application package was present before source admission.')
    sys.path[:0] = [str(product / 'carr-library/src'), str(product / 'carr-library'),
                   str(product / 'carr-library/scripts')]
    run(args, product, control)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
