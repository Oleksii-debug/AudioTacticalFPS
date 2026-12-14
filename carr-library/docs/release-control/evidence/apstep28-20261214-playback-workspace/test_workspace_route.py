"""Real PlaybackWorkspace, WavePlayer, immutable WAV and actual local FFmpeg."""
from hashlib import sha256
from pathlib import Path
import shutil
import pytest
from carr_library.audio import player as player_module
from carr_library.audio.capture_types import AudioBudget
from carr_library.audio.playback_processing import PlaybackControls
from carr_library.ui.playback_controls import PlaybackWorkspace
from test_playback_configuration import player, wav


def digest(paths):
    return {path:sha256(path.read_bytes()).hexdigest() for path in paths}


def open_workspace(value, source, root, current):
    return PlaybackWorkspace(value, source, library_root=root, current=current,
                             ffmpeg=shutil.which('ffmpeg'), device_id=3)


def test_cancelled_workspace_capture_reopen(tmp_path, monkeypatch):
    value, clock, paths = player(tmp_path)
    source=wav(tmp_path/'обраний запис.wav')
    originals=digest((*paths, source))
    ws=open_workspace(value, source, tmp_path, lambda:True)
    stopped=[False]; reads=[]
    native_stop=value.native.stop
    snap=player_module._snapshot_item
    def stop():
        native_stop(); stopped[0]=True
    def read(path,*,cancelled):
        reads.append(path); return snap(path,cancelled=cancelled)
    monkeypatch.setattr(value.native,'stop',stop)
    monkeypatch.setattr(player_module,'_snapshot_item',read)
    with pytest.raises(InterruptedError,match='cancelled'):
        ws.begin(AudioBudget(timeout=30), cancelled=lambda:stopped[0])
    assert reads==[], 'Cancelled capture must not enter any new reader.'
    assert ws.snapshot is None and ws.selection is None
    assert value.playlist==paths and value.path==paths[1]
    assert ws.close()==[] and ws.closed
    assert digest((*paths,source))==originals
    monkeypatch.setattr(value.native,'stop',native_stop)
    reopened=open_workspace(value, source, tmp_path, lambda:True)
    reopened.begin(AudioBudget(timeout=30))
    prepared=reopened.prepare(PlaybackControls(volume=.5))
    derivative=prepared.audio
    assert derivative.is_file() and reopened.ready()==derivative
    reopened.play(.25)
    assert value.path==derivative
    plays=len(value.native.plays)
    assert reopened.close()==[] and reopened.closed
    assert not derivative.exists() and value.playlist==paths and value.path==paths[1]
    assert value.status().state=='stopped' and len(value.native.plays)==plays
    assert digest((*paths,source))==originals


@pytest.mark.parametrize('revoked',[False,True],ids=['ordinary-close','revoked-during-restore-stop'])
def test_workspace_close_settlement_then_reopen(tmp_path, monkeypatch, revoked):
    value, clock, paths=player(tmp_path)
    source=wav(tmp_path/'обраний запис.wav')
    originals=digest((*paths,source))
    alive=[True]
    ws=open_workspace(value,source,tmp_path,lambda:alive[0])
    ws.begin(AudioBudget(timeout=30))
    prepared=ws.prepare(PlaybackControls(volume=.5))
    derivative=prepared.audio
    ws.play(.25)
    plays=len(value.native.plays)
    native_stop=value.native.stop
    stops_before=value.native.stops
    def stop():
        native_stop()
        if revoked and value.native.stops==stops_before+2:
            alive[0]=False
    monkeypatch.setattr(value.native,'stop',stop)
    warnings=ws.close()
    assert ws.closed and ws.selection is None and ws.snapshot is None
    assert not derivative.exists()
    assert len(value.native.plays)==plays and value.status().state=='stopped'
    assert digest((*paths,source))==originals
    if revoked:
        assert warnings and 'could not be revalidated' in warnings[0]
        assert value.playlist==() and value.path is None
        assert value.sleep_remaining_seconds is None
        # Explicitly review the still-present originals again; no silent resume.
        value.set_playlist(list(paths))
        value.play_index(1,device_id=2)
        value.set_segments([(0,'Start'),(.5,'Second half')])
        value.set_ab_loop(.2,.8)
    else:
        assert warnings==[] and value.playlist==paths and value.path==paths[1]
        assert value.sleep_remaining_seconds==60
    monkeypatch.setattr(value.native,'stop',native_stop)
    reopened=open_workspace(value,source,tmp_path,lambda:True)
    reopened.begin(AudioBudget(timeout=30))
    next_pcm=reopened.prepare(PlaybackControls(volume=.75)).audio
    assert next_pcm.exists()
    assert reopened.close()==[]
    assert not next_pcm.exists() and value.playlist==paths and value.path==paths[1]
    assert value.ab_loop==(.2,.8) and value.segments==((0.,'Start'),(.5,'Second half'))
    assert value.status().state=='stopped'
    assert digest((*paths,source))==originals
