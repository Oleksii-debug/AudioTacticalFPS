"""Real Ed25519 and local files; a synthetic vault and clock, never owner data."""
import hashlib
import os

import pytest
from carr_library.security import entitlements
from carr_library.security._files import TrustError
from carr_library.security.entitlements import MAX_ENVELOPE, PROTECTED, ReviewRequired
from .test_res14_signed_state_publication import signed_state, NOW, TERMS


@pytest.mark.parametrize('boundary,mode,allowed', [(1000, 'offline-grace', True), (2000, 'expired', False)])
@pytest.mark.parametrize('drift', [1, 15, 59, 60, 299, 300])
def test_observed_boundary_cannot_be_reversed_by_small_clock_drift(signed_state, boundary, mode, allowed, drift):
    reopen, anchor, _, _, old, now = signed_state
    # The last regular checkpoint is deliberately only one second before
    # the transition, so the usual 60-second write throttle would miss it.
    now[0] = NOW + boundary - 1
    reopen().status()
    now[0] += 1
    assert reopen().status().mode == mode
    assert anchor.load().max_utc >= NOW + boundary
    now[0] -= drift
    status = reopen().status()
    assert status.mode == mode
    assert status.permits('render') is allowed
    for action in PROTECTED:
        assert status.permits(action)
    assert reopen().current_path.read_bytes() == old


@pytest.mark.parametrize('automatic', [False, True])
@pytest.mark.parametrize('drift', [1, 59, 300])
def test_expired_replacement_cannot_be_imported_inside_tolerated_drift(signed_state, automatic, drift):
    reopen, anchor, sign, _, old, now = signed_state
    now[0] = NOW + 1000
    assert reopen().status().mode == 'offline-grace'
    previous = anchor.load()
    now[0] -= drift
    candidate = sign(2, expires_at=NOW+1000, offline_until=NOW+3000,
                     request_nonce='b'*32 if automatic else None)
    store = reopen()
    with pytest.raises(TrustError, match='expired'):
        if automatic:
            store.accept(candidate, expected_nonce='b'*32)
        else:
            store.accept(candidate, reviewed_digest=hashlib.sha256(candidate).hexdigest(), accepted_terms=TERMS)
    assert anchor.load() == previous
    assert store.current_path.read_bytes() == old
    assert not store.pending_path.exists()


@pytest.mark.parametrize('drift', [1, 59, 300])
def test_previously_accepted_not_before_remains_valid_inside_clock_tolerance(signed_state, drift):
    reopen, anchor, sign, accept, _, now = signed_state
    raw = sign(2, issued_at=NOW, not_before=NOW)
    accept(reopen(), raw)
    now[0] -= drift
    assert reopen().current().sequence == 2
    assert reopen().status().mode == 'valid'
    assert anchor.load().max_utc == NOW


def test_material_rollback_remains_fail_closed(signed_state):
    reopen, anchor, _, _, old, now = signed_state
    now[0] = NOW+2000
    assert reopen().status().mode == 'expired'
    now[0] -= 301
    store = reopen()
    assert store.status().mode == 'attention'
    assert not store.status().permits('render')
    with pytest.raises(ReviewRequired):
        store.begin('render')
    assert all(store.status().permits(action) for action in PROTECTED)
    assert store.current_path.read_bytes() == old
    assert anchor.load().max_utc == NOW+2000


@pytest.mark.parametrize('value', [float('nan'), float('inf'), -float('inf'), None, 'invalid', str(NOW), True, -0.5, 4102444801])
def test_unusable_clock_preserves_data_access_and_fixed_diagnostics(signed_state, value):
    reopen, anchor, sign, _, old, now = signed_state
    previous = anchor.load()
    now[0] = value
    store = reopen()
    status = store.status()
    assert status.mode == 'attention'
    assert not status.permits('render')
    assert all(status.permits(action) for action in PROTECTED)
    with pytest.raises(TrustError):
        store.current()
    with pytest.raises(TrustError):
        store.preview(sign(2))
    candidate = sign(2)
    with pytest.raises(TrustError):
        store.accept(candidate, reviewed_digest=hashlib.sha256(candidate).hexdigest(), accepted_terms=TERMS)
    assert anchor.load() == previous
    assert store.current_path.read_bytes() == old


def test_clock_provider_exception_is_sanitized(signed_state):
    reopen, _, _, _, _, _ = signed_state
    store = reopen()
    def fail():
        raise RuntimeError('synthetic-secret-clock')
    store.clock = fail
    assert store.status().mode == 'attention'
    with pytest.raises(TrustError) as exc:
        store.current()
    assert 'synthetic-secret' not in str(exc.value)


def test_regular_clock_checkpoint_remains_throttled(signed_state):
    reopen, anchor, _, _, _, now = signed_state
    for elapsed in (1, 30, 59):
        now[0] = NOW+elapsed
        assert reopen().status().mode == 'valid'
        assert anchor.load().max_utc == NOW
    now[0] = NOW+60
    assert reopen().status().mode == 'valid'
    assert anchor.load().max_utc == NOW+60


@pytest.mark.parametrize('damage', ['missing', 'empty', 'wrong-digest', 'oversized'])
def test_committed_pending_recovers_even_if_old_current_is_unreadable(signed_state, monkeypatch, damage):
    reopen, anchor, sign, accept, _, _ = signed_state
    store = reopen()
    candidate = sign(2)
    real_write = entitlements.atomic_write
    def fail_current(path, raw):
        if path == store.current_path:
            raise OSError('synthetic publication interruption')
        return real_write(path, raw)
    with monkeypatch.context() as m:
        m.setattr(entitlements, 'atomic_write', fail_current)
        with pytest.raises(OSError):
            accept(store, candidate)
    assert anchor.load().sequence == 2
    assert store.pending_path.read_bytes() == candidate
    if damage == 'missing':
        store.current_path.unlink()
    else:
        store.current_path.write_bytes({'empty': b'', 'wrong-digest': b'corrupt',
                                       'oversized': b'x'*(MAX_ENVELOPE+1)}[damage])
    restarted = reopen()
    assert restarted.current().sequence == 2
    assert restarted.current_path.read_bytes() == candidate
    assert not restarted.pending_path.exists()
    assert restarted.status().permits('render')


@pytest.mark.parametrize('damage', ['oversized', 'wrong-digest', 'missing'])
def test_unanchored_pending_cannot_authorize_when_current_is_damaged(signed_state, damage):
    reopen, anchor, sign, _, _, _ = signed_state
    store = reopen()
    previous = anchor.load()
    candidate = sign(2)
    store.pending_path.write_bytes(candidate)
    if damage == 'missing':
        store.current_path.unlink()
    else:
        store.current_path.write_bytes(b'x'*(MAX_ENVELOPE+1) if damage == 'oversized' else b'corrupt')
    assert reopen().status().mode == 'attention'
    assert not reopen().status().permits('render')
    assert all(reopen().status().permits(action) for action in PROTECTED)
    assert anchor.load() == previous
    assert store.pending_path.read_bytes() == candidate


def test_linked_current_is_never_replaced_by_pending_recovery(signed_state, monkeypatch, tmp_path):
    reopen, anchor, sign, accept, old, _ = signed_state
    store = reopen()
    candidate = sign(2)
    real_write = entitlements.atomic_write
    def fail_current(path, raw):
        if path == store.current_path:
            raise OSError('synthetic publication interruption')
        return real_write(path, raw)
    with monkeypatch.context() as m:
        m.setattr(entitlements, 'atomic_write', fail_current)
        with pytest.raises(OSError):
            accept(store, candidate)
    linked = tmp_path / 'other-copy'
    try:
        os.link(store.current_path, linked)
    except OSError:
        pytest.skip('hard links unavailable in test filesystem')
    assert anchor.load().sequence == 2
    assert reopen().status().mode == 'attention'
    assert linked.read_bytes() == old
    assert store.current_path.read_bytes() == old
    assert store.pending_path.read_bytes() == candidate


@pytest.mark.parametrize('damage', ['missing', 'wrong-digest', 'oversized', 'old-signed'])
def test_invalid_pending_after_anchor_commit_never_restores_prior_grant(signed_state, monkeypatch, damage):
    reopen, anchor, sign, accept, old, _ = signed_state
    store = reopen()
    candidate = sign(2)
    real_write = entitlements.atomic_write
    def fail_current(path, raw):
        if path == store.current_path:
            raise OSError('synthetic publication interruption')
        return real_write(path, raw)
    with monkeypatch.context() as m:
        m.setattr(entitlements, 'atomic_write', fail_current)
        with pytest.raises(OSError):
            accept(store, candidate)
    committed = anchor.load()
    assert committed.sequence == 2
    if damage == 'missing':
        store.pending_path.unlink()
    else:
        store.pending_path.write_bytes({'wrong-digest': b'corrupt',
                                       'oversized': b'x'*(MAX_ENVELOPE+1), 'old-signed': old}[damage])
    restarted = reopen()
    assert restarted.status().mode == 'attention'
    assert not restarted.status().permits('render')
    assert all(restarted.status().permits(action) for action in PROTECTED)
    assert restarted.current_path.read_bytes() == old
    assert anchor.load() == committed


def test_checkpoint_failure_at_expiry_boundary_is_fail_closed(signed_state, monkeypatch):
    reopen, anchor, _, _, old, now = signed_state
    now[0] = NOW+1999
    assert reopen().status().mode == 'offline-grace'
    previous = anchor.load()
    now[0] += 1
    def fail(*args, **kwargs):
        raise OSError('synthetic vault failure')
    with monkeypatch.context() as m:
        m.setattr(anchor, 'compare_and_set', fail)
        status = reopen().status()
        assert status.mode == 'attention'
        assert not status.permits('render')
        assert all(status.permits(action) for action in PROTECTED)
    assert anchor.load() == previous
    assert reopen().current_path.read_bytes() == old
    assert reopen().status().mode == 'expired'
    assert anchor.load().max_utc == NOW+2000
