"""Profile settings admission: synthetic data, no network or native vault."""
from dataclasses import asdict
import json
import io
import os
from pathlib import Path

import pytest
from carr_library.providers import MAX_REQUEST, ProfileStore, ProviderError, ProviderProfile


@pytest.fixture
def store(tmp_path):
    return ProfileStore(tmp_path / 'connections.json')


def profile(**changes):
    data = asdict(ProviderProfile('sample', 'Український профіль', 'openai-compatible',
        'https://example.com/v1', 'synthetic', ('llm',), credential_ref='url-api-' + '1' * 32))
    data.update(changes)
    return data


def write(store, *records):
    store.path.write_text(json.dumps({'version': 1, 'profiles': list(records)}), encoding='utf-8')


@pytest.mark.parametrize('raw', [b'{"version":0,"version":1,"profiles":[]}',
    b'{"version":1,"profiles":[{}],"profiles":[]}',
    b'{"version":true,"profiles":[]}', b'{"version":1.0,"profiles":[]}',
    b'{"version":1,"profiles":[NaN]}', b'{"version":1,"profiles":[1e999]}',
    b'{"version":1,"profiles":[', b'\xff'])
def test_ambiguous_or_invalid_document_is_redacted(store, raw):
    store.path.write_bytes(raw)
    with pytest.raises(ProviderError) as error:
        store.profiles()
    assert error.value.__cause__ is None


@pytest.mark.parametrize('changes', [{'name': '\ud800'}, {'credential_ref': 42},
    {'capabilities': [['llm']]}, {'endpoint': 'https://[synthetic-private-marker'},
    {'unexpected_secret': 'synthetic-private-marker'}])
def test_invalid_profile_is_redacted_before_fingerprint_or_vault(store, changes):
    write(store, profile(**changes))
    with pytest.raises(ProviderError) as error:
        store.profiles()
    assert 'synthetic-private-marker' not in str(error.value)
    assert error.value.__cause__ is None


def test_duplicate_nested_fields(store):
    raw = json.dumps({'version': 1, 'profiles': [profile()]})
    store.path.write_text(raw.replace('"id": "sample"', '"id":"other","id": "sample"'), encoding='utf-8')
    with pytest.raises(ProviderError):
        store.profiles()


def test_hardlinked_profile_document_is_rejected(store, tmp_path):
    write(store, profile())
    try:
        os.link(store.path, tmp_path / 'alias.json')
    except OSError:
        pytest.skip('hard links unavailable in test filesystem')
    with pytest.raises(ProviderError):
        store.profiles()


def test_replacement_during_open_is_rejected(store, tmp_path, monkeypatch):
    write(store, profile())
    replacement = tmp_path / 'replacement.json'
    replacement.write_text('{"version":1,"profiles":[]}', encoding='utf-8')
    original_os_open, original_io_open = os.open, io.open
    triggered = False
    def before_open(path):
        nonlocal triggered
        if not triggered and Path(path) == store.path:
            triggered = True
            os.replace(replacement, store.path)
    def replacing_os_open(path, flags, *args, **kwargs):
        before_open(path)
        return original_os_open(path, flags, *args, **kwargs)
    def replacing_io_open(path, *args, **kwargs):
        before_open(path)
        return original_io_open(path, *args, **kwargs)
    monkeypatch.setattr(os, 'open', replacing_os_open)
    monkeypatch.setattr(io, 'open', replacing_io_open)
    with pytest.raises(ProviderError):
        store.profiles()
    assert triggered


def test_growth_after_admission_is_rejected(store, monkeypatch):
    write(store, profile())
    original_os_open, original_io_open = os.open, io.open
    triggered = False
    def before_open(path):
        nonlocal triggered
        if not triggered and Path(path) == store.path:
            triggered = True
            with original_io_open(store.path, 'ab') as stream:
                stream.write(b' ' * (MAX_REQUEST + 1))
    def growing_os_open(path, flags, *args, **kwargs):
        before_open(path)
        return original_os_open(path, flags, *args, **kwargs)
    def growing_io_open(path, *args, **kwargs):
        before_open(path)
        return original_io_open(path, *args, **kwargs)
    monkeypatch.setattr(os, 'open', growing_os_open)
    monkeypatch.setattr(io, 'open', growing_io_open)
    with pytest.raises(ProviderError):
        store.profiles()
    assert triggered


def test_initial_oversize_is_rejected(store):
    store.path.write_bytes(b' ' * (MAX_REQUEST + 1))
    with pytest.raises(ProviderError):
        store.profiles()


def test_duplicate_profile_ids_are_rejected(store):
    write(store, profile(), profile())
    with pytest.raises(ProviderError):
        store.profiles()


def test_missing_valid_unicode_and_redacted_export(store):
    assert store.profiles() == ()
    write(store, profile())
    result, = store.profiles()
    assert result.name == 'Український профіль'
    assert len(result.fingerprint) == 64
    assert len(result.credential_binding) == 64
    assert store.export_profiles()['profiles'][0]['credential_ref'] is None
