"""Snapshot ZIP stage ownership is retained across stream/ZIP construction failures."""
import errno
import hashlib
import json
import os
from pathlib import Path
import zipfile

import pytest
from carr_library.audio import backup


def setup_snapshot(tmp_path, monkeypatch):
    project = tmp_path / 'project.json'
    project.write_text(json.dumps({'project_id': 'a' * 32, 'source_reference': None}), encoding='utf-8')
    asset = tmp_path / 'voice.wav'
    asset.write_bytes(b'PCM test payload' * 32)
    monkeypatch.setattr(backup, '_studio', lambda data: data)
    monkeypatch.setattr(backup, '_inventory', lambda *a, **kw: {
        'audio/assets/voice.wav': asset, 'studio/project.json': project})
    return project, asset, tmp_path / 'snapshot.zip'


@pytest.mark.parametrize('point', ['fdopen', 'zip'], ids=['stream', 'archive'])
@pytest.mark.parametrize('fault', ['ENOMEM', 'ENOSPC', 'MemoryError', 'KeyboardInterrupt'])
def test_failed_snapshot_stage_releases_descriptor(tmp_path, monkeypatch, point, fault):
    project, asset, target = setup_snapshot(tmp_path, monkeypatch)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    created = []
    mkstemp, fdopen, zip_class = backup.tempfile.mkstemp, backup.os.fdopen, backup.zipfile.ZipFile
    error = (OSError(getattr(errno, fault), 'controlled ZIP stage failure')
             if fault in ('ENOMEM', 'ENOSPC') else
             MemoryError('controlled ZIP stage failure') if fault == 'MemoryError' else
             KeyboardInterrupt('controlled ZIP stage failure'))

    def stage(*args, **kwargs):
        fd, path = mkstemp(*args, **kwargs)
        created.append((fd, Path(path)))
        return fd, path

    def fail_stream(fd, *args, **kwargs):
        if created and fd == created[0][0]:
            raise error
        return fdopen(fd, *args, **kwargs)

    def fail_archive(*args, **kwargs):
        raise error

    with monkeypatch.context() as patch:
        patch.setattr(backup.tempfile, 'mkstemp', stage)
        if point == 'fdopen':
            patch.setattr(backup.os, 'fdopen', fail_stream)
        else:
            patch.setattr(backup.zipfile, 'ZipFile', fail_archive)
        with pytest.raises(type(error)) as exc:
            backup.backup_project(project, target)
        assert exc.value is error
    assert len(created) == 1
    fd, path = created[0]
    try:
        with pytest.raises(OSError) as exc:
            os.fstat(fd)
        assert exc.value.errno == errno.EBADF
        assert not path.exists()
        assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before
    finally:
        # Clean leaked handles in the intentionally failing negative control.
        try:
            os.close(fd)
        except OSError:
            pass
        path.unlink(missing_ok=True)
    result = backup.backup_project(project, target)
    assert result['files'] == 2
    with zip_class(target) as archive:
        assert archive.testzip() is None
        assert archive.read('studio/project.json') == before[project.name]
        assert archive.read('audio/assets/voice.wav') == before[asset.name]
        manifest = json.loads(archive.read('manifest.json'))
        for entry in manifest['files']:
            assert hashlib.sha256(archive.read(entry['path'])).hexdigest() == entry['sha256']
    assert project.read_bytes() == before[project.name]
    assert asset.read_bytes() == before[asset.name]
    assert not list(tmp_path.glob('.audio-snapshot-*'))
