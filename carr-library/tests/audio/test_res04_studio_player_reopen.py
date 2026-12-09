"""Studio master routing and real POSIX ffplay replay with a dummy audio sink."""
from pathlib import Path
import os
import shutil
from types import SimpleNamespace
import pytest
from carr_library.audio import ffmpeg as audio
from carr_library.audio.clip_audio import mix_tracks
from carr_library.audio.player import WavePlayer
from carr_library.ui.audio_studio import AudioStudioDialog
from tests.audio.test_res04_scene_native import tone


@pytest.mark.skipif(os.name == 'nt', reason='POSIX dummy sink; native WinMM requires separate acceptance')
@pytest.mark.parametrize('format', ['wav', 'flac', 'mp3'])
def test_rendered_master_and_stem_reopen(tmp_path, monkeypatch, format):
    ffmpeg, ffplay = shutil.which('ffmpeg'), shutil.which('ffplay')
    if not ffmpeg or not ffplay:
        pytest.skip('Local FFmpeg/ffplay unavailable')
    monkeypatch.setenv('SDL_AUDIODRIVER', 'dummy')
    monkeypatch.setenv('SDL_VIDEODRIVER', 'dummy')
    rate, frames = 8000, 4003
    dialogue = tone(tmp_path/'dialogue.wav', rate, frames, 400, .22, .22)
    stem = tone(tmp_path/'stem-ambience.wav', rate, frames, 200, .08, .08)
    master = tmp_path/'master.wav'
    mix_tracks(dialogue, [(stem, 0, 'ambience')], master, ffmpeg=Path(ffmpeg))
    selected = master
    if format != 'wav':
        selected = master.with_suffix('.'+format)
        audio.transcode(master, selected, ffmpeg=Path(ffmpeg), format=format)
    player = WavePlayer()
    errors, announcements = [], []
    studio = SimpleNamespace(controller=SimpleNamespace(result={'output':str(selected),
        'chapters':[{'start_frame':0,'title':'Scene one'}],
        'playback_markers':[{'frame':1023,'label':'Reaction'}]}), editing_dirty=False,
        # Match the Studio's explicit default-output selection. An absent
        # selection deliberately cannot authorize a deferred playback request.
        playback_device=SimpleNamespace(GetSelection=lambda: 0), playback_device_ids=[None],
        playback=player, _refresh_playback_choices=lambda: None, refresh_playback=lambda: None,
        _message=lambda message, **kwargs: announcements.append(message), _error=errors.append)
    try:
        AudioStudioDialog._play_after_progress(studio)
        assert not errors and announcements
        assert player.backend == 'ffplay' and player.path == master.resolve()
        assert player.segments == ((0.0,'Scene one'), (1023/rate,'Marker: Reaction'))
        status = player.status()
        assert (status.total_frames,status.sample_rate,status.channels) == (frames,rate,2)
        assert status.position_accuracy == 'external_player'
        assert player.process.wait(timeout=12) == 0
        assert player.status().state == 'completed'
        player.play(stem)
        assert player.path == stem.resolve()
        assert player.process.wait(timeout=12) == 0
        assert player.status().state == 'completed'
    finally:
        player.close()
    assert player.process is None
