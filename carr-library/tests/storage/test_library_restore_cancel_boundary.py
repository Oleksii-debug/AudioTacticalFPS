"""Cancellation at legacy database copying and restored-root commit boundaries."""
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from carr_library import library_backup as backup


@pytest.mark.parametrize('version', range(1, 7))
@pytest.mark.parametrize('copy_files', [False, True])
def test_all_versions_forward_database_cancel(tmp_path, monkeypatch, version, copy_files):
    # Stop at the copy boundary, before any database is opened for validation.
    stop = lambda: True
    monkeypatch.setattr(backup, 'manifest_capacity', lambda _: {})
    monkeypatch.setattr(backup, '_plain', lambda *a, **k: None)
    monkeypatch.setattr(backup, '_manifest_sidecars', lambda _: [])
    monkeypatch.setattr(backup, '_sidecar_layout', lambda _: ('path', ''))
    def copy_database(source, target, manifest, *, cancelled=lambda: False):
        assert cancelled is stop
        assert cancelled()
        raise InterruptedError('database copy stopped')
    monkeypatch.setattr(backup, '_copy_database', copy_database)
    with pytest.raises(InterruptedError, match='database copy stopped'):
        backup._verify_contents(tmp_path, tmp_path, {'version': version},
                                copy_files=copy_files, cancelled=stop)


@pytest.mark.parametrize('when', ['before_publication', 'after_sidecars', 'after_final_sync',
                                  'after_stage_cleanup', 'after_commit', 'never'])
def test_restore_marker_is_commit_boundary(tmp_path, monkeypatch, when):
    # Isolate schema/graph validation. Real files, directory sync, marker and
    # staging cleanup exercise the restore coordinator's publication sequence.
    source = tmp_path / 'backup'
    source.mkdir()
    data = b'controlled synthetic database payload'
    (source / backup.DATABASE).write_bytes(data)
    digest = sha256(data).hexdigest()
    destination = tmp_path / 'restored'
    stopped = False
    def cancel():
        nonlocal stopped
        if when == 'after_commit' and destination.exists() and not (destination / backup.INCOMPLETE).exists():
            stopped = True
        return stopped
    monkeypatch.setattr(backup, 'local_path', lambda p, **k: Path(p))
    monkeypatch.setattr(backup, '_plain', lambda *a, **k: None)
    monkeypatch.setattr(backup, '_destination', lambda p, s: Path(p))
    monkeypatch.setattr(backup, '_read_manifest', lambda *a, **k: {})
    def verify_contents(source, stage, manifest, **kwargs):
        nonlocal stopped
        (stage / backup.DATABASE).write_bytes((source / backup.DATABASE).read_bytes())
        if when == 'before_publication':
            stopped = True
        return [], [], []
    monkeypatch.setattr(backup, '_verify_contents', verify_contents)
    def publish(source, target, *, cancelled):
        if cancelled():
            raise InterruptedError('publication cancelled')
        # Exclusive destination; no overwrite. A real payload is persisted.
        with target.open('xb') as stream:
            stream.write(source.read_bytes())
            stream.flush()
            os.fsync(stream.fileno())
    monkeypatch.setattr(backup.file_jobs, 'publish_noreplace', publish)
    def sidecars(*a, **k):
        nonlocal stopped
        if when == 'after_sidecars':
            stopped = True
    monkeypatch.setattr(backup, '_publish_sidecars', sidecars)
    sync = backup._sync_directory
    dest_syncs = 0
    def sync_directory(path):
        nonlocal stopped, dest_syncs
        sync(path)
        if path == destination:
            dest_syncs += 1
            if when == 'after_final_sync' and dest_syncs == 2:
                stopped = True
            if when == 'after_commit' and not (destination / backup.INCOMPLETE).exists():
                stopped = True
    monkeypatch.setattr(backup, '_sync_directory', sync_directory)
    class Stage(TemporaryDirectory):
        def __exit__(self, *exc):
            nonlocal stopped
            result = super().__exit__(*exc)
            if when == 'after_stage_cleanup':
                stopped = True
            return result
    monkeypatch.setattr(backup, 'TemporaryDirectory', Stage)
    if when in ('never', 'after_commit'):
        assert backup.restore_backup(source, destination, digest, cancelled=cancel) == destination
        assert not (destination / backup.INCOMPLETE).exists()
    else:
        with pytest.raises(InterruptedError, match='cancelled'):
            backup.restore_backup(source, destination, digest, cancelled=cancel)
        if when == 'before_publication':
            assert not destination.exists()
        else:
            assert (destination / backup.INCOMPLETE).is_file()
    assert sha256((source / backup.DATABASE).read_bytes()).hexdigest() == digest
    if destination.exists():
        assert sha256((destination / backup.DATABASE).read_bytes()).hexdigest() == digest
    assert not list(tmp_path.glob('.carr-library-restore-*'))
