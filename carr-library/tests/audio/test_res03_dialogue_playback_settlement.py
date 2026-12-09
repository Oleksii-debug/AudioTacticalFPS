"""Do not hand a stopped, read-only dialogue review to the playback caller."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from carr_library.audio import publishing


@pytest.mark.parametrize('stop_at', ['before', 'entry', 'range', 'release', None])
def test_dialogue_playback_stop_settlement(tmp_path, monkeypatch, stop_at):
    stopped = stop_at == 'before'
    history = []
    master = tmp_path / 'master.wav'

    @contextmanager
    def lock(root):
        nonlocal stopped
        assert root == tmp_path
        history.append('entry')
        if stop_at == 'entry':
            stopped = True
        try:
            yield
        finally:
            history.append('release')
            if stop_at == 'release':
                stopped = True

    def review(run_key, line_id, check):
        nonlocal stopped
        assert (run_key, line_id) == ('a' * 64, 'line-1')
        check()
        history.append('range')
        if stop_at == 'range':
            stopped = True
        return master, {}, SimpleNamespace(rate=48000), 12000, 36000

    monkeypatch.setattr(publishing, 'project_lock', lock)
    service = SimpleNamespace(root=tmp_path, _reviewed_dialogue_range=review)
    invoke = lambda: publishing.PublicationService.review_line_playback(
        service, 'a' * 64, 'line-1', cancelled=lambda: stopped)
    if stop_at is None:
        assert invoke() == (master, 0.25, 0.75)
    else:
        with pytest.raises(InterruptedError, match='stopped'):
            invoke()
    expected = {'before': [], 'entry': ['entry', 'release']}
    assert history == expected.get(stop_at, ['entry', 'range', 'release'])
    assert not master.exists()


def test_dialogue_playback_does_not_mask_lock_release_failure(tmp_path, monkeypatch):
    stopped = False

    @contextmanager
    def lock(root):
        nonlocal stopped
        yield
        stopped = True
        raise OSError('native lock release failed')

    monkeypatch.setattr(publishing, 'project_lock', lock)
    service = SimpleNamespace(root=tmp_path, _reviewed_dialogue_range=lambda *args: (
        tmp_path / 'master.wav', {}, SimpleNamespace(rate=48000), 0, 48000))
    with pytest.raises(OSError, match='native lock release failed'):
        publishing.PublicationService.review_line_playback(
            service, 'a' * 64, 'line-1', cancelled=lambda: stopped)
