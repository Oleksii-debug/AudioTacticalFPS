"""Actual native close must preserve replacement bytes in both lease protocols.

The late-close seam runs on Windows and POSIX: close the real descriptor first,
then replace the now-unowned pathname before returning to the original caller.
No native lock, acquisition, record publisher or resource accounting is mocked.
"""
from hashlib import sha256
import os
from pathlib import Path
import time
from uuid import uuid4

import pytest

from carr_library.operations import _locks, broker
from carr_library.operations.models import (
    ResourceLimits, ResourceRequest, ResourceStateError, ResourceTimeout,
)


def _owner(tmp_path):
    return broker.ResourceBroker(tmp_path / 'координатор',
                                 limits=ResourceLimits(cpu_slots=2, max_leases=2))


def _stale_v1(owner, *, with_receipt=True):
    identity = uuid4().hex
    path = owner.leases_root / (identity + '.lock')
    lock = _locks.NativeLock(path, retain_path=True)
    assert lock.acquire()
    try:
        if with_receipt:
            broker.atomic_json(path.with_suffix('.json'), {
                'schema': 'carr-resource-lease/1', 'id': identity,
                'operation_id': 'legacy-' + identity,
                'owner_pid': os.getpid(), 'owner_token': uuid4().hex,
                'created': time.time(), 'request': ResourceRequest().to_dict(),
                'disk_volumes': [],
            })
    finally:
        lock.release()
    return path


def _late_close(tmp_path, monkeypatch, *, legacy, kind):
    owner = _owner(tmp_path)
    manager, lease = None, None
    if legacy:
        path = _stale_v1(owner)
        receipt = path.with_suffix('.json')
        receipt_before = (receipt.stat().st_dev, receipt.stat().st_ino, receipt.read_bytes())
    else:
        manager = owner.reserve(ResourceRequest(), operation_id='current-generation')
        lease = manager.__enter__()
        assert lease.record['schema'] == 'carr-resource-lease/2'
        path = lease._lock.path
    payload = b'FOREIGN BYTES MUST SURVIVE THE REAL NATIVE CLOSE\n'
    foreign = tmp_path / 'foreign.bin'
    foreign.write_bytes(payload)
    expected_hash = sha256(payload).hexdigest()
    detached = tmp_path / 'original-empty-lock'
    selected = {'fd': None if legacy else lease._lock.lock._context.lock_file_fd,
                'swapped': False, 'identity': None, 'closed_lock': None}
    acquire, close = _locks.NativeLock.acquire, os.close

    def observed_acquire(lock):
        acquired = acquire(lock)
        if lock.path == path and acquired:
            selected['fd'] = lock.lock._context.lock_file_fd
            selected['closed_lock'] = lock
        return acquired

    def close_then_replace(descriptor):
        target = descriptor == selected['fd']
        result = close(descriptor)
        if target:
            # The real OS owner has ended, so rename is available on Windows too.
            selected['fd'] = None
            path.rename(detached)
            if kind == 'regular':
                path.write_bytes(payload)
            else:
                os.link(foreign, path)
            info = path.lstat()
            selected['identity'] = (info.st_dev, info.st_ino)
            selected['swapped'] = True
        return result

    with monkeypatch.context() as fault:
        fault.setattr(_locks.NativeLock, 'acquire', observed_acquire)
        fault.setattr(_locks.os, 'close', close_then_replace)
        if legacy:
            # V1 retirement rechecks the retained leaf after native release;
            # the changed path must fail closed without deleting either leaf.
            with pytest.raises((ResourceStateError, ValueError)):
                owner.snapshot()
        else:
            manager.__exit__(None, None, None)
    assert selected['swapped'], 'The actual selected descriptor was not closed.'
    assert detached.read_bytes() == b''
    assert os.path.lexists(path), 'Native release deleted a late foreign replacement.'
    info = path.lstat()
    assert (info.st_dev, info.st_ino) == selected['identity']
    assert sha256(path.read_bytes()).hexdigest() == expected_hash
    assert sha256(foreign.read_bytes()).hexdigest() == expected_hash
    if legacy:
        assert not selected['closed_lock'].held
        assert (receipt.stat().st_dev, receipt.stat().st_ino, receipt.read_bytes()) == receipt_before
    else:
        assert lease._released and not lease._lock.held
    with pytest.raises((ResourceStateError, ValueError)):
        owner.snapshot()
    assert path.read_bytes() == foreign.read_bytes() == payload


@pytest.mark.parametrize('kind', ['regular', 'hardlink'])
def test_stale_v1_close_preserves_late_foreign_replacement(tmp_path, monkeypatch, kind):
    _late_close(tmp_path, monkeypatch, legacy=True, kind=kind)


@pytest.mark.parametrize('kind', ['regular', 'hardlink'])
def test_current_slot_close_preserves_late_foreign_replacement(tmp_path, monkeypatch, kind):
    _late_close(tmp_path, monkeypatch, legacy=False, kind=kind)


def test_retained_legacy_inventory_does_not_grow_with_new_work(tmp_path):
    owner = _owner(tmp_path)
    legacy = [_stale_v1(owner, with_receipt=value) for value in (False, True)]
    before = {path.name: (path.stat().st_dev, path.stat().st_ino) for path in legacy}
    receipt = legacy[1].with_suffix('.json')
    receipt_before = (receipt.stat().st_dev, receipt.stat().st_ino, receipt.read_bytes())
    assert owner.snapshot()['leases'] == []
    generations = set()
    for number in range(80):
        with owner.reserve(ResourceRequest(), operation_id=f'new-{number}') as lease:
            assert lease.record['schema'] == 'carr-resource-lease/2'
            assert lease.id not in generations
            generations.add(lease.id)
        assert owner.snapshot()['leases'] == []
    assert {path.name: (path.stat().st_dev, path.stat().st_ino) for path in legacy} == before
    assert all(path.read_bytes() == b'' for path in legacy)
    assert list(owner.leases_root.glob('*.json')) == [receipt]
    assert (receipt.stat().st_dev, receipt.stat().st_ino, receipt.read_bytes()) == receipt_before
    assert len(list(owner.leases_root.glob('*.lock'))) <= len(legacy) + owner.limits.max_leases
    assert {path.name for path in owner.leases_root.glob('*.lock')
            if broker._IDENTITY.fullmatch(path.stem)} == set(before)


def test_original_legacy_budget_is_independent_of_fixed_slot_capacity(tmp_path, monkeypatch):
    owner = _owner(tmp_path)
    monkeypatch.setattr(broker, '_MAX_RECORDS', 2)
    legacy = [_stale_v1(owner, with_receipt=False) for _ in range(2)]
    with owner.reserve(ResourceRequest(), operation_id='first') as first:
        with owner.reserve(ResourceRequest(), operation_id='second') as second:
            assert {row['id'] for row in owner.snapshot()['leases']} == {first.id, second.id}
            with pytest.raises(ResourceTimeout):
                with owner.reserve(ResourceRequest(), operation_id='third', timeout=0):
                    pytest.fail('The retained legacy inventory must not hide live V2 usage.')
            excess = owner.leases_root / (uuid4().hex + '.lock')
            excess.write_bytes(b'')
            with pytest.raises(ResourceStateError, match='Legacy resource inventory'):
                owner.snapshot()
            assert all(path.read_bytes() == b'' for path in (*legacy, excess))
            assert first._lock.held and second._lock.held
    assert not first._lock.held and not second._lock.held


@pytest.mark.parametrize('kind', ['regular', 'hardlink'])
def test_foreign_legacy_bytes_are_never_reaped_or_promoted(tmp_path, kind):
    owner = _owner(tmp_path)
    foreign = tmp_path / 'unrelated-input.bin'
    foreign.write_bytes(b'KEEP THIS ORIGINAL INPUT')
    lock = owner.leases_root / (uuid4().hex + '.lock')
    if kind == 'regular':
        lock.write_bytes(foreign.read_bytes())
    else:
        os.link(foreign, lock)
    before = (lock.lstat().st_dev, lock.lstat().st_ino, lock.read_bytes())
    with pytest.raises((ResourceStateError, ValueError)):
        owner.snapshot()
    assert (lock.lstat().st_dev, lock.lstat().st_ino, lock.read_bytes()) == before
    assert foreign.read_bytes() == before[2]
    assert not list(owner.leases_root.glob('slot-*.lock'))
