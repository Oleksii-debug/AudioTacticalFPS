"""Synthetic model inventory: reject unexpected entries before unbounded scans."""
from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from carr_library import semantic


@pytest.fixture
def model(tmp_path, monkeypatch):
    root = tmp_path / 'model'
    root.mkdir()
    hashes = {}
    for name in ('model_optimized.onnx', 'tokenizer.json', 'config.json'):
        payload = name.encode('utf-8')
        (root / name).write_bytes(payload)
        hashes[name] = sha256(payload).hexdigest()
    monkeypatch.setattr(semantic, 'APPROVED_MANIFEST', {'hashes': hashes})
    return root, tuple(hashes)


@pytest.mark.parametrize('phase', ['admission', 'initialization'])
@pytest.mark.parametrize('position', [0, 1, 3])
def test_first_unexpected_entry_stops_inventory(model, monkeypatch, phase, position):
    root, names = model
    invalid = 'unexpected.bin'
    observed = []
    original_iterdir, original_scandir = Path.iterdir, os.scandir
    armed = phase == 'admission'

    def entries():
        for name in (*names[:position], invalid):
            observed.append(name)
            yield name
        pytest.fail('inventory inspected entries beyond the first unexpected name')

    def iterdir(path):
        if path == root and armed:
            return (root / name for name in entries())
        return original_iterdir(path)

    @contextmanager
    def scandir(path):
        if Path(path) == root and armed:
            yield (SimpleNamespace(name=name) for name in entries())
        else:
            with original_scandir(path) as iterator:
                yield iterator

    monkeypatch.setattr(Path, 'iterdir', iterdir)
    monkeypatch.setattr(os, 'scandir', scandir)
    message = 'Missing or unexpected' if armed else 'inventory changed'
    with pytest.raises(ValueError, match=message):
        with semantic._verified_model_bundle(root, None):
            assert phase == 'initialization'
            armed = True
    assert observed == [*names[:position], invalid]


@pytest.mark.parametrize('phase', ['admission', 'initialization'])
def test_missing_inventory_entry_remains_rejected(model, phase):
    root, names = model
    if phase == 'admission':
        (root / names[0]).unlink()
    # A missing file during initialization is simulated by hiding the directory
    # entry rather than unlinking an open Windows model handle.
    message = 'Missing or unexpected' if phase == 'admission' else 'inventory changed'
    if phase == 'admission':
        with pytest.raises(ValueError, match=message):
            with semantic._verified_model_bundle(root, None):
                pytest.fail('incomplete model admitted')
    else:
        with pytest.MonkeyPatch.context() as monkeypatch:
            original_iterdir, original_scandir = Path.iterdir, os.scandir
            armed = False
            def iterdir(path):
                return (p for p in original_iterdir(path) if not (armed and path == root and p.name == names[0]))
            @contextmanager
            def scandir(path):
                with original_scandir(path) as iterator:
                    yield (e for e in iterator if not (armed and Path(path) == root and e.name == names[0]))
            monkeypatch.setattr(Path, 'iterdir', iterdir)
            monkeypatch.setattr(os, 'scandir', scandir)
            with pytest.raises(ValueError, match=message):
                with semantic._verified_model_bundle(root, None):
                    armed = True


def test_complete_inventory_and_hashes_remain_accepted(model):
    root, _ = model
    with semantic._verified_model_bundle(root, None) as admitted:
        assert admitted == root
