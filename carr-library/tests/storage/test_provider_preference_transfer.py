"""Actual complete-backup retention and explicit, inert provider-choice recovery."""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import socket

import pytest

from carr_library.application import LibraryApp
from carr_library.library_backup import create_backup, restore_backup
from carr_library.ingest.writer_guard import WriterBusy, exclusive_writer
from carr_library.provider_preferences import (
    FILENAME, LEGACY_SCHEMA, SCHEMA, SCOPE_FILENAME, ProfileChoice,
    ProviderPreferences, ProviderPreferenceStore,
)
from carr_library import provider_preference_transfer as transfer
from carr_library.providers import (
    BudgetLedger, JobApproval, ProfileStore, ProviderError, ProviderProfile, ProviderRequest,
)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def refuse(*args, **kwargs):
        pytest.fail('A provider preference operation attempted network access.')
    monkeypatch.setattr(socket, 'getaddrinfo', refuse)
    monkeypatch.setattr(socket, 'create_connection', refuse)


def local_profile(identity='local-translation'):
    return ProviderProfile(identity, 'Explicit local translator', 'libretranslate-local',
                           'http://127.0.0.1:5111', 'local-reviewed', ('translation',), local=True)


def remote_profile(identity='remote-reasoning'):
    return ProviderProfile(identity, 'Explicit remote reasoning', 'openai-compatible',
                           'https://example.invalid/v1', 'selected-model', ('llm',))


def archived_preferences(backup):
    """Use the declared member in either reading-state or complete archives."""
    manifest = json.loads((backup / 'manifest.json').read_bytes())
    entry, = [row for row in manifest['sidecars']
              if row.get('path', row.get('filename')) == FILENAME]
    return backup / ('sidecars' if 'path' in entry else '') / FILENAME


@pytest.fixture
def saved_choices(tmp_path):
    app = LibraryApp(tmp_path / 'source')
    project = app.create_workspace('Reviewed project — Київ')
    profiles = ProfileStore(app.root / 'api-connections.json')
    local, remote = (profiles.save(row) for row in (local_profile(), remote_profile()))
    store = ProviderPreferenceStore(app.root, profiles)
    library = ProviderPreferences('LOCAL_ONLY', (), (('translation', ProfileChoice.of(local)),))
    saved = store.save(library)
    selected = ProviderPreferences('HYBRID', (ProfileChoice.of(remote),),
                                   (('llm', ProfileChoice.of(remote)),))
    store.save(selected, project=project, expected_token=saved.token)
    # Historical reviews and reservations are deliberately outside the backup.
    (app.root / 'api-task-reviews').mkdir()
    (app.root / 'api-task-reviews' / 'old-job.json').write_text(
        '{"synthetic":"old exact task authority must not travel"}', encoding='utf-8')
    request = ProviderRequest('llm', 'Public synthetic request')
    request_hash = request.fingerprint(remote)
    approval = JobApproval('old-job', remote.fingerprint, (request_hash,),
                           budget_micros=7, mode='HYBRID')
    BudgetLedger(app.root / 'api-operations.sqlite').reserve('old-op', approval, request_hash, 7)
    return app, project, local, remote


def test_complete_backup_retains_exact_choices_without_profiles_or_task_grants(saved_choices, tmp_path):
    app, project, local, remote = saved_choices
    original = (app.root / FILENAME).read_bytes()
    backup = tmp_path / 'backup'
    digest = create_backup(app, backup)
    assert archived_preferences(backup).read_bytes() == original
    restored_root = restore_backup(backup, tmp_path / 'restored', digest)
    assert (restored_root / FILENAME).read_bytes() == original
    assert (restored_root / FILENAME).stat().st_nlink == 1
    assert archived_preferences(backup).stat().st_nlink == 1
    assert not (restored_root / 'api-connections.json').exists()
    assert not (restored_root / 'api-task-reviews').exists()
    assert not (restored_root / 'api-operations.sqlite').exists()
    restored = ProviderPreferenceStore(restored_root).load(project)
    assert restored.preferences == ProviderPreferences() and restored.restored_inactive
    assert not list(backup.rglob(SCOPE_FILENAME))
    assert not (restored_root / SCOPE_FILENAME).exists()
    assert (app.root / FILENAME).read_bytes() == original


@pytest.fixture
def restored_choices(saved_choices, tmp_path):
    app, project, local, remote = saved_choices
    backup = tmp_path / 'backup'
    digest = create_backup(app, backup)
    root = restore_backup(backup, tmp_path / 'restored', digest)
    return app, project, local, remote, backup, root


def reconnect(root, project, local, remote, *, mode='HYBRID'):
    """Explicit synthetic reconnection, with new identities, before review."""
    profiles = ProfileStore(root / 'api-connections.json')
    current_local = profiles.save(replace(local, id='reconnected-local'))
    current_remote = profiles.save(replace(remote, id='reconnected-remote'))
    choices = tuple(sorted((
        ('library', ProviderPreferences('LOCAL_ONLY', (),
            (('translation', ProfileChoice.of(current_local)),))),
        (project, ProviderPreferences(mode, (ProfileChoice.of(current_remote),),
            (('llm', ProfileChoice.of(current_remote)),))),
    )))
    return choices, current_local, current_remote


def test_restored_review_reads_no_profile_secret_or_foreign_directory(restored_choices, monkeypatch):
    app, project, local, remote, backup, root = restored_choices
    before = sorted(path.relative_to(root).as_posix() for path in root.rglob('*'))
    def refuse(*args, **kwargs):
        pytest.fail('A read-only preference review consulted connection profiles.')
    monkeypatch.setattr(transfer, 'ProfileStore', refuse)
    reviewed = transfer.review_restored_preferences(root)
    assert reviewed.root == root
    assert reviewed.source_library_root == str(app.root)
    assert reviewed.source_sha256 == sha256((root / FILENAME).read_bytes()).hexdigest()
    assert dict(reviewed.projects)[project].mode == 'HYBRID'
    assert dict(reviewed.projects)['library'].defaults == (('translation', ProfileChoice.of(local)),)
    assert sorted(path.relative_to(root).as_posix() for path in root.rglob('*')) == before


def test_ordinary_save_cannot_discard_any_inert_restored_workspace(restored_choices):
    app, project, local, remote, backup, root = restored_choices
    store = ProviderPreferenceStore(root)
    original = store.path.read_bytes()
    historical = transfer.review_restored_preferences(root).projects
    assert len(historical) == 2
    for selected_scope in ('library', project, 'new-workspace'):
        snapshot = store.load(selected_scope)
        with pytest.raises(ProviderError, match='Review restored choices'):
            store.save(ProviderPreferences('HYBRID'), project=selected_scope,
                expected_token=snapshot.token)
        assert store.path.read_bytes() == original
        assert transfer.review_restored_preferences(root).projects == historical
        assert store.load(selected_scope).preferences == ProviderPreferences()
        assert not (root / SCOPE_FILENAME).exists()


def test_explicit_rebind_uses_current_accounts_preserves_source_and_creates_no_grant(restored_choices):
    app, project, local, remote, backup, root = restored_choices
    old = (root / FILENAME).read_bytes()
    reviewed = transfer.review_restored_preferences(root)
    choices, current_local, current_remote = reconnect(root, project, local, remote)
    result = transfer.apply_restored_preferences(reviewed, choices)
    assert result.path == root / FILENAME and not result.warning
    assert result.sha256 == sha256(result.path.read_bytes()).hexdigest()
    store = ProviderPreferenceStore(root)
    selected, policy = store.task('translation')
    assert selected == current_local and policy.mode == 'LOCAL_ONLY'
    selected, policy = store.task('llm', project=project)
    assert selected == current_remote and policy.mode == 'HYBRID'
    assert not policy.explicit_override
    assert not (root / 'api-task-reviews').exists()
    assert not (root / 'api-operations.sqlite').exists()
    assert (app.root / FILENAME).read_bytes() == archived_preferences(backup).read_bytes() == old
    assert (app.root / 'api-operations.sqlite').exists()


def test_old_profile_bindings_refuse_after_reconnect_without_mutating_restore(restored_choices):
    app, project, local, remote, backup, root = restored_choices
    reviewed = transfer.review_restored_preferences(root)
    reconnect(root, project, local, remote)
    before = (root / FILENAME).read_bytes()
    with pytest.raises(ProviderError, match='changed or was removed'):
        transfer.apply_restored_preferences(reviewed, reviewed.projects)
    assert (root / FILENAME).read_bytes() == before
    assert not (root / 'api-operations.sqlite').exists()


def test_restored_local_only_blocks_remote_until_exact_task_override(restored_choices):
    app, project, local, remote, backup, root = restored_choices
    reviewed = transfer.review_restored_preferences(root)
    choices, current_local, current_remote = reconnect(root, project, local, remote, mode='LOCAL_ONLY')
    transfer.apply_restored_preferences(reviewed, choices)
    store = ProviderPreferenceStore(root)
    with pytest.raises(ProviderError, match='LOCAL ONLY blocks remote'):
        store.task('llm', project=project)
    selected, policy = store.task('llm', project=project, mode='APPROVED_REMOTE')
    assert selected == current_remote and policy.explicit_override
    assert not (root / 'api-operations.sqlite').exists()
    # A renamed/reconfigured saved account invalidates that exact choice; a
    # second same-capability account is never silently selected in its place.
    profiles = ProfileStore(root / 'api-connections.json')
    profiles.save(replace(current_remote, model='changed-after-review'))
    profiles.save(replace(current_remote, id='other-account'))
    with pytest.raises(ProviderError, match='changed or was removed'):
        store.task('llm', project=project, mode='APPROVED_REMOTE')


@pytest.mark.parametrize('change', ['bytes', 'scope', 'origin'])
def test_changed_restored_review_is_rejected_without_overwrite(restored_choices, change):
    app, project, local, remote, backup, root = restored_choices
    reviewed = transfer.review_restored_preferences(root)
    choices, _, _ = reconnect(root, project, local, remote)
    value = json.loads((root / FILENAME).read_bytes())
    if change == 'bytes':
        value['projects'][project]['mode'] = 'APPROVED_REMOTE'
    elif change == 'scope':
        value['projects']['another-project'] = value['projects'].pop(project)
    else:
        value['library_root'] = '/different-original-library'
    changed = json.dumps(value).encode()
    (root / FILENAME).write_bytes(changed)
    with pytest.raises(ProviderError, match='changed'):
        transfer.apply_restored_preferences(reviewed, choices)
    assert (root / FILENAME).read_bytes() == changed


@pytest.mark.parametrize('selection', ['missing', 'extra', 'duplicate', 'mutable'])
def test_every_restored_scope_requires_one_explicit_typed_choice(restored_choices, selection):
    app, project, local, remote, backup, root = restored_choices
    reviewed = transfer.review_restored_preferences(root)
    choices, _, _ = reconnect(root, project, local, remote)
    if selection == 'missing':
        choices = choices[:1]
    elif selection == 'extra':
        choices = (*choices, ('unexpected-project', ProviderPreferences()))
    elif selection == 'duplicate':
        choices = (*choices, (choices[0][0], ProviderPreferences()))
    else:
        choices = list(choices)
    before = (root / FILENAME).read_bytes()
    with pytest.raises(ProviderError):
        transfer.apply_restored_preferences(reviewed, choices)
    assert (root / FILENAME).read_bytes() == before


def test_selected_current_profile_must_implement_the_requested_default(restored_choices):
    app, project, local, remote, backup, root = restored_choices
    reviewed = transfer.review_restored_preferences(root)
    choices, _, current_remote = reconnect(root, project, local, remote)
    proposed = dict(choices)
    proposed['library'] = ProviderPreferences('LOCAL_ONLY', (),
        (('translation', ProfileChoice.of(current_remote)),))
    before = (root / FILENAME).read_bytes()
    with pytest.raises(ProviderError, match='does not support'):
        transfer.apply_restored_preferences(reviewed, tuple(proposed.items()))
    assert (root / FILENAME).read_bytes() == before


def test_replaced_library_identity_refuses_the_retained_review(restored_choices):
    app, project, local, remote, backup, root = restored_choices
    reviewed = transfer.review_restored_preferences(root)
    choices, _, _ = reconnect(root, project, local, remote)
    retained = root.with_name('retained-restored')
    root.rename(retained)
    root.mkdir()
    for name in (FILENAME, 'api-connections.json'):
        (root / name).write_bytes((retained / name).read_bytes())
    before = (root / FILENAME).read_bytes()
    with pytest.raises(ProviderError, match='changed'):
        transfer.apply_restored_preferences(reviewed, choices)
    assert (root / FILENAME).read_bytes() == (retained / FILENAME).read_bytes() == before


def test_apply_shares_the_existing_library_writer_without_partial_publication(restored_choices):
    app, project, local, remote, backup, root = restored_choices
    reviewed = transfer.review_restored_preferences(root)
    choices, _, _ = reconnect(root, project, local, remote)
    before = (root / FILENAME).read_bytes()
    with exclusive_writer(root):
        with pytest.raises(WriterBusy):
            transfer.apply_restored_preferences(reviewed, choices)
    assert (root / FILENAME).read_bytes() == before


def test_linked_restored_preferences_refuse_without_changing_original(restored_choices):
    app, project, local, remote, backup, root = restored_choices
    raw = (root / FILENAME).read_bytes()
    (root / FILENAME).unlink()
    os.link(archived_preferences(backup), root / FILENAME)
    with pytest.raises(ValueError, match='unlinked'):
        transfer.review_restored_preferences(root)
    assert archived_preferences(backup).read_bytes() == raw


@pytest.mark.parametrize('origin', ['/old/library', r'C:\Users\Synthetic\Library'])
def test_cross_platform_origin_is_a_label_and_is_never_opened(restored_choices, origin):
    app, project, local, remote, backup, root = restored_choices
    value = json.loads((root / FILENAME).read_bytes())
    value['library_root'] = origin
    (root / FILENAME).write_text(json.dumps(value), encoding='utf-8')
    reviewed = transfer.review_restored_preferences(root)
    assert reviewed.source_library_root == origin


@pytest.mark.parametrize('damage', [
    'empty', 'truncated', 'utf8', 'schema', 'credential', 'duplicate', 'relative-origin',
])
def test_invalid_preference_bytes_block_backup_instead_of_being_omitted(saved_choices, tmp_path, damage):
    app, project, local, remote = saved_choices
    value = json.loads((app.root / FILENAME).read_bytes())
    if damage == 'empty':
        raw = b''
    elif damage == 'truncated':
        raw = b'{'
    elif damage == 'utf8':
        raw = b'\xff'
    elif damage == 'duplicate':
        raw = json.dumps(value).encode().replace(b'"schema":', b'"schema":"duplicate","schema":', 1)
    else:
        if damage == 'schema':
            value['schema'] = 'unknown/99'
        elif damage == 'credential':
            value['projects'][project]['secret'] = 'SYNTHETIC DO NOT COPY'
        else:
            value['library_root'] = '../other-library'
        raw = json.dumps(value).encode()
    (app.root / FILENAME).write_bytes(raw)
    destination = tmp_path / 'rejected'
    with pytest.raises(ValueError):
        create_backup(app, destination)
    assert not destination.exists()
    assert (app.root / FILENAME).read_bytes() == raw


def test_resealed_outer_manifest_cannot_admit_secret_fields(saved_choices, tmp_path):
    app, project, local, remote = saved_choices
    backup = tmp_path / 'backup'
    create_backup(app, backup)
    member = archived_preferences(backup)
    value = json.loads(member.read_bytes())
    value['projects'][project]['defaults']['llm']['credential_ref'] = 'SYNTHETIC DO NOT RESTORE'
    raw = json.dumps(value).encode()
    member.write_bytes(raw)
    manifest = json.loads((backup / 'manifest.json').read_bytes())
    entry, = [row for row in manifest['sidecars']
              if row.get('path', row.get('filename')) == FILENAME]
    entry.update(sha256=sha256(raw).hexdigest(), size_bytes=len(raw))
    manifest_raw = json.dumps(manifest).encode()
    (backup / 'manifest.json').write_bytes(manifest_raw)
    destination = tmp_path / 'rejected'
    with pytest.raises(ProviderError, match='Unsupported saved provider choice'):
        restore_backup(backup, destination, sha256(manifest_raw).hexdigest())
    assert not destination.exists()


@pytest.mark.parametrize('historical_layout', [False, True])
@pytest.mark.parametrize('recycled_directory_id', [False, True])
def test_full_restore_to_same_path_retains_inert_choices_until_explicit_review(
        saved_choices, tmp_path, monkeypatch, recycled_directory_id, historical_layout):
    app, project, local, remote = saved_choices
    original = (app.root / FILENAME).read_bytes()
    live_identity = (app.root / SCOPE_FILENAME).read_bytes()
    original_stat = app.root.stat()
    backup = tmp_path / 'backup'
    digest = create_backup(app, backup)
    if historical_layout:
        from .backup_compat_fixture import historical_backup
        digest = historical_backup(backup)
    original_root = app.root
    retained = tmp_path / 'retained-original'
    # Keep the old directory allocated until the replacement exists, then
    # delete it. The original pathname is genuinely absent during restore.
    original_root.rename(retained)
    root = restore_backup(backup, original_root, digest)
    shutil.rmtree(retained)
    assert root == original_root and not retained.exists()
    assert (root / FILENAME).read_bytes() == archived_preferences(backup).read_bytes() == original
    assert not (root / SCOPE_FILENAME).exists()
    assert not list(backup.rglob(SCOPE_FILENAME))
    preferences = ProviderPreferenceStore(root)
    with monkeypatch.context() as recycled:
        if recycled_directory_id:
            real_stat = Path.stat
            def same_file_id(path, *args, **kwargs):
                return original_stat if path == root else real_stat(path, *args, **kwargs)
            recycled.setattr(Path, 'stat', same_file_id)
        restored = preferences.load(project)
        assert restored.preferences == ProviderPreferences() and restored.restored_inactive
        assert restored.library_scope is None
        assert dict(transfer.review_restored_preferences(root).projects)[project].mode == 'HYBRID'
    assert preferences.profiles.profiles() == ()
    with pytest.raises(ProviderError, match='Choose an account'):
        preferences.task('llm', project=project)
    with pytest.raises(ProviderError, match='Review restored choices'):
        preferences.save(ProviderPreferences(), expected_token=preferences.load().token)
    assert (root / FILENAME).read_bytes() == original
    assert not (root / SCOPE_FILENAME).exists()
    reviewed = transfer.review_restored_preferences(root)
    assert reviewed.source_library_root == str(root)
    choices, current_local, current_remote = reconnect(root, project, local, remote)
    transfer.apply_restored_preferences(reviewed, choices)
    selected, policy = preferences.task('llm', project=project)
    assert selected == current_remote and policy.mode == 'HYBRID'
    assert (root / SCOPE_FILENAME).read_bytes() != live_identity
    assert not preferences.load(project).restored_inactive
    assert archived_preferences(backup).read_bytes() == original
    assert not (root / 'api-operations.sqlite').exists()
    assert not (root / 'api-task-reviews').exists()


def test_legacy_v1_is_passive_even_at_original_path_and_migrates_only_after_review(saved_choices):
    app, project, local, remote = saved_choices
    path = app.root / FILENAME
    value = json.loads(path.read_bytes())
    value['schema'] = LEGACY_SCHEMA
    del value['root_scope']
    original = json.dumps(value, ensure_ascii=False).encode('utf-8')
    path.write_bytes(original)
    (app.root / SCOPE_FILENAME).unlink()
    before = sorted(p.relative_to(app.root).as_posix() for p in app.root.rglob('*'))
    store = ProviderPreferenceStore(app.root)
    snapshot = store.load(project)
    assert snapshot.preferences == ProviderPreferences() and snapshot.restored_inactive
    assert snapshot.token == sha256(original).hexdigest() and snapshot.library_scope is None
    reviewed = transfer.review_restored_preferences(app.root)
    assert dict(reviewed.projects)[project].mode == 'HYBRID'
    assert path.read_bytes() == original
    assert sorted(p.relative_to(app.root).as_posix() for p in app.root.rglob('*')) == before
    with pytest.raises(ProviderError, match='Review restored choices'):
        store.save(ProviderPreferences(), project=project, expected_token=snapshot.token)
    assert path.read_bytes() == original and not (app.root / SCOPE_FILENAME).exists()
    # Explicitly choosing LOCAL ONLY for every restored scope must not inherit
    # any historical account/default or require an old remote credential.
    choices = tuple((name, ProviderPreferences()) for name, _ in reviewed.projects)
    transfer.apply_restored_preferences(reviewed, choices)
    current = store.load(project)
    assert current.preferences == ProviderPreferences() and not current.restored_inactive
    assert current.library_scope and json.loads(path.read_bytes())['schema'] == SCHEMA
    assert path.read_bytes() != original


def test_unpublished_save_failure_retains_the_exact_inert_record(restored_choices, monkeypatch):
    app, project, local, remote, backup, root = restored_choices
    reviewed = transfer.review_restored_preferences(root)
    choices, _, _ = reconnect(root, project, local, remote)
    before = (root / FILENAME).read_bytes()
    def failed(path, value):
        raise ProviderError('Controlled publication refusal')
    monkeypatch.setattr(transfer, '_atomic_json', failed)
    with pytest.raises(ProviderError, match='publication refusal'):
        transfer.apply_restored_preferences(reviewed, choices)
    assert (root / FILENAME).read_bytes() == before


def test_published_but_unsynchronized_choices_return_a_visible_warning(restored_choices, monkeypatch):
    app, project, local, remote, backup, root = restored_choices
    reviewed = transfer.review_restored_preferences(root)
    choices, _, _ = reconnect(root, project, local, remote)
    publish = transfer._atomic_json
    def unsynchronized(path, value):
        publish(path, value)
        return False
    monkeypatch.setattr(transfer, '_atomic_json', unsynchronized)
    result = transfer.apply_restored_preferences(reviewed, choices)
    assert 'published' in result.warning and 'synchronization failed' in result.warning
    assert result.sha256 == sha256((root / FILENAME).read_bytes()).hexdigest()
    assert ProviderPreferenceStore(root).load(project).preferences == dict(choices)[project]
