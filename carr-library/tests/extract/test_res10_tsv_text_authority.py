"""Reject ignored TSV payloads; preserve valid hierarchy and native text."""
import pytest
from carr_library.extract.page_ocr import _matching_ocr_blocks, _TSV_FIELDS


def _row(level, text='', *, ordinal=1):
    return '\t'.join(map(str, (level, 1, int(level >= 2), int(level >= 3),
                              int(level >= 4), ordinal if level == 5 else 0,
                              10, 20, 30, 40, 95 if level == 5 else -1, text)))


def _tsv(*rows):
    return '\t'.join(_TSV_FIELDS) + '\n' + '\n'.join(rows) + '\n'


@pytest.mark.parametrize('level', [1, 2, 3, 4])
@pytest.mark.parametrize('payload', ['omitted evidence', ' '])
def test_structural_rows_cannot_hide_text(level, payload):
    with pytest.raises(ValueError, match='structural row'):
        _matching_ocr_blocks(_tsv(_row(level, payload), _row(5, 'Ґанок')),
                             (100, 100), 'Ґанок')


@pytest.mark.parametrize('raw,rows', [
    ('', [_row(5)]),
    ('Ґанок', [_row(5, 'Ґанок'), _row(5, '', ordinal=2)]),
    ('Ґанок', [_row(5, 'Ґанок'), _row(5)]),
])
def test_empty_word_is_not_silently_discarded(raw, rows):
    with pytest.raises(ValueError, match='invalid OCR layout word'):
        _matching_ocr_blocks(_tsv(*rows), (100, 100), raw)


def test_valid_structural_rows_and_unicode_word():
    blocks = _matching_ocr_blocks(_tsv(*[_row(i) for i in range(1, 5)],
                                       _row(5, 'Ґанок')), (100, 100), 'Ґанок\n')
    assert len(blocks) == 1 and blocks[0]['text'] == 'Ґанок'
    assert blocks[0]['bbox'] == (10, 20, 30, 40)


def test_valid_empty_page_has_no_word_rows():
    assert _matching_ocr_blocks(_tsv(_row(1)), (100, 100), '') == []
