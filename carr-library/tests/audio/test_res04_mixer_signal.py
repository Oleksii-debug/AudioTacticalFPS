"""A deterministic four-source signal checks actual ducking and channel placement."""
from array import array
import hashlib
import math
import sys
import wave

import pytest

from carr_library.audio.clip_audio import mix_tracks
from carr_library.audio.ffmpeg import measure_loudness, measure_peak, wav_info
from carr_library.audio.runtime import resolve_ffmpeg

RATE = 48000
FRAMES = RATE * 5 + 37


def _tone(frequency, index, amplitude):
    return round(32768 * amplitude * math.sin(2 * math.pi * frequency * index / RATE))


def _wav(path, frames, signal):
    values = array('h', (value for i in range(frames) for value in signal(i)))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, RATE, frames, 'NONE', 'PCM'))
        stream.writeframes(values.tobytes())
    return path


def _stereo(value):
    return value, value


def _component(path, freq, start, end, channel=0):
    with wave.open(str(path), 'rb') as stream:
        stream.setpos(round(start * RATE))
        values = array('h', stream.readframes(round(end * RATE) - round(start * RATE)))
    if sys.byteorder != 'little':
        values.byteswap()
    samples = values[channel::2]
    real = sum(v * math.cos(2 * math.pi * freq * i / RATE) for i, v in enumerate(samples))
    imag = sum(v * math.sin(2 * math.pi * freq * i / RATE) for i, v in enumerate(samples))
    return 2 * math.hypot(real, imag) / len(samples) / 32768


def test_four_source_mixer_ducking_preserves_measured_timeline(tmp_path):
    ffmpeg = resolve_ffmpeg()
    if ffmpeg is None:
        pytest.skip('Requires the pinned local FFmpeg runtime.')
    core = _wav(tmp_path / 'dialogue.wav', FRAMES,
                lambda i: _stereo(_tone(440, i, .28) if RATE <= i < RATE * 3 else 0))
    music = _wav(tmp_path / 'music.wav', FRAMES, lambda i: _stereo(_tone(880, i, .08)))
    ambience = _wav(tmp_path / 'ambience.wav', FRAMES, lambda i: _stereo(_tone(160, i, .02)))
    reaction = _wav(tmp_path / 'reaction.wav', RATE // 4, lambda i: (_tone(1300, i, .07), 0))
    inputs = (core, music, ambience, reaction)
    before = [hashlib.sha256(p.read_bytes()).digest() for p in inputs]
    clips = [(ambience, 0, 'ambience'), (reaction, RATE * 3 + 19, 'sfx')]
    plain = mix_tracks(core, clips, tmp_path / 'plain.wav', ffmpeg=ffmpeg,
                       music=music, music_gain=.8, duck=False)
    ducked = mix_tracks(core, clips, tmp_path / 'ducked.wav', ffmpeg=ffmpeg,
                        music=music, music_gain=.8, duck=True)
    for output in (plain, ducked):
        info = wav_info(output)
        assert (info.frames, info.rate, info.channels) == (FRAMES, RATE, 2)
        assert 0 < measure_peak(output)['peak'] <= .951
        measurement = measure_loudness(output, ffmpeg=ffmpeg)
        assert measurement['integrated_lufs'] is not None
        assert measurement['true_peak_dbfs'] < 0
    assert _component(ducked, 880, 1.5, 2.5) < _component(plain, 880, 1.5, 2.5) * .6
    for start, end in ((.3, .8), (4.3, 4.8)):
        assert abs(_component(ducked, 880, start, end) - _component(plain, 880, start, end)) < .001
    assert abs(_component(ducked, 440, 1.5, 2.5) - _component(plain, 440, 1.5, 2.5)) < .001
    assert _component(plain, 1300, 3.01, 3.20, 0) > _component(plain, 1300, 3.01, 3.20, 1) * 20
    assert before == [hashlib.sha256(p.read_bytes()).digest() for p in inputs]
