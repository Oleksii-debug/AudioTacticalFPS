"""Verify the full-hash fallback and mandatory-share lease contract separately."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import shutil
import subprocess

import pytest
from carr_library.audio import jobs, music_binary


@pytest.fixture
def binary(tmp_path):
    p = tmp_path / 'ffmpeg.exe'
    p.write_bytes(b'local executable test bytes' * 4096)
    return p


@pytest.fixture
def read_count(monkeypatch):
    seen = []
    original = jobs.sha256_file

    def digest(path, **kw):
        seen.append(path)
        return original(path, **kw)

    monkeypatch.setattr(jobs, 'sha256_file', digest)
    return seen


def simulated_lease(monkeypatch):
    # On Linux this exercises only the lease-check algorithm, not Win32 sharing.
    monkeypatch.setattr(music_binary, '_windows_lease_enabled', lambda: True)
    now = [12345]
    monkeypatch.setattr(music_binary, 'stream_change_time', lambda stream: now[0])
    return now


def test_fallback_keeps_full_reads_at_each_boundary(binary, monkeypatch, read_count):
    monkeypatch.setattr(music_binary, '_windows_lease_enabled', lambda: False)
    with music_binary.music_binary_guard(binary, cancelled=lambda: False) as (digest, check, finish):
        assert digest == hashlib.sha256(binary.read_bytes()).hexdigest()
        for _ in range(50):
            check()
        finish()
    assert len(read_count) == 52


def test_lease_reads_initial_and_final_digest_only(binary, monkeypatch, read_count):
    simulated_lease(monkeypatch)
    with music_binary.music_binary_guard(binary, cancelled=lambda: False) as (digest, check, finish):
        assert digest == hashlib.sha256(binary.read_bytes()).hexdigest()
        for _ in range(50):
            check()
        finish()
        with pytest.raises(RuntimeError, match='already closed'):
            check()
    assert len(read_count) == 2


def test_lease_refuses_native_change_time_drift(binary, monkeypatch, read_count):
    now = simulated_lease(monkeypatch)
    with pytest.raises(RuntimeError, match='changed'):
        with music_binary.music_binary_guard(binary, cancelled=lambda: False) as (_, check, _):
            now[0] += 1
            check()
    assert len(read_count) == 1


def test_lease_refuses_path_identity_drift(binary, monkeypatch):
    simulated_lease(monkeypatch)
    original = jobs.regular_file
    alternate = binary.with_name('different.exe')
    alternate.write_bytes(binary.read_bytes())
    with pytest.raises(RuntimeError, match='changed'):
        with music_binary.music_binary_guard(binary, cancelled=lambda: False) as (_, check, _):
            monkeypatch.setattr(jobs, 'regular_file', lambda path: original(alternate))
            check()


def test_lease_refuses_final_digest_mismatch(binary, monkeypatch):
    simulated_lease(monkeypatch)
    with pytest.raises(RuntimeError, match='changed'):
        with music_binary.music_binary_guard(binary, cancelled=lambda: False) as (_, check, finish):
            monkeypatch.setattr(jobs, 'sha256_file', lambda *args, **kw: '0' * 64)
            check()  # native lease identity still matches the initial identity
            finish()  # full final byte verification must not be skipped


@pytest.mark.parametrize('leased', [False, True])
@pytest.mark.parametrize('at', ['entry', 'boundary', 'final'])
def test_cancelled_guard_never_permits_next_stage(binary, monkeypatch, read_count, leased, at):
    if leased:
        simulated_lease(monkeypatch)
    else:
        monkeypatch.setattr(music_binary, '_windows_lease_enabled', lambda: False)
    stopped = [at == 'entry']
    with pytest.raises(InterruptedError):
        with music_binary.music_binary_guard(binary, cancelled=lambda: stopped[0]) as (_, check, finish):
            stopped[0] = True
            (check if at == 'boundary' else finish)()
    assert len(read_count) == (0 if at == 'entry' else 1)


def test_lease_exit_failure_occurs_before_publication(binary, monkeypatch):
    simulated_lease(monkeypatch)
    original = jobs.verified_reader
    calls = []

    @contextmanager
    def reader(path, **kw):
        outer = not calls
        calls.append('open')
        with original(path, **kw) as stream:
            yield stream
        if outer:
            raise RuntimeError('lease exit identity changed')

    monkeypatch.setattr(jobs, 'verified_reader', reader)
    published = []
    with pytest.raises(RuntimeError, match='lease exit identity changed'):
        with music_binary.music_binary_guard(binary, cancelled=lambda: False) as (_, _, finish):
            finish()
            published.append(True)
    assert not published


def test_lease_refuses_missing_native_identity(binary, monkeypatch):
    simulated_lease(monkeypatch)
    monkeypatch.setattr(music_binary, 'stream_change_time', lambda stream: None)
    with pytest.raises(RuntimeError, match='no usable native identity'):
        with music_binary.music_binary_guard(binary, cancelled=lambda: False):
            pytest.fail('A lease without native identity must not permit execution')


@pytest.mark.skipif(os.name != 'nt', reason='Requires actual Windows sharing semantics')
def test_native_windows_guard_blocks_write_rename_and_allows_execute(tmp_path):
    from carr_library.audio.runtime import resolve_ffmpeg
    executable = resolve_ffmpeg()
    if not executable:
        pytest.skip('Requires installed local FFmpeg.')
    # Copy only to an isolated local test directory; never mutate the installation.
    binary = tmp_path / Path(executable).name
    shutil.copy2(executable, binary)
    replacement = tmp_path / 'replacement.exe'
    shutil.copy2(binary, replacement)
    with music_binary.music_binary_guard(binary, cancelled=lambda: False) as (_, check, finish):
        with pytest.raises(OSError):
            with binary.open('r+b'):
                pass
        with pytest.raises(OSError):
            os.replace(replacement, binary)
        check()
        subprocess.run([str(binary), '-version'], capture_output=True, check=True, timeout=15)
        check()
        finish()
    # The handle must be released, including the final checked close.
    with binary.open('r+b'):
        pass
    os.replace(replacement, binary)


def test_guard_requires_explicit_finish(binary, monkeypatch):
    monkeypatch.setattr(music_binary, '_windows_lease_enabled', lambda: False)
    with pytest.raises(RuntimeError, match='not finalized'):
        with music_binary.music_binary_guard(binary, cancelled=lambda: False) as (_, check, _):
            check()


@pytest.mark.skipif(os.name != 'nt', reason='Requires actual Windows sharing semantics')
def test_native_windows_existing_writer_is_rejected(binary):
    with binary.open('r+b'):
        with pytest.raises(OSError):
            with music_binary.music_binary_guard(binary, cancelled=lambda: False):
                pytest.fail('A concurrent writer must prevent opening the executable lease')
