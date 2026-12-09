"""Real native regression for long, same-rate Studio MP3 terminal padding."""
from hashlib import sha256
from pathlib import Path
import os
import shutil

import pytest

from carr_library.audio import ffmpeg as audio, mp3_gapless
from tests.audio.test_res04_mp3_gapless import encoded, layout, tag_crc
from tests.audio.test_res04_mp3_boundary import decode


@pytest.fixture
def binary():
    value = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    assert value and Path(value).is_file()
    return Path(value).absolute()


@pytest.mark.parametrize('rate', [8000, 11025, 12000, 16000, 22050, 24000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('frames', [577, 1153, 144001])
def test_direct_long_pcm_export_is_exact(tmp_path, binary, rate, channels, frames):
    source, old = encoded(tmp_path, binary, rate=rate, channels=channels, frames=frames)
    original = sha256(source.read_bytes()).hexdigest()
    mp3_gapless.correct_ffmpeg_mp3_delay(old, expected_rate=rate,
        expected_channels=channels, expected_frames=frames)
    before = decode(binary, old, 'mp3')
    assert 0 <= len(before) // (2 * channels) - frames <= 46
    out = tmp_path / 'studio.mp3'
    audio.transcode(source, out, ffmpeg=binary, format='mp3')
    actual = decode(binary, out, 'mp3')
    assert len(actual) == frames * channels * 2
    assert actual == before[:len(actual)]
    first, second = old.read_bytes(), out.read_bytes()
    start, size, _, packed, crc = layout(first)
    assert len(first) == len(second)
    permitted = set(range(packed, packed + 3)) | set(range(crc, crc + 2))
    assert {i for i, (a, b) in enumerate(zip(first, second)) if a != b} <= permitted
    assert first[:start] == second[:start] and first[start + size:] == second[start + size:]
    assert int.from_bytes(second[crc:crc + 2], 'big') == tag_crc(second)
    assert not mp3_gapless.correct_ffmpeg_mp3_delay(out, expected_rate=rate,
        expected_channels=channels, expected_frames=frames, exact_long_tail=True)
    assert out.read_bytes() == second
    assert sha256(source.read_bytes()).hexdigest() == original


@pytest.mark.parametrize('rate,frames', [(24000, 1), (24000, 46), (24000, 576), (48000, 144001)])
def test_short_and_mpeg1_preserve_existing_policy(tmp_path, binary, rate, frames):
    source, old = encoded(tmp_path, binary, rate=rate, channels=2, frames=frames)
    mp3_gapless.correct_ffmpeg_mp3_delay(old, expected_rate=rate,
        expected_channels=2, expected_frames=frames)
    out = tmp_path / 'studio.mp3'
    audio.transcode(source, out, ffmpeg=binary, format='mp3')
    assert out.read_bytes() == old.read_bytes()


def force_tag(path, delay, padding):
    raw = bytearray(path.read_bytes())
    _, _, _, packed, crc = layout(raw)
    raw[packed:packed + 3] = ((delay << 12) | padding).to_bytes(3, 'big')
    raw[crc:crc + 2] = tag_crc(raw).to_bytes(2, 'big')
    path.write_bytes(raw)
    return bytes(raw)


def test_combined_split_delay_and_terminal_clamp(tmp_path, binary):
    _, target = encoded(tmp_path, binary, rate=24000, channels=2, frames=144001)
    damaged = force_tag(target, 47, 1105)
    old = tmp_path / 'old.mp3'
    old.write_bytes(damaged)
    kwargs = dict(expected_rate=24000, expected_channels=2, expected_frames=144001)
    assert mp3_gapless.correct_ffmpeg_mp3_delay(old, **kwargs)
    assert mp3_gapless.correct_ffmpeg_mp3_delay(target, **kwargs, exact_long_tail=True)
    before, after = decode(binary, old, 'mp3'), decode(binary, target, 'mp3')
    assert len(before) == 144047 * 4
    assert len(after) == 144001 * 4 and after == before[:len(after)]


def test_terminal_clamp_requires_opt_in_and_verified_crc(tmp_path, binary):
    _, target = encoded(tmp_path, binary, rate=24000, channels=2, frames=144001)
    raw = force_tag(target, 576, 1105)
    kwargs = dict(expected_rate=24000, expected_channels=2, expected_frames=144001)
    assert not mp3_gapless.correct_ffmpeg_mp3_delay(target, **kwargs)
    assert target.read_bytes() == raw
    _, _, _, _, crc = layout(raw)
    damaged = bytearray(raw)
    damaged[crc] ^= 1
    target.write_bytes(damaged)
    with pytest.raises(ValueError, match='gapless header'):
        mp3_gapless.correct_ffmpeg_mp3_delay(target, **kwargs, exact_long_tail=True)
    assert target.read_bytes() == damaged


def test_completed_low_rate_export_revision_only():
    assert audio.mp3_gapless_cache_identity('mp3', 24000) == {'mp3_gapless_revision': 2}
    assert audio.mp3_gapless_cache_identity('mp3', 48000) == {}
    assert audio.mp3_gapless_cache_identity('wav', 24000) == {}
