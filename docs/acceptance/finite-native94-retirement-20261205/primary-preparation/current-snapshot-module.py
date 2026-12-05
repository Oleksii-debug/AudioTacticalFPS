"""Reject copied audio whose native change stamp drifts before ZIP completion."""
import hashlib
import json
import os
import zipfile

import pytest
from carr_library.audio import backup, jobs
from carr_library import native_file_metadata


MEMBERS = [
    'audio/assets/voice.wav',
    'audio/cache/' + 'a' * 64 + '.wav',
    'audio/renders/' + 'b' * 64 + '/master.wav',
]


def setup_snapshot(tmp_path, monkeypatch, member):
    project = tmp_path / 'project.json'
    project.write_text(json.dumps({'project_id': 'a' * 32, 'source_reference': None}), encoding='utf-8')
    asset = tmp_path / 'input.wav'
    asset.write_bytes(b'PCM test payload' * 32)
    # Use a portable exact-second mtime; the real Windows case must actually
    # preserve the ordinary identity, not merely cause an ordinary stat failure.
    timestamp = 1_700_000_000_000_000_000
    os.utime(asset, ns=(timestamp, timestamp))
    monkeypatch.setattr(backup, '_studio', lambda data: data)
    monkeypatch.setattr(backup, '_inventory', lambda *a, **kw: {
        member: asset, 'studio/project.json': project})
    return project, asset, tmp_path / 'snapshot.zip'


def assert_archive(target, member, expected):
    with zipfile.ZipFile(target) as archive:
        assert archive.testzip() is None
        assert archive.read(member) == expected
        manifest = json.loads(archive.read('manifest.json'))
        entry = next(row for row in manifest['files'] if row['path'] == member)
        assert entry['sha256'] == hashlib.sha256(expected).hexdigest()
        assert entry['size'] == len(expected)


@pytest.mark.parametrize('member', MEMBERS)
@pytest.mark.parametrize('after', [1, 2])
@pytest.mark.parametrize('damage', [False, True])
def test_snapshot_native_stamp_after_copy(tmp_path, monkeypatch, member, after, damage):
    project, asset, target = setup_snapshot(tmp_path, monkeypatch, member)
    # Model Windows creation-time stat separately from the native change stamp.
    # Real byte writes, ZIP streaming, and ZIP readback are still exercised.
    def ordinary(info):
        return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, 0)
    monkeypatch.setattr(jobs, 'file_identity', ordinary)
    monkeypatch.setattr(backup, 'file_identity', ordinary)
    inode = ordinary(asset.stat())[:2]
    stamp = [1]
    def native(stream):
        return stamp[0] if ordinary(os.fstat(stream.fileno()))[:2] == inode else 1
    monkeypatch.setattr(backup, 'stream_change_time', native)
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', native)
    expected = asset.read_bytes()
    original_identity = ordinary(asset.stat())
    status_count = 0
    def progress(message):
        nonlocal status_count
        status_count += 1
        if damage and status_count == after:
            info = asset.stat()
            asset.write_bytes(expected[::-1])
            os.utime(asset, ns=(info.st_atime_ns, info.st_mtime_ns))
            stamp[0] += 1
            assert ordinary(asset.stat()) == original_identity
    if damage:
        with pytest.raises(ValueError, match='changed after it was read'):
            backup.backup_project(project, target, on_status=progress)
        assert asset.read_bytes() == expected[::-1]
        assert not target.exists()
        assert not list(tmp_path.glob('.audio-snapshot-*'))
        backup.backup_project(project, target)
        assert_archive(target, member, expected[::-1])
    else:
        backup.backup_project(project, target, on_status=progress)
        assert_archive(target, member, expected)
    assert status_count >= after


@pytest.mark.skipif(os.name != 'nt', reason='requires actual Windows FILE_BASIC_INFO change time')
@pytest.mark.parametrize('member', MEMBERS)
def test_snapshot_native_windows_timestamp_preserved_edit(tmp_path, monkeypatch, member):
    project, asset, target = setup_snapshot(tmp_path, monkeypatch, member)
    expected = asset.read_bytes()
    original_identity = jobs.file_identity(asset.stat())
    with asset.open('rb') as stream:
        original_stamp = native_file_metadata.stream_change_time(stream)
    mutated = False
    def progress(message):
        nonlocal mutated
        if mutated:
            return
        mutated = True
        info = asset.stat()
        asset.write_bytes(expected[::-1])
        os.utime(asset, ns=(info.st_atime_ns, info.st_mtime_ns))
        assert jobs.file_identity(asset.stat()) == original_identity
        with asset.open('rb') as stream:
            changed_stamp = native_file_metadata.stream_change_time(stream)
            changed = stream.read()
        # Actual bytes establish the mutation even when native stamps coincide;
        # the required backup rejection below must still be exercised.
        assert changed == expected[::-1]
        assert hashlib.sha256(changed).digest() != hashlib.sha256(expected).digest()
        print(json.dumps({'member': member, 'native_stamp_before': original_stamp,
                          'native_stamp_after': changed_stamp,
                          'sha256_before': hashlib.sha256(expected).hexdigest(),
                          'sha256_after': hashlib.sha256(changed).hexdigest()}), flush=True)
    with pytest.raises(ValueError, match='changed after it was read'):
        backup.backup_project(project, target, on_status=progress)
    assert mutated and asset.read_bytes() == expected[::-1]
    assert not target.exists()
    assert not list(tmp_path.glob('.audio-snapshot-*'))
    backup.backup_project(project, target)
    assert_archive(target, member, expected[::-1])


@pytest.mark.parametrize('member', MEMBERS)
@pytest.mark.parametrize('native_enabled', [False, True])
def test_snapshot_native_recheck_does_not_read_audio_twice(tmp_path, monkeypatch, member, native_enabled):
    # Keep the existing case IDs while checking the required bounded second
    # pass: one streamed copy and one final content settlement, with no extras.
    from contextlib import contextmanager
    project, asset, target = setup_snapshot(tmp_path, monkeypatch, member)
    expected = asset.read_bytes()
    stamp = lambda stream: 7 if native_enabled else None
    monkeypatch.setattr(backup, 'stream_change_time', stamp)
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', stamp)
    real_reader = backup.verified_reader
    opens, reads = [], []
    class Observed:
        def __init__(self, stream):
            self.stream = stream
        def __getattr__(self, name):
            return getattr(self.stream, name)
        def read(self, size):
            raw = self.stream.read(size)
            reads.append(len(raw))
            return raw
    @contextmanager
    def observe(path, **kwargs):
        with real_reader(path, **kwargs) as stream:
            if path == asset:
                opens.append(path)
                yield Observed(stream)
            else:
                yield stream
    monkeypatch.setattr(backup, 'verified_reader', observe)
    monkeypatch.setattr(jobs, 'verified_reader', observe)
    backup.backup_project(project, target)
    assert len(opens) == (3 if native_enabled else 2)
    assert sum(reads) == 2 * len(expected)
    assert_archive(target, member, expected)


@pytest.mark.parametrize('member', MEMBERS[:2])
def test_snapshot_stable_stamp_after_copy(tmp_path, monkeypatch, member):
    # Reproduce the original asset/cache failures using real byte writes and
    # the same portable Windows identity model as the existing tests above.
    def ordinary(info):
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, 0
    monkeypatch.setattr(jobs, 'file_identity', ordinary)
    monkeypatch.setattr(backup, 'file_identity', ordinary)
    stamp = lambda stream: 7
    monkeypatch.setattr(backup, 'stream_change_time', stamp)
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', stamp)
    # Preserve the exact callback, required rejection, cleanup, successful
    # retry and archive assertions shared with the actual Windows cases.
    test_snapshot_native_windows_timestamp_preserved_edit(tmp_path, monkeypatch, member)


def test_snapshot_stop_during_final_content_read_preserves_source(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from threading import Event
    member = MEMBERS[0]
    project, asset, target = setup_snapshot(tmp_path, monkeypatch, member)
    expected = asset.read_bytes()
    stop = Event()
    real_reader = jobs.verified_reader
    final_read_started = False
    reads = []

    def legacy_observer():
        assert not final_read_started, 'A mutation-capable observer ran after final verification began.'
        return False

    class Observed:
        def __init__(self, stream):
            self.stream = stream
        def __getattr__(self, name):
            return getattr(self.stream, name)
        def read(self, size):
            nonlocal final_read_started
            raw = self.stream.read(size)
            if raw:
                final_read_started = True
                reads.append(len(raw))
                stop.set()
            return raw

    @contextmanager
    def observe(path, **kwargs):
        with real_reader(path, **kwargs) as stream:
            yield Observed(stream) if path == asset else stream

    # The initial ZIP copy uses backup.verified_reader. This wraps only the
    # final sha256_file read, so Stop arrives during real content settlement.
    monkeypatch.setattr(jobs, 'verified_reader', observe)
    with pytest.raises(jobs.RenderCancelled):
        backup.backup_project(project, target, cancelled=legacy_observer,
                              content_cancelled=stop.is_set)
    assert final_read_started and reads == [len(expected)] and stop.is_set()
    assert asset.read_bytes() == expected
    assert not target.exists()
    assert not list(tmp_path.glob('.audio-snapshot-*'))
    monkeypatch.setattr(jobs, 'verified_reader', real_reader)
    stop.clear()
    backup.backup_project(project, target, content_cancelled=stop.is_set)
    assert_archive(target, member, expected)


@pytest.mark.parametrize('member', MEMBERS)
def test_snapshot_stop_at_native_recheck_preserves_source(tmp_path, monkeypatch, member):
    from contextlib import contextmanager
    project, asset, target = setup_snapshot(tmp_path, monkeypatch, member)
    expected = asset.read_bytes()
    stamp = lambda stream: 7
    monkeypatch.setattr(backup, 'stream_change_time', stamp)
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', stamp)
    real_reader = backup.verified_reader
    stopped = False
    opens = 0
    @contextmanager
    def observe(path, **kwargs):
        nonlocal stopped, opens
        with real_reader(path, **kwargs) as stream:
            if path == asset:
                opens += 1
                if opens == 2:
                    stopped = True
            yield stream
    monkeypatch.setattr(backup, 'verified_reader', observe)
    with pytest.raises(jobs.RenderCancelled):
        backup.backup_project(project, target, cancelled=lambda: stopped)
    assert stopped and opens == 2
    assert asset.read_bytes() == expected
    assert not target.exists()
    assert not list(tmp_path.glob('.audio-snapshot-*'))
    monkeypatch.setattr(backup, 'verified_reader', real_reader)
    backup.backup_project(project, target)
    assert_archive(target, member, expected)
