"""Synthetic credential store, real protected-state JSON and monotonic checks."""
from hashlib import sha256

import pytest

from carr_library.security._files import TrustError, json_bytes
from carr_library.security.anchors import Anchor, AnchorUnavailable, WindowsVaultAnchor
from carr_library.security.credentials import anchor_vault_identity, validate_profile_id, validate_reference

PROFILE = 'trust-test'
REFERENCE = 'carr/provider/' + PROFILE + '/' + '0' * 32
BINDING = '1' * 64
PRODUCT = 'carr-test'


class Vault:
    def __init__(self):
        self.values = {}
        self.writes = 0

    def get(self, reference, binding):
        return self.values[reference, binding]

    def put(self, reference, binding, value):
        self.values[reference, binding] = value
        self.writes += 1


class StringSubclass(str):
    pass


class RedirectedReference(str):
    def rsplit(self, *args):
        return [PROFILE, 'f' * 32]


class EqualDigest(str):
    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False


class ReencodedValue(str):
    def encode(self, *args):
        return canonical_value(Anchor(3, 'b' * 64, 4)).encode('ascii')


def canonical_value(anchor):
    return json_bytes({'version': 1, 'kind': 'carr-protected-anchor',
                       'product': PRODUCT, 'profile_id': PROFILE, 'binding': BINDING,
                       'anchor': {'sequence': anchor.sequence, 'digest': anchor.digest,
                                  'max_utc': anchor.max_utc}}).decode('ascii')


def make(initial=Anchor()):
    vault = Vault()
    adapter = WindowsVaultAnchor(REFERENCE, BINDING, product=PRODUCT,
                                 profile_id=PROFILE, vault=vault)
    vault.put(adapter.vault_reference, adapter.vault_binding, adapter.encode(initial))
    return adapter, vault


@pytest.mark.parametrize('value', [StringSubclass(PROFILE), '', 'a/b', 'a' * 81, None])
def test_profile_requires_ordinary_string(value):
    with pytest.raises(ValueError, match='Invalid trusted-client profile identity'):
        validate_profile_id(value)


@pytest.mark.parametrize('value', [StringSubclass(REFERENCE), RedirectedReference(REFERENCE),
                                  REFERENCE[:-1], REFERENCE.replace(PROFILE, 'other'), None])
def test_reference_requires_ordinary_string(value):
    with pytest.raises(PermissionError, match='another provider profile'):
        validate_reference(value, PROFILE)


def test_reference_cannot_redirect_native_identity():
    with pytest.raises(PermissionError):
        anchor_vault_identity(RedirectedReference(REFERENCE), BINDING,
                              product=PRODUCT, profile_id=PROFILE)


@pytest.mark.parametrize('field,value', [
    ('product', StringSubclass(PRODUCT)), ('binding', StringSubclass(BINDING)),
    ('profile_id', StringSubclass(PROFILE)), ('reference', RedirectedReference(REFERENCE)),
])
def test_constructor_rejects_noncanonical_identity_before_vault_access(field, value):
    args = dict(reference=REFERENCE, binding=BINDING, product=PRODUCT, profile_id=PROFILE)
    args[field] = value
    vault = Vault()
    with pytest.raises(TrustError):
        WindowsVaultAnchor(**args, vault=vault)
    assert vault.values == {}
    assert vault.writes == 0


@pytest.mark.parametrize('product,binding', [(StringSubclass(PRODUCT), BINDING),
                                           (PRODUCT, StringSubclass(BINDING)),
                                           ('bad/name', BINDING), (PRODUCT, 'not-a-digest')])
def test_direct_vault_identity_rejects_invalid_context(product, binding):
    with pytest.raises(TrustError, match='Invalid protected anchor identity'):
        anchor_vault_identity(REFERENCE, binding, product=product, profile_id=PROFILE)


@pytest.mark.parametrize('digest', [StringSubclass('a' * 64), EqualDigest('a' * 64)])
def test_anchor_digest_requires_ordinary_string(digest):
    with pytest.raises(TrustError, match='Invalid protected state anchor'):
        Anchor(1, digest, 1)


def test_same_sequence_cannot_be_substituted_using_custom_equality():
    initial = Anchor(1, 'a' * 64, 1)
    adapter, vault = make(initial)
    with pytest.raises(TrustError):
        adapter.compare_and_set(initial, Anchor(1, EqualDigest('b' * 64), 2))
    assert adapter.load() == initial
    assert vault.writes == 1


def test_expected_digest_cannot_forge_compare_and_set():
    initial = Anchor(1, 'a' * 64, 1)
    adapter, vault = make(initial)
    with pytest.raises(TrustError):
        adapter.compare_and_set(Anchor(1, EqualDigest('b' * 64), 1), Anchor(2, 'c' * 64, 2))
    assert adapter.load() == initial
    assert vault.writes == 1


@pytest.mark.parametrize('stored', [StringSubclass(canonical_value(Anchor())),
                                  ReencodedValue('synthetic-private-value'),
                                  '', 'x' * 2049, b'not a string', '\u2603', None])
def test_untrusted_vault_result_rejected_without_reflecting_contents(stored):
    adapter, vault = make()
    vault.values[adapter.vault_reference, adapter.vault_binding] = stored
    with pytest.raises(AnchorUnavailable, match='Owner recovery is required') as error:
        adapter.load()
    assert 'synthetic-private-value' not in str(error.value)
    assert vault.writes == 1


@pytest.mark.parametrize('initial,replacement', [
    (Anchor(), Anchor(0, None, 10)),
    (Anchor(), Anchor(1, 'a' * 64, 10)),
    (Anchor(1, 'a' * 64, 10), Anchor(1, 'a' * 64, 11)),
    (Anchor(1, 'a' * 64, 10), Anchor(3, 'b' * 64, 11)),
])
def test_valid_state_transitions_and_reopen(initial, replacement):
    adapter, vault = make(initial)
    adapter.compare_and_set(initial, replacement)
    reopened = WindowsVaultAnchor(REFERENCE, BINDING, product=PRODUCT,
                                  profile_id=PROFILE, vault=vault)
    assert reopened.load() == replacement
    assert vault.writes == 2
    assert Anchor.decode(replacement.encode()) == replacement


@pytest.mark.parametrize('replacement', [Anchor(1, 'b' * 64, 2), Anchor(0, None, 2),
                                        Anchor(2, 'b' * 64, 0)])
def test_existing_monotonicity_rejection(replacement):
    initial = Anchor(1, 'a' * 64, 1)
    adapter, vault = make(initial)
    with pytest.raises(TrustError):
        adapter.compare_and_set(initial, replacement)
    assert vault.writes == 1
    assert adapter.load() == initial


def test_guard_cancellation_does_not_publish():
    initial = Anchor(1, 'a' * 64, 1)
    adapter, vault = make(initial)
    def cancel():
        raise TrustError('cancelled')
    with pytest.raises(TrustError, match='cancelled'):
        adapter.compare_and_set(initial, Anchor(2, 'b' * 64, 2), guard=cancel)
    assert vault.writes == 1
    assert adapter.load() == initial


def test_missing_vault_state_never_reprovisions():
    adapter, vault = make()
    vault.values.clear()
    with pytest.raises(AnchorUnavailable):
        adapter.compare_and_set(Anchor(), Anchor(1, 'a' * 64, 1))
    assert vault.values == {}
    assert vault.writes == 1


def test_canonical_identity_remains_byte_compatible_and_domain_separated():
    reference, binding = anchor_vault_identity(REFERENCE, BINDING, product=PRODUCT, profile_id=PROFILE)
    assert reference == 'url-api-' + '0' * 32
    assert binding == sha256(json_bytes({'kind': 'carr-protected-anchor-vault-v1',
                                        'product': PRODUCT, 'profile_id': PROFILE,
                                        'reference': REFERENCE,
                                        'installation_binding': BINDING})).hexdigest()
    for args in ({'product': 'other-product'}, {'binding': '2' * 64},
                 {'profile_id': 'other', 'reference': REFERENCE.replace(PROFILE, 'other')}):
        values = dict(reference=REFERENCE, binding=BINDING, product=PRODUCT, profile_id=PROFILE)
        values.update(args)
        assert anchor_vault_identity(**values)[1] != binding
