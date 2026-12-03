"""Repeated storage admission must retain path guards without redundant walks."""
import os
from pathlib import Path

import pytest
from carr_library.audio import jobs


@pytest.mark.skipif(os.name != 'posix', reason='POSIX absolute-path optimization')
@pytest.mark.parametrize('size', [0, 3, 65537])
def test_full_admission_once_per_directory(tmp_path, monkeypatch, size):
    root = tmp_path / 'root'
    child = root / 'child'
    child.mkdir(parents=True)
    for directory in (root, child):
        for index in range(12):
            (directory / str(index)).write_bytes(b'x' * size)
    calls = []
    original = jobs.checked_directory

    def checked(path, *args, **kwargs):
        calls.append(Path(path))
        return original(path, *args, **kwargs)

    monkeypatch.setattr(jobs, 'checked_directory', checked)
    assert jobs.storage_bytes(root) == 24 * size
    assert calls.count(root) == 1
    assert calls.count(child) == 1


@pytest.mark.skipif(os.name != 'posix', reason='POSIX symlink semantics')
@pytest.mark.parametrize('phase', [2, 3, 4])
def test_ancestor_symlink_with_same_leaf_identity_rejected(tmp_path, phase):
    outer = tmp_path / 'outer'
    root = outer / 'root'
    root.mkdir(parents=True)
    (root / 'payload').write_bytes(b'old')
    identity = root.lstat().st_ino
    retained = tmp_path / 'retained'
    calls = 0

    def cancelled():
        nonlocal calls
        calls += 1
        if calls == phase:
            outer.rename(retained)
            outer.symlink_to(retained, target_is_directory=True)
            assert root.lstat().st_ino == identity
        return False

    # Phases: before scandir, before processing the file, final Stop check.
    with pytest.raises(ValueError):
        jobs.storage_bytes(root, cancelled=cancelled)
    assert (retained / 'root' / 'payload').read_bytes() == b'old'
    assert calls >= phase


@pytest.mark.skipif(os.name != 'posix', reason='POSIX symlink semantics')
def test_repeated_admission_counts_links_not_external_payload(tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    external = tmp_path / 'external'
    external.mkdir()
    (external / 'large').write_bytes(b'x' * 65537)
    (root / 'ordinary').write_bytes(b'abc')
    os.link(root / 'ordinary', root / 'hardlink')
    (root / 'linked').symlink_to(external, target_is_directory=True)
    (root / 'dangling').symlink_to(tmp_path / 'missing')
    expected = sum(path.lstat().st_size for path in root.iterdir())
    assert jobs.storage_bytes(root) == expected


def test_relative_path_keeps_full_admission(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = Path('root')
    root.mkdir()
    (root / 'payload').write_bytes(b'abc')
    calls = []
    original = jobs.checked_directory

    def checked(path, *args, **kwargs):
        calls.append(Path(path))
        return original(path, *args, **kwargs)

    monkeypatch.setattr(jobs, 'checked_directory', checked)
    assert jobs.storage_bytes(root) == 3
    assert calls.count(root) >= 4


@pytest.mark.skipif(os.name != 'posix', reason='Portable name can be created on POSIX')
@pytest.mark.parametrize('name', ['CON', 'ambiguous.', 'alternate:stream'])
def test_first_admission_still_checks_portable_names(tmp_path, name):
    root = tmp_path / name
    root.mkdir()
    (root / 'payload').write_bytes(b'abc')
    with pytest.raises(ValueError):
        jobs.storage_bytes(root)
