#!/usr/bin/env python3
"""Qualification of the exact ACE-Step worker imports; no weights or model execution.

The disposable package directory is prepared explicitly by the CI workflow.
The actual product worker prefix, including its audit hook and -I -S startup,
runs in a separate OS-isolated process. No stub modules or guard changes.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

PIN = "ca1e85fe9430179831e6bc6be790c332190a3866"
BUDGET = 256 * 1024
MARKER = "    checkpoints = pathlib.Path(job['root']) / 'checkpoints'\n"

TAIL = r'''
import importlib.metadata
import inspect
import io
import soundfile
import transformers
import diffusers
package = pathlib.Path(job['package_dir']).resolve()
for name in ('torch', 'acestep.handler', 'acestep.inference',
             'acestep.model_downloader', 'soundfile', 'transformers', 'diffusers'):
    module = sys.modules[name]
    if not pathlib.Path(module.__file__).resolve().is_relative_to(package):
        raise RuntimeError('A reviewed import escaped the disposable package directory: ' + name)
if torch.__version__ != '2.10.0+cpu' or torch.version.cuda is not None:
    raise RuntimeError('Unexpected CPU Torch runtime')
if transformers.__version__ != '4.57.1' or diffusers.__version__ != '0.37.0':
    raise RuntimeError('Unexpected model dependency versions')
if not sys.flags.isolated or not sys.flags.no_site:
    raise RuntimeError('Worker startup flags were not retained')
torch.set_num_threads(2)
torch.manual_seed(42)
sample = torch.arange(64, dtype=torch.float32).reshape(1, 2, 4, 8) / 64
result = torch.nn.functional.scaled_dot_product_attention(sample, sample, sample)
if result.shape != sample.shape or not torch.isfinite(result).all():
    raise RuntimeError('Real CPU Torch attention failed')
# Native SoundFile encode/decode verifies that the audio dependency actually
# loads. This synthetic tensor is not output from ACE-Step.
buffer = io.BytesIO()
soundfile.write(buffer, result.flatten().numpy(), 48000, format='WAV', subtype='FLOAT')
buffer.seek(0)
decoded, rate = soundfile.read(buffer, dtype='float32')
if rate != 48000 or not torch.equal(torch.from_numpy(decoded), result.flatten()):
    raise RuntimeError('Real SoundFile float WAV roundtrip failed')
params = GenerationParams(caption='Original instrumental piano and strings',
    lyrics='[Instrumental]', instrumental=True, bpm=100, keyscale='C major',
    timesignature='4', duration=10, seed=42, inference_steps=8,
    thinking=False, use_cot_metas=False, use_cot_caption=False,
    use_cot_language=False, enable_normalization=False)
config = GenerationConfig(batch_size=1, use_random_seed=False, seeds=[42], audio_format='wav')
if params.seed != 42 or config.seeds != [42] or not params.instrumental:
    raise RuntimeError('Pinned request dataclass contract changed')
signature = inspect.signature(AceStepHandler.initialize_service)
for name in ('project_root', 'config_path', 'device', 'compile_model', 'use_mlx_dit', 'vae_checkpoint'):
    if name not in signature.parameters:
        raise RuntimeError('Pinned initializer contract changed: ' + name)
for name in ('_ensure_models_present', '_sync_model_code_if_needed', '_resolve_initialize_device'):
    if not callable(getattr(AceStepHandler, name)):
        raise RuntimeError('Pinned offline extension hook changed: ' + name)
print(json.dumps({
    'status': 'PASS', 'actual_native_imports': 'PASS', 'native_cpu_sdpa': 'PASS',
    'native_soundfile_float_wav': 'PASS', 'request_contract': 'PASS',
    'actual_ace_step_inference': 'NOT_RUN', 'windows': 'NOT_RUN', 'listening': 'NOT_RUN',
    'python': sys.version.split()[0],
    'versions': {n: importlib.metadata.version(n) for n in
        ('torch', 'torchaudio', 'torchvision', 'transformers', 'tokenizers',
         'diffusers', 'accelerate', 'soundfile', 'numpy')},
    'sample_count': result.numel(),
}, sort_keys=True))
'''

def run(args):
    sys.path.insert(0, str(args.source_root / 'src'))
    from carr_library.audio import music
    if music.ACESTEP_SOURCE != PIN or music._ACESTEP_WORKER.count(MARKER) != 1:
        raise ValueError('The reviewed ACE-Step worker import boundary changed.')
    # The network namespace is an independent OS boundary, not just Python
    # audit hooks or offline environment variables.
    if not args.parent_netns or os.readlink('/proc/self/ns/net') == args.parent_netns:
        raise RuntimeError('A distinct OS network namespace is required.')
    for relative, expected in music._ACESTEP_ENTRYPOINTS.items():
        path = args.package_dir / 'acestep' / relative
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError('Pinned installed ACE-Step entrypoint differs: ' + relative)
    worker = music._ACESTEP_WORKER.split(MARKER, 1)[0] + TAIL
    ast.parse(worker)
    args.results.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='res05-ace-runtime-') as name:
        stage = Path(name)
        env = music.offline_environment()
        env = {k: v for k, v in env.items()
               if not k.upper().startswith('ACESTEP_') and k.upper() != 'SPACE_ID'}
        env = music._neural_cache_environment(env, stage / 'hf-cache',
                                              transformers_cache=stage / 'transformers-cache')
        env.update(TMPDIR=str(stage), TEMP=str(stage), TMP=str(stage),
                   TORCH_HOME=str(stage / 'torch-cache'), OMP_NUM_THREADS='2',
                   MKL_NUM_THREADS='2', OPENBLAS_NUM_THREADS='1')
        request = {'root': str(stage), 'stage': str(stage), 'package_dir': str(args.package_dir)}
        with tempfile.TemporaryFile() as incoming, tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            incoming.write(json.dumps(request).encode()); incoming.seek(0)
            start = time.monotonic()
            child = subprocess.Popen([str(args.python), '-I', '-S', '-B', '-u', '-c', worker],
                                     stdin=incoming, stdout=out, stderr=err, cwd=stage, env=env)
            try:
                while child.poll() is None:
                    if time.monotonic() - start > 180:
                        raise TimeoutError('Native ACE-Step import exceeded the time budget.')
                    if max(os.fstat(out.fileno()).st_size, os.fstat(err.fileno()).st_size) > BUDGET:
                        raise ValueError('Native import diagnostics exceeded the byte budget.')
                    time.sleep(.1)
            finally:
                if child.poll() is None:
                    child.kill()
                child.wait()
                out.seek(0); err.seek(0)
                stdout, stderr = out.read(BUDGET+1), err.read(BUDGET+1)
                (args.results / 'worker-stderr.txt').write_bytes(stderr[:BUDGET])
                (args.results / 'worker-stdout.txt').write_bytes(stdout[:BUDGET])
            if child.returncode or max(len(stdout), len(stderr)) > BUDGET:
                raise RuntimeError('Exact worker import failed; inspect retained diagnostics.')
    result = json.loads(stdout)
    if result.get('status') != 'PASS' or result.get('actual_ace_step_inference') != 'NOT_RUN':
        raise ValueError('Unexpected native import receipt.')
    import resource
    result.update(source_revision=PIN, tested_sha=args.tested_sha,
                  network_namespace_isolated=True,
                  worker_prefix_sha256=hashlib.sha256(worker.encode()).hexdigest(),
                  elapsed_seconds=time.monotonic()-start,
                  child_peak_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
    (args.results / 'acceptance.json').write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(result, sort_keys=True))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source-root', 'package-dir', 'python', 'results'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--parent-netns', required=True)
    parser.add_argument('--tested-sha', required=True)
    args = parser.parse_args()
    for name in ('source_root','package_dir','python','results'):
        setattr(args,name,getattr(args,name).absolute())
    run(args)

if __name__ == '__main__':
    main()
