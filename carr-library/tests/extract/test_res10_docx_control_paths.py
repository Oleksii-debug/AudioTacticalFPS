from hashlib import sha256
from io import BytesIO

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.shared import Inches

from carr_library.extract.docx_ordered import extract_docx

CONTROLS = ('w:tab', 'w:ptab', 'w:br', 'w:cr', 'w:noBreakHyphen')


def append(parent, tag):
    element = OxmlElement(tag)
    parent.append(element)
    return element


def snapshot(doc):
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()


@pytest.mark.parametrize('tag', CONTROLS)
@pytest.mark.parametrize('path', ('orphan', 'nested_run', 'wrapped_run'))
def test_omitted_text_control_requires_review(tag, path):
    doc = Document()
    p = doc.add_paragraph('До')
    if path == 'orphan':
        parent = p._p
    elif path == 'nested_run':
        parent = append(p.add_run()._r, 'w:r')
    else:
        parent = append(append(p._p, 'w:unknown'), 'w:r')
    append(parent, tag)
    p.add_run('Після')
    data = snapshot(doc)
    assert Document(BytesIO(data)).paragraphs[0].text == 'ДоПісля'
    with pytest.raises(ValueError, match='unsupported body text path requires review'):
        extract_docx(data)


@pytest.mark.parametrize('path', ('paragraph', 'hyperlink', 'cell'))
def test_supported_controls_preserve_logical_text(path):
    doc = Document()
    p = (doc.add_table(rows=1, cols=1).cell(0, 0).paragraphs[0]
         if path == 'cell' else doc.add_paragraph())
    p.add_run('Ґанок')
    parent = append(append(p._p, 'w:hyperlink'), 'w:r') if path == 'hyperlink' else p.add_run()._r
    for tag in CONTROLS:
        append(parent, tag)
    p.add_run('Ľúbim')
    data = snapshot(doc)
    result = extract_docx(data)
    row, = result['records']
    assert result['status'] == 'review_required'
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()
    assert row['raw_text'] == 'Ґанок\t\t\n\n-Ľúbim'
    assert row['logical_locator'] == ([1, 1, 1, 1] if path == 'cell' else [1])
    assert row['text_sha256'] == sha256(row['raw_text'].encode('utf-8')).hexdigest()
    assert row['physical_index'] is None and row['printed_label'] is None
    assert row['printed_label_verified'] is False


def test_tab_stop_properties_are_not_mistaken_for_run_content():
    doc = Document()
    p = doc.add_paragraph('Ґанок\tĽúbim')
    p.paragraph_format.tab_stops.add_tab_stop(Inches(1))
    cell = doc.add_table(rows=1, cols=1).cell(0, 0).paragraphs[0]
    cell.add_run('Текст\tŔŕ')
    cell.paragraph_format.tab_stops.add_tab_stop(Inches(2))
    data = snapshot(doc)
    result = extract_docx(data)
    assert [(r['logical_locator'], r['raw_text']) for r in result['records']] == [
        ([1], 'Ґанок\tĽúbim'), ([2, 1, 1, 1], 'Текст\tŔŕ')]
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()
