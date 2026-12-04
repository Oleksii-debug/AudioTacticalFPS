"""Studio quiet-output actions must not resume a different recording or owner."""
from dataclasses import replace
from pathlib import Path
from threading import RLock
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.audio.playback import PlaybackStatus
from carr_library.ui.audio_studio import AudioStudioDialog


class Pending:
    def __init__(self, action, alive, failed):
        self.action, self.alive, self.failed = action, alive, failed
        self.closed = False

    def close(self):
        self.closed = True

    def fire(self):
        if not self.closed and self.alive():
            try:
                self.action()
            except Exception as exc:
                self.failed(exc)


@pytest.fixture
def view():
    owner = AudioStudioDialog.__new__(AudioStudioDialog)
    owner.closed = owner.busy = False
    owner.controller = SimpleNamespace(result=None)
    owner._content_request = None
    owner._message, owner._error = Mock(), Mock()
    owner.seek_seconds = SimpleNamespace(GetValue=lambda: '0.5', ChangeValue=Mock())
    path = Path('Україна.wav')
    owner.playback = SimpleNamespace(
        native=SimpleNamespace(_lock=RLock(), _thread=object(), _stop_generation=0),
        path=path, _queue=(path,), playlist_index=0, segments=(), _device_id=1,
        process=None, resume=Mock(return_value=True),
        pause=Mock(return_value=True), seek=Mock(),
        status=Mock(return_value=PlaybackStatus(state='paused', path=str(path),
            total_frames=8000, sample_rate=8000, channels=1, device_id=1)),
    )
    owner.operation_progress = SimpleNamespace(media_action=Pending)
    return owner


def pending(view):
    view.pause_resume()
    request = view._content_request
    assert isinstance(request, Pending)
    view.playback.resume.assert_not_called()
    return request


def test_unchanged_paused_recording_resumes_once(view):
    request = pending(view)
    request.fire()
    view.playback.resume.assert_called_once_with()
    view._message.assert_called_once_with('Playback resume requested.')
    view._error.assert_not_called()


@pytest.mark.parametrize('state', ['playing', 'starting', 'completed', 'stopped', 'error'])
def test_deferred_resume_never_toggles_a_changed_state(view, state):
    request = pending(view)
    view.playback.status.return_value = replace(view.playback.status.return_value, state=state)
    request.fire()
    view.playback.resume.assert_not_called()
    view.playback.pause.assert_not_called()
    view._message.assert_not_called()


@pytest.mark.parametrize('change', ['native-path', 'selected-path', 'device', 'backend', 'player'])
def test_deferred_resume_cannot_target_another_recording_or_owner(view, change):
    request = pending(view)
    original = view.playback
    if change == 'native-path':
        original.status.return_value = replace(original.status.return_value, path='other.wav')
    elif change == 'selected-path':
        original.path = Path('other.wav')
    elif change == 'device':
        original.status.return_value = replace(original.status.return_value, device_id=2)
    elif change == 'backend':
        original.native = object()
    else:
        view.playback = SimpleNamespace(**vars(original))
        view.playback.resume = Mock(return_value=True)
    request.fire()
    original.resume.assert_not_called()
    view.playback.resume.assert_not_called()
    view._message.assert_not_called()


def test_controller_replacement_with_same_result_revokes_pending_action(view):
    request = pending(view)
    view.controller = SimpleNamespace(result=None)
    assert not request.alive()
    request.fire()
    view.playback.resume.assert_not_called()


def test_new_result_revokes_pending_action(view):
    request = pending(view)
    view.controller.result = {}
    assert not request.alive()
    request.fire()
    view.playback.resume.assert_not_called()


def test_closed_studio_revokes_pending_action(view):
    request = pending(view)
    view.closed = True
    assert not request.alive()
    request.fire()
    view.playback.resume.assert_not_called()


def test_new_pause_cancels_the_earlier_resume(view):
    request = pending(view)
    view.playback.status.return_value = replace(view.playback.status.return_value, state='playing')
    view.pause_resume()
    view.playback.pause.assert_called_once_with()
    assert request.closed and view._content_request is None
    view.playback.status.return_value = replace(view.playback.status.return_value, state='paused')
    request.fire()
    view.playback.resume.assert_not_called()


@pytest.mark.parametrize('relative', [False, True])
def test_explicit_seek_cancels_pending_resume_even_for_same_path(view, relative):
    request = pending(view)
    if relative:
        view.seek_relative(.5)
    else:
        view.seek_playback()
    view.playback.seek.assert_called_once_with(.5)
    assert request.closed and view._content_request is None
    request.fire()
    view.playback.resume.assert_not_called()


def test_resume_declined_by_player_does_not_report_success(view):
    request = pending(view)
    view.playback.resume.return_value = False
    request.fire()
    view.playback.resume.assert_called_once_with()
    view._message.assert_not_called()


def test_pause_declined_by_player_does_not_report_success(view):
    view.playback.status.return_value = replace(view.playback.status.return_value, state='playing')
    view.playback.pause.return_value = False
    view.pause_resume()
    view.playback.pause.assert_called_once_with()
    view._message.assert_not_called()


def test_buffered_position_update_does_not_invalidate_same_paused_recording(view):
    request = pending(view)
    view.playback.status.return_value = replace(view.playback.status.return_value, position_frames=80)
    request.fire()
    view.playback.resume.assert_called_once_with()


def test_delayed_callback_after_close_cannot_reach_player(view):
    request = pending(view)
    view.closed = True
    request.action()  # Defense at the action boundary even if delivery was already scheduled.
    view.playback.resume.assert_not_called()


@pytest.mark.parametrize('change', ['queue', 'index', 'segments', 'output', 'process',
                                     'thread', 'stop-generation', 'project'])
def test_deferred_resume_requires_exact_session_identity(view, change):
    request = pending(view)
    player = view.playback
    if change == 'queue':
        player._queue = tuple(list(player._queue))
    elif change == 'index':
        player.playlist_index = 1
    elif change == 'segments':
        player.segments = ((80, 'New chapter'),)
    elif change == 'output':
        player._device_id = 2
    elif change == 'process':
        player.process = object()
    elif change == 'thread':
        player.native._thread = object()
    elif change == 'stop-generation':
        player.native._stop_generation += 1
    else:
        view.controller.project_id = 'replacement'
    request.fire()
    player.resume.assert_not_called()
    player.pause.assert_not_called()
    view._message.assert_not_called()
    assert 'Playback changed' in str(view._error.call_args.args[0])


def test_duplicate_deferred_delivery_resumes_only_once(view):
    request = pending(view)
    request.fire()
    request.fire()
    request.action()
    view.playback.resume.assert_called_once_with()
    view._error.assert_not_called()
