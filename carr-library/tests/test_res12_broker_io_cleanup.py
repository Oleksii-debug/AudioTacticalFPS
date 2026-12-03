"""Preserve original admission/job faults when releasing real native locks fails."""
import errno
import os
import time
from pathlib import Path

import pytest

from carr_library.operations import broker, models, _state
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
    before = receipt.stat()
    primary = _primary(mode)
    calls = _inject_release(monkeypatch, lambda lock: lock.path == receipt.with_suffix('.lock'))
    original = broker.regular
    triggered = False

    def regular(path, **kwargs):
        nonlocal triggered
        # The first visit is enumeration; the second validates the unowned slot.
        if Path(path) == receipt:
            if triggered:
                raise primary
            triggered = True
        return original(path, **kwargs)

    monkeypatch.setattr(broker, 'regular', regular)
    with pytest.raises(type(primary)) as caught:
        coordinator.snapshot()
    _assert_primary(caught, primary)
    assert len(calls) == 1 and receipt.read_bytes() == b'{}'
    monkeypatch.setattr(broker, 'regular', original)
    assert coordinator.snapshot()['leases'] == []
    # Unrecognized unlocked bytes grant no deletion or reuse authority.
    after = receipt.stat()
    assert receipt.read_bytes() == b'{}'
    assert (after.st_dev, after.st_ino) == (before.st_dev, before.st_ino)
    contender = NativeLock(receipt.with_suffix('.lock'))
    assert contender.acquire()
    contender.release()
    with coordinator.reserve(models.ResourceRequest(), operation_id='after-stale-probe') as lease:
        assert lease.record['slot_id'] != receipt.stem
        assert receipt.read_bytes() == b'{}'
    assert coordinator.snapshot()['leases'] == []
    assert receipt.read_bytes() == b'{}'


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
    receipt, = coordinator.leases_root.glob('*.json')
    published = broker._read(receipt)
    assert published['schema'] == 'carr-resource-lease/2'
    assert published['slot_id'] == receipt.stem and published['operation_id'] == 'render'
    lock_path = receipt.with_suffix('.lock')
    before = lock_path.stat()
    contender = NativeLock(lock_path)
    assert contender.acquire()
    contender.release()
    assert coordinator.snapshot()['leases'] == []
    # Rollback closes native ownership. The valid stable slot is retained and
    # its next logical owner must have a fresh ID on the same native lock inode.
    with coordinator.reserve(models.ResourceRequest(), operation_id='render') as lease:
        assert lease.record['slot_id'] == receipt.stem
        assert lease.id != published['id']
        assert lease._lock.path == lock_path and lease._lock.held
        observed = os.fstat(lease._lock.lock._context.lock_file_fd)
        assert (observed.st_dev, observed.st_ino) == (before.st_dev, before.st_ino)
        assert [row['id'] for row in coordinator.snapshot()['leases']] == [lease.id]
    assert coordinator.snapshot()['leases'] == []
    assert list(coordinator.leases_root.glob('*.json')) == [receipt]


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
    """The real reused-receipt sync fault stays primary through native close."""
    coordinator = _coordinator(tmp_path)
    with coordinator.reserve(models.ResourceRequest(), operation_id='previous') as previous:
        pass
    receipt = previous._lock.path.with_suffix('.json')
    primary = OSError(errno.ENOSPC, 'injected reused receipt sync failure')
    original_sync, synced = _state.sync_directory, []
    calls = _inject_release(monkeypatch,
        lambda lock: bool(synced) and lock.path == previous._lock.path)

    def sync(path):
        if Path(path) == coordinator.leases_root:
            synced.append(Path(path))
            raise primary
        return original_sync(path)

    # Release retains metadata without a directory write. Reuse performs the
    # actual atomic replacement and directory sync while its native lock is held.
    monkeypatch.setattr(_state, 'sync_directory', sync)
    with pytest.raises(OSError) as caught:
        with coordinator.reserve(models.ResourceRequest(), operation_id='asr'):
            pytest.fail('Failed receipt synchronization must not dispatch work')
    _assert_primary(caught, primary)
    assert synced == [coordinator.leases_root] and len(calls) == 1
    published = broker._read(receipt)
    assert published['operation_id'] == 'asr'
    assert published['slot_id'] == previous.record['slot_id']
    assert published['id'] != previous.id
    contender = NativeLock(previous._lock.path)
    assert contender.acquire()
    contender.release()
    monkeypatch.setattr(_state, 'sync_directory', original_sync)
    assert coordinator.snapshot()['leases'] == []
    with coordinator.reserve(models.ResourceRequest(), operation_id='asr') as recovered:
        assert recovered.record['slot_id'] == previous.record['slot_id']
        assert recovered.id != published['id']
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
