"""Exact pinned ACE-Step weight-name preflight; synthetic files, never inference."""
import hashlib
import json

import pytest

from carr_library.audio import music

COMPONENTS = ('vae', 'Qwen3-Embedding-0.6B', 'acestep-v15-turbo')
NAMES = (
    'model.safetensors', 'model.safetensors.index.json',
    'pytorch_model.bin', 'pytorch_model.bin.index.json',
    'diffusion_pytorch_model.safetensors', 'diffusion_pytorch_model.safetensors.index.json',
    'diffusion_pytorch_model.bin', 'diffusion_pytorch_model.bin.index.json',
)


class _ReachedBinary(Exception):
    pass


def profile(root, monkeypatch, *, component=None, bad=None, name=NAMES[0]):
    payloads = {'python': b'never executed'}
    entrypoints = {}
    for entry in music._ACESTEP_ENTRYPOINTS:
        data = b'synthetic reviewed source'
        payloads['packages/acestep/' + entry] = data
        entrypoints[entry] = hashlib.sha256(data).hexdigest()
    monkeypatch.setattr(music, '_ACESTEP_ENTRYPOINTS', entrypoints)
    for selected in COMPONENTS:
        prefix = 'checkpoints/' + selected + '/'
        payloads[prefix + 'config.json'] = b'{}'
        if selected != component or bad != 'missing':
            payloads[prefix + name] = b'' if selected == component and bad == 'empty' else b'synthetic'
    for relative, data in payloads.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    path = root / 'manifest.json'
    path.write_text(json.dumps({
        'schema_version': 1, 'engine': 'ace-step', 'model_id': 'synthetic-ace-step',
        'revision': 'a' * 40, 'license': 'synthetic test only',
        'license_accepted': True, 'trusted_weights': True,
        'settings': {'source_revision': music.ACESTEP_SOURCE, 'python': 'python',
                     'package_dir': 'packages', 'model_name': COMPONENTS[2],
                     'output_rights_notice': 'synthetic only'},
        'files': {relative: hashlib.sha256(data).hexdigest()
                  for relative, data in payloads.items()},
    }), encoding='utf-8')
    return music.LocalModelManifest.load(path, engine='ace-step')


def until_binary(target, manifest, monkeypatch):
    monkeypatch.setattr(music, '_binary', lambda path: path)
    def reached_binary():
        raise _ReachedBinary()
    return music._render_music_bound(target, binary='not-launched', binary_digest='not-used',
        check_binary=reached_binary, finish_binary=reached_binary, frames=8000,
        mood='calm', tempo=90, seed=7, engine='ace-step', gain=.18, sample_rate=8000,
        manifest=manifest, cancelled=lambda: False, on_status=lambda phase: None,
        description='', direction=None, direction_options={}, fade_in_frames=0,
        fade_out_frames=0, max_output_bytes=1024**3)


@pytest.mark.parametrize('component', COMPONENTS)
@pytest.mark.parametrize('bad', ['missing', 'empty'])
def test_bad_component_refused_before_score_ownership(tmp_path, monkeypatch, component, bad):
    manifest = profile(tmp_path / 'model', monkeypatch, component=component, bad=bad)
    target = tmp_path / 'score.wav'
    with pytest.raises(music.ModelManifestError, match='weights artifact'):
        until_binary(target, manifest, monkeypatch)
    assert not target.exists()
    assert not (tmp_path / 'score.music-work').exists()
    repaired = profile(tmp_path / 'model', monkeypatch)
    with pytest.raises(_ReachedBinary):
        until_binary(target, repaired, monkeypatch)
    assert not (tmp_path / 'score.music-work').exists()


@pytest.mark.parametrize('name', NAMES)
def test_supported_weight_artifact_names_reach_binary(tmp_path, monkeypatch, name):
    manifest = profile(tmp_path / 'model', monkeypatch, name=name)
    with pytest.raises(_ReachedBinary):
        until_binary(tmp_path / 'score.wav', manifest, monkeypatch)


def test_checkpoint_preflight_cancellation(tmp_path, monkeypatch):
    manifest = profile(tmp_path / 'model', monkeypatch)
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 3
    with pytest.raises(InterruptedError, match='checkpoint preflight'):
        music._acestep_component_weights(manifest, COMPONENTS[0], cancelled)
