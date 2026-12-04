"""The main document has exactly one body and no omitted literal root text."""
from io import BytesIO

import pytest
from docx import Document
from docx.oxml import OxmlElement

from carr_library.catalog.office_archive import validate_office
from carr_library.extract.docx_ordered import extract_docx


@pytest.mark.parametrize('variant', ['second_body', 'root_paragraph', 'nested_body', 'empty_second_body'])
def test_ambiguous_document_root_requires_review(variant):
    doc = Document()
    doc.add_paragraph('Основний текст')
    paragraph = OxmlElement('w:p')
    run = OxmlElement('w:r')
    text = OxmlElement('w:t')
    text.text = 'Загублений текст'
    run.append(text)
    paragraph.append(run)
    if variant == 'root_paragraph':
        doc.element.append(paragraph)
    else:
        body = OxmlElement('w:body')
        if variant != 'empty_second_body':
            body.append(paragraph)
        if variant == 'nested_body':
            wrapper = OxmlElement('w:unknown')
            wrapper.append(body)
            doc.element.append(wrapper)
        else:
            doc.element.append(body)
    stream = BytesIO()
    doc.save(stream)
    data = stream.getvalue()
    assert validate_office(data, '.docx').endswith('wordprocessingml.document')
    with pytest.raises(ValueError, match='unsupported body (text path|structure) requires review'):
        extract_docx(data)
