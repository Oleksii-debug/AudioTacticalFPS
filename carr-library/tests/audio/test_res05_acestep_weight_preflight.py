"""Exact pinned ACE-Step weight-name preflight; synthetic files, never inference."""
import hashlib
import json
import os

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


def profile(root, monkeypatch, *, component=None, bad=None, name=NAMES[0],
            variant='turbo', latent=b'synthetic latent, never deserialized'):
    payloads = {'python': b'never executed'}
    entrypoints = {}
    for entry in music._ACESTEP_ENTRYPOINTS:
        data = b'synthetic reviewed source'
        payloads['packages/acestep/' + entry] = data
        entrypoints[entry] = hashlib.sha256(data).hexdigest()
    monkeypatch.setattr(music, '_ACESTEP_ENTRYPOINTS', entrypoints)
    selected_model = 'acestep-v15-' + variant
    # Synthetic model code uses the same relative paths as the exact upstream
    # copies. Patch only the fixed expected digest map, never the validator.
    synthetic = b'synthetic selected checkpoint code'
    code_digest = hashlib.sha256(synthetic).hexdigest()
    variants = {v: {name: code_digest for name in names}
                for v, names in music._ACESTEP_VARIANT_CODE.items()}
    monkeypatch.setattr(music, '_ACESTEP_VARIANT_CODE', variants)
    monkeypatch.setattr(music, '_ACESTEP_COMMON_CONFIG', code_digest)
    payloads['packages/acestep/models/common/configuration_acestep_v15.py'] = synthetic
    for code_name in variants[variant]:
        payloads[f'packages/acestep/models/{variant}/{code_name}'] = synthetic
        payloads[f'checkpoints/{selected_model}/{code_name}'] = synthetic
    if latent is not None:
        payloads[f'checkpoints/{selected_model}/silence_latent.pt'] = latent
    for selected in (*COMPONENTS[:2], selected_model):
        prefix = 'checkpoints/' + selected + '/'
        payloads[prefix + 'config.json'] = b'{"synthetic": true}'
        if selected == 'Qwen3-Embedding-0.6B':
            payloads[prefix + 'tokenizer_config.json'] = b'{"tokenizer_class":"Qwen2Tokenizer"}'
            payloads[prefix + 'tokenizer.json'] = b'{"model":{"type":"BPE"}}'
        if selected != component or bad != 'missing':
            if name.endswith('.index.json'):
                suffix = '.safetensors' if name.endswith('.safetensors.index.json') else '.bin'
                shard = 'model-00001-of-00001' + suffix
                payloads[prefix + name] = json.dumps({'weight_map': {'tensor': shard}}).encode()
                payloads[prefix + shard] = b'synthetic'
            else:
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
                     'package_dir': 'packages', 'model_name': selected_model,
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

def indexed_profile(root, monkeypatch, raw, shards):
    manifest = profile(root, monkeypatch)
    prefix = 'checkpoints/' + COMPONENTS[0] + '/'
    (root / (prefix + NAMES[0])).unlink()
    (root / (prefix + NAMES[1])).write_bytes(raw)
    for name, payload in shards.items():
        (root / (prefix + name)).write_bytes(payload)
    document = json.loads(manifest.path.read_text(encoding='utf-8'))
    document['files'] = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in root.rglob('*') if p.is_file() and p != manifest.path}
    manifest.path.write_text(json.dumps(document), encoding='utf-8')
    return music.LocalModelManifest.load(manifest.path, engine='ace-step')


def index_map(mapping):
    return json.dumps({'weight_map': mapping}).encode()


@pytest.mark.parametrize('raw,shards', [
    (b'not json', {}),
    (b'[]', {}),
    (b'{}', {}),
    (b'{"weight_map":{}}', {}),
    (b'{"weight_map":[]}', {}),
    (b'{"weight_map":{"x":"part.safetensors","x":"other.safetensors"}}', {}),
    (index_map({'x': 1}), {}),
    (index_map({'': 'part.safetensors'}), {'part.safetensors': b'fixture'}),
    (index_map({'x': '../part.safetensors'}), {}),
    (index_map({'x': 'sub/part.safetensors'}), {}),
    (index_map({'x': 'C:part.safetensors'}), {}),
    (index_map({'x': 'part.bin'}), {'part.bin': b'fixture'}),
    (index_map({'x': 'part.safetensors'}), {}),
    (index_map({'x': 'part.safetensors'}), {'part.safetensors': b''}),
    (b'[' * 2000 + b']' * 2000, {}),
    (b' ' * (16 * 1024**2 + 1), {}),
], ids=[
    'not-json', 'non-object', 'missing-map', 'empty-map', 'non-object-map',
    'duplicate-tensor', 'non-string-shard', 'empty-tensor', 'parent-path',
    'nested-path', 'drive-path', 'wrong-suffix', 'missing-shard',
    'empty-shard', 'deep-json', 'oversize-index',
])
def test_bad_shard_index_refused_before_score_ownership(tmp_path, monkeypatch, raw, shards):
    manifest = indexed_profile(tmp_path / 'model', monkeypatch, raw, shards)
    target = tmp_path / 'score.wav'
    with pytest.raises(music.ModelManifestError, match='weights artifact index'):
        until_binary(target, manifest, monkeypatch)
    assert not target.exists()
    assert not (tmp_path / 'score.music-work').exists()
    repaired = profile(tmp_path / 'repaired', monkeypatch)
    with pytest.raises(_ReachedBinary):
        until_binary(target, repaired, monkeypatch)


def test_two_shards_shared_by_multiple_tensors(tmp_path, monkeypatch):
    manifest = indexed_profile(tmp_path / 'model', monkeypatch,
        index_map({'x': 'part1.safetensors', 'y': 'part1.safetensors', 'z': 'part2.safetensors'}),
        {'part1.safetensors': b'first', 'part2.safetensors': b'second'})
    with pytest.raises(_ReachedBinary):
        until_binary(tmp_path / 'score.wav', manifest, monkeypatch)


def test_index_replacement_after_manifest_verification(tmp_path, monkeypatch):
    manifest = indexed_profile(tmp_path / 'model', monkeypatch,
        index_map({'x': 'part.safetensors'}), {'part.safetensors': b'fixture'})
    manifest.verify(require_complete=True)
    asset = manifest.asset('checkpoints/' + COMPONENTS[0] + '/' + NAMES[1])
    asset.write_bytes(index_map({'y': 'part.safetensors'}))
    with pytest.raises(music.ModelManifestError, match='index changed'):
        music._acestep_component_weights(manifest, COMPONENTS[0], lambda: False)


def test_shard_index_iteration_cancellation(tmp_path, monkeypatch):
    manifest = indexed_profile(tmp_path / 'model', monkeypatch,
        index_map({'x': 'part.safetensors', 'y': 'part.safetensors'}),
        {'part.safetensors': b'fixture'})
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 3
    with pytest.raises(InterruptedError, match='checkpoint preflight'):
        music._acestep_index_shards(manifest, 'checkpoints/' + COMPONENTS[0], NAMES[1],
                                   dict(manifest.files), cancelled)


@pytest.mark.parametrize('relative', [
    'manifest.json', 'python', 'checkpoints/vae/model.safetensors',
    'checkpoints/Qwen3-Embedding-0.6B/model.safetensors',
    'checkpoints/acestep-v15-turbo/model.safetensors',
])
def test_ace_step_hardlink_refused_before_score_and_production_admission(tmp_path, monkeypatch, relative):
    from carr_library.audio.production import _production_music_manifest

    manifest = profile(tmp_path / 'model', monkeypatch)
    original = manifest.root / relative
    alias = tmp_path / 'outside-runtime'
    before = original.read_bytes()
    os.link(original, alias)
    assert original.stat().st_nlink == 2
    # A complete, byte-identical inventory is not proof of independent files.
    manifest.verify(require_complete=True)
    target = tmp_path / 'score.wav'
    with pytest.raises(music.ModelManifestError, match='independent files without hard links'):
        until_binary(target, manifest, monkeypatch)
    assert not target.exists()
    assert not (tmp_path / 'score.music-work').exists()
    def resolve(reference, engine_name, *, cancelled):
        return manifest
    with pytest.raises(music.ModelManifestError, match='independent files without hard links'):
        _production_music_manifest(tmp_path, 'manifest.json', 'ace-step',
                                   resolver=resolve, cancelled=lambda: False)
    assert alias.read_bytes() == original.read_bytes() == before
    alias.unlink()
    with pytest.raises(_ReachedBinary):
        until_binary(target, manifest, monkeypatch)
    assert _production_music_manifest(tmp_path, 'manifest.json', 'ace-step',
        resolver=resolve, cancelled=lambda: False) is manifest


def test_ace_step_late_hardlink_refused_after_clean_admission(tmp_path, monkeypatch):
    manifest = indexed_profile(tmp_path / 'model', monkeypatch,
        index_map({'x': 'part.safetensors'}), {'part.safetensors': b'synthetic shard'})
    music._verify_music_manifest(manifest, lambda: False)
    original = manifest.root / 'checkpoints/vae/part.safetensors'
    alias = tmp_path / 'late-alias'
    os.link(original, alias)
    with pytest.raises(music.ModelManifestError, match='independent files without hard links'):
        music._verify_music_manifest(manifest, lambda: False)
    assert alias.read_bytes() == original.read_bytes() == b'synthetic shard'
    alias.unlink()
    music._verify_music_manifest(manifest, lambda: False)


@pytest.mark.parametrize('variant', ['turbo', 'base', 'sft'])
@pytest.mark.parametrize('case', ['missing', 'empty', 'wrong-variant', 'unlisted', 'changed', 'valid'])
def test_selected_silence_latent_before_score_ownership(tmp_path, monkeypatch, variant, case):
    root = tmp_path / 'model'
    latent = None if case in ('missing', 'wrong-variant', 'unlisted') else (
        b'' if case == 'empty' else b'fixture')
    manifest = profile(root, monkeypatch, variant=variant, latent=latent)
    selected = root / 'checkpoints' / ('acestep-v15-' + variant) / 'silence_latent.pt'
    if case == 'wrong-variant':
        other = 'base' if variant != 'base' else 'turbo'
        other_path = root / 'checkpoints' / ('acestep-v15-' + other) / 'silence_latent.pt'
        other_path.parent.mkdir(parents=True)
        other_path.write_bytes(b'other checkpoint fixture')
        document = json.loads(manifest.path.read_text(encoding='utf-8'))
        document['files'][other_path.relative_to(root).as_posix()] = hashlib.sha256(
            other_path.read_bytes()).hexdigest()
        manifest.path.write_text(json.dumps(document), encoding='utf-8')
        manifest = music.LocalModelManifest.load(manifest.path, engine='ace-step')
    elif case == 'unlisted':
        selected.write_bytes(b'unreviewed')
    elif case == 'changed':
        selected.write_bytes(b'mutated')
    target = tmp_path / 'score.wav'
    if case == 'valid':
        with pytest.raises(_ReachedBinary):
            until_binary(target, manifest, monkeypatch)
    else:
        match = 'silence_latent[.]pt' if case in ('missing', 'empty', 'wrong-variant') else None
        with pytest.raises(music.ModelManifestError, match=match):
            until_binary(target, manifest, monkeypatch)
        # A newly verified complete inventory must be admissible after repair.
        repaired = profile(tmp_path / 'repaired', monkeypatch, variant=variant)
        with pytest.raises(_ReachedBinary):
            until_binary(target, repaired, monkeypatch)
    assert not target.exists()
    assert not (tmp_path / 'score.music-work').exists()


def _revise_inventory(manifest, changes):
    for relative, content in changes.items():
        path = manifest.root / relative
        if content is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    document = json.loads(manifest.path.read_text(encoding='utf-8'))
    document['files'] = {p.relative_to(manifest.root).as_posix():
                         hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in manifest.root.rglob('*') if p.is_file() and p != manifest.path}
    manifest.path.write_text(json.dumps(document), encoding='utf-8')
    return music.LocalModelManifest.load(manifest.path, engine='ace-step')


@pytest.mark.parametrize('component', COMPONENTS)
@pytest.mark.parametrize('raw', [None, b'', b'[]', b'{}', b'{"a":1,"a":2}', b'{"a":NaN}'])
def test_bad_configuration_refused_before_score_ownership(tmp_path, monkeypatch, component, raw):
    manifest = profile(tmp_path / 'model', monkeypatch)
    manifest = _revise_inventory(manifest, {f'checkpoints/{component}/config.json': raw})
    target = tmp_path / 'score.wav'
    with pytest.raises(music.ModelManifestError, match='configuration artifact'):
        until_binary(target, manifest, monkeypatch)
    assert not target.exists()
    assert not (tmp_path / 'score.music-work').exists()


@pytest.mark.parametrize('changes', [
    {'tokenizer_config.json': None},
    {'tokenizer_config.json': b'{}'},
    {'tokenizer.json': None},
    {'tokenizer.json': b'{"model":{}}'},
    {'tokenizer.json': b'not-json'},
    {'tokenizer.json': None, 'vocab.json': b'{"x":0}'},
    {'tokenizer.json': None, 'vocab.json': b'{"x":0}', 'merges.txt': b''},
])
def test_bad_tokenizer_refused_before_score_ownership(tmp_path, monkeypatch, changes):
    manifest = profile(tmp_path / 'model', monkeypatch)
    prefix = 'checkpoints/Qwen3-Embedding-0.6B/'
    manifest = _revise_inventory(manifest, {prefix + k: v for k, v in changes.items()})
    target = tmp_path / 'score.wav'
    with pytest.raises(music.ModelManifestError, match='ACE-Step configuration|ACE-Step tokenizer'):
        until_binary(target, manifest, monkeypatch)
    assert not target.exists()
    assert not (tmp_path / 'score.music-work').exists()


def test_bpe_fallback_without_fast_tokenizer(tmp_path, monkeypatch):
    manifest = profile(tmp_path / 'model', monkeypatch)
    prefix = 'checkpoints/Qwen3-Embedding-0.6B/'
    manifest = _revise_inventory(manifest, {
        prefix + 'tokenizer.json': None, prefix + 'vocab.json': b'{"x":0}',
        prefix + 'merges.txt': b'#version: 0.2\nx y\n',
    })
    with pytest.raises(_ReachedBinary):
        until_binary(tmp_path / 'score.wav', manifest, monkeypatch)


def test_configuration_changed_after_verification(tmp_path, monkeypatch):
    manifest = profile(tmp_path / 'model', monkeypatch)
    manifest.verify(require_complete=True)
    (manifest.root / 'checkpoints/vae/config.json').write_bytes(b'{"changed":true}')
    with pytest.raises(music.ModelManifestError, match='changed after verification'):
        music._acestep_configuration(manifest, COMPONENTS[2], lambda: False)


def test_configuration_cancelled_after_snapshot(tmp_path, monkeypatch):
    manifest = profile(tmp_path / 'model', monkeypatch)
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 2
    with pytest.raises(InterruptedError, match='checkpoint preflight'):
        music._acestep_configuration(manifest, COMPONENTS[2], cancelled)


@pytest.mark.parametrize('vocab,merges', [
    (b'{"x":"1"}', b'x y\n'),
    (b'{"x":true}', b'x y\n'),
    (b'{"x":-1}', b'x y\n'),
    (b'{"":0}', b'x y\n'),
    (b'{"x":0.0}', b'x y\n'),
    (b'{"x":0}', b'\xff\xfe'),
    (b'{"x":0}', b'#version: 0.2\n'),
    (b'{"x":0}', b'   \n'),
    (b'{"x":0}', b'x\n'),
    (b'{"x":0}', b'x y z\n'),
    (b'{"x":0}', b'x \x00y\n'),
    (b'{"x":0}', b'x y\nz\n'),
], ids=['string-id', 'boolean-id', 'negative-id', 'empty-token', 'float-id',
        'non-utf8', 'header-only', 'whitespace-only', 'one-token',
        'three-tokens', 'nul', 'invalid-later-line'])
def test_invalid_bpe_fallback_refused_before_score_ownership(tmp_path, monkeypatch, vocab, merges):
    manifest = profile(tmp_path / 'model', monkeypatch)
    prefix = 'checkpoints/Qwen3-Embedding-0.6B/'
    manifest = _revise_inventory(manifest, {
        prefix + 'tokenizer.json': None, prefix + 'vocab.json': vocab,
        prefix + 'merges.txt': merges,
    })
    target = tmp_path / 'score.wav'
    with pytest.raises(music.ModelManifestError, match='ACE-Step tokenizer'):
        until_binary(target, manifest, monkeypatch)
    assert not target.exists()
    assert not (tmp_path / 'score.music-work').exists()


@pytest.mark.parametrize('merges', [b'x y\n', b'#version: 0.2\r\nx y\r\n',
                                    'Ġ x\n'.encode('utf-8')])
def test_valid_bpe_merge_text_reaches_binary(tmp_path, monkeypatch, merges):
    manifest = profile(tmp_path / 'model', monkeypatch)
    prefix = 'checkpoints/Qwen3-Embedding-0.6B/'
    manifest = _revise_inventory(manifest, {
        prefix + 'tokenizer.json': None, prefix + 'vocab.json': b'{"x":0,"y":1}',
        prefix + 'merges.txt': merges,
    })
    with pytest.raises(_ReachedBinary):
        until_binary(tmp_path / 'score.wav', manifest, monkeypatch)


def test_bpe_merges_changed_after_verified_manifest(tmp_path, monkeypatch):
    manifest = profile(tmp_path / 'model', monkeypatch)
    prefix = 'checkpoints/Qwen3-Embedding-0.6B/'
    manifest = _revise_inventory(manifest, {
        prefix + 'tokenizer.json': None, prefix + 'vocab.json': b'{"x":0}',
        prefix + 'merges.txt': b'x y\n',
    })
    manifest.verify(require_complete=True)
    (manifest.root / (prefix + 'merges.txt')).write_bytes(b'x z\n')
    with pytest.raises(music.ModelManifestError, match='changed after verification'):
        music._acestep_configuration(manifest, COMPONENTS[2], lambda: False)


def test_bpe_cancel_after_vocabulary_validation(tmp_path, monkeypatch):
    manifest = profile(tmp_path / 'model', monkeypatch)
    prefix = 'checkpoints/Qwen3-Embedding-0.6B/'
    manifest = _revise_inventory(manifest, {
        prefix + 'tokenizer.json': None, prefix + 'vocab.json': b'{"x":0}',
        prefix + 'merges.txt': b'x y\n',
    })
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 5
    with pytest.raises(InterruptedError, match='checkpoint preflight'):
        music._acestep_bpe_fallback(manifest, prefix, dict(manifest.files), cancelled)

@pytest.mark.parametrize('variant', ['turbo', 'base', 'sft'])
@pytest.mark.parametrize('case', ['missing-source', 'missing-copy', 'both-rehashed', 'missing-common', 'valid'])
def test_exact_selected_checkpoint_code_before_score_ownership(tmp_path, monkeypatch, variant, case):
    manifest = profile(tmp_path / 'model', monkeypatch, variant=variant)
    selected = 'acestep-v15-' + variant
    name = next(n for n in music._ACESTEP_VARIANT_CODE[variant] if n.startswith('modeling_'))
    source = f'packages/acestep/models/{variant}/{name}'
    copy = f'checkpoints/{selected}/{name}'
    common = 'packages/acestep/models/common/configuration_acestep_v15.py'
    changes = {
        'missing-source': {source: None},
        'missing-copy': {copy: None},
        'both-rehashed': {source: b'changed code', copy: b'changed code'},
        'missing-common': {common: None},
        'valid': {},
    }[case]
    if changes:
        manifest = _revise_inventory(manifest, changes)
        with pytest.raises(music.ModelManifestError, match='reviewed model code'):
            until_binary(tmp_path / 'score.wav', manifest, monkeypatch)
    else:
        with pytest.raises(_ReachedBinary):
            until_binary(tmp_path / 'score.wav', manifest, monkeypatch)
    assert not (tmp_path / 'score.music-work').exists()


def test_checkpoint_code_mutation_after_inventory(tmp_path, monkeypatch):
    manifest = profile(tmp_path / 'model', monkeypatch)
    manifest.verify(require_complete=True)
    name = 'checkpoints/acestep-v15-turbo/modeling_acestep_v15_turbo.py'
    manifest.asset(name).write_bytes(b'changed after inventory')
    with pytest.raises(music.ModelManifestError, match='changed after verification'):
        music._acestep_checkpoint_code(manifest, COMPONENTS[2], lambda: False)


def test_checkpoint_code_cancellation_before_access(tmp_path, monkeypatch):
    manifest = profile(tmp_path / 'model', monkeypatch)
    with pytest.raises(InterruptedError, match='checkpoint preflight cancelled'):
        music._acestep_checkpoint_code(manifest, COMPONENTS[2], lambda: True)
