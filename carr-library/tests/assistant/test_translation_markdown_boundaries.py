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


@pytest.mark.parametrize('ending', ['\n', '\r', '\r\n'])
@pytest.mark.parametrize('markdown', [False, True])
@pytest.mark.parametrize('tail', ['', '  ', '\t'])
def test_terminal_line_ending_is_literal_in_new_paragraph_capture(ending, markdown, tail):
    value = 'Olena 17.' + tail + ending + ending + 'Олена 17.' + ending
    rows, outgoing = selected(value, markdown=markdown)
    assert outgoing == ['Olena 17.' + tail, 'Олена 17.']
    assert ''.join(row['text'] for row in rows if row['kind'] == 'literal') == ending * 3


@pytest.mark.parametrize('ending', ['\v', '\f', '\x1c', '\x1d', '\x1e', '\x85', '\u2028', '\u2029'])
def test_plain_unicode_terminal_line_ending_is_literal(ending):
    value = 'Olena 17.' + ending
    rows, outgoing = selected(value, markdown=False)
    assert outgoing == ['Olena 17.']
    assert rows[-1]['kind'] == 'literal' and rows[-1]['text'] == ending


@pytest.mark.parametrize('ending', ['\n', '\r', '\r\n'])
def test_legacy_persisted_structure_keeps_its_original_chunk_numbering(ending):
    from carr_library.assistant.translation_structure import source_text, section_results
    from carr_library.assistant.translation_state import text_hash
    # A pre-fix saved structure may include the newline within its
    # paragraph. Its accepted receipts are never split or rewritten.
    source = 'Olena 17.' + ending
    old = capture_text('Olena 17.')
    old['documents'][0]['sections'][0]['text'] = source
    assert source_text(old) == source
    assert parts_and_mask(source, old) == ((source,), (True,))
    translated = 'Олена 17.' + ending
    receipt = dict(index=0, source_sha256=text_hash(source), text=translated,
                   translation_sha256=text_hash(translated), detected_source=None,
                   operation_id='legacy_0', request_hash='1'*64, response_sha256='2'*64)
    assert section_results(old, [receipt])[0]['sections'][0]['translated'] == translated
