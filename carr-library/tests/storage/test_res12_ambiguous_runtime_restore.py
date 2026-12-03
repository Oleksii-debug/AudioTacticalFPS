"""Offline recovery isolates ambiguous native ownership from durable job state.

The old workers are deliberately absent in this synthetic fixture. This test
does not authorize switching data roots while real old workers are running.
"""
import json
import os
import time
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.operations import ResourceBroker, ResourceLimits, ResourceRequest, ResourceStateError
from carr_library.operations.broker import atomic_json
from carr_library.sync.service import SyncService


@pytest.mark.parametrize('route', ['direct', 'protected'])
@pytest.mark.parametrize('version', ['v1', 'v2'])
def test_ambiguous_runtime_evidence_is_not_transferred_to_separate_restore(tmp_path, route, version):
    app = LibraryApp(tmp_path / 'old-library')
    workspace = app.create_workspace('Synthetic recovery')
    done_input = tmp_path / 'done.txt'
    done_input.write_text('Completed unique checkpoint content.', encoding='utf-8')
    done = app.plan_import_batch(workspace, [done_input])
    assert app.run_import_batch(workspace, done['batch_id'])['counts']['complete'] == 1
    queued_input = tmp_path / 'queued.txt'
    raw = b'Unfinished unique checkpoint content.'
    queued_input.write_bytes(raw)
    queued = app.plan_import_batch(workspace, [queued_input])
    assert queued['counts']['queued'] == 1

    source_broker = ResourceBroker.for_app(app.root)
    limits = ResourceLimits(cpu_slots=2, max_leases=2)
    source_broker.configure(limits)
    operation = 'import:' + done['batch_id']
    if version == 'v1':
        identity = uuid4().hex
        record = {'schema': 'carr-resource-lease/1', 'id': identity,
                  'operation_id': operation, 'owner_pid': os.getpid(),
                  'owner_token': uuid4().hex, 'created': time.time(),
                  'request': ResourceRequest().to_dict(), 'disk_volumes': []}
        receipt = source_broker.leases_root / (identity + '.json')
        atomic_json(receipt, record)
        missing = receipt.with_suffix('.lock')
    else:
        with source_broker.reserve(ResourceRequest(), operation_id=operation) as lease:
            record = dict(lease.record)
            missing = lease._lock.path
        receipt = source_broker.leases_root / (record['id'] + '.json')
        atomic_json(receipt, record)
        missing.rename(tmp_path / 'detached-slot')
    before = receipt.read_bytes()
    assert not missing.exists()
    with pytest.raises(ResourceStateError):
        source_broker.snapshot()
    with pytest.raises(ResourceStateError):
        with source_broker.reserve(ResourceRequest(), operation_id='must-not-admit', timeout=0):
            pytest.fail('The original ambiguous coordinator must stay blocked.')

    target = tmp_path / 'recovered-library'
    if route == 'direct':
        backup = tmp_path / 'backup'
        digest = create_backup(app, backup)
        verify_backup(backup, digest)
        manifest = json.loads((backup / 'manifest.json').read_text(encoding='utf-8'))
        paths = {entry['path'] for entry in manifest['sidecars']}
        assert 'state/operations/resources.json' in paths
        assert not any(path.startswith('runtime/') for path in paths)
        restore_backup(backup, target, digest)
    else:
        sync = SyncService(app)
        password = 'Synthetic local offline recovery 2026'
        portable = tmp_path / 'protected'
        checkpoint = sync.publish(portable, 'Offline recovery', None, password)
        assert sync.inspect(portable, checkpoint['token'], password)['verified']
        assert sync.restore(portable, checkpoint['token'], target, password)['verified']

    assert receipt.read_bytes() == before and not missing.exists()
    assert not (target / 'runtime' / 'resources' / 'leases' / receipt.name).exists()
    recovered = LibraryApp(target)
    target_broker = ResourceBroker.for_app(recovered.root)
    assert target_broker.limits == limits
    assert target_broker.snapshot()['leases'] == []
    with target_broker.reserve(ResourceRequest(), operation_id='recovery-check') as fresh:
        assert fresh.id != record['id']
    assert target_broker.snapshot()['leases'] == []

    # The durable job store, not the ambiguous resource receipt, decides
    # what may be resumed. A completed import remains idempotent.
    assert recovered.run_import_batch(workspace, done['batch_id'])['counts']['complete'] == 1
    assert len(recovered.search(workspace, 'Completed unique')) == 1
    queued_input.unlink()
    rebound = recovered.import_batch(workspace, queued['batch_id'])
    assert rebound['counts']['queued'] == 1
    assert recovered.run_import_batch(workspace, queued['batch_id'])['counts']['complete'] == 1
    assert recovered.run_import_batch(workspace, queued['batch_id'])['counts']['complete'] == 1
    assert len(recovered.search(workspace, 'Unfinished unique')) == 1
    assert receipt.read_bytes() == before and not missing.exists()
    with pytest.raises(ResourceStateError):
        source_broker.snapshot()
