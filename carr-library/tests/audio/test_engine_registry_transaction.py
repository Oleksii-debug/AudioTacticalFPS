"""Synthetic engine registration: lock boundaries, cancellation and revision recovery."""
from contextlib import contextmanager
import hashlib
import json

import pytest

from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError
from carr_library.runtime_settings import EngineProfileStore


def installation(tmp_path, name='pack'):
    root = tmp_path / name
    root.mkdir()
    payloads = {'piper.exe': b'synthetic executable, never run', 'voice.onnx': b'synthetic model',
                'voice.json': b'{}'}
    for filename, data in payloads.items():
        (root / filename).write_bytes(data)
    value = dict(schema_version=1, engine='piper', model_id=name, revision='a' * 40,
                 license='Synthetic test assets only', license_accepted=True, trusted_weights=True,
                 files={filename: hashlib.sha256(raw).hexdigest() for filename, raw in payloads.items()},
                 settings=dict(executable='piper.exe', model='voice.onnx', config='voice.json',
                               language='uk', name='Synthetic local voice'))
    path = root / 'manifest.json'
    path.write_text(json.dumps(value), encoding='utf-8')
    return path


@pytest.fixture
def registry(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    return EngineProfileStore(root)


def mutate_on_lock(registry, monkeypatch, mutation):
    original = registry._writer

    @contextmanager
    def writer():
        with original():
            mutation()
            yield

    monkeypatch.setattr(registry, '_writer', writer)


@pytest.mark.parametrize('operation', ['register', 'enable'])
@pytest.mark.parametrize('mutation', ['same-size-model', 'missing-model', 'extra-file', 'manifest'])
def test_mutated_installation_rejected_under_writer(registry, tmp_path, monkeypatch, operation, mutation):
    path = installation(tmp_path)
    if operation == 'enable':
        profile = registry.register(path, enabled=False)
        before = registry.path.read_bytes()
    else:
        profile = None
        before = None
    captured = registry.inspect(path).manifest.manifest_sha256

    def change():
        asset = path.parent / 'voice.onnx'
        if mutation == 'same-size-model':
            asset.write_bytes(b'x' * asset.stat().st_size)
        elif mutation == 'missing-model':
            asset.unlink()
        elif mutation == 'extra-file':
            (path.parent / 'unlisted.bin').write_bytes(b'unreviewed')
        else:
            value = json.loads(path.read_bytes())
            value['revision'] = 'b' * 40
            path.write_text(json.dumps(value), encoding='utf-8')

    mutate_on_lock(registry, monkeypatch, change)
    with pytest.raises((ModelManifestError, FileNotFoundError)):
        if operation == 'enable':
            registry.set_enabled(profile.id, True)
        else:
            registry.register(path, expected_sha256=captured)
    if before is None:
        assert not registry.path.exists()
    else:
        assert registry.path.read_bytes() == before
        assert not registry.snapshot().profile(profile.id).enabled


def test_reenable_restored_revision_disables_only_other_revision_at_same_path(registry, tmp_path):
    path = installation(tmp_path)
    old_bytes = path.read_bytes()
    old = registry.register(path, name='Old revision')
    value = json.loads(old_bytes)
    value['revision'] = 'b' * 40
    path.write_text(json.dumps(value), encoding='utf-8')
    newer = registry.register(path, name='New revision')
    unrelated = registry.register(installation(tmp_path, 'other'))
    path.write_bytes(old_bytes)
    registry.set_enabled(old.id, True)
    reopened = EngineProfileStore(registry.library_root)
    rows = {p.id: p for p in reopened.snapshot().profiles}
    assert rows[old.id].enabled and not rows[newer.id].enabled and rows[unrelated.id].enabled
    assert reopened.admit(old.id).manifest.manifest_sha256 == old.manifest_sha256
    with pytest.raises(ModelManifestError, match='disabled'):
        reopened.admit(newer.id)


def test_cancel_after_final_manifest_load_preserves_existing_registry(registry, tmp_path, monkeypatch):
    registry.register(installation(tmp_path, 'existing'))
    path = installation(tmp_path)
    before = registry.path.read_bytes()
    original_load = LocalModelManifest.load
    original_inspect = registry.inspect
    inspected = False
    cancelled = False

    def inspect(*args, **kwargs):
        nonlocal inspected
        result = original_inspect(*args, **kwargs)
        inspected = True
        return result

    def load(*args, **kwargs):
        nonlocal cancelled
        result = original_load(*args, **kwargs)
        if inspected:
            cancelled = True
        return result

    monkeypatch.setattr(registry, 'inspect', inspect)
    monkeypatch.setattr(LocalModelManifest, 'load', staticmethod(load))
    with pytest.raises(InterruptedError):
        registry.register(path, cancelled=lambda: cancelled)
    assert registry.path.read_bytes() == before


def test_cancel_after_review_preserves_disabled_profile(registry, tmp_path, monkeypatch):
    profile = registry.register(installation(tmp_path), enabled=False)
    before = registry.path.read_bytes()
    original = registry.review
    cancelled = False

    def review(*args, **kwargs):
        nonlocal cancelled
        result = original(*args, **kwargs)
        cancelled = True
        return result

    monkeypatch.setattr(registry, 'review', review)
    with pytest.raises(InterruptedError):
        registry.set_enabled(profile.id, True, cancelled=lambda: cancelled)
    assert registry.path.read_bytes() == before


def test_disconnected_profile_can_still_be_disabled(registry, tmp_path):
    path = installation(tmp_path)
    profile = registry.register(path)
    path.unlink()
    registry.set_enabled(profile.id, False)
    assert not registry.snapshot().profile(profile.id).enabled
