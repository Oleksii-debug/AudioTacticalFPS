from hashlib import sha256
from io import BytesIO

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from carr_library.extract.docx_ordered import extract_docx


def append(parent, tag):
    element = OxmlElement(tag)
    parent.append(element)
    return element


def snapshot(doc):
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()


@pytest.mark.parametrize('kind', ('comment', 'pi'))
@pytest.mark.parametrize('placement', ('paragraph', 'hyperlink', 'cell'))
@pytest.mark.parametrize('case', ('middle', 'leading'))
def test_text_leaf_preserves_character_data(kind, placement, case, tmp_path):
    doc = Document()
    p = (doc.add_table(rows=1, cols=1).cell(0, 0).paragraphs[0]
         if placement == 'cell' else doc.add_paragraph())
    p.add_run('До: ')
    parent = append(append(p._p, 'w:hyperlink'), 'w:r') if placement == 'hyperlink' else p.add_run()._r
    leaf = append(parent, 'w:t')
    leaf.set(qn('xml:space'), 'preserve')
    leaf.text = 'Ґ' if case == 'middle' else None
    node = etree.Comment('NOT TEXT') if kind == 'comment' else etree.ProcessingInstruction('x', 'NOT TEXT')
    leaf.append(node)
    node.tail = 'анок Ĺĺ e\u0301 ' if case == 'middle' else 'Ґанок Ĺĺ e\u0301 '
    p.add_run('після')
    data = snapshot(doc)
    path = tmp_path / 'Ревізія Ґ ĺ.docx'
    path.write_bytes(data)
    result = extract_docx(path.read_bytes())
    row, = result['records']
    expected = 'До: Ґанок Ĺĺ e\u0301 після'
    assert row['raw_text'] == expected
    assert row['text_sha256'] == sha256(expected.encode('utf-8')).hexdigest()
    assert row['logical_locator'] == ([1, 1, 1, 1] if placement == 'cell' else [1])
    assert result['status'] == 'review_required'
    assert row['physical_index'] is None and row['printed_label'] is None
    assert row['printed_label_verified'] is False
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()
    assert path.read_bytes() == data


@pytest.mark.parametrize('name', ('w:unknown', 'w:r', 'w:t'))
def test_malformed_nested_element_rejected(name):
    doc = Document()
    p = doc.add_paragraph('Ґанок')
    leaf = append(p.add_run()._r, 'w:t')
    leaf.text = 'До'
    append(leaf, name).text = 'прихований'
    data = snapshot(doc)
    with pytest.raises(ValueError, match='unsupported body text content requires review'):
        extract_docx(data)


def test_plain_and_multiple_markers():
    doc = Document()
    p = doc.add_paragraph('Звичайний ')
    leaf = append(p.add_run()._r, 'w:t')
    leaf.text = 'Ґ'
    c = etree.Comment('not text')
    leaf.append(c)
    c.tail = 'а'
    i = etree.ProcessingInstruction('marker', 'not text')
    leaf.append(i)
    i.tail = 'нок'
    leaf.append(etree.Comment('trailing'))
    data = snapshot(doc)
    result = extract_docx(data)
    assert result['records'][0]['raw_text'] == 'Звичайний Ґанок'
    assert extract_docx(data) == result


def test_consecutive_leaves_are_all_normalized():
    doc = Document()
    p = doc.add_paragraph()
    parent = p.add_run()._r
    for a, b in [('Ґ', 'анок '), ('Ŕ', 'ŕ'), ('', ' ĺ')]:
        leaf = append(parent, 'w:t')
        leaf.set(qn('xml:space'), 'preserve')
        leaf.text = a
        marker = etree.Comment('ignored')
        leaf.append(marker)
        marker.tail = b
    data = snapshot(doc)
    assert extract_docx(data)['records'][0]['raw_text'] == 'Ґанок Ŕŕ ĺ'
