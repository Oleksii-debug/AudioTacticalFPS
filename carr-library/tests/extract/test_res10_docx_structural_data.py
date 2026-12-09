from io import BytesIO
from hashlib import sha256
import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree
from carr_library.extract.docx_ordered import extract_docx

CONTROLS = ('w:tab', 'w:ptab', 'w:br', 'w:cr', 'w:noBreakHyphen')
CONTAINERS = ('document', 'body', 'paragraph', 'run', 'hyperlink', 'table', 'row', 'cell')
OMITTED = 'Ґанок ĺ ŕ'

def append(parent, tag):
    node = OxmlElement(tag)
    parent.append(node)
    return node

def snapshot(doc):
    out = BytesIO()
    doc.save(out)
    return out.getvalue()

def read_visible(doc):
    return '\n'.join([p.text for p in doc.paragraphs] + [p.text for t in doc.tables for row in t.rows for cell in row.cells for p in cell.paragraphs])

@pytest.mark.parametrize('tag', CONTROLS)
@pytest.mark.parametrize('kind', ('text', 'tail', 'child'))
def test_control_rejects_noncanonical_content(tag, kind):
    doc = Document()
    p = doc.add_paragraph('До')
    node = append(p.add_run()._r, tag)
    if kind == 'text':
        node.text = OMITTED
    elif kind == 'tail':
        comment = etree.Comment('marker')
        node.append(comment)
        comment.tail = OMITTED
    else:
        append(node, 'w:unknown').text = OMITTED
    p.add_run('Після')
    data = snapshot(doc)
    assert OMITTED not in read_visible(Document(BytesIO(data)))
    with pytest.raises(ValueError, match='unsupported body structural character data requires review'):
        extract_docx(data)

@pytest.mark.parametrize('location', CONTAINERS)
@pytest.mark.parametrize('kind', ('text', 'tail'))
def test_container_rejects_unrepresented_characters(location, kind):
    doc = Document()
    p = doc.add_paragraph('До')
    run = p.add_run('Після')._r
    hyperlink = append(p._p, 'w:hyperlink')
    append(append(hyperlink, 'w:r'), 'w:t').text = 'Посилання'
    table = doc.add_table(rows=1, cols=1)
    cell = table.cell(0, 0)
    cell.text = 'Клітинка'
    targets = dict(document=doc.element, body=doc.element.body, paragraph=p._p,
                   run=run, hyperlink=hyperlink, table=table._tbl,
                   row=table.rows[0]._tr, cell=cell._tc)
    target = targets[location]
    if kind == 'text':
        etree._Element.text.__set__(target, OMITTED)
    else:
        target[0].tail = OMITTED
    data = snapshot(doc)
    assert OMITTED not in read_visible(Document(BytesIO(data)))
    with pytest.raises(ValueError, match='unsupported body structural character data requires review'):
        extract_docx(data)

@pytest.mark.parametrize('character', ('\u00a0', '\u2003'))
def test_unicode_space_is_not_xml_indentation(character):
    doc = Document()
    p = doc.add_paragraph('Ґанок')
    etree._Element.text.__set__(p._p, character)
    data = snapshot(doc)
    with pytest.raises(ValueError, match='unsupported body structural character data requires review'):
        extract_docx(data)

@pytest.mark.parametrize('kind', ('comment', 'pi'))
def test_legal_markup_and_indentation_preserve_text(kind):
    doc = Document()
    p = doc.add_paragraph('Ґанок')
    run = p.add_run()._r
    for tag in CONTROLS:
        control = append(run, tag)
        control.text = '\n  '
        marker = etree.Comment('not text') if kind == 'comment' else etree.ProcessingInstruction('x', 'not text')
        control.append(marker)
        marker.tail = '\n  '
    etree._Element.text.__set__(p._p, '\n  ')
    p.add_run('Ľúbim')
    data = snapshot(doc)
    digest = sha256(data).hexdigest()
    result = extract_docx(data)
    row, = result['records']
    expected = 'Ґанок\t\t\n\n-Ľúbim'
    assert row['raw_text'] == expected
    assert row['text_sha256'] == sha256(expected.encode('utf-8')).hexdigest()
    assert row['logical_locator'] == [1]
    assert row['physical_index'] is None and row['printed_label'] is None
    assert row['printed_label_verified'] is False
    assert result['status'] == 'review_required'
    assert result['provenance']['asset_sha256'] == digest
    assert sha256(data).hexdigest() == digest
