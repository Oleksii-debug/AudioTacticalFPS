import pytest

from carr_library.audio.production import _edit_line_directive


@pytest.mark.parametrize('ending', ['\n', '\r\n', '\r', '\u0085', '\u2028', '\u2029'])
def test_insert_keeps_line_separator(ending):
    script = ending.join(['# Chapter', 'Alice: First', 'Bob: Last']) + ending
    expected = ending.join(['# Chapter', 'Alice: First', '[take alternate.wav]', 'Bob: Last']) + ending
    assert _edit_line_directive(script, 3, None, '[take alternate.wav]') == expected


@pytest.mark.parametrize('ending', ['\n', '\r\n', '\r', '\u0085', '\u2028', '\u2029'])
def test_replace_and_clear_keep_other_lines(ending):
    lines = ['# Chapter', '[take old.wav]', '[language uk]', 'Alice: За́мок?', 'Bob: Yes.']
    script = ending.join(lines)
    replaced = _edit_line_directive(script, 4, 2, '[take new.wav]')
    assert replaced == ending.join([lines[0], '[take new.wav]', *lines[2:]])
    assert _edit_line_directive(replaced, 4, 2, None) == ending.join([lines[0], *lines[2:]])


@pytest.mark.parametrize('ending', ['\r\n', '\r', '\u0085', '\u2028', '\u2029'])
def test_insert_before_unterminated_final_line(ending):
    script = 'Alice: First' + ending + 'Bob: Last'
    assert _edit_line_directive(script, 2, None, '[language uk]') == (
        'Alice: First' + ending + '[language uk]' + ending + 'Bob: Last')


@pytest.mark.parametrize('separator', ['\r', '\n', '\u0085', '\u2028', '\u2029'])
def test_reject_directive_with_embedded_line_separator(separator):
    with pytest.raises(ValueError, match='one script line'):
        _edit_line_directive('Alice: Text', 1, None, f"[take 'a{separator}b.wav']")


def test_first_unterminated_line_uses_lf():
    assert _edit_line_directive('Alice: Last', 1, None, '[language uk]') == '[language uk]\nAlice: Last'


def test_blank_previous_line_keeps_separator():
    assert _edit_line_directive('Alice: First\r\n\r\nBob: Last', 3, None, '[language uk]') == (
        'Alice: First\r\n\r\n[language uk]\r\nBob: Last')


@pytest.mark.parametrize('ending', ['\r\n', '\u0085', '\u2028', '\u2029'])
def test_public_edit_and_project_roundtrip(ending, tmp_path):
    from carr_library.audio.models import Delivery
    from carr_library.audio.production import (load_plan, parse_script, replace_line_delivery,
                                               replace_line_language, replace_line_take, save_plan)
    lines = ['# One', '[role Alice voice=local:a language=uk]',
             '[role Bob voice=local:b language=en]', 'Alice: За́мок?', 'Bob: Yes!',
             '[sound reaction.wav]', '# Two', 'Bob: Again.']
    original = ending.join(lines)
    baseline = parse_script(original)
    with_take = replace_line_take(original, 4, 'chosen take.wav')
    with_delivery = replace_line_delivery(with_take, 5, Delivery('question'))
    edited = replace_line_language(with_delivery, 6, 'pl')
    assert edited == ending.join([*lines[:3], "[take 'chosen take.wav']",
                                  '[delivery profile=question]', '[language pl]', *lines[3:]])
    final = parse_script(edited)
    first = final.scenes[0].events[0]
    assert first.id == baseline.scenes[0].events[0].id
    assert first.text == baseline.scenes[0].events[0].text
    assert first.selected_take == 'chosen take.wav'
    assert first.delivery.profile == 'question' and first.language == 'pl'
    assert final.scenes[0].events[1:] == baseline.scenes[0].events[1:]
    assert final.scenes[1] == baseline.scenes[1]
    path = tmp_path / 'project.json'
    save_plan(final, path)
    assert load_plan(path) == final
    assert load_plan(path).original_script == edited


@pytest.mark.parametrize('separator', ['\u0085', '\u2028', '\u2029'])
def test_public_edit_rejects_unrepresentable_take_and_voice(separator):
    from carr_library.audio.production import replace_line_take, replace_role_voice
    source = 'Alice: First.\nBob: Second.'
    with pytest.raises(ValueError, match='one script line'):
        replace_line_take(source, 1, f'a{separator}b.wav')
    with pytest.raises(ValueError, match='one script line'):
        replace_role_voice(source, 'Alice', f'local:a{separator}b', 'en')


@pytest.mark.parametrize('bad', ['\ud800', '\udfff', '\ud83d\ude00'])
def test_public_script_admission_rejects_non_scalar_unicode(bad):
    from carr_library.audio.production import parse_script
    with pytest.raises(ValueError, match='valid Unicode'):
        parse_script('Alice: Before ' + bad + ' after.')


@pytest.mark.parametrize('bad', ['\ud800', '\udfff', '\ud83d\ude00'])
def test_typed_project_admission_rejects_non_scalar_unicode(bad):
    from carr_library.audio.models import ProductionPlan
    from carr_library.audio.production import parse_script
    stored = parse_script('Alice: Valid.').to_dict()
    stored['scenes'][0]['events'][0]['text'] = 'Before ' + bad + ' after.'
    with pytest.raises(ValueError, match='valid Unicode'):
        ProductionPlan.from_dict(stored)


def test_public_script_preserves_valid_non_bmp_and_combining_characters(tmp_path):
    from carr_library.audio.production import load_plan, parse_script, save_plan
    source = 'Alice: За\u0301мок \U0001f600.'
    plan = parse_script(source)
    path = tmp_path / 'project.json'
    save_plan(plan, path)
    assert load_plan(path).original_script == source
    assert load_plan(path).scenes[0].events[0].text == 'За\u0301мок \U0001f600.'

