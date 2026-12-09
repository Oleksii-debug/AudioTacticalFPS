"""Regression: precommit failures must not leave a public RTTM."""
import errno

import pytest
import run_local_diarization as runner
from test_run_local_diarization import annotation, fixture, run


def synthetic(*args):
    return annotation([(0, 1, 'A')]), {'synthetic': True}


@pytest.mark.parametrize('fault', ['disk_full', 'cancel', 'corrupt'])
def test_failed_publication_is_not_visible(fixture, monkeypatch, fault):
    monkeypatch.setattr(runner, '_infer', synthetic)
    stopped = False
    def sync(fd):
        nonlocal stopped
        if fault == 'disk_full':
            raise OSError(errno.ENOSPC, 'synthetic disk full')
        if fault == 'cancel':
            stopped = True
        else:
            # Modify the actual written object before the publication boundary.
            # Opening by pathname works on Windows without /proc/fd.
            candidates = list(fixture.output.parent.glob('.res07-publish-*/recording.rttm'))
            path = candidates[0] if candidates else fixture.output
            with path.open('r+b') as stream:
                stream.seek(0)
                stream.write(b'X')
    monkeypatch.setattr(runner.os, 'fsync', sync)
    with pytest.raises((OSError, InterruptedError, ValueError)):
        run(fixture, trust_reviewed_checkpoints=True, cancelled=lambda: stopped)
    assert not fixture.output.exists()
    assert not list(fixture.output.parent.glob('.res07-publish-*'))


def test_destination_appears_before_commit(fixture, monkeypatch):
    monkeypatch.setattr(runner, '_infer', synthetic)
    original = runner.rttm_observation
    def observe(*args, **kwargs):
        value = original(*args, **kwargs)
        fixture.output.write_bytes(b'other writer')
        return value
    monkeypatch.setattr(runner, 'rttm_observation', observe)
    with pytest.raises(FileExistsError):
        run(fixture, trust_reviewed_checkpoints=True)
    assert fixture.output.read_bytes() == b'other writer'
    assert not list(fixture.output.parent.glob('.res07-publish-*'))


def test_late_cancel_is_not_retroactive(fixture, monkeypatch):
    monkeypatch.setattr(runner, '_infer', synthetic)
    stopped = False
    original = runner.publish_file_no_replace
    def publish(*args):
        nonlocal stopped
        original(*args)
        stopped = True
    monkeypatch.setattr(runner, 'publish_file_no_replace', publish)
    result = run(fixture, trust_reviewed_checkpoints=True, cancelled=lambda: stopped)
    assert result['inference'] == 'PIPELINE_RETURNED'
    assert result['observation']['speakers'] == [dict(speaker='A', start_ms=0, end_ms=1000)]
    assert fixture.output.read_bytes().startswith(b'SPEAKER ')
    assert not list(fixture.output.parent.glob('.res07-publish-*'))


@pytest.mark.parametrize('kind', ['missing', 'file', 'directory', 'symlink'])
def test_native_exclusive_file_rename(tmp_path, kind):
    from carr_library.file_publication import publish_file_no_replace
    stage, destination = tmp_path / 'stage', tmp_path / 'destination'
    stage.write_bytes(b'complete')
    if kind == 'file':
        destination.write_bytes(b'other writer')
    elif kind == 'directory':
        destination.mkdir()
    elif kind == 'symlink':
        try:
            destination.symlink_to(tmp_path / 'missing-target')
        except OSError as exc:
            pytest.skip(str(exc))
    if kind == 'missing':
        publish_file_no_replace(stage, destination)
        assert destination.read_bytes() == b'complete' and not stage.exists()
    else:
        with pytest.raises(OSError):
            publish_file_no_replace(stage, destination)
        assert stage.read_bytes() == b'complete'
        if kind == 'file':
            assert destination.read_bytes() == b'other writer'
        elif kind == 'directory':
            assert destination.is_dir()
        else:
            assert destination.is_symlink() and not destination.exists()
