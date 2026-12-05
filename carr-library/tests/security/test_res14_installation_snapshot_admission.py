"""Exercise the snapshot copy boundary after receipt admission on synthetic bytes."""
import errno
from hashlib import sha256
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.security import installation
from carr_library.security._files import TrustError


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    raw = b'\x00\r\n\xff' * 32769
    path = tmp_path / 'candidate.zip'
    path.write_bytes(raw)
    package = SimpleNamespace(path=path, release=SimpleNamespace(
        length=len(raw), sha256=sha256(raw).hexdigest()))
    # The TUF receipt gate is independent; isolate the post-admission copy.
    monkeypatch.setattr(installation, 'require_verified_package', lambda value: None)
    return package, raw


@pytest.mark.skipif(os.name != 'posix', reason='POSIX FIFO substitution fixture')
def test_fifo_substitution_is_rejected_without_blocking(candidate, monkeypatch):
    package, _ = candidate
    original_open = os.open
    def opening(path, flags, *args, **kwargs):
        if Path(path) == package.path:
            package.path.unlink()
            os.mkfifo(package.path)
            # Never actually block the baseline.
            assert flags & os.O_NONBLOCK, 'snapshot source could block on a FIFO'
        return original_open(path, flags, *args, **kwargs)
    monkeypatch.setattr(os, 'open', opening)
    with pytest.raises(TrustError):
        with installation._verified_snapshot(package, package.path.parent, lambda: False):
            pytest.fail('A substituted FIFO cannot be admitted.')


def test_stream_creation_failure_closes_source_descriptor(candidate, monkeypatch):
    package, _ = candidate
    original_fdopen = os.fdopen
    descriptors = []
    def failing(fd, mode, *args, **kwargs):
        if mode == 'rb':
            descriptors.append(fd)
            raise OSError(errno.EMFILE, 'synthetic source stream failure')
        return original_fdopen(fd, mode, *args, **kwargs)
    monkeypatch.setattr(os, 'fdopen', failing)
    try:
        with pytest.raises(OSError, match='synthetic source stream'):
            with installation._verified_snapshot(package, package.path.parent, lambda: False):
                pytest.fail('No snapshot may be published.')
        assert len(descriptors) == 1
        with pytest.raises(OSError) as exc:
            os.fstat(descriptors[0])
        assert exc.value.errno == errno.EBADF
    finally:
        for fd in descriptors:
            try:
                os.close(fd)
            except OSError:
                pass


@pytest.mark.parametrize('size', [1, 65536, 65537, 131076])
def test_exact_binary_snapshot_and_independent_path(candidate, size):
    package, raw = candidate
    raw = raw[:size]
    package.path.write_bytes(raw)
    package.release.length = len(raw)
    package.release.sha256 = sha256(raw).hexdigest()
    with installation._verified_snapshot(package, package.path.parent, lambda: False) as stream:
        package.path.write_bytes(b'changed after snapshot')
        assert stream.read() == raw


def test_changed_checksum_never_yields_snapshot(candidate):
    package, raw = candidate
    package.path.write_bytes(b'x' * len(raw))
    with pytest.raises(TrustError):
        with installation._verified_snapshot(package, package.path.parent, lambda: False):
            pytest.fail('Changed bytes cannot be admitted.')


@pytest.mark.skipif(os.name != 'posix', reason='POSIX unlink while reading fixture')
def test_disappearing_source_never_yields_snapshot(candidate):
    package, _ = candidate
    calls = 0
    def remove_during_copy():
        nonlocal calls
        calls += 1
        if calls == 2:
            package.path.unlink()
        return False
    with pytest.raises(TrustError):
        with installation._verified_snapshot(package, package.path.parent, remove_during_copy):
            pytest.fail('A lost source identity cannot be admitted.')
