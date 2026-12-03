"""Exercise immutable model admission with small synthetic files."""

from hashlib import sha256
import os

import pytest

from carr_library import semantic


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    root = tmp_path / 'model'
    root.mkdir()
    file = root / 'model_optimized.onnx'
    file.write_bytes(b'checked')
    metadata = root / 'config.json'
    metadata.write_bytes(b'{}')
    manifest = {**semantic.APPROVED_MANIFEST, 'hashes': {
        path.name: sha256(path.read_bytes()).hexdigest() for path in (file, metadata)
    }}
    monkeypatch.setattr(semantic, 'APPROVED_MANIFEST', manifest)
    return root, file, manifest


def test_model_hash_and_optional_manifest_stay_exact(bundle):
    root, file, manifest = bundle
    assert semantic.verify_model_bundle(root, manifest) == root
    file.write_bytes(b'changed')
    with pytest.raises(ValueError, match='SHA256 mismatch'):
        semantic.verify_model_bundle(root, manifest)


def test_alteration_after_hashing_cannot_admit_a_mutated_model(bundle):
    root, file, manifest = bundle
    before = file.stat()
    attempted = False
    try:
        with semantic._verified_model_bundle(root, manifest):
            assert file.read_bytes() == b'checked'
            try:
                file.write_bytes(b'changed')
            except PermissionError:
                assert os.name == 'nt' and file.read_bytes() == b'checked'
            else:
                attempted = True
                os.utime(file, ns=(before.st_atime_ns, before.st_mtime_ns))
    except RuntimeError as error:
        assert attempted and 'changed' in str(error)
    else:
        assert not attempted


def test_added_inventory_file_invalidates_initialization(bundle):
    root, _, manifest = bundle
    with pytest.raises(ValueError, match='inventory changed'):
        with semantic._verified_model_bundle(root, manifest):
            (root / 'unlisted').write_bytes(b'other')
