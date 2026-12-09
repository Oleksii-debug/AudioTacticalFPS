"""Synthetic project-lock acquisition failures, not hostile live-root sandboxing."""
import os
from pathlib import Path

import pytest

from carr_library.audio import jobs


def test_normal_lock_is_reusable(tmp_path):
    root = tmp_path / 'project'
    with jobs.project_lock(root) as admitted:
        assert admitted == root.resolve()
    assert (root / '.render.lock').read_bytes() == b'0'
    with jobs.project_lock(root):
        pass
    assert (root / '.render.lock').read_bytes() == b'0'


@pytest.mark.skipif(os.name != 'posix', reason='POSIX descriptor fault injection')
def test_contender_does_not_initialize_foreign_locked_empty_file(tmp_path):
    import fcntl

    lock = tmp_path / '.render.lock'
    with lock.open('w+b') as owner:
        fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(RuntimeError, match='Another render'):
            with jobs.project_lock(tmp_path):
                pytest.fail('contender admitted')
        assert lock.read_bytes() == b''
    with jobs.project_lock(tmp_path):
        assert lock.read_bytes() == b'0'


@pytest.mark.skipif(os.name != 'posix', reason='POSIX descriptor fault injection')
def test_existing_lock_replaced_during_open_is_not_initialized(tmp_path, monkeypatch):
    lock = tmp_path / '.render.lock'
    lock.touch()
    old = tmp_path / 'old.lock'
    real_open = os.open

    def substitute(path, flags, *args, **kwargs):
        if Path(path) == lock:
            lock.rename(old)
            os.close(real_open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(jobs.os, 'open', substitute)
    with pytest.raises(RuntimeError, match='lock changed'):
        with jobs.project_lock(tmp_path):
            pytest.fail('replacement admitted')
    assert lock.read_bytes() == old.read_bytes() == b''


@pytest.mark.skipif(os.name != 'posix', reason='POSIX descriptor fault injection')
def test_lock_replaced_during_native_acquisition_is_not_initialized(tmp_path, monkeypatch):
    import fcntl

    lock = tmp_path / '.render.lock'
    lock.touch()
    old = tmp_path / 'old.lock'
    real_flock = fcntl.flock

    def substitute(descriptor, flags):
        real_flock(descriptor, flags)
        lock.rename(old)
        lock.touch()

    monkeypatch.setattr(fcntl, 'flock', substitute)
    with pytest.raises(RuntimeError, match='lock changed'):
        with jobs.project_lock(tmp_path):
            pytest.fail('replacement admitted')
    assert lock.read_bytes() == old.read_bytes() == b''


@pytest.mark.skipif(os.name != 'posix', reason='POSIX descriptor fault injection')
def test_root_replaced_during_open_does_not_authorize_render(tmp_path, monkeypatch):
    root = tmp_path / 'project'
    root.mkdir()
    old = tmp_path / 'old-project'
    lock = root / '.render.lock'
    real_open = os.open

    def substitute(path, flags, *args, **kwargs):
        if Path(path) == lock:
            root.rename(old)
            root.mkdir()
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(jobs.os, 'open', substitute)
    with pytest.raises(RuntimeError, match='root changed'):
        with jobs.project_lock(root):
            pytest.fail('replacement root admitted')
    assert lock.read_bytes() == b''
    assert not (old / '.render.lock').exists()
