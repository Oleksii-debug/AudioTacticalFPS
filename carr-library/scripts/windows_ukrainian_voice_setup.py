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
import os
from pathlib import Path
import shutil
import subprocess
import struct
import sys
import time
import types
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


def pe_imports(path):
    """Read the actual x64 import tables; a runner's system DLLs cannot hide gaps."""
    raw = path.read_bytes()
    assert len(raw) >= 64 and raw[:2] == b'MZ'
    pe = struct.unpack_from('<I', raw, 60)[0]
    assert raw[pe:pe + 6] == b'PE\0\0\x64\x86'
    count, optional_size = (struct.unpack_from('<H', raw, pe + offset)[0] for offset in (6, 20))
    optional = pe + 24
    assert struct.unpack_from('<H', raw, optional)[0] == 0x20B and count <= 128
    directories = struct.unpack_from('<I', raw, optional + 108)[0]
    sections = []
    for index in range(count):
        at = optional + optional_size + index * 40
        virtual_size, address, size, offset = struct.unpack_from('<IIII', raw, at + 8)
        sections.append((address, max(virtual_size, size), offset, size))

    def position(rva, length=1):
        for address, extent, offset, size in sections:
            if address <= rva < address + extent:
                assert rva - address + length <= size
                value = offset + rva - address
                assert value + length <= len(raw)
                return value
        raise AssertionError('PE import address is outside a file-backed section.')

    def name(rva):
        start = position(rva)
        end = raw.find(b'\0', start, min(start + 261, len(raw)))
        assert end > start
        return raw[start:end].decode('ascii').casefold()

    imported = set()
    for number, stride, name_offset in ((1, 20, 12), (13, 32, 4)):
        if directories <= number:
            continue
        rva, size = struct.unpack_from('<II', raw, optional + 112 + number * 8)
        if not rva:
            continue
        assert stride <= size <= 1024 * 1024
        for index in range(min(size // stride, 4096)):
            at = position(rva + index * stride, stride)
            values = struct.unpack_from('<' + 'I' * (stride // 4), raw, at)
            if not any(values):
                break
            name_rva = struct.unpack_from('<I', raw, at + name_offset)[0]
            if number == 13:
                assert values[0] & 1, 'Expected RVA-based x64 delay imports.'
            imported.add(name(name_rva))
        else:
            raise AssertionError('PE import descriptors are not terminated.')
    return sorted(imported)


def run(source, private, evidence, *, installed_program=None):
    assert sys.platform == 'win32' and sys.version_info[:2] == (3, 11)
    assert sys.flags.isolated and sys.flags.dont_write_bytecode
    source = source.resolve(strict=True)
    private = private.absolute()
    private.mkdir(parents=True, exist_ok=False)
    evidence.mkdir(parents=True, exist_ok=True)
    for variable, name in (('LOCALAPPDATA', 'owner-local'), ('APPDATA', 'owner-roaming')):
        directory = private / name
        directory.mkdir()
        os.environ[variable] = str(directory)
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
        program = (installed_program.resolve(strict=True) if installed_program is not None
                   else private / 'program')
        helper_root = program / 'tools' / 'ukrainian-voices'
        helper_names = ('setup_ukrainian_voices.py', 'prepare_piper_voice.py', 'piper-windows.lock.json')
        if installed_program is None:
            helper_root.mkdir(parents=True)
            for name in helper_names:
                shutil.copyfile(source / 'packaging' / name, helper_root / name)
            summary['helper_layout'] = 'copied-source-tools-with-installed-package'
        else:
            assert Path(sys.prefix).resolve() == (program / '.venv').resolve(strict=True)
            for name in helper_names:
                assert digest(helper_root / name) == digest(source / 'packaging' / name), name
            summary['helper_layout'] = 'actual-prepared-installed-bundle'
        summary['helpers'] = {name: digest(helper_root / name) for name in helper_names}
        destination = private / 'voices'
        command = [sys.executable, '-I', '-B', '-X', 'utf8',
                   str(helper_root / 'setup_ukrainian_voices.py'), '--download',
                   '--library', str(selected), '--output', str(destination)]
        setup_cwd, confirmation = private, None
        if installed_program is not None:
            # Run the ordinary shipped command exactly as an owner opens it.
            # Its saved library is explicit in the confirmation shown to the owner.
            remember_directory(selected)
            launcher = program / 'SetupUkrainianVoices.cmd'
            assert launcher.read_bytes() == (source / 'packaging' / launcher.name).read_bytes()
            command = [str(Path(os.environ['SystemRoot']) / 'System32/cmd.exe'),
                       '/d', '/c', '.\\SetupUkrainianVoices.cmd']
            setup_cwd, confirmation = program, 'ТАК\n\n'
            summary['owner_entrypoint'] = 'SetupUkrainianVoices.cmd with explicit ТАК confirmation'

        def setup():
            nonlocal destination
            completed = subprocess.run(command, cwd=setup_cwd, input=confirmation,
                                       text=True, encoding='utf-8', errors='replace',
                                       capture_output=True, timeout=1000)
            captured = completed.stdout + completed.stderr
            (evidence / 'setup.log').write_text(captured, encoding='utf-8')
            if completed.returncode:
                print(captured[-16000:], flush=True)
                raise AssertionError('Shipped voice setup exited ' + str(completed.returncode)
                                     + '; bounded output is printed above and retained in setup.log.')
            profiles = EngineProfileStore(selected).snapshot().profiles
            assert len(profiles) == 1 and profiles[0].engine == 'piper' and profiles[0].enabled
            assert EngineProfileStore(other).snapshot().profiles == ()
            reviewed = EngineProfileStore(selected).admit(profiles[0].id, engine='piper')
            assert reviewed.manifest.settings['cli'] == 'standalone'
            assert reviewed.manifest.settings['speaker_ids'] == [0, 1, 2]
            destination = reviewed.manifest.root.parent
            verified = reviewed.manifest.verify(require_complete=True, require_unlinked=True)
            provenance = json.loads((destination / 'runtime/PROVENANCE.json').read_text(encoding='utf-8'))
            assert 'native_dependencies' not in provenance
            assert verified['files'] == 366
            imports = {path.name: pe_imports(path) for path in (destination / 'runtime').iterdir()
                       if path.suffix.casefold() in ('.exe', '.dll')}
            required = sorted({name for names in imports.values() for name in names
                               if name.startswith(('msvcp', 'vcruntime', 'concrt', 'vcomp'))})
            system_dependencies = []
            if installed_program is not None:
                native_path = program / 'tools/native-setup/setup_local_native.py'
                raw = native_path.read_bytes()
                assert digest(native_path) == digest(source / 'packaging/setup_local_native.py')
                sealed = json.loads((program / 'bundle-manifest.json').read_text(encoding='utf-8'))
                assert hashlib.sha256(raw).hexdigest() == sealed['files']['tools/native-setup/setup_local_native.py']
                native = types.ModuleType('qualified_official_system_runtime')
                native.__file__ = str(native_path)
                exec(compile(raw, str(native_path), 'exec'), native.__dict__)
                checked_system = native._native_check()
                assert checked_system['status'] == 'PASS'
                save(evidence / 'piper-system-prerequisite.json', checked_system)
                system = native._system_directory()
                for name in required:
                    assert not (destination / 'runtime' / name).exists(), 'Unexpected private VC payload.'
                    path = system / name
                    native._plain(path, private=False)
                    version = native._file_version(path)
                    assert version >= native.VERSION, ('Outdated system Piper dependency', name, version)
                    system_dependencies.append({'name': name, 'path': str(path), 'version': list(version)})
            save(evidence / 'piper-native-imports.json', {
                'imports': imports, 'required_vc_dlls': required,
                'private_copies': [], 'system_dependencies': system_dependencies,
            })
            assert (destination / 'runtime/MODEL_CARD').is_file()
            assert (destination / 'runtime/PIPER_LICENSE').is_file()
            return {'manifest_sha256': reviewed.manifest.manifest_sha256,
                    'files': verified['files'], 'bytes': verified['bytes'],
                    'explicit_library_registered': installed_program is None,
                    'saved_library_registered': installed_program is not None,
                    'other_library_unchanged': True,
                    'private_native_dependencies': False,
                    'verified_system_dependencies': system_dependencies}

        record('installed-helper-download-prepare-register', setup)
        profile = EngineProfileStore(selected).snapshot().profiles[0]
        registry = configured_voice_registry(selected)
        assert before.issubset(set(registry.engines))
        identity = 'local-' + profile.id
        voices = [voice for voice in registry.voices() if voice.engine == identity]
        assert len(voices) == 3 and len({voice.id for voice in voices}) == 3

        def reopened_registry():
            code = (
                'import json, pathlib, sys\n'
                'from carr_library.runtime_settings import configured_voice_registry\n'
                'registry = configured_voice_registry(pathlib.Path(sys.argv[1]))\n'
                'print(json.dumps([v.id for v in registry.voices() '
                'if v.engine == "local-" + sys.argv[2]]))\n'
            )
            child = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-c',
                                    code, str(selected), profile.id],
                                   cwd=private, text=True, encoding='utf-8',
                                   capture_output=True, timeout=180)
            assert child.returncode == 0, child.stderr[-4000:]
            assert json.loads(child.stdout) == [voice.id for voice in voices]
            return {'fresh_process': True, 'stable_voice_ids': [voice.id for voice in voices]}

        record('registered-voices-persist-after-process-restart', reopened_registry)
        if installed_program is not None:
            def repeated_decline():
                store = EngineProfileStore(selected)
                before_profiles = store.path.read_bytes()
                folders = sorted(path.name for path in destination.parent.iterdir())
                repeated = subprocess.run(command, cwd=setup_cwd, input='NO\n\n',
                                          text=True, encoding='utf-8', errors='replace',
                                          capture_output=True, timeout=60)
                captured = repeated.stdout + repeated.stderr
                (evidence / 'repeat-decline.log').write_text(captured, encoding='utf-8')
                assert repeated.returncode == 0, captured[-4000:]
                assert store.path.read_bytes() == before_profiles
                assert sorted(path.name for path in destination.parent.iterdir()) == folders
                return {'existing_profiles_unchanged': True, 'runtime_folders_unchanged': True}
            record('repeated-owner-command-decline-is-read-only', repeated_decline)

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
    parser.add_argument('--installed-program', type=Path,
                        help='Prepared bundle app with its actual .venv and tools; no helper copy.')
    args = parser.parse_args()
    run(args.source, args.private, args.evidence, installed_program=args.installed_program)


if __name__ == '__main__':
    main()
