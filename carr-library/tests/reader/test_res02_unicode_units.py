"""Exact navigation offsets for retained mixed newline and quotation formats."""
import pytest
from carr_library.reader.live_speech import select_range


@pytest.mark.parametrize('separator', ['\r', '\r\n', '\x85', '\u2028', '\u2029'])
@pytest.mark.parametrize('mode', ['line', 'sentence'])
def test_line_and_sentence_breaks_are_not_spoken_as_part_of_a_unit(separator, mode):
    first, second = 'За́мок 42', 'English 17'
    text = first + separator + second
    span = select_range(text, mode, cursor=1)
    assert (span.start, span.end) == (0, len(first))
    span = select_range(text, mode, cursor=len(first)+len(separator))
    assert text[span.start:span.end] == second


@pytest.mark.parametrize('separator', ['\r\r', '\r\n\r\n', '\x85\x85', '\u2028\u2028', '\u2029'])
def test_paragraph_boundaries_keep_original_offsets(separator):
    first, second = 'Ма́ти 42', 'English 17'
    text = first + separator + second
    span = select_range(text, 'paragraph', cursor=1)
    assert (span.start, span.end) == (0, len(first))
    span = select_range(text, 'paragraph', cursor=len(text))
    assert text[span.start:span.end] == separator + second


def test_single_crlf_does_not_create_paragraph():
    text = 'First\r\nSecond'
    span = select_range(text, 'paragraph', cursor=1)
    assert (span.start, span.end) == (0, len(text))


@pytest.mark.parametrize('text,mode,expected', [
    ('First\n  \nSecond', 'line', 'Second'),
    ('First\n  \nSecond', 'sentence', 'Second'),
    ('First\n\n\n\nSecond', 'paragraph', '\n\n\n\nSecond'),
])
def test_blank_navigation_advances_to_readable_unit(text, mode, expected):
    span = select_range(text, mode, cursor=6)
    assert text[span.start:span.end] == expected


def test_streamed_unicode_paragraphs_preserve_complete_mixed_separators():
    text = 'First\u2029Second\x85 \t\x85\x85Third\r\nFourth\u2029Fifth'
    expected = ['First', '\u2029Second', '\x85 \t\x85\x85Third\r\nFourth', '\u2029Fifth']
    cursor = 0
    for part in expected:
        span = select_range(text, 'paragraph', cursor=cursor)
        assert span.start == cursor
        assert text[span.start:span.end] == part
        cursor = span.end
    assert cursor == len(text)
    assert ''.join(expected) == text


@pytest.mark.parametrize('text,expected', [
    ('«За́мок!» Next.', '«За́мок!»'),
    ('“First?” Next.', '“First?”'),
    ('「第一句。」第二句！', '「第一句。」'),
])
def test_sentence_keeps_closing_quote(text, expected):
    span = select_range(text, 'sentence', cursor=1)
    assert text[span.start:span.end] == expected


TEXT = 'Перший рядок. Друге речення!\nAnother line\n\nLast paragraph.'
@pytest.mark.parametrize('mode,cursor,selected,expected', [
    ('page', 0, None, TEXT), ('cursor', 14, None, TEXT[14:]),
    ('selection', 0, (0, 6), TEXT[:6]), ('word', 8, None, 'рядок.'),
    ('line', 18, None, TEXT.splitlines()[0]),
    ('sentence', 16, None, ' Друге речення!'),
    ('sentence', 30, None, 'Another line'),
    ('paragraph', 30, None, TEXT[:TEXT.index('\n\n')]),
    ('paragraph', len(TEXT), None, '\n\nLast paragraph.'),
])
def test_existing_exact_slices(mode, cursor, selected, expected):
    span = select_range(TEXT, mode, cursor=cursor, selection=selected)
    assert TEXT[span.start:span.end] == expected
