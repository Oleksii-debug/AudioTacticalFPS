"""Synthetic Win32 credential API boundary; no real keys or OS vault needed."""
import ctypes
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from carr_library import providers

REF = 'url-api-' + 'a' * 32
BINDING = 'b' * 64
TARGET = 'UniversalResearchLibrary/' + REF + '/' + BINDING


@pytest.fixture
def native(monkeypatch):
    api = SimpleNamespace(CredWriteW=Mock(return_value=1), CredReadW=Mock(return_value=1),
                          CredDeleteW=Mock(return_value=1), CredFree=Mock())
    monkeypatch.setattr(providers, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(providers.ctypes, 'WinDLL', lambda *args, **kw: api, raising=False)
    vault = providers.WindowsCredentialVault()
    return vault, api


def supply(native, raw, *, target=TARGET, kind=1, declared=None, null_blob=False):
    vault, api = native
    data = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
    record = vault.Credential(Type=kind, TargetName=target,
                              CredentialBlobSize=len(raw) if declared is None else declared,
                              CredentialBlob=None if null_blob else data)
    pointer = ctypes.pointer(record)

    def read(_target, _kind, _flags, out):
        ctypes.cast(out, ctypes.POINTER(ctypes.POINTER(vault.Credential)))[0] = pointer
        return 1

    api.CredReadW.side_effect = read
    return data


@pytest.mark.parametrize('secret', ['', 'bad key', 'bad\x00key', '\tkey', 'a' * 2401,
                                    'ї' * 1201, '\ud800', None, b'not-text'])
def test_invalid_write_is_safe_and_does_not_call_os(native, secret):
    vault, api = native
    with pytest.raises(providers.ProviderError, match='API key is empty'):
        vault.put(REF, BINDING, secret)
    api.CredWriteW.assert_not_called()


@pytest.mark.parametrize('reference,binding', [(None, BINDING), (REF, 5), (b'bytes', BINDING),
                                               (REF, []), ('other', BINDING), (REF, 'bad')])
def test_invalid_identity_does_not_enter_native_api(native, reference, binding):
    vault, api = native
    for action in (lambda: vault.put(reference, binding, 'synthetic-key'),
                   lambda: vault.get(reference, binding), lambda: vault.delete(reference, binding)):
        with pytest.raises(providers.ProviderError, match='Invalid credential identity'):
            action()
    api.CredWriteW.assert_not_called()
    api.CredReadW.assert_not_called()
    api.CredDeleteW.assert_not_called()


@pytest.mark.parametrize('raw', [b'key with spaces', b'key\x00tail', b'key\nnext', b'\x1fkey', b'\xff'])
def test_invalid_native_bytes_are_rejected_and_wiped(native, raw):
    vault, api = native
    data = supply(native, raw)
    with pytest.raises(providers.ProviderError, match='saved credential has an invalid format'):
        vault.get(REF, BINDING)
    assert bytes(data) == b'\0' * len(raw)
    api.CredFree.assert_called_once()


@pytest.mark.parametrize('raw', [b'a', b'a' * 2400, 'ключ-ї'.encode('utf-8'), b'{"version":1}'])
def test_valid_native_bytes_roundtrip_and_are_wiped(native, raw):
    vault, api = native
    data = supply(native, raw)
    assert vault.get(REF, BINDING) == raw.decode('utf-8')
    assert bytes(data) == b'\0' * len(raw)
    api.CredFree.assert_called_once()
    vault.put(REF, BINDING, raw.decode('utf-8'))
    api.CredWriteW.assert_called_once()


def test_success_with_null_native_pointer_fails_closed(native):
    vault, api = native
    with pytest.raises(providers.ProviderError, match='saved credential has an invalid format'):
        vault.get(REF, BINDING)
    api.CredFree.assert_not_called()


@pytest.mark.parametrize('kwargs', [{'target': 'foreign'}, {'kind': 2}, {'declared': 0},
                                    {'declared': 2401}, {'null_blob': True}])
def test_invalid_native_record_freed_without_unsafe_read(native, kwargs):
    vault, api = native
    supply(native, b'synthetic-key', **kwargs)
    with pytest.raises(providers.ProviderError, match='saved credential has an invalid format'):
        vault.get(REF, BINDING)
    api.CredFree.assert_called_once()


def test_native_unavailable_is_not_confused_with_malformed_record(native):
    vault, api = native
    api.CredReadW.return_value = 0
    with pytest.raises(providers.ProviderError, match='API key is unavailable'):
        vault.get(REF, BINDING)
    api.CredFree.assert_not_called()
