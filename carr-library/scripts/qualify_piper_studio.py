"""Exercise an explicitly prepared public Piper model through ordinary Studio.

No assets are downloaded and no user library is opened. The destination must
be new. All text is authored here for this acceptance scenario. Speech quality
and physical/NVDA playback remain separate from this automated runtime proof.
"""
from __future__ import annotations

import argparse
from array import array
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import time
import traceback


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


class ObservedRegistry:
    """Record real calls while delegating admission, synthesis and cache identity."""
    def __init__(self, registry):
        self.registry, self.calls = registry, []

    def __getattr__(self, name):
        return getattr(self.registry, name)

    def synthesize(self, text, output, **settings):
        started = time.monotonic()
        result = self.registry.synthesize(text, output, **settings)
        self.calls.append({'text_sha256': hashlib.sha256(text.encode()).hexdigest(),
                           'voice': settings['voice'], 'language': settings['language'],
                           'pcm_sha256': sha(output), 'elapsed_seconds': time.monotonic() - started})
        return result


def load_acceptance_helper(product, relative, name):
    """Load an existing acceptance helper without adding checkout paths."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, product / relative)
    if spec is None or spec.loader is None:
        raise RuntimeError('The required installed acceptance helper is unavailable.')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def admit_installed(args, product):
    """Reuse the ordinary installed desktop and wheel-record admission."""
    import importlib.metadata
    desktop = load_acceptance_helper(product, 'scripts/windows_installed_desktop_smoke.py',
                                     '_piper_installed_desktop_acceptance')
    bundle, manifest_digest = desktop.admit(args)
    import carr_library
    origin = load_acceptance_helper(product, 'scripts/windows_automatic_ocr_smoke.py',
                                    '_piper_installed_record_acceptance')
    package = origin._installed_package_root(
        importlib.metadata.distributions(), carr_library.__file__, product)
    expected = (bundle / '.venv/Lib/site-packages/carr_library').resolve(strict=True)
    if package != expected:
        raise AssertionError('The imported Studio package belongs to another installation.')
    return package, {'bundle': str(bundle), 'manifest_sha256': manifest_digest,
                     'interpreter': str(Path(sys.executable).resolve(strict=True)),
                     'package_root': str(package), 'source_commit': args.source_commit}


def installed_modules(package, product, *, require_studio=False):
    """Bind all loaded product modules to installed files and candidate bytes."""
    hashes = {}
    expected_source = product / 'src/carr_library'
    for name, module in tuple(sys.modules.items()):
        if name != 'carr_library' and not name.startswith('carr_library.'):
            continue
        relative = Path(*name.split('.')[1:])
        filename = getattr(module, '__file__', None)
        if filename is None:
            origins = [Path(path).resolve(strict=True) for path in module.__path__]
            if origins != [package / relative]:
                raise AssertionError('Namespace package is outside the installed wheel: ' + name)
            continue
        relative = relative / '__init__.py' if hasattr(module, '__path__') else relative.with_suffix('.py')
        actual = Path(filename).resolve(strict=True)
        if actual != package / relative:
            raise AssertionError('Module is outside the installed wheel: ' + name)
        digest = sha(actual)
        if digest != sha(expected_source / relative):
            raise AssertionError('Installed module differs from the selected source: ' + name)
        hashes[name] = digest
    required = ('carr_library',)
    if require_studio:
        required += ('carr_library.ui.audio_studio', 'carr_library.runtime_settings',
                     'carr_library.audio.backup', 'carr_library.audio.engines',
                     'carr_library.audio.model_manifest', 'carr_library.audio.production',
                     'carr_library.audio.ffmpeg', 'carr_library.audio.mp3_gapless',
                     'carr_library.audio.piper_module_worker')
    for name in required:
        if name not in hashes:
            raise AssertionError('Required installed Studio module was not executed: ' + name)
    return hashes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--ffmpeg', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--kernel-offline', action='store_true')
    parser.add_argument('--bundle', type=Path, help='Require this actual installed Windows bundle.')
    parser.add_argument('--source-commit', help='Exact source commit of the selected installed bundle.')
    args = parser.parse_args()
    if (args.bundle is None) != (args.source_commit is None):
        parser.error('--bundle and --source-commit must be supplied together.')
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    report = {'status': 'RUNNING', 'platform': platform.platform(), 'python': sys.version,
              'runtime_manifest_sha256': sha(args.manifest), 'ffmpeg_sha256': sha(args.ffmpeg),
              'kernel_offline': False, 'phases': [], 'limitations': [
                  'No human speech/listening quality verdict or voice cloning claim.',
                  ('No physical playback, microphone, NVDA or installed application claim.'
                   if args.bundle is None else 'No physical playback, microphone or NVDA claim.')]}
    started = time.monotonic()
    registry = None
    installed_package = None
    try:
        product = Path(__file__).resolve().parents[1]
        report['source_commit'] = subprocess.check_output(
            ['git', '-C', str(product), 'rev-parse', 'HEAD'], text=True).strip()
        report['harness_sha256'] = sha(__file__)
        report['source_files'] = {name: sha(product / name) for name in (
            'src/carr_library/audio/engines.py', 'src/carr_library/audio/piper_module_worker.py',
            'src/carr_library/audio/production.py', 'src/carr_library/audio/backup.py',
            'src/carr_library/audio/mp3_gapless.py', 'src/carr_library/audio/ffmpeg.py',
            'src/carr_library/runtime_settings.py', 'src/carr_library/ui/audio_studio.py')}
        if args.bundle is not None:
            installed_package, binding = admit_installed(args, product)
            if args.source_commit != report['source_commit']:
                raise AssertionError('The installed qualification source differs from this checkout.')
            report['installed_binding'] = binding
            installed_modules(installed_package, product)
        if args.kernel_offline:
            if sys.platform != 'linux':
                raise RuntimeError('Kernel offline qualification requires the existing Linux runner.')
            from verify_offline import deny_network
            deny_network()
            report['kernel_offline'] = True

        from carr_library.audio.backup import backup_project, restore_project
        from carr_library.audio.engines import EngineUnavailable
        from carr_library.audio.ffmpeg import wav_info
        from carr_library.audio.model_manifest import LocalModelManifest
        from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry
        from carr_library.ui.audio_studio import StudioController
        if installed_package is not None:
            installed_modules(installed_package, product)

        def phase(name, **details):
            report['phases'].append({'name': name, 'status': 'PASS', **details})
            report['elapsed_seconds'] = time.monotonic() - started
            write(root / 'result.json', report)
            print(name + ': PASS', flush=True)

        manifest = LocalModelManifest.load(args.manifest, engine='piper')
        report['runtime_inventory'] = manifest.verify(require_complete=True)
        report['runtime_files'] = dict(manifest.files)
        report['model'] = manifest.cache_identity()
        library = root / 'library'
        library.mkdir()
        profile = EngineProfileStore(library).register(args.manifest, name='Reviewed public Ukrainian Piper')
        registry = ObservedRegistry(configured_voice_registry(library, ffmpeg=args.ffmpeg))
        voices = registry.voices(refresh=True)
        uk = sorted((voice for voice in voices if voice.engine == 'local-' + profile.id), key=lambda voice: voice.id)
        assert len(uk) == 3 and all(voice.languages == ('uk-UA',) for voice in uk), uk
        english = next(voice for voice in voices if voice.engine == 'flite')
        phase('register_and_discover', speakers=[{'id': voice.id, 'name': voice.name} for voice in uk],
              english_voice=english.id)

        # A Ukrainian TEXT model cannot represent English letters. Reject the
        # mixed request explicitly; the actual bilingual scene uses a real
        # installed English voice for the English role.
        rejected = root / 'unsupported-mixed.wav'
        try:
            registry.synthesize('Украї́нська мо́ва and English.', rejected, voice=uk[0].id, language='uk-UA')
        except EngineUnavailable as error:
            assert not rejected.exists() and not registry.calls
            phase('unsupported_mixed_text_rejected', message=str(error))
        else:
            raise AssertionError('The Ukrainian TEXT model silently accepted unsupported English letters.')

        text = (f'[output format=mp3 sample_rate=24000 stems=true disk_budget_mb=512]\n'
                f'[role Lada voice={uk[0].id} language=uk-UA pan=left]\n'
                f'[role Mykyta voice={uk[1].id} language=uk-UA pan=right]\n'
                f'[role Tetiana voice={uk[2].id} language=uk-UA]\n'
                f'[role Reader voice={english.id} language=en]\n'
                '[effect Lada denoise reduction_db=3 floor_db=-60]\n'
                '[master mix=.5]\n[master-effect limiter ceiling_db=-1]\n'
                '[music mood=calm tempo=90 gain=0.03 seed=19]\n'
                '# Українські голоси\n'
                'Lada: До́брого ра́нку! Наша бібліоте́ка зберіга́є кни́ги та го́лоси.\n'
                '[pause 0.15]\n'
                'Mykyta: Я чита́ю украї́нською мо́вою. Кожне сло́во має своє́ мі́сце.\n'
                '# Перевірений результат\n'
                'Tetiana: Збережі́мо цю ро́боту й продо́вжимо пі́сля пере́рви.\n'
                'Reader: This separate English voice reads the same saved studio project.\n')
        original = root / 'authored-scene.txt'
        original.write_text(text, encoding='utf-8')
        original_hash = sha(original)
        audio = root / 'audio'
        audio.mkdir()
        controller = StudioController(private_root=library, registry=registry, ffmpeg=args.ffmpeg)
        controller.new(text, title='Реальна українська сцена Piper', input_kind='script')
        controller.configure(voice=uk[0].id, language='uk-UA', output_dir=audio)
        saved = controller.save(root / 'studio.json')
        saved_hash = sha(saved)
        reopened = StudioController(private_root=library, registry=registry, ffmpeg=args.ffmpeg).open(saved)
        assert reopened.script == text and reopened.plan() == controller.plan()
        phase('save_and_reopen_exact_scene', source_sha256=original_hash, project_sha256=saved_hash)

        def verify(result):
            assert result['status'] == 'complete'
            folder = Path(result['output']).parent
            assert result['output'].endswith('.mp3')
            for record in result['files']:
                path = folder / record['name']
                assert path.stat().st_size == record['size'] and sha(path) == record['sha256']
            master = wav_info(folder / 'master.wav')
            assert master.frames == result['frames'] and master.rate == 24000 and master.channels == 2
            probe = args.ffmpeg.with_name('ffprobe' + args.ffmpeg.suffix)
            streams = json.loads(subprocess.check_output([str(probe), '-v', 'error', '-show_streams',
                '-select_streams', 'a', '-of', 'json', result['output']], timeout=60))['streams']
            assert len(streams) == 1
            channels, rate = streams[0]['channels'], int(streams[0]['sample_rate'])
            decoded = subprocess.run([str(args.ffmpeg), '-nostdin', '-v', 'error', '-xerror',
                '-protocol_whitelist', 'file', '-f', 'mp3', '-i', result['output'],
                '-map', '0:a:0', '-vn', '-sn', '-dn', '-f', 'f32le', '-acodec', 'pcm_f32le', 'pipe:1'],
                check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60).stdout
            assert len(decoded) % (channels * 4) == 0
            decoded_frames = len(decoded) // (channels * 4)
            assert (decoded_frames, rate, channels) == (master.frames, master.rate, master.channels)
            samples = array('f')
            samples.frombytes(decoded)
            if sys.byteorder != 'little':
                samples.byteswap()
            decoded_peak = max(abs(value) for value in samples)
            assert 0 < decoded_peak <= 1
            assert not result['measurements']['clipped']
            assert result['encoded_measurements']['true_peak_over_full_scale'] is False
            for stem in result['stems']:
                info = wav_info(stem)
                assert (info.frames, info.rate, info.channels) == (master.frames, master.rate, master.channels)
            timeline = json.loads((folder / 'timeline.json').read_text(encoding='utf-8'))
            assert [row['role'] for row in timeline['lines']] == ['Lada', 'Mykyta', 'Tetiana', 'Reader']
            assert len(timeline['scenes']) == 2
            assert 'До́брого ра́нку!' in (folder / 'subtitles.srt').read_text(encoding='utf-8')
            assert 'Українські голоси' in (folder / 'chapters.ffmeta').read_text(encoding='utf-8')
            return {'run_key': result['run_key'], 'files': result['files'], 'frames': master.frames,
                    'sample_rate': master.rate, 'seconds': master.frames / master.rate,
                    'decoded_pcm': {'frames': decoded_frames, 'sample_rate': rate, 'channels': channels,
                                    'float32_sha256': hashlib.sha256(decoded).hexdigest(),
                                    'sample_peak': decoded_peak, 'ffprobe_sha256': sha(probe)},
                    'encoded_measurements': result['encoded_measurements'],
                    'stem_labels': result['stem_labels']}

        first = reopened.render(on_status=lambda message: print(str(message), flush=True))
        verified = verify(first)
        assert len(registry.calls) == 4
        first_calls = list(registry.calls)
        phase('real_three_speaker_bilingual_render', **verified, synthesis_calls=first_calls)
        repeated = reopened.render()
        assert verify(repeated) == verified and len(registry.calls) == 4
        assert sha(saved) == saved_hash and sha(original) == original_hash
        phase('completed_render_reuse', synthesis_calls=0)

        edited_text = text.replace('Кожне сло́во має своє́ мі́сце.', 'Кожне сло́во зберіга́є наш за́дум.')
        assert reopened.edit_script(edited_text)
        reopened.save()
        changed = reopened.render()
        changed_verified = verify(changed)
        assert changed['run_key'] != first['run_key'] and len(registry.calls) == 5
        assert registry.calls[-1]['voice'] == uk[1].id
        assert sha(original) == original_hash
        phase('selective_real_speech_rerender', synthesis_calls=1, **changed_verified)

        snapshot = root / 'studio-backup.zip'
        backup = backup_project(saved, snapshot, project_dir=audio)
        detached = root / 'original-audio-detached'
        assert not detached.exists()
        audio.rename(detached)
        assert not audio.exists()
        restored = restore_project(snapshot, root / 'restored')
        restored_root = (root / 'restored').resolve()
        restored_audio = Path(restored['project_dir']).resolve()
        assert restored_audio.is_relative_to(restored_root)
        assert Path(restored['project_file']).resolve().is_relative_to(restored_root)
        restored_controller = StudioController(private_root=library, registry=registry, ffmpeg=args.ffmpeg).open(
            restored['project_file'])
        assert restored_controller.plan() == reopened.plan()
        assert restored_controller.output_dir.resolve() == restored_audio
        restored_result = restored_controller.render()
        assert not audio.exists()
        for path in (restored_result['output'], *restored_result['stems']):
            assert Path(path).resolve().is_relative_to(restored_audio)
        assert verify(restored_result) == changed_verified and len(registry.calls) == 5
        phase('backup_restore_and_cache_reuse', archive_sha256=sha(snapshot), files=restored['files'],
              bytes=restored['bytes'], synthesis_calls=0, original_audio_detached=True,
              restored_output_confined=True)
        assert manifest.verify(require_complete=True) == report['runtime_inventory']
        assert sha(args.manifest) == report['runtime_manifest_sha256']
        assert sha(original) == original_hash
        if installed_package is not None:
            package_after, binding_after = admit_installed(args, product)
            assert package_after == installed_package and binding_after == report['installed_binding']
            module_hashes = installed_modules(installed_package, product, require_studio=True)
            phase('installed_studio_module_origins', modules=len(module_hashes),
                  module_sha256=module_hashes, manifest_sha256=binding_after['manifest_sha256'])
        report['status'] = 'PASS'
    except Exception as error:
        report['status'] = 'FAIL'
        report['error_type'] = type(error).__name__
        report['error'] = str(error)
        (root / 'failure.txt').write_text(traceback.format_exc(), encoding='utf-8')
        raise
    finally:
        if registry is not None:
            report['actual_synthesis_calls'] = registry.calls
        report['elapsed_seconds'] = time.monotonic() - started
        write(root / 'result.json', report)
    print('Real Piper Studio qualification: PASS', flush=True)


if __name__ == '__main__':
    main()
