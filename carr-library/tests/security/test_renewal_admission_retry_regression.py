"""Regression coverage for renewal admission and failure scheduling."""
import threading

import pytest

from carr_library.security.entitlements import EntitlementStore
from carr_library.security import refresh
from carr_library.security.refresh import IdleRenewalHost, RefreshWorker
from .conftest import MemoryAnchor, REFERENCE, RenewalProvider, accept, envelope, grant
from .test_idle_renewal import wait_until


def test_idle_withdrawal_during_local_check_prevents_late_transport(
        tmp_path, signer, policy, clock, monkeypatch):
    store = EntitlementStore(tmp_path / 'client', policy, MemoryAnchor(), clock=clock)
    accept(store, envelope(signer, grant(clock)))
    clock.now += 7 * 86400
    entered, release, called = threading.Event(), threading.Event(), threading.Event()
    original = store.current

    def blocked_current():
        entered.set()
        assert release.wait(2)
        return original()

    class Provider(RenewalProvider):
        def renew(self, request, cancelled):
            called.set()
            return envelope(signer, grant(clock, sequence=request.after_sequence + 1,
                                          request_nonce=request.nonce))

    monkeypatch.setattr(store, 'current', blocked_current)
    worker = RefreshWorker(store, Provider(), REFERENCE, profile_id='trust-test', clock=clock)
    host = IdleRenewalHost(worker, enabled=True, interval=.01)
    try:
        assert host.start()
        host.set_idle(True)
        assert entered.wait(1)
        host.set_idle(False)
        release.set()
        wait_until(lambda: not worker.running)
        assert not called.is_set()
        assert original().sequence == 1
        host.set_idle(True)
        assert called.wait(1)
    finally:
        release.set()
        host.close()


@pytest.mark.parametrize('changed_terms', [False, True])
def test_failed_schedule_write_retains_durable_admission_guard(
        tmp_path, signer, policy, clock, monkeypatch, changed_terms):
    store = EntitlementStore(tmp_path / 'client', policy, MemoryAnchor(), clock=clock)
    original = envelope(signer, grant(clock))
    accept(store, original)
    calls = []

    class Provider(RenewalProvider):
        def renew(self, request, cancelled):
            calls.append(request)
            if changed_terms:
                return envelope(signer, grant(clock, sequence=2, terms_sha256='b' * 64,
                                              request_nonce=request.nonce))
            raise OSError('SYNTHETIC-SECRET')

    write = refresh.atomic_write
    def unavailable(*args, **kwargs):
        if calls:
            raise OSError('SYNTHETIC-DISK-FAILURE')
        return write(*args, **kwargs)

    worker = RefreshWorker(store, Provider(), REFERENCE, profile_id='trust-test',
                           clock=clock, jitter=lambda: .5)
    monkeypatch.setattr(refresh, 'atomic_write', unavailable)
    try:
        assert worker.tick(manual=True)
        worker._thread.join(2)
        assert not worker.running
        assert store.current_path.read_bytes() == original
        assert worker._schedule['review'] is True
        assert not worker.tick(manual=True)
        restarted = RefreshWorker(store, Provider(), REFERENCE, profile_id='trust-test', clock=clock)
        assert restarted._schedule['review'] is True
        assert not restarted.tick(manual=True)
        assert len(calls) == 1
        assert 'SYNTHETIC-' not in worker.message
        assert 'could not be saved' in worker.message
    finally:
        worker.close()


@pytest.mark.parametrize('jitter', [0.0, 0.5, 1.0])
def test_retry_jitter_never_exceeds_one_hour(
        tmp_path, signer, policy, clock, jitter):
    store = EntitlementStore(tmp_path / 'client', policy, MemoryAnchor(), clock=clock)
    accept(store, envelope(signer, grant(clock)))

    class Provider(RenewalProvider):
        def renew(self, request, cancelled):
            raise OSError('offline')

    worker = RefreshWorker(store, Provider(), REFERENCE, profile_id='trust-test',
                           clock=clock, jitter=lambda: jitter)
    try:
        for _ in range(8):
            assert worker.tick(manual=True)
            worker._thread.join(2)
            assert not worker.running
            delay = worker._schedule['next_attempt'] - clock.now
            assert 0 < delay <= 3600
        restarted = RefreshWorker(store, Provider(), REFERENCE, profile_id='trust-test',
                                  clock=clock)
        assert restarted._schedule == worker._schedule
        assert not restarted.tick()
    finally:
        worker.close()
