"""Intent and recording authority at the deferred independent-player boundary."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui.playback_controls import PlaybackControlsDialog, PlaybackWorkspace


def workspace(state='paused', matching=True, native=True):
    value = PlaybackWorkspace.__new__(PlaybackWorkspace)
    selected = Path('prepared.wav')
    value.selection = object()
    value.device_id = None
    value.current = lambda: True
    value.ready = Mock(return_value=selected)
    value.player = SimpleNamespace(
        native=object() if native else None,
        path=selected if matching else Path('other.wav'),
        status=Mock(return_value=SimpleNamespace(state=state)),
        pause=Mock(return_value=True), resume=Mock(return_value=True))
    return value


def dialog(value):
    queued = []
    def defer(action, **kwargs):
        queued.append((action, kwargs))
        return SimpleNamespace(close=lambda: None)
    view = PlaybackControlsDialog.__new__(PlaybackControlsDialog)
    view.workspace = value
    view.progress = SimpleNamespace(media_action=defer)
    view.busy = view.closed = view.close_requested = view._destroyed = False
    view.alive = lambda: True
    view._content_request = None
    view.report = Mock()
    return view, queued


@pytest.mark.parametrize('state', ['playing', 'starting', 'completed', 'stopped'])
def test_delayed_resume_cannot_turn_into_pause_or_an_error(state):
    value = workspace()
    view, queued = dialog(value)
    view.pause_resume()
    assert len(queued) == 1
    value.player.status.return_value.state = state
    queued[0][0]()
    value.player.pause.assert_not_called()
    value.player.resume.assert_not_called()


def test_delayed_resume_still_resumes_the_owned_paused_recording():
    value = workspace()
    view, queued = dialog(value)
    view.pause_resume()
    queued[0][0]()
    value.player.resume.assert_called_once_with()
    value.player.pause.assert_not_called()


@pytest.mark.parametrize('state', ['playing', 'starting', 'paused'])
def test_pause_resume_never_operates_on_a_different_recording(state):
    value = workspace(state, matching=False)
    with pytest.raises(ValueError, match='prepared recording'):
        value.pause_resume()
    value.player.pause.assert_not_called()
    value.player.resume.assert_not_called()


@pytest.mark.parametrize('state', ['playing', 'starting'])
def test_immediate_pause_preserves_existing_action(state):
    value = workspace(state)
    view, queued = dialog(value)
    view.pause_resume()
    value.player.pause.assert_called_once_with()
    value.player.resume.assert_not_called()
    assert queued == []


def test_deferred_resume_rejects_a_different_paused_recording():
    value = workspace()
    view, queued = dialog(value)
    view.pause_resume()
    value.player.path = Path('other.wav')
    with pytest.raises(ValueError, match='prepared recording'):
        queued[0][0]()
    value.player.pause.assert_not_called()
    value.player.resume.assert_not_called()


def test_deferred_resume_does_not_run_after_selection_replacement():
    value = workspace()
    view, queued = dialog(value)
    view.pause_resume()
    value.selection = object()
    assert not queued[0][1]['alive']()
    queued[0][0]()
    value.player.pause.assert_not_called()
    value.player.resume.assert_not_called()


@pytest.mark.parametrize('replacement', ['stop', 'play', 'seek', 'resume', 'pause'])
def test_superseded_callback_cannot_resume_same_recording(replacement):
    value = workspace()
    value.play, value.seek, value.stop = Mock(), Mock(), Mock()
    view, queued = dialog(value)
    view.position = SimpleNamespace(GetValue=lambda: '0.25')
    view.pause_resume()
    old_action, old_callbacks = queued[0]
    if replacement == 'pause':
        value.player.status.return_value.state = 'playing'
        view.pause_resume()
        value.player.pause.assert_called_once_with()
        value.player.status.return_value.state = 'paused'
    else:
        getattr(view, 'pause_resume' if replacement == 'resume' else replacement)()
    assert not old_callbacks['alive']()
    old_action()  # A callback already handed to the native event queue.
    value.player.resume.assert_not_called()
    if replacement == 'resume':
        queued[-1][0]()
        value.player.resume.assert_called_once_with()
    elif replacement in ('play', 'seek'):
        queued[-1][0]()
        getattr(value, replacement).assert_called_once_with(.25)
    elif replacement == 'stop':
        value.stop.assert_called_once_with()


@pytest.mark.parametrize('owner', ['workspace', 'player', 'native', 'device'])
def test_deferred_resume_requires_original_owner_even_with_same_selection(owner):
    value = workspace()
    view, queued = dialog(value)
    view.pause_resume()
    original = value.player
    if owner == 'workspace':
        changed = workspace()
        changed.selection = value.selection
        view.workspace = changed
    elif owner == 'player':
        value.player = workspace().player
    elif owner == 'native':
        value.player.native = object()
    else:
        value.device_id = 7
    assert not queued[0][1]['alive']()
    queued[0][0]()
    original.resume.assert_not_called()
    view.workspace.player.resume.assert_not_called()


def test_duplicate_delivery_cannot_resume_twice():
    value = workspace()
    view, queued = dialog(value)
    view.pause_resume()
    action, callbacks = queued[0]
    action()
    assert not callbacks['alive']()
    action()
    value.player.resume.assert_called_once_with()


def test_immediate_resume_without_progress_remains_available():
    value = workspace()
    view, queued = dialog(value)
    view.progress = None
    view.pause_resume()
    value.player.resume.assert_called_once_with()
    assert queued == []
