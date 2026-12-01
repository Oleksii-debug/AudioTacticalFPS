"""Dry generated music stems must retain their stereo channel information."""
from hashlib import sha256
import shutil
import struct
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio.production import _dry_music_stem, _music_stem_cache_identity
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.ffmpeg import wav_info


def _write(path, rate, frames, values):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((len(values), 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(struct.pack('<' + 'h' * len(values), *values) * frames)


def _read(path):
    info = wav_info(path)
    geometry = (info.rate, info.channels, info.frames)
    with path.open('rb') as stream:
        stream.seek(info.data_offset)
        pcm = stream.read(info.data_size)
    assert len(pcm) == info.frames * info.channels * 2
    return geometry, tuple(value[0] for value in struct.iter_unpack('<h', pcm))


@pytest.mark.parametrize('rate', [8000, 48000, 96000])
@pytest.mark.parametrize('frames', [1, 257, 1025])
@pytest.mark.parametrize('values', [(6000, -6000), (6000, 0), (2000, 8000)])
def test_dry_music_stereo_exact(tmp_path, rate, frames, values):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is unavailable')
    core, music, stem = (tmp_path / name for name in ('core.wav', 'music.wav', 'stem.wav'))
    _write(core, rate, frames, (0, 0))
    _write(music, rate, frames, values)
    original = [sha256(path.read_bytes()).digest() for path in (core, music)]
    assert _dry_music_stem(core, music, stem, ffmpeg=binary, gain=.5, cancelled=lambda: False) == stem
    geometry, samples = _read(stem)
    assert geometry == (rate, 2, frames)
    assert samples == tuple(v // 2 for v in values) * frames
    assert [sha256(path.read_bytes()).digest() for path in (core, music)] == original


@pytest.mark.parametrize('rate', [8000, 48000, 96000])
def test_zero_gain_and_mono_stem(tmp_path, rate):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is unavailable')
    core, music = tmp_path / 'core.wav', tmp_path / 'mono.wav'
    _write(core, rate, 257, (0, 0))
    _write(music, rate, 257, (8000,))
    target = tmp_path / 'mono-stem.wav'
    _dry_music_stem(core, music, target, ffmpeg=binary, gain=.5, cancelled=lambda: False)
    geometry, samples = _read(target)
    assert geometry == (rate, 2, 257)
    assert samples[::2] == samples[1::2]
    assert all(2827 <= v <= 2830 for v in samples)
    target = tmp_path / 'muted.wav'
    _dry_music_stem(core, music, target, ffmpeg=binary, gain=0, cancelled=lambda: False)
    assert _read(target) == ((rate, 2, 257), (0,) * 514)


def test_dry_music_rejects_mismatched_timeline_and_cancel(tmp_path):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is unavailable')
    core, music, target = (tmp_path / name for name in ('core.wav', 'music.wav', 'stem.wav'))
    _write(core, 8000, 257, (0, 0))
    _write(music, 8000, 256, (6000, -6000))
    with pytest.raises(ValueError, match='timeline'):
        _dry_music_stem(core, music, target, ffmpeg=binary, gain=.5, cancelled=lambda: False)
    assert not target.exists()
    with pytest.raises(RenderCancelled):
        _dry_music_stem(core, music, target, ffmpeg=binary, gain=.5, cancelled=lambda: True)
    assert not target.exists()


@pytest.mark.parametrize('export,music,expected', [
    (False, [True], {}), (True, [False], {}), (False, [False], {}),
    (True, [False, True], {'music_stem_revision': 1}),
])
def test_dry_music_completed_cache_revision(export, music, expected):
    plan = SimpleNamespace(export_stems=export, scenes=[SimpleNamespace(music=object() if present else None) for present in music])
    assert _music_stem_cache_identity(plan) == expected
