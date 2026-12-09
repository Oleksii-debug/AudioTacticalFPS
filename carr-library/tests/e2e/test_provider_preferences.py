"""Real saved selections, exact task modes and inert portable restoration.

All transports are controlled test doubles; no real service or credential.
"""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from unittest.mock import Mock

import pytest

from carr_library import provider_preferences as preferences
from carr_library.provider_preferences import ProviderPreferences, decode_preferences, validate_mode
from carr_library.providers import ProfileStore, ProviderError, ProviderProfile, ProviderRequest, _digest
from carr_library.ui.api_connections import ConnectionsController


class Vault:
    def __init__(self):
        self.values = {}
        self.reads = 0

    def put(self, reference, binding, secret):
        self.values[reference, binding] = secret

    def get(self, reference, binding):
        self.reads += 1
        return self.values[reference, binding]

    def delete(self, reference, binding):
        self.values.pop((reference, binding), None)


def local(identity='first', *, name='Selected local model'):
    return ProviderProfile(identity, name, 'openai-compatible', 'http://127.0.0.1:8080/v1',
                           'chosen-model', ('llm',), local=True)


def remote():
    return ProviderProfile('remote', 'Explicit external account', 'openai-compatible',
                           'https://example.com/v1', 'chosen-model', ('llm',))


@pytest.fixture
def saved(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    store = ProfileStore(root / 'api-connections.json')
    first, second = store.save(local()), store.save(local('second', name='Second account'))
    return root, store, first, second, ProviderPreferences(root)


def test_fresh_defaults_do_not_create_profile_ledger_or_credential_files(tmp_path):
    state = ProviderPreferences(tmp_path)
    assert state.effective() == {'mode': 'LOCAL_ONLY', 'defaults': {}, 'restored_inactive': False}
    assert state.get_default('llm') is None
    assert list(tmp_path.iterdir()) == []


def test_exact_default_roundtrip_and_per_task_override_do_not_mutate_saved_choice(saved):
    root, _, first, second, state = saved
    state.set_default('llm', first)
    before = state.path.read_bytes()
    assert ProviderPreferences(root).selection('llm') == (first, 'LOCAL_ONLY')
    assert state.selection('llm', profile=second, mode='HYBRID') == (second, 'HYBRID')
    assert state.path.read_bytes() == before
    assert state.get_default('llm') == first
    assert not (root / 'api-operations.sqlite').exists()


@pytest.mark.parametrize('change', ['rename', 'model', 'remove'])
def test_changed_or_removed_default_refuses_without_fallback(saved, change):
    _, store, first, second, state = saved
    state.set_default('llm', first)
    if change == 'remove':
        store.remove(first.id)
    else:
        store.save(replace(first, **({'name': 'Changed account'} if change == 'rename' else {'model': 'different'})))
    before = state.path.read_bytes()
    with pytest.raises(ProviderError, match='changed or was removed'):
        state.selection('llm')
    assert state.path.read_bytes() == before
    assert state.selection('llm', profile=second) == (second, 'LOCAL_ONLY')


def test_removed_explicit_override_is_not_replaced_by_default(saved):
    _, store, first, second, state = saved
    state.set_default('llm', first)
    store.remove(second.id)
    with pytest.raises(ProviderError, match='changed or was removed'):
        state.selection('llm', profile=second)


def test_stale_dialog_cannot_replace_newer_default(saved):
    _, _, first, second, state = saved
    initial = _digest(state.read())
    state.set_default('llm', first)
    before = state.path.read_bytes()
    with pytest.raises(ProviderError, match='while the dialog was open'):
        state.save(mode='HYBRID', defaults={'llm': {'profile_id': second.id,
                   'profile_fingerprint': second.fingerprint}}, expected=initial)
    assert state.path.read_bytes() == before


def test_changed_profile_between_review_and_publication_is_refused(saved):
    _, store, first, _, state = saved
    snapshot = _digest(state.read())
    store.save(replace(first, model='changed-after-review'))
    with pytest.raises(ProviderError, match='changed or was removed'):
        state.save(mode='LOCAL_ONLY', defaults={'llm': {'profile_id': first.id,
                   'profile_fingerprint': first.fingerprint}}, expected=snapshot)
    assert not state.path.exists()


def test_atomic_write_failure_retains_original_preferences(saved, monkeypatch):
    _, _, first, second, state = saved
    state.set_default('llm', first)
    before = state.path.read_bytes()
    monkeypatch.setattr(preferences, '_atomic_json', Mock(side_effect=OSError('controlled full disk')))
    with pytest.raises(OSError, match='full disk'):
        state.set_default('llm', second)
    assert state.path.read_bytes() == before


@pytest.mark.parametrize('change', [
    lambda v: v.update(version=True), lambda v: v.update(mode='AUTO'),
    lambda v: v.update(secret='never permitted'), lambda v: v.update(root_scope='wrong'),
    lambda v: v.update(defaults={'unknown': {}}),
    lambda v: v.update(defaults={'llm': {'profile_id': 'a', 'profile_fingerprint': '0' * 64, 'secret': 'x'}}),
    lambda v: v.update(defaults={'llm': {'profile_id': '../other', 'profile_fingerprint': '0' * 64}}),
])
def test_malformed_or_secret_bearing_defaults_never_activate(saved, change):
    _, _, _, _, state = saved
    value = state.read()
    change(value)
    raw = json.dumps(value).encode()
    state.path.write_bytes(raw)
    with pytest.raises(ProviderError):
        state.effective()
    assert state.path.read_bytes() == raw


@pytest.mark.parametrize('raw', [b'{}', b'[]', b'null', b'{"version":1,"version":1}', b' ' * 16385])
def test_strict_decoder_rejects_duplicate_or_oversized_input(raw):
    with pytest.raises(ProviderError):
        decode_preferences(raw)


def test_linked_preferences_are_not_followed_or_overwritten(saved):
    root, _, first, _, state = saved
    state.set_default('llm', first)
    alias = root.parent / 'alias.json'
    os.link(state.path, alias)
    before = alias.read_bytes()
    with pytest.raises((ProviderError, OSError, ValueError)):
        state.set_default('llm', None)
    assert alias.read_bytes() == before and state.path.read_bytes() == before


@pytest.mark.parametrize('mode', ['APPROVED_REMOTE', 'HYBRID'])
def test_copied_preferences_are_inspectable_but_inactive(saved, mode):
    root, _, first, _, state = saved
    state.set_default('llm', first, mode=mode)
    copied = root.parent / 'copied'
    shutil.copytree(root, copied)
    restored = ProviderPreferences(copied)
    raw = state.path.read_bytes()
    assert restored.path.read_bytes() == raw
    assert restored.effective() == {'mode': 'LOCAL_ONLY', 'defaults': {}, 'restored_inactive': True}
    assert restored.get_default('llm') is None
    assert restored.path.read_bytes() == raw
    restored.set_default('llm', first)
    assert restored.effective()['restored_inactive'] is False
    assert restored.selection('llm') == (first, 'LOCAL_ONLY')


@pytest.mark.parametrize(('profile', 'mode', 'allowed'), [
    (local(), 'LOCAL_ONLY', True), (local(), 'HYBRID', True), (local(), 'APPROVED_REMOTE', False),
    (remote(), 'LOCAL_ONLY', False), (remote(), 'HYBRID', True), (remote(), 'APPROVED_REMOTE', True),
    (remote(), 'AUTO', False), (remote(), None, False),
])
def test_modes_never_substitute_a_different_route(profile, mode, allowed):
    if allowed:
        assert validate_mode(profile, mode) == mode
    else:
        with pytest.raises(ProviderError):
            validate_mode(profile, mode)


def test_local_only_blocks_remote_before_vault_ledger_or_output_creation(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    vault, transport = Vault(), Mock()
    controller = ConnectionsController(root, vault=vault, transport=transport)
    with pytest.raises(ProviderError, match='LOCAL ONLY'):
        controller.run(remote(), ProviderRequest('llm', 'Public synthetic sentence'), tmp_path / 'result.txt',
                       approved=True, estimate_micros=1, mode='LOCAL_ONLY')
    assert vault.reads == 0 and not transport.mock_calls
    assert list(root.iterdir()) == [] and not (tmp_path / 'result.txt').exists()


@pytest.mark.parametrize('mode', ['APPROVED_REMOTE', 'HYBRID'])
def test_explicit_mode_sends_only_selected_reviewed_task(tmp_path, mode):
    root = tmp_path / 'library'
    root.mkdir()
    vault = Vault()
    transport = Mock()
    transport.post.return_value = b'{"choices":[{"message":{"content":"Controlled accepted response"}}]}'
    controller = ConnectionsController(root, vault=vault, transport=transport)
    selected = controller.store.save(remote(), secret='synthetic-key-not-real')
    outcome = controller.run(selected, ProviderRequest('llm', 'Public synthetic sentence'), tmp_path / 'result.txt',
                             approved=True, estimate_micros=1, mode=mode)
    assert outcome['mode'] == mode and outcome['billed_cost'] == 'unknown'
    assert vault.reads == 1 and transport.post.call_count == 1
    assert transport.post.call_args.args[0] == selected
    assert (tmp_path / 'result.txt').read_text() == 'Controlled accepted response'
    assert not (root / preferences.PREFERENCES_FILE).exists()


def test_complete_backup_keeps_preferences_bytes_but_restores_no_authority(tmp_path):
    from carr_library.application import LibraryApp
    from carr_library.keybindings import Command, KeybindingStore
    from carr_library.library_backup import create_backup, restore_backup, verify_backup
    app = LibraryApp(tmp_path / 'source')
    workspace = app.create_workspace('Source')
    app.add_text(workspace, 'Original', 'An immutable public synthetic original.')
    profile = ProfileStore(app.root / 'api-connections.json').save(local())
    state = ProviderPreferences(app.root)
    state.set_default('llm', profile, mode='HYBRID')
    KeybindingStore(app.root).save((Command('Library/Backup', 'Back up libraries', 'Ctrl+F8'),),
                                  {'Library/Backup': 'Ctrl+Shift+F8'})
    before = state.path.read_bytes()
    snapshot = tmp_path / 'snapshot'
    digest = create_backup(app, snapshot)
    verify_backup(snapshot, digest)
    restored_root = restore_backup(snapshot, tmp_path / 'restored', digest)
    restored = ProviderPreferences(restored_root)
    assert restored.path.read_bytes() == before
    assert restored.effective() == {'mode': 'LOCAL_ONLY', 'defaults': {}, 'restored_inactive': True}
    assert KeybindingStore(restored_root).load() == {'Library/Backup': 'Ctrl+Shift+F8'}
    assert not (restored_root / 'api-operations.sqlite').exists()
    assert not (restored_root / 'api-connections.json').exists()
    assert sha256(state.path.read_bytes()).digest() == sha256(before).digest()
