"""Real ACE worker dispatch and retained-cache tests with inert upstream doubles.

No model, Torch implementation, native FFmpeg or musical inference is claimed.
The subprocess executes the production worker; cache tests retain real manifests,
state files and PCM while replacing only the native generation/assembly boundary.
"""
import hashlib
import json
from pathlib import Path
import sys
import wave

import pytest

from carr_library.audio import music
from carr_library.audio.engines import _run
from carr_library.audio.model_manifest import LocalModelManifest


def _write_json(path, value):
    path.write_bytes((json.dumps(value, sort_keys=True, indent=2) + '\n').encode('utf-8'))


def _pcm(path, frames=8000):
    with wave.open(str(path), 'wb') as out:
        out.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        out.writeframes(b'\x10\x00' * frames)


def _protocol_package(root):
    package = root / 'package'
    ace = package / 'acestep'
    ace.mkdir(parents=True)
    (ace / '__init__.py').write_bytes(b'')
    (package / 'torch.py').write_bytes(
        b'seed = threads = None\n'
        b'def manual_seed(value):\n global seed\n seed = value\n'
        b'def set_num_threads(value):\n global threads\n threads = value\n')
    (ace / 'model_downloader.py').write_bytes(
        b'def check_model_exists(name, root): return True\n'
        b'def _check_code_mismatch(name, root): return []\n')
    (ace / 'handler.py').write_bytes(
        b'class AceStepHandler:\n'
        b' def initialize_service(self, **kwargs):\n'
        b'  self.initialization = kwargs\n'
        b'  assert self._ensure_models_present(checkpoint_path=None, config_path=kwargs["config_path"], prefer_source=None) is None\n'
        b'  self._sync_model_code_if_needed(kwargs["config_path"], None)\n'
        b'  return "ready", True\n')
    (ace / 'inference.py').write_bytes(b'''import json, pathlib, sys, wave, torch
from types import SimpleNamespace
class GenerationParams:
 def __init__(self, **kwargs): self.__dict__.update(kwargs)
class GenerationConfig:
 def __init__(self, **kwargs): self.__dict__.update(kwargs)
def generate_music(handler, lm, params, config, save_dir):
 assert lm is None
 observed = {"params":vars(params), "config":vars(config),
             "initialization":handler.initialization, "seed":torch.seed,
             "threads":torch.threads, "isolated":sys.flags.isolated,
             "ignore_environment":sys.flags.ignore_environment,
             "dont_write_bytecode":sys.dont_write_bytecode}
 pathlib.Path(save_dir, "dispatch.json").write_text(json.dumps(observed), encoding="ascii")
 path = pathlib.Path(save_dir, "inert.wav")
 with wave.open(str(path), "wb") as out:
  out.setparams((1,2,8000,0,"NONE","not compressed"))
  out.writeframes(b"\\x10\\x00" * round(params.duration * 8000))
 return SimpleNamespace(success=True, audios=[{"path":str(path)}])
''')
    return package


@pytest.mark.parametrize('model_name,steps,expected_shift', [
    ('acestep-v15-turbo', 8, 3.0),
    ('acestep-v15-base', 32, 1.0),
    ('acestep-v15-sft', 50, 1.0),
])
def test_actual_worker_dispatches_profile_and_preserves_other_parameters(
        tmp_path, model_name, steps, expected_shift):
    package = _protocol_package(tmp_path)
    stage = tmp_path / 'stage'
    stage.mkdir()
    request = {
        'root': str(tmp_path), 'stage': str(stage), 'output': str(stage / 'selected.wav'),
        'package_dir': str(package), 'model_name': model_name, 'device': 'cpu',
        'duration': 10, 'seed': 42, 'threads': 2, 'tempo': 90,
        'inference_steps': steps, 'keyscale': 'C major', 'timesignature': '4',
        'prompt': 'Original inert dispatch fixture; no musical inference.',
    }
    frozen = json.dumps(request, sort_keys=True).encode('utf-8')
    result = _run([Path(sys.executable), '-I', '-S', '-B', '-c', music._ACESTEP_WORKER],
                  data=frozen, timeout=10)
    assert json.loads(result) == {
        'engine': 'ace-step', 'frames': 80000, 'sample_rate': 8000, 'channels': 1}
    observed = json.loads((stage / 'dispatch.json').read_text(encoding='ascii'))
    assert observed['params'] == {
        'caption': request['prompt'], 'lyrics': '[Instrumental]', 'instrumental': True,
        'bpm': 90, 'keyscale': 'C major', 'timesignature': '4', 'duration': 10,
        'seed': 42, 'inference_steps': steps, 'shift': expected_shift,
        'thinking': False, 'use_cot_metas': False, 'use_cot_caption': False,
        'use_cot_language': False, 'enable_normalization': False,
    }
    assert observed['config'] == {
        'batch_size': 1, 'use_random_seed': False, 'seeds': [42], 'audio_format': 'wav'}
    assert observed['initialization'] == {
        'project_root': str(tmp_path), 'config_path': model_name, 'device': 'cpu',
        'compile_model': False, 'use_mlx_dit': False, 'vae_checkpoint': 'official'}
    assert observed['seed'] == 42 and observed['threads'] == 2
    assert observed['isolated'] == observed['ignore_environment'] == 1
    assert observed['dont_write_bytecode'] is True
    assert json.dumps(request, sort_keys=True).encode('utf-8') == frozen
    assert not list(package.rglob('__pycache__'))
    with wave.open(str(stage / 'selected.wav'), 'rb') as source:
        assert (source.getnframes(), source.getframerate(), source.getnchannels(),
                source.getsampwidth()) == (80000, 8000, 1, 2)


class _NewChunkReached(RuntimeError):
    pass


class _AssemblyReached(RuntimeError):
    pass


@pytest.mark.parametrize('model_name,legacy,accepted', [
    ('acestep-v15-turbo', True, False),
    ('acestep-v15-turbo', False, True),
    ('acestep-v15-base', True, True),
    ('acestep-v15-sft', True, True),
])
def test_actual_checkpoint_identity_preserves_old_bytes_and_unchanged_profiles(
        tmp_path, monkeypatch, model_name, legacy, accepted):
    root = tmp_path / 'inert-profile'
    root.mkdir()
    payload = b'explicit inert cache identity fixture'
    (root / 'asset.bin').write_bytes(payload)
    _write_json(root / 'manifest.json', {
        'schema_version': 1, 'engine': 'ace-step', 'model_id': 'inert-cache-contract',
        'revision': 'a' * 40, 'license': 'synthetic-fixture', 'license_accepted': True,
        'trusted_weights': True,
        'files': {'asset.bin': hashlib.sha256(payload).hexdigest()},
        'settings': {'model_name': model_name, 'chunk_seconds': 10},
    })
    manifest = LocalModelManifest.load(root / 'manifest.json', engine='ace-step')
    # This fixture has no checkpoint/runtime. Complete manifest verification stays real.
    monkeypatch.setattr(music, '_music_profile', lambda model, engine: None)
    binary = tmp_path / 'not-executed-ffmpeg'
    generation, assembly = [], []

    def version(command, **kwargs):
        assert command == [binary, '-version']
        return b'explicit inert FFmpeg version boundary'

    def generate(*args, **kwargs):
        generation.append(True)
        raise _NewChunkReached()

    def assemble(*args, **kwargs):
        assembly.append(True)
        raise _AssemblyReached()

    monkeypatch.setattr(music, '_run', version)
    monkeypatch.setattr(music, '_render_acestep_chunk', generate)
    monkeypatch.setattr(music, '_assemble_music_chunks', assemble)
    target = tmp_path / 'cue.wav'

    def render():
        return music._render_music_bound(
            target, binary=binary, binary_digest='b' * 64,
            check_binary=lambda: None, finish_binary=lambda: None,
            frames=8000, mood='calm', tempo=90, seed=42, engine='ace-step',
            gain=.18, sample_rate=8000, manifest=manifest, cancelled=lambda: False,
            on_status=lambda message: None, description='', direction=None,
            direction_options={}, fade_in_frames=0, fade_out_frames=0,
            max_output_bytes=1024 * 1024)

    with pytest.raises(_NewChunkReached):
        render()
    work = tmp_path / 'cue.music-work'
    state_path = work / 'state.json'
    state = json.loads(state_path.read_text(encoding='utf-8'))
    if model_name == 'acestep-v15-turbo':
        assert state['settings']['acestep_timestep_shift'] == 3.0
    else:
        assert 'acestep_timestep_shift' not in state['settings']
    if legacy:
        state['settings'].pop('acestep_timestep_shift', None)
    state['settings_sha256'] = hashlib.sha256(json.dumps(
        state['settings'], sort_keys=True, separators=(',', ':'), allow_nan=False
    ).encode('utf-8')).hexdigest()
    chunk = work / 'part-00000000.wav'
    _pcm(chunk)
    state['chunks'] = {'0': {
        'frames': 8000, 'sha256': hashlib.sha256(chunk.read_bytes()).hexdigest(),
        'parent_sha256': None}}
    _write_json(state_path, state)
    before_state, before_chunk = state_path.read_bytes(), chunk.read_bytes()
    before_manifest = manifest.path.read_bytes()
    generation.clear()
    if accepted:
        with pytest.raises(_AssemblyReached):
            render()
        assert assembly == [True]
    else:
        with pytest.raises(ValueError, match='Existing music checkpoints belong to another score'):
            render()
        assert assembly == []
    assert generation == []
    assert state_path.read_bytes() == before_state
    assert chunk.read_bytes() == before_chunk
    assert manifest.path.read_bytes() == before_manifest
    assert (root / 'asset.bin').read_bytes() == payload
    assert not target.exists()
    assert sorted(p.name for p in work.iterdir()) == ['part-00000000.wav', 'state.json']
