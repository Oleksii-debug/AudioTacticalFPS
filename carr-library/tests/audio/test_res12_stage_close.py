"""Preserve operation errors when an owned staging resource also fails to close."""
import errno
import json
import os
import tempfile
import zipfile
from pathlib import Path

import pytest
from carr_library.audio import jobs


@pytest.mark.parametrize('writer', ['json', 'copy', 'resource-new', 'resource-replace', 'snapshot'])
@pytest.mark.parametrize('failed_write', [True, False], ids=['dual-fault', 'close-only'])
def test_owned_close_failure_preserves_primary(tmp_path, monkeypatch, writer, failed_write):
    source = tmp_path / 'оригінал.bin'
    source.write_bytes(b'original payload')
    destination = tmp_path / 'result.json'
    if writer in ('json', 'resource-replace'):
        destination.write_bytes(b'{"previous":true}')
    primary = OSError(errno.ENOSPC, 'controlled write failure')
    stream_error = OSError(errno.EIO, 'controlled stream close failure')
    fd_error = OSError(errno.EBADF, 'controlled descriptor close failure')
    if writer == 'json':
        call = lambda: jobs.atomic_json(destination, {'next': True})
    elif writer == 'copy':
        call = lambda: jobs.publish_new(source, destination)
    elif writer.startswith('resource-'):
        from carr_library.operations import _state
        call = lambda: _state.atomic_json(destination, {'next': True}, replace=writer == 'resource-replace')
    else:
        from carr_library.audio import backup
        project = tmp_path / 'project.json'
        project.write_text(json.dumps({'project_id': 'a' * 32, 'source_reference': None}), encoding='utf-8')
        monkeypatch.setattr(backup, '_studio', lambda data: data)
        monkeypatch.setattr(backup, '_inventory', lambda *a, **kw: {
            'audio/assets/voice.wav': source, 'studio/project.json': project})
        destination = tmp_path / 'snapshot.zip'
        def status(message):
            if failed_write:
                raise primary
        call = lambda: backup.backup_project(project, destination, on_status=status)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    created = []
    closed = []
    real_mkstemp, real_fdopen = tempfile.mkstemp, os.fdopen
    real_close, real_fsync = os.close, os.fsync

    def stage(*args, **kwargs):
        fd, path = real_mkstemp(*args, **kwargs)
        created.append((fd, Path(path)))
        return fd, path

    class FaultyStream:
        def __init__(self, stream):
            self.stream = stream
        def __getattr__(self, name):
            return getattr(self.stream, name)
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            self.close()
        def close(self):
            closed.append('stream')
            self.stream.close()
            raise stream_error

    def fdopen(fd, *args, **kwargs):
        stream = real_fdopen(fd, *args, **kwargs)
        return FaultyStream(stream) if created and fd == created[0][0] else stream

    def close(fd):
        real_close(fd)
        if created and fd == created[0][0]:
            closed.append('descriptor')
            raise fd_error

    def sync(fd):
        if failed_write and created and fd == created[0][0]:
            raise primary
        return real_fsync(fd)

    with monkeypatch.context() as patch:
        patch.setattr(tempfile, 'mkstemp', stage)
        patch.setattr(os, 'fdopen', fdopen)
        patch.setattr(os, 'close', close)
        if writer != 'snapshot':
            patch.setattr(os, 'fsync', sync)
        with pytest.raises(OSError) as exc:
            call()
    expected = primary if failed_write else stream_error
    assert exc.value is expected
    assert closed == ['stream', 'descriptor']
    notes = getattr(expected, '__notes__', [])
    assert any('Staging descriptor close also failed' in note for note in notes)
    if failed_write:
        assert any('Staging stream close also failed' in note for note in notes)
    assert len(created) == 1
    fd, path = created[0]
    with pytest.raises(OSError) as closed_fd:
        os.fstat(fd)
    assert closed_fd.value.errno == errno.EBADF
    assert not path.exists()
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before
    if writer == 'snapshot' and failed_write:
        backup.backup_project(project, destination)
    else:
        call()
    assert destination.is_file()
    assert source.read_bytes() == before[source.name]


@pytest.mark.parametrize('point', ['member', 'archive'])
@pytest.mark.parametrize('failed_write', [True, False], ids=['dual-fault', 'close-only'])
def test_snapshot_zip_close_failure(tmp_path, monkeypatch, point, failed_write):
    from carr_library.audio import backup
    project = tmp_path / 'project.json'
    project.write_text(json.dumps({'project_id': 'a' * 32, 'source_reference': None}), encoding='utf-8')
    asset = tmp_path / 'voice.wav'
    asset.write_bytes(b'PCM test payload' * 32)
    target = tmp_path / 'snapshot.zip'
    monkeypatch.setattr(backup, '_studio', lambda data: data)
    monkeypatch.setattr(backup, '_inventory', lambda *a, **kw: {
        'audio/assets/voice.wav': asset, 'studio/project.json': project})
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    primary = jobs.RenderCancelled('controlled cancellation during ZIP creation')
    secondary = OSError(errno.EIO, 'controlled ZIP close failure')
    member_close, member_write = zipfile._ZipWriteFile.close, zipfile._ZipWriteFile.write
    archive_close = zipfile.ZipFile.close
    closed = []

    def close_member(member):
        active = not member.closed and member._zinfo.filename == 'audio/assets/voice.wav'
        member_close(member)
        if active:
            closed.append('member')
            raise secondary

    def write_member(member, data):
        if failed_write and member._zinfo.filename == 'audio/assets/voice.wav':
            raise primary
        return member_write(member, data)

    def close_archive(archive):
        active = archive.fp is not None and archive.mode == 'w'
        archive_close(archive)
        if active:
            closed.append('archive')
            raise secondary

    def status(message):
        if point == 'archive' and failed_write:
            raise primary

    expected = primary if failed_write else secondary
    with monkeypatch.context() as patch:
        if point == 'member':
            patch.setattr(zipfile._ZipWriteFile, 'close', close_member)
            patch.setattr(zipfile._ZipWriteFile, 'write', write_member)
        else:
            patch.setattr(zipfile.ZipFile, 'close', close_archive)
        with pytest.raises(type(expected)) as exc:
            backup.backup_project(project, target, on_status=status)
    assert exc.value is expected
    assert closed == [point]
    if failed_write:
        assert any(f'Snapshot {point} close also failed' in note for note in primary.__notes__)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before
    backup.backup_project(project, target)
    with zipfile.ZipFile(target) as archive:
        assert archive.testzip() is None
        assert archive.read('audio/assets/voice.wav') == before[asset.name]
        assert archive.read('studio/project.json') == before[project.name]
