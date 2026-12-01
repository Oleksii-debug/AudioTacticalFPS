"""Actual filesystem regression cases for trusted state publication/lock admission."""
import errno
import os
from pathlib import Path
import subprocess
import sys

import pytest
from carr_library.security import _files as files


@pytest.mark.parametrize('mutation', ['rewrite', 'append', 'replace', 'same_bytes', 'hardlink', 'symlink'])
@pytest.mark.skipif(os.name != 'posix', reason='POSIX mutation fixture; Windows handle semantics separately qualified')
def test_stage_substitution(tmp_path, monkeypatch, mutation):
    destination = tmp_path / 'state.json'
    destination.write_bytes(b'old')
    real_sync = os.fsync
    changed = False
    def sync(fd):
        nonlocal changed
        real_sync(fd)
        if changed:
            return
        changed = True
        stage, = tmp_path.glob('.trust-*')
        if mutation == 'rewrite':
            info = stage.stat()
            stage.write_bytes(b'bad')
            os.utime(stage, ns=(info.st_atime_ns, info.st_mtime_ns))
        elif mutation == 'append':
            with stage.open('ab') as stream:
                stream.write(b'bad')
        elif mutation in ('replace', 'same_bytes'):
            stage.rename(tmp_path / 'original-stage')
            stage.write_bytes(b'bad' if mutation == 'replace' else b'new')
        elif mutation == 'hardlink':
            os.link(stage, tmp_path / 'unexpected-link')
        else:
            stage.rename(tmp_path / 'original-stage')
            stage.symlink_to(tmp_path / 'original-stage')
    with monkeypatch.context() as m:
        m.setattr(files.os, 'fsync', sync)
        with pytest.raises(files.TrustError):
            files.atomic_write(destination, b'new')
    assert destination.read_bytes() == b'old'
    # A substituted object is not owned by the publisher and is not removed.
    if mutation in ('replace', 'same_bytes', 'symlink'):
        assert len(list(tmp_path.glob('.trust-*'))) == 1
    else:
        assert not list(tmp_path.glob('.trust-*'))
    files.atomic_write(destination, b'retry')
    assert destination.read_bytes() == b'retry'


@pytest.mark.parametrize('mutation', ['create', 'delete', 'replace', 'rewrite'])
def test_destination_conflict(tmp_path, monkeypatch, mutation):
    destination = tmp_path / 'state.json'
    if mutation != 'create':
        destination.write_bytes(b'old')
    real_sync = os.fsync
    changed = False
    def sync(fd):
        nonlocal changed
        real_sync(fd)
        if changed:
            return
        changed = True
        if mutation == 'delete':
            destination.unlink()
        elif mutation == 'replace':
            destination.rename(tmp_path / 'original-state')
            destination.write_bytes(b'old')
        else:
            destination.write_bytes(b'competing')
    with monkeypatch.context() as m:
        m.setattr(files.os, 'fsync', sync)
        with pytest.raises(files.TrustError):
            files.atomic_write(destination, b'new')
    if mutation == 'delete':
        assert not destination.exists()
    else:
        assert destination.read_bytes() == (b'old' if mutation == 'replace' else b'competing')
    assert not list(tmp_path.glob('.trust-*'))
    files.atomic_write(destination, b'retry')
    assert destination.read_bytes() == b'retry'


@pytest.mark.parametrize('existing', [False, True])
def test_enospc_before_publication(tmp_path, monkeypatch, existing):
    destination = tmp_path / 'state.json'
    if existing:
        destination.write_bytes(b'old')
    def fail(_):
        raise OSError(errno.ENOSPC, 'synthetic disk full')
    with monkeypatch.context() as m:
        m.setattr(files.os, 'fsync', fail)
        with pytest.raises(OSError) as exc:
            files.atomic_write(destination, b'new')
        assert exc.value.errno == errno.ENOSPC
    assert destination.exists() == existing
    if existing:
        assert destination.read_bytes() == b'old'
    assert not list(tmp_path.glob('.trust-*'))
    files.atomic_write(destination, b'new')
    assert destination.read_bytes() == b'new'


@pytest.mark.parametrize('raw', [b'', b'abc', bytes(range(256))*257])
def test_round_trip(tmp_path, raw):
    destination = tmp_path / 'стан.json'
    files.atomic_write(destination, raw)
    assert destination.read_bytes() == raw
    files.atomic_write(destination, b'replacement')
    assert destination.read_bytes() == b'replacement'
    assert not list(tmp_path.glob('.trust-*'))


@pytest.mark.parametrize('existing', [False, True])
@pytest.mark.skipif(os.name != 'posix', reason='POSIX open-handle rename fixture')
def test_lock_replaced_during_open(tmp_path, monkeypatch, existing):
    lock = tmp_path / '.trust.lock'
    if existing:
        lock.write_bytes(b'0')
    original_open = os.open
    def open_then_replace(path, *args, **kwargs):
        fd = original_open(path, *args, **kwargs)
        if Path(path) == lock:
            lock.rename(tmp_path / 'old-lock')
            lock.write_bytes(b'0')
        return fd
    with monkeypatch.context() as m:
        m.setattr(files.os, 'open', open_then_replace)
        with pytest.raises(files.TrustError):
            with files.locked(tmp_path):
                pytest.fail('A detached lock must not admit a writer')
    with files.locked(tmp_path):
        pass


@pytest.mark.skipif(os.name != 'posix', reason='POSIX flock mutation fixture')
def test_lock_replaced_during_acquisition(tmp_path, monkeypatch):
    import fcntl
    lock = tmp_path / '.trust.lock'
    lock.write_bytes(b'0')
    real_flock = fcntl.flock
    def flock(fd, op):
        real_flock(fd, op)
        lock.rename(tmp_path / 'old-lock')
        lock.write_bytes(b'0')
    with monkeypatch.context() as m:
        m.setattr(fcntl, 'flock', flock)
        with pytest.raises(files.TrustError):
            with files.locked(tmp_path):
                pytest.fail('A detached lock must not admit a writer')
    with files.locked(tmp_path):
        pass


def test_cross_process_lock_busy_and_reopen(tmp_path):
    command = [sys.executable, '-c', '''
import sys
from carr_library.security._files import locked, BusyError
try:
    with locked(sys.argv[1]):
        pass
except BusyError:
    sys.exit(17)
''', str(tmp_path)]
    env = os.environ.copy()
    src = str(Path(files.__file__).resolve().parents[2])
    env['PYTHONPATH'] = os.pathsep.join(filter(None, (src, env.get('PYTHONPATH'))))
    with files.locked(tmp_path):
        assert subprocess.run(command, env=env, timeout=10).returncode == 17
    assert subprocess.run(command, env=env, timeout=10).returncode == 0
