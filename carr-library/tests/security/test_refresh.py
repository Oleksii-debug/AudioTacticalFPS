from dataclasses import asdict
import threading

import pytest

from carr_library.security.entitlements import EntitlementStore
from carr_library.security._files import TrustError
from carr_library.security.refresh import IdleRenewalHost, RefreshWorker
from .conftest import MemoryAnchor, REFERENCE, RenewalProvider, accept, envelope, grant


def join(worker):
    worker._thread.join(2)
    assert not worker.running


@pytest.mark.parametrize('days', [7, 14])
def test_unattended_refresh_cadence_is_separate_from_expiry_and_retains_terms(tmp_path, signer, policy, clock, days):
    store = EntitlementStore(tmp_path / 'state', policy, MemoryAnchor(), clock=clock)
    accept(store, envelope(signer, grant(clock, refresh_interval=days * 86400)))
    calls = []
    class Transport(RenewalProvider):
        def renew(self, request, cancelled):
            calls.append(request)
            return envelope(signer, grant(clock, sequence=request.after_sequence + 1,
                request_nonce=request.nonce, refresh_interval=days * 86400))
    worker = RefreshWorker(store, Transport(), REFERENCE, profile_id='trust-test', clock=clock, jitter=lambda: .5)
    assert not worker.tick()
    clock.now += days * 86400
    assert worker.tick()
    join(worker)
    assert store.current().sequence == 2
    assert store.current().expires_at == clock.now + 30 * 86400
    assert store.current().terms_sha256 == 'a' * 64
    assert set(asdict(calls[0])) == {'product', 'subject', 'device', 'entitlement_id',
        'after_sequence', 'nonce', 'credential_profile_id', 'credential_reference', 'timeout_seconds'}
    worker.close()
    restarted = RefreshWorker(store, Transport(), REFERENCE, profile_id='trust-test', clock=clock)
    assert not restarted.tick()
    clock.now += days * 86400
    assert restarted.tick()
    join(restarted)
    assert store.current().sequence == 3


def test_failed_refresh_backoff_survives_restart_and_never_logs_secrets(tmp_path, signer, policy, clock):
    store = EntitlementStore(tmp_path / 'state', policy, MemoryAnchor(), clock=clock)
    original = envelope(signer, grant(clock))
    accept(store, original)
    class Transport(RenewalProvider):
        def renew(self, request, cancelled):
            raise OSError('TOP-SECRET-CREDENTIAL')
    worker = RefreshWorker(store, Transport(), REFERENCE, profile_id='trust-test', clock=clock, jitter=lambda: .5)
    assert worker.tick(manual=True)
    join(worker)
    assert store.current_path.read_bytes() == original
    assert worker._schedule['next_attempt'] == clock.now + 60
    assert 'TOP-SECRET' not in worker.message
    second = RefreshWorker(store, Transport(), REFERENCE, profile_id='trust-test', clock=clock, jitter=lambda: .5)
    assert not second.tick()
    clock.now += 60
    assert second.tick()
    join(second)
    assert second._schedule['next_attempt'] == clock.now + 120


def test_terms_change_stops_automatic_retries_until_review(tmp_path, signer, policy, clock):
    store = EntitlementStore(tmp_path / 'state', policy, MemoryAnchor(), clock=clock)
    original = envelope(signer, grant(clock))
    accept(store, original)
    class Transport(RenewalProvider):
        def renew(self, request, cancelled):
            return envelope(signer, grant(clock, sequence=2, terms_sha256='b' * 64, request_nonce=request.nonce))
    worker = RefreshWorker(store, Transport(), REFERENCE, profile_id='trust-test', clock=clock)
    assert worker.tick(manual=True)
    join(worker)
    assert worker._schedule['review']
    assert not worker.tick(manual=True)
    assert store.current_path.read_bytes() == original
    accept(store, envelope(signer, grant(clock, sequence=2, terms_sha256='b' * 64)))
    worker.acknowledge_review()
    assert not worker._schedule['review']


def test_hung_adapter_does_not_block_ui_or_spawn_retries_and_late_response_is_ignored(tmp_path, signer, policy, clock):
    store = EntitlementStore(tmp_path / 'state', policy, MemoryAnchor(), clock=clock)
    accept(store, envelope(signer, grant(clock)))
    started, finish = threading.Event(), threading.Event()
    class Transport(RenewalProvider):
        def renew(self, request, cancelled):
            started.set()
            finish.wait(2)
            return envelope(signer, grant(clock, sequence=2, request_nonce=request.nonce))
    worker = RefreshWorker(store, Transport(), REFERENCE, profile_id='trust-test', clock=clock)
    assert worker.tick(manual=True)
    assert started.wait(1)
    assert not worker.tick(manual=True)
    worker.close(0)
    assert worker.running
    finish.set()
    join(worker)
    assert store.current().sequence == 1


@pytest.fixture
def idle_host(tmp_path, policy, clock):
    store = EntitlementStore(tmp_path / 'state', policy, MemoryAnchor(), clock=clock)
    worker = RefreshWorker(store, RenewalProvider(), REFERENCE, profile_id='trust-test', clock=clock)
    host = IdleRenewalHost(worker, enabled=True)
    yield host
    host.close()


def test_idle_scheduler_failed_start_is_safe_and_retryable(idle_host, monkeypatch):
    def fail(_thread):
        raise RuntimeError('SYNTHETIC PRIVATE DIAGNOSTIC')
    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, 'start', fail)
        with pytest.raises(TrustError, match='could not start') as error:
            idle_host.start()
        assert 'PRIVATE' not in str(error.value)
        assert error.value.__suppress_context__
        assert idle_host._thread is None
    assert idle_host.start()
    assert not idle_host.start()
    idle_host.close()
    assert not idle_host._thread.is_alive()
    assert not idle_host.start()


@pytest.mark.parametrize('published', ['unstarted', 'current'])
def test_idle_scheduler_shutdown_does_not_join_invalid_thread(idle_host, monkeypatch, published):
    calls = []
    real_close = idle_host.worker.close
    def close(timeout=0.25):
        calls.append(timeout)
        real_close(timeout)
    monkeypatch.setattr(idle_host.worker, 'close', close)
    idle_host._thread = (threading.Thread(target=idle_host._run)
                         if published == 'unstarted' else threading.current_thread())
    idle_host.close()
    assert idle_host._stop.is_set()
    assert idle_host.worker._stop.is_set()
    assert len(calls) == 2
    assert not idle_host.start()


def test_idle_scheduler_normal_start_and_shutdown(idle_host):
    assert idle_host.start()
    assert not idle_host.start()
    idle_host.close()
    assert not idle_host._thread.is_alive()
    assert not idle_host.start()
