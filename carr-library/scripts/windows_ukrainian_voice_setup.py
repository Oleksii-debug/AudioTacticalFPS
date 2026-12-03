"""Qualify the installed end-user setup and existing standalone Piper reader.

Downloads and synthetic PCM stay in the runner's private temporary directory.
Only JSON/log receipts leave it. PCM checks are not a listening-quality claim.
"""
from __future__ import annotations

import argparse
import array
import hashlib
import importlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
import wave


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def pcm(path):
    with wave.open(str(path), 'rb') as stream:
        frames, rate, channels, width = (stream.getnframes(), stream.getframerate(),
                                        stream.getnchannels(), stream.getsampwidth())
        samples = array.array('h', stream.readframes(frames))
    assert rate == 22050 and channels == 1 and width == 2 and frames > rate // 10
    peak = max(abs(value) for value in samples)
    rms = (sum((value / 32768) ** 2 for value in samples) / len(samples)) ** .5
    assert peak > 0 and rms > .0001
    return {'frames': frames, 'sample_rate': rate, 'channels': channels, 'pcm_bits': width * 8,
            'peak': peak, 'rms': rms, 'sha256': digest(path)}


def run(source, private, evidence):
    assert sys.platform == 'win32' and sys.version_info[:2] == (3, 11)
    assert sys.flags.isolated and sys.flags.dont_write_bytecode
    source = source.resolve(strict=True)
    private.mkdir(parents=True, exist_ok=False)
    evidence.mkdir(parents=True, exist_ok=True)
    results = []
    summary = {
        'schema': 'res02-installed-ukrainian-voice-setup/1',
        'commit': subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'],
                                          text=True).strip(),
        'status': 'RUNNING', 'modules': {}, 'results': results,
        'listening_quality': 'NOT_RUN', 'stress_acoustic_quality': 'NOT_RUN',
        'physical_keyboard': 'NOT_RUN', 'nvda': 'NOT_RUN',
        'physical_audio_device': 'NOT_RUN', 'native_egress': 'NOT_MEASURED',
        'full_sealed_bundle_bootstrap': 'SEPARATE_GATE',
        'public_redistribution': 'NOT_CLEARED',
    }
    receipt = evidence / 'installed-ukrainian-voices.json'

    def record(case, callback):
        row = {'case': case, 'status': 'FAIL'}
        started = time.monotonic()
        try:
            row.update(callback() or {})
            row['status'] = 'PASS'
        except BaseException as error:
            row.update(error_type=type(error).__name__, error=str(error))
            raise
        finally:
            row['seconds'] = round(time.monotonic() - started, 3)
            results.append(row)
            save(receipt, summary)
            print(json.dumps(row, ensure_ascii=False), flush=True)

    try:
        # An installed module must match this checkout, without importing it.
        for name in ('carr_library.audio.engines', 'carr_library.audio.model_manifest',
                     'carr_library.runtime_settings', 'carr_library.reader.live_speech'):
            module = importlib.import_module(name)
            actual = Path(module.__file__).resolve(strict=True)
            expected = source / 'src' / (name.replace('.', '/') + '.py')
            assert actual.is_relative_to(Path(sys.prefix).resolve())
            assert not actual.is_relative_to(source)
            assert digest(actual) == digest(expected), name
            summary['modules'][name] = {'sha256': digest(actual), 'installed': True}

        from carr_library.application import LibraryApp
        from carr_library.audio.engines import EngineUnavailable
        from carr_library.preferences import remember_directory
        from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry

        selected = LibraryApp(private / 'selected-library').root
        other = LibraryApp(private / 'other-library').root
        remember_directory(other)
        before = set(configured_voice_registry(selected).engines)
        program = private / 'program'
        helper_root = program / 'tools' / 'ukrainian-voices'
        helper_root.mkdir(parents=True)
        helper_names = ('setup_ukrainian_voices.py', 'prepare_piper_voice.py', 'piper-windows.lock.json')
        for name in helper_names:
            shutil.copyfile(source / 'packaging' / name, helper_root / name)
        summary['helpers'] = {name: digest(helper_root / name) for name in helper_names}
        destination = private / 'voices'
        command = [sys.executable, '-I', '-B', '-X', 'utf8',
                   str(helper_root / 'setup_ukrainian_voices.py'), '--download',
                   '--library', str(selected), '--output', str(destination)]

        def setup():
            completed = subprocess.run(command, cwd=private, text=True, encoding='utf-8',
                                       capture_output=True, timeout=1000)
            (evidence / 'setup.log').write_text(completed.stdout + completed.stderr, encoding='utf-8')
            assert completed.returncode == 0, 'See setup.log'
            profiles = EngineProfileStore(selected).snapshot().profiles
            assert len(profiles) == 1 and profiles[0].engine == 'piper' and profiles[0].enabled
            assert EngineProfileStore(other).snapshot().profiles == ()
            reviewed = EngineProfileStore(selected).admit(profiles[0].id, engine='piper')
            assert reviewed.manifest.settings['cli'] == 'standalone'
            assert reviewed.manifest.settings['speaker_ids'] == [0, 1, 2]
            verified = reviewed.manifest.verify(require_complete=True, require_unlinked=True)
            assert verified['files'] == 366
            assert (destination / 'runtime/MODEL_CARD').is_file()
            assert (destination / 'runtime/PIPER_LICENSE').is_file()
            return {'manifest_sha256': reviewed.manifest.manifest_sha256,
                    'files': verified['files'], 'bytes': verified['bytes'],
                    'explicit_library_registered': True, 'saved_other_library_unchanged': True}

        record('installed-helper-download-prepare-register', setup)
        profile = EngineProfileStore(selected).snapshot().profiles[0]
        registry = configured_voice_registry(selected)
        assert before.issubset(set(registry.engines))
        identity = 'local-' + profile.id
        voices = [voice for voice in registry.voices() if voice.engine == identity]
        assert len(voices) == 3 and len({voice.id for voice in voices}) == 3

        output = private / 'synthetic-pcm'
        output.mkdir()
        for index, voice in enumerate(voices):
            assert voice.languages == ('uk-UA',)
            assert registry.cache_identity(voice.id)['speaker_id'] == index
            for suffix, sentence in (
                ('plain', 'Привіт! Україна.'),
                ('stress-a', 'За́мок.'),
                ('stress-o', 'Замо́к.'),
            ):
                target = output / (str(index) + '-' + suffix + '.wav')

                def speak(voice=voice, sentence=sentence, target=target):
                    registry.synthesize(sentence, target, voice=voice.id, language='uk-UA', volume=.8)
                    return {**pcm(target), 'voice_name': voice.name, 'speaker_id': index,
                            'text_sha256': hashlib.sha256(sentence.encode('utf-8')).hexdigest()}

                record('speaker-' + str(index) + '/' + suffix, speak)

        voice = voices[0]

        def controls():
            target = output / 'rate-volume.wav'
            registry.synthesize('Україна.', target, voice=voice.id, language='uk-UA', rate=3, volume=.5)
            return pcm(target)

        record('explicit-native-rate-volume', controls)

        for label, sentence, language in (
            ('foreign-language', 'English.', 'en-US'),
            ('mixed-incompatible-text', 'Україна hello', 'uk-UA'),
            ('unsupported-numerals', '42', 'uk-UA'),
        ):
            def rejected(label=label, sentence=sentence, language=language):
                target = output / (label + '.wav')
                try:
                    registry.synthesize(sentence, target, voice=voice.id, language=language)
                except EngineUnavailable:
                    pass
                else:
                    raise AssertionError('The selected voice unexpectedly substituted unsupported speech.')
                assert not target.exists()
                return {'rejected': True, 'output_absent': True}
            record(label, rejected)

        def reader_cursor():
            from carr_library.reader.live_speech import (
                SpeechSession, SpeechSettings, SpeechSelection, SpeechPositionStore,
            )
            text = 'Привіт! Україна.'
            original = hashlib.sha256(text.encode('utf-8')).hexdigest()
            settings = SpeechSettings(voice.id, 'uk-UA')
            session = SpeechSession(selected, text, settings, SpeechSelection(0, len(text)),
                                    registry=registry, temporary_parent=private)
            try:
                first = session.render_next()
                assert first is not None
                inspected = pcm(first.path)
                session.pin_playback()
                session.release(completed=False)
                assert session.cursor == 0
                session.checkpoint()
                repeated = session.render_next()
                assert repeated is not None and repeated.text_sha256 == first.text_sha256
                session.pin_playback()
                end = repeated.selection.end
                session.release(completed=True)
                assert session.cursor == end
                session.checkpoint()
            finally:
                session.close()
            saved = SpeechPositionStore(selected).load(text)
            assert saved['cursor'] == end and 0 < end < len(text)
            resumed = SpeechSession(selected, text, settings, SpeechSelection(end, len(text)),
                                    registry=registry, temporary_parent=private)
            try:
                following = resumed.render_next()
                assert following is not None and following.selection.start >= end
                pcm(following.path)
            finally:
                resumed.close()
            assert hashlib.sha256(text.encode('utf-8')).hexdigest() == original
            return {'first_pcm': inspected, 'cursor_after_uncompleted_release': 0,
                    'cursor_after_explicit_completion': end,
                    'restored_cursor': saved['cursor'], 'source_unchanged': True,
                    'device_playback': 'NOT_RUN', 'completion_acknowledgement': 'API_PROTOCOL_TEST'}

        record('actual-reader-pcm-cursor-release-resume', reader_cursor)
        assert not list(output.glob('.speech-*'))
        summary['status'] = 'PASS'
    except BaseException:
        summary['status'] = 'FAIL'
        raise
    finally:
        save(receipt, summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--private', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args()
    run(args.source, args.private, args.evidence)


if __name__ == '__main__':
    main()
