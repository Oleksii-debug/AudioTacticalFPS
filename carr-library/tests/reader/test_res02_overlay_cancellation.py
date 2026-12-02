"""Synthetic cancellation boundaries; no actual native device or FFmpeg claim."""
from hashlib import sha256
from threading import Event
from types import SimpleNamespace

import pytest
from carr_library.reader import media_overlay as module
from carr_library.audio.playback_processing import PlaybackControls


@pytest.fixture
def session(tmp_path):
    audio = tmp_path / 'original.wav'
    audio.write_bytes(b'local synthetic bytes')
    document = module.PreparedOverlay('Book', 'epub', '0'*64, {}, (),
        ({'start': 0.0, 'text': 'Український текст'},), audio,
        module.file_identity(module.regular_file(audio)),
        sha256(audio.read_bytes()).hexdigest(), 1.0, 16000, 16000, None)
    player = SimpleNamespace()
    result = module.OverlaySession(document, player)
    yield result
    if result._reader is not None:
        result._release()
    if result._prepared_playback is not None:
        result._discard_prepared()


class Derivative:
    def __init__(self, path, *, stop=None, error=False):
        self.audio = path
        self.audio.write_bytes(b'controlled')
        self.controls = PlaybackControls(speed=2)
        self.stop, self.error = stop, error
        self.released = self.closed = False

    def pin(self, **kwargs):
        return self

    def ready(self):
        if self.stop is not None:
            self.stop.set()
        if self.error:
            raise ValueError('derivative identity changed')
        return self.audio

    def release(self):
        self.released = True

    def close(self):
        assert self.released
        self.audio.unlink()
        self.closed = True


def test_already_cancelled_never_opens_audio(session, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('cancelled verification opened audio')
    monkeypatch.setattr(module, 'verified_reader', forbidden)
    with pytest.raises(module.PublicationCancelled):
        session.verify_audio(cancelled=lambda: True)
    assert session._reader is None


def test_cached_original_verification_honors_cancel_without_releasing_owner(session):
    session.verify_audio()
    owner = session._reader
    with pytest.raises(module.PublicationCancelled):
        session.verify_audio(cancelled=lambda: True)
    assert session._reader is owner


def test_cached_original_verification_checks_after_identity(session, monkeypatch):
    session.verify_audio()
    stop = Event()
    real = module.regular_file
    def stat(path):
        info = real(path)
        stop.set()
        return info
    monkeypatch.setattr(module, 'regular_file', stat)
    with pytest.raises(module.PublicationCancelled):
        session.verify_audio(cancelled=stop.is_set)
    assert session._reader is not None


def test_cancelled_original_controls_never_return_success(session, tmp_path):
    session.verify_audio()
    with pytest.raises(module.PublicationCancelled):
        session.prepare_controls(PlaybackControls(), library_root=tmp_path,
                                 cancelled=lambda: True)
    assert session._reader is not None


def test_cached_derivative_cancel_after_ready_keeps_existing_owner(session, tmp_path):
    session.verify_audio()
    stop = Event()
    derivative = Derivative(tmp_path/'controlled.wav', stop=stop)
    session._prepared_playback = derivative
    with pytest.raises(module.PublicationCancelled):
        session.prepare_controls(derivative.controls, library_root=tmp_path,
                                 cancelled=stop.is_set)
    assert session._prepared_playback is derivative and not derivative.closed
    assert session._reader is not None


@pytest.mark.parametrize('failure', ['cancel', 'identity'])
def test_new_derivative_failure_cleans_unplayed_pcm(session, tmp_path, monkeypatch, failure):
    stop = Event()
    derivative = Derivative(tmp_path/'controlled.wav',
        stop=stop if failure == 'cancel' else None, error=failure == 'identity')
    monkeypatch.setattr(module, 'prepare_playback', lambda *args, **kw: derivative)
    expected = module.PublicationCancelled if failure == 'cancel' else ValueError
    with pytest.raises(expected):
        session.prepare_controls(derivative.controls, library_root=tmp_path,
                                 cancelled=stop.is_set)
    assert session._prepared_playback is None
    assert derivative.released and derivative.closed and not derivative.audio.exists()
    assert session._reader is not None
    assert session.document.audio.read_bytes() == b'local synthetic bytes'


def test_ordinary_original_and_controlled_paths_still_work(session, tmp_path, monkeypatch):
    session.prepare_controls(PlaybackControls(), library_root=tmp_path)
    owner = session._reader
    derivative = Derivative(tmp_path/'controlled.wav')
    monkeypatch.setattr(module, 'prepare_playback', lambda *args, **kw: derivative)
    session.prepare_controls(derivative.controls, library_root=tmp_path)
    assert session._prepared_playback is derivative and session._reader is owner
    session.prepare_controls(derivative.controls, library_root=tmp_path)
    assert session._prepared_playback is derivative
    session.prepare_controls(PlaybackControls(), library_root=tmp_path)
    assert derivative.closed and session._prepared_playback is None
