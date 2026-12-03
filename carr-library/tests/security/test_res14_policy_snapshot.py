"""Synthetic owner configuration and actual Ed25519 verification, no network."""
import base64
from dataclasses import replace

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from carr_library.security._files import TrustError, json_bytes
from carr_library.security.entitlements import CONTEXT, PublicKey, TrustPolicy, verify_envelope

NOW = 1_800_000_000


def public(key):
    return PublicKey(key.public_key().public_bytes_raw())


def policy(key, **changes):
    values = dict(product='carr-test', subject='synthetic', device=None,
                  keys=(public(key),), policy_versions=frozenset({'policy-1'}),
                  features=frozenset({'render'}))
    values.update(changes)
    return TrustPolicy(**values)


def signed(key, **changes):
    value = dict(schema=1, product='carr-test', entitlement_id='grant', subject='synthetic',
                 device=None, sequence=1, profile='perpetual', issued_at=NOW, not_before=NOW,
                 expires_at=None, offline_until=None, refresh_interval=None, policy_version='policy-1',
                 terms_sha256='a'*64, features=['render'], revoked=False, request_nonce=None)
    value.update(changes)
    raw = json_bytes(value)
    return json_bytes(dict(version=1, kind='carr-entitlement', key_id=public(key).key_id,
                           payload=base64.b64encode(raw).decode('ascii'),
                           signature=base64.b64encode(key.sign(CONTEXT+raw)).decode('ascii')))


def test_original_key_list_cannot_expand_or_remove_trust():
    owner, other = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    supplied = [public(owner)]
    trusted = policy(owner, keys=supplied)
    supplied.append(public(other))
    with pytest.raises(TrustError, match='unknown publisher key'):
        verify_envelope(signed(other), trusted, now=NOW)
    supplied.clear()
    assert verify_envelope(signed(owner), trusted, now=NOW).key_id == public(owner).key_id


@pytest.mark.parametrize('field,added,removed,change', [
    ('policy_versions', 'policy-2', 'policy-1', {'policy_version': 'policy-2'}),
    ('features', 'translate', 'render', {'features': ['translate']}),
])
def test_original_set_cannot_expand_or_remove_policy(field, added, removed, change):
    owner = Ed25519PrivateKey.generate()
    supplied = {removed}
    trusted = policy(owner, **{field: supplied})
    supplied.add(added)
    with pytest.raises(TrustError):
        verify_envelope(signed(owner, **change), trusted, now=NOW)
    supplied.remove(removed)
    assert verify_envelope(signed(owner), trusted, now=NOW).sequence == 1


@pytest.mark.parametrize('field', ['policy_versions', 'features'])
@pytest.mark.parametrize('malformed', ['policy-1', b'policy-1', {'policy-1': True}, None, 7])
def test_reject_non_collection_authority(field, malformed):
    with pytest.raises(TrustError):
        policy(Ed25519PrivateKey.generate(), **{field: malformed})


@pytest.mark.parametrize('kind', ['none', 'string', 'mapping', 'foreign', 'empty', 'duplicate', 'oversize'])
def test_invalid_keyring_reports_fixed_trust_error(kind):
    owner = Ed25519PrivateKey.generate()
    key = public(owner)
    choices = dict(none=None, string='bad', mapping={key: True}, foreign=[object()],
                   empty=[], duplicate=[key, key], oversize=[key]*17)
    with pytest.raises(TrustError, match='independently trusted public keyring'):
        policy(owner, keys=choices[kind])


@pytest.mark.parametrize('collection', [list, tuple, set, frozenset])
def test_valid_collection_inputs_are_immutable_and_verify(collection):
    owner = Ed25519PrivateKey.generate()
    trusted = policy(owner, keys=[public(owner)], policy_versions=collection(['policy-1']),
                     features=collection(['render']))
    assert type(trusted.keys) is tuple
    assert type(trusted.policy_versions) is frozenset
    assert type(trusted.features) is frozenset
    assert verify_envelope(signed(owner), trusted, now=NOW).features == frozenset({'render'})


def test_explicit_replacement_preserves_old_policy_and_allows_key_rotation():
    old, new = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    original = policy(old)
    rotated = replace(original, keys=original.keys+(public(new),))
    with pytest.raises(TrustError, match='unknown publisher key'):
        verify_envelope(signed(new), original, now=NOW)
    assert verify_envelope(signed(new), rotated, now=NOW).key_id == public(new).key_id
    assert verify_envelope(signed(old), rotated, now=NOW).key_id == public(old).key_id


@pytest.mark.parametrize('field,value', [('policy_versions', []), ('policy_versions', ['x']*17),
                                        ('features', ['x']*129), ('features', ['bad space']),
                                        ('policy_versions', [True])])
def test_existing_identity_and_size_limits_remain(field, value):
    with pytest.raises(TrustError):
        policy(Ed25519PrivateKey.generate(), **{field: value})


@pytest.mark.parametrize('field,value', [('policy_versions', 'policy1'), ('features', 'render')])
def test_alphanumeric_string_is_not_an_authority_collection(field, value):
    with pytest.raises(TrustError):
        policy(Ed25519PrivateKey.generate(), **{field: value})


def test_policy_version_membership_is_exact_after_snapshot():
    owner = Ed25519PrivateKey.generate()
    trusted = policy(owner, policy_versions=['policy1'])
    with pytest.raises(TrustError, match='owner policy version'):
        verify_envelope(signed(owner, policy_version='policy'), trusted, now=NOW)
    assert verify_envelope(signed(owner, policy_version='policy1'), trusted, now=NOW).sequence == 1


@pytest.mark.parametrize('kind', ['expired', 'tampered-signature', 'wrong-nonce', 'retired-key'])
def test_snapshot_retains_signed_envelope_security_controls(kind):
    import json
    owner = Ed25519PrivateKey.generate()
    trusted = policy(owner)
    raw, options = signed(owner), {}
    if kind == 'expired':
        raw = signed(owner, profile='renewable', issued_at=NOW-100, not_before=NOW-100,
                     expires_at=NOW-1, offline_until=NOW+100, refresh_interval=60)
    elif kind == 'tampered-signature':
        item = json.loads(raw)
        signature = bytearray(base64.b64decode(item['signature']))
        signature[0] ^= 1
        item['signature'] = base64.b64encode(signature).decode('ascii')
        raw = json_bytes(item)
    elif kind == 'wrong-nonce':
        raw = signed(owner, request_nonce='b'*32)
        options['expected_nonce'] = 'c'*32
    else:
        trusted = replace(trusted, minimum_key_generation=2)
    with pytest.raises(TrustError):
        verify_envelope(raw, trusted, now=NOW, **options)
