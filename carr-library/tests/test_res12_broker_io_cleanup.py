"""Preserve original admission/job faults when releasing real native locks fails."""
import errno
import time
from pathlib import Path

import pytest

from carr_library.operations import broker, models
from carr_library.operations._locks import NativeLock


def _coordinator(tmp_path):
    return broker.ResourceBroker(tmp_path / 'координатор')


def _inject_release(monkeypatch, predicate):
    original = NativeLock.release
    calls = []

    def release(lock):
        original(lock)
        if predicate(lock) and not calls:
            calls.append(lock.path)
            raise OSError(errno.EIO, 'injected native release error')

    monkeypatch.setattr(NativeLock, 'release', release)
    return calls


def _primary(mode):
    if mode == 'stop':
        return models.ResourceCancelled('injected stop')
    return OSError(errno.ENOSPC, 'injected disk full')


def _assert_primary(caught, primary):
    assert caught.value is primary
    assert any('close also failed' in note for note in primary.__notes__)


@pytest.mark.parametrize('mode', ['disk', 'stop', 'release-only'])
def test_gate_primary(tmp_path, monkeypatch, mode):
    coordinator = _coordinator(tmp_path)
    calls = _inject_release(monkeypatch, lambda lock: lock.path.name == '.admission.lock')
    primary = _primary(mode) if mode != 'release-only' else None
    with pytest.raises(type(primary) if primary else OSError) as caught:
        with coordinator._gate(time.monotonic() + 5, lambda: False):
            if primary:
                raise primary
    if primary:
        _assert_primary(caught, primary)
    else:
        assert caught.value.errno == errno.EIO
    assert len(calls) == 1
    assert coordinator.snapshot()['leases'] == []


@pytest.mark.parametrize('mode', ['disk', 'stop'])
def test_stale_probe_primary(tmp_path, monkeypatch, mode):
    coordinator = _coordinator(tmp_path)
    receipt = coordinator.leases_root / ('a' * 32 + '.json')
    receipt.write_bytes(b'{}')
    lock_path = receipt.with_suffix('.lock')
    seed = NativeLock(lock_path, retain_path=True)
    assert seed.acquire()
    seed.release()
    lock_identity = broker._slot_identity(lock_path)
    primary = _primary(mode)
    calls = _inject_release(monkeypatch, lambda lock: lock.path == lock_path)
    original = broker._slot_identity
    visits = 0

    def identify(path):
        nonlocal visits
        if Path(path) == lock_path:
            visits += 1
            # First visit is preflight; second is inside the acquired probe.
            if visits == 2:
                raise primary
        return original(path)

    monkeypatch.setattr(broker, '_slot_identity', identify)
    with pytest.raises(type(primary)) as caught:
        coordinator.snapshot()
    _assert_primary(caught, primary)
    assert visits == 2 and len(calls) == 1
    assert receipt.read_bytes() == b'{}'
    assert original(lock_path) == lock_identity
    monkeypatch.setattr(broker, '_slot_identity', original)
    assert coordinator.snapshot()['leases'] == []
    assert receipt.read_bytes() == b'{}'
    assert original(lock_path) == lock_identity


@pytest.mark.parametrize('mode', ['disk', 'stop'])
def test_publication_primary(tmp_path, monkeypatch, mode):
    coordinator = _coordinator(tmp_path)
    primary = _primary(mode)
    original = broker.atomic_json
    calls = _inject_release(monkeypatch, lambda lock: lock.path.parent == coordinator.leases_root)

    def publish(path, *args, **kwargs):
        if Path(path).parent == coordinator.leases_root:
            raise primary
        return original(path, *args, **kwargs)

    monkeypatch.setattr(broker, 'atomic_json', publish)
    with pytest.raises(type(primary)) as caught:
        with coordinator.reserve(models.ResourceRequest(), operation_id='render'):
            pytest.fail('A failed publication must not dispatch work')
    _assert_primary(caught, primary)
    assert len(calls) == 1
    monkeypatch.setattr(broker, 'atomic_json', original)
    assert coordinator.snapshot()['leases'] == []
    with coordinator.reserve(models.ResourceRequest(), operation_id='render'):
        pass
    assert coordinator.snapshot()['leases'] == []


def test_gate_release_failure_after_publication_rolls_back(tmp_path, monkeypatch):
    coordinator = _coordinator(tmp_path)
    calls = _inject_release(monkeypatch, lambda lock: lock.path.name == '.admission.lock')
    with pytest.raises(OSError) as caught:
        with coordinator.reserve(models.ResourceRequest(), operation_id='render'):
            pytest.fail('No dispatch after admission gate failure')
    assert caught.value.errno == errno.EIO and len(calls) == 1
    assert not list(coordinator.leases_root.glob('*.json'))
    assert coordinator.snapshot()['leases'] == []
    with coordinator.reserve(models.ResourceRequest(), operation_id='render'):
        pass


@pytest.mark.parametrize('mode', ['disk', 'stop', 'release-only'])
def test_job_primary(tmp_path, monkeypatch, mode):
    coordinator = _coordinator(tmp_path)
    calls = _inject_release(monkeypatch, lambda lock: lock.path.parent == coordinator.leases_root)
    primary = _primary(mode) if mode != 'release-only' else None
    with pytest.raises(type(primary) if primary else OSError) as caught:
        with coordinator.reserve(models.ResourceRequest(), operation_id='ocr'):
            if primary:
                raise primary
    if primary:
        _assert_primary(caught, primary)
    else:
        assert caught.value.errno == errno.EIO
    assert len(calls) == 1
    assert coordinator.snapshot()['leases'] == []


def test_receipt_sync_primary(tmp_path, monkeypatch):
    coordinator = _coordinator(tmp_path)
    primary = OSError(errno.ENOSPC, 'injected release receipt sync failure')
    with pytest.raises(OSError) as caught:
        with coordinator.reserve(models.ResourceRequest(), operation_id='asr') as lease:
            calls = _inject_release(monkeypatch, lambda lock: lock.path == lease._lock.path)
            monkeypatch.setattr(broker, 'sync_directory', lambda _: (_ for _ in ()).throw(primary))
    _assert_primary(caught, primary)
    assert len(calls) == 1 and not lease._lock.held
    assert coordinator.snapshot()['leases'] == []


def test_release_does_not_repeat_native_release(tmp_path, monkeypatch):
    coordinator = _coordinator(tmp_path)
    original = NativeLock.release
    calls = []

    def release(lock):
        if lock.path.parent == coordinator.leases_root:
            calls.append(lock.path)
        original(lock)

    monkeypatch.setattr(NativeLock, 'release', release)
    with coordinator.reserve(models.ResourceRequest(), operation_id='translate') as lease:
        assert lease._lock.held
    assert calls == [lease._lock.path]
    assert lease._released and not lease._lock.held
    assert coordinator.snapshot()['leases'] == []
