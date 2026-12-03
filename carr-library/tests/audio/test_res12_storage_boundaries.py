"""Shared storage helpers: cancellation, link boundaries and durable retry."""
from contextlib import contextmanager
import errno
import hashlib
import os
from pathlib import Path

import pytest
from carr_library.audio import jobs


def test_hash_cancelled_before_input_open(tmp_path, monkeypatch):
    source = tmp_path / 'джерело.wav'
    source.write_bytes(b'abc')
    def forbidden(*args, **kwargs):
        pytest.fail('A cancelled hash must not open the input')
    monkeypatch.setattr(jobs, 'verified_reader', forbidden)
    with pytest.raises(jobs.RenderCancelled):
        jobs.sha256_file(source, cancelled=lambda: True)


def test_hash_cancelled_after_verified_reader_exit(tmp_path, monkeypatch):
    source = tmp_path / 'source.wav'
    source.write_bytes(b'abc')
    stopped = False
    original = jobs.verified_reader
    @contextmanager
    def reader(*args, **kwargs):
        nonlocal stopped
        with original(*args, **kwargs) as stream:
            yield stream
        stopped = True
    monkeypatch.setattr(jobs, 'verified_reader', reader)
    with pytest.raises(jobs.RenderCancelled):
        jobs.sha256_file(source, cancelled=lambda: stopped)


@pytest.mark.parametrize('payload', [b'', b'abc', b'a' * (1024 * 1024 + 1)],
                         ids=['empty', 'three-bytes', 'over-one-mib'])
def test_hash_native_payload(tmp_path, payload):
    path = tmp_path / 'джерело.wav'
    path.write_bytes(payload)
    assert jobs.sha256_file(path) == hashlib.sha256(payload).hexdigest()


def test_publish_cancelled_before_stage(tmp_path, monkeypatch):
    source, target = tmp_path / 'source.wav', tmp_path / 'target.wav'
    source.write_bytes(b'abc')
    def forbidden(*args, **kwargs):
        pytest.fail('A cancelled publication must not allocate a stage')
    monkeypatch.setattr(jobs.tempfile, 'mkstemp', forbidden)
    with pytest.raises(jobs.RenderCancelled):
        jobs.publish_new(source, target, cancelled=lambda: True)
    assert not target.exists()


def test_publish_cancelled_after_directory_check(tmp_path, monkeypatch):
    source, target = tmp_path / 'source.wav', tmp_path / 'target.wav'
    source.write_bytes(b'abc')
    stopped = False
    original = jobs.checked_directory
    def checked(*args, **kwargs):
        nonlocal stopped
        path = original(*args, **kwargs)
        stopped = True
        return path
    def forbidden(*args, **kwargs):
        pytest.fail('Stop during admission must prevent stage allocation')
    monkeypatch.setattr(jobs, 'checked_directory', checked)
    monkeypatch.setattr(jobs.tempfile, 'mkstemp', forbidden)
    with pytest.raises(jobs.RenderCancelled):
        jobs.publish_new(source, target, cancelled=lambda: stopped)


def test_publish_cancelled_after_stage_allocation(tmp_path, monkeypatch):
    source, target = tmp_path / 'source.wav', tmp_path / 'target.wav'
    source.write_bytes(b'abc')
    stopped = False
    original = jobs.tempfile.mkstemp
    def allocate(*args, **kwargs):
        nonlocal stopped
        result = original(*args, **kwargs)
        stopped = True
        return result
    def forbidden(*args, **kwargs):
        pytest.fail('Stop after stage allocation must prevent input opening')
    monkeypatch.setattr(jobs.tempfile, 'mkstemp', allocate)
    monkeypatch.setattr(jobs, 'verified_reader', forbidden)
    with pytest.raises(jobs.RenderCancelled):
        jobs.publish_new(source, target, cancelled=lambda: stopped)
    assert list(tmp_path.iterdir()) == [source]


def test_publish_disk_error_retry_preserves_source(tmp_path, monkeypatch):
    source, target = tmp_path / 'джерело.wav', tmp_path / 'результат.wav'
    payload = b'abc' * 10000
    source.write_bytes(payload)
    original = jobs.os.fsync
    def full(_fd):
        raise OSError(errno.ENOSPC, 'synthetic disk exhaustion')
    with monkeypatch.context() as patch:
        patch.setattr(jobs.os, 'fsync', full)
        with pytest.raises(OSError) as exc:
            jobs.publish_new(source, target)
        assert exc.value.errno == errno.ENOSPC
    assert jobs.os.fsync is original
    assert list(tmp_path.iterdir()) == [source]
    jobs.publish_new(source, target)
    assert target.read_bytes() == source.read_bytes() == payload
    assert not os.path.samefile(source, target)
    with pytest.raises(FileExistsError):
        jobs.publish_new(source, target)
    assert target.read_bytes() == payload


def directory_link(link, target):
    try:
        link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f'Directory symlinks are unavailable: {exc}')


def test_storage_rejects_selected_link(tmp_path):
    outside = tmp_path / 'outside'
    outside.mkdir()
    (outside / 'private').write_bytes(b'x' * 10000)
    root = tmp_path / 'root'
    directory_link(root, outside)
    with pytest.raises(ValueError):
        jobs.storage_bytes(root)


def test_storage_rejects_linked_ancestor(tmp_path):
    outside = tmp_path / 'outside'
    outside.mkdir()
    (outside / 'project').mkdir()
    (outside / 'project' / 'private').write_bytes(b'x' * 10000)
    link = tmp_path / 'alias'
    directory_link(link, outside)
    with pytest.raises(ValueError):
        jobs.storage_bytes(link / 'project')


def test_storage_rechecks_discovered_directory(tmp_path, monkeypatch):
    root, outside = tmp_path / 'root', tmp_path / 'outside'
    root.mkdir()
    outside.mkdir()
    (outside / 'private').write_bytes(b'x' * 10000)
    child = root / 'child'
    child.mkdir()
    probe = tmp_path / 'probe'
    directory_link(probe, outside)
    original = jobs.os.scandir
    class Scan:
        def __enter__(self):
            self.iterator = original(root)
            return self
        def __iter__(self):
            return self.iterator
        def __exit__(self, *exc):
            self.iterator.close()
            child.rmdir()
            probe.rename(child)
    def scan(path):
        if Path(path) == root:
            return Scan()
        if Path(path) == child:
            pytest.fail('A queued directory was replaced by a link before traversal')
        return original(path)
    monkeypatch.setattr(jobs.os, 'scandir', scan)
    with pytest.raises(ValueError):
        jobs.storage_bytes(root)


def test_storage_counts_ordinary_links_without_following(tmp_path):
    root, outside = tmp_path / 'root', tmp_path / 'outside'
    root.mkdir()
    outside.mkdir()
    (outside / 'private').write_bytes(b'x' * 10000)
    (root / 'nested').mkdir()
    (root / 'nested' / 'payload').write_bytes(b'abc')
    link = root / 'link'
    directory_link(link, outside)
    assert jobs.storage_bytes(root) == 3 + link.lstat().st_size


def test_storage_cancelled_during_empty_scan(tmp_path, monkeypatch):
    stopped = False
    original = jobs.os.scandir
    def scan(path):
        nonlocal stopped
        iterator = original(path)
        stopped = True
        return iterator
    monkeypatch.setattr(jobs.os, 'scandir', scan)
    with pytest.raises(jobs.RenderCancelled):
        jobs.storage_bytes(tmp_path, cancelled=lambda: stopped)


def test_storage_missing_root_remains_zero(tmp_path):
    assert jobs.storage_bytes(tmp_path / 'missing') == 0


def test_storage_real_tree_counts_each_hardlink(tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    path = root / 'a'
    path.write_bytes(b'abc')
    try:
        os.link(path, root / 'b')
    except OSError as exc:
        pytest.skip(f'Hardlinks are unavailable: {exc}')
    (root / 'quarantine').mkdir()
    (root / 'quarantine' / 'stage').write_bytes(b'defg')
    assert jobs.storage_bytes(root) == 10


def test_storage_tolerates_stage_disappearing_during_guard(tmp_path, monkeypatch):
    root = tmp_path / 'root'
    root.mkdir()
    child = root / 'stage'
    child.mkdir()
    (root / 'retained').write_bytes(b'abc')
    original = jobs.checked_directory
    def checked(path, *args, **kwargs):
        if Path(path) == child:
            child.rmdir()
        return original(path, *args, **kwargs)
    monkeypatch.setattr(jobs, 'checked_directory', checked)
    assert jobs.storage_bytes(root) == 3
