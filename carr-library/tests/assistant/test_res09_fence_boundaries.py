"""Regressions for Markdown fence admission, not a full Markdown parser."""
import pytest
from carr_library.assistant.translation_structure import blocks


def partition(source, *, markdown=True):
    rows = blocks(source, markdown=markdown)
    assert ''.join(row['text'] for row in rows) == source
    return (''.join(row['text'] for row in rows if row['kind'] == 'literal'),
            ''.join(row['text'] for row in rows if row['kind'] != 'literal'))


@pytest.mark.parametrize('width', [3, 4, 8])
@pytest.mark.parametrize('indent', ['', ' ', '   '])
@pytest.mark.parametrize('eol', ['\n', '\r\n', '\r'])
def test_inline_at_line_start_does_not_hide_following_prose(width, indent, eol):
    marker = '`' * width
    code = marker + 'A_B-09' + marker
    source = indent + code + ' Translate this sentence.' + eol + 'Next paragraph.'
    literal, prose = partition(source)
    assert code in literal
    assert 'Translate this sentence.' in prose
    assert 'Next paragraph.' in prose


@pytest.mark.parametrize('suffix', ['\u00a0', '\u2003', '\u2028', '\u2029', '\x85', '\x0b', '\x0c', '\x1c'])
@pytest.mark.parametrize('marker', ['```', '~~~~'])
def test_unicode_whitespace_cannot_close_a_fence(marker, suffix):
    source = marker + '\n' + marker + suffix + '\nSECRET_CODE\n' + marker + '\nTranslate me.'
    literal, prose = partition(source)
    assert 'SECRET_CODE' in literal
    assert 'SECRET_CODE' not in prose
    assert prose == 'Translate me.'


@pytest.mark.parametrize('separator', ['\u2028', '\u2029', '\x85', '\x0b', '\x0c', '\x1c'])
@pytest.mark.parametrize('marker', ['```', '~~~'])
def test_nonphysical_line_separator_cannot_create_closing_fence(marker, separator):
    source = marker + '\ncode' + separator + marker + '\nPRIVATE_CODE\n' + marker + '\nTranslate me.'
    literal, prose = partition(source)
    assert 'PRIVATE_CODE' in literal
    assert 'PRIVATE_CODE' not in prose
    assert prose == 'Translate me.'


@pytest.mark.parametrize('marker,info', [('```', 'python'), ('~~~', 'lang`tag`'), ('````', 'python')])
@pytest.mark.parametrize('eol', ['\n', '\r\n', '\r'])
def test_valid_fence_and_longer_closer(marker, info, eol):
    protected = marker + info + eol + 'A_B-09' + eol + marker + marker[0] + ' \t' + eol
    source = 'Before.' + eol + protected + 'After.'
    literal, prose = partition(source)
    assert (literal, prose) in ((protected, 'Before.' + eol + 'After.'),
                                (eol + protected, 'Before.After.'))


@pytest.mark.parametrize('marker', ['```', '~~~'])
def test_unclosed_fence_preserved_to_end(marker):
    protected = marker + '\nA_B-09\n'
    assert partition('Before.\n' + protected) in ((protected, 'Before.\n'),
                                                    ('\n' + protected, 'Before.'))


def test_plain_text_mode_is_unchanged():
    source = '```A_B-09``` Translate this.\nNext paragraph.'
    assert partition(source, markdown=False) == ('', source)


def test_cancelled_capture_does_not_return_partial_structure():
    calls = iter([False, True])
    with pytest.raises(InterruptedError):
        blocks('Before.\nAfter.', markdown=True, cancelled=lambda: next(calls))
