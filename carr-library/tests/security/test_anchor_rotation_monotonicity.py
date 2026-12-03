"""Synthetic keys, real signatures and local files; no production vault or issuer."""
import base64
import errno
import json
from hashlib import sha256

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from carr_library.security import entitlements
from carr_library.security._files import TrustError, json_bytes
from carr_library.security.anchors import Anchor, WindowsVaultAnchor
from carr_library.security.entitlements import CONTEXT, EntitlementStore, PublicKey, ReplayError, TrustPolicy


class Vault:
    def __init__(self):
        self.values = {}
        self.writes = 0

    def get(self, reference, binding):
        return self.values[reference, binding]

    def put(self, reference, binding, value):
        self.values[reference, binding] = value
        self.writes += 1


def make_anchor(initial=Anchor()):
    vault = Vault()
    anchor = WindowsVaultAnchor('carr/provider/trust-test/' + '0' * 32, '1' * 64,
                               product='carr-test', profile_id='trust-test', vault=vault)
    vault.put(anchor.vault_reference, anchor.vault_binding, anchor.encode(initial))
    return anchor, vault


@pytest.mark.parametrize('digest', ['0' * 64, 'a' * 64, 'f' * 64])
def test_empty_sequence_cannot_have_digest(digest):
    with pytest.raises(TrustError):
        Anchor(0, digest, 0)
    with pytest.raises(TrustError):
        Anchor.decode(json_bytes(dict(version=1, sequence=0, digest=digest, max_utc=0)))


@pytest.mark.parametrize('sequence,clock', [(1, 0), (1, 10), (1, 11), (20, 10)])
def test_same_sequence_cannot_replace_digest(sequence, clock):
    initial = Anchor(sequence, 'a' * 64, 0)
    anchor, vault = make_anchor(initial)
    with pytest.raises(TrustError):
        anchor.compare_and_set(initial, Anchor(sequence, 'b' * 64, clock))
    assert vault.writes == 1
    assert anchor.load() == initial


@pytest.mark.parametrize('initial,replacement', [
    (Anchor(), Anchor(0, None, 10)),
    (Anchor(), Anchor(1, 'a' * 64, 10)),
    (Anchor(1, 'a' * 64, 10), Anchor(1, 'a' * 64, 11)),
    (Anchor(1, 'a' * 64, 10), Anchor(3, 'b' * 64, 11)),
])
def test_valid_anchor_transitions(initial, replacement):
    anchor, vault = make_anchor(initial)
    anchor.compare_and_set(initial, replacement)
    assert vault.writes == 2
    assert anchor.load() == replacement


NOW = 1_800_000_000


def signed(key, sequence, **changes):
    value = dict(schema=1, product='carr-test', entitlement_id='grant-one',
                 subject='subject', device='device', sequence=sequence, profile='renewable',
                 issued_at=NOW, not_before=NOW, expires_at=NOW + 100,
                 offline_until=NOW + 200, refresh_interval=60, policy_version='v1',
                 terms_sha256='a' * 64, features=['render'], revoked=False, request_nonce=None)
    value.update(changes)
    payload = json_bytes(value)
    return json_bytes(dict(version=1, kind='carr-entitlement',
        key_id=sha256(key.public_key().public_bytes_raw()).hexdigest(),
        payload=base64.b64encode(payload).decode('ascii'),
        signature=base64.b64encode(key.sign(CONTEXT + payload)).decode('ascii')))


def reviewed(store, raw):
    return store.accept(raw, reviewed_digest=sha256(raw).hexdigest(),
                        accepted_terms=store.preview(raw)['terms_sha256'])


def rotated_store(tmp_path):
    old, new = (Ed25519PrivateKey.generate() for _ in range(2))
    policy = TrustPolicy('carr-test', 'subject', 'device',
        (PublicKey(old.public_key().public_bytes_raw(), 1),
         PublicKey(new.public_key().public_bytes_raw(), 2)),
        frozenset({'v1'}), frozenset({'render'}))
    anchor, vault = make_anchor()
    store = EntitlementStore(tmp_path, policy, anchor, clock=lambda: NOW)
    reviewed(store, signed(old, 1))
    current = signed(new, 2, request_nonce='b' * 32)
    store.accept(current, expected_nonce='b' * 32)
    return old, new, store, current, vault


@pytest.mark.parametrize('automatic,revoked', [(False, False), (False, True), (True, False), (True, True)])
def test_key_rotation_cannot_backslide_even_with_review(tmp_path, automatic, revoked):
    old, _, store, current, vault = rotated_store(tmp_path)
    writes = vault.writes
    candidate = signed(old, 3, revoked=revoked, request_nonce='c' * 32 if automatic else None)
    with pytest.raises(ReplayError):
        if automatic:
            store.accept(candidate, expected_nonce='c' * 32)
        else:
            reviewed(store, candidate)
    assert vault.writes == writes
    assert store.current_path.read_bytes() == current
    assert not store.pending_path.exists()
    assert store.current().key_generation == 2
    assert store.status().permits('data.export')


@pytest.mark.parametrize('automatic', [False, True])
def test_current_key_can_advance_after_rotation(tmp_path, automatic):
    _, new, store, _, _ = rotated_store(tmp_path)
    candidate = signed(new, 3, request_nonce='c' * 32 if automatic else None)
    if automatic:
        store.accept(candidate, expected_nonce='c' * 32)
    else:
        reviewed(store, candidate)
    assert store.current().sequence == 3
    assert store.current_path.read_bytes() == candidate


@pytest.mark.parametrize('change', [dict(expires_at=NOW, offline_until=NOW + 200), dict(device='other')])
def test_invalid_signed_import_preserves_rotated_state(tmp_path, change):
    _, new, store, current, vault = rotated_store(tmp_path)
    writes = vault.writes
    candidate = signed(new, 3, **change)
    with pytest.raises(TrustError):
        reviewed(store, candidate)
    assert store.current_path.read_bytes() == current
    assert vault.writes == writes
    assert store.status().permits('data.read')


@pytest.mark.parametrize('point', ['before-anchor', 'after-anchor'])
def test_rotated_grant_recovers_after_publication_fault(tmp_path, monkeypatch, point):
    _, new, store, current, vault = rotated_store(tmp_path)
    candidate = signed(new, 3)
    before = store.anchor.load()
    if point == 'before-anchor':
        def fail(*args):
            raise OSError(errno.ENOSPC, 'synthetic vault write failure')
        monkeypatch.setattr(vault, 'put', fail)
    else:
        actual = entitlements.atomic_write
        def fail(path, raw):
            if path == store.current_path:
                raise OSError(errno.ENOSPC, 'synthetic current publication failure')
            return actual(path, raw)
        monkeypatch.setattr(entitlements, 'atomic_write', fail)
    with pytest.raises((OSError, TrustError)):
        reviewed(store, candidate)
    assert store.current_path.read_bytes() == current
    assert store.pending_path.read_bytes() == candidate
    assert store.anchor.load().digest == (before.digest if point == 'before-anchor' else sha256(candidate).hexdigest())
    monkeypatch.undo()
    restarted = EntitlementStore(tmp_path, store.policy, store.anchor, clock=lambda: NOW)
    assert restarted.current().sequence == (2 if point == 'before-anchor' else 3)
    assert restarted.current_path.read_bytes() == (current if point == 'before-anchor' else candidate)
    if point == 'before-anchor':
        reviewed(restarted, candidate)
    assert restarted.current().sequence == 3
    assert restarted.current_path.read_bytes() == candidate
    assert not restarted.pending_path.exists()


def test_tampered_signature_cannot_change_rotated_state(tmp_path):
    _, new, store, current, vault = rotated_store(tmp_path)
    writes = vault.writes
    item = json.loads(signed(new, 3))
    signature = bytearray(base64.b64decode(item['signature']))
    signature[0] ^= 1
    item['signature'] = base64.b64encode(signature).decode('ascii')
    candidate = json_bytes(item)
    with pytest.raises(TrustError, match='signature verification failed'):
        store.accept(candidate, reviewed_digest=sha256(candidate).hexdigest())
    assert store.current_path.read_bytes() == current
    assert vault.writes == writes
    assert not store.pending_path.exists()


@pytest.mark.parametrize('elapsed,mode,allowed', [(150, 'offline-grace', True), (200, 'expired', False)])
def test_offline_expiry_preserves_data_access_after_rotation(tmp_path, elapsed, mode, allowed):
    _, _, store, current, _ = rotated_store(tmp_path)
    store.clock = lambda: NOW + elapsed
    status = store.status()
    assert status.mode == mode
    assert status.permits('render') is allowed
    for action in ('data.read', 'data.open', 'data.save', 'data.export', 'data.backup', 'data.restore', 'data.recover', 'settings.read', 'settings.write', 'job.finish_active'):
        assert store.begin(action).sequence == 2
    assert store.current_path.read_bytes() == current
