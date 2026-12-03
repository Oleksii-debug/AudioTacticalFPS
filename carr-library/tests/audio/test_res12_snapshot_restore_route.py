"""Exercise the normal restore entry point with genuine disk and ZIP operations."""
import hashlib
from types import SimpleNamespace
import zipfile

import pytest
from carr_library.audio import backup
from carr_library.audio.jobs import RenderCancelled
from tests.audio.test_res12_snapshot_admission import make_archive


def fixture_path(tmp_path, **kwargs):
    source = tmp_path / 'Знімок.zip'
    with make_archive(**kwargs) as archive:
        source.write_bytes(archive.fp.getvalue())
    return source, tmp_path / 'Відновлення', hashlib.sha256(source.read_bytes()).hexdigest()


def assert_unchanged(source, target, digest):
    assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
    assert not target.exists()
    assert set(source.parent.iterdir()) == {source}


def test_cancel_after_manifest_read(tmp_path, monkeypatch):
    source, target, digest = fixture_path(tmp_path)
    read = zipfile.ZipExtFile.read
    stop = False
    def cancel_after_read(self, size=-1):
        nonlocal stop
        result = read(self, size)
        if self.name == 'manifest.json' and result:
            stop = True
        return result
    monkeypatch.setattr(zipfile.ZipExtFile, 'read', cancel_after_read)
    def unexpected(_):
        pytest.fail('Manifest record processed after cancellation')
    monkeypatch.setattr(backup, '_member', unexpected)
    with pytest.raises(RenderCancelled):
        backup.restore_project(source, target, cancelled=lambda: stop)
    assert stop
    assert_unchanged(source, target, digest)


@pytest.mark.parametrize('kwargs', [dict(alias='studio/project.json'), dict(changes=dict(project_id='x'))])
def test_refuses_before_extracting_any_member(tmp_path, kwargs):
    source, target, digest = fixture_path(tmp_path, **kwargs)
    def unexpected(_):
        pytest.fail('Payload extracted despite invalid archive admission')
    with pytest.raises(ValueError):
        backup.restore_project(source, target, on_status=unexpected)
    assert_unchanged(source, target, digest)


def test_low_disk_preserves_source(tmp_path, monkeypatch):
    source, target, digest = fixture_path(tmp_path)
    monkeypatch.setattr(backup.shutil, 'disk_usage', lambda _: SimpleNamespace(free=0))
    with pytest.raises(OSError, match='free space'):
        backup.restore_project(source, target)
    assert_unchanged(source, target, digest)


def test_existing_target_preserved(tmp_path):
    source, target, digest = fixture_path(tmp_path)
    target.mkdir()
    sentinel = target / 'existing.txt'
    sentinel.write_bytes(b'keep')
    with pytest.raises(FileExistsError):
        backup.restore_project(source, target)
    assert sentinel.read_bytes() == b'keep'
    assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
    assert set(target.iterdir()) == {sentinel}
    assert set(source.parent.iterdir()) == {source, target}
