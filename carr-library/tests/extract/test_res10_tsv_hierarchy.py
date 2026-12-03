"""Word hierarchy must agree with the serialized reading order."""
import pytest

from carr_library.extract.page_ocr import _TSV_FIELDS, _matching_ocr_blocks


def _tsv(keys):
    return '\t'.join(_TSV_FIELDS) + '\n' + ''.join(
        f'5\t1\t{b}\t{p}\t{line}\t{w}\t{i*20}\t10\t15\t20\t95\tword{i}\n'
        for i, (b, p, line, w) in enumerate(keys, 1))


@pytest.mark.parametrize('keys', [
    [(1,1,1,2),(1,1,1,1)],
    [(1,1,2,1),(1,1,1,2)],
    [(1,2,1,1),(1,1,2,1)],
    [(2,1,1,1),(1,2,1,1)],
    [(1,1,1,1),(1,1,2,1),(1,1,1,2)],
    [(1,1,1,1),(2,1,1,1),(1,2,1,1)],
])
def test_rejects_reversed_hierarchy_despite_matching_text(keys):
    with pytest.raises(ValueError, match='invalid OCR layout word'):
        _matching_ocr_blocks(_tsv(keys), (200,100), ' '.join(
            f'word{i}' for i in range(1,len(keys)+1)))


@pytest.mark.parametrize('keys', [
    [(1,1,1,1),(1,1,1,2)],
    [(1,1,1,1),(1,1,2,1)],
    [(1,1,2,2),(1,2,1,1)],
    [(1,2,2,2),(2,1,1,1)],
    [(1,1,1,2),(1,1,1,4)],
    [(2,3,4,5)],
])
def test_accepts_order_and_gaps(keys):
    assert len(_matching_ocr_blocks(_tsv(keys), (200,100), ' '.join(
        f'word{i}' for i in range(1,len(keys)+1)))) == len(keys)
