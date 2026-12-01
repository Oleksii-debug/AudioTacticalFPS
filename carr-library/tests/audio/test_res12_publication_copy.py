"""The publisher must not expose or delete a substituted private copy."""
import pytest
from carr_library.audio import jobs


@pytest.mark.parametrize('mutation', ['replace-stage', 'replace-parent', 'none'])
@pytest.mark.parametrize('stop', [False, True])
@pytest.mark.parametrize('when', [1, 2])
def test_copy_admission_and_cleanup(tmp_path, mutation, stop, when):
    source = tmp_path / 'source'
    source.write_bytes(b'accepted')
    parent = tmp_path / 'output'
    parent.mkdir()
    target = parent / 'published'
    original = tmp_path / 'original-stage'
    original_parent = tmp_path / 'original-parent'
    stage = None
    ready_checks = 0

    def cancelled():
        nonlocal stage, ready_checks
        if stage is not None:
            return False
        ready = [path for path in parent.glob('.publish-*') if path.stat().st_size == 8]
        if not ready:
            return False
        ready_checks += 1
        if ready_checks != when:
            return False
        stage = ready[0]
        if mutation == 'replace-stage':
            stage.rename(original)
            stage.write_bytes(b'foreign!')
        elif mutation == 'replace-parent':
            parent.rename(original_parent)
            parent.mkdir()
            stage.write_bytes(b'foreign!')
        return stop

    if stop:
        with pytest.raises(jobs.RenderCancelled):
            jobs.publish_new(source, target, cancelled=cancelled)
    elif mutation == 'none':
        jobs.publish_new(source, target, cancelled=cancelled)
    else:
        with pytest.raises(ValueError, match='Publication (stage|parent) changed'):
            jobs.publish_new(source, target, cancelled=cancelled)
    assert stage is not None
    assert source.read_bytes() == b'accepted'
    if mutation == 'none' and not stop:
        assert target.read_bytes() == b'accepted'
    else:
        assert not target.exists()
    if mutation == 'none':
        assert not stage.exists()
    else:
        assert stage.read_bytes() == b'foreign!'
        retained = original if mutation == 'replace-stage' else original_parent / stage.name
        assert retained.read_bytes() == b'accepted'


def test_copy_size_mutated_during_first_flush(tmp_path, monkeypatch):
    import os
    source = tmp_path / 'source'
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
    with pytest.raises(ValueError, match='Publication copy size changed'):
        jobs.publish_new(source, target)
    assert mutated
    assert source.read_bytes() == b'accepted'
    assert not target.exists()
    assert not list(tmp_path.glob('.publish-*'))
