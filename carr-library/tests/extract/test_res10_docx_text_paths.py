from hashlib import sha256
from io import BytesIO

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT

from carr_library.extract.docx_ordered import extract_docx


def _append(parent, name, text=None):
    element = OxmlElement(name)
    if text is not None:
        element.text = text
    parent.append(element)
    return element


def _literal(parent):
    _append(_append(parent, 'w:r'), 'w:t', 'Прихований ґ ĺ')


def _snapshot(doc):
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()


@pytest.mark.parametrize('case', [
    'nested_hyperlink', 'run_wrapper', 'paragraph_wrapper', 'cell_wrapper',
    'orphan_text', 'nested_run', 'instrText', 'delInstrText', 'delText',
])
def test_omitted_body_text_requires_review(case):
    doc = Document()
    p = doc.add_paragraph('До')
    if case == 'nested_hyperlink':
        h = _append(p._p, 'w:hyperlink')
        _literal(_append(h, 'w:hyperlink'))
    elif case == 'run_wrapper':
        _literal(_append(p._p, 'w:unknown'))
    elif case == 'paragraph_wrapper':
        wrapper = _append(doc.element.body, 'w:unknown')
        _literal(_append(wrapper, 'w:p'))
    elif case == 'cell_wrapper':
        cell = doc.add_table(rows=1, cols=1).cell(0, 0)
        cell.paragraphs[0].add_run('Видимий')
        _literal(_append(_append(cell._tc, 'w:unknown'), 'w:p'))
    elif case == 'orphan_text':
        _append(p._p, 'w:t', 'Прихований ґ ĺ')
    elif case == 'nested_run':
        _literal(p.add_run()._r)
    else:
        _append(p.add_run()._r, 'w:' + case, 'Прихований ґ ĺ')
    p.add_run('Після')
    with pytest.raises(ValueError, match='unsupported body (text path|structure) requires review'):
        extract_docx(_snapshot(doc))


def test_supported_hyperlink_and_unicode_table_preserve_text_and_locators(tmp_path):
    doc = Document()
    p = doc.add_paragraph('Ґанок ')
    h = _append(p._p, 'w:hyperlink')
    h.set(qn('r:id'), doc.part.relate_to('https://example.invalid/', RT.HYPERLINK, is_external=True))
    _append(_append(h, 'w:r'), 'w:t', 'Ľúbim')
    p.add_run('\tпісля')
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = 'Їжак'
    table.cell(0, 1).text = 'Ŕŕ'
    path = tmp_path / 'Ревізія Ґ ĺ.docx'
    path.write_bytes(_snapshot(doc))
    data = path.read_bytes()
    result = extract_docx(data)
    assert result['status'] == 'review_required'
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()
    assert [(r['logical_locator'], r['raw_text']) for r in result['records']] == [
        ([1], 'Ґанок Ľúbim\tпісля'), ([2, 1, 1, 1], 'Їжак'), ([2, 1, 2, 1], 'Ŕŕ'),
    ]
    for r in result['records']:
        assert r['text_sha256'] == sha256(r['raw_text'].encode('utf-8')).hexdigest()
        assert r['physical_index'] is None and r['printed_label'] is None
        assert r['printed_label_verified'] is False
