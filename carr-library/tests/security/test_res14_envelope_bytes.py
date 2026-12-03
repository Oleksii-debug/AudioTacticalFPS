"""Bind signed review, digest and retained state to the exact admitted bytes."""
import base64
import hashlib

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from carr_library.security._files import TrustError, json_bytes
from carr_library.security.anchors import Anchor
from carr_library.security.entitlements import (CONTEXT, MAX_ENVELOPE,
    EntitlementStore, PublicKey, TrustPolicy, verify_envelope)

NOW = 1_800_000_000
TERMS = 'a' * 64
NONCE = 'b' * 32


class MemoryAnchor:
    def __init__(self):
        self.value = Anchor()

    def load(self):
        return self.value

    def compare_and_set(self, expected, replacement, *, guard=lambda: None):
        assert self.value == expected
        guard()
        self.value = replacement


class SplitBytes(bytes):
    """The decoder sees a real signed envelope, but the buffer has other bytes."""
    def __new__(cls, actual, decoded):
        value = super().__new__(cls, actual)
        value.decoded = decoded
        return value

    def decode(self, *args, **kwargs):
        return self.decoded.decode(*args, **kwargs)


class PlainSubclass(bytes):
    pass


@pytest.fixture
def state(tmp_path):
    key = Ed25519PrivateKey.generate()
    public = PublicKey(key.public_key().public_bytes_raw())
    policy = TrustPolicy('resonance-test', 'synthetic', None, (public,),
                         frozenset({'v1'}), frozenset({'render'}))
    anchor = MemoryAnchor()
    store = EntitlementStore(tmp_path / 'client', policy, anchor, clock=lambda: NOW)

    def envelope(sequence=1, nonce=None, **changes):
        fields = dict(schema=1, product=policy.product, subject=policy.subject,
            device=None, entitlement_id='synthetic-grant', sequence=sequence,
            profile='renewable', issued_at=NOW-1, not_before=NOW-1,
            expires_at=NOW+600, offline_until=NOW+1200, refresh_interval=60,
            policy_version='v1', terms_sha256=TERMS, features=['render'],
            revoked=False, request_nonce=nonce)
        fields.update(changes)
        payload = json_bytes(fields)
        encode = lambda value: base64.b64encode(value).decode('ascii')
        return json_bytes(dict(version=1, kind='carr-entitlement', key_id=public.key_id,
            payload=encode(payload), signature=encode(key.sign(CONTEXT+payload))))

    return store, anchor, envelope


@pytest.mark.parametrize('route', ['verify', 'preview'])
@pytest.mark.parametrize('kind', ['split', 'plain-subclass'])
def test_verification_does_not_accept_a_second_representation(state, route, kind):
    store, _, envelope = state
    signed = envelope()
    raw = SplitBytes(b'not signed JSON', signed) if kind == 'split' else PlainSubclass(signed)
    with pytest.raises(TrustError, match='immutable'):
        if route == 'verify':
            verify_envelope(raw, store.policy, now=NOW)
        else:
            store.preview(raw)


@pytest.mark.parametrize('route', ['initial', 'manual', 'automatic'])
def test_split_buffer_cannot_advance_anchor_or_replace_files(state, route):
    store, anchor, envelope = state
    if route != 'initial':
        original = envelope()
        store.accept(original, reviewed_digest=hashlib.sha256(original).hexdigest(), accepted_terms=TERMS)
    else:
        original = None
    before = anchor.load()
    signed = envelope(1 if route == 'initial' else 2, NONCE if route == 'automatic' else None)
    bad = SplitBytes(b'not signed JSON', signed)
    kwargs = (dict(expected_nonce=NONCE) if route == 'automatic' else
              dict(reviewed_digest=hashlib.sha256(bad).hexdigest(), accepted_terms=TERMS))
    with pytest.raises(TrustError, match='immutable'):
        store.accept(bad, **kwargs)
    assert anchor.load() == before
    assert not store.pending_path.exists()
    if original is None:
        assert not store.current_path.exists()
    else:
        assert store.current_path.read_bytes() == original
        reopened = EntitlementStore(store.root, store.policy, anchor, clock=lambda: NOW)
        assert reopened.current().sequence == 1
        assert reopened.status().permits('render')


@pytest.mark.parametrize('factory', [lambda: None, lambda: 'text', lambda: bytearray(b'x'),
    lambda: memoryview(b'x'), lambda: b'x' * (MAX_ENVELOPE + 1), lambda: PlainSubclass(b'x')])
def test_bad_buffer_rejected_before_hash_and_local_lock(state, factory, monkeypatch):
    store, anchor, _ = state
    from carr_library.security import entitlements
    def unexpected(*args, **kwargs):
        pytest.fail('invalid representation reached digest or local lock')
    # Patch only this module's references; no broad hashlib mutation.
    class NoHash:
        sha256 = staticmethod(unexpected)
    monkeypatch.setattr(entitlements, 'hashlib', NoHash)
    monkeypatch.setattr(entitlements, 'locked', unexpected)
    with pytest.raises(TrustError, match='immutable'):
        store.accept(factory(), expected_nonce=NONCE)
    assert anchor.load() == Anchor()
    assert not store.pending_path.exists()
    assert not store.current_path.exists()


@pytest.mark.parametrize('route', ['manual', 'automatic'])
def test_exact_signed_bytes_remain_reopenable(state, route):
    store, anchor, envelope = state
    first = envelope()
    review = store.preview(first)
    assert review['sha256'] == hashlib.sha256(first).hexdigest()
    store.accept(first, reviewed_digest=review['sha256'], accepted_terms=TERMS)
    second = envelope(2, NONCE if route == 'automatic' else None)
    kwargs = (dict(expected_nonce=NONCE) if route == 'automatic' else
              dict(reviewed_digest=store.preview(second)['sha256']))
    assert store.accept(second, **kwargs).sequence == 2
    reopened = EntitlementStore(store.root, store.policy, anchor, clock=lambda: NOW)
    assert reopened.current().sequence == 2
    assert reopened.current_path.read_bytes() == second
    assert anchor.load().digest == hashlib.sha256(second).hexdigest()
    assert not reopened.pending_path.exists()


@pytest.mark.parametrize('kind', ['tampered', 'expired', 'wrong-nonce'])
def test_real_signature_expiry_and_nonce_rejections_preserve_state(state, kind):
    store, anchor, envelope = state
    first = envelope()
    store.accept(first, reviewed_digest=store.preview(first)['sha256'], accepted_terms=TERMS)
    before = anchor.load()
    if kind == 'expired':
        raw = envelope(2, NONCE, expires_at=NOW)
    elif kind == 'wrong-nonce':
        raw = envelope(2, 'c' * 32)
    else:
        import json
        value = json.loads(envelope(2, NONCE))
        signature = bytearray(base64.b64decode(value['signature']))
        signature[0] ^= 1
        value['signature'] = base64.b64encode(signature).decode('ascii')
        raw = json_bytes(value)
    with pytest.raises(TrustError):
        store.accept(raw, expected_nonce=NONCE)
    assert anchor.load() == before
    assert store.current_path.read_bytes() == first
    assert not store.pending_path.exists()
