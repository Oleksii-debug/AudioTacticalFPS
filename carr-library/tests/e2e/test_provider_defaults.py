"""Real saved preferences, profile changes and task authority boundaries."""
from dataclasses import replace
import json

import pytest

from carr_library.provider_defaults import ProviderDefaults, SCHEMA, STALE_DEFAULT, STALE_OVERRIDE
from carr_library.providers import ProfileStore, ProviderError, ProviderProfile, ProviderRequest
from carr_library.ui.api_connections import ConnectionsController


@pytest.fixture
def accounts(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    store = ProfileStore(root / 'api-connections.json')
    first = ProviderProfile('account-a', 'Account A', 'openai-compatible',
                            'http://127.0.0.1:19091/v1', 'model-a', ('llm',), local=True)
    second = replace(first, id='account-b', name='Account B', model='model-b')
    translation = ProviderProfile('translation', 'Local translation', 'libretranslate-local',
                                  'http://127.0.0.1:19092', 'reviewed-runtime', ('translation',), local=True)
    for profile in (first, second, translation):
        store.save(profile)
    return root, store, first, second, translation


def test_reading_unsaved_preferences_has_no_side_effects(accounts):
    root, store, first, second, translation = accounts
    before = {p.name: p.read_bytes() for p in root.iterdir() if p.is_file()}
    defaults = ProviderDefaults(root)
    assert defaults.snapshot() == {'schema': SCHEMA, 'active_capability': None, 'defaults': {}}
    with pytest.raises(ProviderError, match='No default connection'):
        defaults.resolve('llm')
    assert {p.name: p.read_bytes() for p in root.iterdir() if p.is_file()} == before
    assert not (root / 'api-operations.sqlite').exists()


def test_defaults_survive_reopen_and_override_never_mutates_them(accounts):
    root, store, first, second, translation = accounts
    defaults = ProviderDefaults(root)
    defaults.set_default('llm', first)
    before = defaults.path.read_bytes()
    reopened = ProviderDefaults(root)
    assert reopened.resolve('llm') == first
    assert reopened.resolve('llm', override=second) == second
    assert reopened.path.read_bytes() == before
    assert json.loads(before) == {
        'schema': SCHEMA, 'active_capability': 'llm',
        'defaults': {'llm': {'profile_id': first.id, 'profile_fingerprint': first.fingerprint}},
    }
    assert not (root / 'api-operations.sqlite').exists()


@pytest.mark.parametrize('change', ['removed', 'model', 'endpoint', 'name'])
def test_deleted_or_changed_default_refuses_with_another_valid_account_present(accounts, change):
    root, store, first, second, translation = accounts
    defaults = ProviderDefaults(root)
    defaults.set_default('llm', first)
    before = defaults.path.read_bytes()
    if change == 'removed':
        store.remove(first.id)
    else:
        changes = {'model': 'different-model', 'endpoint': 'http://127.0.0.1:19093/v1', 'name': 'Renamed account'}
        store.save(replace(first, **{change: changes[change]}))
    with pytest.raises(ProviderError) as failure:
        ProviderDefaults(root).resolve('llm')
    assert str(failure.value) == STALE_DEFAULT
    assert defaults.resolve('llm', override=second) == second
    assert defaults.path.read_bytes() == before
    assert not (root / 'api-operations.sqlite').exists()


def test_changed_override_and_stale_set_default_are_refused_before_writing(accounts):
    root, store, first, second, translation = accounts
    defaults = ProviderDefaults(root)
    defaults.set_default('llm', first)
    before = defaults.path.read_bytes()
    store.save(replace(second, model='changed-after-selection'))
    for operation in (lambda: defaults.resolve('llm', override=second),
                      lambda: defaults.set_default('llm', second)):
        with pytest.raises(ProviderError) as failure:
            operation()
        assert str(failure.value) == STALE_OVERRIDE
        assert defaults.path.read_bytes() == before


def test_capability_selection_and_clearing_do_not_change_other_default(accounts):
    root, store, first, second, translation = accounts
    defaults = ProviderDefaults(root)
    defaults.set_default('llm', first)
    defaults.set_default('translation', translation)
    references = defaults.snapshot()['defaults']
    defaults.remember_capability('llm')
    assert defaults.snapshot()['active_capability'] == 'llm'
    assert defaults.snapshot()['defaults'] == references
    defaults.clear_default('llm')
    assert defaults.resolve('translation') == translation
    with pytest.raises(ProviderError, match='No default connection'):
        defaults.resolve('llm')
    assert defaults.snapshot()['defaults'] == {'translation': references['translation']}
    assert store.profiles() == (first, second, translation)


def test_wrong_capability_or_inexact_override_cannot_be_saved(accounts):
    root, store, first, second, translation = accounts
    defaults = ProviderDefaults(root)
    for operation in (lambda: defaults.set_default('translation', first),
                      lambda: defaults.resolve('llm', override=first.id),
                      lambda: defaults.set_default('all-accounts', first)):
        with pytest.raises(ProviderError):
            operation()
    assert not defaults.path.exists()


@pytest.mark.parametrize('raw', [
    b'{}', b'{"schema":"carr-provider-defaults/1","schema":"carr-provider-defaults/1","active_capability":null,"defaults":{}}',
    b'{"schema":"carr-provider-defaults/1","active_capability":"unknown","defaults":{}}',
    b'{"schema":"carr-provider-defaults/1","active_capability":"llm","defaults":{"llm":{"profile_id":"x","profile_fingerprint":"bad"}}}',
    b'{"schema":"carr-provider-defaults/1","active_capability":null,"defaults":{},"approved":true}',
    b' ' * (16 * 1024 + 1),
])
def test_malformed_preferences_never_supply_an_implicit_choice(accounts, raw):
    root, store, first, second, translation = accounts
    defaults = ProviderDefaults(root)
    defaults.path.write_bytes(raw)
    with pytest.raises(ProviderError, match='No default was used'):
        defaults.resolve('llm')
    # A separately selected current profile remains usable as an explicit task
    # choice; this does not repair or adopt malformed stored preferences.
    assert defaults.resolve('llm', override=second) == second
    assert defaults.path.read_bytes() == raw


def test_saved_default_is_not_provider_consent_or_budget_authority(accounts, tmp_path):
    root, store, first, second, translation = accounts
    class NoSend:
        def post(self, *args, **kwargs):
            pytest.fail('A saved default must not authorize any transport.')
    controller = ConnectionsController(root, transport=NoSend())
    controller.defaults.set_default('llm', first)
    selected = ProviderDefaults(root).resolve('llm')
    output = tmp_path / 'unapproved.txt'
    with pytest.raises(ProviderError, match='Review and approve'):
        controller.run(selected, ProviderRequest('llm', 'One exact task'), output,
                       estimate_micros=0)
    assert not output.exists() and not (root / 'api-operations.sqlite').exists()
    assert store.profiles() == (first, second, translation)
