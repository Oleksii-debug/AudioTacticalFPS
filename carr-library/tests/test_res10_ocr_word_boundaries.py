"""Word-coordinate evidence must not ignore word boundaries."""
import pytest
from carr_library.extract.page_ocr import _matching_ocr_blocks

HEADER = 'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext'


def tsv(words):
    return '\n'.join([HEADER, *(f'5\t1\t1\t1\t1\t{i}\t{i*20}\t1\t18\t12\t95\t{word}'
                                for i, word in enumerate(words, 1))]) + '\n'


@pytest.mark.parametrize('left,right', [
    ('now','here'), ('a','part'), ('не','має'), ('не','можна'),
    ('ґанок','ґрунт'), ('об’єкт','цитата'), ('päť','kôň'), ('dĺžka','čítanie'),
    ('e\u0301','preuve'), ('漢','字'), ('العلم','نور'), ('á','b́'),
    ('123','456'), ('word,','next'), ('quote','exact'), ('αβ','γδ'),
])
@pytest.mark.parametrize('space', [' ', '\n', '\r\n', '\t', '\u00a0', '\u2003'])
@pytest.mark.parametrize('direction', ['join', 'split', 'shift'])
def test_disagreeing_boundaries_reject_coordinates(left, right, space, direction):
    if direction == 'join':
        words, raw = [left, right], left + right
    elif direction == 'split':
        words, raw = [left + right], left + space + right
    else:
        words, raw = [left, right], left + right[0] + space + right[1:]
        if not right[1:]:
            raw = left + right
    with pytest.raises(ValueError, match='layout and raw text disagree'):
        _matching_ocr_blocks(tsv(words), (1000, 100), raw)


@pytest.mark.parametrize('words', [
    ['now','here'], ['не','має'], ['ґанок','ґрунт'], ['päť','kôň'],
    ['e\u0301','preuve'], ['漢','字'], ['العلم','نور'], ['word,','next'],
    ['a b','c'], ['123','456'], ['á','b́'], ['αβ','γδ'],
])
@pytest.mark.parametrize('space', [' ', '  ', '\n', '\r\n', '\t', '\u00a0', '\u2003', '\f'])
def test_equivalent_whitespace_preserves_coordinates(words, space):
    raw = space + space.join(' '.join(words).split()) + space
    result = _matching_ocr_blocks(tsv(words), (1000, 100), raw)
    assert [item['text'] for item in result] == words
    assert [item['bbox'] for item in result] == [(i*20, 1, 18, 12) for i in range(1,len(words)+1)]


@pytest.mark.parametrize('raw', ['', ' ', '\r\n\f'])
def test_blank_agreement(raw):
    assert _matching_ocr_blocks(tsv([]), (1000, 100), raw) == []
