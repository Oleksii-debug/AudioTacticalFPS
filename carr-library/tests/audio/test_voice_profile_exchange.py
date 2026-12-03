"""Actual authenticated profile exchange; all audio is generated test PCM."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

import pytest

from carr_library.audio.voice_profile_exchange import export_profile, import_profile, PACKAGE_KIND
from carr_library.audio.voice_profiles import VoiceProfileStore, ManagedVoiceEngine
from carr_library.sync import archive, crypto
from tests.audio.voice_profile_fixtures import bound, prepared

PASSWORD = 'local test password — Ω 2026'


def receiving(tmp_path):
    root = tmp_path / 'receiving-library'
    root.mkdir()
    return VoiceProfileStore(root)


def package(tmp_path, profile, reference, *, change=None, extra=False):
    payload = tmp_path / 'payload'
    payload.mkdir()
    value = dict(kind=PACKAGE_KIND, profile_id=profile['id'], version=deepcopy(profile['versions'][-1]))
    if change is not None:
        change(value)
    archive.write_json(payload / archive.INVENTORY, value)
    (payload / 'reference.wav').write_bytes(reference.read_bytes())
    if extra:
        (payload / 'never-execute.py').write_text("raise AssertionError('Inert unsupported package data.')\n")
    zipped, encrypted = tmp_path / 'package.zip', tmp_path / 'package.carrvoice'
    archive.pack_directory(payload, zipped)
    crypto.encrypt_file(zipped, encrypted, PASSWORD)
    return encrypted


def test_real_protected_roundtrip_preserves_version_bytes_but_requires_fresh_local_binding(tmp_path):
    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    destination = tmp_path / 'protected.carrvoice'
    result = export_profile(store, saved['profile']['id'], destination, PASSWORD,
        expected_revision=saved['revision'], confirm_export=True)
    assert result['state'] == 'exported' and result['encrypted'] is True
    assert result['activation_included'] is False and result['cloning'] == 'NOT_CONFIGURED'
    assert result['sha256'] == sha256(destination.read_bytes()).hexdigest()
    assert result['size_bytes'] == destination.stat().st_size
    assert original.read_bytes() not in destination.read_bytes()
    target = receiving(tmp_path)
    imported = import_profile(target, destination, PASSWORD, expected_revision=0)
    assert imported['state'] == 'saved' and imported['local_binding'] == 'REVIEW_REQUIRED'
    assert imported['profile'] == saved['profile'] and target._bindings() == {}
    assert ManagedVoiceEngine(target, base).voices() == ()
    assert target.reference(saved['profile']['id']).sha256 == sha256(original.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match='consent'):
        target.bind(saved['profile']['id'], base, 'fixture:installed', expected_revision=1,
                    consent_confirmed=False, reference_reviewed=True, listened_languages=['uk', 'en'])
    rebound = target.bind(saved['profile']['id'], base, 'fixture:installed', expected_revision=1,
                         consent_confirmed=True, reference_reviewed=True, listened_languages=['uk', 'en'])
    assert rebound['state'] == 'bound' and engine.calls == []
    assert not list(tmp_path.glob('.voice-transfer-*'))


@pytest.mark.parametrize('denial', ['permission', 'confirmation', 'inside-library', 'existing-file'])
def test_protected_export_requires_each_explicit_permission_and_never_overwrites(tmp_path, denial):
    store, original, saved = prepared(tmp_path, export=denial != 'permission')
    destination = store.library_root / 'private.carrvoice' if denial == 'inside-library' else tmp_path / 'export.carrvoice'
    if denial == 'existing-file':
        destination.write_bytes(b'Preserve a different user export.')
    with pytest.raises((ValueError, FileExistsError)):
        export_profile(store, saved['profile']['id'], destination, PASSWORD,
            expected_revision=saved['revision'], confirm_export=denial != 'confirmation')
    if denial == 'existing-file':
        assert destination.read_bytes() == b'Preserve a different user export.'
    else:
        assert not destination.exists()
    assert original.is_file()


@pytest.mark.parametrize('damage', ['wrong-password', 'ciphertext', 'truncation'])
def test_authenticated_import_failure_never_publishes_plaintext_or_activation(tmp_path, damage):
    store, original, saved = prepared(tmp_path)
    encrypted = tmp_path / 'profile.carrvoice'
    export_profile(store, saved['profile']['id'], encrypted, PASSWORD,
                   expected_revision=saved['revision'], confirm_export=True)
    password = PASSWORD
    if damage == 'wrong-password':
        password = 'different valid test password'
    elif damage == 'ciphertext':
        data = bytearray(encrypted.read_bytes())
        data[len(data) // 2] ^= 1
        encrypted.write_bytes(data)
    else:
        encrypted.write_bytes(encrypted.read_bytes()[:-1])
    before = encrypted.read_bytes()
    target = receiving(tmp_path)
    with pytest.raises(crypto.CryptoError):
        import_profile(target, encrypted, password, expected_revision=0)
    assert encrypted.read_bytes() == before and target.snapshot().profiles == ()
    assert not list(target.root.glob('*.wav')) and not target.activation_path.exists()
    assert not list(tmp_path.glob('.voice-transfer-*'))


@pytest.mark.parametrize('damage', ['extra-file', 'reference-hash', 'runtime-field'])
def test_authenticated_package_metadata_never_authorizes_foreign_files_or_runtime(tmp_path, damage):
    store, original, saved = prepared(tmp_path)
    change = None
    if damage == 'reference-hash':
        change = lambda value: value['version']['reference'].update(sha256='0' * 64)
    elif damage == 'runtime-field':
        change = lambda value: value['version'].update(executable='/unapproved/never-run')
    encrypted = package(tmp_path, saved['profile'], original, change=change, extra=damage == 'extra-file')
    target = receiving(tmp_path)
    with pytest.raises(ValueError):
        import_profile(target, encrypted, PASSWORD, expected_revision=0)
    assert target.snapshot().profiles == () and not list(target.root.glob('*.wav'))
    assert not target.activation_path.exists()


def test_old_protected_package_cannot_resurrect_revoked_or_deleted_identity(tmp_path):
    store, original, saved = prepared(tmp_path)
    encrypted = tmp_path / 'old-profile.carrvoice'
    export_profile(store, saved['profile']['id'], encrypted, PASSWORD,
                   expected_revision=saved['revision'], confirm_export=True)
    revoked = store.revoke(saved['profile']['id'], expected_revision=saved['revision'], reason='Consent withdrawn.')
    before = store.path.read_bytes()
    with pytest.raises(ValueError, match='undo revocation'):
        import_profile(store, encrypted, PASSWORD, expected_revision=revoked['revision'])
    assert store.path.read_bytes() == before
    deleted = store.delete(saved['profile']['id'], expected_revision=revoked['revision'])
    before = store.path.read_bytes()
    with pytest.raises(ValueError, match='undo revocation'):
        import_profile(store, encrypted, PASSWORD, expected_revision=deleted['revision'])
    assert store.path.read_bytes() == before and original.is_file()


def test_revoked_profile_and_stopped_operation_cannot_export_reference_bytes(tmp_path):
    store, original, saved = prepared(tmp_path)
    destination = tmp_path / 'blocked.carrvoice'
    with pytest.raises(InterruptedError):
        export_profile(store, saved['profile']['id'], destination, PASSWORD,
            expected_revision=saved['revision'], confirm_export=True, cancelled=lambda: True)
    revoked = store.revoke(saved['profile']['id'], expected_revision=saved['revision'], reason='Consent withdrawn.')
    with pytest.raises(ValueError, match='Revoked'):
        export_profile(store, saved['profile']['id'], destination, PASSWORD,
                       expected_revision=revoked['revision'], confirm_export=True)
    assert not destination.exists() and original.is_file()
