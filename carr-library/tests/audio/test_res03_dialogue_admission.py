"""Stop selected dialogue actions before opening or using a project lock."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from carr_library.audio import publishing


@pytest.mark.parametrize('route', ['playback', 'new', 'approved'])
@pytest.mark.parametrize('boundary', ['preflight', 'lock-entry'])
def test_cancelled_dialogue_admission_never_reviews(tmp_path, monkeypatch, route, boundary):
    root = tmp_path / 'project'
    root.mkdir()
    private = tmp_path / 'private'
    private.mkdir()
    out = tmp_path / 'line.wav'
    service = publishing.PublicationService.__new__(publishing.PublicationService)
    service.root, service.private_root = root, private
    stopped = boundary == 'preflight'
    calls = []

    @contextmanager
    def lock(_root):
        nonlocal stopped
        calls.append('lock')
        stopped = True
        try:
            yield
        finally:
            calls.append('unlock')

    def capture(*args, **kwargs):
        calls.append('capture')
        return object()

    def review(*args):
        calls.append('review')
        raise AssertionError('Cancelled operation reached source review')

    monkeypatch.setattr(publishing, 'project_lock', lock)
    monkeypatch.setattr(publishing, 'capture_export_destination', capture)
    monkeypatch.setattr(service, '_reviewed_dialogue_range', review)
    with pytest.raises(InterruptedError, match='Dialogue .* stopped'):
        if route == 'playback':
            service.review_line_playback('run', 'line', cancelled=lambda: stopped)
        else:
            service.export_dialogue_line('run', 'line', out,
                approval=object() if route == 'approved' else None,
                cancelled=lambda: stopped)
    assert calls == ([] if boundary == 'preflight' else
        (['capture'] if route == 'new' else []) + ['lock', 'unlock'])
    assert not out.exists()
    assert not list(root.iterdir())


def test_cancel_after_destination_capture_never_locks(tmp_path, monkeypatch):
    service = publishing.PublicationService.__new__(publishing.PublicationService)
    service.root, service.private_root = tmp_path / 'project', tmp_path / 'private'
    stopped = False
    def capture(*args, **kwargs):
        nonlocal stopped
        stopped = True
        return object()
    def lock(*args):
        raise AssertionError('Cancelled destination capture entered project lock')
    monkeypatch.setattr(publishing, 'capture_export_destination', capture)
    monkeypatch.setattr(publishing, 'project_lock', lock)
    with pytest.raises(InterruptedError, match='Dialogue WAV export stopped'):
        service.export_dialogue_line('run', 'line', tmp_path / 'line.wav',
                                     cancelled=lambda: stopped)
    assert not (tmp_path / 'line.wav').exists()


def test_uncancelled_playback_returns_exact_interval(tmp_path, monkeypatch):
    service = publishing.PublicationService.__new__(publishing.PublicationService)
    service.root = tmp_path
    calls = []
    @contextmanager
    def lock(_root):
        calls.append('lock')
        try:
            yield
        finally:
            calls.append('unlock')
    def review(*args):
        calls.append('review')
        return 'master.wav', {}, SimpleNamespace(rate=8000), 800, 2000
    monkeypatch.setattr(publishing, 'project_lock', lock)
    monkeypatch.setattr(service, '_reviewed_dialogue_range', review)
    assert service.review_line_playback('run', 'line') == ('master.wav', .1, .25)
    assert calls == ['lock', 'review', 'unlock']
