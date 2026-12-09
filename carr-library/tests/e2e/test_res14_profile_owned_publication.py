"""Exercise real profile files, descriptor ownership and synthetic vault recovery."""
from contextlib import contextmanager
import errno
import os
import stat
from pathlib import Path

import pytest
from carr_library import providers as api
from carr_library.security import _files as trust_files


class MemoryVault:
    def __init__(self):
        self.values = {}

    def put(self, reference, binding, secret):
        self.values[reference, binding] = secret

    def delete(self, reference, binding):
        self.values.pop((reference, binding), None)


@pytest.fixture
def existing(tmp_path):
    vault = MemoryVault()
    store = api.ProfileStore(tmp_path / 'connections.json', vault)
    profile = store._save_locked(api.ProviderProfile('sample', 'Synthetic', 'openai-compatible',
        'https://example.com/v1', 'synthetic', ('llm',)), secret='synthetic-key-one')
    return store, profile, vault


def stage_for(store):
    stage, = store.path.parent.glob('.connections-*')
    return stage


def edit_same_size(path, before=None):
    before = path.stat() if before is None else before
    raw = path.read_bytes()
    changed = raw.replace(b'"model":"synthetic"', b'"model":"synthetix"')
    assert len(changed) == len(raw) and changed != raw
    path.write_bytes(changed)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    return changed


def test_failed_owned_stream_releases_descriptor_and_new_key(existing, monkeypatch):
    store, previous, vault = existing
    original = store.path.read_bytes()
    values = vault.values.copy()
    real = os.fdopen
    descriptors = []
    def fail(fd, mode, *args, **kwargs):
        if mode == 'wb':
            descriptors.append(fd)
            raise OSError(errno.EMFILE, 'synthetic-private-diagnostic')
        return real(fd, mode, *args, **kwargs)
    try:
        monkeypatch.setattr(os, 'fdopen', fail)
        with pytest.raises(api.ProviderError) as exc:
            store._save_locked(previous, secret='synthetic-key-two')
        assert 'synthetic-private-diagnostic' not in str(exc.value)
        assert len(descriptors) == 1
        with pytest.raises(OSError) as exc:
            os.fstat(descriptors[0])
        assert exc.value.errno == errno.EBADF
        assert store.path.read_bytes() == original
        assert vault.values == values
        assert not list(store.path.parent.glob('.connections-*'))
    finally:
        for fd in descriptors:
            try:
                os.close(fd)
            except OSError:
                pass


def test_foreign_stage_is_not_deleted_on_rejection(existing, monkeypatch):
    store, previous, vault = existing
    original = store.path.read_bytes()
    values = vault.values.copy()
    real = os.fdopen
    inserted = []
    @contextmanager
    def replace_after_close(fd, mode, *args, **kwargs):
        with real(fd, mode, *args, **kwargs) as stream:
            yield stream
        if mode == 'wb':
            stage = stage_for(store)
            replacement = stage.with_name('foreign.json')
            replacement.write_bytes(b'foreign synthetic evidence')
            os.replace(replacement, stage)
            inserted.append(stage)
    monkeypatch.setattr(os, 'fdopen', replace_after_close)
    with pytest.raises(api.ProviderError):
        store._save_locked(previous, secret='synthetic-key-two')
    assert len(inserted) == 1
    assert inserted[0].read_bytes() == b'foreign synthetic evidence'
    assert store.path.read_bytes() == original and vault.values == values


@pytest.mark.skipif(os.name != 'posix', reason='POSIX change-time identity probe')
def test_same_size_same_mtime_stage_mutation_after_read_is_rejected(existing, monkeypatch):
    store, previous, vault = existing
    original = store.path.read_bytes()
    values = vault.values.copy()
    real = trust_files.read_bytes
    changed = []
    def read(path, *args, **kwargs):
        raw = real(path, *args, **kwargs)
        path = Path(path)
        if path.name.startswith('.connections-') and not changed:
            changed.append(edit_same_size(path))
        return raw
    monkeypatch.setattr(trust_files, 'read_bytes', read)
    with pytest.raises(api.ProviderError):
        store._save_locked(previous, secret='synthetic-key-two')
    assert len(changed) == 1
    assert store.path.read_bytes() == original and vault.values == values
    assert not list(store.path.parent.glob('.connections-*'))


@pytest.mark.skipif(os.name != 'posix', reason='POSIX change-time identity probe')
def test_same_size_same_mtime_destination_mutation_is_not_overwritten(existing, monkeypatch):
    store, previous, vault = existing
    real = os.fsync
    values = vault.values.copy()
    changed = []
    def sync(fd):
        real(fd)
        if not changed and stat.S_ISREG(os.fstat(fd).st_mode):
            changed.append(edit_same_size(store.path))
    monkeypatch.setattr(os, 'fsync', sync)
    with pytest.raises(api.ProviderError):
        store._save_locked(previous, secret='synthetic-key-two')
    assert len(changed) == 1
    assert store.path.read_bytes() == changed[0] and vault.values == values
    assert not list(store.path.parent.glob('.connections-*'))


@pytest.mark.parametrize('operation', ['rotate', 'remove'])
def test_postcommit_directory_sync_failure_retains_recovery_credentials(existing, monkeypatch, operation):
    store, previous, vault = existing
    old = (previous.credential_ref, previous.credential_binding)
    calls = []
    def fail(parent):
        calls.append(parent)
        raise OSError('synthetic-private-diagnostic')
    monkeypatch.setattr(trust_files, 'sync_directory', fail)
    if operation == 'rotate':
        current = store._save_locked(previous, secret='synthetic-key-two')
        assert store.profiles() == (current,)
        assert vault.values[(current.credential_ref, current.credential_binding)] == 'synthetic-key-two'
    else:
        store._remove_locked(previous.id)
        assert store.profiles() == ()
    assert len(calls) == 1
    assert vault.values[old] == 'synthetic-key-one'
    assert store.warning and 'synthetic-private-diagnostic' not in store.warning
    assert b'synthetic-key' not in store.path.read_bytes()


def test_ambiguous_exception_after_replace_does_not_discard_referenced_key(existing, monkeypatch):
    store, previous, vault = existing
    real = os.replace
    calls = []
    def replace_then_fail(source, target):
        real(source, target)
        if Path(target) == store.path:
            calls.append(target)
            raise OSError('synthetic failure after replace')
    monkeypatch.setattr(os, 'replace', replace_then_fail)
    with pytest.raises(api.ProviderError):
        store._save_locked(previous, secret='synthetic-key-two')
    assert len(calls) == 1
    current, = store.profiles()
    assert current.credential_ref != previous.credential_ref
    assert vault.values[(current.credential_ref, current.credential_binding)] == 'synthetic-key-two'
    assert vault.values[(previous.credential_ref, previous.credential_binding)] == 'synthetic-key-one'
    assert store.warning and 'synthetic failure' not in store.warning


def test_uncertain_profile_read_after_failure_keeps_new_key_for_review(existing, monkeypatch):
    store, previous, vault = existing
    read = store.profiles
    first = True
    def profiles():
        nonlocal first
        if first:
            first = False
            return read()
        raise api.ProviderError('synthetic private data')
    def fail(*args):
        raise OSError('synthetic failure')
    monkeypatch.setattr(store, 'profiles', profiles)
    monkeypatch.setattr(api, '_atomic_json', fail)
    with pytest.raises(OSError):
        store._save_locked(previous, secret='synthetic-key-two')
    assert len(vault.values) == 2
    assert 'synthetic private data' not in store.warning and store.warning
    assert read() == (previous,)
