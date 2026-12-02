"""A failure wrapping a newly created stage must release its owned handle."""
import errno
import json
import os
from pathlib import Path

import pytest
from carr_library.audio import jobs


def prepare(tmp_path, writer):
    source = tmp_path / 'оригінал.bin'
    source.write_bytes(b'original payload')
    destination = tmp_path / ('state.json' if writer == 'json' else 'output.bin')
    if writer == 'json':
        destination.write_bytes(b'{"previous":true}')
        call = lambda: jobs.atomic_json(destination, {'next': True})
    else:
        call = lambda: jobs.publish_new(source, destination)
    return source, destination, call


@pytest.mark.parametrize('writer', ['json', 'copy'])
@pytest.mark.parametrize('fault', ['ENOMEM', 'ENOSPC', 'MemoryError', 'KeyboardInterrupt'])
def test_failed_fdopen_releases_owned_stage(tmp_path, monkeypatch, writer, fault):
    source, destination, call = prepare(tmp_path, writer)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    created = []
    real_mkstemp, real_fdopen = jobs.tempfile.mkstemp, jobs.os.fdopen
    error = (OSError(getattr(errno, fault), 'controlled fdopen failure')
             if fault in ('ENOMEM', 'ENOSPC') else
             MemoryError('controlled fdopen failure') if fault == 'MemoryError' else
             KeyboardInterrupt('controlled fdopen failure'))
    def stage(*args, **kwargs):
        fd, path = real_mkstemp(*args, **kwargs)
        created.append((fd, Path(path)))
        return fd, path
    def fail(fd, *args, **kwargs):
        if created and fd == created[0][0]:
            raise error
        return real_fdopen(fd, *args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(jobs.tempfile, 'mkstemp', stage)
        patch.setattr(jobs.os, 'fdopen', fail)
        with pytest.raises(type(error)) as exc:
            call()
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
        # Clean leaked baseline descriptors so the negative control stays safe.
        try:
            os.close(fd)
        except OSError:
            pass
        path.unlink(missing_ok=True)
    call()
    assert source.read_bytes() == b'original payload'
    if writer == 'json':
        assert json.loads(destination.read_bytes()) == {'next': True}
    else:
        assert destination.read_bytes() == source.read_bytes()
    assert not list(tmp_path.glob('.checkpoint-*'))
    assert not list(tmp_path.glob('.publish-*'))


@pytest.mark.parametrize('writer', ['json', 'copy'])
def test_success_still_closes_stage_and_publishes(tmp_path, writer):
    source, destination, call = prepare(tmp_path, writer)
    call()
    assert source.read_bytes() == b'original payload'
    if writer == 'json':
        assert json.loads(destination.read_bytes()) == {'next': True}
    else:
        assert destination.read_bytes() == source.read_bytes()
    assert not list(tmp_path.glob('.checkpoint-*'))
    assert not list(tmp_path.glob('.publish-*'))
