"""Storage accounting must not use a directory changed after admission."""
from pathlib import Path
import sys

import pytest
from carr_library.audio import jobs


def substitute(directory, replacement, kind):
    directory.rename(directory.with_name(directory.name + '-retained'))
    if kind == 'directory':
        replacement.rename(directory)
    else:
        try:
            directory.symlink_to(replacement, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f'Directory symlinks are unavailable: {exc}')


@pytest.mark.parametrize('kind', ['directory', 'symlink'])
@pytest.mark.parametrize('phase', ['before_scan', 'before_entry'])
def test_stop_callback_cannot_substitute_admitted_directory(tmp_path, monkeypatch, kind, phase):
    root, replacement = tmp_path / 'root', tmp_path / 'replacement'
    root.mkdir()
    replacement.mkdir()
    (root / 'payload').write_bytes(b'old')
    (replacement / 'payload').write_bytes(b'replacement')
    calls = 0
    original_scan = jobs.os.scandir
    opened = False

    def scan(path):
        nonlocal opened
        assert Path(path) == root
        if phase == 'before_scan' and calls >= 2:
            pytest.fail('A substituted directory was opened')
        opened = True
        return original_scan(path)

    def cancelled():
        nonlocal calls
        calls += 1
        if calls == (2 if phase == 'before_scan' else 3):
            assert opened == (phase == 'before_entry')
            try:
                substitute(root, replacement, kind)
            except PermissionError as exc:
                if sys.platform == 'win32' and phase == 'before_entry' and getattr(exc, 'winerror', None) in (5, 32):
                    pytest.skip('Windows denied replacing a directory with an open scan handle')
                raise
        return False

    monkeypatch.setattr(jobs.os, 'scandir', scan)
    with pytest.raises(ValueError):
        jobs.storage_bytes(root, cancelled=cancelled)
    assert (tmp_path / 'root-retained' / 'payload').read_bytes() == b'old'
    assert (root / 'payload').read_bytes() == b'replacement'


def test_discovered_directory_must_keep_identity(tmp_path, monkeypatch):
    root, replacement = tmp_path / 'root', tmp_path / 'replacement'
    root.mkdir()
    child = root / 'child'
    child.mkdir()
    replacement.mkdir()
    (child / 'payload').write_bytes(b'old')
    (replacement / 'payload').write_bytes(b'new')
    original_scan = jobs.os.scandir

    class Scan:
        def __enter__(self):
            self.iterator = original_scan(root)
            return self.iterator

        def __iter__(self):
            return self.iterator

        def __exit__(self, *exc):
            self.iterator.close()
            substitute(child, replacement, 'directory')

    def scan(path):
        if Path(path) == root:
            return Scan()
        pytest.fail('A replaced queued directory was opened')

    monkeypatch.setattr(jobs.os, 'scandir', scan)
    with pytest.raises(ValueError):
        jobs.storage_bytes(root)
    assert (root / 'child-retained' / 'payload').read_bytes() == b'old'
    assert (root / 'child' / 'payload').read_bytes() == b'new'


def test_empty_root_replaced_during_final_stop_check(tmp_path):
    root, replacement = tmp_path / 'root', tmp_path / 'replacement'
    root.mkdir()
    replacement.mkdir()
    (replacement / 'payload').write_bytes(b'new')
    calls = 0

    def cancelled():
        nonlocal calls
        calls += 1
        if calls == 3:
            substitute(root, replacement, 'directory')
        return False

    with pytest.raises(ValueError):
        jobs.storage_bytes(root, cancelled=cancelled)


@pytest.mark.parametrize('size', [0, 3, 65537])
def test_stable_storage_tree(tmp_path, size):
    child = tmp_path / 'child'
    child.mkdir()
    (tmp_path / 'payload').write_bytes(b'a' * size)
    (child / 'payload').write_bytes(b'b' * size)
    assert jobs.storage_bytes(tmp_path) == 2 * size


def test_missing_private_stage_is_tolerated(tmp_path, monkeypatch):
    child = tmp_path / 'stage'
    child.mkdir()
    (tmp_path / 'payload').write_bytes(b'abc')
    original = jobs.checked_directory

    def checked(path, *args, **kwargs):
        if Path(path) == child:
            child.rmdir()
        return original(path, *args, **kwargs)

    monkeypatch.setattr(jobs, 'checked_directory', checked)
    assert jobs.storage_bytes(tmp_path) == 3


def test_stop_wins_before_re_admission(tmp_path, monkeypatch):
    calls = 0

    def cancelled():
        nonlocal calls
        calls += 1
        return calls == 2

    def forbidden(*args, **kwargs):
        pytest.fail('A cancelled operation opened the directory')

    monkeypatch.setattr(jobs.os, 'scandir', forbidden)
    with pytest.raises(jobs.RenderCancelled):
        jobs.storage_bytes(tmp_path, cancelled=cancelled)


def test_missing_root_is_zero(tmp_path):
    assert jobs.storage_bytes(tmp_path / 'missing') == 0
