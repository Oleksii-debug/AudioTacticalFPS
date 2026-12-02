"""Existing #260 editor placement and exact boundary regressions only."""
import pytest
from carr_library.audio.effect_editing import RoleEffectEditor
from carr_library.audio.models import Effect
from carr_library.audio.production import parse_script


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
