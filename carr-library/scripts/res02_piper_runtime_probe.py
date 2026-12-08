"""Run real registered Ukrainian Piper inference on public synthetic sentences.

No alternate synthesizer, mock worker, text normalization or quality verdict is
substituted. The output preserves actual PCM and the exact installed inventory.
"""
from __future__ import annotations

import argparse
from array import array
import hashlib
import json
from pathlib import Path
import re
import sys
import subprocess
import tempfile
from time import monotonic
import wave

SENTENCES = {
    'plain': 'Українська мова звучить у нашій бібліотеці. Сьогодні ми читаємо нову книжку.',
    'stress': 'На горі стоїть ста́рий за́мок. На дверях висить нови́й замо́к.',
}


def require(value, message):
    if not value:
        raise AssertionError(message)


def write_json(path, value):
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def product_source_fingerprints(product, commit, modules):
    """Bind the product checkout, not the separate diagnostic checkout.

    The real Piper workflow uses two checkouts. Reuse SAPI 4's committed-byte
    check for the imported production modules, including the model manifest.
    This is not a sandbox or proof of every transitive import.
    """
    from res02_sapi4_reader_probe import source_fingerprints

    product = product.resolve(strict=True)
    require(re.fullmatch(r'[0-9a-f]{40}', commit), 'Use the exact product commit.')
    actual = subprocess.check_output(
        ['git', '--no-replace-objects', '-c', 'protocol.allow=never', 'rev-parse', 'HEAD'],
        cwd=product, text=True, timeout=10).strip()
    require(actual == commit, 'Wrong product checkout.')
    prefix = 'src/carr_library/'
    fingerprints = source_fingerprints(product, commit,
        [(module.__file__, prefix + name) for module, name in modules])
    return {name: fingerprints[prefix + name] for _, name in modules}


def run(args):
    from carr_library import runtime_settings
    from carr_library.audio import engines, model_manifest, piper_module_worker
    from carr_library.audio.model_manifest import LocalModelManifest, digest_file
    from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry

    require(sys.platform == 'win32', 'The selected inference runtime requires actual Windows.')
    modules = ((engines, 'audio/engines.py'), (piper_module_worker, 'audio/piper_module_worker.py'),
               (model_manifest, 'audio/model_manifest.py'), (runtime_settings, 'runtime_settings.py'))
    source_sha256 = product_source_fingerprints(args.product, args.source_commit, modules)
    args.output.mkdir(parents=True, exist_ok=False)
    manifest = LocalModelManifest.load(args.manifest, engine='piper')
    before = manifest.verify(require_complete=True, require_unlinked=True)
    provenance = json.loads((manifest.root / 'setup-provenance.json').read_text(encoding='utf-8'))
    require(provenance['revision'] == '0f820d155f56c1eff931a0089e248431b2194181',
            'The selected Ukrainian model is not the reviewed pinned model.')
    records = []
    with tempfile.TemporaryDirectory(prefix='res02-real-piper-') as scratch:
        library = Path(scratch)
        store = EngineProfileStore(library)
        profile = store.register(args.manifest, name='Українські голоси Piper',
                                 expected_sha256=manifest.manifest_sha256)
        registry = configured_voice_registry(library)
        engine = registry.engines['local-' + profile.id]
        voices = engine.voices()
        require(len(voices) == 3, 'The registered model did not expose its three selected speakers.')
        require([voice.id.rsplit(':', 1)[-1] for voice in voices] == ['0', '1', '2'],
                'The selected numeric speaker order changed.')
        for voice in voices:
            require(voice.languages == ('uk',), 'A selected Ukrainian voice advertises another language.')
            identity = engine.cache_identity(voice.id)
            for label, text in SENTENCES.items():
                target = args.output / ('speaker-' + voice.id.rsplit(':', 1)[-1] + '-' + label + '.wav')
                started = monotonic()
                engine.synthesize(text, target, voice=voice.id, language='uk')
                with wave.open(str(target), 'rb') as audio:
                    require(audio.getnchannels() == 1 and audio.getsampwidth() == 2
                            and audio.getframerate() == 22050 and audio.getcomptype() == 'NONE',
                            'The actual output is not the model declared mono PCM16 format.')
                    frames = audio.getnframes()
                    require(22050 < frames < 120 * 22050, 'The short synthetic sentence has invalid duration.')
                    samples = array('h', audio.readframes(frames))
                if sys.byteorder != 'little':
                    samples.byteswap()
                require(len(samples) == frames and any(samples), 'The native synthesis produced missing or silent PCM.')
                require(engine.cache_identity(voice.id) == identity, 'The registered runtime changed during inference.')
                records.append(dict(speaker=voice.name, voice_id=voice.id, case=label, text=text,
                    source_sha256=hashlib.sha256(text.encode('utf-8')).hexdigest(),
                    wav=target.name, wav_sha256=digest_file(target), frames=frames,
                    sample_rate=22050, duration_seconds=frames / 22050,
                    peak_pcm=max(abs(value) for value in samples), clipped_samples=sum(
                        value in (-32768, 32767) for value in samples),
                    elapsed_seconds=round(monotonic() - started, 3), cache_identity=identity))
        # Unsupported language is a real registered-adapter control; no fallback
        # can publish a different-language PCM file.
        refused = args.output / 'unsupported-language.wav'
        try:
            engine.synthesize('This model is Ukrainian.', refused, voice=voices[0].id, language='en')
        except engines.EngineUnavailable:
            pass
        else:
            raise AssertionError('The Ukrainian model accepted an undeclared English synthesis request.')
        require(not refused.exists(), 'An unsupported-language request published PCM.')
    after = manifest.verify(require_complete=True, require_unlinked=True)
    require(before == after, 'The complete registered runtime inventory changed.')
    require(product_source_fingerprints(args.product, args.source_commit, modules) == source_sha256,
            'Product source bytes changed during inference.')
    result = dict(schema='res02-piper-native-runtime/1', status='PASS',
        source_commit=args.source_commit, source_sha256=source_sha256,
        runtime_manifest_sha256=manifest.manifest_sha256, runtime_inventory=after,
        provenance=provenance, records=records,
        actual_inference='Piper 1.8.0 ONNX through the real registered application adapter',
        supported_language_control='PASS', network='Python worker audit; no kernel egress assertion',
        nvda='NOT_RUN', listening='NOT_RUN', acoustic_stress='NOT_DECIDED',
        source_application='PASS', installed_desktop='NOT_RUN', distribution='NOT_CLEARED')
    write_json(args.output / 'runtime-evidence.json', result)
    write_json(args.output / 'runtime-manifest.json', json.loads(args.manifest.read_text(encoding='utf-8')))
    print(json.dumps(dict(status='PASS', cases=len(records), source_commit=args.source_commit,
                         runtime_manifest_sha256=manifest.manifest_sha256), indent=2))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--product', required=True, type=Path)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args(argv)
    run(args)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
