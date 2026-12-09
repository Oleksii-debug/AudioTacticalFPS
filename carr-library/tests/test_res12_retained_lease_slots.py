"""Bounded retained native slots preserve unique generation receipts and fail closed."""
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

import pytest

from carr_library.operations import broker
from carr_library.operations._locks import NativeLock
from carr_library.operations.models import ResourceLimits, ResourceRequest, ResourceStateError, ResourceTimeout


def _broker(tmp_path):
    return broker.ResourceBroker(tmp_path / 'координатор',
                                 limits=ResourceLimits(cpu_slots=2, max_leases=2))


def test_two_live_slots_and_new_generation_reuse(tmp_path):
    owner = _broker(tmp_path)
    with owner.reserve(ResourceRequest(), operation_id='render') as first:
        with owner.reserve(ResourceRequest(), operation_id='ocr') as second:
            assert first.id != second.id
            assert first._lock.path != second._lock.path
            assert {item['id'] for item in owner.snapshot()['leases']} == {first.id, second.id}
            with pytest.raises(ResourceTimeout):
                with owner.reserve(ResourceRequest(), operation_id='third', timeout=0):
                    pytest.fail('A third operation cannot enter the two-slot policy.')
        assert second._lock.path.exists()
        with owner.reserve(ResourceRequest(), operation_id='translation') as third:
            assert third._lock.path == second._lock.path
            assert third.id not in (first.id, second.id)
            assert third.record['slot'] == second.record['slot']
            assert third.record['lock_identity'] == second.record['lock_identity']
    assert owner.snapshot()['leases'] == []
    assert len(list(owner.leases_root.glob('*.lock'))) == 2


def test_crashed_generation_reaped_without_removing_slot(tmp_path):
    owner = _broker(tmp_path)
    child = '''import os, sys
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceRequest
b = ResourceBroker(sys.argv[1])
with b.reserve(ResourceRequest(), operation_id="asr-crash"):
    os._exit(23)
'''
    package_root = str(Path(broker.__file__).resolve().parents[2])
    env = dict(os.environ, PYTHONPATH=package_root + os.pathsep + os.environ.get('PYTHONPATH', ''))
    run = subprocess.run([sys.executable, '-c', child, str(owner.root)],
                         env=env, capture_output=True, timeout=20)
    assert run.returncode == 23, run.stderr.decode(errors='replace')
    receipts = list(owner.leases_root.glob('*.json'))
    assert len(receipts) == 1
    old = broker._read(receipts[0])
    path = owner.leases_root / f"slot-{old['slot']:03x}.lock"
    inode = broker._slot_identity(path)
    assert owner.snapshot()['leases'] == []
    assert not receipts[0].exists()
    assert broker._slot_identity(path) == inode
    with owner.reserve(ResourceRequest(), operation_id='asr-crash') as fresh:
        assert fresh.id != old['id']
        assert fresh._lock.path == path
        assert fresh.record['lock_identity'] == inode


@pytest.mark.skipif(os.name == 'nt', reason='POSIX permits rename of a held native slot')
@pytest.mark.parametrize('replace', [False, True], ids=['missing', 'empty-replacement'])
def test_live_generation_cannot_be_reaped_after_slot_path_replacement(tmp_path, replace):
    owner = _broker(tmp_path)
    manager = owner.reserve(ResourceRequest(), operation_id='render')
    lease = manager.__enter__()
    path = lease._lock.path
    receipt = owner.leases_root / (lease.id + '.json')
    before = receipt.read_bytes()
    detached = tmp_path / 'detached-native-slot'
    path.rename(detached)
    if replace:
        path.touch()
    try:
        with pytest.raises(ResourceStateError):
            owner.snapshot()
        assert receipt.read_bytes() == before and lease._lock.held
        with pytest.raises(ResourceStateError):
            with owner.reserve(ResourceRequest(), operation_id='must-not-admit', timeout=0):
                pytest.fail('A replaced slot cannot authorize another operation.')
        assert receipt.read_bytes() == before
    finally:
        with pytest.raises(ResourceStateError):
            manager.__exit__(None, None, None)
    assert not lease._lock.held
    assert detached.read_bytes() == b''
    assert path.exists() is replace


def test_duplicate_generation_receipts_are_not_deleted(tmp_path):
    owner = _broker(tmp_path)
    with owner.reserve(ResourceRequest(), operation_id='render') as lease:
        duplicate_id = broker._slot_generation(lease.record['slot'])
        duplicate = owner.leases_root / (duplicate_id + '.json')
        broker.atomic_json(duplicate, dict(lease.record, id=duplicate_id))
        before = duplicate.read_bytes()
        try:
            with pytest.raises(ResourceStateError, match='Multiple generations'):
                owner.snapshot()
            assert duplicate.read_bytes() == before
            assert lease._lock.held
        finally:
            duplicate.unlink()
    assert owner.snapshot()['leases'] == []


def test_live_slot_without_record_fails_closed(tmp_path):
    owner = _broker(tmp_path)
    path = owner.leases_root / 'slot-000.lock'
    lock = NativeLock(path, retain_path=True)
    assert lock.acquire()
    try:
        with pytest.raises(ResourceStateError, match='no valid generation'):
            owner.snapshot()
        assert lock.held
    finally:
        lock.release()
    assert owner.snapshot()['leases'] == []
    assert path.exists()


def test_v1_live_receipt_blocks_v2_until_drained(tmp_path):
    owner = _broker(tmp_path)
    identity = uuid4().hex
    receipt = owner.leases_root / (identity + '.json')
    lock = NativeLock(receipt.with_suffix('.lock'))
    assert lock.acquire()
    record = {'schema': 'carr-resource-lease/1', 'id': identity, 'operation_id': 'legacy',
              'owner_pid': os.getpid(), 'owner_token': uuid4().hex, 'created': time.time(),
              'request': ResourceRequest().to_dict(), 'disk_volumes': []}
    broker.atomic_json(receipt, record)
    try:
        assert owner.snapshot()['leases'] == [record]
        with pytest.raises(ResourceTimeout, match='legacy resource reservations'):
            with owner.reserve(ResourceRequest(), operation_id='new-generation', timeout=0):
                pytest.fail('A new generation must not start before old workers drain.')
        assert list(owner.leases_root.glob('slot-*.lock')) == []
        assert receipt.exists() and lock.held
    finally:
        # The cooperating V1 owner removes its own receipt before release.
        receipt.unlink()
        lock.release()
    assert owner.snapshot()['leases'] == []
    with owner.reserve(ResourceRequest(), operation_id='new-generation') as lease:
        assert lease.record['schema'] == 'carr-resource-lease/2'
        assert owner.snapshot()['leases'] == [lease.record]


def test_policy_shrink_retains_bounded_slots_without_invalidating_live_owner(tmp_path):
    owner = _broker(tmp_path)
    first = owner.reserve(ResourceRequest(), operation_id='first')
    first_lease = first.__enter__()
    second = owner.reserve(ResourceRequest(), operation_id='second')
    second_lease = second.__enter__()
    first.__exit__(None, None, None)
    try:
        owner.configure(ResourceLimits(cpu_slots=2, max_leases=1))
        assert owner.snapshot()['leases'][0]['id'] == second_lease.id
        assert second_lease._lock.held
        with pytest.raises(ResourceTimeout):
            with owner.reserve(ResourceRequest(), operation_id='third', timeout=0):
                pytest.fail('Shrunk policy must still count the older high slot.')
    finally:
        second.__exit__(None, None, None)
    with owner.reserve(ResourceRequest(), operation_id='fresh') as fresh:
        assert fresh._lock.path == first_lease._lock.path
        assert fresh.id not in (first_lease.id, second_lease.id)
    assert owner.snapshot()['leases'] == []
    assert len(list(owner.leases_root.glob('*.lock'))) == 2


@pytest.mark.parametrize('with_receipt', [False, True], ids=['idle-slot', 'stale-generation'])
@pytest.mark.parametrize('route', ['snapshot', 'reserve'])
def test_observed_slot_disappears_before_native_probe(tmp_path, monkeypatch, with_receipt, route):
    """Never recreate a previously observed slot during stale recovery."""
    owner = _broker(tmp_path)
    with owner.reserve(ResourceRequest(), operation_id='original') as lease:
        path = lease._lock.path
        record = dict(lease.record)
    assert path.exists()
    receipt = owner.leases_root / (record['id'] + '.json')
    assert not receipt.exists()
    if with_receipt:
        broker.atomic_json(receipt, record)
        before = receipt.read_bytes()
    detached = tmp_path / 'detached-native-slot'
    original_identity = broker._slot_identity(path)
    original_acquire = NativeLock.acquire
    removed = False

    def disappear(lock):
        nonlocal removed
        if lock.path == path and not removed:
            removed = True
            path.rename(detached)
        return original_acquire(lock)

    monkeypatch.setattr(NativeLock, 'acquire', disappear)
    with pytest.raises(ResourceStateError) as error:
        if route == 'snapshot':
            owner.snapshot()
        else:
            with owner.reserve(ResourceRequest(), operation_id='must-not-admit', timeout=0):
                pytest.fail('A missing observed slot cannot authorize another operation.')
    assert removed, 'fault injection did not reach the native recovery probe'
    assert not os.path.lexists(path), 'recovery recreated a missing slot'
    assert 'disappeared during recovery' in str(error.value)
    assert broker._slot_identity(detached) == original_identity
    if with_receipt:
        assert receipt.read_bytes() == before
        with pytest.raises(ResourceStateError, match='lost its native slot'):
            owner.snapshot()
        assert receipt.read_bytes() == before and not os.path.lexists(path)
    else:
        assert not receipt.exists()
    assert set(owner.leases_root.iterdir()) == ({receipt} if with_receipt else set())
