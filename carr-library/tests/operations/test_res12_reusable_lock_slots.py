"""Actual native slot reuse and late namespace substitutions; no heavy workers."""
from contextlib import ExitStack
from copy import deepcopy
import errno
import json
import os
from pathlib import Path
import time

import pytest

from carr_library.operations import ResourceBroker, ResourceLimits, ResourceRequest
from carr_library.operations.models import ResourceStateError, ResourceTimeout, ResourceUnavailable
from carr_library.operations import broker as module, _locks, _state
from carr_library.operations._locks import NativeLock


def coordinator(tmp_path, *, cpu=2, max_leases=64):
    return ResourceBroker(tmp_path / 'resources', limits=ResourceLimits(
        cpu_slots=cpu, memory_bytes=1024, disk_bytes=1024, min_free_disk_bytes=0,
        max_leases=max_leases))


def legacy_record(identity, *, cpu=2):
    return dict(schema='carr-resource-lease/1', id=identity, operation_id='legacy-holder',
        owner_pid=os.getpid(), owner_token='f' * 32, created=time.time(),
        request=ResourceRequest(cpu_slots=cpu).to_dict(), disk_volumes=[])


def names(broker):
    return sorted(path.name for path in broker.leases_root.iterdir())


def test_release_closes_native_owner_without_calling_pathname_backend(tmp_path, monkeypatch):
    path = tmp_path / ('a' * 32 + '.lock')
    lock = NativeLock(path)
    assert lock.acquire()
    descriptor = lock.lock._context.lock_file_fd
    inode = os.fstat(descriptor)
    with monkeypatch.context() as fault:
        fault.setattr(lock.lock, 'release',
                      lambda **kwargs: pytest.fail('Pathname-deleting backend release was reached.'))
        lock.release()
    assert not lock.held
    assert lock.lock._context.lock_file_fd is None
    assert lock.lock._context.lock_counter == 0
    with pytest.raises(OSError):
        os.fstat(descriptor)
    after = path.stat()
    assert (after.st_dev, after.st_ino, after.st_size) == (inode.st_dev, inode.st_ino, 0)
    contender = NativeLock(path)
    assert contender.acquire()
    contender.release()


def test_late_foreign_leaf_after_final_identity_observation_survives(tmp_path, monkeypatch):
    path, retired = tmp_path / ('a' * 32 + '.lock'), tmp_path / 'retired-owned-lock'
    lock = NativeLock(path)
    assert lock.acquire()
    descriptor = lock.lock._context.lock_file_fd
    actual_fstat = os.fstat
    observations = []
    payload = 'Чужі дані після останньої перевірки'.encode('utf-8')

    def boundary(fd):
        observed = actual_fstat(fd)
        if fd == descriptor and not observations:
            try:
                path.rename(retired)
            except PermissionError:
                # The actual Windows handle may deny renaming while it is held.
                # That measured denial is distinct from the POSIX substitution.
                assert os.name == 'nt'
                observations.append('native-rename-denied')
            else:
                path.write_bytes(payload)
                observations.append('substituted-after-final-observation')
        return observed

    try:
        with monkeypatch.context() as fault:
            fault.setattr(os, 'fstat', boundary)
            lock.release()
        assert len(observations) == 1 and not lock.held
        if observations == ['substituted-after-final-observation']:
            assert path.read_bytes() == payload
            assert retired.read_bytes() == b''
        else:
            assert path.read_bytes() == b''
    finally:
        if lock.held:
            lock._close_only()


def test_repeated_reservations_keep_two_names_and_distinct_logical_ids(tmp_path, monkeypatch):
    monkeypatch.setattr(module, '_MAX_RECORDS', 4)
    monkeypatch.setattr(module, '_MAX_SLOTS', 2)
    broker = coordinator(tmp_path)
    logical_ids, slots, lock_inodes = set(), set(), set()
    for index in range(40):
        if index % 7 == 0:
            broker = ResourceBroker(broker.root)
        with broker.reserve(ResourceRequest(), operation_id='serial-' + str(index), timeout=0) as lease:
            assert lease.id not in logical_ids
            logical_ids.add(lease.id)
            slots.add(lease.record['slot_id'])
            inode = os.fstat(lease._lock.lock._context.lock_file_fd)
            lock_inodes.add((inode.st_dev, inode.st_ino))
            assert [row['id'] for row in broker.snapshot()['leases']] == [lease.id]
        assert broker.snapshot()['leases'] == []
        assert len(names(broker)) == 2
    assert len(logical_ids) == 40
    assert len(slots) == len(lock_inodes) == 1
    slot = next(iter(slots))
    assert names(broker) == [slot + '.json', slot + '.lock']


def test_live_slots_never_overlap_and_only_released_slot_is_reused(tmp_path):
    broker = coordinator(tmp_path)
    first = broker.reserve(ResourceRequest(), operation_id='first', timeout=0)
    second = broker.reserve(ResourceRequest(), operation_id='second', timeout=0)
    one, two = first.__enter__(), second.__enter__()
    first_done = False
    try:
        assert one.record['slot_id'] != two.record['slot_id']
        with pytest.raises(ResourceTimeout):
            with broker.reserve(ResourceRequest(), operation_id='over-capacity', timeout=0):
                pytest.fail('Native live ownership was ignored.')
        first.__exit__(None, None, None)
        first_done = True
        with broker.reserve(ResourceRequest(), operation_id='third', timeout=0) as three:
            assert three.id not in (one.id, two.id)
            assert three.record['slot_id'] == one.record['slot_id']
            assert two._lock.held and three._lock.held
            assert {row['id'] for row in broker.snapshot()['leases']} == {two.id, three.id}
            one.release()
            assert three._lock.held
            with pytest.raises(ResourceStateError):
                one.checkpoint()
    finally:
        second.__exit__(None, None, None)
        if not first_done:
            first.__exit__(None, None, None)
    assert broker.snapshot()['leases'] == []
    assert len(names(broker)) == 4


def test_native_pool_cap_is_not_bypassed_by_larger_policy(tmp_path, monkeypatch):
    monkeypatch.setattr(module, '_MAX_SLOTS', 2)
    broker = coordinator(tmp_path, cpu=8, max_leases=8)
    with ExitStack() as held:
        held.enter_context(broker.reserve(ResourceRequest(), operation_id='one', timeout=0))
        held.enter_context(broker.reserve(ResourceRequest(), operation_id='two', timeout=0))
        with pytest.raises(ResourceUnavailable, match='No reusable resource slot'):
            with broker.reserve(ResourceRequest(), operation_id='third', timeout=0):
                pytest.fail('A new slot exceeded the physical pool bound.')
        assert len(broker.snapshot()['leases']) == 2
        assert len(names(broker)) == 4


@pytest.mark.parametrize('payload', [b'{broken record', b'foreign bytes', b'x' * 32769],
                         ids=['malformed-json', 'foreign-bytes', 'over-record-limit'])
def test_unlocked_unrecognized_bytes_are_retained_and_not_reused(tmp_path, payload):
    broker = coordinator(tmp_path)
    slot = 'a' * 32
    record = broker.leases_root / (slot + '.json')
    record.write_bytes(payload)
    assert broker.snapshot()['leases'] == []
    with broker.reserve(ResourceRequest(), operation_id='safe-new-slot', timeout=0) as lease:
        assert lease.record['slot_id'] != slot
        assert record.read_bytes() == payload
    assert record.read_bytes() == payload
    assert len(names(broker)) == 4


def test_unknown_pending_bytes_survive_snapshot_and_admission(tmp_path):
    broker = coordinator(tmp_path)
    pending = broker.leases_root / '.pending-retained-foreign'
    pending.write_bytes(b'bytes without an owned publication receipt')
    original = pending.read_bytes()
    assert broker.snapshot()['leases'] == []
    with broker.reserve(ResourceRequest(), operation_id='ordinary', timeout=0):
        assert pending.read_bytes() == original
    assert pending.read_bytes() == original
    assert len(names(broker)) == 3


def test_retained_pending_capacity_refuses_before_new_lock_creation(tmp_path, monkeypatch):
    monkeypatch.setattr(module, '_MAX_RECORDS', 4)
    broker = coordinator(tmp_path)
    for index in range(4):
        (broker.leases_root / ('.pending-' + str(index))).write_bytes(bytes([index]))
    before = {path.name: path.read_bytes() for path in broker.leases_root.iterdir()}
    assert broker.snapshot()['leases'] == []
    with pytest.raises(ResourceUnavailable, match='No reusable resource slot'):
        with broker.reserve(ResourceRequest(), operation_id='over-namespace', timeout=0):
            pytest.fail('Work started beyond the retained namespace budget.')
    assert {path.name: path.read_bytes() for path in broker.leases_root.iterdir()} == before


def test_json_only_slot_capacity_refuses_before_probe_creates_missing_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(module, '_MAX_RECORDS', 4)
    broker = coordinator(tmp_path)
    for index in range(3):
        (broker.leases_root / ('.pending-' + str(index))).write_bytes(bytes([index]))
    record = broker.leases_root / ('a' * 32 + '.json')
    _state.atomic_json(record, legacy_record('a' * 32))
    before = {path.name: path.read_bytes() for path in broker.leases_root.iterdir()}
    with pytest.raises(ResourceStateError, match='pool exceeds'):
        broker.snapshot()
    assert not record.with_suffix('.lock').exists()
    assert {path.name: path.read_bytes() for path in broker.leases_root.iterdir()} == before


def test_exact_prospective_namespace_boundary_can_reuse_legacy_slot(tmp_path, monkeypatch):
    monkeypatch.setattr(module, '_MAX_RECORDS', 4)
    broker = coordinator(tmp_path)
    for index in range(2):
        (broker.leases_root / ('.pending-' + str(index))).write_bytes(bytes([index]))
    slot = 'a' * 32
    _state.atomic_json(broker.leases_root / (slot + '.json'), legacy_record(slot))
    with broker.reserve(ResourceRequest(), operation_id='fits-exactly', timeout=0) as lease:
        assert lease.record['slot_id'] == slot
        assert lease.id != slot
    assert len(names(broker)) == 4
    assert broker.snapshot()['leases'] == []


def test_live_legacy_reservation_is_honored_then_migrated_only_after_unlock(tmp_path):
    broker = coordinator(tmp_path)
    slot = 'a' * 32
    path = broker.leases_root / (slot + '.json')
    _state.atomic_json(path, legacy_record(slot))
    lock = NativeLock(path.with_suffix('.lock'))
    assert lock.acquire()
    try:
        assert [row['id'] for row in broker.snapshot()['leases']] == [slot]
        with pytest.raises(ResourceTimeout):
            with broker.reserve(ResourceRequest(), operation_id='blocked-by-legacy', timeout=0):
                pytest.fail('An existing live legacy owner was ignored.')
    finally:
        lock.release()
    with broker.reserve(ResourceRequest(), operation_id='migrated', timeout=0) as lease:
        assert lease.record['schema'] == 'carr-resource-lease/2'
        assert lease.record['slot_id'] == slot and lease.id != slot
        assert _state.read_json(path) == lease.record
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('damage', ['duplicate_id', 'wrong_slot'])
def test_live_logical_identity_and_slot_binding_are_independently_enforced(tmp_path, damage):
    broker = coordinator(tmp_path)
    with broker.reserve(ResourceRequest(), operation_id='one', timeout=0) as one:
        with broker.reserve(ResourceRequest(), operation_id='two', timeout=0) as two:
            path = broker.leases_root / (two.record['slot_id'] + '.json')
            changed = deepcopy(two.record)
            changed['id' if damage == 'duplicate_id' else 'slot_id'] = (
                one.id if damage == 'duplicate_id' else one.record['slot_id'])
            _state.atomic_json(path, changed, replace=True)
            try:
                with pytest.raises(ResourceStateError):
                    broker.snapshot()
                assert one._lock.held and two._lock.held
            finally:
                _state.atomic_json(path, two.record, replace=True)


@pytest.mark.parametrize('existing', [False, True])
def test_changed_selected_record_cannot_be_published_over(tmp_path, monkeypatch, existing):
    broker = coordinator(tmp_path)
    if existing:
        with broker.reserve(ResourceRequest(), operation_id='previous', timeout=0):
            pass
    original = module.atomic_json
    touched = []
    payload = b'foreign bytes introduced after slot selection'

    def substitute(path, value, **kwargs):
        if value.get('schema') == 'carr-resource-lease/2' and not touched:
            path = Path(path)
            if existing:
                path.rename(path.with_suffix('.retained-outside-namespace'))
            path.write_bytes(payload)
            touched.append(path)
        return original(path, value, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(module, 'atomic_json', substitute)
        with pytest.raises((ValueError, FileExistsError)):
            with broker.reserve(ResourceRequest(), operation_id='refused', timeout=0):
                pytest.fail('Selected foreign data was overwritten.')
    assert len(touched) == 1 and touched[0].read_bytes() == payload
    probe = NativeLock(touched[0].with_suffix('.lock'))
    assert probe.acquire()
    probe.release()


def test_close_failure_is_reported_once_and_cannot_strand_slot_ownership(tmp_path, monkeypatch):
    broker = coordinator(tmp_path)
    context = broker.reserve(ResourceRequest(), operation_id='close-error', timeout=0)
    lease = context.__enter__()
    descriptor = lease._lock.lock._context.lock_file_fd
    actual_close, calls = os.close, []

    def close_then_error(fd):
        actual_close(fd)
        if fd == descriptor and not calls:
            calls.append(fd)
            raise OSError(errno.EIO, 'actual close completed before reported error')

    with monkeypatch.context() as fault:
        fault.setattr(os, 'close', close_then_error)
        with pytest.raises(OSError, match='actual close completed'):
            context.__exit__(None, None, None)
    assert calls == [descriptor] and not lease._lock.held
    assert lease._released
    assert broker.snapshot()['leases'] == []
    with broker.reserve(ResourceRequest(), operation_id='after-close-error', timeout=0) as next_lease:
        assert next_lease.record['slot_id'] == lease.record['slot_id']
        assert next_lease.id != lease.id


def test_unsafe_path_deletion_mode_is_refused_before_any_file_is_created(tmp_path):
    path = tmp_path / 'unsafe.lock'
    with pytest.raises(ResourceStateError, match='pathname cleanup'):
        NativeLock(path, retain_path=False)
    assert not path.exists()
