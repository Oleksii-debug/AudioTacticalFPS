"""Malformed cells must not vanish from the rectangular DOCX preview."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn


from carr_library.extract.docx_ordered import extract_docx


def make_document(variant):
    doc = Document()
    doc.add_paragraph('Перед: ґанок')
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = 'ľščť'
    table.cell(0, 1).text = ''
    table.cell(1, 0).text = 'Їжак'
    table.cell(1, 1).text = 'End'
    cell = table.cell(0, 1)
    if variant in ('missing_paragraph', 'only_properties', 'only_empty_wrapper'):
        for p in cell.paragraphs:
            cell._tc.remove(p._p)
        if variant == 'missing_paragraph':
            for child in list(cell._tc):
                cell._tc.remove(child)
        elif variant == 'only_empty_wrapper':
            cell._tc.append(OxmlElement('w:proofErr'))
    elif variant in ('duplicate_properties', 'conflicting_properties'):
        first = cell._tc.get_or_add_tcPr()
        duplicate = deepcopy(first)
        if variant == 'conflicting_properties':
            width = duplicate.find(qn('w:tcW'))
            width.set(qn('w:w'), '1')
        first.addnext(duplicate)
    elif variant == 'two_paragraphs':
        cell.add_paragraph('Друга')
    elif variant == 'without_properties':
        cell._tc.remove(cell._tc.tcPr)
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()


@pytest.mark.parametrize('variant', [
    'missing_paragraph', 'only_properties', 'only_empty_wrapper',
    'duplicate_properties', 'conflicting_properties',
])
def test_malformed_cell_requires_review(tmp_path, variant):
    data = make_document(variant)
    path = tmp_path / 'Ревізія_ľščť.docx'
    path.write_bytes(data)
    with pytest.raises(ValueError, match='nonrectangular table requires review'):
        extract_docx(path.read_bytes())
    assert path.read_bytes() == data


@pytest.mark.parametrize('variant', ['normal', 'two_paragraphs', 'without_properties'])
def test_valid_blank_cell_has_own_locator(tmp_path, variant):
    data = make_document(variant)
    path = tmp_path / 'Ревізія_ґ.docx'
    path.write_bytes(data)
    result = extract_docx(path.read_bytes())
    expected = [([1], 'Перед: ґанок'), ([2, 1, 1, 1], 'ľščť'),
                ([2, 1, 2, 1], '')]
    if variant == 'two_paragraphs':
        expected.append(([2, 1, 2, 2], 'Друга'))
    expected.extend([([2, 2, 1, 1], 'Їжак'), ([2, 2, 2, 1], 'End')])
    assert [(r['logical_locator'], r['raw_text']) for r in result['records']] == expected
    assert result['status'] == 'review_required'
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()
    for r in result['records']:
        assert r['text_sha256'] == sha256(r['raw_text'].encode('utf-8')).hexdigest()
        assert r['physical_index'] is None
        assert r['printed_label'] is None
        assert r['printed_label_verified'] is False
    assert path.read_bytes() == data
