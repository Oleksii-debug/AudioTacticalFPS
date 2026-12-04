"""Managed transaction checks with the real retained resource coordinator.

The existing signed-package/standard-setup fixture uses nonexecutable program
bytes and synthetic registry records. Native admission and writer ownership,
backup publication, transaction recovery, and filesystem identities are real.
These checks do not execute an older application or claim native setup coverage.
"""
import json
import os
from pathlib import Path
import time
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.library_backup import restore_backup
from carr_library.operations import ResourceBroker, ResourceRequest
from carr_library.operations._locks import NativeLock
from carr_library.operations._state import atomic_json
from carr_library.security._files import TrustError
from carr_library.security.maintenance import _idle_library
from tests.security.test_managed_installation import managed, _assert_original


def _legacy(owner):
    identity = uuid4().hex
    path = owner.leases_root / (identity + '.lock')
    lock = NativeLock(path, retain_path=True)
    assert lock.acquire()
    try:
        atomic_json(path.with_suffix('.json'), {
            'schema': 'carr-resource-lease/1', 'id': identity,
            'operation_id': 'pre-upgrade-' + identity,
            'owner_pid': os.getpid(), 'owner_token': uuid4().hex,
            'created': time.time(), 'request': ResourceRequest().to_dict(),
            'disk_volumes': [],
        })
    finally:
        lock.release()
    info = path.lstat()
    return path, (info.st_dev, info.st_ino)


def _slots(owner):
    return {path.name: (path.lstat().st_dev, path.lstat().st_ino, path.read_bytes())
            for path in owner.leases_root.glob('slot-*.lock')}


def _receipt(path):
    receipt = path.with_suffix('.json')
    info = receipt.lstat()
    return info.st_dev, info.st_ino, receipt.read_bytes()


def test_failed_first_update_retains_v1_namespace_and_original_program(managed):
    d = managed
    owner = ResourceBroker.for_app(d.app.root)
    assert not _slots(owner)
    legacy, identity = _legacy(owner)
    receipt_before = _receipt(legacy)
    d.tx.idle_lease = lambda: _idle_library(d.app, lambda: False)
    d.adapter.failure = 'health'
    with pytest.raises(TrustError):
        d.tx.apply(d.package)
    _assert_original(d)
    assert d.adapter.started == 1
    assert json.loads(d.tx.journal.read_bytes())['phase'] == 'rolled-back'
    assert not _slots(owner), 'Maintenance must not publish a new V2 reservation.'
    assert (legacy.lstat().st_dev, legacy.lstat().st_ino) == identity
    assert legacy.read_bytes() == b'' and _receipt(legacy) == receipt_before
    assert d.tx.recover() == 'rolled-back'
    _assert_original(d)
    assert not _slots(owner)
    assert (legacy.lstat().st_dev, legacy.lstat().st_ino) == identity
    assert owner.snapshot()['leases'] == []
    assert _receipt(legacy) == receipt_before


def test_current_update_and_detached_restore_preserve_retained_slots(managed, tmp_path):
    d = managed
    owner = ResourceBroker.for_app(d.app.root)
    legacy, identity = _legacy(owner)
    receipt_before = _receipt(legacy)
    for number in range(3):
        with owner.reserve(ResourceRequest(), operation_id=f'prior-current-work-{number}') as lease:
            assert lease.record['schema'] == 'carr-resource-lease/2'
    before = _slots(owner)
    assert len(before) == 1 and all(row[2] == b'' for row in before.values())
    d.tx.idle_lease = lambda: _idle_library(d.app, lambda: False)
    result = d.tx.apply(d.package)
    assert result['status'] == 'complete' and result['layout'] == 'standard-setup'
    assert d.anchor.load().sequence == 2
    assert (d.root / 'app/version.txt').read_text() == '3.2.0'
    assert d.tx.recover() == 'complete'
    assert _slots(owner) == before
    assert (legacy.lstat().st_dev, legacy.lstat().st_ino) == identity
    assert legacy.read_bytes() == b'' and owner.snapshot()['leases'] == []
    assert list(owner.leases_root.glob('*.json')) == [legacy.with_suffix('.json')]
    assert _receipt(legacy) == receipt_before
    restored_root = restore_backup(Path(result['backup']), tmp_path / 'detached-restored',
                                   result['backup_sha256'])
    assert not (restored_root / 'runtime/resources').exists()
    restored = LibraryApp(restored_root)
    assert restored.search(d.workspace, 'Ukrainian')[0].quote == 'Ukrainian'
    assert d.app.search(d.workspace, 'Ukrainian')[0].quote == 'Ukrainian'
    with _idle_library(d.app, lambda: False):
        assert owner.snapshot()['leases'] == []
    assert _slots(owner) == before
    assert _receipt(legacy) == receipt_before
