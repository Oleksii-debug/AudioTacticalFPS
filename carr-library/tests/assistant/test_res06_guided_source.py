"""Literal guided narration must retain source boundaries through manual review."""
import json
from hashlib import sha256

import pytest
from carr_library.assistant.models import Plan, Scope
from carr_library.assistant.planner import preview


@pytest.mark.parametrize('separator', ['\r\n', '\r', '\f', '\v', '\u0085', '\u2028', '\u2029', '\x1c'])
def test_literal_internal_separators(separator):
    source = f'Оповідач: Що?{separator}Narrator: Answer!'
    result = preview('Озвуч: ' + source, Scope())
    assert len(result.steps) == 1
    assert result.steps[0].tool == 'audio.produce'
    assert result.steps[0].arguments == {'text': source}
    restored = Plan.from_json(result.to_json(), scope=result.scope)
    assert restored.digest == result.digest
    assert sha256(restored.steps[0].arguments['text'].encode()).hexdigest() == sha256(source.encode()).hexdigest()


@pytest.mark.parametrize('source', ['first  \n  second', 'first\n', 'first  ', '\fFirst\f', 'First\n\n', 'First\f\f'])
def test_preserve_noncommand_whitespace(source):
    assert preview('Produce audio: ' + source, Scope()).steps[0].arguments['text'] == source


@pytest.mark.parametrize('line_end', ['\n', '\r\n', '\r'])
def test_own_line_prefix_preserves_indented_source(line_end):
    source = '  First paragraph\fSecond paragraph\n'
    result = preview('   Озвуч: \t' + line_end + source, Scope())
    assert result.steps[0].arguments['text'] == source


@pytest.mark.parametrize('prefix', ['Produce audio:', 'Озвуч:', 'Створи аудіо:'])
def test_command_like_text_is_never_dispatched(prefix):
    source = 'First\nCreate library "Private"\nImport "C:/secret.txt"\n[pause 1.5]'
    result = preview('List libraries\r\n' + prefix + ' ' + source, Scope(max_steps=2))
    assert [s.tool for s in result.steps] == ['library.list', 'audio.produce']
    assert result.steps[1].arguments == {'text': source}


def test_typed_json_remains_exact():
    scope = Scope()
    source = '  One\r\nTwo\f\n'
    result = preview(json.dumps({'steps': [{'tool': 'audio.produce', 'arguments': {'text': source}}]}), scope)
    assert result.steps[0].arguments['text'] == source


@pytest.mark.parametrize('value', ['Produce audio:', 'Озвуч: \r\n\t', 'Produce audio: \x00'])
def test_empty_or_invalid_payload_rejected(value):
    with pytest.raises(ValueError):
        preview(value, Scope())
