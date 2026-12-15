"""V3-05 gate hold: real linked detector, repeated trigger and PCM geometry."""
from array import array
import math
from pathlib import Path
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


def gate(**changes):
    values = {'threshold_db': -20, 'attack_ms': 2, 'release_ms': 5,
              'ratio': 10, 'reduction_db': -60, **changes}
    return Effect('gate', tuple(values.items()))


def write_source(path, rate, frames=None, *, channels=1, silent_right=False):
    if frames is None:
        frames = rate // 3
    values = array('h', (round(32767 * (
        .4 if .05 <= i / rate < .1 or .14 <= i / rate < .15 else .01
    ) * math.sin(2 * math.pi * 400 * i / rate) *
        (1 if channel == 0 else (0 if silent_right else .5)))
        for i in range(frames) for channel in range(channels)))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, frames, 'NONE', 'PCM'))
        stream.writeframes(values.tobytes())
    return path


def read_source(path):
    info = audio.wav_info(path)
    with Path(path).open('rb') as stream:
        stream.seek(info.data_offset)
        values = array('h', stream.read(info.frames * info.channels * 2))
    if sys.byteorder != 'little':
        values.byteswap()
    return info, tuple(values[i::info.channels] for i in range(info.channels))


def ratio(processed, original, rate, begin, end):
    start, stop = round(begin * rate), round(end * rate)
    return math.sqrt(sum(x*x for x in processed[start:stop]) /
                     sum(x*x for x in original[start:stop]))


@pytest.mark.parametrize('rate', [8000, 24000, 48000])
@pytest.mark.parametrize('hold', [40, 80])
def test_actual_role_gate_holds_then_releases_and_retrigger_resets(
        tmp_path, ffmpeg, rate, hold):
    source = write_source(tmp_path / 'source.wav', rate)
    before = source.read_bytes()
    dry = audio.process_voice(source, tmp_path / 'dry.wav', ffmpeg=ffmpeg, sample_rate=rate)
    plain = audio.process_voice(source, tmp_path / 'plain.wav', ffmpeg=ffmpeg,
                                sample_rate=rate, effects=(gate(),))
    held = audio.process_voice(source, tmp_path / 'held.wav', ffmpeg=ffmpeg,
                               sample_rate=rate, effects=(gate(hold_ms=hold),))
    original_info, (d, _) = read_source(dry)
    plain_info, (p, _) = read_source(plain)
    held_info, (h, right) = read_source(held)
    assert (held_info.rate, held_info.frames, held_info.channels) == (
        original_info.rate, original_info.frames, original_info.channels)
    assert held_info.frames == plain_info.frames and h == right
    assert ratio(h, d, rate, .02, .04) < .05
    assert ratio(p, d, rate, .11, .12) < .05
    assert ratio(h, d, rate, .11, .12) > .95
    assert ratio(h, d, rate, .155, .17) > .95
    if hold == 80:
        assert ratio(h, d, rate, .205, .215) > .95
    assert ratio(h, d, rate, .15 + hold / 1000 + .025,
                 .15 + hold / 1000 + .04) < .05
    assert source.read_bytes() == before


@pytest.mark.parametrize('silent_right', [False, True])
def test_stereo_link_and_repeated_gate_keep_master_frames_and_do_not_leak_detector(
        tmp_path, ffmpeg, silent_right):
    rate = 48000
    source = write_source(tmp_path / 'source.wav', rate, channels=2,
                          silent_right=silent_right)
    original_info, (d, r) = read_source(source)
    effect = gate(hold_ms=80)
    output = process_master(source, tmp_path / 'master.wav', ffmpeg=ffmpeg,
                            effects=(effect, effect), mix=1)
    info, (left, right) = read_source(output)
    assert (info.rate, info.frames, info.channels) == (
        original_info.rate, original_info.frames, 2)
    assert ratio(left, d, rate, .205, .215) > .9
    assert ratio(left, d, rate, .26, .28) < .05
    if silent_right:
        assert not any(right)
    else:
        assert ratio(right, r, rate, .205, .215) > .9
        assert max(abs(a - 2*b) for a,b in zip(left, right)) <= 2


@pytest.mark.parametrize('frames', [1, 17, 1023, 1025])
def test_short_gate_does_not_extend_tail_or_break_exact_resampling(tmp_path, ffmpeg, frames):
    source = write_source(tmp_path / 'source.wav', 8000, frames)
    dry = audio.process_voice(source, tmp_path / 'dry.wav', ffmpeg=ffmpeg, sample_rate=48000)
    held = audio.process_voice(source, tmp_path / 'held.wav', ffmpeg=ffmpeg,
                               sample_rate=48000, effects=(gate(hold_ms=2000),))
    a, _ = read_source(dry)
    b, _ = read_source(held)
    assert (a.rate, a.frames, a.channels) == (b.rate, b.frames, b.channels)
    assert b.frames == frames * 6


def test_gate_and_reverb_use_independent_internal_labels(tmp_path, ffmpeg):
    source = write_source(tmp_path / 'source.wav', 48000)
    effects = (gate(hold_ms=40), Effect('reverb', (('pre_delay_ms', 20), ('damping', .7))),
               gate(hold_ms=80))
    output = audio.process_voice(source, tmp_path / 'mixed.wav', ffmpeg=ffmpeg, effects=effects)
    info, (left, right) = read_source(output)
    assert info.frames > 16000 and info.channels == 2 and info.rate == 48000
    assert left == right and any(left)


def test_absent_zero_hold_preserve_existing_graph_and_pcm(tmp_path, ffmpeg):
    source = write_source(tmp_path / 'source.wav', 48000)
    old, explicit = gate(), gate(hold_ms=0)
    assert audio.effect_filters((old,)) == audio.effect_filters((explicit,))
    first = audio.process_voice(source, tmp_path / 'old.wav', ffmpeg=ffmpeg, effects=(old,))
    second = audio.process_voice(source, tmp_path / 'zero.wav', ffmpeg=ffmpeg, effects=(explicit,))
    assert first.read_bytes() == second.read_bytes()
    assert audio.effect_filters((Effect('gate', gate(hold_ms=80).parameters, False),)) == []


@pytest.mark.parametrize('value', [-1, 2001, True, float('nan'), float('inf')])
def test_hold_rejects_nonfinite_or_out_of_range(value):
    with pytest.raises(ValueError):
        gate(hold_ms=value)


def test_gate_numeric_editor_and_script_roundtrip():
    old = gate()
    fields = {name: str(dict(old.parameters).get(name, spec['default']))
              for name, spec in effect_controls()['gate'].items()}
    assert effect_fields('gate', fields, existing=old) == old
    fields['hold_ms'] = '125'
    edited = effect_fields('gate', fields, existing=old)
    assert dict(edited.parameters)['hold_ms'] == 125
    plan = parse_script('[role Narrator voice=local:one]\n'
                        '[effect Narrator gate hold_ms=125]\n'
                        'Narrator: A retained line.')
    assert dict(plan.roles[0].effects[0].parameters) == {'hold_ms': 125}
    assert studio_text('uk', 'Gate hold') != 'Gate hold'
