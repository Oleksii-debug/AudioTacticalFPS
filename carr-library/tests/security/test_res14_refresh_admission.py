"""Real thread/admission regression; fake authority/store, no network or private keys."""
import threading
from types import SimpleNamespace

import pytest

from carr_library.delivery_contract import CONTRACT_VERSION, Capability, ProviderCapabilities
from carr_library.security._files import TrustError
from carr_library.security.refresh import RefreshWorker

REFERENCE = 'carr/provider/trust-test/' + '0' * 32
NOW = 1_800_000_000


class Store:
    def __init__(self, root):
        self.root = root
        self.reads = 0
        self.accepts = 0
        self.grant = SimpleNamespace(product='carr-test', subject='synthetic', device=None,
                                     entitlement_id='grant', sequence=1, needs_refresh=True,
                                     issued_at=NOW, refresh_interval=60)
        self.on_read = lambda: None

    def current(self):
        self.reads += 1
        self.on_read()
        return self.grant

    def accept(self, raw, *, expected_nonce, guard):
        guard()
        assert raw == expected_nonce.encode()
        self.accepts += 1
        return self.grant


class Transport:
    def __init__(self):
        self.calls = []
        self.on_describe = lambda: None
        self.on_renew = lambda: None

    def describe(self):
        self.on_describe()
        return ProviderCapabilities(CONTRACT_VERSION, frozenset({Capability.SIGNED_RENEWAL}))

    def renew(self, request, cancelled):
        self.calls.append(request)
        self.on_renew()
        return request.nonce.encode()


def make_worker(tmp_path, **kwargs):
    store, transport = Store(tmp_path), Transport()
    worker = RefreshWorker(store, transport, REFERENCE, profile_id='trust-test', clock=lambda: NOW, **kwargs)
    return worker, store, transport


def settle(worker):
    thread = worker._thread
    if thread is not None and thread.is_alive():
        thread.join(3)
    assert not worker.running


@pytest.mark.parametrize('boundary', ['describe', 'vault'])
@pytest.mark.parametrize('prior_attempt', [False, True])
def test_cancel_current_during_admission_blocks_network_and_next_attempt_is_fresh(tmp_path, boundary, prior_attempt):
    worker, store, transport = make_worker(tmp_path)
    if prior_attempt:
        assert worker.tick(manual=True)
        settle(worker)
    previous_calls, previous_accepts, previous_reads = len(transport.calls), store.accepts, store.reads
    entered, release = threading.Event(), threading.Event()
    results = []
    def block():
        entered.set()
        assert release.wait(3)
    if boundary == 'describe':
        transport.on_describe = block
    else:
        store.on_read = block
    admission = threading.Thread(target=lambda: results.append(worker.tick(manual=True)))
    admission.start()
    try:
        assert entered.wait(3)
        assert worker.running
        assert not worker.tick(manual=True)
        worker.cancel_current()
    finally:
        release.set()
        admission.join(3)
    settle(worker)
    assert results == [False]
    assert len(transport.calls) == previous_calls
    assert store.accepts == previous_accepts
    if boundary == 'describe':
        assert store.reads == previous_reads
    transport.on_describe = store.on_read = lambda: None
    assert worker.tick(manual=True)
    settle(worker)
    assert len(transport.calls) == previous_calls + 1
    assert store.accepts == previous_accepts + 1


def test_callback_cancel_during_provider_admission_skips_vault(tmp_path):
    worker, store, transport = make_worker(tmp_path)
    cancelled = threading.Event()
    transport.on_describe = cancelled.set
    assert not worker.tick(manual=True, cancelled=cancelled.is_set)
    assert store.reads == 0
    assert not transport.calls
    assert not worker.running


@pytest.mark.parametrize('manual', [1, 0, 'false', None, [], object()])
def test_manual_network_override_requires_actual_boolean(tmp_path, manual):
    worker, store, transport = make_worker(tmp_path)
    try:
        with pytest.raises(TrustError, match='explicit'):
            worker.tick(manual=manual)
    finally:
        settle(worker)
    assert store.reads == 0 and not transport.calls


def test_boolean_manual_preserves_due_gate(tmp_path):
    worker, store, transport = make_worker(tmp_path)
    assert not worker.tick(manual=False)
    assert not transport.calls
    assert worker.tick(manual=True)
    settle(worker)
    assert len(transport.calls) == store.accepts == 1


@pytest.mark.parametrize('value', [True, False, '20', None, float('nan'), float('inf'), 0, 61])
def test_timeout_must_be_a_bounded_builtin_number(tmp_path, value):
    with pytest.raises(TrustError, match='timeout'):
        make_worker(tmp_path, timeout_seconds=value)


@pytest.mark.parametrize('value', [0.01, 1, 60.0])
def test_valid_timeout_values_preserved(tmp_path, value):
    worker, _, _ = make_worker(tmp_path, timeout_seconds=value)
    assert worker.timeout_seconds == float(value)


def test_thread_start_failure_does_not_expose_raw_error_or_prevent_retry(tmp_path, monkeypatch):
    worker, store, transport = make_worker(tmp_path)
    start = threading.Thread.start
    def fail(thread):
        if thread.name == 'carr-entitlement-refresh':
            raise RuntimeError('SYNTHETIC-SECRET-DO-NOT-LOG')
        return start(thread)
    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, 'start', fail)
        with pytest.raises(TrustError, match='could not start') as error:
            worker.tick(manual=True)
        assert 'SYNTHETIC-SECRET' not in str(error.value)
    assert not worker.running and worker._thread is None
    assert not transport.calls and store.accepts == 0
    assert worker.tick(manual=True)
    settle(worker)
    assert len(transport.calls) == store.accepts == 1
    worker.close()


def test_close_between_thread_publication_and_start_is_safe(tmp_path, monkeypatch):
    worker, store, transport = make_worker(tmp_path)
    entered, release = threading.Event(), threading.Event()
    start = threading.Thread.start
    def delayed(thread):
        if thread.name == 'carr-entitlement-refresh':
            entered.set()
            assert release.wait(3)
        return start(thread)
    monkeypatch.setattr(threading.Thread, 'start', delayed)
    admission = threading.Thread(target=lambda: worker.tick(manual=True))
    admission.start()
    try:
        assert entered.wait(3)
        worker.close(0)
    finally:
        release.set()
        admission.join(3)
        settle(worker)
    assert not transport.calls and store.accepts == 0
    assert not worker.tick(manual=True)


def test_close_from_transport_never_self_joins(tmp_path):
    worker, store, transport = make_worker(tmp_path)
    returned = []
    def callback():
        worker.close(0)
        returned.append(True)
    transport.on_renew = callback
    assert worker.tick(manual=True)
    settle(worker)
    assert returned == [True]
    assert store.accepts == 0
