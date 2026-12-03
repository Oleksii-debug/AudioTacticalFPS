"""Retain the primary failure when the manifest's own ZIP writer also fails to close."""
import errno
import hashlib
import json
from pathlib import Path
import zipfile

import pytest
from carr_library.audio import backup


@pytest.mark.parametrize('failed_write', [True, False], ids=['dual-fault', 'close-only'])
def test_manifest_close_failure(tmp_path, monkeypatch, failed_write):
    project = tmp_path / 'project.json'
    project.write_text(json.dumps({'project_id': 'a' * 32, 'source_reference': None}), encoding='utf-8')
    asset = tmp_path / 'voice.wav'
    asset.write_bytes(b'PCM test payload' * 32)
    target = tmp_path / 'snapshot.zip'
    monkeypatch.setattr(backup, '_studio', lambda data: data)
    monkeypatch.setattr(backup, '_inventory', lambda *a, **kw: {
        'audio/assets/voice.wav': asset, 'studio/project.json': project})
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    primary = OSError(errno.ENOSPC, 'manifest write failure')
    secondary = OSError(errno.EIO, 'manifest close failure')
    member_close, member_write = zipfile._ZipWriteFile.close, zipfile._ZipWriteFile.write
    closed = []

    def close_member(member):
        active = not member.closed and member._zinfo.filename == 'manifest.json'
        member_close(member)
        if active:
            closed.append('manifest')
            raise secondary

    def write_member(member, data):
        if failed_write and member._zinfo.filename == 'manifest.json':
            raise primary
        return member_write(member, data)

    with monkeypatch.context() as patch:
        patch.setattr(zipfile._ZipWriteFile, 'close', close_member)
        patch.setattr(zipfile._ZipWriteFile, 'write', write_member)
        with pytest.raises(OSError) as exc:
            backup.backup_project(project, target)
    assert exc.value is (primary if failed_write else secondary)
    assert closed == ['manifest']
    if failed_write:
        assert any('Snapshot manifest close also failed' in note for note in primary.__notes__)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before
    backup.backup_project(project, target)
    with zipfile.ZipFile(target) as archive:
        assert archive.testzip() is None
        manifest = json.loads(archive.read('manifest.json'))
        for entry in manifest['files']:
            payload = archive.read(entry['path'])
            assert entry['sha256'] == hashlib.sha256(payload).hexdigest()
            assert entry['size'] == len(payload)
        assert archive.read('studio/project.json') == before[project.name]
        assert archive.read('audio/assets/voice.wav') == before[asset.name]
