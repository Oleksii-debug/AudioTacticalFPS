"""Synthetic multitrack scene: native FFmpeg PCM, not listening qualification."""
from array import array
import math
from pathlib import Path
import sys
import wave

import pytest

from carr_library.audio.clip_audio import mix_tracks
from carr_library.audio.ffmpeg import wav_info, measure_peak, measure_loudness
from carr_library.audio.runtime import resolve_ffmpeg

RATE = 24000


def _signal(path, frames, fn):
    values = array('h', (round(value) for index in range(frames) for value in fn(index)))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, RATE, frames, 'NONE', 'PCM'))
        stream.writeframes(values.tobytes())
    return path


def _tone(index, frequency, level):
    return level * math.sin(2 * math.pi * frequency * index / RATE)


def _read(path):
    info = wav_info(path)
    with Path(path).open('rb') as stream:
        stream.seek(info.data_offset)
        data = array('h')
        data.frombytes(stream.read(info.data_size))
    if sys.byteorder != 'little':
        data.byteswap()
    return data[::2], data[1::2]


def _amplitude(channel, frequency, start, end):
    # Quadrature projection onto an orthogonal test tone over an exact window.
    selected = channel[start:end]
    phase = 2 * math.pi * frequency / RATE
    s = sum(value * math.sin(phase * i) for i, value in enumerate(selected))
    c = sum(value * math.cos(phase * i) for i, value in enumerate(selected))
    return 2 * math.hypot(s, c) / len(selected)


@pytest.fixture
def scene(tmp_path):
    ffmpeg = resolve_ffmpeg()
    if ffmpeg is None:
        pytest.skip('Requires installed local FFmpeg.')
    frames = 4 * RATE + 17
    core = _signal(tmp_path / 'dialogue.wav', frames, lambda i: (
        _tone(i, 440, 9000), _tone(i, 440, 9000)) if RATE <= i < RATE * 3 else (0, 0))
    ambience = _signal(tmp_path / 'фон.wav', frames, lambda i: (_tone(i, 730, 1000),) * 2)
    music = _signal(tmp_path / 'music.wav', frames, lambda i: (_tone(i, 997, 1800),) * 2)
    reaction = _signal(tmp_path / 'reaction.wav', RATE // 4, lambda i: (_tone(i, 1200, 5000), 0))
    rows = [(ambience, 0, 'ambience'), (music, 0, 'music'), (reaction, RATE * 13 // 4, 'sfx')]
    before = {path: path.read_bytes() for path in (core, ambience, music, reaction)}
    dry = mix_tracks(core, rows, tmp_path / 'no-duck.wav', ffmpeg=ffmpeg, duck=False)
    mixed = mix_tracks(core, rows, tmp_path / 'ducked.wav', ffmpeg=ffmpeg, duck=True)
    return ffmpeg, frames, core, rows, before, dry, mixed


def test_real_scene_exact_timeline_and_inputs(scene):
    ffmpeg, frames, core, rows, before, dry, mixed = scene
    for path in (dry, mixed):
        info = wav_info(path)
        assert (info.frames, info.rate, info.channels) == (frames, RATE, 2)
    assert all(path.read_bytes() == raw for path, raw in before.items())


@pytest.mark.parametrize('frequency,level', [(730, 1000), (997, 1800)])
def test_real_background_ducking_reduces_only_under_speech(scene, frequency, level):
    _, _, _, _, _, dry, mixed = scene
    dry_l, _ = _read(dry)
    wet_l, _ = _read(mixed)
    quiet = _amplitude(wet_l, frequency, RATE // 4, RATE * 3 // 4)
    speaking = _amplitude(wet_l, frequency, RATE * 7 // 4, RATE * 9 // 4)
    reference = _amplitude(dry_l, frequency, RATE * 7 // 4, RATE * 9 // 4)
    assert quiet == pytest.approx(level, abs=10)
    assert reference == pytest.approx(level, abs=10)
    assert speaking < reference * .65


def test_real_foreground_and_reaction_remain_positioned(scene):
    _, _, _, _, _, _, mixed = scene
    left, right = _read(mixed)
    for channel in (left, right):
        assert _amplitude(channel, 440, RATE * 7 // 4, RATE * 9 // 4) == pytest.approx(9000, abs=10)
    start, end = RATE * 13 // 4, RATE * 7 // 2
    assert _amplitude(left, 1200, start, end) == pytest.approx(5000, abs=30)
    assert _amplitude(right, 1200, start, end) < 30
    assert _amplitude(left, 1200, RATE * 3, start) < 30
    assert _amplitude(left, 1200, end, RATE * 15 // 4) < 30


def test_actual_peak_lufs_true_peak_and_stem_reopen(scene, tmp_path):
    ffmpeg, frames, _, rows, _, _, mixed = scene
    peak = measure_peak(mixed)
    loudness = measure_loudness(mixed, ffmpeg=ffmpeg)
    assert peak['frames'] == frames and not peak['clipped']
    assert peak['peak'] == pytest.approx(max(abs(v) for row in _read(mixed) for v in row) / 32768)
    assert -50 < loudness['integrated_lufs'] < -5
    assert -30 < loudness['true_peak_dbfs'] < 0
    silence = _signal(tmp_path / 'silence.wav', frames, lambda i: (0, 0))
    for index, (path, start, track) in enumerate(rows):
        stem = mix_tracks(silence, [(path, start, track)], tmp_path / f'stem-{index}.wav', ffmpeg=ffmpeg, duck=False)
        assert wav_info(stem).frames == frames
        before, _ = _read(path)
        exported, _ = _read(stem)
        assert max(abs(a - b) for a, b in zip(before, exported[start:start+len(before)])) <= 1
