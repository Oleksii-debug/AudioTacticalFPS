"""Resource receipts retain stage ownership when fdopen cannot create a stream."""
import errno
import json
import os
from pathlib import Path

import pytest
from carr_library.operations import _state


@pytest.mark.parametrize('replace', [False, True], ids=['create', 'replace'])
@pytest.mark.parametrize('fault', ['ENOMEM', 'ENOSPC', 'MemoryError', 'KeyboardInterrupt'])
def test_failed_resource_stream_closes_owned_stage(tmp_path, monkeypatch, replace, fault):
    target = tmp_path / 'ресурс.json'
    if replace:
        target.write_bytes(b'{"previous":true}')
    unrelated = tmp_path / 'unrelated.txt'
    unrelated.write_bytes(b'other writer')
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    created = []
    mkstemp, fdopen = _state.tempfile.mkstemp, _state.os.fdopen
    error = (OSError(getattr(errno, fault), 'controlled stream failure')
             if fault in ('ENOMEM', 'ENOSPC') else
             MemoryError('controlled stream failure') if fault == 'MemoryError' else
             KeyboardInterrupt('controlled stream failure'))

    def stage(*args, **kwargs):
        fd, path = mkstemp(*args, **kwargs)
        created.append((fd, Path(path)))
        return fd, path

    def fail(fd, *args, **kwargs):
        if created and fd == created[0][0]:
            raise error
        return fdopen(fd, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(_state.tempfile, 'mkstemp', stage)
        patch.setattr(_state.os, 'fdopen', fail)
        with pytest.raises(type(error)) as exc:
            _state.atomic_json(target, {'next': True}, replace=replace)
        assert exc.value is error
    assert len(created) == 1
    fd, path = created[0]
    try:
        with pytest.raises(OSError) as exc:
            os.fstat(fd)
        assert exc.value.errno == errno.EBADF
        assert not path.exists()
        assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before
    finally:
        # Negative control must not leak test descriptors into the suite.
        try:
            os.close(fd)
        except OSError:
            pass
        path.unlink(missing_ok=True)
    assert _state.atomic_json(target, {'next': True}, replace=replace) == target
    assert json.loads(target.read_bytes()) == {'next': True}
    assert unrelated.read_bytes() == b'other writer'
    assert not list(tmp_path.glob('.pending-*'))


@pytest.mark.parametrize('replace', [False, True], ids=['create', 'replace'])
def test_resource_stage_success_closes_handle(tmp_path, monkeypatch, replace):
    target = tmp_path / 'receipt.json'
    if replace:
        target.write_bytes(b'{"previous":true}')
    created = []
    mkstemp = _state.tempfile.mkstemp

    def stage(*args, **kwargs):
        fd, path = mkstemp(*args, **kwargs)
        created.append((fd, Path(path)))
        return fd, path

    with monkeypatch.context() as patch:
        patch.setattr(_state.tempfile, 'mkstemp', stage)
        _state.atomic_json(target, {'next': True}, replace=replace)
    assert len(created) == 1
    fd, path = created[0]
    with pytest.raises(OSError) as exc:
        os.fstat(fd)
    assert exc.value.errno == errno.EBADF
    assert not path.exists()
    assert json.loads(target.read_bytes()) == {'next': True}
