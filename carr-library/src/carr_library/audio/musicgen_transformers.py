"""Explicit Transformers 4.33.3 backend for the reviewed MusicGen Small weights.

This is the official upstream MusicGen implementation, not an AudioCraft shim.
The common renderer owns staging, cancellation, PCM receipts and continuation
checkpoints. This module adds only the selected implementation and its identity.
"""
from __future__ import annotations

SOURCE_REVISION = 'bffac926ca6bc6c965a92bfbfd00c567a2c0fb90'
RUNTIME_VERSION = '4.33.3'
MODELING_SHA256 = '54780b6c1272a16ac96b95c6d035016b250244a4dc742206d826bba0eb9ec653'
MODEL_ID = 'facebook/musicgen-small'
MODEL_REVISION = '4c8334b02c6ec4e8664a91979669a501ec497792'
WEIGHTS_SHA256 = '1bdc99d43eb6c775967df24b65b0a9f847c0907e95664698d93b5a1c35f5090d'
# Immutable upstream revision; small sidecars were read and hashed independently.
ASSETS = (
    ("config.json", 7866, "36bba569a817511fa54ddd1c42b157c24c8f6a178b7b85484d7475e71ce30f6d"),
    ("generation_config.json", 224, "3126e10627aad71cce75772137b1043bae6a066751f0aaebf7a1ba440a5fc3c4"),
    ("preprocessor_config.json", 275, "3f820c9214aed413cde1d72fe2bed2f5ce5e5929d4ac2cc12bfddaf0ba0b8465"),
    ("special_tokens_map.json", 2201, "5c87151ef0f72a99d1f766a4c418bd2a1f90aaa30a8e22fe5eca9641daebb64f"),
    ("tokenizer_config.json", 2366, "88922cb67999604f60f3176db748b20975efc9ea7f72d5c80211be02d93c3b92"),
    ("tokenizer.json", 2422095, "5f0ed8ab5b8cfa9812bb73752f1d80c292e52bcf5a87a144dc9ab2d251056cbb"),
    ("spiece.model", 791656, "d60acb128cf7b7f2536e8f38a5b18a05535c9e14c7a355904270e15b0945ea86"),
    ("README.md", 12309, "fd82bcd1695c15550d5a047b911980038fc776f3bf417450c4596c6486d0cd2d"),
    ("model.safetensors", 2364427288, "1bdc99d43eb6c775967df24b65b0a9f847c0907e95664698d93b5a1c35f5090d"),
)
MODEL_FILES = tuple(name for name, _, _ in ASSETS)


def validate_profile(manifest):
    """Admit an explicit, complete local upstream profile before any worker."""
    from .model_manifest import ModelManifestError
    options = manifest.settings
    if (options.get('backend') != 'transformers'
            or options.get('source_revision') != SOURCE_REVISION
            or options.get('runtime_version') != RUNTIME_VERSION):
        raise ModelManifestError('Pin the reviewed Transformers 4.33.3 MusicGen backend explicitly.')
    if manifest.model_id != MODEL_ID or manifest.revision != MODEL_REVISION:
        raise ModelManifestError('Pin the reviewed Transformers MusicGen Small model revision.')
    files = dict(manifest.files)
    if any('model/' + name not in files for name in MODEL_FILES):
        raise ModelManifestError('Install and pin the complete local Transformers MusicGen model.')
    if files['model/model.safetensors'] != WEIGHTS_SHA256:
        raise ModelManifestError('The Transformers MusicGen weights differ from the reviewed safetensors.')
    if any(files['model/' + name] != expected for name, _, expected in ASSETS):
        raise ModelManifestError('The Transformers MusicGen model sidecars differ from the reviewed revision.')
    if any(name.startswith('model/') and name not in {'model/' + p for p in MODEL_FILES}
           for name in files):
        raise ModelManifestError('Unexpected files in the reviewed Transformers MusicGen model directory.')


WORKER = r'''
import hashlib, importlib.metadata, json, math, os, pathlib, sys, wave
request = json.loads(sys.stdin.buffer.read())
def offline_audit(event, args):
    if event in {'socket.connect', 'socket.connect_ex', 'socket.bind', 'socket.getaddrinfo',
                 'socket.sendto', 'urllib.Request', 'subprocess.Popen', 'os.system', 'os.posix_spawn'}:
        raise PermissionError('Local MusicGen worker denies network and child-process execution')
sys.addaudithook(offline_audit)
distribution = importlib.metadata.distribution('transformers')
if distribution.version != '4.33.3':
    raise ValueError('The reviewed MusicGen Transformers version is not installed')
implementation = pathlib.Path(distribution.locate_file('transformers/models/musicgen/modeling_musicgen.py'))
if hashlib.sha256(implementation.read_bytes()).hexdigest() != '54780b6c1272a16ac96b95c6d035016b250244a4dc742206d826bba0eb9ec653':
    raise ValueError('The installed MusicGen implementation differs from the reviewed upstream source')
def generation_plan(duration, prompt_frames):
    if type(duration) not in (int, float) or not math.isfinite(duration) or not 0 < duration <= 25:
        raise ValueError('MusicGen new audio must fit the reviewed 25-second chunk')
    if type(prompt_frames) is not int or not 0 <= prompt_frames <= 160000:
        raise ValueError('MusicGen continuation exceeds the reviewed five-second context')
    prompt_frames = ((prompt_frames + 639) // 640) * 640
    # Four delayed codebooks remove four mask slots; generate prepends one BOS.
    # N new codec frames therefore require N+3 new tokens. Three frames keep
    # upstream's delay-mask path valid even for a sub-60-ms final chunk.
    new_codes = max(3, math.ceil(duration * 50))
    if prompt_frames // 640 + new_codes > 1500:
        raise ValueError('MusicGen prompt and new audio exceed the reviewed 30-second context')
    return {'max_new_tokens': new_codes + 3, 'prompt_frames': prompt_frames,
            'frames': new_codes * 640}
duration = request['duration']
plan = generation_plan(duration, 0)
import numpy as np
import torch
from transformers import AutoProcessor, MusicgenForConditionalGeneration
torch.set_num_threads(2)
torch.manual_seed(request['seed'])
processor = AutoProcessor.from_pretrained(request['root'], local_files_only=True,
                                         trust_remote_code=False, use_fast=True)
model = MusicgenForConditionalGeneration.from_pretrained(
    request['root'], local_files_only=True, trust_remote_code=False, use_safetensors=True
).to(request['device']).eval()
encoder = model.config.audio_encoder
if (encoder.sampling_rate != 32000 or encoder.audio_channels != 1
        or list(encoder.upsampling_ratios) != [8, 5, 4, 4]
        or model.config.decoder.num_codebooks != 4
        or model.generation_config.pad_token_id != 2048):
    raise ValueError('MusicGen codec geometry differs from the reviewed mono 32 kHz model')
prompt_count = 0
inputs = {'text': [request['prompt']], 'padding': True, 'return_tensors': 'pt'}
if request['previous']:
    with wave.open(request['previous'], 'rb') as source:
        count = source.getnframes()
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, 32000):
            raise ValueError('MusicGen continuation requires canonical mono 32 kHz PCM')
        if not 0 < count <= 160000:
            raise ValueError('MusicGen continuation exceeds the reviewed five-second context')
        raw = source.readframes(count)
        if len(raw) != count * 2:
            raise ValueError('MusicGen continuation was truncated')
    inputs.update(audio=np.frombuffer(raw, dtype='<i2').astype('float32') / 32768,
                  sampling_rate=32000)
    prompt_count = count
# Drop the whole encoded prompt, including a final partial codec frame.
plan = generation_plan(duration, prompt_count)
encoded = processor(**inputs).to(request['device'])
with torch.inference_mode():
    generated = model.generate(**encoded, do_sample=True, guidance_scale=3.0,
                               num_beams=1, num_return_sequences=1,
                               max_new_tokens=plan['max_new_tokens'])
    expected = plan['prompt_frames'] + plan['frames']
    if (generated.ndim != 3 or tuple(generated.shape[:2]) != (1, 1)
            or generated.shape[2] != expected or not torch.isfinite(generated).all()):
        raise ValueError('MusicGen returned invalid or incomplete continuation PCM')
    samples = generated[0, :, plan['prompt_frames']:].detach().float().cpu()
    pcm = (samples.clamp(-1, 1).transpose(0, 1).numpy() * 32767).round().astype('<i2').tobytes()
    with wave.open(request['output'], 'wb') as target:
        target.setnchannels(1); target.setsampwidth(2)
        target.setframerate(32000); target.writeframes(pcm)
print(json.dumps({'frames': samples.shape[1], 'sample_rate': 32000,
                  'channels': 1, 'engine': 'musicgen'}))
'''
