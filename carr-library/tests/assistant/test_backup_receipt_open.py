"""Exercise the complete receipt module against real filesystem changes."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import signal

import pytest
from carr_library.assistant import backup_receipt as receipt


def fixture(root):
    root.mkdir()
    payload = root / 'a-дані.txt'
    payload.write_bytes(b'123456789')
    manifest = root / 'manifest.json'
    manifest.write_bytes(b'{"synthetic":true}')
    return payload, hashlib.sha256(manifest.read_bytes()).hexdigest()


@pytest.mark.skipif(not hasattr(os, 'mkfifo') or not hasattr(signal, 'alarm'),
                    reason='POSIX FIFO and alarm test')
@pytest.mark.parametrize('phase', [1, 2, 3, 4])
def test_fifo_substitution_does_not_block(tmp_path, phase):
    # Isolate real blocking open in a child so a regression cannot hang pytest.
    script = r'''
import hashlib, os, sys, signal
from pathlib import Path
from carr_library.assistant import backup_receipt as r
root = Path(sys.argv[1]); target = root / 'a-дані.txt'; phase = int(sys.argv[2])
actual = r.open_snapshot_descriptor; visits = 0

def hooked(path, flags, *args, **kwargs):
    global visits
    if Path(path) == target:
        visits += 1
        if visits == phase:
            target.unlink(); os.mkfifo(target)
    return actual(path, flags, *args, **kwargs)
r.open_snapshot_descriptor = hooked
signal.alarm(3)
try:
    r.capture_backup_receipt(root, hashlib.sha256((root/'manifest.json').read_bytes()).hexdigest(), max_bytes=1024, max_files=4)
except (ValueError, OSError):
    assert visits == phase
    signal.alarm(0)
    print('rejected', phase)
else:
    raise AssertionError('Substituted object accepted')
'''
    root = tmp_path / 'backup'
    fixture(root)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(str(Path(p).absolute()) for p in sys.path))
    result = subprocess.run([sys.executable, '-c', script, str(root), str(phase)],
                            capture_output=True, text=True, timeout=30, env=env)
    assert result.returncode == 0, result.stderr
    assert f'rejected {phase}' in result.stdout


def _replacement_at_each_handle_rejected(tmp_path, monkeypatch, phase, kind):
    root = tmp_path / 'backup'; target, checksum = fixture(root)
    replacement = tmp_path / 'replacement'; replacement.write_bytes(target.read_bytes())
    actual = receipt.open_snapshot_descriptor; visits = 0
    def hooked(path, flags, *args, **kwargs):
        nonlocal visits
        if Path(path) == target:
            visits += 1
            if visits == phase:
                if kind == 'regular':
                    os.replace(replacement, target)
                else:
                    target.unlink()
                    try:
                        target.symlink_to(replacement)
                    except OSError:
                        pytest.skip('symlink creation unavailable')
        return actual(path, flags, *args, **kwargs)
    monkeypatch.setattr(receipt, 'open_snapshot_descriptor', hooked)
    with pytest.raises((ValueError, OSError)):
        receipt.capture_backup_receipt(root, checksum, max_bytes=1024, max_files=4)
    assert visits == phase


@pytest.mark.parametrize('phase', [1, 2, 3, 4])
def test_regular_replacement_at_each_handle_rejected(tmp_path, monkeypatch, phase):
    _replacement_at_each_handle_rejected(tmp_path, monkeypatch, phase, 'regular')


@pytest.mark.parametrize('phase', [1, 2, 3, 4])
def test_symlink_replacement_at_each_handle_rejected(tmp_path, monkeypatch, phase):
    _replacement_at_each_handle_rejected(tmp_path, monkeypatch, phase, 'symlink')


def test_small_file_reads_are_bounded_by_admitted_size(tmp_path, monkeypatch):
    root = tmp_path / 'backup'; target, checksum = fixture(root)
    actual = receipt.os.fdopen; reads = []
    target_inode = target.stat().st_ino
    class RecordingStream:
        def __init__(self, stream): self.stream = stream
        def __enter__(self): return self
        def __exit__(self, *args): return self.stream.__exit__(*args)
        def __getattr__(self, name): return getattr(self.stream, name)
        def read(self, size):
            reads.append(size)
            return self.stream.read(size)
    def hooked(fd, *args, **kwargs):
        stream = actual(fd, *args, **kwargs)
        return RecordingStream(stream) if os.fstat(fd).st_ino == target_inode else stream
    monkeypatch.setattr(receipt.os, 'fdopen', hooked)
    result = receipt.capture_backup_receipt(root, checksum, max_bytes=1024, max_files=4)
    assert result.files == 2
    assert reads == [10, 1, 10, 1, 9, 1]


def test_real_roundtrip_sqlite_and_unicode(tmp_path):
    import sqlite3
    from contextlib import closing
    root = tmp_path / 'backup'; target, checksum = fixture(root)
    with closing(sqlite3.connect(root / 'library.sqlite')) as db, db:
        db.execute('create table source(id integer primary key, text text)')
        db.execute('insert into source(text) values (?)', ('Українська',))
    budget = dict(max_bytes=100000, max_files=8)
    result = receipt.capture_backup_receipt(root, checksum, **budget)
    assert result.files == 3
    assert receipt.verify_backup_receipt(root, result.to_dict(), **budget) == result
    with closing(sqlite3.connect(root / 'library.sqlite')) as db, db:
        db.execute('update source set text=?', ('Змінений текст',))
    with pytest.raises(ValueError, match='completed backup changed'):
        receipt.verify_backup_receipt(root, result, **budget)


@pytest.mark.parametrize('limit', ['bytes', 'files', 'cancel'])
def test_budget_and_cancellation_preserve_source(tmp_path, limit):
    root = tmp_path / 'backup'; target, checksum = fixture(root)
    kw = dict(max_bytes=1024, max_files=4)
    if limit == 'bytes': kw['max_bytes'] = 1
    elif limit == 'files': kw['max_files'] = 1
    else: kw['cancelled'] = lambda: True
    with pytest.raises(InterruptedError if limit == 'cancel' else ValueError):
        receipt.capture_backup_receipt(root, checksum, **kw)
    assert target.read_bytes() == b'123456789'


def test_substituted_handle_is_rejected_before_native_metadata(tmp_path, monkeypatch):
    root = tmp_path / 'backup'; target, checksum = fixture(root)
    replacement = tmp_path / 'replacement'; replacement.write_bytes(target.read_bytes())
    original_open = receipt.open_snapshot_descriptor
    original_native = receipt.stream_change_time
    substituted = []
    replacement_inode = replacement.stat().st_ino
    def hooked(path, flags, *args, **kwargs):
        if Path(path) == target and not substituted:
            os.replace(replacement, target)
            substituted.append(True)
        return original_open(path, flags, *args, **kwargs)
    def native(stream):
        assert os.fstat(stream.fileno()).st_ino != replacement_inode
        return original_native(stream)
    monkeypatch.setattr(receipt, 'open_snapshot_descriptor', hooked)
    monkeypatch.setattr(receipt, 'stream_change_time', native)
    with pytest.raises(ValueError, match='changed during verification'):
        receipt.capture_backup_receipt(root, checksum, max_bytes=1024, max_files=4)
    assert substituted


def _failed_handle_admission_closes_descriptor(tmp_path, monkeypatch, phase, failure):
    import errno
    root = tmp_path / 'backup'; target, checksum = fixture(root)
    original_open, original_fdopen = receipt.open_snapshot_descriptor, receipt.os.fdopen
    visits = 0
    opened = []
    def hooked(path, flags, *args, **kwargs):
        nonlocal visits
        if Path(path) != target:
            return original_open(path, flags, *args, **kwargs)
        visits += 1
        if visits != phase:
            return original_open(path, flags, *args, **kwargs)
        if failure == 'directory':
            target.unlink()
            target.mkdir()
        try:
            fd = original_open(path, flags, *args, **kwargs)
        except OSError:
            if failure == 'directory':
                pytest.skip('platform refuses directory handles at open')
            raise
        opened.append(fd)
        return fd
    def wrap(fd, *args, **kwargs):
        if failure == 'wrapper' and opened and fd == opened[0]:
            raise OSError(errno.ENOMEM, 'synthetic stream construction failure')
        return original_fdopen(fd, *args, **kwargs)
    monkeypatch.setattr(receipt, 'open_snapshot_descriptor', hooked)
    monkeypatch.setattr(receipt.os, 'fdopen', wrap)
    with pytest.raises((OSError, ValueError)):
        receipt.capture_backup_receipt(root, checksum, max_bytes=1024, max_files=4)
    assert len(opened) == 1 and visits == phase
    try:
        os.fstat(opened[0])
    except OSError as exc:
        assert exc.errno == errno.EBADF
    else:
        os.close(opened[0])  # Clean up the intentionally reproduced leak.
        pytest.fail('A rejected receipt leaked its input descriptor')


@pytest.mark.parametrize('phase', [1, 2, 3, 4])
def test_directory_handle_admission_closes_descriptor(tmp_path, monkeypatch, phase):
    _failed_handle_admission_closes_descriptor(tmp_path, monkeypatch, phase, 'directory')


@pytest.mark.parametrize('phase', [1, 2, 3, 4])
def test_wrapper_failure_admission_closes_descriptor(tmp_path, monkeypatch, phase):
    _failed_handle_admission_closes_descriptor(tmp_path, monkeypatch, phase, 'wrapper')
