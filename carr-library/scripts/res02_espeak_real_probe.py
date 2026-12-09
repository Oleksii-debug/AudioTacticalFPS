"""CI-only qualification of two pinned public Ukrainian eSpeak voice candidates.

Reuse the reviewed private Piper runtime, the registered production adapter and
its source binding. No user recordings, package build, or voice distribution.
"""
from __future__ import annotations

import argparse
from array import array
import hashlib
import json
from pathlib import Path
import shutil
import ssl
import sys
import tempfile
from time import monotonic
import urllib.request
import wave

from res02_piper_runtime_probe import product_source_fingerprints, require, write_json

CANDIDATES = {
    'mykyta': ('918f3543293909981ea60cba2d87cc37757ca0f6',
               '081d253cd246d7d4d698c6dd147b74cad498dafd213527887a3a490519138243'),
    'tetiana': ('845d066706a6813b8d0dfb6c8333023449eb2d28',
                '1206d8447b99632badeb63d6132241f76cf551874e5254eb8836db36aed7c85c'),
}
CASES = {
    'plain': 'Сьогодні ми читаємо нову книжку.',
    'homograph_first': 'На горі стоїть ста́рий за́мок.',
    'homograph_second': 'На дверях висить нови́й замо́к.',
    'names': 'Оле́ксій і Тетя́на читають у Ки́єві.',
    'numbers': 'О 12 годині прочитаємо 25 сторінок.',
    'apostrophe': "П'я́ть книжок і дев'я́ть зошитів.",
}


def validate_config(raw):
    require(len(raw) <= 16384, 'Voice configuration exceeded its byte limit.')
    cfg = json.loads(raw.decode('utf-8'))
    require(isinstance(cfg, dict) and cfg.get('phoneme_type') == 'espeak'
            and cfg.get('espeak', {}).get('voice') == 'uk'
            and cfg.get('language', {}).get('family') == 'uk'
            and cfg.get('audio', {}).get('sample_rate') == 22050
            and cfg.get('num_speakers') == 1 and cfg.get('num_symbols') == 256,
            'Pinned voice has unexpected Ukrainian eSpeak capabilities.')
    ids = cfg.get('phoneme_id_map', {})
    require(all(ids.get(k) == v for k, v in
                {'_': [0], '^': [1], '$': [2], 'ˈ': [120], 'ˌ': [121]}.items()),
            'Unexpected structural or stress IDs.')
    return cfg


def read_config(setup, url, revision):
    # The small configuration must be served from the exact pinned Hub commit.
    # Record actual SHA-256 and validate Git's advertised blob ETag; unlike the
    # ONNX SHA-256 this is server-attested, not an independently pinned digest.
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.load_default_certs()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
        setup._Redirects(), urllib.request.HTTPSHandler(context=ctx))
    request = urllib.request.Request(setup._url(url), headers={'Accept-Encoding': 'identity'})
    with opener.open(request, timeout=30) as response:
        setup._url(response.geturl())
        require(response.status == 200 and response.headers.get('X-Repo-Commit') == revision,
                'Configuration response is not bound to the pinned Hub revision.')
        raw = response.read(16385)
        blob = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
        require(response.headers.get('ETag', '').strip('"') == blob,
                'Configuration bytes differ from the advertised Git blob.')
    validate_config(raw)
    return raw, blob


def pcm_record(path):
    with wave.open(str(path), 'rb') as audio:
        require((audio.getnchannels(), audio.getsampwidth(), audio.getframerate(),
                 audio.getcomptype()) == (1, 2, 22050, 'NONE'), 'Unexpected PCM format.')
        frames = audio.getnframes()
        require(0 < frames < 120 * 22050, 'Unexpected PCM duration.')
        payload = audio.readframes(frames)
    require(len(payload) == frames * 2, 'Truncated PCM.')
    samples = array('h', payload)
    if sys.byteorder != 'little':
        samples.byteswap()
    require(any(samples), 'Silent PCM.')
    return dict(frames=frames, sample_rate=22050, peak_pcm=max(abs(x) for x in samples),
                clipped_samples=sum(x in (-32768, 32767) for x in samples),
                wav_sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def run(args):
    from carr_library import runtime_settings
    from carr_library.audio import engines, model_manifest, piper_module_worker
    from carr_library.audio.model_manifest import LocalModelManifest, digest_file
    from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry

    require(sys.platform == 'win32', 'Actual Windows runtime required.')
    sys.path.insert(0, str(args.product / 'packaging'))
    import setup_local_piper as setup
    modules = ((engines, 'audio/engines.py'), (model_manifest, 'audio/model_manifest.py'),
               (piper_module_worker, 'audio/piper_module_worker.py'),
               (runtime_settings, 'runtime_settings.py'))
    before = product_source_fingerprints(args.product, args.source_commit, modules)
    original = LocalModelManifest.load(args.manifest, engine='piper')
    original_inventory = original.verify(require_complete=True, require_unlinked=True)
    raw_manifest = json.loads(args.manifest.read_text(encoding='utf-8'))
    args.output.mkdir(parents=True, exist_ok=False)
    results = []
    for name, (revision, expected) in CANDIDATES.items():
        repo = 'RomanStasyshyn/uk_UA-' + name + '-high'
        url = 'https://huggingface.co/' + repo + '/resolve/' + revision + '/'
        print('START', name, revision, flush=True)
        with tempfile.TemporaryDirectory(prefix='res02-espeak-') as scratch:
            scratch = Path(scratch)
            root = scratch / 'runtime'
            shutil.copytree(original.root, root)
            manifest_path = root / args.manifest.name
            copied = LocalModelManifest.load(manifest_path, engine='piper')
            require(copied.verify(require_complete=True, require_unlinked=True) == original_inventory,
                    'Copied runtime differs.')
            manifest_path.unlink()
            model = 'voices/' + name + '.onnx'
            config = model + '.json'
            raw, blob = read_config(setup, url + name + '.onnx.json', revision)
            (root / config).write_bytes(raw)
            setup._download(url + name + '.onnx', root / model, expected, 114204024,
                            exact_bytes=114204024)
            manifest_data = dict(raw_manifest)
            manifest_data.update(model_id='uk-espeak-' + name + '-high', revision=revision,
                license='Piper GPL-3.0-or-later; candidate voice Apache-2.0 as declared by author; diagnostic only',
                files={p.relative_to(root).as_posix(): digest_file(p)
                       for p in sorted(root.rglob('*')) if p.is_file()},
                settings=dict(executable='python.exe', cli='python-module', language='uk',
                              name=name, model=model, config=config))
            write_json(manifest_path, manifest_data)
            manifest = LocalModelManifest.load(manifest_path, engine='piper')
            inventory = manifest.verify(require_complete=True, require_unlinked=True)
            library = scratch / 'library'
            library.mkdir()
            profile = EngineProfileStore(library).register(manifest_path, name=name,
                                expected_sha256=manifest.manifest_sha256)
            engine = configured_voice_registry(library).engines['local-' + profile.id]
            voices = engine.voices()
            require(len(voices) == 1 and voices[0].languages == ('uk',),
                    'Candidate registry exposed unexpected voice or language.')
            voice = voices[0]
            identity = engine.cache_identity(voice.id)
            cases = []
            for label, text in CASES.items():
                target = args.output / (name + '-' + label + '.wav')
                start = monotonic()
                engine.synthesize(text, target, voice=voice.id, language='uk')
                rec = pcm_record(target)
                rec.update(case=label, text=text, wav=target.name,
                           elapsed_seconds=round(monotonic()-start, 3))
                cases.append(rec)
                print('PCM', name, label, rec['frames'], rec['wav_sha256'], flush=True)
            for label, selected, language, text in (
                ('wrong_language', voice.id, 'en', 'This voice is Ukrainian.'),
                ('missing_voice', 'missing', 'uk', 'Текст.'),
                ('invalid_stress', voice.id, 'uk', 'ќнига.')):
                target = args.output / (name + '-' + label + '.wav')
                try:
                    engine.synthesize(text, target, voice=selected, language=language)
                except engines.EngineUnavailable:
                    require(label != 'missing_voice', 'Missing voice did not reach registered voice validation.')
                    require(not target.exists(), 'Refusal published PCM.')
                except ValueError as exc:
                    # The registered adapter rejects a foreign voice ID before
                    # the underlying Piper engine is invoked. Do not accept
                    # arbitrary ValueErrors or weaken the other refusal checks.
                    if label != 'missing_voice' or str(exc) != 'Choose a voice from this registered local engine.':
                        raise
                    require(not target.exists(), 'Refusal published PCM.')
                else:
                    raise AssertionError('Expected refusal: ' + label)
                print('REFUSAL', name, label, flush=True)
            require(engine.cache_identity(voice.id) == identity, 'Voice identity changed.')
            require(manifest.verify(require_complete=True, require_unlinked=True) == inventory,
                    'Candidate runtime changed.')
            report = dict(name=name, repo=repo, revision=revision,
                          config_git_blob=blob, config_sha256=digest_file(root / config),
                          model_sha256=digest_file(root / model), voice_id=voice.id,
                          language='uk', cache_identity=identity, cases=cases,
                          refusals=['wrong_language', 'missing_voice', 'invalid_stress'])
            write_json(args.output / (name + '-report.json'), report)
            results.append(report)
    require(original.verify(require_complete=True, require_unlinked=True) == original_inventory,
            'Original approved runtime changed.')
    require(product_source_fingerprints(args.product, args.source_commit, modules) == before,
            'Production source changed.')
    write_json(args.output / 'summary.json', dict(status='PASS', source_commit=args.source_commit,
        source_sha256=before, candidates=results, inference='actual registered Piper ONNX',
        listening='NOT_RUN', acoustic_stress='NOT_DECIDED', nvda='NOT_RUN',
        native_keyboard='NOT_RUN', distribution='NOT_CLEARED',
        network='Python worker audit only; no kernel egress assertion'))
    print('PASS: both candidates', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--product', required=True, type=Path)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--output', required=True, type=Path)
    run(parser.parse_args())


if __name__ == '__main__':
    main()
