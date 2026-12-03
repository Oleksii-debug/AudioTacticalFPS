"""Actual native admission ownership during genuine schema5 backup."""
from contextlib import contextmanager
from threading import Thread
import time

import pytest

from carr_library.application import LibraryApp
from carr_library.ingest.writer_guard import writer_lease
from carr_library.library_backup import create_backup, verify_backup
from carr_library.operations import (ResourceBroker, ResourceCancelled,
    ResourceConflict, ResourceRequest, ResourceTimeout)
from carr_library.security._files import TrustError
from carr_library.security.schema_transition_command import _idle_library


def none():
    return False


def other_thread_snapshot(broker):
    observed = []
    def run():
        try:
            broker.snapshot(timeout=0)
        except ResourceTimeout:
            observed.append('blocked')
        else:
            observed.append('entered')
    thread = Thread(target=run)
    thread.start()
    thread.join(3)
    assert not thread.is_alive()
    return observed


def test_default_gate_stays_nonreentrant_and_releases_after_failure(tmp_path):
    broker = ResourceBroker(tmp_path / 'resources')
    with pytest.raises(RuntimeError, match='deliberate failure'):
        with broker._gate(time.monotonic(), none):
            with pytest.raises(ResourceTimeout):
                with broker._gate(time.monotonic(), none):
                    pytest.fail('An ordinary gate cannot borrow itself.')
            raise RuntimeError('deliberate failure')
    assert broker.snapshot(timeout=0)['leases'] == []


def test_maintenance_borrows_only_same_thread_root_and_held_native_gate(tmp_path):
    broker = ResourceBroker(tmp_path / 'resources')
    other = ResourceBroker(tmp_path / 'other-resources')
    with broker._maintenance_gate(time.monotonic(), none):
        assert broker.snapshot(timeout=0)['leases'] == []
        assert ResourceBroker(broker.root).snapshot(timeout=0)['leases'] == []
        assert other.snapshot(timeout=0)['leases'] == []
        assert other_thread_snapshot(broker) == ['blocked']
        with pytest.raises(ResourceConflict, match='Another maintenance'):
            with broker._maintenance_gate(time.monotonic(), none):
                pytest.fail('A second maintenance owner cannot adopt the retained gate.')
        with pytest.raises(ResourceCancelled):
            with broker._gate(time.monotonic(), lambda: True):
                pytest.fail('Borrowed admission must still respect cancellation.')
        assert other_thread_snapshot(broker) == ['blocked']
    assert other_thread_snapshot(broker) == ['entered']


def test_idle_refuses_real_live_operation_and_preserves_its_owner(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    broker = ResourceBroker.for_app(app.root)
    with broker.reserve(ResourceRequest(), operation_id='actual-running-fixture', timeout=0) as owner:
        with pytest.raises(TrustError, match='Finish current library operations'):
            with _idle_library(app.root, none):
                pytest.fail('Maintenance cannot run through another active reservation.')
        owner.checkpoint()
        assert len(broker.snapshot()['leases']) == 1
    with _idle_library(app.root, none):
        assert broker.snapshot()['leases'] == []


def test_complete_v5_backup_borrows_resource_policy_gate_without_releasing_it(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Real V5 snapshot under both owners')
    broker = ResourceBroker.for_app(app.root)
    policy = (app.root / 'state/operations/resources.json').read_bytes()
    with _idle_library(app.root, none), writer_lease(app.root) as owner:
        receipt = create_backup(app, tmp_path / 'backup-v5', writer_owner=owner)
        owner.check(app.root)
        manifest = verify_backup(tmp_path / 'backup-v5', receipt)
        assert manifest['schema_version'] == 5
        assert (tmp_path / 'backup-v5/sidecars/state/operations/resources.json').read_bytes() == policy
        assert other_thread_snapshot(broker) == ['blocked']
    assert other_thread_snapshot(broker) == ['entered']


def test_snapshot_failure_keeps_maintenance_gate_until_outer_exit(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    broker = ResourceBroker.for_app(app.root)
    with _idle_library(app.root, none), writer_lease(app.root) as owner:
        with pytest.raises(InterruptedError):
            create_backup(app, tmp_path / 'cancelled-backup',
                          writer_owner=owner, cancelled=lambda: True)
        owner.check(app.root)
        assert other_thread_snapshot(broker) == ['blocked']
    assert other_thread_snapshot(broker) == ['entered']
