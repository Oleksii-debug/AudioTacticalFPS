"""Native synthetic positioned-mixer matrix: sample placement, routing and headroom.

No local model, sound device or perceptual evaluation is required. Each test
uses the production mix_tracks implementation and real PCM/FFmpeg outputs.
"""
from array import array
from hashlib import sha256
import math
import shutil
import sys
import wave

import pytest
from carr_library.audio.clip_audio import mix_tracks
from carr_library.audio.ffmpeg import wav_info, measure_peak, measure_loudness
from carr_library.audio.models import SAMPLE_RATES


@pytest.fixture(scope='module')
def ffmpeg():
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is unavailable')
    return binary


def _write(path, rate, samples, channels=2):
    pcm = array('h', samples)
    if sys.byteorder != 'little':
        pcm.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, len(pcm)//channels, 'NONE', 'not compressed'))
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


def _hashes(*paths):
    return tuple(sha256(path.read_bytes()).digest() for path in paths)


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('track', ['sfx', 'ambience', 'music', 'microphone'])
@pytest.mark.parametrize('frames,start,count', [
    (1, 0, 1), (257, 0, 257), (1025, 1024, 1),
    (2049, 1023, 257), (4097, 3072, 1025),
])
def test_exact_dry_track_placement(tmp_path, ffmpeg, rate, track, frames, start, count):
    base = [200, -400] * frames
    source = [v for i in range(count) for v in (1000+(i%199), -3000+(i%283))]
    core = _write(tmp_path/'core.wav', rate, base)
    clip = _write(tmp_path/'clip.wav', rate, source)
    original = _hashes(core, clip)
    result = mix_tracks(core, [(clip, start, track)], tmp_path/'mixed.wav',
                        ffmpeg=ffmpeg, duck=False)
    expected = array('h', base)
    for i, value in enumerate(source):
        expected[start*2+i] += value
    assert _read(result, rate, frames) == expected
    assert _hashes(core, clip) == original


def _tone(rate, frames, freq, amplitude, start=0, stop=None):
    end = frames if stop is None else stop
    return [round(amplitude*math.sin(2*math.pi*freq*i/rate)) if start <= i < end else 0
            for i in range(frames)]


def _stereo(left, right):
    return [v for pair in zip(left, right) for v in pair]


def _component(pcm, rate, freq, start, stop, channel):
    """Coherent magnitude in a window containing whole periods of the tone."""
    first, end = round(start*rate), round(stop*rate)
    return abs(sum(pcm[2*i+channel]*math.sin(2*math.pi*freq*i/rate)
                   for i in range(first, end))*2/(end-first))


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('bed_type', ['ambience', 'music', 'generated-mono', 'generated-stereo'])
@pytest.mark.parametrize('foreground_type', ['dialogue', 'reaction'])
def test_ducking_and_recovery(tmp_path, ffmpeg, rate, bed_type, foreground_type):
    frames = 3*rate
    front = _tone(rate, frames, 200, 12000, rate//2, 3*rate//2)
    bed_l = _tone(rate, frames, 600, 3000)
    bed_r = _tone(rate, frames, 1000, 5000)
    zero = [0]*frames
    core = _write(tmp_path/'dialogue.wav', rate,
                  _stereo(front, front) if foreground_type == 'dialogue' else _stereo(zero, zero))
    rows = []
    sources = [core]
    if foreground_type == 'reaction':
        reaction = _write(tmp_path/'reaction.wav', rate, _stereo(front, front))
        rows.append((reaction, 0, 'sfx'))
        sources.append(reaction)
    music = None
    if bed_type == 'generated-mono':
        music = _write(tmp_path/'bed.wav', rate, bed_l, channels=1)
    else:
        bed = _write(tmp_path/'bed.wav', rate, _stereo(bed_l, bed_r))
        if bed_type == 'generated-stereo':
            music = bed
        else:
            rows.append((bed, 0, bed_type))
    sources.append(tmp_path/'bed.wav')
    original = _hashes(*sources)
    dry = _read(mix_tracks(core, rows, tmp_path/'dry.wav', ffmpeg=ffmpeg,
                           music=music, music_gain=.5, duck=False), rate, frames)
    ducked = _read(mix_tracks(core, rows, tmp_path/'ducked.wav', ffmpeg=ffmpeg,
                              music=music, music_gain=.5, duck=True), rate, frames)
    for channel, frequency in enumerate((600, 600 if bed_type == 'generated-mono' else 1000)):
        before = _component(dry, rate, frequency, .1, .3, channel)
        assert before > 500
        assert _component(ducked, rate, frequency, .1, .3, channel) == pytest.approx(before, rel=.02)
        assert _component(ducked, rate, frequency, .9, 1.2, channel) < before*.55
        assert _component(ducked, rate, frequency, 2.6, 2.9, channel) == pytest.approx(before, rel=.03)
        assert _component(ducked, rate, 200, .9, 1.2, channel) == pytest.approx(12000, rel=.02)
    assert _hashes(*sources) == original


@pytest.mark.parametrize('rate', SAMPLE_RATES)
def test_four_track_scene_headroom_and_measurement(tmp_path, ffmpeg, rate):
    frames = 4*rate
    front = _tone(rate, frames, 200, 22000, rate//2, 3*rate)
    core = _write(tmp_path/'dialogue.wav', rate, _stereo(front, front))
    ambience = _write(tmp_path/'ambience.wav', rate, _stereo(
        _tone(rate, frames, 400, 9000), _tone(rate, frames, 500, 9000)))
    music = _write(tmp_path/'music.wav', rate, _stereo(
        _tone(rate, frames, 600, 9000), _tone(rate, frames, 700, 9000)))
    reaction = _write(tmp_path/'reaction.wav', rate, _stereo(
        _tone(rate, rate, 800, 20000), _tone(rate, rate, 900, 20000)))
    original = _hashes(core, ambience, music, reaction)
    result = mix_tracks(core, [(ambience, 0, 'ambience'), (music, 0, 'music'),
                               (reaction, rate, 'sfx')], tmp_path/'master.wav', ffmpeg=ffmpeg)
    pcm = _read(result, rate, frames)
    peak = measure_peak(result)
    assert peak['frames'] == frames and peak['channels'] == 2
    assert peak['peak'] == max(abs(v) for v in pcm)/32768
    assert not peak['clipped'] and peak['peak'] <= .9501
    report = measure_loudness(result, ffmpeg=ffmpeg)
    assert -40 < report['integrated_lufs'] < 0
    assert -15 < report['true_peak_dbfs'] < 2
    assert report['loudness_range_lu'] >= 0
    assert _hashes(core, ambience, music, reaction) == original


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('reverse', [False, True])
def test_exact_overlapping_four_track_sum(tmp_path, ffmpeg, rate, reverse):
    # Distinct signed stereo ramps exercise overlap, non-block-aligned starts,
    # and final-frame delivery without invoking the limiter's gain reduction.
    frames = 4097
    base = [v for i in range(frames) for v in (200 + i % 31, -400 - i % 29)]
    core = _write(tmp_path/'dialogue.wav', rate, base)
    expected = array('h', base)
    rows = []
    sources = [core]
    for index, (track, start, count) in enumerate([
        ('ambience', 17, 2051), ('music', 1023, 3074),
        ('sfx', 1024, 1025), ('microphone', 2047, 2050),
    ]):
        samples = [v for i in range(count) for v in (
            (index+1)*200 + i % 73, -(index+1)*300 + i % 79)]
        source = _write(tmp_path/f'{track}.wav', rate, samples)
        sources.append(source)
        rows.append((source, start, track))
        for i, value in enumerate(samples):
            expected[2*start+i] += value
    original = _hashes(*sources)
    if reverse:
        rows.reverse()
    result = mix_tracks(core, rows, tmp_path/'master.wav', ffmpeg=ffmpeg, duck=False)
    assert _read(result, rate, frames) == expected
    assert _hashes(*sources) == original
