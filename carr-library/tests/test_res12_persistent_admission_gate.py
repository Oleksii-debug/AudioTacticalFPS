"""The fixed admission gate must never unlink a late foreign replacement."""
import os
from pathlib import Path
import time

import pytest

from carr_library.operations import _locks
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceStateError


def test_gate_reuses_one_empty_leaf(tmp_path):
    broker = ResourceBroker(tmp_path / 'координатор')
    path = broker.root / '.admission.lock'
    identity = None
    for _ in range(10):
        with broker._gate(time.monotonic() + 5, lambda: False):
            observed = path.stat()
            current = (observed.st_dev, observed.st_ino)
            identity = current if identity is None else identity
            assert current == identity
            contender = _locks.NativeLock(path)
            assert not contender.acquire()
        observed = path.stat()
        assert (observed.st_dev, observed.st_ino) == identity
        assert path.read_bytes() == b''
    assert broker.snapshot()['leases'] == []


@pytest.mark.skipif(os.name == 'nt', reason='POSIX can rename a held native lock leaf')
def test_late_gate_substitution_preserves_foreign_file(tmp_path, monkeypatch):
    broker = ResourceBroker(tmp_path / 'координатор')
    path = broker.root / '.admission.lock'
    detached = path.with_name('detached-lock')
    payload = b'FOREIGN CONTENT MUST SURVIVE\n'
    original = _locks.regular
    replaced = False

    def swap_after_observation(value, **kwargs):
        nonlocal replaced
        info = original(value, **kwargs)
        if Path(value) == path and not replaced:
            replaced = True
            path.rename(detached)
            path.write_bytes(payload)
        return info

    with broker._gate(time.monotonic() + 5, lambda: False):
        monkeypatch.setattr(_locks, 'regular', swap_after_observation)
    assert replaced
    assert path.read_bytes() == payload
    assert detached.read_bytes() == b''
    monkeypatch.setattr(_locks, 'regular', original)
    with pytest.raises(ResourceStateError):
        with broker._gate(time.monotonic() + 5, lambda: False):
            pytest.fail('foreign payload must not be admitted')
    assert path.read_bytes() == payload


@pytest.mark.skipif(os.name == 'nt', reason='POSIX can rename a held native lock leaf')
def test_early_gate_substitution_fails_closed(tmp_path):
    broker = ResourceBroker(tmp_path / 'координатор')
    path = broker.root / '.admission.lock'
    detached = path.with_name('detached-lock')
    payload = b'FOREIGN CONTENT MUST SURVIVE\n'
    with pytest.raises(ResourceStateError):
        with broker._gate(time.monotonic() + 5, lambda: False):
            path.rename(detached)
            path.write_bytes(payload)
    assert path.read_bytes() == payload
    assert detached.read_bytes() == b''
