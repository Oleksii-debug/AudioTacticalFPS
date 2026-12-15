"""One typed merge component keeps restored provider choices inert until review."""
from dataclasses import replace
from hashlib import sha256
import json
import socket

import pytest

from carr_library import backup_merge as merge
from carr_library import backup_merge_history as history
from carr_library import provider_preference_transfer as transfer
from carr_library.application import LibraryApp
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.provider_preferences import FILENAME, ProfileChoice, ProviderPreferences, ProviderPreferenceStore
from carr_library.providers import ProfileStore, ProviderError
from tests.storage.test_backup_merge import tree_bytes
from tests.storage.test_provider_preference_transfer import saved_choices, reconnect


@pytest.mark.parametrize('choice', ['first', 'second'])
def test_merge_keeps_whole_preference_choice_and_inert_history_until_explicit_rebind(saved_choices, tmp_path, monkeypatch, choice):
    def forbidden(*args, **kwargs):
        pytest.fail('Merged provider preferences must not contact a provider.')
    monkeypatch.setattr(socket, 'getaddrinfo', forbidden)
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    first, first_project, local, remote = saved_choices
    second = LibraryApp(tmp_path / 'second-source')
    second_project = second.create_workspace('Other preserved project')
    second_profiles = ProfileStore(second.root / 'api-connections.json')
    second_local = second_profiles.save(replace(local, id='second-local'))
    second_remote = second_profiles.save(replace(remote, id='second-remote'))
    store = ProviderPreferenceStore(second.root, second_profiles)
    saved = store.save(ProviderPreferences('LOCAL_ONLY', (),
        (('translation', ProfileChoice.of(second_local)),)))
    store.save(ProviderPreferences('APPROVED_REMOTE', (ProfileChoice.of(second_remote),),
        (('llm', ProfileChoice.of(second_remote)),)), project=second_project, expected_token=saved.token)
    originals = [(app.root / FILENAME).read_bytes() for app in (first, second)]
    snapshots, digests = [], []
    for index, app in enumerate((first, second)):
        snapshot = tmp_path / ('source-backup-' + str(index))
        digests.append(create_backup(app, snapshot))
        snapshots.append(snapshot)
    before = [tree_bytes(path) for path in snapshots]
    destination = tmp_path / 'merged-preferences'
    arguments = (snapshots[0], digests[0], snapshots[1], digests[1], destination)
    assert merge.component_owner(FILENAME) == FILENAME
    review = merge.preview_merge(*arguments)
    assert review['blockers'] == []
    conflict, = review['conflicts']
    assert conflict['kind'] == 'component' and conflict['label'] == FILENAME
    selected = 0 if choice == 'first' else 1
    receipt = merge.merge_backups(*arguments, review_sha256=review['review_sha256'],
        decisions={conflict['id']: choice})
    assert (destination / FILENAME).read_bytes() == originals[selected]
    assert not receipt['credentials_copied'] and not receipt['execution_resumed']
    for name in ('api-connections.json', 'api-task-reviews', 'api-operations.sqlite'):
        assert not (destination / name).exists()
    inactive_store = ProviderPreferenceStore(destination)
    inactive = inactive_store.load()
    assert inactive.restored_inactive is True
    assert inactive.preferences.mode == 'LOCAL_ONLY'
    assert inactive.preferences.allowed == () and inactive.preferences.defaults == ()
    with pytest.raises(ProviderError, match='No default account'):
        inactive_store.task('translation')
    assert (destination / FILENAME).read_bytes() == originals[selected]
    archive = destination / history.DIRECTORY / receipt['history_sha256']
    manifest = json.loads((archive / 'manifest.json').read_bytes())
    losing, = [row for row in manifest['entries'] if row['kind'] == 'component' and row['label'] == FILENAME]
    assert losing['source'] == ('second' if choice == 'first' else 'first')
    assert losing['sha256'] == sha256(originals[1-selected]).hexdigest()
    assert (archive / 'files' / losing['sha256']).read_bytes() == originals[1-selected]
    second_backup = tmp_path / 'merged-backup'
    second_digest = create_backup(LibraryApp(destination), second_backup)
    verify_backup(second_backup, second_digest)
    again = restore_backup(second_backup, tmp_path / 'merged-again', second_digest)
    assert (again / FILENAME).read_bytes() == originals[selected]
    assert tree_bytes(again / history.DIRECTORY) == tree_bytes(destination / history.DIRECTORY)

    restored_review = transfer.review_restored_preferences(destination)
    selected_app, project, selected_local, selected_remote = (
        (first, first_project, local, remote) if selected == 0 else
        (second, second_project, second_local, second_remote))
    assert restored_review.source_library_root == str(selected_app.root)
    choices, current_local, current_remote = reconnect(destination, project, selected_local, selected_remote)
    transfer.apply_restored_preferences(restored_review, choices)
    current_store = ProviderPreferenceStore(destination)
    selected_profile, local_policy = current_store.task('translation')
    assert selected_profile == current_local and local_policy.mode == 'LOCAL_ONLY'
    selected_profile, remote_policy = current_store.task('llm', project=project)
    assert selected_profile == current_remote and remote_policy.mode == 'HYBRID'
    assert not (destination / 'api-task-reviews').exists()
    assert not (destination / 'api-operations.sqlite').exists()
    assert [tree_bytes(path) for path in snapshots] == before
    assert [(app.root / FILENAME).read_bytes() for app in (first, second)] == originals
