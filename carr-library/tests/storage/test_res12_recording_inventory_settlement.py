"""Preserve the primary recording inventory fault through actual backup and retry."""
import errno
from hashlib import sha256
import os
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import recording_backup
from carr_library.library_backup import restore_backup, verify_backup


@pytest.mark.parametrize('scanner', ['root', 'pending'])
@pytest.mark.parametrize('fault', ['stop', 'read', 'close'])
def test_recording_inventory_primary_error_and_explicit_retry(tmp_path, monkeypatch, scanner, fault):
    app = LibraryApp(tmp_path / 'бібліотека')
    directory = app.root / recording_backup.DIRECTORY
    pending = directory / '.pending-recording-abcdefgh'
    pending.mkdir(parents=True, exist_ok=True)
    files = {
        directory / ('d' * 32 + '.wav'): b'Historical orphan microphone original',
        pending / 'capture.wav': b'Unfinished microphone original',
    }
    for path, data in files.items():
        path.write_bytes(data)
    original = {p.relative_to(app.root).as_posix(): data for p, data in files.items()}
    old_backup = tmp_path / 'old-backup'
    old_digest = app.backup(old_backup)
    old_manifest = sha256((old_backup / 'manifest.json').read_bytes()).hexdigest()
    verify_backup(old_backup, old_digest)

    stopped = Event()
    read_error = PermissionError(errno.EACCES, 'primary scanner read')
    close_error = OSError(errno.EIO, 'private cleanup detail')
    target = directory if scanner == 'root' else pending
    label = 'Recording inventory scanner' if scanner == 'root' else 'Unfinished recording scanner'
    opened, closed = [], []
    real_scandir = os.scandir

    class FaultyScanner:
        def __init__(self, path):
            self.reader = real_scandir(path)
            self.first = True
            opened.append(path)

        def __iter__(self):
            return self

        def __next__(self):
            if self.first:
                self.first = False
                if fault == 'read':
                    raise read_error
                if fault == 'stop':
                    stopped.set()
            return next(self.reader)

        def close(self):
            closed.append(target)
            self.reader.close()
            raise close_error

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    def scandir(path):
        if Path(path) == target:
            return FaultyScanner(path)
        return real_scandir(path)

    failed = tmp_path / 'failed-backup'
    with monkeypatch.context() as patch:
        patch.setattr(recording_backup, 'os', SimpleNamespace(scandir=scandir))
        with pytest.raises(OSError) as caught:
            app.backup(failed, cancelled=stopped.is_set)
    error = caught.value
    assert opened == closed == [target]
    if fault == 'stop':
        assert isinstance(error, InterruptedError)
        assert error is not close_error
    elif fault == 'read':
        assert error is read_error
    else:
        assert error is close_error
    if fault != 'close':
        assert error.__notes__ == [f'{label} close also failed (errno={errno.EIO}).']
        assert 'private cleanup detail' not in str(error)
    assert not (failed / 'manifest.json').exists()
    assert {p.relative_to(app.root).as_posix(): p.read_bytes() for p in files} == original
    assert sha256((old_backup / 'manifest.json').read_bytes()).hexdigest() == old_manifest
    verify_backup(old_backup, old_digest)

    stopped.clear()
    retry = tmp_path / 'retry-backup'
    digest = app.backup(retry, cancelled=stopped.is_set)
    verify_backup(retry, digest)
    restored = tmp_path / 'відновлена'
    restore_backup(retry, restored, expected_manifest_sha256=digest)
    assert {p.relative_to(restored).as_posix(): p.read_bytes()
            for p in recording_backup.state_paths(restored)} == original
