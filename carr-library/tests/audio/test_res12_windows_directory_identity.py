"""Directory enumeration may omit Windows inode/device identity."""
from pathlib import Path
import stat
from types import SimpleNamespace

import pytest
from carr_library.audio import jobs


def omit_enumerated_identity(monkeypatch, *, on_close=lambda path: None,
                             on_directory_stat=lambda path: None):
    original = jobs.os.scandir

    class Entry:
        def __init__(self, entry):
            self.entry = entry
            self.path = entry.path

        def stat(self, *, follow_symlinks):
            info = self.entry.stat(follow_symlinks=follow_symlinks)
            if not stat.S_ISDIR(info.st_mode):
                return info
            on_directory_stat(Path(self.path))
            return SimpleNamespace(st_mode=info.st_mode, st_dev=0, st_ino=0,
                                   st_size=info.st_size,
                                   st_file_attributes=getattr(info, 'st_file_attributes', 0))

    class Scan:
        def __init__(self, path):
            self.path = Path(path)
            self.scan = original(path)
            self.closed = False

        def __enter__(self):
            return self

        def __iter__(self):
            return self

        def __next__(self):
            return Entry(next(self.scan))

        def close(self):
            if self.closed:
                return
            self.closed = True
            self.scan.close()
            on_close(self.path)

        def __exit__(self, *exc):
            self.close()

    monkeypatch.setattr(jobs.os, 'scandir', Scan)


@pytest.mark.parametrize('size', [0, 3, 65537])
def test_incomplete_enumeration_stat_counts_nested_tree(tmp_path, monkeypatch, size):
    child = tmp_path / 'child'
    grandchild = child / 'grandchild'
    grandchild.mkdir(parents=True)
    for directory in (tmp_path, child, grandchild):
        (directory / 'payload').write_bytes(b'x' * size)
    omit_enumerated_identity(monkeypatch)
    assert jobs.storage_bytes(tmp_path) == 3 * size


def test_incomplete_enumeration_stat_still_binds_queued_directory(tmp_path, monkeypatch):
    root, replacement = tmp_path / 'root', tmp_path / 'replacement'
    child = root / 'child'
    child.mkdir(parents=True)
    replacement.mkdir()
    (child / 'payload').write_bytes(b'old')
    (replacement / 'payload').write_bytes(b'new')

    def swap(path):
        if path == root:
            child.rename(root / 'retained')
            replacement.rename(child)

    omit_enumerated_identity(monkeypatch, on_close=swap)
    with pytest.raises(ValueError, match='changed during accounting'):
        jobs.storage_bytes(root)
    assert (root / 'retained' / 'payload').read_bytes() == b'old'
    assert (child / 'payload').read_bytes() == b'new'


def test_incomplete_enumeration_stat_tolerates_disappearing_child(tmp_path, monkeypatch):
    child = tmp_path / 'child'
    child.mkdir()
    (tmp_path / 'payload').write_bytes(b'abc')

    def disappear(path):
        if path == child:
            path.rmdir()

    omit_enumerated_identity(monkeypatch, on_directory_stat=disappear)
    assert jobs.storage_bytes(tmp_path) == 3


def test_missing_path_identity_fails_closed(tmp_path, monkeypatch):
    original = Path.lstat

    def no_identity(path):
        info = original(path)
        if path != tmp_path:
            return info
        return SimpleNamespace(st_mode=info.st_mode, st_dev=0, st_ino=0,
                               st_size=info.st_size,
                               st_file_attributes=getattr(info, 'st_file_attributes', 0))

    monkeypatch.setattr(Path, 'lstat', no_identity)
    with pytest.raises(ValueError, match='identity is unavailable'):
        jobs.storage_bytes(tmp_path)
