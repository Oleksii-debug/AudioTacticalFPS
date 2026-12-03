"""Prevent accepted DOCX previews from silently dropping dynamic body content."""
from hashlib import sha256
from io import BytesIO

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import pytest

from carr_library.extract.docx_ordered import extract_docx


def snapshot(doc):
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


@pytest.mark.parametrize('tag', ['w:pgNum', 'w:dayShort', 'w:dayLong',
    'w:monthShort', 'w:monthLong', 'w:yearShort', 'w:yearLong'])
@pytest.mark.parametrize('location', ['body', 'cell'])
def test_dynamic_run_content_requires_review(tag, location):
    doc = Document()
    p = (doc.add_paragraph() if location == 'body' else
         doc.add_table(rows=1, cols=1).cell(0, 0).paragraphs[0])
    p.add_run('Сторінка / dátum: ')
    p.add_run()._r.append(OxmlElement(tag))
    p.add_run(' — продовження.')
    with pytest.raises(ValueError, match='unsupported body structure'):
        extract_docx(snapshot(doc))


@pytest.mark.parametrize('tag', ['w:contentPart', 'w:subDoc'])
def test_linked_body_content_requires_review(tag):
    doc = Document()
    p = doc.add_paragraph('Before ')
    ref = OxmlElement(tag)
    # The preview must not silently discard even an unresolved reference.
    ref.set(qn('r:id'), 'rIdUnresolved')
    p._p.append(ref)
    p.add_run('after')
    with pytest.raises(ValueError, match='unsupported body structure'):
        extract_docx(snapshot(doc))


def test_unicode_body_and_table_keep_order_hashes_and_unknown_pages(tmp_path):
    doc = Document()
    texts = ['Ґанок, їжак, єдність.', 'Príliš žltý kôň.', 'English\ttext\nnext']
    doc.add_paragraph(texts[0])
    doc.add_table(rows=1, cols=1).cell(0, 0).text = texts[1]
    doc.add_paragraph(texts[2])
    path = tmp_path / 'Ревізія — č.docx'
    original = snapshot(doc)
    path.write_bytes(original)
    result = extract_docx(path.read_bytes())
    assert result['status'] == 'review_required'
    assert result['provenance']['asset_sha256'] == sha256(original).hexdigest()
    assert [r['raw_text'] for r in result['records']] == texts
    assert [r['logical_locator'] for r in result['records']] == [[1], [2, 1, 1, 1], [3]]
    for r, text in zip(result['records'], texts):
        assert r['text_sha256'] == sha256(text.encode('utf-8')).hexdigest()
        assert r['physical_index'] is None and r['printed_label'] is None
        assert r['printed_label_verified'] is False
    assert path.read_bytes() == original
