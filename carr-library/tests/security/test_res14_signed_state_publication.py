"""Exercise actual Ed25519 admission and crash recovery through trusted files."""
import base64
import hashlib
import json
import os
import stat

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from carr_library.security import _files as files
from carr_library.security.anchors import Anchor, WindowsVaultAnchor
from carr_library.security.entitlements import (CONTEXT, EntitlementStore,
    PROTECTED, PublicKey, TrustPolicy)

NOW = 1_700_000_000
TERMS = 'a' * 64


class SyntheticVault:
    def __init__(self):
        self.values = {}

    def get(self, reference, binding):
        return self.values[reference, binding]

    def put(self, reference, binding, value):
        self.values[reference, binding] = value


@pytest.fixture
def signed_state(tmp_path):
    key = Ed25519PrivateKey.generate()
    public = PublicKey(key.public_key().public_bytes_raw())
    policy = TrustPolicy('resonance', 'synthetic-user', None, (public,),
        frozenset({'test-policy'}), frozenset({'render'}))
    vault = SyntheticVault()
    anchor = WindowsVaultAnchor('carr/provider/test/' + '1' * 32, '2' * 64,
        product=policy.product, profile_id='test', vault=vault)
    vault.put(anchor.vault_reference, anchor.vault_binding, anchor.encode(Anchor()))
    now = [NOW]
    def reopen():
        return EntitlementStore(tmp_path, policy, anchor, clock=lambda: now[0])
    def sign(sequence, **changes):
        payload = dict(schema=1, product=policy.product, entitlement_id='test-grant',
            subject=policy.subject, device=None, sequence=sequence, profile='renewable',
            issued_at=NOW-100, not_before=NOW-100, expires_at=NOW+1000,
            offline_until=NOW+2000, refresh_interval=300,
            policy_version='test-policy', terms_sha256=TERMS, features=['render'],
            revoked=False, request_nonce=None)
        payload.update(changes)
        raw = files.json_bytes(payload)
        return files.json_bytes(dict(version=1, kind='carr-entitlement',
            key_id=public.key_id, payload=base64.b64encode(raw).decode('ascii'),
            signature=base64.b64encode(key.sign(CONTEXT+raw)).decode('ascii')))
    def accept(store, raw):
        return store.accept(raw, reviewed_digest=hashlib.sha256(raw).hexdigest(),
                            accepted_terms=TERMS)
    old = sign(1)
    assert accept(reopen(), old).sequence == 1
    return reopen, anchor, sign, accept, old, now


@pytest.mark.parametrize('phase', ['pending', 'current'])
@pytest.mark.parametrize('mutation', ['rewrite', 'append'])
@pytest.mark.skipif(os.name != 'posix', reason='POSIX staged-file mutation fixture')
def test_signed_publication_recovers_exact_grant(signed_state, monkeypatch, phase, mutation):
    reopen, anchor, sign, accept, old, _ = signed_state
    new = sign(2)
    store = reopen()
    real_sync = os.fsync
    count = 0
    def sync(fd):
        nonlocal count
        real_sync(fd)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return
        count += 1
        if count != (1 if phase == 'pending' else 2):
            return
        stage, = store.root.glob('.trust-*')
        if mutation == 'rewrite':
            stage.write_bytes(b'corrupt')
        else:
            with stage.open('ab') as stream:
                stream.write(b'corrupt')
    with monkeypatch.context() as m:
        m.setattr(files.os, 'fsync', sync)
        with pytest.raises(files.TrustError):
            accept(store, new)
    assert store.current_path.read_bytes() == old
    if phase == 'pending':
        assert anchor.load().sequence == 1
        assert not store.pending_path.exists()
        assert reopen().current().sequence == 1
        assert accept(reopen(), new).sequence == 2
    else:
        assert anchor.load().sequence == 2
        assert store.pending_path.read_bytes() == new
        assert reopen().current().sequence == 2
    assert store.current_path.read_bytes() == new
    assert anchor.load().digest == hashlib.sha256(new).hexdigest()
    assert not store.pending_path.exists()
    assert reopen().status().permits('render')


@pytest.mark.parametrize('kind', ['signature', 'expired', 'future', 'wrong_subject'])
def test_invalid_signed_metadata_never_advances_state(signed_state, kind):
    reopen, anchor, sign, accept, old, _ = signed_state
    store = reopen()
    if kind == 'signature':
        value = json.loads(sign(2))
        signature = bytearray(base64.b64decode(value['signature']))
        signature[0] ^= 1
        value['signature'] = base64.b64encode(signature).decode('ascii')
        raw = files.json_bytes(value)
    elif kind == 'expired':
        raw = sign(2, expires_at=NOW-1, offline_until=NOW+200)
    elif kind == 'future':
        raw = sign(2, not_before=NOW+1)
    else:
        raw = sign(2, subject='other')
    previous = anchor.load()
    with pytest.raises(files.TrustError):
        accept(store, raw)
    assert anchor.load() == previous
    assert store.current_path.read_bytes() == old
    assert not store.pending_path.exists()
    assert reopen().current().sequence == 1


def test_offline_expiry_preserves_data_actions(signed_state):
    reopen, anchor, _, _, old, now = signed_state
    now[0] = NOW+1001
    assert reopen().status().mode == 'offline-grace'
    assert reopen().status().permits('render')
    now[0] = NOW+2001
    status = reopen().status()
    assert status.mode == 'expired'
    assert not status.permits('render')
    assert all(status.permits(action) for action in PROTECTED)
    assert reopen().current_path.read_bytes() == old
    assert anchor.load().sequence == 1
