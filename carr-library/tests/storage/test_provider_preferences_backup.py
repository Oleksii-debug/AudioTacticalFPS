"""Complete backup retains preferences without restoring provider authority."""
from dataclasses import replace
import json

import pytest

from carr_library.application import LibraryApp
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.provider_preferences import PREFERENCES_FILE as FILENAME, ProviderPreferences
from carr_library.providers import ProfileStore, ProviderProfile, ProviderError, ProviderRequest
from carr_library.ui.api_connections import ConnectionsController


class SyntheticVault:
    def __init__(self):
        self.values = {}

    def put(self, reference, binding, value):
        self.values[reference, binding] = value

    def get(self, reference, binding):
        return self.values[reference, binding]

    def delete(self, reference, binding):
        self.values.pop((reference, binding), None)


def test_complete_backup_and_reopen_retains_stale_default_without_secret_or_approval(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Source')
    book = app.add_text(workspace, 'Original', 'Exact original. Український текст.')
    vault = SyntheticVault()
    store = ProfileStore(app.root / 'api-connections.json', vault)
    account = ProviderProfile('remote', 'Remote account', 'openai-compatible',
                              'https://provider.example/v1', 'reviewed-model', ('llm',))
    secret = 'synthetic-only-original-provider-key'
    store.save(account, secret=secret)
    original, = store.profiles()
    defaults = ProviderPreferences(app.root)
    defaults.set_default('llm', original)
    before = defaults.path.read_bytes()
    folder = tmp_path / 'backup'
    digest = create_backup(app, folder)
    verify_backup(folder, digest)
    manifest = json.loads((folder / 'manifest.json').read_bytes())
    assert FILENAME in {row['path'] for row in manifest['sidecars']}
    assert (folder / 'sidecars' / FILENAME).read_bytes() == before
    assert not (folder / 'api-connections.json').exists()
    assert not (folder / 'api-operations.sqlite').exists()
    assert secret.encode() not in before and original.credential_ref.encode() not in before
    recovered = LibraryApp(restore_backup(folder, tmp_path / 'reopened', digest))
    reopened = ProviderPreferences(recovered.root)
    assert reopened.path.read_bytes() == before
    assert not reopened.profiles.profiles() and not (recovered.root / 'api-operations.sqlite').exists()
    assert reopened.effective() == {'mode': 'LOCAL_ONLY', 'defaults': {}, 'restored_inactive': True}
    assert reopened.get_default('llm') is None
    assert recovered.search(workspace, 'Exact')[0].quote == app.search(workspace, 'Exact')[0].quote

    # Even importing the same ID with credentials stripped must not silently
    # adopt its old default. A different valid first account is no fallback.
    reconnected = ProfileStore(recovered.root / 'api-connections.json', SyntheticVault())
    alternative = replace(account, id='alternative', name='Another valid account')
    reconnected.save(alternative)
    reconnected.save(account)
    assert ProviderPreferences(recovered.root).get_default('llm') is None
    assert ProviderPreferences(recovered.root).effective()['restored_inactive'] is True
    assert reopened.path.read_bytes() == before
    reconnected.save(account, secret='synthetic-reconnected-provider-key')
    current = next(profile for profile in reconnected.profiles() if profile.id == account.id)
    assert current.fingerprint != original.fingerprint
    assert reopened.get_default('llm') is None
    reopened.set_default('llm', current)
    assert ProviderPreferences(recovered.root).get_default('llm') == current
    with pytest.raises(ProviderError, match='Review and approve'):
        ConnectionsController(recovered.root).run(current, ProviderRequest('llm', 'Exact new task'),
                                                 tmp_path / 'unapproved.txt', estimate_micros=0)
    assert not (tmp_path / 'unapproved.txt').exists()
    assert not (recovered.root / 'api-operations.sqlite').exists()


def test_invalid_preference_cannot_be_silently_omitted_from_complete_backup(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    (app.root / FILENAME).write_text('{"version":1,"credential_ref":"not-allowed"}')
    with pytest.raises(ValueError):
        create_backup(app, tmp_path / 'backup')
    assert not (tmp_path / 'backup').exists()
