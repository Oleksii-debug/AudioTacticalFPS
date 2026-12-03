"""Role-effect edits must retain source boundaries and unrelated role order."""
import pytest
from carr_library.audio.models import Effect
from carr_library.audio.production import add_role_effect, parse_script

EFFECT = Effect('gain', (('gain_db', -3.0),))
DIRECTIVE = '[effect Alice gain gain_db=-3.0]'


@pytest.mark.parametrize('sep', ['\n', '\r\n', '\r', '\x85', '\u2028', '\u2029'])
def test_declared_role_preserves_separator(sep):
    script = sep.join(['[role Alice]', 'Alice: Перша репліка.', 'Narrator: Друга.'])
    expected = sep.join(['[role Alice]', DIRECTIVE, 'Alice: Перша репліка.', 'Narrator: Друга.'])
    result = add_role_effect(script, 'Alice', EFFECT)
    assert result == expected
    assert parse_script(result).roles[1].effects == (EFFECT,)


@pytest.mark.parametrize('sep', ['\n', '\r\n', '\r', '\x85', '\u2028', '\u2029'])
@pytest.mark.parametrize('pending', ['', '[delivery profile=dry]', '[take reaction.wav]', '[language uk]'])
def test_implicit_role_preserves_order_and_pending_directives(sep, pending):
    rows = ['Bob: First.', 'Alice: Дру́га репліка!', 'Bob: Last.']
    if pending:
        rows.insert(1, pending)
    script = sep.join(rows)
    original = parse_script(script)
    result = add_role_effect(script, 'Alice', EFFECT)
    assert result == sep.join([rows[0], '[role Alice]', DIRECTIVE, *rows[1:]])
    plan = parse_script(result)
    assert [role.name for role in plan.roles] == [role.name for role in original.roles]
    assert plan.scenes == original.scenes
    assert plan.roles[-1].effects == (EFFECT,)
    assert plan.roles[:-1] == original.roles[:-1]


def test_mixed_separators_use_local_boundary():
    script = '[role Alice]\u2028Alice: Hello.\r\nNarrator: End.'
    assert add_role_effect(script, 'Alice', EFFECT) == '[role Alice]\u2028' + DIRECTIVE + '\u2028Alice: Hello.\r\nNarrator: End.'


def test_existing_effect_order_and_blank_line_unchanged():
    script = '[role Alice]\r[effect Alice gain gain_db=-1.0]\r\rAlice: Hello.'
    expected = '[role Alice]\r[effect Alice gain gain_db=-1.0]\r' + DIRECTIVE + '\r\rAlice: Hello.'
    result = add_role_effect(script, 'Alice', EFFECT)
    assert result == expected
    assert parse_script(result).roles[1].effects == (Effect('gain', (('gain_db', -1.0),)), EFFECT)


def test_implicit_narrator_retains_first_separator():
    script = 'Plain narration.\u2029Another line.'
    assert add_role_effect(script, 'Narrator', EFFECT) == '[effect Narrator gain gain_db=-3.0]\u2029' + script


def test_unused_declared_role_at_unterminated_end():
    script = 'Narrator: Hello.\u2028[role Alice]'
    assert add_role_effect(script, 'Alice', EFFECT) == script + '\u2028' + DIRECTIVE + '\u2028'


def test_single_line_implicit_role():
    script = 'Alice: Hello.'
    assert add_role_effect(script, 'Alice', EFFECT) == '[role Alice]\n' + DIRECTIVE + '\n' + script
