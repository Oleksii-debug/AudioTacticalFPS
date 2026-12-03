"""Rectangular DOCX previews must have unambiguous logical column locators."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from carr_library.extract.docx_ordered import extract_docx


def document(variant):
    doc = Document()
    doc.add_paragraph('Перед таблицею')
    table = doc.add_table(rows=2, cols=2)
    for i, texts in enumerate((('ґанок', 'ľščť'), ('їжак', 'quotation'))):
        for j, text in enumerate(texts):
            table.cell(i, j).text = text
    row = table.rows[0]._tr
    grid = table._tbl.tblGrid
    if variant == 'short':
        row.remove(row.tc_lst[-1])
    elif variant == 'long':
        row.append(deepcopy(row.tc_lst[-1]))
    elif variant == 'empty_grid':
        for col in list(grid):
            grid.remove(col)
    elif variant == 'missing_grid':
        table._tbl.remove(grid)
    elif variant == 'duplicate_grid':
        grid.addnext(deepcopy(grid))
    elif variant == 'empty_row':
        for cell in list(row.tc_lst):
            row.remove(cell)
    elif variant == 'empty_table':
        for tr in list(table._tbl.tr_lst):
            table._tbl.remove(tr)
    elif variant == 'omitted_column':
        row.remove(row.tc_lst[-1])
        omitted = OxmlElement('w:gridAfter')
        omitted.set(qn('w:val'), '1')
        row.get_or_add_trPr().append(omitted)
    elif variant in ('duplicate_before', 'duplicate_after', 'duplicate_row_properties',
                     'explicit_zero_offsets'):
        properties = row.get_or_add_trPr()
        name = 'w:gridAfter' if variant == 'duplicate_after' else 'w:gridBefore'
        first = OxmlElement(name)
        first.set(qn('w:val'), '0')
        properties.append(first)
        second = OxmlElement('w:gridAfter' if variant == 'explicit_zero_offsets' else name)
        second.set(qn('w:val'), '0' if variant == 'explicit_zero_offsets' else '1')
        if variant == 'duplicate_row_properties':
            duplicate = OxmlElement('w:trPr')
            properties.addnext(duplicate)
            properties = duplicate
        properties.append(second)
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()


@pytest.mark.parametrize('variant', ['short', 'long', 'empty_grid', 'missing_grid',
                                    'duplicate_grid', 'empty_row', 'empty_table',
                                    'omitted_column', 'duplicate_before', 'duplicate_after',
                                    'duplicate_row_properties'])
def test_ambiguous_grid_requires_review(variant):
    with pytest.raises(ValueError, match='nonrectangular table requires review'):
        extract_docx(document(variant))


@pytest.mark.parametrize('variant', ['normal', 'explicit_zero_offsets'])
def test_rectangular_unicode_preview(tmp_path, variant):
    path = tmp_path / 'Ревізія_ľščť.docx'
    data = document(variant)
    path.write_bytes(data)
    result = extract_docx(path.read_bytes())
    assert result['status'] == 'review_required'
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()
    records = result['records']
    assert [r['logical_locator'] for r in records] == [
        [1], [2, 1, 1, 1], [2, 1, 2, 1], [2, 2, 1, 1], [2, 2, 2, 1]]
    assert [r['raw_text'] for r in records] == [
        'Перед таблицею', 'ґанок', 'ľščť', 'їжак', 'quotation']
    for record in records:
        assert record['text_sha256'] == sha256(record['raw_text'].encode()).hexdigest()
        assert record['physical_index'] is None
        assert not record['printed_label_verified']
    assert path.read_bytes() == data
