"""Resource receipts share the exact writer and optimistic target contracts."""
import errno
import os
from pathlib import Path
import pytest
from carr_library.audio import jobs
from carr_library.operations import _state


@pytest.mark.parametrize('existing', [False, True])
@pytest.mark.parametrize('route', ['audio', 'resource'])
@pytest.mark.parametrize('boundary', ['flush', 'publisher'])
def test_concurrent_target_replacement(tmp_path, monkeypatch, existing, route, boundary):
    target = tmp_path / 'record.json'
    original = tmp_path / 'original'
    if existing:
        target.write_bytes(b'{"old":1}')
    acted = False

    def compete():
        nonlocal acted
        if acted:
            return
        acted = True
        if existing:
            target.rename(original)
        target.write_bytes(b'{"foreign":2}')

    if boundary == 'flush':
        real_fsync = os.fsync

        def flushing(fd):
            compete()
            return real_fsync(fd)

        monkeypatch.setattr(os, 'fsync', flushing)
    else:
        real_replace = jobs.replace_json_file

        def replacing(source, destination, *args, **kwargs):
            compete()
            return real_replace(source, destination, *args, **kwargs)

        monkeypatch.setattr(jobs, 'replace_json_file', replacing)
    with pytest.raises(ValueError, match='publication target changed'):
        if route == 'audio':
            jobs.atomic_json(target, {'new': 3})
        else:
            _state.atomic_json(target, {'new': 3}, replace=True)
    assert acted
    assert target.read_bytes() == b'{"foreign":2}'
    if existing:
        assert original.read_bytes() == b'{"old":1}'
    assert not list(tmp_path.glob('.checkpoint-*'))
    assert not list(tmp_path.glob('.pending-*'))


@pytest.mark.parametrize('replace', [False, True])
@pytest.mark.parametrize('mutation', ['same-size', 'append', 'disk-full', 'none'])
def test_broker_flush_integrity(tmp_path, monkeypatch, replace, mutation):
    target = tmp_path / 'record.json'
    if replace:
        target.write_bytes(b'{"old":1}')
    real_fsync = os.fsync
    acted = False

    def flushing(fd):
        nonlocal acted
        if not acted:
            acted = True
            if mutation == 'same-size':
                os.lseek(fd, 0, os.SEEK_SET)
                os.write(fd, b'x')
            elif mutation == 'append':
                os.lseek(fd, 0, os.SEEK_END)
                os.write(fd, b'x')
            elif mutation == 'disk-full':
                raise OSError(errno.ENOSPC, 'synthetic disk full')
        return real_fsync(fd)

    monkeypatch.setattr(os, 'fsync', flushing)
    if mutation == 'none':
        _state.atomic_json(target, {'new': 2}, replace=replace)
        assert _state.read_json(target) == {'new': 2}
    elif mutation == 'disk-full':
        with pytest.raises(OSError) as exc:
            _state.atomic_json(target, {'new': 2}, replace=replace)
        assert exc.value.errno == errno.ENOSPC
    else:
        with pytest.raises(ValueError, match='JSON publication (stage|bytes) changed'):
            _state.atomic_json(target, {'new': 2}, replace=replace)
    if mutation != 'none':
        if replace:
            assert target.read_bytes() == b'{"old":1}'
        else:
            assert not target.exists()
    assert acted
    assert not list(tmp_path.glob('.pending-*'))


@pytest.mark.parametrize('replace', [False, True])
@pytest.mark.parametrize('fail', [False, True])
def test_broker_foreign_stage_preserved(tmp_path, monkeypatch, replace, fail):
    target = tmp_path / 'record.json'
    if replace:
        target.write_bytes(b'{"old":1}')
    original = tmp_path / 'original'
    name = 'replace_json_file' if replace else 'publish_noreplace'
    publish = getattr(jobs, name)
    stage = None

    def replacing(source, destination, *args, **kwargs):
        nonlocal stage
        stage = Path(source)
        stage.rename(original)
        stage.write_bytes(b'foreign!')
        if fail:
            raise OSError(errno.ENOSPC, 'synthetic disk full')
        return publish(source, destination, *args, **kwargs)

    monkeypatch.setattr(jobs, name, replacing)
    if fail:
        with pytest.raises(OSError) as exc:
            _state.atomic_json(target, {'new': 2}, replace=replace)
        assert exc.value.errno == errno.ENOSPC
    else:
        with pytest.raises(ValueError, match='publication stage changed|Publication stage changed'):
            _state.atomic_json(target, {'new': 2}, replace=replace)
    assert stage is not None
    assert stage.read_bytes() == b'foreign!'
    assert original.read_bytes() == jobs._json_bytes({'new': 2})
    if replace:
        assert target.read_bytes() == b'{"old":1}'
    else:
        assert not target.exists()
