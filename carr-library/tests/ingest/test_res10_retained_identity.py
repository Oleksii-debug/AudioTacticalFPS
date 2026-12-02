"""Retained originals and typed extraction identities: no new schema."""
from hashlib import sha256
import json
import os

import pytest

from carr_library.audio import jobs
from carr_library.ingest import retained_assets, source_profiles, streamed_text
from carr_library.ingest.publication_identity import _manifest


@pytest.mark.parametrize('profile', [None, streamed_text.TextProfile(), source_profiles.LargeTextProfile()])
def test_retained_lookup_honors_cancellation(tmp_path, profile):
    data = b'original' * 300000
    digest = sha256(data).hexdigest()
    path = tmp_path / (digest + '.txt')
    path.write_bytes(data)
    store = retained_assets.RetainedAssets(tmp_path)
    calls = []

    def cancel():
        calls.append(True)
        return len(calls) >= 2

    with pytest.raises(InterruptedError):
        store.resolve(digest, profile=profile, cancelled=cancel)
    assert path.read_bytes() == data
    assert store.resolve(digest, profile=profile) == path


@pytest.mark.parametrize('profile', [None, streamed_text.TextProfile(), source_profiles.LargeTextProfile()])
@pytest.mark.parametrize('change', ['replacement', 'hardlink'])
def test_lookup_binds_admitted_identity(tmp_path, monkeypatch, profile, change):
    root = tmp_path / 'private'
    root.mkdir()
    data = 'Україна\r\n\fOriginal'.encode()
    digest = sha256(data).hexdigest()
    path = root / (digest + '.txt')
    path.write_bytes(data)
    store = retained_assets.RetainedAssets(root)
    real_hash, old_hash = jobs.sha256_file, retained_assets.hash_file
    other = tmp_path / 'other'

    def before():
        if change == 'replacement':
            other.write_bytes(data)
            os.replace(other, path)

    def after():
        if change == 'hardlink':
            os.link(path, other)

    def checked(p, **kwargs):
        before()
        result = real_hash(p, **kwargs)
        after()
        return result

    def legacy(p):
        before()
        result = old_hash(p)
        after()
        return result

    monkeypatch.setattr(jobs, 'sha256_file', checked)
    monkeypatch.setattr(retained_assets, 'hash_file', legacy)
    with pytest.raises(retained_assets.RetentionError, match='changed during verification'):
        store.resolve(digest, profile=profile)
    assert path.read_bytes() == data
    if change == 'hardlink':
        assert other.samefile(path)


@pytest.mark.parametrize('profile', [streamed_text.TextProfile(), source_profiles.LargeTextProfile()])
@pytest.mark.parametrize('field', ['fragment_chars', 'maximum_fragments'])
@pytest.mark.parametrize('serialized', [False, True])
def test_exact_integer_extraction_identity(profile, field, serialized):
    valid = profile.configuration()
    assert source_profiles.profile_from_config(valid) == profile
    changed = dict(valid)
    changed[field] = float(changed[field])
    assert changed == valid  # Python equality is not a typed JSON contract.
    with pytest.raises(ValueError):
        source_profiles.profile_from_config(json.dumps(changed) if serialized else changed)
    assert source_profiles.profile_from_config(json.dumps(valid)) == profile


@pytest.mark.parametrize('mime', [[], {}, ['text/plain'], {'mime': 'text/plain'}, None, 1, True])
def test_invalid_manifest_mime_is_validation_error(mime):
    with pytest.raises(ValueError, match='Invalid publication source manifest'):
        _manifest(dict(sha256='a'*64, mime=mime, size=1))


@pytest.mark.parametrize('mime', ['text/plain', 'application/pdf', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'application/epub+zip'])
def test_valid_manifest_preserves_exact_fields(mime):
    value = dict(sha256='a'*64, mime=mime, size=123)
    assert _manifest(value) == value
    assert _manifest(value) is not value
