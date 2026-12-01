"""Synthetic profile publication and credential compensation under an existing writer lock."""
from contextlib import contextmanager
import os

import pytest
from carr_library import providers as api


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


def check_no_stage(store):
    assert list(store.path.parent.glob('.connections-*')) == []


@pytest.mark.parametrize('kind', ['overwrite', 'append', 'replace'])
def test_stage_mutation_blocks_credential_rotation(existing, monkeypatch, kind):
    store, previous, vault = existing
    original = store.path.read_bytes()
    values = vault.values.copy()
    original_fdopen = os.fdopen
    triggered = False
    foreign_bytes = []
    @contextmanager
    def mutate_after_close(fd, mode, *args, **kwargs):
        nonlocal triggered
        with original_fdopen(fd, mode, *args, **kwargs) as stream:
            yield stream
        if mode != 'wb':
            return
        stage = stage_for(store)
        triggered = True
        if kind == 'overwrite':
            stage.write_bytes(b'{"version":1,"profiles":[]}')
        elif kind == 'append':
            with stage.open('ab') as stream:
                stream.write(b' ')
        else:
            replacement = stage.with_name('replacement.json')
            foreign_bytes.append(stage.read_bytes())
            replacement.write_bytes(foreign_bytes[0])
            os.replace(replacement, stage)
    monkeypatch.setattr(api.os, 'fdopen', mutate_after_close)
    with pytest.raises(api.ProviderError):
        store._save_locked(previous, secret='synthetic-key-two')
    assert triggered
    assert store.path.read_bytes() == original
    assert store.profiles() == (previous,)
    assert vault.values == values
    if kind == 'replace':
        assert stage_for(store).read_bytes() == foreign_bytes[0]
    else:
        check_no_stage(store)


def test_delete_rejects_replaced_destination_before_vault_cleanup(existing, monkeypatch):
    store, previous, vault = existing
    values = vault.values.copy()
    original = store.path.read_bytes()
    sync = os.fsync
    triggered = False
    def mutate(fd):
        nonlocal triggered
        sync(fd)
        replacement = store.path.with_name('replacement.json')
        replacement.write_bytes(original)
        os.replace(replacement, store.path)
        triggered = True
    monkeypatch.setattr(api.os, 'fsync', mutate)
    with pytest.raises(api.ProviderError):
        store._remove_locked(previous.id)
    assert triggered
    assert store.path.read_bytes() == original
    assert vault.values == values
    check_no_stage(store)


def test_new_destination_appearing_during_write_is_preserved(tmp_path, monkeypatch):
    path = tmp_path / 'connections.json'
    sync = os.fsync
    marker = b'{"version":1,"profiles":[]}\n'
    def mutate(fd):
        sync(fd)
        path.write_bytes(marker)
    monkeypatch.setattr(api.os, 'fsync', mutate)
    with pytest.raises(api.ProviderError):
        api._atomic_json(path, {'version': 1, 'profiles': []})
    assert path.read_bytes() == marker
    assert list(tmp_path.glob('.connections-*')) == []


def test_disk_failure_keeps_previous_profile_and_redacts_error(existing, monkeypatch):
    store, previous, vault = existing
    values = vault.values.copy()
    def fail(_):
        raise OSError('synthetic-private-marker')
    monkeypatch.setattr(api.os, 'fsync', fail)
    with pytest.raises(api.ProviderError) as error:
        store._save_locked(previous, secret='synthetic-key-two')
    assert 'synthetic-private-marker' not in str(error.value)
    assert error.value.__cause__ is None
    assert store.profiles() == (previous,)
    assert vault.values == values
    check_no_stage(store)


def test_successful_rotation_and_remove_preserve_committed_vault_binding(existing):
    store, previous, vault = existing
    current = store._save_locked(previous, secret='synthetic-key-two')
    assert current.credential_ref != previous.credential_ref
    assert store.profiles() == (current,)
    assert vault.values == {(current.credential_ref, current.credential_binding): 'synthetic-key-two'}
    assert b'synthetic-key-two' not in store.path.read_bytes()
    store._remove_locked(current.id)
    assert store.profiles() == ()
    assert vault.values == {}
    check_no_stage(store)
