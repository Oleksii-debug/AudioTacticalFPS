"""Synthetic model files; no model download, inference or Windows claims."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

import pytest

spec = importlib.util.spec_from_file_location(
    'model_bundle', Path(__file__).resolve().parents[2] / 'packaging/model_bundle.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / 'model'
    folder.mkdir()
    for name in m.FILES:
        (folder / name).write_bytes(('fixture:' + name).encode())
    return folder


def test_exact_inventory(root):
    assert m.hashes(root) == {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
                              for name in m.FILES}


def test_unexpected_entry_short_circuits(root, monkeypatch):
    from contextlib import contextmanager
    from types import SimpleNamespace
    original = os.scandir
    @contextmanager
    def entries(path):
        if Path(path) == root:
            def generate():
                yield SimpleNamespace(name='unexpected', path=str(root / 'unexpected'))
                raise AssertionError('must stop at first unexpected entry')
            yield generate()
        else:
            with original(path) as iterator:
                yield iterator
    monkeypatch.setattr(os, 'scandir', entries)
    with pytest.raises(ValueError, match='unexpected'):
        m.hashes(root)


@pytest.mark.parametrize('change', ['replacement', 'same_bytes', 'growth', 'shrink', 'symlink'])
def test_change_between_admission_and_read(root, monkeypatch, change):
    selected = root / 'config.json'
    original = Path.lstat
    done = False
    def changed(path):
        nonlocal done
        info = original(path)
        if path == selected and not done:
            done = True
            if change in ('replacement', 'same_bytes'):
                other = root.parent / 'replacement'
                other.write_bytes(selected.read_bytes() if change == 'same_bytes' else b'other')
                os.replace(other, selected)
            elif change == 'growth':
                with selected.open('ab') as stream:
                    stream.write(b'growth')
            elif change == 'shrink':
                selected.write_bytes(b'')
            else:
                other = root.parent / 'outside'
                other.write_bytes(b'outside')
                selected.unlink()
                try:
                    selected.symlink_to(other)
                except OSError:
                    pytest.skip('symlinks unavailable')
        return info
    monkeypatch.setattr(Path, 'lstat', changed)
    with pytest.raises((ValueError, OSError)):
        m.hashes(root)
    assert done


def test_new_entry_during_hash(root, monkeypatch):
    # Inject after the last file has been admitted, before hashing starts.
    original = Path.lstat
    last = root / sorted(m.FILES)[-1]
    done = False
    def changed(path):
        nonlocal done
        info = original(path)
        if path == last and not done:
            done = True
            (root / 'extra').write_bytes(b'extra')
        return info
    monkeypatch.setattr(Path, 'lstat', changed)
    with pytest.raises(ValueError, match='unexpected'):
        m.hashes(root)


def _run_main(root, destination, monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['model_bundle.py', str(root), str(destination)])
    monkeypatch.setattr(m, 'seal', lambda path: {'hashes': {'config.json': 'a' * 64}})
    m.main()


def test_manifest_success(root, monkeypatch):
    target = root.parent / 'manifest.json'
    _run_main(root, target, monkeypatch)
    assert json.loads(target.read_text()) == {'hashes': {'config.json': 'a' * 64}}
    assert target.stat().st_nlink == 1
    assert not list(target.parent.glob('.model-manifest-*'))


def test_existing_manifest_preserved(root, monkeypatch):
    target = root.parent / 'manifest.json'
    target.write_bytes(b'previous')
    with pytest.raises(FileExistsError):
        _run_main(root, target, monkeypatch)
    assert target.read_bytes() == b'previous'
    assert not list(target.parent.glob('.model-manifest-*'))


def test_partial_json_never_published(root, monkeypatch):
    target = root.parent / 'manifest.json'
    def interrupted(value, stream, **kwargs):
        stream.write('{"partial":')
        raise OSError('synthetic disk failure')
    monkeypatch.setattr(m.json, 'dump', interrupted)
    with pytest.raises(OSError, match='disk failure'):
        _run_main(root, target, monkeypatch)
    assert not target.exists()
    assert not list(target.parent.glob('.model-manifest-*'))


def test_fsync_failure_never_published(root, monkeypatch):
    target = root.parent / 'manifest.json'
    def interrupted(fd):
        raise OSError('synthetic fsync failure')
    monkeypatch.setattr(os, 'fsync', interrupted)
    with pytest.raises(OSError, match='fsync failure'):
        _run_main(root, target, monkeypatch)
    assert not target.exists()
    assert not list(target.parent.glob('.model-manifest-*'))
