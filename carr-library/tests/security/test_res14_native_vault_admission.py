"""Native source-only Windows vault tests; exclusively synthetic credentials.

Use unique target identities and remove only the records created by each test.
No application installation, network requests or real account credentials.
"""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
import uuid

import pytest

from carr_library.providers import ProviderError, WindowsCredentialVault
from carr_library.security.anchors import Anchor, AnchorUnavailable, WindowsVaultAnchor
from carr_library.security._files import TrustError


@pytest.fixture
def native():
    assert os.name == 'nt', 'This required vault gate must execute on Windows.'
    return WindowsCredentialVault()


@pytest.fixture
def identity(native):
    reference = 'url-api-' + uuid.uuid4().hex
    binding = sha256(b'res14 synthetic binding one').hexdigest()
    try:
        yield reference, binding
    finally:
        native.delete(reference, binding)


@pytest.mark.parametrize('value', ['x', 'abc-123_~', 'a' * 2400, '\u00e9' * 1200])
def test_exact_native_credential_bytes_roundtrip(native, identity, value):
    native.put(*identity, value)
    assert native.get(*identity) == value
    assert WindowsCredentialVault().get(*identity) == value


@pytest.mark.parametrize('value', ['', 'a' * 2401, '\u00e9' * 1201,
                                    'two words', 'a\tb', 'a\nb', 'a\0b', 'a\rb'])
def test_invalid_credential_cannot_replace_existing_value(native, identity, value):
    native.put(*identity, 'synthetic-original')
    with pytest.raises(ProviderError):
        native.put(*identity, value)
    assert native.get(*identity) == 'synthetic-original'


@pytest.mark.parametrize('operation', ['put', 'get', 'delete'])
@pytest.mark.parametrize('which', ['reference', 'binding'])
def test_invalid_native_identity_rejected_before_use(native, identity, operation, which):
    reference, binding = identity
    if which == 'reference':
        reference += '/invalid'
    else:
        binding = 'z' * 64
    args = (reference, binding, 'synthetic') if operation == 'put' else (reference, binding)
    with pytest.raises(ProviderError):
        getattr(native, operation)(*args)


def test_distinct_bindings_isolate_same_reference(native, identity):
    reference, binding = identity
    other = sha256(b'res14 synthetic binding two').hexdigest()
    native.put(reference, binding, 'synthetic-first')
    try:
        with pytest.raises(ProviderError):
            native.get(reference, other)
        native.put(reference, other, 'synthetic-second')
        assert native.get(reference, binding) == 'synthetic-first'
        assert native.get(reference, other) == 'synthetic-second'
        native.delete(reference, other)
        with pytest.raises(ProviderError):
            native.get(reference, other)
        assert native.get(reference, binding) == 'synthetic-first'
    finally:
        native.delete(reference, other)


def test_delete_is_idempotent_and_missing_has_no_fallback(native, identity):
    native.put(*identity, 'synthetic-removable')
    native.delete(*identity)
    native.delete(*identity)
    with pytest.raises(ProviderError):
        native.get(*identity)


@pytest.fixture
def anchor(native):
    reference = 'carr/provider/res14-native-test/' + uuid.uuid4().hex
    binding = sha256(b'res14 synthetic installation').hexdigest()
    store = WindowsVaultAnchor(reference, binding, product='carr-test',
                               profile_id='res14-native-test', vault=native)
    try:
        yield store
    finally:
        native.delete(store.vault_reference, store.vault_binding)


def test_unprovisioned_native_anchor_cannot_reset_itself(anchor):
    with pytest.raises(AnchorUnavailable):
        anchor.load()
    with pytest.raises(AnchorUnavailable):
        anchor.compare_and_set(Anchor(), Anchor(1, 'a' * 64, 10))
    with pytest.raises(ProviderError):
        anchor.vault.get(anchor.vault_reference, anchor.vault_binding)


@pytest.mark.parametrize('replacement', [
    Anchor(1, 'a' * 64, 10),   # sequence rollback
    Anchor(2, 'b' * 64, 9),    # time rollback
    Anchor(2, 'c' * 64, 10),   # digest substitution at same sequence
])
def test_native_anchor_rejects_nonmonotonic_replacement(anchor, replacement):
    current = Anchor(2, 'b' * 64, 10)
    anchor.vault.put(anchor.vault_reference, anchor.vault_binding, anchor.encode(current))
    with pytest.raises(TrustError):
        anchor.compare_and_set(current, replacement)
    assert anchor.load() == current


def test_native_anchor_stale_compare_and_set_does_not_replace(anchor):
    initial = Anchor(1, 'a' * 64, 10)
    newer = Anchor(2, 'b' * 64, 20)
    anchor.vault.put(anchor.vault_reference, anchor.vault_binding, anchor.encode(initial))
    anchor.compare_and_set(initial, newer)
    with pytest.raises(AnchorUnavailable):
        anchor.compare_and_set(initial, Anchor(3, 'c' * 64, 30))
    assert anchor.load() == newer


def test_native_anchor_guard_can_cancel_before_publication(anchor):
    initial = Anchor(1, 'a' * 64, 10)
    anchor.vault.put(anchor.vault_reference, anchor.vault_binding, anchor.encode(initial))
    def cancel():
        raise InterruptedError('synthetic cancellation')
    with pytest.raises(InterruptedError):
        anchor.compare_and_set(initial, Anchor(2, 'b' * 64, 20), guard=cancel)
    assert anchor.load() == initial


def test_native_anchor_rejects_malformed_and_wrong_identity(anchor):
    for value in ('not-an-anchor', '{"version":1}', anchor.encode(Anchor()).replace(
            '"product":"carr-test"', '"product":"other-test"')):
        anchor.vault.put(anchor.vault_reference, anchor.vault_binding, value)
        with pytest.raises(AnchorUnavailable):
            anchor.load()


def test_native_anchor_survives_fresh_process(anchor):
    initial = Anchor(1, 'a' * 64, 10)
    anchor.vault.put(anchor.vault_reference, anchor.vault_binding, anchor.encode(initial))
    source = Path(__file__).resolve().parents[2] / 'src'
    code = """
import sys
sys.path.insert(0, sys.argv[1])
from carr_library.security.anchors import Anchor, WindowsVaultAnchor
store = WindowsVaultAnchor(sys.argv[2], sys.argv[3], product='carr-test',
                          profile_id='res14-native-test')
initial = Anchor(1, 'a' * 64, 10)
assert store.load() == initial
store.compare_and_set(initial, Anchor(2, 'b' * 64, 20))
"""
    result = subprocess.run([sys.executable, '-I', '-B', '-c', code, str(source),
                             anchor.reference, anchor.binding],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert anchor.load() == Anchor(2, 'b' * 64, 20)
