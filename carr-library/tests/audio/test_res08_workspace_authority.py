"""A borrowed playback control must not pause/resume another selection."""
from pathlib import Path
from types import SimpleNamespace

import pytest
from carr_library.ui.playback_controls import PlaybackWorkspace


@pytest.mark.parametrize('state', ['playing', 'starting', 'paused', 'stopped', 'completed', 'error', 'closed'])
@pytest.mark.parametrize('current', ['prepared', 'other', 'missing'])
@pytest.mark.parametrize('native', [True, False])
@pytest.mark.parametrize('guarded', [True, False])
def test_pause_resume_authority(state, current, native, guarded):
    audio = Path('готове.wav').absolute()
    current_path = {'prepared': audio, 'other': Path('інше.wav').absolute(), 'missing': None}[current]
    calls = []

    def ready():
        calls.append('ready')
        if not guarded:
            raise InterruptedError('The selected library changed.')
        return audio

    def status():
        calls.append('status')
        return SimpleNamespace(state=state)

    def action(name):
        calls.append(name)
        return name

    player = SimpleNamespace(path=current_path, native=object() if native else None, status=status,
        pause=lambda: action('pause'), resume=lambda: action('resume'))
    workspace = SimpleNamespace(player=player, selection=SimpleNamespace(prepared=SimpleNamespace(audio=audio)), ready=ready)
    if not guarded:
        with pytest.raises(InterruptedError):
            PlaybackWorkspace.pause_resume(workspace)
        assert calls == ['ready']
    elif not native:
        with pytest.raises(ValueError, match='native Windows player'):
            PlaybackWorkspace.pause_resume(workspace)
        assert calls == ['ready']
    elif current != 'prepared':
        with pytest.raises(ValueError, match='Start the prepared recording'):
            PlaybackWorkspace.pause_resume(workspace)
        assert calls == ['ready']
    elif state in ('playing', 'starting', 'paused'):
        name = 'resume' if state == 'paused' else 'pause'
        assert PlaybackWorkspace.pause_resume(workspace) == name
        assert calls == ['ready', 'status', name]
    else:
        with pytest.raises(ValueError, match='Start prepared playback'):
            PlaybackWorkspace.pause_resume(workspace)
        assert calls == ['ready', 'status']
