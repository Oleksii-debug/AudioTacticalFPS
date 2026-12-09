"""Missing local runtime and Stop must not admit a processor or derived work."""
from contextlib import contextmanager
from hashlib import sha256
import os
from threading import Event

import pytest

from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioUnavailable


@pytest.fixture(params=['ffmpeg', 'ffmpeg.exe'])
def runtime(tmp_path, monkeypatch, request):
    binary = tmp_path / request.param
    probe = tmp_path / ('ffprobe.exe' if binary.suffix else 'ffprobe')
    binary.write_bytes(b'local processor test bytes')
    probe.write_bytes(b'local companion test bytes')
    monkeypatch.setattr(worker, 'resolve_ffmpeg', lambda selected: binary)
    return binary, probe


def test_missing_runtime(monkeypatch):
    monkeypatch.setattr(worker, 'resolve_ffmpeg', lambda selected: None)
    with pytest.raises(AudioUnavailable, match='FFmpeg.*FFprobe'):
        with worker.processors():
            pytest.fail('A missing runtime was admitted.')


def test_missing_companion(runtime):
    binary, probe = runtime
    probe.unlink()
    with pytest.raises(AudioUnavailable, match='companion FFprobe'):
        with worker.processors():
            pytest.fail('An incomplete runtime was admitted.')
    assert binary.read_bytes() == b'local processor test bytes'


def test_stop_before_resolving(monkeypatch):
    monkeypatch.setattr(worker, 'resolve_ffmpeg',
                        lambda selected: pytest.fail('Stopped operation resolved a runtime.'))
    with pytest.raises(InterruptedError):
        with worker.processors(cancelled=lambda: True):
            pytest.fail('Stopped operation was admitted.')


@pytest.mark.parametrize('missing', [False, True])
def test_stop_during_resolving(runtime, monkeypatch, missing):
    stopped = Event()
    def resolve(selected):
        stopped.set()
        return None if missing else runtime[0]
    monkeypatch.setattr(worker, 'resolve_ffmpeg', resolve)
    monkeypatch.setattr(worker, 'local_path',
                        lambda *a, **k: pytest.fail('Stopped operation inspected a path.'))
    with pytest.raises(InterruptedError):
        with worker.processors(cancelled=stopped.is_set):
            pytest.fail('Stopped operation was admitted.')


@pytest.mark.parametrize('boundary', ['binary-path', 'probe-path', 'first-hash', 'last-hash', 'reader-exit'])
def test_stop_at_actual_boundary(runtime, monkeypatch, boundary):
    stopped = Event()
    path, digest, reader = worker.local_path, worker.stream_hash, worker.verified_reader
    paths, hashes, opened, closed = [], [], [], []
    def observed_path(*args, **kwargs):
        value = path(*args, **kwargs)
        paths.append(value)
        if boundary == ('binary-path' if len(paths) == 1 else 'probe-path'):
            stopped.set()
        return value
    def observed_hash(*args, **kwargs):
        value = digest(*args, **kwargs)
        hashes.append(value)
        if boundary == ('first-hash' if len(hashes) == 1 else 'last-hash'):
            stopped.set()
        return value
    @contextmanager
    def observed_reader(*args, **kwargs):
        with reader(*args, **kwargs) as stream:
            opened.append(stream)
            yield stream
        closed.append(stream)
        if boundary == 'reader-exit':
            stopped.set()
    monkeypatch.setattr(worker, 'local_path', observed_path)
    monkeypatch.setattr(worker, 'stream_hash', observed_hash)
    monkeypatch.setattr(worker, 'verified_reader', observed_reader)
    admitted = []
    with pytest.raises(InterruptedError):
        with worker.processors(cancelled=stopped.is_set):
            admitted.append(True)
    assert admitted == ([True] if boundary == 'reader-exit' else [])
    assert len(paths) == (1 if boundary == 'binary-path' else 2)
    assert len(hashes) == {'binary-path': 0, 'probe-path': 0, 'first-hash': 1,
                           'last-hash': 2, 'reader-exit': 2}[boundary]
    assert len(opened) == len(hashes)
    assert all(stream.closed for stream in opened)
    assert runtime[0].read_bytes() == b'local processor test bytes'
    assert runtime[1].read_bytes() == b'local companion test bytes'


def test_exact_identity_preserved(runtime):
    expected = tuple(sha256(path.read_bytes()).hexdigest() for path in runtime)
    with worker.processors(expected=expected) as (binary, probe, digests):
        assert (binary, probe) == tuple(path.resolve() for path in runtime)
        assert digests == expected
    with pytest.raises(ValueError, match='processor changed'):
        with worker.processors(expected=('0' * 64, expected[1])):
            pytest.fail('Mismatched runtime was admitted.')


def test_denied_companion_is_not_missing(runtime, monkeypatch):
    actual = worker.local_path
    def denied(path, **kwargs):
        if path == runtime[1]:
            raise PermissionError('synthetic denied companion')
        return actual(path, **kwargs)
    monkeypatch.setattr(worker, 'local_path', denied)
    with pytest.raises(PermissionError, match='denied companion'):
        with worker.processors():
            pytest.fail('Denied runtime was admitted.')


def test_linked_companion_is_not_missing(runtime):
    binary, probe = runtime
    probe.unlink()
    os.link(binary, probe)
    with pytest.raises(ValueError, match='without links'):
        with worker.processors():
            pytest.fail('Aliased runtime was admitted.')
    assert binary.read_bytes() == probe.read_bytes()
