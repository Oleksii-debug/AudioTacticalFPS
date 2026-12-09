"""Preserve the original restore error when the private writer also fails to close."""
from contextlib import closing
import errno
from hashlib import sha256
import os
from pathlib import Path
import sqlite3

import pytest

from carr_library import backup_files, library_backup


@pytest.mark.parametrize('mode', ['normal', 'write', 'close', 'write_close',
                                  'flush_close', 'sync_close', 'stop_close'])
def test_database_restore_writer_close(tmp_path, monkeypatch, mode):
    source, target = tmp_path / 'source.sqlite', tmp_path / 'stage.sqlite'
    with closing(sqlite3.connect(source)) as db:
        db.execute('CREATE TABLE sample (id INTEGER PRIMARY KEY, text TEXT)')
        db.execute('INSERT INTO sample VALUES (1, ?)', ('Синтетичний запис',))
        db.commit()
        fingerprint = library_backup.schema_fingerprint(db)
    data = source.read_bytes()
    manifest = {'version': 2, 'schema_version': 1, 'schema_fingerprint': fingerprint,
                'database': {'size_bytes': len(data), 'sha256': sha256(data).hexdigest()}}
    # This fixture qualifies the copy boundary, not the product's schema registry.
    monkeypatch.setattr(library_backup, 'expected_schema_fingerprint', lambda _: fingerprint)
    original_open = Path.open
    original_sync = os.fsync
    primary = OSError(errno.ENOSPC, 'injected restore write/sync')
    cleanup = OSError(errno.EIO, 'injected close')
    close_calls = []
    stage_fds = []

    class FaultyWriter:
        def __init__(self, stream):
            self.stream = stream
            stage_fds.append(stream.fileno())

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

        def fileno(self):
            return self.stream.fileno()

        def write(self, block):
            if mode in ('write', 'write_close'):
                raise primary
            return self.stream.write(block)

        def flush(self):
            if mode == 'flush_close':
                raise primary
            return self.stream.flush()

        def close(self):
            close_calls.append(1)
            self.stream.close()
            if mode.endswith('close') or mode == 'close':
                raise cleanup

    def opening(path, *args, **kwargs):
        stream = original_open(path, *args, **kwargs)
        return FaultyWriter(stream) if path == target and args == ('xb',) else stream

    def syncing(fd):
        if mode == 'sync_close' and fd in stage_fds:
            raise primary
        return original_sync(fd)

    with monkeypatch.context() as patch:
        patch.setattr(Path, 'open', opening)
        patch.setattr(os, 'fsync', syncing)
        if mode == 'normal':
            library_backup._copy_database(source, target, manifest)
        else:
            expected_type = InterruptedError if mode == 'stop_close' else OSError
            with pytest.raises(expected_type) as caught:
                library_backup._copy_database(source, target, manifest, cancelled=lambda: mode == 'stop_close')
            if mode in ('write', 'write_close', 'flush_close', 'sync_close'):
                assert caught.value is primary
            elif mode == 'close':
                assert caught.value is cleanup
            else:
                assert 'cancelled before publication' in str(caught.value)
            if mode.endswith('_close'):
                assert any('close also failed' in note for note in caught.value.__notes__)
    assert close_calls == [1]
    assert source.read_bytes() == data
    retry = tmp_path / 'retry.sqlite'
    library_backup._copy_database(source, retry, manifest)
    assert retry.read_bytes() == data
    with closing(sqlite3.connect(retry)) as db:
        assert db.execute('SELECT text FROM sample WHERE id=1').fetchone() == ('Синтетичний запис',)


# Collect only the native contract of this OS. The strict gate rejects skips;
# both branches are required by the Windows/Linux acceptance matrix.
if os.name == 'posix':
    @pytest.mark.parametrize('mode', ['normal', 'sync', 'close', 'sync_close', 'stop_close'])
    def test_shared_directory_sync_close(tmp_path, monkeypatch, mode):
        original_close, original_sync = os.close, os.fsync
        primary = (InterruptedError(errno.EINTR, 'injected directory stop') if mode == 'stop_close'
                   else OSError(errno.ENOSPC, 'injected directory sync'))
        cleanup = OSError(errno.EIO, 'injected directory close')
        calls = []

        def syncing(fd):
            if mode in ('sync', 'sync_close', 'stop_close'):
                raise primary
            original_sync(fd)

        def closing_fd(fd):
            calls.append(fd)
            original_close(fd)
            if mode in ('close', 'sync_close', 'stop_close'):
                raise cleanup

        with monkeypatch.context() as patch:
            patch.setattr(os, 'fsync', syncing)
            patch.setattr(os, 'close', closing_fd)
            if mode == 'normal':
                backup_files.sync_directory(tmp_path)
            else:
                with pytest.raises(OSError) as caught:
                    backup_files.sync_directory(tmp_path)
                assert caught.value is (cleanup if mode == 'close' else primary)
                if mode.endswith('_close'):
                    assert any('close also failed' in note for note in caught.value.__notes__)
        assert len(calls) == 1
        backup_files.sync_directory(tmp_path)
elif os.name == 'nt':
    def test_windows_directory_sync_is_noop(tmp_path, monkeypatch):
        def forbidden(*args, **kwargs):
            pytest.fail('Windows directory fsync must not open a POSIX descriptor')
        with monkeypatch.context() as patch:
            patch.setattr(os, 'open', forbidden)
            backup_files.sync_directory(tmp_path)
else:
    raise RuntimeError(f'Unsupported restore directory-sync test platform: {os.name}')
