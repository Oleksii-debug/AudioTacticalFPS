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
