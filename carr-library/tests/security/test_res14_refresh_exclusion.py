"""Real file locks and threads; synthetic stores/authority, no network."""
import os
from pathlib import Path
import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest
from carr_library.delivery_contract import CONTRACT_VERSION, Capability, ProviderCapabilities
from carr_library.security import _files, refresh
from carr_library.security.entitlements import ReviewRequired

NOW = 1_800_000_000
REFERENCE = 'carr/provider/test/' + '1' * 32


class Store:
    def __init__(self, root):
        self.root = root
        self.on_read = lambda: None
        self.on_accept = lambda: None
        self.grant = SimpleNamespace(product='carr', subject='synthetic', device=None,
                                     entitlement_id='grant', sequence=1, needs_refresh=True,
                                     issued_at=NOW-120, refresh_interval=60)

    def current(self):
        self.on_read()
        return self.grant

    def accept(self, raw, *, expected_nonce, guard):
        guard()
        assert raw == expected_nonce.encode()
        self.on_accept()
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


def make(root, clock):
    root.mkdir(exist_ok=True, parents=True)
    store, transport = Store(root), Transport()
    worker = refresh.RefreshWorker(store, transport, REFERENCE, profile_id='test',
                                   clock=lambda: clock[0], jitter=lambda: .5)
    return worker, store, transport


def settle(worker):
    thread = worker._thread
    if thread is not None and thread.is_alive():
        thread.join(3)
    assert not worker.running


@pytest.mark.parametrize('boundary', ['describe', 'current', 'renew', 'accept', 'save'])
@pytest.mark.parametrize('manual', [True, False])
def test_other_worker_cannot_enter_active_operation(tmp_path, boundary, manual, monkeypatch):
    clock = [NOW]
    first, store, transport = make(tmp_path, clock)
    second, _, competitor = make(tmp_path, clock)
    entered, finish = threading.Event(), threading.Event()
    results = []
    def block():
        entered.set()
        assert finish.wait(3)
    if boundary == 'describe':
        transport.on_describe = block
    elif boundary == 'current':
        store.on_read = block
    elif boundary == 'renew':
        transport.on_renew = block
    elif boundary == 'accept':
        store.on_accept = block
    else:
        save = first._save
        def delayed(value):
            block()
            return save(value)
        monkeypatch.setattr(first, '_save', delayed)
    admission = threading.Thread(target=lambda: results.append(first.tick(manual=True)))
    admission.start()
    try:
        assert entered.wait(3)
        assert not second.tick(manual=manual)
        assert not competitor.calls
    finally:
        finish.set()
        admission.join(3)
        settle(first)
        settle(second)
    assert results == [True]
    assert len(transport.calls) == 1
    assert second.tick(manual=True)
    settle(second)
    assert len(competitor.calls) == 1


@pytest.mark.parametrize('kind', ['backoff', 'review'])
def test_stale_worker_reloads_durable_gate(tmp_path, kind):
    clock = [NOW]
    first, store, transport = make(tmp_path, clock)
    second, _, competitor = make(tmp_path, clock)
    def fail():
        if kind == 'review':
            raise ReviewRequired('review')
        raise OSError('synthetic offline')
    transport.on_renew = fail
    assert first.tick(manual=True)
    settle(first)
    assert not second.tick(manual=kind == 'review')
    assert not competitor.calls
    if kind == 'review':
        second.acknowledge_review()
        assert second.tick(manual=True)
    else:
        clock[0] += 60
        assert second.tick()
    settle(second)
    assert len(competitor.calls) == 1


@pytest.mark.parametrize('kind', ['backoff', 'review'])
def test_failed_schedule_write_retains_local_guard(tmp_path, kind, monkeypatch):
    clock = [NOW]
    worker, _, transport = make(tmp_path, clock)
    def fail():
        if kind == 'review':
            raise ReviewRequired('review')
        raise OSError('synthetic offline')
    original = refresh.atomic_write
    def disk_full(*args, **kwargs):
        if transport.calls:
            raise OSError('synthetic disk full')
        return original(*args, **kwargs)
    transport.on_renew = fail
    with monkeypatch.context() as patch:
        patch.setattr(refresh, 'atomic_write', disk_full)
        assert worker.tick(manual=True)
        settle(worker)
    assert not worker.tick(manual=True)
    assert len(transport.calls) == 1
    assert worker._schedule['review'] is True
    second, _, competitor = make(tmp_path, clock)
    assert not second.tick(manual=True)
    assert not competitor.calls


def test_close_does_not_release_active_uncooperative_transport(tmp_path):
    clock = [NOW]
    first, _, transport = make(tmp_path, clock)
    second, _, competitor = make(tmp_path, clock)
    entered, finish = threading.Event(), threading.Event()
    def block():
        entered.set()
        assert finish.wait(3)
    transport.on_renew = block
    assert first.tick(manual=True)
    try:
        assert entered.wait(3)
        first.close(0)
        assert not second.tick(manual=True)
        assert not competitor.calls
    finally:
        finish.set()
        settle(first)
        settle(second)
    assert second.tick(manual=True)
    settle(second)
    assert len(competitor.calls) == 1


def test_review_acknowledgement_cannot_overlap_renewal(tmp_path):
    clock = [NOW]
    first, _, transport = make(tmp_path, clock)
    second, _, _ = make(tmp_path, clock)
    entered, finish = threading.Event(), threading.Event()
    def block():
        entered.set()
        assert finish.wait(3)
    transport.on_renew = block
    assert first.tick(manual=True)
    try:
        assert entered.wait(3)
        with pytest.raises(_files.BusyError):
            second.acknowledge_review()
    finally:
        finish.set()
        settle(first)
    second.acknowledge_review()
    assert not second.running


def test_process_crash_releases_active_renewal_lock(tmp_path):
    clock = [NOW]
    worker, _, transport = make(tmp_path, clock)
    command = [sys.executable, '-c', '''
import sys, time
from carr_library.security._files import locked
with locked(sys.argv[1], '.refresh-active.lock'):
    print('READY', flush=True)
    time.sleep(20)
''', str(tmp_path)]
    env = os.environ.copy()
    src = str(Path(refresh.__file__).resolve().parents[2])
    env['PYTHONPATH'] = os.pathsep.join(filter(None, (src, env.get('PYTHONPATH'))))
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, env=env)
    try:
        assert process.stdout.readline().strip() == 'READY'
        assert not worker.tick(manual=True)
        assert not transport.calls
    finally:
        process.kill()
        process.communicate(timeout=3)
        settle(worker)
    assert worker.tick(manual=True)
    settle(worker)
    assert len(transport.calls) == 1


def test_independent_roots_are_not_serialized(tmp_path):
    clock = [NOW]
    first, _, transport = make(tmp_path / 'one', clock)
    second, _, competitor = make(tmp_path / 'two', clock)
    entered, finish = threading.Event(), threading.Event()
    def block():
        entered.set()
        assert finish.wait(3)
    transport.on_renew = block
    assert first.tick(manual=True)
    try:
        assert entered.wait(3)
        assert second.tick(manual=True)
        settle(second)
        assert len(competitor.calls) == 1
    finally:
        finish.set()
        settle(first)


def test_failed_thread_start_releases_shared_lease(tmp_path, monkeypatch):
    clock = [NOW]
    first, _, transport = make(tmp_path, clock)
    second, _, competitor = make(tmp_path, clock)
    def fail(thread):
        raise RuntimeError('synthetic thread failure')
    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, 'start', fail)
        with pytest.raises(_files.TrustError):
            first.tick(manual=True)
    assert not first.running and not transport.calls
    assert second.tick(manual=True)
    settle(second)
    assert len(competitor.calls) == 1


def test_corrupt_schedule_after_worker_construction_blocks_network(tmp_path):
    worker, _, transport = make(tmp_path, [NOW])
    worker.path.write_bytes(b'{invalid')
    with pytest.raises(_files.TrustError):
        worker.tick(manual=True)
    assert not worker.running and not transport.calls
    worker.path.unlink()
    assert worker.tick(manual=True)
    settle(worker)


def test_cancelled_admission_releases_shared_lease(tmp_path):
    clock = [NOW]
    first, _, transport = make(tmp_path, clock)
    second, _, competitor = make(tmp_path, clock)
    entered, finish = threading.Event(), threading.Event()
    results = []
    def block():
        entered.set()
        assert finish.wait(3)
    transport.on_describe = block
    admission = threading.Thread(target=lambda: results.append(first.tick(manual=True)))
    admission.start()
    try:
        assert entered.wait(3)
        first.cancel_current()
        assert not second.tick(manual=True)
        assert not competitor.calls
    finally:
        finish.set()
        admission.join(3)
        settle(first)
        settle(second)
    assert results == [False]
    assert not transport.calls
    assert second.tick(manual=True)
    settle(second)
