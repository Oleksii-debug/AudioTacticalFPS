"""Restore reservation must never publish an unmarked incomplete library."""
import errno
from pathlib import Path
import subprocess
import sys

import pytest

from carr_library import library_backup as backups
from carr_library.application import LibraryApp
from carr_library.audio import jobs


@pytest.fixture
def snapshot(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Synthetic restore claim')
    app.add_text(workspace, 'Document', 'Точний текст. Retained original.')
    source = tmp_path / 'backup'
    digest = backups.create_backup(app, source)
    return source, digest, workspace


def inventory(root):
    return {p.relative_to(root): p.read_bytes()
            for p in root.rglob('*') if p.is_file()}


@pytest.mark.parametrize('phase', ['before-marker', 'after-marker', 'before-claim', 'after-claim'])
def test_process_death_at_restore_claim(snapshot, tmp_path, source_child_env, phase):
    source, digest, workspace = snapshot
    destination = tmp_path / 'restored'
    before = inventory(source)
    script = """
import os
from pathlib import Path
import sys
from carr_library import library_backup as b
from carr_library.audio import jobs
source, target, digest, phase = sys.argv[1:]
sync = b._sync_file
publish = jobs.publish_noreplace
def observed_sync(path, *args, **kwargs):
    if Path(path).name == b.INCOMPLETE and phase == 'before-marker':
        os._exit(73)
    sync(path, *args, **kwargs)
    if Path(path).name == b.INCOMPLETE and phase == 'after-marker':
        os._exit(73)
def observed_publish(path, dest, *args, **kwargs):
    if Path(dest) == Path(target) and phase == 'before-claim':
        os._exit(73)
    publish(path, dest, *args, **kwargs)
    if Path(dest) == Path(target) and phase == 'after-claim':
        os._exit(73)
b._sync_file = observed_sync
jobs.publish_noreplace = observed_publish
b.restore_backup(source, target, digest)
"""
    result = subprocess.run([sys.executable, '-c', script, str(source),
                             str(destination), digest, phase],
                            env=source_child_env, capture_output=True, timeout=60)
    assert result.returncode == 73, result.stderr.decode(errors='replace')
    if phase == 'after-claim':
        assert {p.name for p in destination.iterdir()} == {backups.INCOMPLETE}
        with pytest.raises(ValueError, match='incomplete'):
            LibraryApp(destination)
        assert {p.name for p in destination.iterdir()} == {backups.INCOMPLETE}
    else:
        assert not destination.exists()
    assert inventory(source) == before
    retried = LibraryApp(backups.restore_backup(source, tmp_path / 'retry', digest))
    assert len(retried.search(workspace, 'Точний')) == 1


@pytest.mark.parametrize('failure', ['disk-full', 'stop', 'competing-root'])
def test_restore_claim_failure_never_exposes_unmarked_partial_data(snapshot, tmp_path, monkeypatch, failure):
    source, digest, _ = snapshot
    destination = tmp_path / 'restored'
    before = inventory(source)
    sync = backups._sync_file
    publish = jobs.publish_noreplace
    marker_written = False

    def observed_sync(path, *args, **kwargs):
        nonlocal marker_written
        if Path(path).name == backups.INCOMPLETE and failure == 'disk-full':
            raise OSError(errno.ENOSPC, 'synthetic disk exhaustion')
        sync(path, *args, **kwargs)
        if Path(path).name == backups.INCOMPLETE:
            marker_written = True

    def observed_publish(path, target, *args, **kwargs):
        if Path(target) == destination and failure == 'competing-root':
            destination.mkdir()
            (destination / 'keep.txt').write_bytes(b'owned elsewhere')
        return publish(path, target, *args, **kwargs)

    monkeypatch.setattr(backups, '_sync_file', observed_sync)
    monkeypatch.setattr(jobs, 'publish_noreplace', observed_publish)
    expected = {'disk-full': OSError, 'stop': InterruptedError,
                'competing-root': FileExistsError}[failure]
    with pytest.raises(expected) as caught:
        backups.restore_backup(source, destination, digest,
                               cancelled=lambda: failure == 'stop' and marker_written)
    if failure == 'disk-full':
        assert caught.value.errno == errno.ENOSPC
    if failure == 'competing-root':
        assert inventory(destination) == {Path('keep.txt'): b'owned elsewhere'}
    else:
        assert not destination.exists()
    assert inventory(source) == before


def test_open_rechecks_restore_marker_after_mkdir(tmp_path, monkeypatch):
    destination = tmp_path / 'restored'
    original = Path.mkdir

    def competing_claim(path, *args, **kwargs):
        if path == destination and not path.exists():
            original(path)
            (path / backups.INCOMPLETE).write_bytes(b'incomplete')
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'mkdir', competing_claim)
    with pytest.raises(ValueError, match='incomplete'):
        LibraryApp(destination)
    assert inventory(destination) == {Path(backups.INCOMPLETE): b'incomplete'}
    assert not (destination / 'originals').exists()


@pytest.mark.parametrize('marker_type', ['empty-file', 'directory', 'dangling-link'])
def test_open_refuses_all_incomplete_marker_names(tmp_path, marker_type):
    destination = tmp_path / 'restored'
    destination.mkdir()
    marker = destination / backups.INCOMPLETE
    if marker_type == 'empty-file':
        marker.touch()
    elif marker_type == 'directory':
        marker.mkdir()
    else:
        try:
            marker.symlink_to(destination / 'missing')
        except OSError as exc:
            pytest.skip(f'Local symlink capability unavailable: {exc}')
    with pytest.raises(ValueError, match='incomplete'):
        LibraryApp(destination)
    assert {p.name for p in destination.iterdir()} == {backups.INCOMPLETE}
