"""Preserve serialized source order across lines; reject contradictory local ordinals."""
from carr_library.extract import page_ocr as module
import pytest


def _wire(keys, *, rtl=False):
    words = ['Ґанок', 'café', 'العربية', 'їжак', 'naïve', 'text'][:len(keys)]
    rows = ['\t'.join(module._TSV_FIELDS)]
    for i, ((block, par, line, ordinal), word) in enumerate(zip(keys, words)):
        x = 200 - 20*i if rtl else 20*i
        rows.append('\t'.join(map(str, (5, 1, block, par, line, ordinal, x, 10, 15, 20, 95, word))))
    return ' '.join(words), '\n'.join(rows)+'\n'


@pytest.mark.parametrize('keys', [
    [(2,1,1,1),(1,1,1,1),(2,1,2,1),(1,1,2,1)],
    [(1,2,1,1),(1,1,1,1),(1,2,2,1),(1,1,2,1)],
    [(1,1,2,1),(1,1,1,2)],
    [(1,1,1,1),(1,1,2,1),(1,1,1,2)],
    [(1,1,1,1),(2,1,1,1),(1,2,1,1)],
    [(1,1,1,2),(1,1,1,4)],
    [(1,1,1,1),(1,2,1,2),(1,1,1,3),(1,2,1,4)],
    [(2,3,4,5)],
    [(1,1,1,1),(1,1,1,2)],
])
@pytest.mark.parametrize('rtl', [False, True])
def test_source_order_and_sparse_ids(keys, rtl):
    raw, tsv = _wire(keys, rtl=rtl)
    blocks = module._matching_ocr_blocks(tsv, (240,100), raw)
    assert [b['text'] for b in blocks] == raw.split()
    assert [b['line'] for b in blocks] == [k[:3] for k in keys]
    assert [b['bbox'][0] for b in blocks] == [200-20*i if rtl else 20*i for i in range(len(keys))]


@pytest.mark.parametrize('keys', [
    [(1,1,1,2),(1,1,1,1)],
    [(1,1,1,3),(2,1,1,1),(1,1,1,2)],
    [(1,1,1,2),(1,2,1,1),(1,1,1,2)],
    [(1,1,1,2),(1,1,2,1),(1,1,1,1)],
    [(1,1,1,1),(1,1,1,1)],
    [(1,1,1,0)],
])
def test_conflicting_local_ordinal_is_rejected(keys):
    raw, tsv = _wire(keys)
    with pytest.raises(ValueError, match='invalid OCR layout word'):
        module._matching_ocr_blocks(tsv, (240,100), raw)


def test_raw_text_mismatch_is_still_rejected():
    raw, tsv = _wire([(2,1,1,1),(1,1,1,1)])
    with pytest.raises(ValueError, match='OCR layout and raw text disagree'):
        module._matching_ocr_blocks(tsv, (240,100), raw+' extra')
