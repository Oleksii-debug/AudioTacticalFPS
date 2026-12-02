"""Do not hide an operation failure behind an owned-stage unlink failure."""
import errno
from pathlib import Path

import pytest
from carr_library.audio import jobs
from carr_library.operations import _state


@pytest.mark.parametrize('writer', ['json', 'copy', 'resource-new', 'resource-replace'])
@pytest.mark.parametrize('kind', ['disk-full', 'cancelled', 'interrupt'])
def test_stage_unlink_failure_preserves_operation_error(tmp_path, monkeypatch, writer, kind):
    source = tmp_path / 'оригінал.bin'
    source.write_bytes(b'original payload')
    destination = tmp_path / 'result.json'
    if writer in ('json', 'resource-replace'):
        destination.write_bytes(b'{"previous":true}')
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    if writer == 'json':
        call = lambda: jobs.atomic_json(destination, {'next': True})
    elif writer == 'copy':
        call = lambda: jobs.publish_new(source, destination)
    else:
        call = lambda: _state.atomic_json(destination, {'next': True}, replace=writer == 'resource-replace')
    primary = (OSError(errno.ENOSPC, 'controlled write failure') if kind == 'disk-full' else
               jobs.RenderCancelled('controlled cancellation') if kind == 'cancelled' else
               KeyboardInterrupt('controlled interrupt'))
    secondary = PermissionError(errno.EACCES, 'controlled stage unlink failure')
    stages = []
    real_unlink = Path.unlink

    def fail_sync(fd):
        raise primary

    def fail_unlink(path, *args, **kwargs):
        if path.name.startswith(('.checkpoint-', '.publish-', '.pending-')):
            stages.append(path)
            raise secondary
        return real_unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(jobs.os, 'fsync', fail_sync)
        patch.setattr(Path, 'unlink', fail_unlink)
        with pytest.raises(type(primary)) as raised:
            call()
    assert raised.value is primary
    assert any('Staging cleanup also failed' in note for note in primary.__notes__)
    assert len(stages) == 1 and stages[0].is_file()
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir() if p != stages[0]} == before
    stages[0].unlink()
    call()
    assert destination.is_file() and source.read_bytes() == before[source.name]
    assert not list(tmp_path.glob('.checkpoint-*'))
    assert not list(tmp_path.glob('.publish-*'))
    assert not list(tmp_path.glob('.pending-*'))
