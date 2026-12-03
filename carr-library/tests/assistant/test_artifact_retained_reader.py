"""Artifact byte budgets and digests belong to one retained file snapshot."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from carr_library import native_file_metadata
from carr_library.assistant.models import Scope
from carr_library.assistant.service import AssistantService
from carr_library.audio import jobs


WRITER = '''
import json, os, pathlib, sys
path = pathlib.Path(sys.argv[1])
kind = sys.argv[2]
before = path.stat()
replacement = path.with_name(path.name + '.replacement')
try:
    if kind == 'replace':
        replacement.write_bytes(b'4321')
        os.replace(replacement, path)
    else:
        with path.open('r+b') as stream:
            if kind == 'grow':
                stream.seek(0, 2)
                stream.write(b'x')
            else:
                stream.write(b'4321')
            stream.flush()
            os.fsync(stream.fileno())
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
except OSError as exc:
    print(json.dumps({'outcome': 'blocked', 'errno': exc.errno,
                      'winerror': getattr(exc, 'winerror', None)}))
else:
    print(json.dumps({'outcome': 'written'}))
finally:
    if replacement.exists():
        replacement.unlink()
'''


def write_from_child(path, kind='overwrite'):
    result = subprocess.run([sys.executable, '-I', '-B', '-c', WRITER, str(path), kind],
                            capture_output=True, text=True, timeout=15, check=True)
    assert not result.stderr, result.stderr
    return json.loads(result.stdout)


@pytest.fixture
def prepared(tmp_path):
    private, output = tmp_path / 'private', tmp_path / 'output'
    private.mkdir()
    output.mkdir()
    path = output / 'result.wav'
    path.write_bytes(b'1234')
    service = AssistantService.__new__(AssistantService)
    service.app = SimpleNamespace(root=private)
    return service, Scope(output_root=output, max_bytes=4), path


@pytest.mark.parametrize('phase,mutation', [
    ('before_hash', 'overwrite'),
    ('after_hash', 'overwrite'),
    ('after_hash', 'grow'),
    ('after_hash', 'replace'),
])
def test_real_child_cannot_invalidate_budget_or_digest(prepared, monkeypatch, phase, mutation):
    service, scope, path = prepared
    attempts = []
    real_hash = jobs.sha256_file

    def hash_with_writer(candidate, **kwargs):
        assert Path(candidate) == path
        if phase == 'before_hash':
            attempts.append(write_from_child(path, mutation))
        digest = real_hash(candidate, **kwargs)
        if phase == 'after_hash':
            attempts.append(write_from_child(path, mutation))
        return digest

    with monkeypatch.context() as patch:
        if os.name != 'nt' and phase == 'before_hash':
            # Use actual inode ChangeTime for the retained handle while ordinary
            # stats model Windows's creation time. No fake file I/O or digest.
            patch.setattr(jobs, 'identity_timestamp_ns', lambda info: 0)
            patch.setattr(native_file_metadata, 'stream_change_time',
                          lambda stream: os.fstat(stream.fileno()).st_ctime_ns)
        patch.setattr(jobs, 'sha256_file', hash_with_writer)
        if os.name == 'nt':
            records = service._artifacts({'artifacts': [str(path)]}, scope, lambda: False)
            assert records == [{'path': str(path), 'size': 4,
                                'sha256': hashlib.sha256(b'1234').hexdigest()}]
            assert len(attempts) == 1
            assert attempts[0]['outcome'] == 'blocked'
            assert attempts[0]['errno'] == 13
            if mutation == 'replace':
                assert attempts[0]['winerror'] in (5, 32)
            else:
                # Path.open uses the Windows CRT and exposes errno without a
                # Win32 error code; os.replace above reports the native code.
                assert attempts[0]['winerror'] is None
            assert path.read_bytes() == b'1234'
        else:
            with pytest.raises(RuntimeError, match='changed'):
                service._artifacts({'artifacts': [str(path)]}, scope, lambda: False)
            assert attempts == [{'outcome': 'written'}]
            assert path.read_bytes() != b'1234'

    # A verification error or a successful receipt never leaks the native lock.
    assert write_from_child(path, mutation) == {'outcome': 'written'}
    path.write_bytes(b'1234')
    assert service._artifacts({'artifacts': [str(path)]}, scope, lambda: False)[0]['size'] == 4


def test_cancellation_releases_the_artifact_reader(prepared, monkeypatch):
    service, scope, path = prepared
    cancelled = [False]
    real_hash = jobs.sha256_file

    def cancel_after_hash(candidate, **kwargs):
        checksum = real_hash(candidate, **kwargs)
        cancelled[0] = True
        return checksum

    monkeypatch.setattr(jobs, 'sha256_file', cancel_after_hash)
    with pytest.raises(InterruptedError, match='stopped'):
        service._artifacts({'artifacts': [str(path)]}, scope, lambda: cancelled[0])
    assert path.read_bytes() == b'1234'
    assert write_from_child(path) == {'outcome': 'written'}


def test_rejected_byte_budget_releases_reader_without_hashing(prepared, monkeypatch):
    service, _, path = prepared

    def unexpected_hash(*args, **kwargs):
        raise AssertionError('The over-budget file must not be hashed.')

    monkeypatch.setattr(jobs, 'sha256_file', unexpected_hash)
    with pytest.raises(ValueError, match='byte budget'):
        service._artifacts({'artifacts': [str(path)]},
                           Scope(output_root=path.parent, max_bytes=3), lambda: False)
    assert path.read_bytes() == b'1234'
    assert write_from_child(path) == {'outcome': 'written'}
