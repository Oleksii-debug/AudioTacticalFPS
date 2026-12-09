"""Real Studio mix/export and shared PCMPlayer with a synthetic output peer.

No physical output, native WinMM driver or listening claim. The separate
POSIX ffplay test remains an actual external process test.
"""
from pathlib import Path
import hashlib
import shutil
from types import SimpleNamespace

import pytest

from carr_library.audio import ffmpeg as audio
from carr_library.audio.clip_audio import mix_tracks
from carr_library.audio.playback import PCMPlayer
from carr_library.audio.models import SAMPLE_RATES
from carr_library.audio.player import WavePlayer
from carr_library.ui.audio_studio import AudioStudioDialog
from tests.audio.test_playback import SyntheticDevice, wait
from tests.audio.test_res04_scene_native import tone


@pytest.mark.parametrize('format', ['wav', 'flac', 'mp3'])
def test_studio_master_and_stem_use_shared_pcm_player(tmp_path, format):
    binary = shutil.which('ffmpeg')
    assert binary, 'FFmpeg is required for this source qualification'
    rate, frames = 8000, 4003
    dialogue = tone(tmp_path/'dialogue.wav', rate, frames, 400, .22, .22)
    stem = tone(tmp_path/'stem-ambience.wav', rate, frames, 200, .08, .08)
    master = tmp_path/'master.wav'
    mix_tracks(dialogue, [(stem, 0, 'ambience')], master, ffmpeg=Path(binary))
    selected = master
    if format != 'wav':
        selected = master.with_suffix('.'+format)
        audio.transcode(master, selected, ffmpeg=Path(binary), format=format)
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (master, stem, selected)}
    devices, requests, submitted = [], [], []

    def factory(info, device_id):
        device = SyntheticDevice(info, device_id)
        devices.append(device)
        requests.append(device_id)
        chunks = []
        submitted.append(chunks)
        submit = device.submit

        def record(data):
            chunks.append(bytes(data))
            return submit(data)

        device.submit = record
        return device

    def complete(path, index):
        status = wait(player.native, lambda s: s.state == 'playing')
        assert (status.total_frames, status.sample_rate, status.channels) == (frames, rate, 2)
        devices[index].advance()
        status = wait(player.native, lambda s: s.state == 'completed')
        assert status.position_frames == status.total_frames == frames
        info = audio.wav_info(path)
        with path.open('rb') as stream:
            stream.seek(info.data_offset)
            expected = stream.read(info.data_size)
        assert b''.join(submitted[index]) == expected

    player = WavePlayer()
    if player.native is not None:
        player.native.close()
    player.native = PCMPlayer(buffer_ms=250, buffer_count=8, _backend_factory=factory)
    errors, announcements = [], []
    studio = SimpleNamespace(controller=SimpleNamespace(result={'output':str(selected),
        'chapters':[{'start_frame':0,'title':'Scene one'}],
        'playback_markers':[{'frame':1023,'label':'Reaction'}]}), editing_dirty=False,
        playback_device=SimpleNamespace(GetSelection=lambda: 0), playback_device_ids=[7],
        playback=player, _refresh_playback_choices=lambda: None, refresh_playback=lambda: None,
        _message=lambda message, **kwargs: announcements.append(message), _error=errors.append)
    try:
        AudioStudioDialog._play_after_progress(studio)
        assert not errors and announcements
        assert player.path == master.resolve()
        assert player.segments == ((0.0,'Scene one'), (1023/rate,'Marker: Reaction'))
        assert player.playlist == (master.resolve(),)
        complete(master, 0)
        player.play(stem, device_id=7)
        assert player.path == stem.resolve()
        assert not player.segments
        complete(stem, 1)
        assert requests == [7, 7]
        assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in before} == before
    finally:
        player.close()
    assert all(device.closed and not device.active for device in devices)


@pytest.mark.parametrize('rate', SAMPLE_RATES)
def test_complete_scene_master_and_four_stems_reopen(tmp_path, rate):
    """Reuse the existing mixer/master/player with one exact synthetic timeline."""
    from carr_library.audio.mastering import process_master
    from carr_library.audio.production import _dry_music_stem

    binary = shutil.which('ffmpeg')
    assert binary, 'FFmpeg is required for this source qualification'
    frames = rate + 37
    voice = tone(tmp_path/'діалог.wav', rate, frames, 400, .23, .19,
                 start=rate//4, end=3*rate//4)
    ambience = tone(tmp_path/'фон.wav', rate, frames, 200, .04, .03)
    music = tone(tmp_path/'музика.wav', rate, frames, 600, .09, .05)
    reaction = tone(tmp_path/'реакція.wav', rate, rate//8, 1200, 0, .12)
    zero = tone(tmp_path/'silence.wav', rate, frames)
    inputs = (voice, ambience, music, reaction, zero)
    before = {p: hashlib.sha256(p.read_bytes()).digest() for p in inputs}
    position = 7*rate//8
    mixed, master = tmp_path/'mixed.wav', tmp_path/'master.wav'
    mix_tracks(voice, [(ambience, 0, 'ambience'), (reaction, position, 'sfx')],
               mixed, ffmpeg=Path(binary), music=music, music_gain=.5, duck=True)
    process_master(mixed, master, ffmpeg=Path(binary))
    stem_bg = tmp_path/'stem-bg.wav'
    stem_music = tmp_path/'stem-music.wav'
    stem_reaction = tmp_path/'stem-reaction.wav'
    mix_tracks(zero, [(ambience, 0, 'ambience')], stem_bg, ffmpeg=Path(binary), duck=False)
    mix_tracks(zero, [(reaction, position, 'sfx')], stem_reaction, ffmpeg=Path(binary), duck=False)
    _dry_music_stem(zero, music, stem_music, ffmpeg=Path(binary), gain=.5, cancelled=lambda: False)

    def payload(path):
        info = audio.wav_info(path)
        with path.open('rb') as stream:
            stream.seek(info.data_offset)
            pcm = stream.read(info.data_size)
        assert len(pcm) == info.frames * info.channels * 2
        return info, pcm

    assert payload(stem_bg)[1] == payload(ambience)[1]
    assert payload(stem_reaction)[1] == (b'\0' * position * 4 + payload(reaction)[1]
                                       + b'\0' * (frames-position-rate//8) * 4)
    outputs = (master, voice, stem_bg, stem_music, stem_reaction)
    expected = {}
    for path in outputs:
        info, pcm = payload(path)
        assert (info.frames, info.rate, info.channels) == (frames, rate, 2)
        assert any(pcm), path
        expected[path] = pcm
    assert len(set(expected.values())) == len(outputs)
    before.update({p: hashlib.sha256(p.read_bytes()).digest() for p in outputs})

    devices, requests, submitted = [], [], []

    def factory(info, device_id):
        device = SyntheticDevice(info, device_id)
        devices.append(device)
        requests.append(device_id)
        chunks = []
        submitted.append(chunks)
        submit = device.submit

        def record(data):
            chunks.append(bytes(data))
            return submit(data)

        device.submit = record
        return device

    player = WavePlayer()
    if player.native is not None:
        player.native.close()
    player.native = PCMPlayer(buffer_ms=250, buffer_count=8, _backend_factory=factory)
    try:
        for index, path in enumerate(outputs):
            player.play(path, device_id=7)
            assert player.path == path.resolve()
            status = wait(player.native, lambda s: s.state == 'playing'
                          and len(devices) == index+1
                          and devices[index].read_bytes == len(expected[path]))
            assert (status.total_frames, status.sample_rate, status.channels) == (frames, rate, 2)
            devices[index].advance()
            status = wait(player.native, lambda s: s.state == 'completed')
            assert status.position_frames == status.total_frames == frames
            assert b''.join(submitted[index]) == expected[path]
        assert requests == [7] * len(outputs)
        assert {p: hashlib.sha256(p.read_bytes()).digest() for p in before} == before
    finally:
        player.close()
    assert len(devices) == len(outputs)
    assert all(device.closed and not device.active for device in devices)
