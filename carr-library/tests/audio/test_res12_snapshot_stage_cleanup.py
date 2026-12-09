"""An audio snapshot reports the initiating failure if unlink also fails."""
import errno
import hashlib
import json
from pathlib import Path
import zipfile

import pytest
from carr_library.audio import backup, jobs


@pytest.mark.parametrize('kind', ['disk-full', 'cancelled', 'interrupt'])
def test_snapshot_unlink_failure_preserves_operation_error(tmp_path, monkeypatch, kind):
    project = tmp_path / 'project.json'
    project.write_text(json.dumps({'project_id': 'a' * 32, 'source_reference': None}), encoding='utf-8')
    asset = tmp_path / 'voice.wav'
    asset.write_bytes(b'PCM test payload' * 32)
    target = tmp_path / 'snapshot.zip'
    monkeypatch.setattr(backup, '_studio', lambda data: data)
    monkeypatch.setattr(backup, '_inventory', lambda *a, **kw: {
        'audio/assets/voice.wav': asset, 'studio/project.json': project})
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    primary = (OSError(errno.ENOSPC, 'controlled write failure') if kind == 'disk-full' else
               jobs.RenderCancelled('controlled cancellation') if kind == 'cancelled' else
               KeyboardInterrupt('controlled interrupt'))
    stages = []
    real_unlink = Path.unlink

    def fail_publish(*args, **kwargs):
        raise primary

    def fail_unlink(path, *args, **kwargs):
        if path.name.startswith('.audio-snapshot-'):
            stages.append(path)
            raise PermissionError(errno.EACCES, 'controlled snapshot unlink failure')
        return real_unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(backup, 'publish_noreplace', fail_publish)
        patch.setattr(Path, 'unlink', fail_unlink)
        with pytest.raises(type(primary)) as raised:
            backup.backup_project(project, target)
    assert raised.value is primary
    assert any('Staging cleanup also failed' in note for note in primary.__notes__)
    assert len(stages) == 1 and stages[0].is_file()
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir() if p != stages[0]} == before
    stages[0].unlink()
    result = backup.backup_project(project, target)
    assert result['files'] == 2
    with zipfile.ZipFile(target) as archive:
        assert archive.testzip() is None
        manifest = json.loads(archive.read('manifest.json'))
        for entry in manifest['files']:
            assert hashlib.sha256(archive.read(entry['path'])).hexdigest() == entry['sha256']
    assert project.read_bytes() == before[project.name]
    assert asset.read_bytes() == before[asset.name]
    assert not list(tmp_path.glob('.audio-snapshot-*'))
