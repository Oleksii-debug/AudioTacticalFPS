"""Durable renewal uncertainty: real file operations/locks, synthetic authority."""
import os
from pathlib import Path
import subprocess
import sys

import pytest
from carr_library.security import _files, refresh
from carr_library.security.entitlements import ReviewRequired
from .test_res14_refresh_exclusion import NOW, make, settle


def schedule(worker):
    return _files.json_value(worker.path.read_bytes(), maximum=2048)


@pytest.mark.parametrize('error', [OSError, _files.TrustError])
@pytest.mark.parametrize('existing', [False, True])
@pytest.mark.parametrize('manual', [False, True])
def test_failed_preflight_never_sends(tmp_path, monkeypatch, error, existing, manual):
    clock = [NOW]
    worker, store, transport = make(tmp_path, clock)
    if existing:
        worker._save({'version': 1, 'failures': 2, 'next_attempt': NOW-1, 'review': False})
    before = worker.path.read_bytes() if existing else None
    with monkeypatch.context() as patch:
        def fail(*args):
            raise error('SYNTHETIC-SECRET')
        patch.setattr(refresh, 'atomic_write', fail)
        assert worker.tick(manual=manual)
        settle(worker)
    assert not transport.calls
    assert 'SYNTHETIC-SECRET' not in worker.message
    assert (worker.path.read_bytes() if worker.path.exists() else None) == before
    assert worker.tick(manual=manual)
    settle(worker)
    assert len(transport.calls) == 1


@pytest.mark.parametrize('outcome', ['success', 'review', 'backoff', 'cancel'])
@pytest.mark.parametrize('error', [OSError, _files.TrustError])
@pytest.mark.parametrize('competitor_manual', [False, True])
def test_failed_outcome_stops_stale_and_restarted_clients(tmp_path, monkeypatch, outcome, error, competitor_manual):
    clock = [NOW]
    worker, store, transport = make(tmp_path, clock)
    stale, _, stale_transport = make(tmp_path, clock)
    worker._save({'version': 1, 'failures': 3, 'next_attempt': NOW-1, 'review': False})
    observed = []
    def respond():
        observed.append(schedule(worker))
        if outcome == 'review':
            raise ReviewRequired('changed terms')
        if outcome == 'backoff':
            raise OSError('offline')
        if outcome == 'cancel':
            worker.cancel_current()
    transport.on_renew = respond
    original = refresh.atomic_write
    with monkeypatch.context() as patch:
        def fail(path, raw):
            if transport.calls:
                raise error('SYNTHETIC-SECRET')
            return original(path, raw)
        patch.setattr(refresh, 'atomic_write', fail)
        assert worker.tick(manual=True)
        settle(worker)
    assert len(transport.calls) == 1
    assert observed == [{'version': 1, 'failures': 3, 'next_attempt': 0, 'review': True}]
    assert schedule(worker)['review'] is True
    assert 'SYNTHETIC-SECRET' not in worker.message
    clock[0] += 86400
    restarted, _, restarted_transport = make(tmp_path, clock)
    for other in (worker, stale, restarted):
        assert not other.tick(manual=competitor_manual)
        settle(other)
    assert not stale_transport.calls and not restarted_transport.calls
    restarted.acknowledge_review()
    assert schedule(restarted)['review'] is False
    assert restarted.tick(manual=True)
    settle(restarted)
    assert len(restarted_transport.calls) == 1


@pytest.mark.parametrize('late_cancel', [False, True])
def test_review_result_not_discarded_after_cancellation(tmp_path, late_cancel):
    clock = [NOW]
    worker, store, transport = make(tmp_path, clock)
    def review():
        if late_cancel:
            worker.cancel_current()
        raise ReviewRequired('changed terms')
    store.on_accept = review
    assert worker.tick(manual=True)
    settle(worker)
    assert schedule(worker)['review'] is True
    other, _, authority = make(tmp_path, clock)
    assert not other.tick(manual=True)
    assert not authority.calls


def test_cancel_after_durable_barrier_before_transport_restores_prior(tmp_path, monkeypatch):
    worker, _, transport = make(tmp_path, [NOW])
    prior = {'version': 1, 'failures': 3, 'next_attempt': NOW-1, 'review': False}
    worker._save(prior)
    save = worker._save
    def cancel_after_write(value):
        save(value)
        if value['review']:
            worker.cancel_current()
    monkeypatch.setattr(worker, '_save', cancel_after_write)
    assert worker.tick(manual=True)
    settle(worker)
    assert not transport.calls and schedule(worker) == prior
    other, _, authority = make(tmp_path, [NOW])
    assert other.tick(manual=True)
    settle(other)
    assert len(authority.calls) == 1


def test_killed_process_leaves_durable_uncertainty_not_just_os_lock(tmp_path):
    command = [sys.executable, '-c', '''
import runpy, sys, time
from pathlib import Path
helpers = runpy.run_path(sys.argv[2])
worker, _, authority = helpers['make'](Path(sys.argv[1]), [helpers['NOW']])
def block():
    print('TRANSPORT_ENTERED', flush=True)
    time.sleep(20)
authority.on_renew = block
assert worker.tick(manual=True)
worker._thread.join()
''', str(tmp_path), str(Path(__file__).with_name('test_res14_refresh_exclusion.py'))]
    env = os.environ.copy()
    paths = [str(Path(__file__).resolve().parent), str(Path(refresh.__file__).resolve().parents[2])]
    env['PYTHONPATH'] = os.pathsep.join(paths + [env.get('PYTHONPATH', '')])
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    try:
        assert process.stdout.readline().strip() == 'TRANSPORT_ENTERED'
        worker, _, transport = make(tmp_path, [NOW])
        assert not worker.tick(manual=True)
    finally:
        process.kill()
        process.communicate(timeout=3)
    # The kernel released the lock, but the durable outcome is unknown.
    with _files.locked(tmp_path, '.refresh-active.lock'):
        pass
    assert schedule(worker)['review'] is True
    assert not worker.tick(manual=True)
    assert not transport.calls
    worker.acknowledge_review()
    assert worker.tick(manual=True)
    settle(worker)
    assert len(transport.calls) == 1


# Reuse the real signed-state fixture, not a second signature protocol.
from .test_res14_signed_refresh_composition import (  # noqa: E402
    client, Authority, PROTECTED, REFERENCE, TERMS,
)


@pytest.mark.parametrize('kind', ['success', 'terms-change', 'expired'])
@pytest.mark.parametrize('error', [OSError, _files.TrustError])
def test_signed_state_and_user_data_survive_failed_outcome(client, monkeypatch, kind, error):
    reopen, sign, anchor, old, now, _ = client
    received, admitted = [], []
    def respond(request):
        admitted.append(schedule(worker)['review'] if worker.path.exists() else None)
        raw = sign(2, request_nonce=request.nonce,
                   terms_sha256='b' * 64 if kind == 'terms-change' else TERMS,
                   expires_at=NOW-1 if kind == 'expired' else NOW+1000)
        received.append(raw)
        return raw
    authority = Authority(respond)
    worker = refresh.RefreshWorker(reopen(), authority, REFERENCE, profile_id='test',
                                   clock=lambda: now[0], jitter=lambda: .5)
    original = refresh.atomic_write
    with monkeypatch.context() as patch:
        def fail(path, raw):
            if authority.requests:
                raise error('synthetic disk failure')
            return original(path, raw)
        patch.setattr(refresh, 'atomic_write', fail)
        assert worker.tick(manual=True)
        settle(worker)
    assert admitted == [True] and len(received) == 1
    assert schedule(worker)['review'] is True
    second_authority = Authority(lambda req: sign(3, request_nonce=req.nonce))
    second = refresh.RefreshWorker(reopen(), second_authority, REFERENCE, profile_id='test',
                                   clock=lambda: now[0], jitter=lambda: .5)
    assert not second.tick(manual=True)
    assert not second_authority.requests
    expected = received[0] if kind == 'success' else old
    assert reopen().current_path.read_bytes() == expected
    assert anchor.load().sequence == reopen().current().sequence == (2 if kind == 'success' else 1)
    assert all(reopen().status().permits(action) for action in PROTECTED)
    now[0] = NOW+2001
    assert all(reopen().status().permits(action) for action in PROTECTED)
    assert not reopen().status().permits('render')


@pytest.mark.parametrize('manual', [True, False])
@pytest.mark.parametrize('stale', [True, False])
def test_durable_review_is_visible_before_transport_and_after_acknowledgement(tmp_path, manual, stale):
    clock = [NOW]
    first, _, _ = make(tmp_path, clock)
    if stale:
        second, _, authority = make(tmp_path, clock)
    first._save({'version': 1, 'failures': 0, 'next_attempt': 0, 'review': True})
    if not stale:
        second, _, authority = make(tmp_path, clock)
        assert 'requires explicit review' in second.message
    assert not second.tick(manual=manual)
    assert 'requires explicit review' in second.message
    assert not authority.calls
    second.acknowledge_review()
    assert 'review acknowledged' in second.message
    assert second.tick(manual=True)
    settle(second)
    assert len(authority.calls) == 1
    assert 'refreshed' in second.message


def test_other_client_acknowledgement_updates_stale_review_message(tmp_path):
    clock = [NOW]
    first, _, _ = make(tmp_path, clock)
    first._save({'version': 1, 'failures': 0, 'next_attempt': 0, 'review': True})
    second, _, authority = make(tmp_path, clock)
    assert 'requires explicit review' in second.message
    first.acknowledge_review()
    assert not second.tick()
    assert not authority.calls
    assert 'review acknowledged by another client' in second.message
