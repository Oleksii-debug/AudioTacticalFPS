"""Exact Markdown boundary regressions: no model or network needed."""
import pytest
from carr_library.assistant.translation_structure import capture_text, parts_and_mask


def selected(value, *, markdown=True):
    document = capture_text(value, markdown=markdown)
    parts, mask = parts_and_mask(value, document)
    assert ''.join(parts) == value
    return document['documents'][0]['sections'], [
        part for part, send in zip(parts, mask) if send]


@pytest.mark.parametrize('suffix', ['\u00a0', '\u2003', '\v', '\f', '\u2028', '\u2029', '\x85'])
def test_non_markdown_whitespace_does_not_close_fence(suffix):
    marker = chr(96) * 3
    value = marker + 'python\n' + marker + suffix + '\nDO_NOT_SEND(42)\n' + marker + '\nTranslate me.'
    rows, outgoing = selected(value)
    assert outgoing == ['Translate me.']
    assert any('DO_NOT_SEND' in row['text'] and row['kind'] == 'literal' for row in rows)


@pytest.mark.parametrize('ending', ['\r', '\n', '\r\n'])
def test_real_fence(ending):
    value = ending.join(['  ~~~~python', '~~~', 'code', '  ~~~~ \t', 'Translate me.'])
    assert selected(value)[1] == ['Translate me.']


@pytest.mark.parametrize('indent', [1, 2, 3])
def test_indented_heading(indent):
    value = ' ' * indent + '## Олена 42 ##\r\n'
    rows, outgoing = selected(value)
    assert outgoing == ['Олена 42']
    assert [(row['level'], row['text']) for row in rows if row['kind'] != 'literal'] == [(2, 'Олена 42')]


def test_invalid_opener():
    value = chr(96) * 3 + 'invalid' + chr(96) + 'info\nOrdinary text.'
    assert selected(value)[1] == [value]


def test_empty_heading():
    assert selected('# ###\nText.')[1] == ['Text.']


@pytest.mark.parametrize('value', ['##\nText.', '   ####\r\nText.', '#\nText.'])
def test_bare_heading(value):
    assert selected(value)[1] == ['Text.']


def test_cancellation():
    with pytest.raises(InterruptedError):
        capture_text('Hello', markdown=True, cancelled=lambda: True)


def test_plain_mode():
    marker = chr(96) * 3
    value = marker + 'python\nOrdinary text.\n' + marker
    assert selected(value, markdown=False)[1] == [value]
