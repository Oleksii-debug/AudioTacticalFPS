"""Release must preserve a foreign leaf even after the last path observation.

Use the actual ResourceBroker and its pinned native FileLock backend, not a
projection. The late replacement tests are deliberately red on the known
pre-fix source. The repeated reservation control prevents unbounded retention.
"""
import os
from pathlib import Path

import pytest

from carr_library.operations import _locks
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceLimits, ResourceRequest, ResourceStateError


@pytest.mark.skipif(os.name == 'nt', reason='POSIX permits rename of a held native lock leaf')
@pytest.mark.parametrize('kind', ['regular', 'hardlink', 'symlink'])
def test_late_per_lease_replacement_preserves_foreign_leaf(tmp_path, monkeypatch, kind):
    broker = ResourceBroker(tmp_path / 'координатор')
    payload = b'FOREIGN CONTENT MUST SURVIVE\n'
    foreign = tmp_path / 'foreign.txt'
    foreign.write_bytes(payload)
    detached = tmp_path / 'detached-native-lock'
    original = _locks.regular
    replaced = False
    expected_identity = None
    manager = broker.reserve(ResourceRequest(), operation_id='render-race-fixture')
    lease = manager.__enter__()
    path = lease._lock.path

    def swap_after_observation(value, **kwargs):
        nonlocal replaced, expected_identity
        info = original(value, **kwargs)
        if Path(value) == path and not replaced:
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

    monkeypatch.setattr(_locks, 'regular', swap_after_observation)
    try:
        manager.__exit__(None, None, None)
    except ResourceStateError:
        # A detected replacement may fail closed; neither outcome may delete
        # or change the substituted object or retain the detached descriptor.
        pass
    assert replaced, 'fault injection never reached the per-lease release boundary'
    assert not lease._lock.held
    assert detached.read_bytes() == b''
    assert foreign.read_bytes() == payload
    assert os.path.lexists(path), 'late replacement was deleted by lease release'
    observed = path.lstat()
    assert (observed.st_dev, observed.st_ino) == expected_identity
    assert path.read_bytes() == payload


def test_repeated_reservations_keep_fresh_ids_and_bounded_lock_inventory(tmp_path):
    broker = ResourceBroker(tmp_path / 'координатор', limits=ResourceLimits(max_leases=2))
    identities = set()
    for index in range(80):
        with broker.reserve(ResourceRequest(), operation_id=f'repeat-{index}') as lease:
            assert lease.id not in identities, 'a reservation generation must have a fresh identity'
            identities.add(lease.id)
            assert broker.snapshot()['leases'][0]['id'] == lease.id
        assert broker.snapshot()['leases'] == []
    # Fresh coordinator: permit the configured two reservation slots and
    # one admission gate, but never one native lock leaf per generation.
    locks = [path for path in broker.root.rglob('*.lock') if path.is_file()]
    assert len(locks) <= 3, f'unbounded native lock leaves after sequential work: {len(locks)}'
