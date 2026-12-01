"""Real Ed25519 renewal, protected anchor and durable files; no external transport."""
import base64
import hashlib
import json
from dataclasses import replace

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from carr_library.delivery_contract import CONTRACT_VERSION, Capability, ProviderCapabilities
from carr_library.security import _files
from carr_library.security.anchors import Anchor, WindowsVaultAnchor
from carr_library.security.entitlements import CONTEXT, EntitlementStore, PROTECTED, PublicKey, TrustPolicy
from carr_library.security.refresh import RefreshWorker

NOW = 1_800_000_000
TERMS = 'a' * 64
REFERENCE = 'carr/provider/test/' + '1' * 32


class Vault:
    def __init__(self):
        self.values = {}

    def get(self, reference, binding):
        return self.values[reference, binding]

    def put(self, reference, binding, value):
        self.values[reference, binding] = value


class Authority:
    def __init__(self, respond):
        self.respond = respond
        self.requests = []

    def describe(self):
        return ProviderCapabilities(CONTRACT_VERSION, frozenset({Capability.SIGNED_RENEWAL}))

    def renew(self, request, cancelled):
        self.requests.append(request)
        return self.respond(request)


@pytest.fixture
def client(tmp_path):
    keys = [Ed25519PrivateKey.generate() for _ in range(3)]
    public = tuple(PublicKey(key.public_key().public_bytes_raw(), i + 1)
                   for i, key in enumerate(keys))
    policy = TrustPolicy('resonance', 'synthetic', 'test-device', public[:2],
                         frozenset({'test-policy', 'other-policy'}), frozenset({'render', 'translate'}))
    vault = Vault()
    anchor = WindowsVaultAnchor(REFERENCE, '2' * 64, product=policy.product, profile_id='test', vault=vault)
    vault.put(anchor.vault_reference, anchor.vault_binding, anchor.encode(Anchor()))
    now = [NOW]

    def reopen(selected=policy):
        return EntitlementStore(tmp_path, selected, anchor, clock=lambda: now[0])

    def sign(sequence, key=0, **changes):
        payload = dict(schema=1, product=policy.product, entitlement_id='grant', subject=policy.subject,
                       device=policy.device, sequence=sequence, profile='renewable', issued_at=NOW-500,
                       not_before=NOW-500, expires_at=NOW+1000, offline_until=NOW+2000,
                       refresh_interval=300, policy_version='test-policy', terms_sha256=TERMS,
                       features=['render'], revoked=False, request_nonce=None)
        payload.update(changes)
        raw = _files.json_bytes(payload)
        return _files.json_bytes(dict(version=1, kind='carr-entitlement', key_id=public[key].key_id,
            payload=base64.b64encode(raw).decode('ascii'),
            signature=base64.b64encode(keys[key].sign(CONTEXT+raw)).decode('ascii')))

    old = sign(1)
    reopen().accept(old, reviewed_digest=hashlib.sha256(old).hexdigest(), accepted_terms=TERMS)
    return reopen, sign, anchor, old, now, policy


def run(store, respond, clock):
    authority = Authority(respond)
    worker = RefreshWorker(store, authority, REFERENCE, profile_id='test', clock=clock, jitter=lambda: .5)
    assert worker.tick(manual=True)
    worker._thread.join(5)
    assert not worker.running and len(authority.requests) == 1
    worker.close()
    return worker, authority.requests[0]


@pytest.mark.parametrize('kind,changes,review', [
    ('replay', {'sequence': 1}, False),
    ('wrong-nonce', {'request_nonce': 'f' * 32}, False),
    ('missing-nonce', {'request_nonce': None}, False),
    ('expired', {'expires_at': NOW-1}, False),
    ('not-yet-valid', {'not_before': NOW+1}, False),
    ('future-issued', {'issued_at': NOW+301}, False),
    ('wrong-product', {'product': 'other'}, False),
    ('wrong-subject', {'subject': 'other'}, False),
    ('wrong-device', {'device': 'other'}, False),
    ('wrong-grant', {'entitlement_id': 'other'}, True),
    ('terms-change', {'terms_sha256': 'b' * 64}, True),
    ('policy-change', {'policy_version': 'other-policy'}, True),
    ('unknown-policy', {'policy_version': 'unknown'}, True),
    ('feature-removal', {'features': []}, True),
    ('unknown-feature', {'features': ['unknown']}, False),
    ('duplicate-feature', {'features': ['render', 'render']}, False),
    ('bad-signature', {}, False),
    ('unknown-key', {'key': 2}, False),
])
def test_renewal_refusal_retains_signed_grant(client, kind, changes, review):
    reopen, sign, anchor, old, now, _ = client
    before = anchor.load()
    def respond(request):
        params = dict(sequence=2, request_nonce=request.nonce)
        params.update(changes)
        raw = sign(**params)
        if kind == 'bad-signature':
            doc = json.loads(raw)
            signature = bytearray(base64.b64decode(doc['signature']))
            signature[0] ^= 1
            doc['signature'] = base64.b64encode(signature).decode('ascii')
            raw = _files.json_bytes(doc)
        return raw
    worker, request = run(reopen(), respond, lambda: now[0])
    assert request.after_sequence == 1
    assert anchor.load() == before and reopen().current_path.read_bytes() == old
    assert reopen().current().sequence == 1 and not reopen().pending_path.exists()
    assert all(reopen().status().permits(action) for action in PROTECTED)
    schedule = _files.json_value(worker.path.read_bytes(), maximum=2048)
    assert schedule['review'] is review and schedule['failures'] == 1
    assert schedule['next_attempt'] == (0 if review else NOW+60)


@pytest.mark.parametrize('revoked', [False, True])
def test_rotation_and_revocation_preserve_data(client, revoked):
    reopen, sign, anchor, _, now, policy = client
    signed = []
    def respond(request):
        raw = sign(2, key=1, request_nonce=request.nonce, revoked=revoked,
                   features=[] if revoked else ['render', 'translate'])
        signed.append(raw)
        return raw
    worker, _ = run(reopen(replace(policy, minimum_key_generation=2)), respond, lambda: now[0])
    assert anchor.load().sequence == 2 and anchor.load().digest == hashlib.sha256(signed[0]).hexdigest()
    assert reopen().current_path.read_bytes() == signed[0]
    grant = reopen().current()
    assert grant.key_generation == 2 and grant.revoked is revoked
    assert all(reopen().status().permits(action) for action in PROTECTED)
    assert reopen().status().permits('render') is not revoked
    assert _files.json_value(worker.path.read_bytes(), maximum=2048)['failures'] == 0


def test_rotated_client_rejects_retired_key_and_recovers_offline(client):
    reopen, sign, anchor, old, now, policy = client
    selected = replace(policy, minimum_key_generation=2)
    worker, _ = run(reopen(selected), lambda req: sign(2, request_nonce=req.nonce), lambda: now[0])
    assert anchor.load().sequence == 1 and reopen(selected).current_path.read_bytes() == old
    assert _files.json_value(worker.path.read_bytes(), maximum=2048)['failures'] == 1
    now[0] = NOW+2001
    status = reopen(selected).status()
    assert status.mode == 'expired' and not status.permits('render')
    assert all(status.permits(action) for action in PROTECTED)


@pytest.mark.parametrize('phase', ['pending', 'current'])
def test_failed_refresh_publication_recovers_exact_signed_state(client, monkeypatch, phase):
    reopen, sign, anchor, old, now, _ = client
    store = reopen()
    signed = []
    def respond(request):
        raw = sign(2, request_nonce=request.nonce)
        signed.append(raw)
        return raw
    from carr_library.security import entitlements
    original = entitlements.atomic_write
    def fail(path, raw):
        if path == (store.pending_path if phase == 'pending' else store.current_path):
            raise _files.TrustError('synthetic publication failure')
        return original(path, raw)
    with monkeypatch.context() as patch:
        patch.setattr(entitlements, 'atomic_write', fail)
        run(store, respond, lambda: now[0])
    assert store.current_path.read_bytes() == old
    if phase == 'pending':
        assert anchor.load().sequence == 1 and not store.pending_path.exists()
        assert reopen().current().sequence == 1
    else:
        assert anchor.load().sequence == 2 and store.pending_path.read_bytes() == signed[0]
        assert reopen().current().sequence == 2 and store.current_path.read_bytes() == signed[0]
        assert not store.pending_path.exists()
    assert all(reopen().status().permits(action) for action in PROTECTED)


@pytest.mark.parametrize('kind', ['success', 'review', 'backoff'])
def test_two_clients_share_signed_renewal_gate(client, kind):
    import threading
    reopen, sign, anchor, old, now, _ = client
    entered, finish = threading.Event(), threading.Event()
    def respond(request):
        entered.set()
        assert finish.wait(3)
        if kind == 'backoff':
            raise OSError('synthetic offline')
        return sign(request.after_sequence + 1, request_nonce=request.nonce,
                    terms_sha256='b' * 64 if kind == 'review' else TERMS)
    first_authority = Authority(respond)
    second_authority = Authority(lambda req: sign(req.after_sequence + 1, request_nonce=req.nonce))
    first = RefreshWorker(reopen(), first_authority, REFERENCE, profile_id='test',
                          clock=lambda: now[0], jitter=lambda: .5)
    second = RefreshWorker(reopen(), second_authority, REFERENCE, profile_id='test',
                           clock=lambda: now[0], jitter=lambda: .5)
    assert first.tick(manual=True)
    try:
        assert entered.wait(3)
        assert not second.tick(manual=True)
        assert not second_authority.requests
    finally:
        finish.set()
        first._thread.join(3)
        if second._thread is not None:
            second._thread.join(3)
    assert not first.running and not second.running
    expected = 2 if kind == 'success' else 1
    assert anchor.load().sequence == reopen().current().sequence == expected
    if kind != 'success':
        assert reopen().current_path.read_bytes() == old
    assert not second.tick(manual=kind == 'review')
    assert not second_authority.requests
    assert all(reopen().status().permits(action) for action in PROTECTED)
    first.close()
    second.close()
