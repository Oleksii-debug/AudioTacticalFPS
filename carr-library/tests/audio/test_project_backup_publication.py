"""Regression coverage of cancellation, archive freshness and inclusion flags."""
import json
import os
import shutil
import zipfile
from pathlib import Path

import pytest

from carr_library.audio import backup, jobs
from carr_library.ui.audio_studio import StudioController


@pytest.fixture
def source_project(tmp_path):
    root = tmp_path / 'audio'
    root.mkdir()
    controller = StudioController(private_root=tmp_path / 'private')
    controller.new('Оригінал.\r\nSecond line.', title='Publication fixture')
    controller.configure(output_dir=root)
    file = tmp_path / 'studio.json'
    controller.save(file)
    return file, root


@pytest.mark.parametrize('operation', ['backup', 'restore'])
def test_stop_during_final_publication_flush(source_project, tmp_path, monkeypatch, operation):
    file, root = source_project
    snapshot = tmp_path / 'snapshot.zip'
    if operation == 'restore':
        backup.backup_project(file, snapshot, project_dir=root)
    target = snapshot if operation == 'backup' else tmp_path / 'restored'
    original = file.read_bytes()
    stopped = False
    publishing = False
    real_publish = backup.publish_noreplace
    real_sync = jobs._sync_directory
    real_fsync = os.fsync

    def publish(*args, **kwargs):
        nonlocal publishing
        publishing = True
        try:
            return real_publish(*args, **kwargs)
        finally:
            publishing = False

    def sync_directory(path):
        nonlocal stopped
        real_sync(path)
        if publishing and operation == 'restore':
            stopped = True

    def sync_file(fd):
        nonlocal stopped
        real_fsync(fd)
        if publishing and operation == 'backup':
            stopped = True

    monkeypatch.setattr(backup, 'publish_noreplace', publish)
    monkeypatch.setattr(jobs, '_sync_directory', sync_directory)
    monkeypatch.setattr(os, 'fsync', sync_file)
    with pytest.raises(jobs.RenderCancelled):
        if operation == 'backup':
            backup.backup_project(file, target, project_dir=root, cancelled=lambda: stopped,
                                  content_cancelled=lambda: stopped)
        else:
            backup.restore_project(snapshot, target, cancelled=lambda: stopped)
    assert stopped and not target.exists()
    assert file.read_bytes() == original
    assert not list(tmp_path.glob('.audio-snapshot-*'))
    assert not list(tmp_path.glob('.audio-restore-*'))


@pytest.mark.parametrize('mutation', ['replace', 'same_size_write'])
def test_snapshot_change_during_restore(source_project, tmp_path, mutation):
    file, root = source_project
    snapshot = tmp_path / 'snapshot.zip'
    backup.backup_project(file, snapshot, project_dir=root)
    before = snapshot.read_bytes()
    replacement = tmp_path / 'replacement.zip'
    replacement.write_bytes(before)
    stamp = snapshot.stat()
    os.utime(replacement, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    target = tmp_path / 'restored'
    attempted = False
    denied = False

    def change(_):
        nonlocal attempted, denied
        if attempted:
            return
        attempted = True
        try:
            if mutation == 'replace':
                os.replace(replacement, snapshot)
            else:
                # Modify a byte after the last member has already been read.
                # Restore the mtime to exercise stronger identity checks.
                with snapshot.open('r+b') as stream:
                    stream.seek(-1, os.SEEK_END)
                    stream.write(bytes([before[-1] ^ 1]))
                    stream.flush()
                    os.fsync(stream.fileno())
                os.utime(snapshot, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        except PermissionError:
            denied = True  # The native Windows read handle may prevent mutation.

    try:
        backup.restore_project(snapshot, target, on_status=change)
    except RuntimeError as exc:
        assert 'changed' in str(exc)
        assert attempted and not target.exists()
    else:
        assert attempted and denied, 'Accepted an archive changed during restore'
        assert target.is_dir() and snapshot.read_bytes() == before
    assert not list(tmp_path.glob('.audio-restore-*'))


@pytest.mark.parametrize('folder,flag', [('cache', 'include_cache'), ('renders', 'include_audio')])
def test_manifest_cannot_exclude_present_audio(source_project, tmp_path, folder, flag):
    file, root = source_project
    entry = (root / 'cache' / ('a' * 64 + '.wav') if folder == 'cache'
             else root / 'renders' / ('a' * 64) / 'master.wav')
    entry.parent.mkdir(parents=True)
    entry.write_bytes(b'synthetic retained audio')
    snapshot = tmp_path / 'snapshot.zip'
    backup.backup_project(file, snapshot, project_dir=root)
    forged = tmp_path / 'forged.zip'
    with zipfile.ZipFile(snapshot) as incoming, zipfile.ZipFile(forged, 'w') as outgoing:
        for info in incoming.infolist():
            raw = incoming.read(info)
            if info.filename == 'manifest.json':
                value = json.loads(raw)
                value[flag] = False
                raw = json.dumps(value).encode()
            outgoing.writestr(info.filename, raw)
    target = tmp_path / 'restored'
    with pytest.raises(ValueError, match='inclusion flags'):
        backup.restore_project(forged, target)
    assert not target.exists()
    assert not list(tmp_path.glob('.audio-restore-*'))
    # A genuinely omitted folder remains portable.
    omitted = tmp_path / 'omitted.zip'
    backup.backup_project(file, omitted, project_dir=root, **{flag: False})
    result = backup.restore_project(omitted, tmp_path / 'valid')
    assert not (Path(result['project_dir']) / entry.relative_to(root)).exists()


@pytest.mark.parametrize('operation', ['backup', 'restore'])
def test_destination_conflict_preserves_foreign_content(source_project, tmp_path, monkeypatch, operation):
    file, root = source_project
    snapshot = tmp_path / 'snapshot.zip'
    if operation == 'restore':
        backup.backup_project(file, snapshot, project_dir=root)
    target = snapshot if operation == 'backup' else tmp_path / 'restored'
    real_publish = backup.publish_noreplace

    def publish(stage, destination, **kwargs):
        if operation == 'backup':
            destination.write_bytes(b'foreign file')
        else:
            destination.mkdir()
            (destination / 'foreign.txt').write_bytes(b'foreign file')
        return real_publish(stage, destination, **kwargs)

    monkeypatch.setattr(backup, 'publish_noreplace', publish)
    with pytest.raises(OSError):
        if operation == 'backup':
            backup.backup_project(file, target, project_dir=root)
        else:
            backup.restore_project(snapshot, target)
    assert (target if operation == 'backup' else target / 'foreign.txt').read_bytes() == b'foreign file'
    assert not list(tmp_path.glob('.audio-snapshot-*'))
    assert not list(tmp_path.glob('.audio-restore-*'))


@pytest.mark.parametrize('operation', ['backup', 'restore'])
def test_insufficient_disk_before_publication(source_project, tmp_path, monkeypatch, operation):
    file, root = source_project
    snapshot = tmp_path / 'snapshot.zip'
    if operation == 'restore':
        backup.backup_project(file, snapshot, project_dir=root)
    target = snapshot if operation == 'backup' else tmp_path / 'restored'
    monkeypatch.setattr(shutil, 'disk_usage', lambda _: type('Usage', (), {'free': 0})())
    with pytest.raises(OSError, match='free space'):
        if operation == 'backup':
            backup.backup_project(file, target, project_dir=root)
        else:
            backup.restore_project(snapshot, target)
    assert not target.exists()
    assert not list(tmp_path.glob('.audio-snapshot-*'))
    assert not list(tmp_path.glob('.audio-restore-*'))
