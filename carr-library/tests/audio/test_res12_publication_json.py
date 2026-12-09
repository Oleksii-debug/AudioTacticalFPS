"""A flushed JSON stage must retain its admitted bytes and ownership."""
import errno
import os
from pathlib import Path
import pytest
from carr_library.audio import jobs


@pytest.mark.parametrize('existing', [False, True])
@pytest.mark.parametrize('mutation', ['same-size', 'append', 'disk-full', 'none'])
def test_json_flush_integrity(tmp_path, monkeypatch, existing, mutation):
    target = tmp_path / 'state.json'
    if existing:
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
        jobs.atomic_json(target, {'new': 2})
        assert jobs.read_json(target) == {'new': 2}
    elif mutation == 'disk-full':
        with pytest.raises(OSError) as exc:
            jobs.atomic_json(target, {'new': 2})
        assert exc.value.errno == errno.ENOSPC
    else:
        with pytest.raises(ValueError, match='JSON publication (stage|bytes) changed'):
            jobs.atomic_json(target, {'new': 2})
    if mutation != 'none':
        if existing:
            assert target.read_bytes() == b'{"old":1}'
        else:
            assert not target.exists()
    assert acted
    assert not list(tmp_path.glob('.checkpoint-*'))


@pytest.mark.parametrize('existing', [False, True])
@pytest.mark.parametrize('mutation', ['stage', 'parent'])
@pytest.mark.parametrize('fail', [False, True])
def test_json_substitution_before_replace(tmp_path, monkeypatch, existing, mutation, fail):
    parent = tmp_path / 'state'
    parent.mkdir()
    target = parent / 'state.json'
    if existing:
        target.write_bytes(b'{"old":1}')
    original = tmp_path / 'original-stage'
    original_parent = tmp_path / 'original-parent'
    real_replace = jobs.replace_json_file
    stage = None

    def replacing(source, destination, *args, **kwargs):
        nonlocal stage
        stage = Path(source)
        if mutation == 'stage':
            stage.rename(original)
        else:
            parent.rename(original_parent)
            parent.mkdir()
        stage.write_bytes(b'foreign!')
        if fail:
            raise OSError(errno.ENOSPC, 'synthetic disk full')
        return real_replace(source, destination, *args, **kwargs)

    monkeypatch.setattr(jobs, 'replace_json_file', replacing)
    if fail:
        with pytest.raises(OSError) as exc:
            jobs.atomic_json(target, {'new': 2})
        assert exc.value.errno == errno.ENOSPC
    else:
        with pytest.raises(ValueError, match='JSON publication (stage|parent) changed'):
            jobs.atomic_json(target, {'new': 2})
    assert stage is not None
    assert stage.read_bytes() == b'foreign!'
    accepted = original if mutation == 'stage' else original_parent / stage.name
    assert accepted.read_bytes() == jobs._json_bytes({'new': 2})
    old_target = target if mutation == 'stage' else original_parent / target.name
    if existing:
        assert old_target.read_bytes() == b'{"old":1}'
    else:
        assert not old_target.exists()
    if mutation == 'parent':
        assert not target.exists()
