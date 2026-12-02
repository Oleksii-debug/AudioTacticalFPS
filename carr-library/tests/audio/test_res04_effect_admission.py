"""Regressions for the shared effect editor and typed DSP control admission."""
import pytest

from carr_library.audio.effect_editing import RoleEffectEditor
from carr_library.audio.models import Effect, number
from carr_library.audio.production import parse_script


@pytest.mark.parametrize('value', [10**1000, -10**1000, float('nan'), float('inf'), True, '0'])
def test_invalid_numeric_controls_have_a_validation_error(value):
    with pytest.raises(ValueError):
        number(value, -120, 24, 'Gain')


@pytest.mark.parametrize('record', [
    {}, {'kind': []}, {'kind': {}}, {'kind': 'gain', 'parameters': [None]},
    {'kind': 'gain', 'parameters': [1]},
    {'kind': 'gain', 'parameters': [{'gain_db': 0, 'x': 0}]},
    {'kind': 'gain', 'parameters': [[[], 0]]},
    {'kind': 'gain', 'parameters': [[{}, 0]]},
    {'kind': 'gain', 'parameters': [['gain_db', 10**1000]]},
    {'kind': 'gain', 'parameters': [['gain_db', 0]], 'enabled': 1},
    {'kind': 'gain', 'parameters': [['gain_db']]},
])
def test_invalid_effect_receipts_have_a_validation_error(record):
    with pytest.raises(ValueError):
        Effect.from_dict(record)


@pytest.mark.parametrize('kind,params', [
    ('gain', [['gain_db', -120]]), ('gain', [['gain_db', 24]]),
    ('declick', []), ('reverb', [['room_ms', 5], ['decay', .85], ['mix', 0]]),
])
def test_valid_effect_receipts_round_trip(kind, params):
    effect = Effect.from_dict({'kind': kind, 'parameters': params, 'enabled': False})
    assert effect == Effect(kind, tuple(tuple(p) for p in params), False)


@pytest.mark.parametrize('directives', [
    '[language uk]\n', '[delivery profile=question]\n', '[take clip.wav]\n',
    '[take clip.wav]\n[delivery profile=ironic]\n\n[language uk]\n',
])
def test_implicit_role_effect_keeps_pending_dialogue_directives(directives):
    script = 'Narrator: First.\n' + directives + 'Olena: Точні слова.'
    original = parse_script(script)
    editor = RoleEffectEditor(script)
    effect = Effect('gain', (('gain_db', -3),))
    editor.add('Olena', effect)
    updated = editor.script()
    restored = parse_script(updated)
    assert updated.endswith(directives + 'Olena: Точні слова.')
    assert original.scenes == restored.scenes
    assert tuple(role.name for role in original.roles) == tuple(role.name for role in restored.roles)
    assert restored.roles[-1].effects == (effect,)
    editor.bypass('Olena', 0)
    assert parse_script(editor.script()).roles[-1].effects[0].enabled is False
    editor.remove('Olena', 0)
    assert editor.script() == script


@pytest.mark.parametrize('ending', ['\r\n', '\r', '\n', '\x85', '\u2028', '\u2029'])
def test_reordering_preserves_exact_existing_line_boundaries(ending):
    first = '[effect Narrator gain gain_db=-3]' + ending
    second = '[effect Narrator limiter ceiling_db=-12]' + ending
    script = first + second + 'Exact source.'
    editor = RoleEffectEditor(script)
    editor.move('Narrator', 1, 0)
    assert editor.script() == second + first + 'Exact source.'
    assert parse_script(editor.script()).scenes == parse_script(script).scenes
