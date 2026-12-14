"""Real PCM/FFmpeg plus failure-injection tests for terminal master correction."""
from array import array
import math
from pathlib import Path
import shutil
import sys
import wave

import pytest
from carr_library.audio import ffmpeg as audio
from carr_library.audio.master_loudness import (
    correct_master_loudness, master_loudness_report, master_loudness_target)
from carr_library.audio.mastering import process_master
from carr_library.audio.models import Effect


@pytest.fixture
def binary():
    path = shutil.which('ffmpeg')
    if not path:
        pytest.skip('Requires installed FFmpeg')
    return Path(path)


def pcm(path, *, rate=24000, seconds=2, mode='tone'):
    values = array('h')
    for i in range(round(rate * seconds)):
        amp = 3000 if mode == 'tone' else 0
        if mode == 'impulse' and i % rate == 0:
            amp = 30000
        if mode == 'impulse':
            values.extend((amp, -amp))
        else:
            values.extend((round(amp * math.sin(2 * math.pi * 220 * i / rate)),
                           round(amp * math.sin(2 * math.pi * 331 * i / rate))))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, rate, 0, 'NONE', ''))
        stream.writeframes(values.tobytes())
    return path


def effect(target=-18, peak=-1):
    return Effect('loudness', (('target_lufs', target), ('peak_db', peak)))


@pytest.mark.parametrize('rate', [24000, 48000])
@pytest.mark.parametrize('target', [-23, -18, -14])
def test_real_gain_trial(tmp_path, binary, rate, target):
    stage = pcm(tmp_path / 'stage.wav', rate=rate)
    original = stage.read_bytes()
    info = audio.wav_info(stage)
    before = audio.measure_loudness(stage, ffmpeg=binary)
    # Use a direct private-stage trial to isolate the correction contract.
    output = correct_master_loudness(stage, info, ffmpeg=binary,
        effects=(effect(target),), mix=1)
    after = audio.measure_loudness(output, ffmpeg=binary)
    assert output != stage
    assert abs(after['integrated_lufs'] - target) <= 0.1
    assert after['true_peak_dbfs'] <= -1.1
    assert audio.wav_info(output).frames == info.frames
    assert audio.wav_info(output).rate == rate
    assert audio.wav_info(output).channels == 2
    assert stage.read_bytes() == original
    assert not audio.measure_peak(output)['clipped']
    print(rate, target, before, after)


@pytest.mark.parametrize('mode,seconds', [('silence', 2), ('tone', .2)])
def test_infeasible_material_retains_original(tmp_path, binary, mode, seconds):
    stage = pcm(tmp_path / 'stage.wav', mode=mode, seconds=seconds)
    original = stage.read_bytes()
    output = correct_master_loudness(stage, audio.wav_info(stage), ffmpeg=binary,
        effects=(effect(),), mix=1)
    assert output == stage
    assert stage.read_bytes() == original
    assert not (tmp_path / 'loudness-trial.wav').exists()


@pytest.mark.parametrize('mix,effects', [(0, (effect(),)), (.5, (effect(),)),
    (1, (effect(), Effect('gain'))), (1, (Effect('loudness', enabled=False),)), (1, ())])
def test_bypass_no_measurement(tmp_path, monkeypatch, mix, effects):
    def fail(*args, **kwargs):
        pytest.fail('Inactive correction must not measure or render')
    monkeypatch.setattr(audio, 'measure_loudness', fail)
    stage = tmp_path / 'stage.wav'
    assert master_loudness_target(effects, mix) is None
    assert correct_master_loudness(stage, None, ffmpeg=None, effects=effects, mix=mix) == stage
    assert master_loudness_report(effects, mix, {}) is None


def test_explicit_report_distinguishes_unmeasurable_and_miss():
    effects = (effect(), Effect('gain', enabled=False))
    for level, peak, status in [(None, None, 'unmeasurable'), (None, 0, 'outside_target'),
                                (-18, 0, 'outside_target'),
                                (-20, -3, 'outside_target'), (-18.02, -3, 'within_target'),
                                (-18.1, -3, 'within_target'), (-17.9, -3, 'within_target'),
                                (-18.11, -3, 'outside_target')]:
        assert master_loudness_report(effects, 1, {'integrated_lufs': level,
            'true_peak_dbfs': peak})['status'] == status


def test_disk_budget_failure_precedes_trial(tmp_path, binary):
    stage = pcm(tmp_path / 'stage.wav')
    info = audio.wav_info(stage)
    calls = []
    def reserve(required):
        calls.append(required)
        raise OSError('test budget exhausted')
    with pytest.raises(OSError, match='budget exhausted'):
        correct_master_loudness(stage, info, ffmpeg=binary, effects=(effect(),),
            mix=1, reserve=reserve)
    assert calls == [info.frames * 4 + 65536]
    assert not (tmp_path / 'loudness-trial.wav').exists()


def test_cancel_after_measurement(tmp_path, monkeypatch):
    stage = pcm(tmp_path / 'stage.wav')
    info = audio.wav_info(stage)
    state = {'cancelled': False}
    def measure(*args, **kwargs):
        state['cancelled'] = True
        return {'integrated_lufs': -22, 'true_peak_dbfs': -12}
    monkeypatch.setattr(audio, 'measure_loudness', measure)
    from carr_library.audio.jobs import RenderCancelled
    with pytest.raises(RenderCancelled):
        correct_master_loudness(stage, info, ffmpeg=None, effects=(effect(),),
            mix=1, cancelled=lambda: state['cancelled'])
    assert not (tmp_path / 'loudness-trial.wav').exists()


def test_wrong_trial_geometry_fails(tmp_path, binary, monkeypatch):
    stage = pcm(tmp_path / 'stage.wav')
    info = audio.wav_info(stage)
    monkeypatch.setattr(audio, 'measure_loudness', lambda *a, **k:
        {'integrated_lufs': -22, 'true_peak_dbfs': -12})
    monkeypatch.setattr(audio, 'run_ffmpeg', lambda binary, args, **k:
        pcm(Path(args[-1]), seconds=1))
    with pytest.raises(RuntimeError, match='timeline'):
        correct_master_loudness(stage, info, ffmpeg=binary, effects=(effect(),), mix=1)


def test_reject_trial_that_misses_target_or_peak(tmp_path, binary, monkeypatch):
    stage = pcm(tmp_path / 'stage.wav')
    info = audio.wav_info(stage)
    for actual, peak in [(-19, -4), (-18, -.5), (None, -4)]:
        trial = tmp_path / 'loudness-trial.wav'
        values = iter([{'integrated_lufs': -22, 'true_peak_dbfs': -12},
                       {'integrated_lufs': actual, 'true_peak_dbfs': peak}])
        monkeypatch.setattr(audio, 'measure_loudness', lambda *a, **k: next(values))
        assert correct_master_loudness(stage, info, ffmpeg=binary,
            effects=(effect(),), mix=1) == stage
        trial.unlink()


def test_native_master_publication(tmp_path, binary):
    source = pcm(tmp_path / 'source.wav', seconds=3)
    original = source.read_bytes()
    output = tmp_path / 'master.wav'
    effects = (effect(),)
    process_master(source, output, ffmpeg=binary, effects=effects)
    assert source.read_bytes() == original
    assert audio.wav_info(output).frames == 72000
    actual = audio.measure_loudness(output, ffmpeg=binary)
    assert master_loudness_report(effects, 1, actual)['status'] == 'within_target'
    assert not list(tmp_path.glob('.master-*'))
    assert not audio.measure_peak(output)['clipped']


@pytest.mark.parametrize('target', [-23, -18, -14])
def test_dynamic_master_reaches_explicit_target(tmp_path, binary, target):
    rate = 24000
    source = tmp_path / 'dynamic.wav'
    values = array('h')
    amplitudes = (1000, 7000, 1000, 8000)
    for i in range(len(amplitudes) * rate):
        amp = amplitudes[i // rate]
        values.extend((round(amp * math.sin(2 * math.pi * 220 * i / rate)),
                       round(amp * math.sin(2 * math.pi * 331 * i / rate))))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((2, 2, rate, 0, 'NONE', ''))
        stream.writeframes(values.tobytes())
    original = source.read_bytes()
    output = tmp_path / 'master.wav'
    effects = (effect(target),)
    process_master(source, output, ffmpeg=binary, effects=effects)
    measured = audio.measure_loudness(output, ffmpeg=binary)
    assert master_loudness_report(effects, 1, measured)['status'] == 'within_target'
    assert audio.wav_info(output).frames == 4 * rate
    assert source.read_bytes() == original
    assert not list(tmp_path.glob('.master-*'))
    print(target, measured)


@pytest.mark.parametrize('rate', [24000, 48000, 96000])
@pytest.mark.parametrize('frames,material', [(1, 'phase'), (2, 'phase'), (8, 'phase'), (8, 'silence')])
def test_subsecond_pcm_peak_drain_preserves_original_loudness(tmp_path, binary, rate, frames, material):
    source = tmp_path / 'short.wav'
    values = array('h')
    for i in range(frames):
        value = (round(30000 * math.sin(math.pi*i/2 + math.pi/4) / math.sqrt(.5))
                 if material == 'phase' else 0)
        values.extend((value, value))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((2, 2, rate, 0, 'NONE', ''))
        stream.writeframes(values.tobytes())
    original = source.read_bytes()
    report = audio.measure_loudness(source, ffmpeg=binary)
    assert report['integrated_lufs'] is None
    assert report['loudness_range_lu'] == 0
    assert source.read_bytes() == original
    assert audio.wav_info(source).frames == frames
    assert not audio.measure_peak(source)['clipped']
    if material == 'silence':
        assert report['true_peak_dbfs'] is None
    else:
        assert report['true_peak_dbfs'] is not None
        if frames == 8:
            assert report['true_peak_dbfs'] > 0


@pytest.mark.parametrize('rate', [8000, 22050, 32000, 44100])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('frames_kind', ['one', 'eight', 'tenth_second'])
def test_subsecond_peak_drain_additional_rates_and_unbalanced_channels(
        tmp_path, binary, rate, channels, frames_kind):
    frames = {'one': 1, 'eight': 8, 'tenth_second': rate // 10}[frames_kind]
    source = tmp_path / 'short-unbalanced.wav'
    values = array('h')
    for i in range(frames):
        value = (30000, -30000, -30000, 30000)[i % 4]
        values.extend((value,) if channels == 1 else (value // 16, value))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((channels, 2, rate, 0, 'NONE', ''))
        stream.writeframes(values.tobytes())
    original = source.read_bytes()
    meter = 'loudnorm=I=-18:TP=-1:LRA=11:print_format=json'

    def direct(filters):
        log = audio.run_ffmpeg(binary, ['-protocol_whitelist', 'file', '-f', 'wav',
                               '-i', str(source), '-af', filters, '-f', 'null', '-'],
                               cancelled=lambda: False, loglevel='info')
        return audio.parse_loudnorm_input(log)

    before = direct(meter)
    expected = before['true_peak_dbfs']
    if expected is None:
        expected = direct(f'apad=whole_len={rate},' + meter)['true_peak_dbfs']
    report = audio.measure_loudness(source, ffmpeg=binary)
    assert expected is not None
    assert report['true_peak_dbfs'] == expected
    assert report['integrated_lufs'] == before['integrated_lufs']
    assert report['loudness_range_lu'] == before['loudness_range_lu']
    assert source.read_bytes() == original
    info = audio.wav_info(source)
    assert (info.frames, info.rate, info.channels) == (frames, rate, channels)
    assert not audio.measure_peak(source)['clipped']


@pytest.mark.parametrize('rate', [24000, 48000, 96000])
@pytest.mark.parametrize('short', [False, True])
def test_explicit_terminal_peak_has_priority_over_infeasible_loudness(tmp_path, binary, rate, short):
    stage = tmp_path / 'stage.wav'
    frames = 8 if short else 2 * rate
    values = array('h')
    for i in range(frames):
        values.extend([(30000, 30000, -30000, -30000)[i % 4]] * 2)
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(stage), 'wb') as stream:
        stream.setparams((2, 2, rate, 0, 'NONE', ''))
        stream.writeframes(values.tobytes())
    original = stage.read_bytes()
    info = audio.wav_info(stage)
    before = audio.measure_loudness(stage, ffmpeg=binary)
    assert before['true_peak_dbfs'] > -1
    if short:
        assert before['integrated_lufs'] is None
    effects = (effect(),)
    for mix in (0, .5):
        assert correct_master_loudness(stage, info, ffmpeg=binary, effects=effects, mix=mix) == stage
    output = correct_master_loudness(stage, info, ffmpeg=binary, effects=effects, mix=1)
    after = audio.measure_loudness(output, ffmpeg=binary)
    assert output != stage
    assert stage.read_bytes() == original
    assert after['true_peak_dbfs'] <= -1
    assert (audio.wav_info(output).frames, audio.wav_info(output).rate,
            audio.wav_info(output).channels) == (frames, rate, 2)
    assert not audio.measure_peak(output)['clipped']


def test_explicit_impulse_peak_attenuation_does_not_inflate_loudness(tmp_path, binary):
    stage = pcm(tmp_path / 'stage.wav', mode='impulse')
    original = stage.read_bytes()
    effects = (effect(),)
    before = audio.measure_loudness(stage, ffmpeg=binary)
    assert before['true_peak_dbfs'] > -1
    output = correct_master_loudness(stage, audio.wav_info(stage), ffmpeg=binary,
        effects=effects, mix=1)
    after = audio.measure_loudness(output, ffmpeg=binary)
    assert output != stage and stage.read_bytes() == original
    assert after['true_peak_dbfs'] <= -1
    assert after['integrated_lufs'] < before['integrated_lufs']
    assert master_loudness_report(effects, 1, after)['status'] == 'outside_target'


def test_full_master_downsampling_retains_selected_peak_ceiling(tmp_path, binary):
    rate = 48000
    source = tmp_path / 'mixed.wav'
    values = array('h')
    for i in range(2 * rate):
        value = (round(30000 * math.sin(2 * math.pi * .37 * i))
                 if rate // 2 <= i < rate // 2 + rate // 10
                 else round(1000 * math.sin(2 * math.pi * 220 * i / rate)))
        values.extend((value, value))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((2, 2, rate, 0, 'NONE', ''))
        stream.writeframes(values.tobytes())
    original = source.read_bytes()
    output = tmp_path / 'master.wav'
    effects = (effect(-9, -9),)
    process_master(source, output, ffmpeg=binary, effects=effects)
    measured = audio.measure_loudness(output, ffmpeg=binary)
    assert measured['true_peak_dbfs'] <= -9
    assert audio.wav_info(output).frames == 2 * rate
    assert source.read_bytes() == original
    assert not list(tmp_path.glob('.master-*'))


@pytest.mark.parametrize('bad_peak', [None, -.5])
def test_explicit_peak_miss_never_publishes_unverified_trial(tmp_path, binary, monkeypatch, bad_peak):
    stage = pcm(tmp_path / 'stage.wav')
    info = audio.wav_info(stage)
    original = stage.read_bytes()
    values = iter([{'integrated_lufs': -22, 'true_peak_dbfs': 1},
                   {'integrated_lufs': -24, 'true_peak_dbfs': bad_peak}])
    monkeypatch.setattr(audio, 'measure_loudness', lambda *a, **k: next(values))
    with pytest.raises(RuntimeError, match='true-peak limit could not be verified'):
        correct_master_loudness(stage, info, ffmpeg=binary, effects=(effect(),), mix=1)
    assert stage.read_bytes() == original


def test_explicit_peak_miss_respects_attenuation_bound(tmp_path, binary, monkeypatch):
    stage = pcm(tmp_path / 'stage.wav')
    monkeypatch.setattr(audio, 'measure_loudness', lambda *a, **k:
        {'integrated_lufs': -22, 'true_peak_dbfs': 4})
    def fail(*args, **kwargs):
        pytest.fail('Bound must be checked before native processing.')
    monkeypatch.setattr(audio, 'run_ffmpeg', fail)
    with pytest.raises(RuntimeError, match='excessive attenuation'):
        correct_master_loudness(stage, audio.wav_info(stage), ffmpeg=binary,
            effects=(effect(-18, -9),), mix=1)


@pytest.mark.parametrize('boundary', ['reserve', 'disk', 'geometry'])
@pytest.mark.parametrize('stopped', [False, True])
def test_stop_precedes_negative_master_correction_observation(
        tmp_path, monkeypatch, boundary, stopped):
    from types import SimpleNamespace
    from carr_library.audio.jobs import RenderCancelled

    stage = pcm(tmp_path / 'Оригінал.wav')
    original = stage.read_bytes()
    info = audio.wav_info(stage)
    state = {'stop': False, 'measure': 0, 'disk': 0, 'render': 0}
    real_disk, real_probe = shutil.disk_usage, audio.wav_info

    def reserve(required):
        assert required == info.frames * 4 + 65536
        if boundary == 'reserve':
            state['stop'] = stopped

    def disk(path):
        state['disk'] += 1
        if boundary == 'disk':
            state['stop'] = stopped
        if boundary in ('reserve', 'disk'):
            return SimpleNamespace(free=0)
        return real_disk(path)

    def probe(path):
        result = real_probe(path)
        if boundary == 'geometry':
            state['stop'] = stopped
        return result

    def measure(*args, **kwargs):
        state['measure'] += 1
        return {'integrated_lufs': -22, 'true_peak_dbfs': -12}

    def render(binary, args, **kwargs):
        state['render'] += 1
        return pcm(Path(args[-1]), seconds=1)

    monkeypatch.setattr(shutil, 'disk_usage', disk)
    monkeypatch.setattr(audio, 'wav_info', probe)
    monkeypatch.setattr(audio, 'measure_loudness', measure)
    monkeypatch.setattr(audio, 'run_ffmpeg', render)
    expected = RenderCancelled if stopped else (
        RuntimeError if boundary == 'geometry' else OSError)
    with pytest.raises(expected):
        correct_master_loudness(stage, info, ffmpeg=None, effects=(effect(),),
            mix=1, reserve=reserve, cancelled=lambda: state['stop'])
    assert stage.read_bytes() == original
    assert state['measure'] == 1
    assert state['render'] == (1 if boundary == 'geometry' else 0)
    if boundary == 'reserve' and stopped:
        assert state['disk'] == 0
    assert (tmp_path / 'loudness-trial.wav').exists() == (boundary == 'geometry')
