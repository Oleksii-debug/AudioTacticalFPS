"""Real Windows qualification of the explicit official Transformers backend.

No application build, synthetic model fallback or generated-audio upload.
The owner preparation function, registered product renderer and existing PCM
measurements are exercised with the same immutable source, wheels and weights.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import sys
import time


def load_setup(source):
    source = Path(source).resolve()
    sys.path.insert(0, str(source / 'src'))
    path = source / 'packaging/setup_local_musicgen.py'
    spec = importlib.util.spec_from_file_location('musicgen_owner_setup', path)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    return helper


def save(path, value):
    raw = (json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False) + '\n').encode('ascii')
    if len(raw) > 128 * 1024:
        raise ValueError('Qualification metadata exceeds its log budget.')
    with Path(path).open('xb') as target:
        target.write(raw)
    print(json.dumps({'report': Path(path).name, 'bytes': len(raw),
                      'sha256': hashlib.sha256(raw).hexdigest(), 'result': value},
                     sort_keys=True, ensure_ascii=True), flush=True)


def upstream_geometry(backend):
    import torch
    from transformers.models.musicgen.modeling_musicgen import MusicgenForCausalLM
    distribution = importlib.metadata.distribution('transformers')
    if distribution.version != backend.RUNTIME_VERSION:
        raise ValueError('Wrong upstream Transformers version.')
    source = Path(distribution.locate_file('transformers/models/musicgen/modeling_musicgen.py'))
    if hashlib.sha256(source.read_bytes()).hexdigest() != backend.MODELING_SHA256:
        raise ValueError('Wrong upstream MusicGen source.')
    tree = ast.parse(backend.WORKER)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'generation_plan']
    if len(nodes) != 1:
        raise ValueError('The production worker plan is ambiguous.')
    scope = {'math': math}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), '<actual-worker-plan>', 'exec'), scope)
    actual_plan = scope['generation_plan']
    rows = []
    from types import SimpleNamespace
    model = SimpleNamespace(num_codebooks=4)
    for duration in (1 / 48000, 2, 25):
        for count in (0, 1, 160000):
            plan = actual_plan(duration, count)
            prompt_codes = plan['prompt_frames'] // 640
            ids = torch.ones((4, prompt_codes + 1), dtype=torch.long)
            ids[:, 0] = 2048
            length = prompt_codes + 1 + plan['max_new_tokens']
            _, mask = MusicgenForCausalLM.build_delay_pattern_mask(
                model, ids, pad_token_id=2048, max_length=length)
            result = MusicgenForCausalLM.apply_delay_pattern_mask(
                torch.full((4, length), 11, dtype=torch.long), mask)
            decoded = result[result != 2048].reshape(1, 4, -1)
            if decoded.shape[-1] * 640 != plan['prompt_frames'] + plan['frames']:
                raise ValueError('Actual upstream delay mask disagrees with the production duration plan.')
            if prompt_codes and not torch.all(decoded[0, :, :prompt_codes] == 1):
                raise ValueError('Actual upstream delay mask lost or reordered prompt codes.')
            rows.append({'new_seconds': duration, 'prompt_pcm_frames': count,
                         'max_new_tokens': plan['max_new_tokens'],
                         'complete_codec_frames': decoded.shape[-1]})
    return rows


def measure(path, expected_frames, ffmpeg, digest):
    from carr_library.audio.ffmpeg import measure_peak, measure_loudness
    before = digest(path)
    peak = measure_peak(path)
    if (peak['frames'], peak['sample_rate'], peak['channels']) != (expected_frames, 48000, 1):
        raise ValueError('Actual MusicGen PCM geometry differs from the required duration.')
    if not 0 < peak['peak'] < 1 or peak['clipped']:
        raise ValueError('Actual MusicGen PCM is silent or clipped.')
    loudness = measure_loudness(path, ffmpeg=ffmpeg)
    if any(type(loudness[key]) not in (int, float) or not math.isfinite(loudness[key])
           for key in ('integrated_lufs', 'true_peak_dbfs', 'loudness_range_lu')):
        raise ValueError('Independent loudness measurement is not finite.')
    if loudness['true_peak_dbfs'] >= 0 or digest(path) != before:
        raise ValueError('Actual MusicGen PCM exceeds true-peak limits or changed during measurement.')
    return {'sha256': before, 'frames': expected_frames, 'sample_rate': 48000,
            'channels': 1, 'peak_pcm16': round(peak['peak'] * 32768), **loudness}


def render(args, helper):
    from carr_library.audio import music
    from carr_library.audio.model_manifest import LocalModelManifest
    from carr_library.runtime_settings import EngineProfileStore, profile_reference
    manifest = LocalModelManifest.load(args.root / 'local-model.json', engine='musicgen')
    manifest.verify(require_complete=True, require_unlinked=True)
    if helper.digest(args.ffmpeg) != '3ab4a9c404504ebff6662d6a48661db952f88ee7fb7d5949a711cad7a763b2cf':
        raise ValueError('The qualification must use the reviewed actual FFmpeg executable.')
    started = time.monotonic()
    geometry = upstream_geometry(helper.backend)
    library = args.output / 'library'
    library.mkdir()
    profile = helper.register(manifest, library)
    store = EngineProfileStore(library)
    admitted = store.music_manifest(profile_reference(profile), 'musicgen')
    if admitted.manifest_sha256 != manifest.manifest_sha256:
        raise ValueError('The actual registered music profile changed.')
    first = args.output / 'initial-five-seconds.wav'
    result = music.render_music(first, engine='musicgen', duration=5,
        mood='bright', tempo=100, seed=107, sample_rate=48000, ffmpeg=args.ffmpeg,
        manifest=admitted, max_output_bytes=8 * 1024**2,
        on_status=lambda text: print('MusicGen: ' + str(text), flush=True))
    initial = measure(first, 240000, args.ffmpeg, helper.digest)
    if result['provenance']['engine'] != 'musicgen' or result['midi'] is not None:
        raise ValueError('The registered renderer did not return genuine neural provenance.')
    if result['provenance']['sha256'] != initial['sha256']:
        raise ValueError('The actual initial output differs from its published receipt.')
    before = helper.digest(first)
    continuation = args.output / 'twenty-five-new-seconds.wav'
    admitted = store.music_manifest(profile_reference(profile), 'musicgen')
    music._render_musicgen_chunk(continuation, frame_count=25 * 48000, sample_rate=48000,
        mood='bright', tempo=100, seed=108, gain=.2, ffmpeg=args.ffmpeg,
        manifest=admitted, previous=first, cancelled=lambda: False)
    continued = measure(continuation, 25 * 48000, args.ffmpeg, helper.digest)
    if helper.digest(first) != before or continued['sha256'] == initial['sha256']:
        raise ValueError('Continuation changed its input or reused the initial output.')
    inventory = manifest.verify(require_complete=True, require_unlinked=True)
    final_profile = store.admit(profile.id, engine='musicgen')
    if final_profile.manifest.manifest_sha256 != manifest.manifest_sha256:
        raise ValueError('The registered runtime changed during actual synthesis.')
    return {'schema': 'res05-transformers-windows-actual/1', 'status': 'PASS',
            'source_commit': os.environ.get('GITHUB_SHA'), 'python': sys.version,
            'backend_source': helper.backend.SOURCE_REVISION,
            'model_revision': helper.backend.MODEL_REVISION,
            'manifest_sha256': manifest.manifest_sha256,
            'upstream_delay_mask_cases': geometry,
            'initial_registered_render': initial, 'continuation': continued,
            'new_audio_seconds': 25, 'previous_context_seconds': 5,
            'inventory': inventory, 'existing_profile_registration': 'PASS',
            'original_input_preservation': 'PASS', 'runtime_preservation': 'PASS',
            'elapsed_seconds': round(time.monotonic() - started, 3),
            'listening_quality': 'NOT_RUN', 'multi_hour_generation': 'NOT_RUN',
            'runtime_model_audio_uploads': 'NONE', 'installed_core_execution': 'NOT_RUN'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('prepare', 'render'))
    parser.add_argument('--source-root', type=Path, required=True)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--ffmpeg', type=Path)
    parser.add_argument('--native-runtime', type=Path)
    parser.add_argument('--accept-personal-noncommercial', action='store_true')
    args = parser.parse_args(argv)
    args.root = args.root.absolute()
    args.evidence = args.evidence.absolute()
    args.evidence.mkdir(parents=True, exist_ok=True)
    helper = load_setup(args.source_root)
    if args.command == 'prepare':
        manifest, report = helper.prepare(args.root,
            accept_personal_noncommercial=args.accept_personal_noncommercial, qualification=True,
            native_runtime=args.native_runtime)
        report.update(schema='res05-transformers-preparation/1', status='PASS',
                      source_commit=os.environ.get('GITHUB_SHA'), python=sys.version,
                      windows_inference='NOT_RUN', owner_delivery_approved=False)
        save(args.evidence / 'preparation.json', report)
    else:
        if sys.platform != 'win32' or sys.version_info[:3] != (3, 11, 18):
            raise ValueError('Execute actual qualification on Windows CPython 3.11.18.')
        if args.output is None or args.ffmpeg is None:
            raise ValueError('Select a fresh output directory and the reviewed local FFmpeg.')
        args.output = args.output.absolute()
        args.ffmpeg = args.ffmpeg.absolute()
        if (args.output.is_relative_to(args.root) or args.root.is_relative_to(args.output)):
            raise ValueError('Generated audio must remain outside the sealed runtime.')
        args.output.mkdir(exist_ok=False)
        try:
            report = render(args, helper)
        except BaseException as error:
            save(args.evidence / 'actual-failure.json',
                 {'status': 'FAIL', 'type': type(error).__name__, 'error': str(error)[:2048],
                  'source_commit': os.environ.get('GITHUB_SHA'),
                  'actual_windows_inference': 'FAIL', 'fallback': 'NONE'})
            raise
        save(args.evidence / 'actual.json', report)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
