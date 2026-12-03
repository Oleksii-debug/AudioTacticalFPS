"""Synthetic model files; exercise the real local manifest admission path."""
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

from carr_library import semantic
from carr_library.audio import jobs


@pytest.fixture
def model(tmp_path, monkeypatch):
    root = tmp_path / 'model'
    root.mkdir()
    payload = root / 'model_optimized.onnx'
    payload.write_bytes(b'synthetic weights')
    manifest = {**semantic.APPROVED_MANIFEST, 'hashes': {
        payload.name: sha256(payload.read_bytes()).hexdigest(),
    }}
    monkeypatch.setattr(semantic, 'APPROVED_MANIFEST', manifest)
    path = tmp_path / 'manifest.json'
    path.write_text(json.dumps(manifest), encoding='utf-8')
    return root, manifest, path


@pytest.mark.parametrize('representation', ['dict', 'path', 'str', 'implicit'])
def test_approved_manifest(model, representation):
    root, manifest, path = model
    value = {'dict': manifest, 'path': path, 'str': str(path), 'implicit': None}[representation]
    assert semantic.verify_model_bundle(root, value) == root


@pytest.mark.parametrize('field', ['repo', 'revision', 'license', 'hashes'])
def test_mismatched_manifest(model, field):
    root, manifest, path = model
    invalid = {**manifest, field: 'wrong'}
    path.write_text(json.dumps(invalid), encoding='utf-8')
    with pytest.raises(ValueError, match='not the approved'):
        semantic.verify_model_bundle(root, path)


@pytest.mark.parametrize('field', ['repo', 'revision', 'hashes', 'model_optimized.onnx'])
def test_duplicate_field_rejected_even_when_last_value_is_approved(model, field):
    root, manifest, path = model
    text = json.dumps(manifest)
    key = json.dumps(field) + ':'
    text = text.replace(key, key + '"wrong", ' + key, 1)
    assert json.loads(text) == manifest
    path.write_text(text, encoding='utf-8')
    with pytest.raises(ValueError, match='Duplicate'):
        semantic.verify_model_bundle(root, path)


@pytest.mark.parametrize('alias', ['symlink', 'parent-symlink', 'hardlink'])
def test_linked_manifest_rejected(model, alias, tmp_path):
    root, _, path = model
    linked = tmp_path / 'alias.json'
    try:
        if alias == 'symlink':
            linked.symlink_to(path)
        elif alias == 'parent-symlink':
            linked = tmp_path / 'alias'
            linked.symlink_to(tmp_path, target_is_directory=True)
            linked = linked / path.name
        else:
            os.link(path, linked)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f'filesystem does not allow {alias}: {exc}')
    with pytest.raises(ValueError):
        semantic.verify_model_bundle(root, linked)


def test_nonregular_manifest_rejected_before_blocking_read(model, tmp_path, monkeypatch):
    root, _, _ = model
    if os.name == 'nt':
        # Windows named pipes are device-namespace objects, not POSIX FIFOs.
        # Admission must reject the namespace before any native handle open.
        path = Path(r'\\.\pipe\res11-model-manifest')
    else:
        path = tmp_path / 'pipe.json'
        os.mkfifo(path)
    real_read = Path.read_text
    real_open = Path.open
    real_json_open = jobs._open_json_file

    def no_special_read(self, *args, **kwargs):
        assert self != path, 'nonregular manifest must not reach read_text'
        return real_read(self, *args, **kwargs)

    def no_special_open(self, *args, **kwargs):
        assert self != path, 'nonregular manifest must not reach open'
        return real_open(self, *args, **kwargs)

    def no_special_json_open(selected):
        assert selected != path, 'nonregular manifest must not reach native open'
        return real_json_open(selected)

    monkeypatch.setattr(Path, 'read_text', no_special_read)
    monkeypatch.setattr(Path, 'open', no_special_open)
    monkeypatch.setattr(jobs, '_open_json_file', no_special_json_open)
    with pytest.raises(ValueError):
        semantic.verify_model_bundle(root, path)


def test_directory_manifest_rejected_before_native_open(model, tmp_path, monkeypatch):
    root, _, _ = model
    path = tmp_path / 'directory.json'
    path.mkdir()
    original = jobs._open_json_file

    def no_directory_open(selected):
        assert selected != path, 'directory manifest must not reach native open'
        return original(selected)

    monkeypatch.setattr(jobs, '_open_json_file', no_directory_open)
    with pytest.raises(ValueError):
        semantic.verify_model_bundle(root, path)


def test_oversized_manifest_rejected(model):
    root, _, path = model
    path.write_bytes(path.read_bytes() + b' ' * 64_000)
    with pytest.raises(ValueError, match='too large'):
        semantic.verify_model_bundle(root, path)


def test_manifest_must_remain_within_read_budget(model, monkeypatch):
    root, _, path = model
    # Simulate growth after the first path observation, before handle opening.
    original_open = Path.open
    original_read = Path.read_text
    original_json_open = jobs._open_json_file

    def grow():
        with original_open(path, 'ab') as stream:
            stream.write(b' ' * 64_000)

    def open_after_growth(selected):
        if selected == path:
            grow()
        return original_json_open(selected)

    def read_after_growth(self, *args, **kwargs):
        if self == path:
            grow()
        return original_read(self, *args, **kwargs)

    monkeypatch.setattr(jobs, '_open_json_file', open_after_growth)
    monkeypatch.setattr(Path, 'read_text', read_after_growth)
    with pytest.raises(ValueError, match='too large|changed'):
        semantic.verify_model_bundle(root, path)
