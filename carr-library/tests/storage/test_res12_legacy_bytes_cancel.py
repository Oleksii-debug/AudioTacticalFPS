"""Real byte retention with cancellation and no-replace retry boundaries."""
from hashlib import sha256
import os
from pathlib import Path
from threading import Event

import pytest
from carr_library import backup_legacy_state as legacy
from carr_library import backup_files as files
from carr_library.audio import jobs


def _fixture(tmp_path, payload):
    source = tmp_path / 'source'
    source.mkdir()
    entries = []
    for name, value in payload.items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)
        entries.append(dict(filename=name, size_bytes=len(value), sha256=sha256(value).hexdigest()))
    return source, entries


def test_legacy_precancel_before_stage(tmp_path):
    source, entries = _fixture(tmp_path, {})
    target = tmp_path / 'target'
    with pytest.raises(InterruptedError):
        legacy.verify_state(source, target, entries, cancelled=lambda: True)
    assert not target.exists()


def test_legacy_cancel_during_manifest_validation(tmp_path, monkeypatch):
    source, entries = _fixture(tmp_path, {name: b'' for name in 'abcde'})
    stop = Event()
    calls = []
    real = legacy.relative_name
    def wrapped(name):
        calls.append(name)
        stop.set()
        return real(name)
    monkeypatch.setattr(legacy, 'relative_name', wrapped)
    with pytest.raises(InterruptedError):
        legacy.verify_state(source, tmp_path / 'target', entries, cancelled=stop.is_set)
    assert calls == ['a']
    assert not (tmp_path / 'target').exists()


def test_legacy_cancel_during_inventory(tmp_path, monkeypatch):
    source, entries = _fixture(tmp_path, {name: b'' for name in 'abcde'})
    stop = Event()
    calls = []
    scandir = os.scandir
    class Scan:
        def __enter__(self):
            self.entries = scandir(source)
            return self
        def __exit__(self, *exc):
            self.entries.close()
        def __iter__(self):
            for entry in self.entries:
                calls.append(entry.name)
                stop.set()
                yield entry
    monkeypatch.setattr(legacy.os, 'scandir', lambda path: Scan() if path == source else scandir(path))
    with pytest.raises(InterruptedError):
        legacy.verify_state(source, tmp_path / 'target', entries, cancelled=stop.is_set)
    assert len(calls) == 1
    assert not (tmp_path / 'target').exists()


def test_legacy_nested_target_rejected_before_creation(tmp_path):
    source, entries = _fixture(tmp_path, {'a': b'a'})
    with pytest.raises(ValueError):
        legacy.verify_state(source, source / 'target', entries)
    assert not (source / 'target').exists()


def test_legacy_cancel_at_final_flush(tmp_path, monkeypatch):
    source, entries = _fixture(tmp_path, {'a': b'bytes'})
    target = tmp_path / 'target'
    stop = Event()
    sync = legacy.sync_directory
    def wrapped(path):
        sync(path)
        if path == target:
            stop.set()
    monkeypatch.setattr(legacy, 'sync_directory', wrapped)
    with pytest.raises(InterruptedError):
        legacy.verify_state(source, target, entries, cancelled=stop.is_set)
    assert (source / 'a').read_bytes() == b'bytes'
    assert (target / 'a').read_bytes() == b'bytes'  # private stage, not accepted restore


def test_legacy_cancel_after_readonly_second_pass(tmp_path, monkeypatch):
    source, entries = _fixture(tmp_path, {'empty': b''})
    stop = Event()
    original = legacy.stream_change_time
    calls = []
    def wrapped(stream):
        result = original(stream)
        calls.append(result)
        if len(calls) == 4:
            stop.set()
        return result
    monkeypatch.setattr(legacy, 'stream_change_time', wrapped)
    with pytest.raises(InterruptedError):
        legacy.verify_state(source, None, entries, cancelled=stop.is_set)
    assert len(calls) == 4


def test_legacy_real_opaque_hash_retention(tmp_path):
    payload = {'дозволи.json': b'{"approved":true}', 'черга/профіль.json': b'{"provider":"fixture"}',
               'empty': b'', 'binary': bytes(range(256)) * 8193}
    source, entries = _fixture(tmp_path, payload)
    target = tmp_path / 'target'
    encode = lambda name: sha256(name.encode()).hexdigest()
    legacy.verify_state(source, target, entries, destination_name=encode)
    assert sorted(p.name for p in target.iterdir()) == sorted(map(encode, payload))
    for name, value in payload.items():
        assert (source / name).read_bytes() == (target / encode(name)).read_bytes() == value
        assert (source / name).stat().st_ino != (target / encode(name)).stat().st_ino
        assert (target / encode(name)).stat().st_nlink == 1


def test_legacy_source_changed_between_copy_and_rehash(tmp_path, monkeypatch):
    source, entries = _fixture(tmp_path, {'a': b'first'})
    target = tmp_path / 'target'
    inventory = legacy._inventory
    calls = []
    def wrapped(*args, **kwargs):
        result = inventory(*args, **kwargs)
        calls.append(1)
        if len(calls) == 2:
            path = source / 'a'
            prior = path.stat()
            path.write_bytes(b'other')
            os.utime(path, ns=(prior.st_atime_ns, prior.st_mtime_ns))
        return result
    monkeypatch.setattr(legacy, '_inventory', wrapped)
    with pytest.raises(ValueError, match='changed|checksum'):
        legacy.verify_state(source, target, entries)
    assert (target / 'a').read_bytes() == b'first'


def test_legacy_real_post_move_flush_failure_and_retry(tmp_path, monkeypatch):
    source, entries = _fixture(tmp_path, {'a': b'first', 'b': b'second'})
    stage, target = tmp_path / 'stage', tmp_path / 'target'
    legacy.verify_state(source, stage, entries)
    sync = jobs._sync_directory
    def fail_after_move(path):
        if path == target and (target / 'a').exists():
            raise OSError('injected failure after native rename')
        sync(path)
    with monkeypatch.context() as patch:
        patch.setattr(jobs, '_sync_directory', fail_after_move)
        with pytest.raises(OSError, match='after native rename'):
            files.publish_tree(stage, target)
    assert (target / 'a').read_bytes() == b'first'
    assert not (target / 'b').exists()
    assert not (stage / 'a').exists()
    assert (stage / 'b').read_bytes() == b'second'
    with pytest.raises(FileExistsError):
        files.publish_tree(stage, target)
    # Fresh private stage and fresh destination, never overwrite the incomplete root.
    new_stage, fresh = tmp_path / 'stage2', tmp_path / 'target2'
    legacy.verify_state(source, new_stage, entries)
    files.publish_tree(new_stage, fresh)
    for item in entries:
        assert sha256((fresh / item['filename']).read_bytes()).hexdigest() == item['sha256']
    assert (target / 'a').read_bytes() == b'first'
    assert not (target / 'b').exists()
