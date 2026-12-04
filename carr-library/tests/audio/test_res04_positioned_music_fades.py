"""An inaudible positioned clip must not remove the generated bed envelope."""
from array import array
from hashlib import sha256
import shutil
import sys
import wave

import pytest
from carr_library.audio.clip_audio import mix_tracks, positioned_music_mix_identity
from carr_library.audio.ffmpeg import generated_music_mix_identity, mix_scene, wav_info
from carr_library.audio.models import SAMPLE_RATES


def _write(path, rate, frames, values):
    pcm = array('h', values) * frames
    if sys.byteorder != 'little':
        pcm.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((len(values), 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(pcm.tobytes())
    return path


def _read(path, rate, frames):
    info = wav_info(path)
    assert (info.rate, info.channels, info.frames) == (rate, 2, frames)
    with path.open('rb') as stream:
        stream.seek(info.data_offset)
        pcm = array('h')
        pcm.frombytes(stream.read(info.data_size))
    if sys.byteorder != 'little':
        pcm.byteswap()
    assert len(pcm) == frames*2
    return pcm


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('duration', [.1, 1.0])
@pytest.mark.parametrize('active_dialogue', [False, True])
def test_positioned_generated_music_matches_clip_free_envelope(tmp_path, rate, channels, duration, active_dialogue):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is unavailable')
    frames = round(rate * duration)
    core = _write(tmp_path/'core.wav', rate, frames, (0, 0))
    if active_dialogue:
        quarter = frames//4
        pcm = array('h', [0, 0]) * quarter + array('h', [8000, 8000]) * (frames-2*quarter) + array('h', [0, 0]) * quarter
        if sys.byteorder != 'little':
            pcm.byteswap()
        with wave.open(str(core), 'wb') as stream:
            stream.setparams((2, 2, rate, frames, 'NONE', 'not compressed'))
            stream.writeframes(pcm.tobytes())
    music = _write(tmp_path/'music.wav', rate, frames,
                   (6000,) if channels == 1 else (6000, -6000))
    silent = _write(tmp_path/'silent.wav', rate, 1, (0, 0))
    original = [sha256(p.read_bytes()).digest() for p in (core, music, silent)]
    plain = _read(mix_scene(core, music, tmp_path/'plain.wav', ffmpeg=binary, music_gain=.5), rate, frames)
    with_clip = _read(mix_tracks(core, [(silent, frames//2, 'sfx')], tmp_path/'positioned.wav',
                     ffmpeg=binary, music=music, music_gain=.5, fade_music=True), rate, frames)
    assert max(abs(a-b) for a,b in zip(plain, with_clip)) <= 1
    assert with_clip[:2] == array('h', [0, 0])
    assert abs(with_clip[frames//2*2]) > 2000
    empty = _write(tmp_path/'empty.wav', rate, frames, (0, 0))
    dry = _read(mix_tracks(empty, (), tmp_path/'stem.wav', ffmpeg=binary, music=music,
                          music_gain=.5, duck=False), rate, frames)
    assert abs(dry[0]) > 2000 and dry[:2] == dry[-2:]
    assert [sha256(p.read_bytes()).digest() for p in (core, music, silent)] == original


def test_generated_music_fades_requires_explicit_boolean(tmp_path):
    with pytest.raises(ValueError, match='boolean'):
        mix_tracks('missing.wav', (), tmp_path/'invalid.wav', ffmpeg='unused', fade_music='false')
    assert not (tmp_path/'invalid.wav').exists()


@pytest.mark.parametrize('enabled,expected', [(False, {}), (True, {'positioned_music_mix_revision': 1})])
def test_positioned_music_cache_identity(enabled, expected):
    assert positioned_music_mix_identity(enabled) == expected


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('frames', [1, 2, 3, 7, 257, 1023, 1024, 1025, 2047, 2048, 2049])
def test_very_short_generated_bed_envelope_matches_clip_free_path(tmp_path, rate, channels, frames):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is unavailable')
    core = _write(tmp_path/'core.wav', rate, frames, (0, 0))
    music = _write(tmp_path/'music.wav', rate, frames,
                   (6000,) if channels == 1 else (6000, -6000))
    silent = _write(tmp_path/'silent.wav', rate, 1, (0, 0))
    original = [sha256(p.read_bytes()).digest() for p in (core, music, silent)]
    plain = _read(mix_scene(core, music, tmp_path/'plain.wav', ffmpeg=binary, music_gain=.5), rate, frames)
    positioned = _read(mix_tracks(core, [(silent, frames//2, 'sfx')], tmp_path/'positioned.wav',
                       ffmpeg=binary, music=music, music_gain=.5, fade_music=True), rate, frames)
    errors = [abs(a-b) for a,b in zip(plain, positioned)]
    worst = max(range(len(errors)), key=errors.__getitem__)
    assert errors[worst] <= 1, (
        f'rate={rate} channels={channels} frames={frames} '
        f'worst_frame={worst//2} channel={worst%2} '
        f'plain={plain[worst]} positioned={positioned[worst]} '
        f'plain_peaks={tuple(max(map(abs, plain[c::2])) for c in (0, 1))} '
        f'positioned_peaks={tuple(max(map(abs, positioned[c::2])) for c in (0, 1))}')
    # Equality alone could admit two silent or truncated renderings.
    if frames >= 257:
        expected_peak = 2121 if channels == 1 else 3000
        for pcm in (plain, positioned):
            assert pcm[:2] == array('h', [0, 0])
            assert expected_peak-15 <= max(pcm) <= expected_peak+1
    assert [sha256(p.read_bytes()).digest() for p in (core, music, silent)] == original


@pytest.mark.parametrize('repeat', range(8))
@pytest.mark.parametrize('channels', [1, 2])
def test_repeat_single_block_music_at_96k(tmp_path, repeat, channels):
    # Native 9.1 has diverged at exactly one block for both mono and stereo.
    # Keep the one-LSB threshold and report the failing route/channel.
    test_very_short_generated_bed_envelope_matches_clip_free_path(tmp_path, 96000, channels, 1024)


@pytest.mark.parametrize('enabled, expected', [(False, {}), (True, {'generated_music_filter_revision': 2})])
def test_generated_music_filter_cache_identity(enabled, expected):
    assert generated_music_mix_identity(enabled) == expected

