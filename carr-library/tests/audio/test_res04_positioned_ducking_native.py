"""Synthetic multitrack qualification: exact PCM timeline and spectral ducking."""
from array import array
import hashlib
import math
import os
from pathlib import Path
import shutil
import sys
import wave

import pytest
from carr_library.audio.clip_audio import mix_tracks
from carr_library.audio import ffmpeg as audio


@pytest.fixture(scope='module')
def ffmpeg():
    binary = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is unavailable')
    return Path(binary).absolute()


def _tone(path, rate, frames, frequency, left, right, *, active=None):
    pcm = array('h')
    for i in range(frames):
        gain = 1 if active is None or active[0] <= i < active[1] else 0
        value = gain * math.sin(2 * math.pi * frequency * i / rate)
        pcm.extend((round(left * value), round(right * value)))
    if sys.byteorder != 'little':
        pcm.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(pcm.tobytes())
    return path


def _pcm(path, rate, frames):
    info = audio.wav_info(path)
    assert (info.rate, info.frames, info.channels) == (rate, frames, 2)
    with path.open('rb') as stream:
        stream.seek(info.data_offset)
        data = stream.read(info.data_size)
    assert len(data) == frames * 4
    pcm = array('h', data)
    if sys.byteorder != 'little':
        pcm.byteswap()
    return pcm


def _amplitude(pcm, rate, frequency, start, end, channel):
    # Coherent frequency measurement on whole periods, independent of phase.
    a, b = round(start * rate), round(end * rate)
    omega = 2 * math.pi * frequency / rate
    cosine = sum(pcm[2*i+channel] * math.cos(omega*i) for i in range(a, b))
    sine = sum(pcm[2*i+channel] * math.sin(omega*i) for i in range(a, b))
    return 2 * math.hypot(cosine, sine) / (b-a)


@pytest.mark.parametrize('rate', [8000, 16000, 48000])
@pytest.mark.parametrize('reaction_track', ['sfx', 'microphone'])
def test_positioned_scene_ducks_only_background(tmp_path, ffmpeg, rate, reaction_track):
    frames = 5 * rate + 7  # deliberately not a full native 1024-sample block
    voice = _tone(tmp_path/'dialogue.wav', rate, frames, 200, 11000, 9000,
                  active=(rate, 2*rate))
    ambience = _tone(tmp_path/'ambience.wav', rate, 4*rate, 400, 1800, 900)
    music = _tone(tmp_path/'music.wav', rate, frames, 600, 3000, 1500)
    reaction = _tone(tmp_path/'reaction.wav', rate, rate//2, 800, 7000, 4000)
    sources = (voice, ambience, music, reaction)
    before = [hashlib.sha256(p.read_bytes()).digest() for p in sources]
    clips = [(ambience, rate//2, 'ambience'), (reaction, 3*rate, reaction_track)]
    dry, ducked = tmp_path/'dry.wav', tmp_path/'ducked.wav'
    mix_tracks(voice, clips, dry, ffmpeg=ffmpeg, music=music, music_gain=.5, duck=False)
    mix_tracks(voice, clips, ducked, ffmpeg=ffmpeg, music=music, music_gain=.5, duck=True)
    off, on = _pcm(dry, rate, frames), _pcm(ducked, rate, frames)
    assert max(map(abs, off)) < 30000 and max(map(abs, on)) < 30000
    for channel in (0, 1):
        def amplitude(pcm, hz, start, end):
            return _amplitude(pcm, rate, hz, start, end, channel)
        # Exact placement of the reaction and ambience, with distinct stereo levels.
        assert amplitude(off, 400, .1, .4) < 3
        assert amplitude(off, 400, .7, .9) == pytest.approx((1800, 900)[channel], abs=3)
        assert amplitude(off, 800, 2.7, 2.9) < 3
        assert amplitude(off, 800, 3.2, 3.4) == pytest.approx((7000, 4000)[channel], abs=3)
        assert amplitude(off, 800, 3.6, 3.8) < 3
        # No attenuation of the foreground, including microphone/reaction clips.
        for hz, start, end in [(200, 1.4, 1.8), (800, 3.2, 3.4)]:
            assert amplitude(on, hz, start, end) == pytest.approx(amplitude(off, hz, start, end), rel=.015)
        for hz in (400, 600):
            base = amplitude(off, hz, 1.4, 1.8)
            during = amplitude(on, hz, 1.4, 1.8)
            assert during < .65 * base
            assert amplitude(on, hz, 2.7, 2.9) > .85 * amplitude(off, hz, 2.7, 2.9)
            assert amplitude(on, hz, 3.2, 3.4) < .8 * amplitude(off, hz, 3.2, 3.4)
            print(f'{rate} {reaction_track} ch={channel} {hz}Hz dialogue: {20*math.log10(during/base):.2f} dB')
        assert amplitude(off, 600, .1, .4) == pytest.approx((1500, 750)[channel], abs=3)
        assert amplitude(on, 600, 4.6, 4.8) > .95 * amplitude(off, 600, 4.6, 4.8)
    assert before == [hashlib.sha256(p.read_bytes()).digest() for p in sources]


@pytest.mark.parametrize('rate', [8000, 16000, 48000])
@pytest.mark.parametrize('pan', [-1., 1.])
def test_positioned_crossfade_preserves_phase_and_trims(tmp_path, ffmpeg, rate, pan):
    from carr_library.audio.clip_audio import clip_window, process_clip
    from carr_library.audio.models import Clip

    # The unselected first/last quarters contain a different frequency.
    source = tmp_path/'source.wav'
    pcm = array('h')
    for i in range(2*rate):
        hz = 400 if rate//4 <= i < 7*rate//4 else 1000
        value = math.sin(2*math.pi*hz*i/rate)
        pcm.extend((round(6000*value), round(3000*value)))
    if sys.byteorder != 'little':
        pcm.byteswap()
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((2, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(pcm.tobytes())
    before = hashlib.sha256(source.read_bytes()).digest()
    core = _tone(tmp_path/'silent.wav', rate, 3*rate, 200, 0, 0)
    first = Clip('first', source.name, start=.25, trim_start=.25, duration=1.,
                 fade_out=.5, pan=pan)
    second = Clip('second', source.name, start=.75, trim_start=.75, duration=1.,
                  fade_in=.5, pan=pan)
    a, b = tmp_path/'a.wav', tmp_path/'b.wav'
    placements = []
    for clip, output in ((first, a), (second, b)):
        win = clip_window(clip, audio.wav_info(source), rate)
        assert win.frames == rate
        process_clip(source, output, clip, ffmpeg=ffmpeg, sample_rate=rate)
        _pcm(output, rate, rate)
        placements.append((output, win.start_frame, 'sfx'))
    result = tmp_path/'crossfade.wav'
    mix_tracks(core, placements, result, ffmpeg=ffmpeg, duck=False)
    rendered = _pcm(result, rate, 3*rate)
    ch = 0 if pan < 0 else 1
    expected = 6000 if ch == 0 else 3000
    assert max(map(abs, rendered[1-ch::2])) <= 1
    for start, end in [(.3, .7), (.8, 1.), (1.05, 1.2), (1.3, 1.7)]:
        assert _amplitude(rendered, rate, 400, start, end, ch) == pytest.approx(expected, abs=5)
        assert _amplitude(rendered, rate, 1000, start, end, ch) < 3
    assert max(map(abs, rendered[:rate//2])) <= 1
    assert max(map(abs, rendered[7*rate//2:])) <= 1
    assert hashlib.sha256(source.read_bytes()).digest() == before
