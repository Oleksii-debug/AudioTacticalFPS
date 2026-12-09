"""Deterministic mutation at the last pre-publication cancellation boundary."""
import os
import pytest
from carr_library.audio import jobs


@pytest.mark.parametrize('kind', ['file', 'directory'])
@pytest.mark.parametrize('mutation', ['source', 'source-parent', 'target-parent', 'none', 'stop', 'target-conflict'])
def test_stage_admission(tmp_path, kind, mutation):
    source_parent = tmp_path / 'source'
    target_parent = tmp_path / 'target'
    source_parent.mkdir(); target_parent.mkdir()
    source, target = source_parent / 'stage', target_parent / 'published'

    def create(path, data):
        if kind == 'directory':
            path.mkdir()
            (path / 'payload').write_bytes(data)
        else:
            path.write_bytes(data)

    def content(path):
        return (path / 'payload' if kind == 'directory' else path).read_bytes()

    create(source, b'accepted')
    calls = 0

    def cancelled():
        nonlocal calls
        calls += 1
        if calls != 2:
            return False
        if mutation == 'source':
            source.rename(source_parent / 'original')
            create(source, b'replaced')
        elif mutation == 'source-parent':
            source_parent.rename(tmp_path / 'original-parent')
            source_parent.mkdir()
            create(source, b'replaced')
        elif mutation == 'target-parent':
            target_parent.rename(tmp_path / 'original-target')
            target_parent.mkdir()
        elif mutation == 'target-conflict':
            create(target, b'foreign!')
        return mutation == 'stop'

    if mutation == 'none':
        jobs.publish_noreplace(source, target, cancelled=cancelled)
        assert content(target) == b'accepted'
        assert not source.exists()
    elif mutation == 'stop':
        with pytest.raises(jobs.RenderCancelled):
            jobs.publish_noreplace(source, target, cancelled=cancelled)
        assert content(source) == b'accepted'
        assert not target.exists()
    elif mutation == 'target-conflict':
        with pytest.raises(FileExistsError):
            jobs.publish_noreplace(source, target, cancelled=cancelled)
        assert content(target) == b'foreign!'
        assert content(source) == b'accepted'
    else:
        with pytest.raises(ValueError, match='Publication paths changed'):
            jobs.publish_noreplace(source, target, cancelled=cancelled)
        assert not target.exists()
        original = (source_parent / 'original' if mutation == 'source' else
                    tmp_path / 'original-parent' / 'stage' if mutation == 'source-parent' else source)
        assert content(original) == b'accepted'
        if mutation != 'target-parent':
            assert content(source) == b'replaced'
    assert calls == 2


def test_stage_replaced_when_opened(tmp_path, monkeypatch):
    from pathlib import Path
    source = tmp_path / 'stage'
    original = tmp_path / 'original'
    target = tmp_path / 'published'
    source.write_bytes(b'accepted')
    real_open = Path.open
    swapped = False

    def opening(path, mode='r', *args, **kwargs):
        nonlocal swapped
        if path == source and mode == 'r+b' and not swapped:
            swapped = True
            source.rename(original)
            source.write_bytes(b'replaced')
        return real_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, 'open', opening)
    with pytest.raises(ValueError, match='Publication stage changed while opening'):
        jobs.publish_noreplace(source, target)
    assert swapped
    assert original.read_bytes() == b'accepted'
    assert source.read_bytes() == b'replaced'
    assert not target.exists()


def test_stage_mutated_during_flush(tmp_path, monkeypatch):
    source = tmp_path / 'stage'
    target = tmp_path / 'published'
    source.write_bytes(b'accepted')
    real_fsync = os.fsync
    mutated = False

    def flushing(fd):
        nonlocal mutated
        if not mutated:
            mutated = True
            os.lseek(fd, 0, os.SEEK_END)
            os.write(fd, b'changed')
        return real_fsync(fd)

    monkeypatch.setattr(os, 'fsync', flushing)
    with pytest.raises(ValueError, match='Publication stage changed during flush'):
        jobs.publish_noreplace(source, target)
    assert mutated
    assert source.read_bytes() == b'acceptedchanged'
    assert not target.exists()
