"""A tracked table-cell revision cannot masquerade as an ordinary DOCX preview."""
from hashlib import sha256
from io import BytesIO

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn


from carr_library.catalog.office_archive import validate_office
from carr_library.extract.docx_ordered import extract_docx


def document(marker=None):
    doc = Document()
    doc.add_paragraph('Початок: ґанок, ďakujem.')
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = 'Незмінена клітинка'
    cell = table.cell(0, 1)
    cell.text = 'Клітинка з іншої ревізії'
    if marker:
        element = OxmlElement('w:' + marker)
        element.set(qn('w:id'), '42')
        element.set(qn('w:author'), 'Synthetic reviewer')
        element.set(qn('w:date'), '2025-01-01T00:00:00Z')
        if marker == 'cellMerge':
            element.set(qn('w:vMerge'), 'rest')
            element.set(qn('w:vMergeOrig'), 'cont')
        cell._tc.get_or_add_tcPr().append(element)
    doc.add_paragraph('End: quotation.')
    result = BytesIO()
    doc.save(result)
    return result.getvalue()


@pytest.mark.parametrize('marker', ['cellIns', 'cellDel', 'cellMerge'])
def test_tracked_cells_require_review(tmp_path, marker):
    root = tmp_path / 'Ревізії Ľ'
    root.mkdir()
    path = root / (marker + '.docx')
    data = document(marker)
    path.write_bytes(data)
    before = sha256(data).hexdigest()
    # The physical container is valid; the revision is the reason for refusal.
    assert validate_office(path.read_bytes(), '.docx').endswith('wordprocessingml.document')
    with pytest.raises(ValueError, match='unsupported body structure requires review'):
        extract_docx(path.read_bytes())
    assert sha256(path.read_bytes()).hexdigest() == before


def test_ordinary_table_keeps_exact_logical_locators_and_unicode(tmp_path):
    path = tmp_path / 'ґанок-ďakujem.docx'
    data = document()
    path.write_bytes(data)
    result = extract_docx(path.read_bytes())
    assert result['status'] == 'review_required'
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()
    expected = [([1], 'Початок: ґанок, ďakujem.'),
                ([2, 1, 1, 1], 'Незмінена клітинка'),
                ([2, 1, 2, 1], 'Клітинка з іншої ревізії'),
                ([3], 'End: quotation.')]
    assert [(row['logical_locator'], row['raw_text']) for row in result['records']] == expected
    for row in result['records']:
        assert row['physical_index'] is None
        assert row['printed_label'] is None
        assert row['printed_label_verified'] is False
        assert row['text_sha256'] == sha256(row['raw_text'].encode()).hexdigest()
    assert path.read_bytes() == data


def test_corrupt_container_remains_rejected():
    with pytest.raises(ValueError):
        extract_docx(document()[:-20])
