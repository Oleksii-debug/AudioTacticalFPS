"""Bind TUF-validated local target bytes to the issued package receipt.

The metadata/updater fixtures are synthetic; target files and publication are
real. Actual TUF signature/expiry tests belong to the separate signed suite.
"""
from hashlib import sha256
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.audio import jobs
from carr_library.security import updates
from carr_library.security._files import TrustError


PAYLOAD = b'approved update bytes'


def mutate(path, change):
    if change in ('replace', 'same-replacement'):
        replacement = path.with_suffix('.replacement')
        replacement.write_bytes(PAYLOAD if change == 'same-replacement' else b'x' * len(PAYLOAD))
        os.replace(replacement, path)
    elif change in ('overwrite', 'restore-mtime'):
        before = path.stat()
        path.write_bytes(b'x' * len(PAYLOAD))
        if change == 'restore-mtime':
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    elif change == 'grow':
        with path.open('ab') as stream:
            stream.write(b'x')
    elif change == 'truncate':
        path.write_bytes(b'x')
    elif change == 'unlink':
        path.unlink()
    elif change == 'link':
        os.link(path, path.with_suffix('.alias'))
    else:
        raise AssertionError(change)


@pytest.fixture
def client(tmp_path, monkeypatch):
    cache = tmp_path / 'cache'
    instance = object.__new__(updates.LocalRepositoryClient)
    instance.cache = cache
    instance.downloads = cache / 'downloads'
    instance.downloads.mkdir(parents=True)
    instance.policy = object()
    release = updates.Release('carr', 'stable', '2', 2, '0' * 40, 1,
                              'release.zip', len(PAYLOAD), sha256(PAYLOAD).hexdigest(), '')
    destination = instance.downloads / (release.sha256 + '.zip')
    state = SimpleNamespace(cache_hook=None, stage_hook=None, candidate=None,
                            cached_calls=0, cancelled=False)

    def verify(stream):
        stream.seek(0)
        assert stream.read() == PAYLOAD
        if state.stage_hook:
            state.stage_hook(state.candidate)

    info = SimpleNamespace(verify_length_and_hashes=verify)

    def cached(info, name):
        state.cached_calls += 1
        path = Path(name)
        valid = path.read_bytes() == PAYLOAD
        if valid and state.cache_hook:
            state.cache_hook(path)
        return valid

    def download(info, name):
        state.candidate = Path(name)
        state.candidate.write_bytes(PAYLOAD)

    updater = SimpleNamespace(refresh=lambda: None, get_targetinfo=lambda name: info,
                              find_cached_target=cached, download_target=download)
    monkeypatch.setattr(instance, '_updater', lambda repo, cancelled: updater)
    monkeypatch.setattr(updates, '_release', lambda info, policy: release)

    def run():
        return instance.download(tmp_path / 'repo', 'release.zip',
                                 reviewed_sha256=release.sha256,
                                 cancelled=lambda: state.cancelled)

    return state, destination, run


@pytest.mark.parametrize('change', ['replace', 'same-replacement', 'overwrite', 'restore-mtime', 'grow', 'truncate', 'unlink', 'link'])
def test_cached_identity_after_tuf_verification(client, change):
    state, destination, run = client
    destination.write_bytes(PAYLOAD)
    attempted, denied = [], []
    def cache_hook(path):
        attempted.append(path)
        try:
            mutate(path, change)
        except PermissionError as error:
            # Windows may protect an open entry before the integrity checks
            # can observe a substitution. Require that real refusal to escape
            # without a receipt, preserve the approved bytes and allow retry.
            assert os.name == 'nt'
            assert path.read_bytes() == PAYLOAD
            denied.append(error)
            raise
    state.cache_hook = cache_hook
    with pytest.raises((TrustError, PermissionError)) as raised:
        run()
    assert attempted == [destination]
    assert state.cached_calls == 1
    if denied:
        assert raised.value is denied[0]
        state.cache_hook = None
        assert run().path == destination
        assert destination.read_bytes() == PAYLOAD
    else:
        assert isinstance(raised.value, TrustError)


def test_cached_length_gate_precedes_tuf(client):
    state, destination, run = client
    destination.write_bytes(PAYLOAD + b'extra')
    with pytest.raises(TrustError):
        run()
    assert state.cached_calls == 0


@pytest.mark.parametrize('change', ['replace', 'same-replacement', 'overwrite', 'restore-mtime', 'grow', 'truncate'])
def test_stage_identity_after_tuf_verification(client, change):
    state, destination, run = client
    attempted, denied = [], []
    def stage_hook(path):
        attempted.append(path)
        try:
            mutate(path, change)
        except PermissionError as error:
            assert os.name == 'nt'
            assert path.read_bytes() == PAYLOAD
            denied.append(error)
            raise
    state.stage_hook = stage_hook
    with pytest.raises((TrustError, PermissionError)) as raised:
        run()
    assert attempted == [state.candidate]
    if denied:
        assert raised.value is denied[0]
    else:
        assert isinstance(raised.value, TrustError)
    assert not destination.exists()
    assert not list(destination.parent.glob('.download-*'))
    if denied:
        state.stage_hook = None
        assert run().path == destination
        assert destination.read_bytes() == PAYLOAD
        assert not list(destination.parent.glob('.download-*'))


@pytest.mark.parametrize('timestamps_visible', [True, False])
def test_publication_final_flush_does_not_admit_substituted_stage(client, monkeypatch, timestamps_visible):
    state, destination, run = client
    if not timestamps_visible:
        # Simulate the weak/coarse/deferred timestamp observations that can
        # occur on Windows while a writable descriptor is open. Do not mask
        # inode, size, mode, or link-count changes; signed bytes must decide.
        def stable_identity(info):
            return info.st_dev, info.st_ino, info.st_size, info.st_mode, info.st_nlink
        monkeypatch.setattr(updates, '_target_stamp', lambda info: (stable_identity(info), None))
        monkeypatch.setattr(jobs, '_replacement_identity', stable_identity)
    original = os.fsync
    count = 0
    def fsync(fd):
        nonlocal count
        result = original(fd)
        if state.candidate is not None and state.candidate.exists():
            info = state.candidate.stat()
            opened = os.fstat(fd)
            if (info.st_dev, info.st_ino) == (opened.st_dev, opened.st_ino):
                count += 1
                if count == 2:
                    mutate(state.candidate, 'overwrite')
        return result
    monkeypatch.setattr(os, 'fsync', fsync)
    with pytest.raises(TrustError):
        run()
    assert count == 2
    assert not destination.exists()
    assert not list(destination.parent.glob('.download-*'))
    # The rejected candidate must not poison the content-addressed cache.
    monkeypatch.setattr(os, 'fsync', original)
    run()
    assert destination.read_bytes() == PAYLOAD
    assert not list(destination.parent.glob('.download-*'))


@pytest.mark.parametrize('fault', ['integrity', 'trust', 'cancel', 'destination-exists'])
def test_publication_error_boundary_retains_cleanup_and_retry(client, monkeypatch, fault):
    state, destination, run = client
    error = {
        'integrity': ValueError('Synthetic publication identity failure.'),
        'trust': TrustError('Synthetic trust rejection.'),
        'cancel': updates.UpdateCancelled('Synthetic update cancellation.'),
        'destination-exists': FileExistsError('Synthetic destination reservation.'),
    }[fault]

    def failed_publish(*args, **kwargs):
        raise error

    with monkeypatch.context() as patch:
        patch.setattr(jobs, 'publish_noreplace', failed_publish)
        with pytest.raises(TrustError if fault == 'integrity' else type(error)) as raised:
            run()
    if fault == 'integrity':
        assert raised.value.__cause__ is error
    else:
        assert raised.value is error
    assert not destination.exists()
    assert not list(destination.parent.glob('.download-*'))
    assert run().path == destination
    assert destination.read_bytes() == PAYLOAD


def test_no_receipt_for_changed_published_bytes(client, monkeypatch):
    state, destination, run = client
    real = jobs.publish_noreplace
    def publish(source, target, **kwargs):
        real(source, target, **kwargs)
        mutate(target, 'overwrite')
    monkeypatch.setattr(jobs, 'publish_noreplace', publish)
    with pytest.raises(TrustError):
        run()
    assert destination.read_bytes() != PAYLOAD


def test_normal_publication_and_reuse(client):
    state, destination, run = client
    assert run().path == destination
    assert destination.read_bytes() == PAYLOAD
    assert run().path == destination
    assert state.cached_calls == 1


def test_cancel_after_cache_verification(client):
    state, destination, run = client
    destination.write_bytes(PAYLOAD)
    def cancel(path):
        state.cancelled = True
    state.cache_hook = cancel
    with pytest.raises(updates.UpdateCancelled):
        run()
    assert destination.read_bytes() == PAYLOAD


def test_late_cancel_after_commit_preserves_receipt(client, monkeypatch):
    state, destination, run = client
    real = jobs.publish_noreplace
    def publish(source, target, **kwargs):
        real(source, target, **kwargs)
        state.cancelled = True
    monkeypatch.setattr(jobs, 'publish_noreplace', publish)
    assert run().path == destination
    assert destination.read_bytes() == PAYLOAD


@pytest.mark.parametrize('cached', [False, True])
def test_failed_target_stream_creation_releases_descriptor(client, monkeypatch, cached):
    import errno
    state, destination, run = client
    if cached:
        destination.write_bytes(PAYLOAD)
    real_fdopen = os.fdopen
    descriptors = []
    def fail(fd, mode, *args, **kwargs):
        if mode == ('rb' if cached else 'r+b'):
            descriptors.append(fd)
            raise OSError(errno.EMFILE, 'synthetic target-stream failure')
        return real_fdopen(fd, mode, *args, **kwargs)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(os, 'fdopen', fail)
            with pytest.raises(OSError, match='synthetic target-stream'):
                run()
        assert len(descriptors) == 1
        with pytest.raises(OSError) as exc:
            os.fstat(descriptors[0])
        assert exc.value.errno == errno.EBADF
        assert destination.exists() == cached
        assert not list(destination.parent.glob('.download-*'))
        assert run().path == destination
        assert destination.read_bytes() == PAYLOAD
    finally:
        for fd in descriptors:
            try:
                os.close(fd)
            except OSError:
                pass
