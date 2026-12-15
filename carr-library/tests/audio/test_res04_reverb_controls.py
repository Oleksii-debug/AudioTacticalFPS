"""V3-05 reverb controls: real FFmpeg PCM, not a listening verdict."""
from array import array
import math
import sys
import wave

import pytest

from carr_library.audio import ffmpeg as audio
from carr_library.audio.mastering import process_master
from carr_library.audio.models import Effect, effect_controls
from carr_library.audio.production import parse_script
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.ui.audio_effects import effect_fields
from carr_library.ui.studio_labels import studio_text


@pytest.fixture(scope='module')
def ffmpeg():
    binary = resolve_ffmpeg()
    assert binary is not None, 'Actual local FFmpeg is required.'
    return binary


def write_signal(path, rate, frames, *, frequency=None, channels=1):
    values = array('h', (round(12000 * (
        (1 if i == 0 else 0) if frequency is None else
        (math.sin(2 * math.pi * frequency * i / rate) if i < rate // 100 else 0)
    ) * (1 if channel == 0 else .5))
        for i in range(frames) for channel in range(channels)))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, frames, 'NONE', 'PCM'))
        stream.writeframes(values.tobytes())
    return path


def read_signal(path):
    with wave.open(str(path), 'rb') as stream:
        channels, rate, frames = stream.getnchannels(), stream.getframerate(), stream.getnframes()
        data = array('h', stream.readframes(frames))
    if sys.byteorder != 'little':
        data.byteswap()
    return rate, frames, tuple(data[i::channels] for i in range(channels))


def reverb(**values):
    return Effect('reverb', tuple({'room_ms': 80, 'decay': .4, 'mix': .5, **values}.items()))


@pytest.mark.parametrize('rate', [8000, 24000, 48000])
@pytest.mark.parametrize('damping', [0, 1])
def test_predelay_moves_reflections_without_moving_direct_signal(tmp_path, ffmpeg, rate, damping):
    source = write_signal(tmp_path / 'original.wav', rate, rate // 2)
    original = source.read_bytes()
    plain = audio.process_voice(source, tmp_path / 'plain.wav', ffmpeg=ffmpeg,
                                sample_rate=rate, effects=(reverb(damping=damping),))
    delayed = audio.process_voice(source, tmp_path / 'delayed.wav', ffmpeg=ffmpeg,
                                  sample_rate=rate, effects=(reverb(damping=damping, pre_delay_ms=40),))
    _, frames1, channels1 = read_signal(plain)
    _, frames2, channels2 = read_signal(delayed)
    p, q = channels1[0], channels2[0]
    assert p[0] == q[0] and p[0] > 1000
    first_plain = next(i for i, value in enumerate(p[1:], 1) if abs(value) > 2)
    first_delayed = next(i for i, value in enumerate(q[1:], 1) if abs(value) > 2)
    assert first_plain == rate * 80 // 1000
    assert first_delayed - first_plain == rate * 40 // 1000
    assert frames2 - frames1 == rate * 40 // 1000
    assert channels1[0] == channels1[1] and channels2[0] == channels2[1]
    assert source.read_bytes() == original


@pytest.mark.parametrize('frequency,maximum,minimum', [(250, 1.05, .8), (6000, .1, 0)])
def test_damping_attenuates_high_reflection_frequencies_not_direct_audio(
        tmp_path, ffmpeg, frequency, maximum, minimum):
    rate = 48000
    source = write_signal(tmp_path / 'original.wav', rate, rate // 2, frequency=frequency)
    plain = audio.process_voice(source, tmp_path / 'plain.wav', ffmpeg=ffmpeg,
                                effects=(reverb(),))
    damped = audio.process_voice(source, tmp_path / 'damped.wav', ffmpeg=ffmpeg,
                                 effects=(reverb(damping=1),))
    _, plain_frames, (p, _) = read_signal(plain)
    _, damped_frames, (q, _) = read_signal(damped)
    assert plain_frames == damped_frames
    # Compare the direct burst and first reflection independently; subsequent
    # reflections cannot enter the 80-95 ms analysis interval.
    assert max(abs(a - b) for a, b in zip(p[:rate//50], q[:rate//50])) <= 1
    start, stop = 80 * rate // 1000, 95 * rate // 1000
    ratio = math.sqrt(sum(x*x for x in q[start:stop]) / sum(x*x for x in p[start:stop]))
    assert minimum <= ratio <= maximum


@pytest.mark.parametrize('mix', [0, .4, 1])
def test_master_reverb_chain_keeps_exact_stereo_timeline(tmp_path, ffmpeg, mix):
    rate = 48000
    source = write_signal(tmp_path / 'original.wav', rate, rate // 2, channels=2)
    original = source.read_bytes()
    effect = reverb(damping=.8, pre_delay_ms=40)
    output = process_master(source, tmp_path / 'master.wav', ffmpeg=ffmpeg,
                            effects=(effect, Effect('gain', (('gain_db', -1),)), effect),
                            mix=mix)
    out_rate, frames, (left, right) = read_signal(output)
    assert (out_rate, frames) == (rate, rate // 2)
    assert left[0] > 1000 and right[0] > 500
    assert abs(left[0] - 2*right[0]) <= 2
    if mix:
        assert max(abs(v) for v in left[rate*120//1000:rate*140//1000]) > 50
    else:
        assert (left, right) == read_signal(source)[2]
    assert source.read_bytes() == original


def test_legacy_and_zero_controls_keep_exact_graph_and_pcm(tmp_path, ffmpeg):
    source = write_signal(tmp_path / 'original.wav', 48000, 24000)
    old, explicit = reverb(), reverb(pre_delay_ms=0, damping=0)
    assert audio.effect_filters((old,)) == audio.effect_filters((explicit,))
    first = audio.process_voice(source, tmp_path / 'old.wav', ffmpeg=ffmpeg, effects=(old,))
    second = audio.process_voice(source, tmp_path / 'explicit.wav', ffmpeg=ffmpeg,
                                 effects=(explicit,))
    assert first.read_bytes() == second.read_bytes()
    assert audio.effect_filters((reverb(mix=0, pre_delay_ms=200, damping=1),)) == []
    assert audio.effect_filters((Effect('reverb', explicit.parameters, False),)) == []


@pytest.mark.parametrize('name,value', [('pre_delay_ms', -1), ('pre_delay_ms', 201),
                                       ('damping', -.01), ('damping', 1.01),
                                       ('damping', float('nan'))])
def test_new_controls_are_typed_and_bounded(name, value):
    with pytest.raises(ValueError):
        Effect('reverb', ((name, value),))


def test_edit_and_project_roundtrip_preserve_legacy_omissions_and_new_values():
    old = reverb()
    fields = {key: str(dict(old.parameters).get(key, spec['default']))
              for key, spec in effect_controls()['reverb'].items()}
    assert effect_fields('reverb', fields, existing=old) == old
    fields.update(pre_delay_ms='35', damping='0.7')
    updated = effect_fields('reverb', fields, existing=old)
    assert dict(updated.parameters)['pre_delay_ms'] == 35
    assert dict(updated.parameters)['damping'] == .7
    plan = parse_script('[role Narrator voice=local:one]\n'
                        '[effect Narrator reverb pre_delay_ms=35 damping=0.7]\n'
                        'Narrator: A retained line.')
    assert dict(plan.roles[0].effects[0].parameters) == {'pre_delay_ms': 35, 'damping': .7}
    for key in ('Reverb pre-delay', 'Reverb damping'):
        assert studio_text('uk', key) != key
