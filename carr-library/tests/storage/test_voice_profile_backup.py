"""Real complete-library preservation of passive profiles, never local activation."""
from hashlib import sha256
import json
from pathlib import Path
import shutil

from filelock import FileLock
import pytest

from carr_library.application import LibraryApp
from carr_library.audio import voice_profile_backup
from carr_library.audio.voice_profiles import VoiceProfileStore, ManagedVoiceEngine, ACTIVATIONS
from carr_library.library_backup import restore_backup, verify_backup
from tests.audio.voice_profile_fixtures import bound, prepared, wav


def test_complete_backup_restores_reference_versions_and_inert_crash_copy_without_activation(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    orphan = store.root / ('f' * 32 + '.wav')
    orphan.write_bytes(b'Inert uncommitted copy; this is not admitted PCM or a voice.')
    retained = {path.relative_to(app.root).as_posix(): path.read_bytes()
                for path in voice_profile_backup.state_paths(app.root)}
    assert len(retained) == 3 and store.activation_path.is_file()
    backup = tmp_path / 'backup'
    digest = app.backup(backup)
    verify_backup(backup, digest)
    manifest = json.loads((backup / 'manifest.json').read_text('utf-8'))
    assert not any(row['path'] == ACTIVATIONS for row in manifest['sidecars'])
    assert not (backup / 'sidecars' / ACTIVATIONS).exists()
    shutil.rmtree(app.root)
    restored = tmp_path / 'restored-library'
    restore_backup(backup, restored, expected_manifest_sha256=digest)
    restored_store = VoiceProfileStore(restored)
    assert {path.relative_to(restored).as_posix(): path.read_bytes()
            for path in voice_profile_backup.state_paths(restored)} == retained
    assert restored_store.snapshot().profile(saved['profile']['id']) == saved['profile']
    assert restored_store.reference(saved['profile']['id']).sha256 == sha256(original.read_bytes()).hexdigest()
    assert restored_store._bindings() == {} and ManagedVoiceEngine(restored_store, base).voices() == ()
    assert engine.calls == [] and not restored_store.activation_path.exists()
    second = tmp_path / 'second-backup'
    second_digest = LibraryApp(restored).backup(second)
    verify_backup(second, second_digest)


def test_active_reference_guard_blocks_backup_until_the_existing_owner_finishes(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    store, original, saved = prepared(tmp_path)
    with FileLock(store.root / '.profiles.lock', timeout=0):
        with pytest.raises(RuntimeError, match='active'):
            app.backup(tmp_path / 'busy-backup')
    assert not (tmp_path / 'busy-backup/manifest.json').exists()
    digest = app.backup(tmp_path / 'idle-backup')
    verify_backup(tmp_path / 'idle-backup', digest)


@pytest.mark.parametrize('damage', ['missing-reference', 'changed-reference', 'unregistered-file'])
def test_complete_backup_refuses_incomplete_or_changed_reference_authority(tmp_path, damage):
    app = LibraryApp(tmp_path / 'library')
    store, original, saved = prepared(tmp_path)
    reference = store.root / saved['profile']['versions'][0]['reference']['filename']
    if damage == 'missing-reference':
        reference.unlink()
    elif damage == 'changed-reference':
        wav(reference, sample=8192)
    else:
        (store.root / 'runtime.py').write_text("raise AssertionError('Never executed.')\n")
    with pytest.raises((OSError, ValueError, RuntimeError)):
        app.backup(tmp_path / 'refused-backup')
    assert not (tmp_path / 'refused-backup/manifest.json').exists() and original.is_file()


def test_backup_retains_delete_tombstone_and_excludes_a_pending_deleted_copy(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    store, original, saved = prepared(tmp_path)
    copied = store.root / saved['profile']['versions'][0]['reference']['filename']
    real_unlink = Path.unlink
    with monkeypatch.context() as patch:
        def denied(path, *args, **kwargs):
            if path == copied:
                raise PermissionError('Synthetic cleanup boundary.')
            return real_unlink(path, *args, **kwargs)
        patch.setattr(Path, 'unlink', denied)
        deleted = store.delete(saved['profile']['id'], expected_revision=saved['revision'])
    assert deleted['pending_files'] == 1 and copied.exists()
    backup = tmp_path / 'backup'
    digest = app.backup(backup)
    verify_backup(backup, digest)
    assert not (backup / 'sidecars' / copied.relative_to(store.library_root)).exists()
    destination = tmp_path / 'restored'
    restore_backup(backup, destination, expected_manifest_sha256=digest)
    restored = VoiceProfileStore(destination)
    profile = restored.snapshot().profile(saved['profile']['id'])
    assert profile['state'] == 'deleted' and profile['versions'] == []
    assert not list(restored.root.glob('*.wav'))
    result = restored.delete(profile['id'], expected_revision=restored.snapshot().revision)
    assert result['pending_files'] == 0 and original.is_file()
