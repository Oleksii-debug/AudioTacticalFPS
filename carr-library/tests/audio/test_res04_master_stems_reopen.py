"""Synthetic scene master, independent dry stems and actual local player reopen.

The Linux ffplay check uses the SDL dummy output, not physical hardware.
"""
from array import array
from hashlib import sha256
import math
import os
import shutil
import sys
import wave

import pytest
from carr_library.audio.clip_audio import mix_tracks
from carr_library.audio.ffmpeg import wav_info, measure_loudness
from carr_library.audio.mastering import process_master, split_master
from carr_library.audio.master_loudness import master_loudness_report
from carr_library.audio.models import Effect, SAMPLE_RATES
from carr_library.audio.player import WavePlayer


def _write(path, rate, frames, left, right, start=0, stop=None):
    end = frames if stop is None else stop
    pcm = array('h', (v for i in range(frames) for v in (
        round(left[1]*math.sin(2*math.pi*left[0]*i/rate)) if start <= i < end else 0,
        round(right[1]*math.sin(2*math.pi*right[0]*i/rate)) if start <= i < end else 0)))
    if sys.byteorder != 'little':
        pcm.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(pcm.tobytes())
    return path


def _pcm(path, rate, frames):
    info = wav_info(path)
    assert (info.rate, info.channels, info.frames) == (rate, 2, frames)
    with path.open('rb') as stream:
        stream.seek(info.data_offset)
        pcm = stream.read(info.data_size)
    assert len(pcm) == frames*4
    return pcm


def _scene(tmp_path, rate, ffmpeg):
    frames = 4*rate
    core = _write(tmp_path/'dialogue.wav', rate, frames, (400, 7000), (700, 6000), rate//2, 3*rate)
    bg = _write(tmp_path/'ambience.wav', rate, frames, (200, 1000), (300, 1200))
    music = _write(tmp_path/'music.wav', rate, frames, (600, 2000), (800, 2300))
    reaction = _write(tmp_path/'reaction.wav', rate, rate//2, (1000, 2000), (1200, 3000))
    empty = _write(tmp_path/'empty.wav', rate, frames, (0, 0), (0, 0))
    inputs = (core, bg, music, reaction, empty)
    stamps = [sha256(p.read_bytes()).digest() for p in inputs]
    mixed = mix_tracks(core, [(bg, 0, 'ambience'), (reaction, rate, 'sfx')],
                       tmp_path/'mixed.wav', ffmpeg=ffmpeg, music=music, music_gain=.5, fade_music=True)
    effects = (Effect('loudness', (('target_lufs', -18), ('peak_db', -1), ('range_lu', 7))),)
    master = process_master(mixed, tmp_path/'master.wav', ffmpeg=ffmpeg, effects=effects)
    measured = measure_loudness(master, ffmpeg=ffmpeg)
    report = master_loudness_report(effects, 1, measured)
    assert report['status'] == 'within_target'
    assert abs(measured['integrated_lufs'] + 18) <= .100000001
    assert measured['true_peak_dbfs'] <= -1
    assert [sha256(p.read_bytes()).digest() for p in inputs] == stamps
    # These are independently exported pre-master dry tracks, not a reconstruction
    # of the nonlinear ducked master. The dialogue already occupies the timeline.
    stem_bg = mix_tracks(empty, [(bg, 0, 'ambience')], tmp_path/'stem-bg.wav',
                         ffmpeg=ffmpeg, duck=False)
    stem_reaction = mix_tracks(empty, [(reaction, rate, 'sfx')], tmp_path/'stem-reaction.wav',
                               ffmpeg=ffmpeg, duck=False)
    stem_music = mix_tracks(empty, (), tmp_path/'stem-music.wav', ffmpeg=ffmpeg,
                            music=music, music_gain=.5, duck=False)
    assert _pcm(stem_bg, rate, frames) == _pcm(bg, rate, frames)
    assert _pcm(stem_reaction, rate, frames) == (b'\0' * rate*4 +
        _pcm(reaction, rate, rate//2) + b'\0' * (frames-rate-rate//2)*4)
    for path in (core, stem_music):
        assert len(_pcm(path, rate, frames)) == frames*4
    # An explicit master partition includes the smallest valid chapter, and
    # every byte must be copied in exact order without a second resampling.
    bounds = [(0, 1), (1, rate+257), (rate+257, frames)]
    parts = split_master(master, bounds, tmp_path)
    assert b''.join(_pcm(path, rate, end-start) for path, (start, end) in zip(parts, bounds)) == _pcm(master, rate, frames)
    assert [sha256(p.read_bytes()).digest() for p in inputs] == stamps
    return master, (core, stem_bg, stem_music, stem_reaction), parts, report


@pytest.mark.parametrize('rate', SAMPLE_RATES)
def test_scene_master_target_and_exact_partitions(tmp_path, rate):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is unavailable')
    _scene(tmp_path, rate, binary)


@pytest.mark.skipif(sys.platform != 'linux', reason='This probe uses Linux SDL dummy output, not WinMM')
def test_scene_exports_reopen_with_actual_ffplay(tmp_path, monkeypatch):
    binary = shutil.which('ffmpeg')
    if not binary or not shutil.which('ffplay'):
        pytest.skip('Local FFmpeg/ffplay is unavailable')
    monkeypatch.setenv('SDL_AUDIODRIVER', 'dummy')
    monkeypatch.setenv('SDL_VIDEODRIVER', 'dummy')
    rate = 48000
    master, stems, parts, _ = _scene(tmp_path, rate, binary)
    player = WavePlayer()
    try:
        assert player.backend == 'ffplay'
        for path in (master, *stems, *parts):
            info = wav_info(path)
            player.play(path, start_seconds=0, end_seconds=min(.05, info.seconds))
            snapshot = player.status()
            assert (snapshot.sample_rate, snapshot.channels, snapshot.total_frames) == (rate, 2, info.frames)
            assert snapshot.position_accuracy == 'external_player'
            assert player.path == path.resolve()
            assert player.process.wait(timeout=10) == 0
            assert player.status().state == 'completed'
    finally:
        player.close()


@pytest.mark.skipif(sys.platform != 'linux', reason='This probe uses Linux SDL dummy output, not WinMM')
@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('start_frame', [0, 1])
def test_ffplay_single_frame_ranges(tmp_path, monkeypatch, rate, start_frame):
    if not shutil.which('ffplay'):
        pytest.skip('Local ffplay is unavailable')
    monkeypatch.setenv('SDL_AUDIODRIVER', 'dummy')
    monkeypatch.setenv('SDL_VIDEODRIVER', 'dummy')
    path = _write(tmp_path/'short.wav', rate, 257, (400, 1000), (600, 1000))
    player = WavePlayer()
    try:
        player.play(path, start_seconds=start_frame/rate, end_seconds=(start_frame+1)/rate)
        status = player.status()
        assert (status.sample_rate, status.channels, status.total_frames) == (rate, 2, 257)
        assert status.position_frames == start_frame
        assert player.process.wait(timeout=10) == 0
        assert player.status().state == 'completed'
    finally:
        player.close()
