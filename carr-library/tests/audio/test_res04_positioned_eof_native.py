"""Positioned PCM boundary and muted generated music regression, without device claims."""
import hashlib
import os
from pathlib import Path
import shutil
import struct
import wave

import pytest
from carr_library.audio import clip_audio as dsp

RATES = (8000, 16000, 44100, 48000, 96000, 192000)
FRAMES = (1, 2, 31, 1023, 1024, 1025)
TRACKS = ('sfx', 'music', 'ambience', 'microphone')


@pytest.fixture(scope='module')
def ffmpeg():
    binary = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is unavailable')
    return Path(binary).absolute()


def write(path, rate, samples):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, rate, len(samples), 'NONE', 'not compressed'))
        stream.writeframes(b''.join(struct.pack('<hh', *sample) for sample in samples))
    return path


def read(path):
    info = dsp.audio.wav_info(path)
    with path.open('rb') as stream:
        stream.seek(info.data_offset)
        pcm = stream.read(info.data_size)
    assert len(pcm) == info.frames * info.channels * 2
    return info.rate, info.channels, list(struct.iter_unpack('<hh', pcm))


def hashes(paths):
    return [hashlib.sha256(path.read_bytes()).digest() for path in paths]


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('frames', FRAMES)
@pytest.mark.parametrize('track', TRACKS)
@pytest.mark.parametrize('duck', [False, True])
def test_last_frame_position(tmp_path, ffmpeg, rate, frames, track, duck):
    core = write(tmp_path / 'core.wav', rate, [(0, 0)] * frames)
    clip = write(tmp_path / 'clip.wav', rate, [(1200, -1300)])
    inputs = (core, clip)
    before = hashes(inputs)
    out = dsp.mix_tracks(core, [(clip, frames - 1, track)], tmp_path / 'out.wav',
                         ffmpeg=ffmpeg, duck=duck)
    r, channels, samples = read(out)
    assert (r, channels, len(samples)) == (rate, 2, frames)
    assert samples[:-1] == [(0, 0)] * (frames - 1)
    assert samples[-1] == (1200, -1300)
    assert hashes(inputs) == before


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('frames', FRAMES)
@pytest.mark.parametrize('duck', [False, True])
def test_muted_generated_music_is_dry_with_positioned_clip(tmp_path, ffmpeg, rate, frames, duck):
    core = write(tmp_path / 'core.wav', rate, [(300, -400)] * frames)
    clip = write(tmp_path / 'clip.wav', rate, [(1200, -1300)])
    music = write(tmp_path / 'music.wav', rate, [(10000, -9000)] * frames)
    inputs = (core, clip, music)
    before = hashes(inputs)
    clips = [(clip, frames - 1, 'sfx')]
    dry = dsp.mix_tracks(core, clips, tmp_path / 'dry.wav', ffmpeg=ffmpeg, duck=duck)
    muted = dsp.mix_tracks(core, clips, tmp_path / 'muted.wav', ffmpeg=ffmpeg, duck=duck,
                           music=music, music_gain=0)
    assert read(dry) == read(muted) == (rate, 2, [(300, -400)] * (frames - 1) + [(1500, -1700)])
    assert hashes(inputs) == before


@pytest.mark.parametrize('rate', [8000, 44100, 48000, 192000])
@pytest.mark.parametrize('count', [2, 8, 32])
@pytest.mark.parametrize('boundary', [1, 1024, 2048])
@pytest.mark.parametrize('duck', [False, True])
def test_many_overlays_cross_block(tmp_path, ffmpeg, rate, count, boundary, duck):
    """Preserve signed stereo samples when foreground overlays cross block boundaries."""
    frames = boundary + 3
    core = write(tmp_path / 'core.wav', rate, [(0, 0)] * frames)
    clips = []
    expected = [(0, 0)] * frames
    for i in range(count):
        start = boundary - 1 + i % 3
        samples = [(10 + i, -20 - i), (30 + i, -40 - i)]
        path = write(tmp_path / f'clip-{i}.wav', rate, samples)
        clips.append((path, start, ('sfx', 'microphone')[i % 2]))
        for k, (left, right) in enumerate(samples):
            previous_left, previous_right = expected[start + k]
            expected[start + k] = (previous_left + left, previous_right + right)
    inputs = [core, *[path for path, _, _ in clips]]
    before = hashes(inputs)
    out = dsp.mix_tracks(core, clips, tmp_path / 'out.wav', ffmpeg=ffmpeg, duck=duck)
    assert read(out) == (rate, 2, expected)
    assert hashes(inputs) == before
