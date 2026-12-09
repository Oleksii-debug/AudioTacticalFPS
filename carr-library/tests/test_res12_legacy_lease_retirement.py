"""Non-destructive V1 retirement: no legacy leaf is removed by a V2 observer."""
import os
from pathlib import Path
import time
from uuid import uuid4

import pytest

from carr_library.operations import _locks, broker
from carr_library.operations._locks import NativeLock
from carr_library.operations.models import ResourceLimits, ResourceRequest, ResourceStateError


def _broker(tmp_path):
    return broker.ResourceBroker(tmp_path / 'координатор',
                                 limits=ResourceLimits(cpu_slots=2, max_leases=2))


def _legacy_record(owner, identity):
    path = owner.leases_root / (identity + '.json')
    record = {'schema': 'carr-resource-lease/1', 'id': identity, 'operation_id': 'legacy',
              'owner_pid': os.getpid(), 'owner_token': uuid4().hex, 'created': time.time(),
              'request': ResourceRequest().to_dict(), 'disk_volumes': []}
    broker.atomic_json(path, record)
    return path


def _retired_pair(owner):
    identity = uuid4().hex
    receipt = _legacy_record(owner, identity)
    lock = NativeLock(receipt.with_suffix('.lock'), retain_path=True)
    assert lock.acquire()
    lock.release()
    return receipt, lock.path


def test_retired_legacy_pair_is_never_deleted_or_adopted(tmp_path):
    owner = _broker(tmp_path)
    receipt, path = _retired_pair(owner)
    before = receipt.read_bytes()
    identity = broker._slot_identity(path)
    assert owner.snapshot()['leases'] == []
    ids = set()
    for index in range(10):
        with owner.reserve(ResourceRequest(), operation_id=f'fresh-{index}') as lease:
            assert lease.id not in ids
            ids.add(lease.id)
            assert lease.record['schema'] == 'carr-resource-lease/2'
            assert owner.snapshot()['leases'] == [lease.record]
        assert owner.snapshot()['leases'] == []
        assert receipt.read_bytes() == before
        assert broker._slot_identity(path) == identity
    assert {p.name for p in owner.leases_root.iterdir()} == {
        receipt.name, path.name, 'slot-000.lock'}


def test_missing_legacy_lock_does_not_authorize_reexecution(tmp_path):
    owner = _broker(tmp_path)
    receipt = _legacy_record(owner, uuid4().hex)
    before = receipt.read_bytes()
    with pytest.raises(ResourceStateError, match='Legacy resource receipt has no native lock'):
        owner.snapshot()
    with pytest.raises(ResourceStateError, match='Legacy resource receipt has no native lock'):
        with owner.reserve(ResourceRequest(), operation_id='must-not-admit', timeout=0):
            pytest.fail('A V1 receipt cannot authorize recovery without its lock.')
    assert receipt.read_bytes() == before
    assert list(owner.leases_root.iterdir()) == [receipt]


def test_empty_legacy_lock_without_receipt_is_retained(tmp_path):
    owner = _broker(tmp_path)
    path = owner.leases_root / (uuid4().hex + '.lock')
    lock = NativeLock(path, retain_path=True)
    assert lock.acquire()
    lock.release()
    identity = broker._slot_identity(path)
    assert owner.snapshot()['leases'] == []
    with owner.reserve(ResourceRequest(), operation_id='new-generation') as lease:
        assert lease.record['schema'] == 'carr-resource-lease/2'
    assert broker._slot_identity(path) == identity


def test_live_legacy_lock_without_receipt_fails_closed(tmp_path):
    owner = _broker(tmp_path)
    path = owner.leases_root / (uuid4().hex + '.lock')
    lock = NativeLock(path, retain_path=True)
    assert lock.acquire()
    try:
        with pytest.raises(ResourceStateError, match='no valid reservation record'):
            owner.snapshot()
        assert lock.held and path.exists()
    finally:
        lock.release()


@pytest.mark.skipif(os.name == 'nt', reason='POSIX permits rename of a held native lock leaf')
@pytest.mark.parametrize('kind', ['regular', 'hardlink', 'symlink'])
def test_late_legacy_retirement_preserves_foreign_leaf(tmp_path, monkeypatch, kind):
    owner = _broker(tmp_path)
    receipt, path = _retired_pair(owner)
    old_receipt = receipt.read_bytes()
    payload = b'FOREIGN CONTENT MUST SURVIVE\n'
    foreign = tmp_path / 'foreign.txt'
    foreign.write_bytes(payload)
    detached = tmp_path / 'detached-native-lock'
    original_release = NativeLock.release
    original_regular = _locks.regular
    releasing = False
    replaced = False
    expected_identity = None

    def release(lock):
        nonlocal releasing
        if lock.path != path:
            return original_release(lock)
        releasing = True
        try:
            return original_release(lock)
        finally:
            releasing = False

    def swap_after_observation(value, **kwargs):
        nonlocal replaced, expected_identity
        info = original_regular(value, **kwargs)
        if releasing and Path(value) == path and not replaced:
            replaced = True
            path.rename(detached)
            if kind == 'regular':
                path.write_bytes(payload)
            elif kind == 'hardlink':
                os.link(foreign, path)
            else:
                path.symlink_to(foreign)
            observed = path.lstat()
            expected_identity = (observed.st_dev, observed.st_ino)
        return info

    monkeypatch.setattr(NativeLock, 'release', release)
    monkeypatch.setattr(_locks, 'regular', swap_after_observation)
    with pytest.raises((ResourceStateError, ValueError)):
        owner.snapshot()
    assert replaced, 'fault injection did not reach legacy release'
    assert detached.read_bytes() == b''
    assert foreign.read_bytes() == payload
    assert receipt.read_bytes() == old_receipt
    assert os.path.lexists(path)
    observed = path.lstat()
    assert (observed.st_dev, observed.st_ino) == expected_identity
    assert path.read_bytes() == payload


def test_legacy_probe_does_not_recreate_lock_removed_after_preflight(tmp_path, monkeypatch):
    owner = _broker(tmp_path)
    receipt, path = _retired_pair(owner)
    before = receipt.read_bytes()
    backend = (_locks._ExistingWindowsFileLock if os.name == 'nt'
               else _locks._ExistingUnixFileLock)
    original = backend._acquire
    removed = False

    def disappear(native):
        nonlocal removed
        if Path(native.lock_file) == path and not removed:
            removed = True
            path.unlink()
        return original(native)

    monkeypatch.setattr(backend, '_acquire', disappear)
    with pytest.raises(ResourceStateError, match='disappeared during retirement'):
        owner.snapshot()
    assert removed
    assert receipt.read_bytes() == before
    assert not os.path.lexists(path)
    with pytest.raises(ResourceStateError, match='Legacy resource receipt has no native lock'):
        with owner.reserve(ResourceRequest(), operation_id='must-not-admit', timeout=0):
            pytest.fail('A retry must not turn a missing lock into a new native owner.')
    assert list(owner.leases_root.iterdir()) == [receipt]
