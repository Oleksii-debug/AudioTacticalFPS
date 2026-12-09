"""Synthetic DOCX revision and legacy merge admission (no personal material)."""
from hashlib import sha256

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn


from carr_library.extract.docx_ordered import extract_docx


def _document():
    doc = Document()
    paragraph = doc.add_paragraph('Ґанок і ĺ — first')
    run = paragraph.runs[0]
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = 'Český text'
    table.cell(0, 1).text = 'Друга клітинка'
    doc.add_paragraph('Last paragraph')
    return doc, paragraph, run, table


def _snapshot(doc, tmp_path):
    path = tmp_path / 'Ревізія ĺ.docx'
    doc.save(path)
    return path, path.read_bytes()


def _revision(parent, name, prior):
    change = OxmlElement('w:' + name)
    change.set(qn('w:id'), '1')
    change.set(qn('w:author'), 'Synthetic')
    change.append(OxmlElement('w:' + prior))
    parent.append(change)


@pytest.mark.parametrize('name', ['pPrChange', 'rPrChange', 'tblPrChange',
                                  'tblGridChange', 'trPrChange', 'tcPrChange',
                                  'tblPrExChange', 'sectPrChange'])
def test_unresolved_property_revision_requires_review(name, tmp_path):
    doc, paragraph, run, table = _document()
    row = table.rows[0]._tr
    if name == 'tblPrExChange':
        parent = OxmlElement('w:tblPrEx')
        row.insert(0, parent)
    else:
        parent = {
            'pPrChange': lambda: paragraph._p.get_or_add_pPr(),
            'rPrChange': lambda: run._r.get_or_add_rPr(),
            'tblPrChange': lambda: table._tbl.tblPr,
            'tblGridChange': lambda: table._tbl.tblGrid,
            'trPrChange': lambda: row.get_or_add_trPr(),
            'tcPrChange': lambda: table.cell(0, 0)._tc.get_or_add_tcPr(),
            'sectPrChange': lambda: doc.element.body.sectPr,
        }[name]()
    _revision(parent, name, name.removesuffix('Change'))
    path, data = _snapshot(doc, tmp_path)
    with pytest.raises(ValueError, match='unsupported body structure'):
        extract_docx(data)
    assert path.read_bytes() == data


@pytest.mark.parametrize('explicit_continue', [True, False])
def test_legacy_horizontal_merge_requires_review(explicit_continue, tmp_path):
    doc, _, _, table = _document()
    for i, value in enumerate(('restart', 'continue')):
        marker = OxmlElement('w:hMerge')
        if i == 0 or explicit_continue:
            marker.set(qn('w:val'), value)
        table.cell(0, i)._tc.get_or_add_tcPr().append(marker)
    path, data = _snapshot(doc, tmp_path)
    with pytest.raises(ValueError, match='complex table'):
        extract_docx(data)
    assert path.read_bytes() == data


def test_rectangular_untracked_document_retains_exact_locators(tmp_path):
    doc, _, _, _ = _document()
    path, data = _snapshot(doc, tmp_path)
    result = extract_docx(data)
    records = result['records']
    assert result['status'] == 'review_required'
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()
    assert [r['raw_text'] for r in records] == [
        'Ґанок і ĺ — first', 'Český text', 'Друга клітинка', 'Last paragraph']
    assert [r['logical_locator'] for r in records] == [
        [1], [2, 1, 1, 1], [2, 1, 2, 1], [3]]
    for record in records:
        assert record['physical_index'] is None
        assert record['printed_label'] is None
        assert not record['printed_label_verified']
        assert record['text_sha256'] == sha256(record['raw_text'].encode()).hexdigest()
    assert path.read_bytes() == data
