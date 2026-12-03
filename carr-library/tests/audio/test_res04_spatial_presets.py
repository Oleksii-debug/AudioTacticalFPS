"""Load the reusable role presets through the actual editor and native DSP."""
from array import array
import hashlib
import math
from pathlib import Path
import sys
import wave

import pytest

from carr_library.audio.effect_editing import EffectPreset, RoleEffectEditor, load_preset
from carr_library.audio.ffmpeg import process_voice, wav_info
from carr_library.audio.models import SAMPLE_RATES
from carr_library.audio.production import parse_script
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.reader.narration_text import NarrationDraft


PRESETS = Path(__file__).resolve().parents[2] / 'docs/reference/studio-effect-presets'
NAMES = ('close-voice', 'distant-voice', 'telephone-voice')


@pytest.fixture
def ffmpeg():
    selected = resolve_ffmpeg()
    if selected is None:
        pytest.skip('These source signal checks require the pinned local FFmpeg runtime.')
    return selected


def _write(path, rate, samples):
    values = array('h', samples)
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, rate, len(values), 'NONE', 'PCM'))
        stream.writeframes(values.tobytes())


def _read(path):
    info = wav_info(path)
    assert info.channels == 2
    with path.open('rb') as stream:
        stream.seek(info.data_offset)
        raw = stream.read(info.frames * 4)
    assert len(raw) == info.frames * 4
    values = array('h')
    values.frombytes(raw)
    if sys.byteorder != 'little':
        values.byteswap()
    assert values[::2] == values[1::2]
    return values[::2], info


def _component(values, rate, frequency):
    selected = values[rate // 2:rate * 3 // 2]
    assert len(selected) == rate
    real = sum(v * math.cos(2 * math.pi * frequency * i / rate)
               for i, v in enumerate(selected))
    imag = sum(v * math.sin(2 * math.pi * frequency * i / rate)
               for i, v in enumerate(selected))
    return 2 * math.hypot(real, imag) / len(selected)


@pytest.mark.parametrize('name', NAMES)
def test_role_preset_is_inert_and_one_reversible_edit(name):
    preset = load_preset(PRESETS / (name + '.json'))
    assert EffectPreset.from_dict(preset.to_dict()) == preset
    source = ('[role Alice]\n[effect Narrator gain gain_db=-3]\n'
              'Alice: Точний текст.\nNarrator: Unchanged words.')
    draft = NarrationDraft(source, source_id='synthetic-spatial-preset')
    editor = RoleEffectEditor(source)
    editor.apply_preset('Alice', preset)
    updated = editor.script()
    after = parse_script(updated)
    assert after.scenes == editor.plan.scenes
    assert next(r for r in after.roles if r.name == 'Alice').effects == preset.effects
    assert next(r for r in after.roles if r.name == 'Narrator') == next(
        r for r in editor.plan.roles if r.name == 'Narrator')
    assert draft.edit_text(updated, reason='Apply explicit spatial role preset')
    restored = NarrationDraft.from_dict(draft.to_dict())
    assert restored.text == updated and restored.source_text == source
    assert restored.undo() and restored.text == source
    assert restored.redo() and restored.text == updated


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('name', NAMES)
def test_native_spatial_preset_geometry_and_response(tmp_path, ffmpeg, rate, name):
    preset = load_preset(PRESETS / (name + '.json'))
    freqs = (150, 1000, 2200, 3700)
    tone = tmp_path / 'tone.wav'
    _write(tone, rate, (round(sum(1800 * math.sin(2 * math.pi * f * i / rate)
                                 for f in freqs)) for i in range(2 * rate)))
    before = hashlib.sha256(tone.read_bytes()).digest()
    dry, dry_info = _read(process_voice(tone, tmp_path / 'dry.wav',
                                       ffmpeg=ffmpeg, sample_rate=rate))
    wet, info = _read(process_voice(tone, tmp_path / 'wet.wav',
                                   ffmpeg=ffmpeg, sample_rate=rate, effects=preset.effects))
    assert dry_info.frames == 2 * rate and info.rate == rate
    assert max(map(abs, wet)) <= 31131
    assert hashlib.sha256(tone.read_bytes()).digest() == before
    gains = {f: 20 * math.log10(_component(wet, rate, f) /
                               _component(dry, rate, f)) for f in freqs}
    if name == 'close-voice':
        assert info.frames == 2 * rate
        assert gains[2200] > 2 and gains[150] > -2
    elif name == 'distant-voice':
        assert 0.11 * rate <= info.frames - 2 * rate <= 0.14 * rate
        assert gains[1000] < -7 and gains[3700] < gains[1000] - 3
    else:
        assert info.frames == 2 * rate
        assert gains[150] < -20 and gains[3700] < -4 and gains[1000] > -1

    impulse = tmp_path / 'impulse.wav'
    _write(impulse, rate, (12000 if i == rate // 10 else 0 for i in range(rate)))
    response, response_info = _read(process_voice(
        impulse, tmp_path / 'response.wav', ffmpeg=ffmpeg,
        sample_rate=rate, effects=preset.effects))
    assert response_info.rate == rate
    direct = max(map(abs, response[round(rate * .1):round(rate * .105)]))
    reflection = max(map(abs, response[round(rate * .139):round(rate * .145)]))
    if name == 'distant-voice':
        assert reflection > 20 and direct > reflection * 2
    else:
        assert reflection <= 2
