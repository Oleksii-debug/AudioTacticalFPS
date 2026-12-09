"""Built-in preset admission uses the exact qualified reference records."""
from pathlib import Path

import pytest

from carr_library.audio.builtin_effect_presets import builtin_effect_presets
from carr_library.audio.effect_editing import RoleEffectEditor, load_preset
from carr_library.audio.models import Effect
from carr_library.audio.production import parse_script

NAMES = ('close-voice', 'distant-voice', 'telephone-voice')
REFERENCE = Path(__file__).resolve().parents[2] / 'docs/reference/studio-effect-presets'


@pytest.mark.parametrize('index,name', enumerate(NAMES))
def test_builtin_matches_exact_portable_reference(index, name):
    presets = builtin_effect_presets()
    assert len(presets) == len(NAMES)
    assert presets[index] == load_preset(REFERENCE / (name + '.json'))
    assert presets[index].to_dict() == load_preset(REFERENCE / (name + '.json')).to_dict()
    assert presets[index] is not builtin_effect_presets()[index]


@pytest.mark.parametrize('index', range(len(NAMES)))
def test_preview_is_inert_and_explicit_apply_targets_only_one_role(index):
    source = ('[role Ірина]\n[role Alice]\n[effect Alice gain gain_db=-6]\n'
              '[effect Ірина gain gain_db=-4]\nІрина: Точний текст.\nAlice: Same words.')
    editor = RoleEffectEditor(source)
    before = parse_script(source)
    preset = builtin_effect_presets()[index]
    assert editor.script() == source
    editor.apply_preset('Ірина', preset)
    assert editor.effects('Ірина') == preset.effects
    assert editor.effects('Alice') == (Effect('gain', (('gain_db', -6),)),)
    assert editor.effects(None) == before.master_effects
    after = parse_script(editor.script())
    assert after.scenes == before.scenes
    assert editor.original_script == source

@pytest.mark.parametrize('index', range(len(NAMES)))
def test_builtin_preserves_mixed_default_narrator_and_pending_language(index):
    source = 'Перші слова.\n[language uk]\nNarrator: Пізніше.\nAlice: Same words.'
    editor = RoleEffectEditor(source)
    before = parse_script(source)
    preset = builtin_effect_presets()[index]
    editor.apply_preset('Narrator', preset)
    updated = editor.script()
    after = parse_script(updated)
    assert after.scenes == before.scenes
    assert after.roles[0].effects == preset.effects
    assert after.roles[1:] == before.roles[1:]
