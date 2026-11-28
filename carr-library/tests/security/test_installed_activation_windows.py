"""Actual Windows process handles and pinned-file ownership, selected on Windows.

These tests do not synthesize process IDs, creation times or Win32 return codes.
The complete installed launcher/redirector/app chain is exercised separately by
the genuine installed GUI activation gate.
"""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

from carr_library.security import _activation_windows as native
from carr_library.security._files import TrustError


@pytest.fixture
def actual_child():
    child = subprocess.Popen([sys.executable, '-I', '-B', '-c',
        'import sys; sys.stdout.buffer.write(b"ready\\n"); sys.stdout.buffer.flush(); sys.stdin.buffer.read()'],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        assert child.stdout.readline() == b'ready\n'
        assert child.poll() is None
        yield child
    finally:
        if child.poll() is None:
            child.terminate()
        child.communicate(timeout=5)


def test_real_process_creation_image_parent_and_exit_survive_handle_capture(actual_child):
    child = actual_child
    with native.ProcessOwner(child.pid) as owner:
        record = dict(owner.record)
        assert record['pid'] == child.pid and record['created'] > 0
        assert Path(record['image']).resolve(strict=True) == Path(sys.executable).resolve(strict=True)
        assert native.parent_pid(child.pid) == os.getpid()
        assert owner.alive() and not owner.successful_exit()
        child.stdin.close()
        child.stdin = None
        assert child.wait(timeout=5) == 0
        assert not owner.alive() and owner.successful_exit()
        assert owner.record == record
    assert owner.handle is None
    with pytest.raises(TrustError, match='released'):
        owner.alive()


def test_actual_unsuccessful_exit_is_not_an_ordinary_close():
    child = subprocess.Popen([sys.executable, '-I', '-B', '-c',
        'import sys; sys.stdout.buffer.write(b"ready\\n"); sys.stdout.buffer.flush(); sys.stdin.buffer.read(); raise SystemExit(73)'],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        assert child.stdout.readline() == b'ready\n'
        with native.ProcessOwner(child.pid) as owner:
            child.stdin.close()
            child.stdin = None
            assert child.wait(timeout=5) == 73
            assert not owner.alive() and not owner.successful_exit()
        assert owner.handle is None
    finally:
        if child.poll() is None:
            child.terminate()
        child.communicate(timeout=5)


def test_current_uninstalled_process_is_not_accepted_as_the_installed_launcher(tmp_path):
    program = tmp_path / 'ordinary-directory'
    program.mkdir()
    with pytest.raises(TrustError, match='standard installed'):
        with native.application_owners(program):
            pytest.fail('The standalone test interpreter is not a managed application.')


def test_actual_pinned_file_denies_replacement_until_its_native_owner_releases(tmp_path):
    path = tmp_path / 'reviewed-host-entry.py'
    raw = b'print("ordinary reviewed entry, not executed")\n'
    path.write_bytes(raw)
    with native.pinned_executable(path, sha256(raw).hexdigest(), deadline=time.monotonic() + 5):
        with pytest.raises(OSError):
            path.write_bytes(b'unreviewed replacement')
        with pytest.raises(OSError):
            path.unlink()
        assert path.read_bytes() == raw
    path.write_bytes(b'allowed only after the actual handle released')
    path.unlink()
    assert not path.exists()


@pytest.mark.parametrize('error', [OSError, KeyboardInterrupt, SystemExit])
def test_native_handle_to_stream_interruption_closes_actual_descriptor(tmp_path, monkeypatch, error):
    path = tmp_path / 'held-entry.py'
    raw = b'ordinary bytes'
    path.write_bytes(raw)
    seen = []
    def fail(fd, *args, **kwargs):
        seen.append(fd)
        raise error('stream transfer interrupted')
    with monkeypatch.context() as patch:
        patch.setattr(native.os, 'fdopen', fail)
        with pytest.raises(error):
            with native.pinned_executable(path, sha256(raw).hexdigest(), deadline=time.monotonic() + 5):
                pytest.fail('The failed stream transfer cannot yield ownership.')
    assert len(seen) == 1
    with pytest.raises(OSError):
        os.fstat(seen[0])
    path.unlink()  # The actual deny-delete Windows handle is no longer held.
    assert not path.exists()


def test_real_file_digest_mismatch_cannot_yield_pinned_authority(tmp_path):
    path = tmp_path / 'wrong-entry.py'
    path.write_bytes(b'actual selected bytes')
    with pytest.raises(TrustError, match='reviewed identity'):
        with native.pinned_executable(path, 'f' * 64, deadline=time.monotonic() + 5):
            pytest.fail('A different digest cannot supply pinned host authority.')
    path.unlink()
