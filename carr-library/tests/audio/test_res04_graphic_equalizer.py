"""Actual FFmpeg signals, existing preset records and original-source boundaries."""
from array import array
from dataclasses import replace
import hashlib
import json
import math
from pathlib import Path
import sys
import wave

import pytest

from carr_library.audio import ffmpeg as audio
from carr_library.audio.effect_editing import EffectPreset, RoleEffectEditor, load_preset, save_preset
from carr_library.audio.graphic_equalizer import (
    GRAPHIC_EQ_FREQUENCIES, GRAPHIC_EQ_Q, graphic_equalizer_preset, graphic_equalizer_settings,
)
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.mastering import process_master
from carr_library.audio.models import Effect, ProductionPlan, SAMPLE_RATES
from carr_library.audio.production import parse_script
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.research.export_file import capture_export_destination


@pytest.fixture(scope='module')
def ffmpeg():
    binary = resolve_ffmpeg()
    assert binary is not None, 'This qualification requires actual local FFmpeg.'
    return binary


def write_pcm(path, *, rate=48000, frames=96000, channels=1, frequencies=(1000,)):
    values = array('h', (round(sum(300 * math.sin(2 * math.pi * frequency * index / rate)
                                  for frequency in frequencies) * (1 if channel == 0 else .7))
                         for index in range(frames) for channel in range(channels)))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, frames, 'NONE', 'PCM'))
        stream.writeframes(values.tobytes())
    return path


def samples(path):
    info = audio.wav_info(path)
    with Path(path).open('rb') as stream:
        stream.seek(info.data_offset)
        result = array('h', stream.read(info.frames * info.channels * 2))
    if sys.byteorder != 'little':
        result.byteswap()
    return info, result


def amplitude(values, rate, frequency):
    # Independent lock-in measurement of the actual decoded PCM. Exclude the
    # beginning/end so filter settling does not masquerade as band response.
    start, end = rate // 4, len(values) - rate // 4
    cosine = sum(values[index] * math.cos(2 * math.pi * frequency * index / rate)
                 for index in range(start, end))
    sine = sum(values[index] * math.sin(2 * math.pi * frequency * index / rate)
               for index in range(start, end))
    return 2 * math.hypot(cosine, sine) / (end - start)


@pytest.fixture(scope='module')
def signal(tmp_path_factory, ffmpeg):
    root = tmp_path_factory.mktemp('graphic-equalizer-actual-pcm')
    source = write_pcm(root / 'original.wav', frequencies=GRAPHIC_EQ_FREQUENCIES)
    before = source.read_bytes()
    dry = audio.process_voice(source, root / 'dry.wav', ffmpeg=ffmpeg)
    info, values = samples(dry)
    amplitudes = {frequency: amplitude(values[::2], info.rate, frequency)
                  for frequency in GRAPHIC_EQ_FREQUENCIES}
    return source, before, info, amplitudes


@pytest.mark.parametrize('band', range(10))
@pytest.mark.parametrize('gain', [-6, 6])
def test_actual_fixed_band_changes_its_frequency_and_retains_distant_band(
        tmp_path, ffmpeg, signal, band, gain):
    source, before, dry_info, dry = signal
    gains = tuple(gain if index == band else 0 for index in range(10))
    preset = graphic_equalizer_preset(gains)
    output = audio.process_voice(source, tmp_path / 'processed.wav', ffmpeg=ffmpeg,
                                 effects=preset.effects)
    info, values = samples(output)
    assert (info.frames, info.rate, info.channels) == (dry_info.frames, dry_info.rate, 2)
    frequency = GRAPHIC_EQ_FREQUENCIES[band]
    distant = GRAPHIC_EQ_FREQUENCIES[9 if band < 5 else 0]
    observed = 20 * math.log10(amplitude(values[::2], info.rate, frequency) / dry[frequency])
    assert observed == pytest.approx(gain, abs=.25)
    unchanged = 20 * math.log10(amplitude(values[::2], info.rate, distant) / dry[distant])
    assert unchanged == pytest.approx(0, abs=.25)
    assert values[::2] == values[1::2]
    assert source.read_bytes() == before


def test_actual_multiple_bands_combine_in_one_existing_render(tmp_path, ffmpeg, signal):
    source, before, dry_info, dry = signal
    requested = {125: -6, 1000: 6, 8000: -6}
    gains = tuple(requested.get(frequency, 0) for frequency in GRAPHIC_EQ_FREQUENCIES)
    output = audio.process_voice(source, tmp_path / 'combined.wav', ffmpeg=ffmpeg,
                                 effects=graphic_equalizer_preset(gains).effects)
    info, values = samples(output)
    assert (info.frames, info.rate, info.channels) == (dry_info.frames, dry_info.rate, 2)
    for frequency, gain in requested.items():
        measured = 20 * math.log10(amplitude(values[::2], info.rate, frequency) / dry[frequency])
        assert measured == pytest.approx(gain, abs=.3)
    assert source.read_bytes() == before


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('bypass', [False, True])
def test_neutral_or_bypassed_preset_is_exact_existing_pcm_at_every_output_rate(
        tmp_path, ffmpeg, rate, bypass):
    # All ten bands, including 16 kHz, are inert at an actual 8 kHz input.
    source = write_pcm(tmp_path / 'original.wav', rate=8000, frames=257)
    before = source.read_bytes()
    preset = graphic_equalizer_preset((6,) * 10 if bypass else None, bypass=bypass)
    dry = audio.process_voice(source, tmp_path / 'dry.wav', ffmpeg=ffmpeg, sample_rate=rate)
    wet = audio.process_voice(source, tmp_path / 'equalized.wav', ffmpeg=ffmpeg,
                              sample_rate=rate, effects=preset.effects)
    assert wet.read_bytes() == dry.read_bytes()
    assert source.read_bytes() == before
    assert audio.effect_filters(preset.effects, sample_rate=8000) == []


@pytest.mark.parametrize('rate,band', [(8000, 7), (16000, 8), (22050, 9), (24000, 9)])
def test_enabled_band_uses_actual_input_nyquist_before_native_render(
        tmp_path, monkeypatch, rate, band):
    source = write_pcm(tmp_path / 'original.wav', rate=rate, frames=101)
    before = source.read_bytes()
    gains = tuple(3 if index == band else 0 for index in range(10))
    monkeypatch.setattr(audio, 'run_ffmpeg', lambda *args, **kwargs:
                        pytest.fail('A disallowed frequency reached native processing.'))
    output = tmp_path / 'not-published.wav'
    with pytest.raises(ValueError, match='below half the input sample rate'):
        audio.process_voice(source, output, ffmpeg='unused', sample_rate=48000,
                            effects=graphic_equalizer_preset(gains).effects)
    assert not output.exists() and source.read_bytes() == before
    assert not list(tmp_path.glob('.process-*'))


def test_bounded_source_route_cancels_without_creating_output(tmp_path):
    source = write_pcm(tmp_path / 'original.wav', frames=101)
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    output = tmp_path / 'cancelled.wav'
    with pytest.raises(RenderCancelled):
        audio.process_voice(source, output, ffmpeg='unused',
                            effects=graphic_equalizer_preset((3,) * 10).effects,
                            cancelled=lambda: True)
    assert not output.exists()
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before


@pytest.mark.parametrize('bypass', [False, True])
def test_real_master_uses_same_steps_preserving_stereo_frames_and_dry_bypass(tmp_path, ffmpeg, bypass):
    source = write_pcm(tmp_path / 'original.wav', frames=96000, channels=2)
    before = source.read_bytes()
    gains = tuple(-6 if frequency == 1000 else 0 for frequency in GRAPHIC_EQ_FREQUENCIES)
    output = process_master(source, tmp_path / 'master.wav', ffmpeg=ffmpeg,
                            effects=graphic_equalizer_preset(gains, bypass=bypass).effects)
    original_info, original = samples(source)
    info, values = samples(output)
    assert (info.frames, info.rate, info.channels) == (
        original_info.frames, original_info.rate, original_info.channels)
    if bypass:
        assert values == original
    else:
        for channel in (0, 1):
            ratio = amplitude(values[channel::2], info.rate, 1000) / amplitude(
                original[channel::2], info.rate, 1000)
            assert 20 * math.log10(ratio) == pytest.approx(-6, abs=.15)
    assert source.read_bytes() == before


@pytest.mark.parametrize('bypass', [False, True])
def test_existing_preset_project_and_draft_roundtrip_keep_original_and_unselected_chains(tmp_path, bypass):
    source = ('[role Ірина voice=local:one]\r\n[role Alice voice=local:two]\r\n'
              '[effect Alice equalizer frequency=2e3 q=2]\r\n'
              '# Глава\r\nІрина: Точні слова.\r\nAlice: Same words.')
    before = parse_script(source)
    preset = graphic_equalizer_preset((0, -3, 0, 2, 0, 6, 0, 0, 0, 0),
                                      bypass=bypass, name='Мій еквалайзер')
    root = tmp_path / 'library'
    root.mkdir()
    path = tmp_path / 'equalizer.json'
    approval = capture_export_destination(path, private_root=root)
    save_preset(path, preset, private_root=root, approval=approval)
    restored = load_preset(path)
    assert restored == preset
    assert set(json.loads(path.read_text(encoding='utf-8'))) == {'schema', 'name', 'effects'}
    editor = RoleEffectEditor(source)
    assert editor.script() == source
    editor.apply_preset('Ірина', restored)
    plan = parse_script(editor.script())
    assert plan.scenes == before.scenes
    assert next(role for role in plan.roles if role.name == 'Alice') == next(
        role for role in before.roles if role.name == 'Alice')
    assert '[effect Alice equalizer frequency=2e3 q=2]\r\n' in plan.original_script
    assert plan.master_effects == before.master_effects
    assert ProductionPlan.from_dict(json.loads(json.dumps(plan.to_dict()))) == plan
    assert RoleEffectEditor(plan.original_script).script() == plan.original_script
    assert editor.original_script == source
    assert graphic_equalizer_settings(restored.effects) == ((0, -3, 0, 2, 0, 6, 0, 0, 0, 0), bypass)


@pytest.mark.parametrize('change', ['order', 'frequency', 'q', 'gain', 'omitted', 'neighbor', 'partial-bypass'])
def test_custom_legacy_steps_are_not_reinterpreted_as_graphic_preset(change):
    preset = graphic_equalizer_preset((3,) * 10)
    effects = list(preset.effects)
    if change == 'order':
        effects[0], effects[1] = effects[1], effects[0]
    elif change == 'neighbor':
        effects.append(Effect('compressor'))
    elif change == 'partial-bypass':
        effects[4] = replace(effects[4], enabled=False)
    elif change == 'omitted':
        effects[0] = Effect('equalizer', (('frequency', 31.5), ('gain_db', 3)))
    else:
        values = dict(effects[0].parameters)
        values[{'frequency': 'frequency', 'q': 'q', 'gain': 'gain_db'}[change]] = {
            'frequency': 32, 'q': 1, 'gain': 24}[change]
        effects[0] = Effect('equalizer', tuple(values.items()))
    custom = EffectPreset('Legacy custom', tuple(effects))
    raw = custom.to_text()
    assert graphic_equalizer_settings(custom.effects) is None
    assert custom.to_text() == raw
    assert EffectPreset.from_dict(json.loads(raw)) == custom


@pytest.mark.parametrize('gains,bypass', [
    ((0,) * 9, False), ([0] * 10, False), ((True,) * 10, False),
    ((float('nan'),) * 10, False), ((float('inf'),) * 10, False),
    ((12.1,) * 10, False), ((-12.1,) * 10, False), ((0,) * 10, 1),
])
def test_fixed_band_data_is_bounded_and_typed(gains, bypass):
    with pytest.raises(ValueError):
        graphic_equalizer_preset(gains, bypass=bypass)


def test_known_fixed_band_coefficients_and_no_new_effect_schema():
    preset = graphic_equalizer_preset()
    assert len(preset.effects) == 10
    assert all(effect.kind == 'equalizer' and not effect.enabled for effect in preset.effects)
    assert tuple(dict(effect.parameters)['frequency'] for effect in preset.effects) == GRAPHIC_EQ_FREQUENCIES
    assert all(dict(effect.parameters)['q'] == GRAPHIC_EQ_Q for effect in preset.effects)
    assert preset.to_dict()['schema'] == 'carr-role-effect-preset/1'
