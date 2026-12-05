"""RES-12 regressions: exact record budget, native lock cleanup and cancellation."""
import errno
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from carr_library.audio import jobs
from carr_library.operations import _state, broker, models
from carr_library.operations._locks import NativeLock


def _coordinator(tmp_path):
    return broker.ResourceBroker(tmp_path / 'координатор', limits=models.ResourceLimits(cpu_slots=2))


def _record_bytes(size):
    return b'{"x":"' + b'a' * (size - 8) + b'"}'


@pytest.mark.parametrize('size', [32767, 32768])
def test_exact_record_budget_accepts_boundary(tmp_path, size):
    path = tmp_path / 'record.json'
    path.write_bytes(_record_bytes(size))
    assert path.stat().st_size == size
    assert broker._read(path) == {'x': 'a' * (size - 8)}


def test_oversize_record_rejected_before_decode(tmp_path):
    path = tmp_path / 'record.json'
    path.write_bytes(_record_bytes(32769))
    with pytest.raises(models.ResourceStateError):
        broker._read(path)


@pytest.mark.parametrize('size', [32769, 65536, 1048576])
def test_record_replaced_after_preflight_still_bounded(tmp_path, monkeypatch, size):
    path = tmp_path / 'record.json'
    path.write_text('{}', encoding='utf-8')
    staged = tmp_path / 'replacement.json'
    staged.write_bytes(_record_bytes(size))
    original = broker.regular
    replaced = False

    def checked(incoming, **kwargs):
        nonlocal replaced
        info = original(incoming, **kwargs)
        if Path(incoming) == path and not replaced:
            replaced = True
            os.replace(staged, path)
        return info

    monkeypatch.setattr(broker, 'regular', checked)
    with pytest.raises(models.ResourceStateError):
        broker._read(path)
    assert replaced and path.stat().st_size == size


@pytest.mark.parametrize('limit', [0, -1, True, 33554433])
def test_state_read_does_not_expand_shared_ceiling(tmp_path, limit):
    path = tmp_path / 'record.json'
    path.write_text('{}', encoding='utf-8')
    with pytest.raises(ValueError):
        _state.read_json(path, limit=limit)


def test_state_default_budget_still_allows_larger_typed_sidecar(tmp_path):
    path = tmp_path / 'large.json'
    path.write_bytes(_record_bytes(65536))
    assert _state.read_json(path) == {'x': 'a' * (65536 - 8)}


@pytest.mark.parametrize('value', [10**400, -(10**400), float('inf'), float('nan'), True])
def test_invalid_timeout_is_value_error(value):
    with pytest.raises(ValueError):
        models._seconds(value, 'timeout')


@pytest.mark.parametrize('value', [0, 0.125, 86400])
def test_valid_timeout(value):
    assert models._seconds(value, 'timeout') == float(value)


def test_snapshot_honors_stop_before_pending_cleanup(tmp_path, monkeypatch):
    coordinator = _coordinator(tmp_path)
    pending = coordinator.leases_root / '.pending-fixture'
    pending.write_bytes(b'partial')
    stopped = False
    original = broker.regular

    def checked(path, **kwargs):
        nonlocal stopped
        info = original(path, **kwargs)
        if Path(path) == pending:
            stopped = True
        return info

    monkeypatch.setattr(broker, 'regular', checked)
    with pytest.raises(models.ResourceCancelled):
        coordinator.snapshot(cancelled=lambda: stopped)
    assert pending.read_bytes() == b'partial'
    assert coordinator.snapshot()['leases'] == []
    assert not pending.exists()


def test_snapshot_stop_during_native_probe_preserves_receipt(tmp_path, monkeypatch):
    coordinator = _coordinator(tmp_path)
    identity = 'a' * 32
    receipt = coordinator.leases_root / (identity + '.json')
    receipt.write_bytes(b'{}')
    lock_path = receipt.with_suffix('.lock')
    seed = NativeLock(lock_path, retain_path=True)
    assert seed.acquire()
    seed.release()
    lock_identity = broker._slot_identity(lock_path)
    stopped = False
    original = NativeLock.acquire

    def acquire(lock):
        nonlocal stopped
        acquired = original(lock)
        if lock.path == lock_path and acquired:
            stopped = True
        return acquired

    monkeypatch.setattr(NativeLock, 'acquire', acquire)
    with pytest.raises(models.ResourceCancelled):
        coordinator.snapshot(cancelled=lambda: stopped)
    assert stopped
    assert receipt.read_bytes() == b'{}'
    assert broker._slot_identity(lock_path) == lock_identity
    monkeypatch.setattr(NativeLock, 'acquire', original)
    # Cancellation closes the actual native owner but retains its empty leaf.
    # Removing the pathname here would reintroduce the late-unlink race.
    retained = receipt.with_suffix('.lock')
    assert retained.read_bytes() == b''
    probe = NativeLock(retained, retain_path=True, existing_only=True)
    assert probe.acquire(), 'The cancelled stale probe must release its native owner.'
    probe.release()
    assert coordinator.snapshot()['leases'] == []
    assert receipt.read_bytes() == b'{}'
    assert broker._slot_identity(lock_path) == lock_identity


def test_snapshot_stop_during_live_read_preserves_owner(tmp_path, monkeypatch):
    coordinator = _coordinator(tmp_path)
    stopped = False
    original = broker._read
    with coordinator.reserve(models.ResourceRequest(), operation_id='asr-fixture') as lease:
        receipt = coordinator.leases_root / (lease.id + '.json')
        before = receipt.read_bytes()

        def read(path):
            nonlocal stopped
            value = original(path)
            if Path(path) == receipt:
                stopped = True
            return value

        monkeypatch.setattr(broker, '_read', read)
        with pytest.raises(models.ResourceCancelled):
            coordinator.snapshot(cancelled=lambda: stopped)
        assert receipt.read_bytes() == before and lease._lock.held
        assert coordinator.snapshot()['leases'][0]['id'] == lease.id
    assert coordinator.snapshot()['leases'] == []


def test_stop_after_policy_read_cannot_return_snapshot(tmp_path, monkeypatch):
    coordinator = _coordinator(tmp_path)
    stopped = False
    original = broker._read

    def read(path):
        nonlocal stopped
        value = original(path)
        if Path(path) == coordinator.policy_path:
            stopped = True
        return value

    monkeypatch.setattr(broker, '_read', read)
    with pytest.raises(models.ResourceCancelled):
        coordinator.snapshot(cancelled=lambda: stopped)
    assert coordinator.snapshot()['leases'] == []


def test_stop_during_summary_calculation(tmp_path, monkeypatch):
    coordinator = _coordinator(tmp_path)
    stopped = False
    original = coordinator._usage

    def usage(active):
        nonlocal stopped
        value = original(active)
        stopped = True
        return value

    monkeypatch.setattr(coordinator, '_usage', usage)
    with pytest.raises(models.ResourceCancelled):
        coordinator.snapshot(cancelled=lambda: stopped)
    assert coordinator.snapshot()['leases'] == []


def test_reserve_stop_before_duplicate_dispatch_preserves_existing_lease(tmp_path, monkeypatch):
    coordinator = _coordinator(tmp_path)
    stopped = False
    original = broker._read
    with coordinator.reserve(models.ResourceRequest(), operation_id='duplicate-fixture') as first:
        receipt = coordinator.leases_root / (first.id + '.json')
        before = receipt.read_bytes()

        def read(path):
            nonlocal stopped
            result = original(path)
            if Path(path) == receipt:
                stopped = True
            return result

        monkeypatch.setattr(broker, '_read', read)
        with pytest.raises(models.ResourceCancelled):
            with coordinator.reserve(models.ResourceRequest(), operation_id='duplicate-fixture',
                                     cancelled=lambda: stopped, timeout=0):
                pytest.fail('A stopped job must not be admitted')
        assert receipt.read_bytes() == before and first._lock.held
    assert coordinator.snapshot()['leases'] == []


def test_disappearing_legacy_native_lock_preserves_ambiguous_receipt(tmp_path, monkeypatch):
    coordinator = _coordinator(tmp_path)
    identity = 'b' * 32
    receipt = coordinator.leases_root / (identity + '.json')
    receipt.write_bytes(b'{}')
    owner = NativeLock(receipt.with_suffix('.lock'), retain_path=True)
    assert owner.acquire()
    original = broker._slot_identity
    released = False

    def checked(path):
        nonlocal released
        if Path(path) == owner.path and not released:
            owner.release()
            owner.path.unlink()
            released = True
        return original(path)

    monkeypatch.setattr(broker, '_slot_identity', checked)
    try:
        with pytest.raises(models.ResourceStateError, match='Legacy resource receipt has no native lock'):
            coordinator.snapshot()
        assert released
        assert receipt.read_bytes() == b'{}'
        assert not owner.path.exists()
        with pytest.raises(models.ResourceStateError, match='Legacy resource receipt has no native lock'):
            coordinator.snapshot()
        assert receipt.read_bytes() == b'{}'
        assert not owner.path.exists()
    finally:
        owner.release()


@pytest.mark.parametrize('name', ['c'*32 + '.json', '.pending-fixture', 'invalid.lock'])
def test_disappearing_unexpected_entry_is_not_ignored(tmp_path, monkeypatch, name):
    coordinator = _coordinator(tmp_path)
    entry = coordinator.leases_root / name
    entry.write_bytes(b'{}')
    original = broker.regular

    def checked(path, **kwargs):
        if Path(path) == entry:
            entry.unlink(missing_ok=True)
        return original(path, **kwargs)

    monkeypatch.setattr(broker, 'regular', checked)
    with pytest.raises(FileNotFoundError):
        coordinator.snapshot()


def test_disk_reserve_refusal_leaves_no_lease_and_retry_works(tmp_path, monkeypatch):
    coordinator = _coordinator(tmp_path)
    request = models.ResourceRequest(disk_path=tmp_path, disk_bytes=4096)
    usage = broker.shutil.disk_usage(tmp_path)
    monkeypatch.setattr(broker.shutil, 'disk_usage', lambda path: type(usage)(usage.total, usage.total, 0))
    with pytest.raises(models.ResourceTimeout, match='actual free disk reserve'):
        with coordinator.reserve(request, operation_id='render-fixture', timeout=0):
            pytest.fail('No disk space')
    assert coordinator.snapshot()['leases'] == []
    monkeypatch.setattr(broker.shutil, 'disk_usage', lambda path: type(usage)(usage.total, 0, usage.total))
    with coordinator.reserve(request, operation_id='render-fixture', timeout=0) as lease:
        assert coordinator.snapshot()['leases'][0]['id'] == lease.id
    assert coordinator.snapshot()['leases'] == []


def test_enospc_before_publication_leaves_no_receipt(tmp_path, monkeypatch):
    coordinator = _coordinator(tmp_path)
    original = os.fsync

    def fail(_fd):
        raise OSError(errno.ENOSPC, 'synthetic disk full')

    monkeypatch.setattr(os, 'fsync', fail)
    with pytest.raises(OSError) as exc:
        with coordinator.reserve(models.ResourceRequest(), operation_id='ocr-fixture', timeout=0):
            pytest.fail('A failed publication cannot admit work')
    assert exc.value.errno == errno.ENOSPC
    monkeypatch.setattr(os, 'fsync', original)
    assert list(coordinator.leases_root.glob('*.json')) == []
    assert list(coordinator.leases_root.glob('.pending-*')) == []
    with coordinator.reserve(models.ResourceRequest(), operation_id='ocr-fixture', timeout=0):
        assert len(coordinator.snapshot()['leases']) == 1
    assert coordinator.snapshot()['leases'] == []


def test_actual_process_exit_reaps_receipt_then_same_operation_can_resume(tmp_path):
    coordinator = _coordinator(tmp_path)
    child = '''import os, sys
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceRequest
b = ResourceBroker(sys.argv[1])
with b.reserve(ResourceRequest(), operation_id="asr-crash-fixture"):
    os._exit(23)
'''
    # The source-tree package may have been injected by pytest rather than installed.
    package_root = str(Path(broker.__file__).resolve().parents[2])
    env = dict(os.environ, PYTHONPATH=package_root + os.pathsep + os.environ.get('PYTHONPATH', ''))
    process = subprocess.run([sys.executable, '-c', child, str(coordinator.root)],
                             env=env, capture_output=True, timeout=20)
    assert process.returncode == 23, process.stderr.decode(errors='replace')
    assert len(list(coordinator.leases_root.glob('*.json'))) == 1
    assert coordinator.snapshot()['leases'] == []
    assert list(coordinator.leases_root.glob('*.json')) == []
    with coordinator.reserve(models.ResourceRequest(), operation_id='asr-crash-fixture', timeout=0):
        assert len(coordinator.snapshot()['leases']) == 1
    assert coordinator.snapshot()['leases'] == []
