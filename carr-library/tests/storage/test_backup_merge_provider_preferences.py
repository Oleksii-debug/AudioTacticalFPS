"""Complete snapshot merge preserves reviewed choices without carrying authority."""
from dataclasses import replace
from hashlib import sha256
import json
import socket

import pytest

from carr_library.application import LibraryApp
from carr_library import backup_merge as merge
from carr_library import backup_merge_history as history
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.provider_preferences import (
    FILENAME, SCOPE_FILENAME, ProfileChoice, ProviderPreferences, ProviderPreferenceStore,
)
from carr_library.provider_preference_transfer import (
    apply_restored_preferences, review_restored_preferences,
)
from carr_library.providers import (
    BudgetLedger, JobApproval, ProfileStore, ProviderError, ProviderProfile, ProviderRequest,
)


def files(root):
    return {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in root.rglob('*') if path.is_file()}


@pytest.fixture
def preference_forks(tmp_path, monkeypatch):
    def no_network(*args, **kwargs):
        pytest.fail('A snapshot preference operation attempted network access.')
    monkeypatch.setattr(socket, 'getaddrinfo', no_network)
    monkeypatch.setattr(socket, 'create_connection', no_network)
    seed = LibraryApp(tmp_path / 'seed-library')
    workspace = seed.create_workspace('Reviewed project — Київ')
    seed.add_text(workspace, 'Exact original', 'A retained quotation. Незмінна цитата.')
    backup = tmp_path / 'seed-backup'
    checksum = create_backup(seed, backup)
    rows = []
    for side in ('first', 'second'):
        app = LibraryApp(restore_backup(backup, tmp_path / (side + '-library'), checksum))
        profiles = ProfileStore(app.root / 'api-connections.json')
        local = profiles.save(ProviderProfile(side + '-local', 'Local translator',
            'libretranslate-local', 'http://127.0.0.1:5111', 'reviewed-local',
            ('translation',), local=True))
        remote = profiles.save(ProviderProfile(side + '-remote', 'Remote reasoning',
            'openai-compatible', 'https://example.invalid/v1', 'reviewed-model', ('llm',)))
        local_choices = ProviderPreferences('LOCAL_ONLY', (),
            (('translation', ProfileChoice.of(local)),))
        remote_choices = ProviderPreferences('HYBRID' if side == 'first' else 'APPROVED_REMOTE',
            (ProfileChoice.of(remote),), (('llm', ProfileChoice.of(remote)),))
        store = ProviderPreferenceStore(app.root, profiles)
        saved = store.save(local_choices if side == 'first' else remote_choices)
        store.save(remote_choices if side == 'first' else local_choices,
                   project=workspace, expected_token=saved.token)
        # A real reservation and a stale task record must not travel with choices.
        request = ProviderRequest('llm', 'Public synthetic task')
        request_hash = request.fingerprint(remote)
        approval = JobApproval(side + '-old-job', remote.fingerprint, (request_hash,),
                               budget_micros=7, mode='HYBRID')
        BudgetLedger(app.root / 'api-operations.sqlite').reserve(
            side + '-old-operation', approval, request_hash, 7)
        (app.root / 'api-task-reviews').mkdir()
        (app.root / 'api-task-reviews' / 'old.json').write_text(
            '{"synthetic":"not transferable task authority"}', encoding='utf-8')
        target = tmp_path / (side + '-backup')
        digest = create_backup(app, target)
        rows.append((app, target, digest, local, remote))
    return workspace, rows


@pytest.mark.parametrize('selected', [0, 1], ids=['first', 'second'])
def test_real_merge_preserves_both_preference_versions_and_requires_reconnection(
        preference_forks, tmp_path, selected):
    workspace, rows = preference_forks
    original_libraries = [files(row[0].root) for row in rows]
    original_backups = [files(row[1]) for row in rows]
    destination = tmp_path / 'merged-library'
    arguments = (rows[0][1], rows[0][2], rows[1][1], rows[1][2], destination)
    review = merge.preview_merge(*arguments)
    assert not destination.exists() and not review['blockers']
    conflict, = review['conflicts']
    assert conflict['kind'] == 'component' and conflict['label'] == FILENAME
    # The actual decision surface must distinguish modes and selected accounts,
    # not merely show the identical filename for the two different versions.
    for index, name in enumerate(('first', 'second')):
        preview = conflict[name + '_preview']['provider_preferences']
        original = json.loads((rows[index][1] / 'sidecars' / FILENAME).read_bytes())
        assert preview == {'library_root': original['library_root'],
                           'projects': original['projects']}
    choice = ('first', 'second')[selected]
    receipt = merge.merge_backups(*arguments, review_sha256=review['review_sha256'],
                                  decisions={conflict['id']: choice})
    assert receipt['verified'] and not receipt['credentials_copied']
    assert not receipt['execution_resumed']
    selected_bytes = (rows[selected][1] / 'sidecars' / FILENAME).read_bytes()
    assert (destination / FILENAME).read_bytes() == selected_bytes
    assert (destination / FILENAME).stat().st_nlink == 1
    for excluded in ('api-connections.json', 'api-task-reviews', 'api-operations.sqlite'):
        assert not (destination / excluded).exists()
    restored_store = ProviderPreferenceStore(destination)
    for scope in ('library', workspace):
        inactive = restored_store.load(scope)
        assert inactive.restored_inactive
        assert inactive.preferences == ProviderPreferences()
        assert inactive.library_scope is None
        with pytest.raises(ProviderError, match='No default account'):
            restored_store.task('translation' if scope == 'library' else 'llm', project=scope)
        with pytest.raises(ProviderError, match='Review restored choices'):
            restored_store.save(ProviderPreferences(), project=scope,
                                expected_token=inactive.token)
    assert not (destination / SCOPE_FILENAME).exists()
    assert (destination / FILENAME).read_bytes() == selected_bytes
    archive = destination / history.DIRECTORY / receipt['history_sha256']
    manifest = json.loads((archive / 'manifest.json').read_bytes())
    retained, = [row for row in manifest['entries'] if row['kind'] == 'component']
    assert retained['label'] == FILENAME
    assert retained['source'] == ('second' if selected == 0 else 'first')
    assert (archive / 'files' / retained['sha256']).read_bytes() == (rows[1-selected][1] / 'sidecars' / FILENAME).read_bytes()
    assert manifest['inputs'] == [row[2] for row in rows]
    assert manifest['review_sha256'] == review['review_sha256']
    original_hit, = rows[selected][0].search(workspace, 'retained')
    merged = LibraryApp(destination)
    merged_hit, = merged.search(workspace, 'retained')
    assert (merged_hit.revision, merged_hit.quote, merged_hit.citation) == (
        original_hit.revision, original_hit.quote, original_hit.citation)
    # Rebackup and restore preserve both exact inert versions before reconnect.
    rebackup = tmp_path / 'merged-backup'
    digest = create_backup(merged, rebackup)
    verify_backup(rebackup, digest)
    restored = restore_backup(rebackup, tmp_path / 'restored-merged', digest)
    assert (restored / FILENAME).read_bytes() == selected_bytes
    assert files(restored / history.DIRECTORY) == files(destination / history.DIRECTORY)
    review_choices = review_restored_preferences(restored)
    assert review_choices.source_library_root == str(rows[selected][0].root)
    # Reconnect different current identities, then explicitly rebind every scope.
    profiles = ProfileStore(restored / 'api-connections.json')
    current = {old.id: profiles.save(replace(old, id='current-' + old.id))
               for old in rows[selected][3:]}
    with pytest.raises(ProviderError, match='changed or was removed'):
        apply_restored_preferences(review_choices, review_choices.projects)
    assert (restored / FILENAME).read_bytes() == selected_bytes
    choices = tuple((scope, replace(prefs,
        allowed=tuple(ProfileChoice.of(current[item.id]) for item in prefs.allowed),
        defaults=tuple((capability, ProfileChoice.of(current[item.id]))
                       for capability, item in prefs.defaults)))
        for scope, prefs in review_choices.projects)
    result = apply_restored_preferences(review_choices, choices)
    assert not result.warning
    store = ProviderPreferenceStore(restored)
    for scope, prefs in choices:
        assert store.load(scope).preferences == prefs
        for capability, expected in prefs.defaults:
            account, policy = store.task(capability, project=scope)
            assert ProfileChoice.of(account) == expected and policy.mode == prefs.mode
            assert not policy.explicit_override
    for excluded in ('api-task-reviews', 'api-operations.sqlite'):
        assert not (restored / excluded).exists()
    assert [files(row[0].root) for row in rows] == original_libraries
    assert [files(row[1]) for row in rows] == original_backups
    assert (destination / FILENAME).read_bytes() == selected_bytes
