"""Named references preserve the exact delimiter rather than synthesizing ';'."""
from hashlib import sha256
from html import unescape

import pytest
from carr_library.extract.document_formats_text import extract_text_document


@pytest.mark.parametrize('entity', ['&unknown', '&notit', '&copycat', '&foo-bar', '&foo=',
                                    '&unknown;', '&notit;', '&copycat;', '&amp', '&amp;',
                                    '&CounterClockwiseContourIntegral;'])
@pytest.mark.parametrize('suffix', ['.html', '.htm', '.xhtml', '.eml'])
def test_named_reference_exact_source_delimiter(entity, suffix):
    body = 'Ґрунт ' + entity + ' Žilina'
    data = ('<p>' + body + '</p>').encode()
    if suffix == '.eml':
        data = b'Content-Type: text/html; charset=utf-8\r\nContent-Transfer-Encoding: 8bit\r\n\r\n' + data
    result = extract_text_document(data, suffix)
    expected = unescape(body)
    assert [r['raw_text'] for r in result['records']] == [expected]
    assert result['records'][0]['text_sha256'] == sha256(expected.encode()).hexdigest()
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()
    assert result['status'] == 'review_required'


def test_reference_position_across_lines_and_feed_boundaries(monkeypatch):
    from carr_library.extract import document_formats_text as formats
    monkeypatch.setattr(formats, '_CHUNK', 7)
    body = 'Ґ &notit\r\n' + '\n' * 2050 + 'Ž &foo;\r&copycat &unknown'
    result = extract_text_document(('<p>' + body + '</p>').encode(), '.html')
    assert ''.join(r['raw_text'] for r in result['records']) == unescape(body)


def test_title_preserves_unknown_reference_delimiter():
    result = extract_text_document(b'<html><head><title>A &unknown B &notit</title></head><body><p>Visible</p></body></html>', '.html')
    assert result['metadata']['title'] == 'A &unknown B \u00acit'
    assert [r['raw_text'] for r in result['records']] == ['Visible']


def test_literal_markdown_unchanged():
    data = b'A &unknown B &notit'
    result = extract_text_document(data, '.md')
    assert result['records'][0]['raw_text'] == data.decode()
    assert 'html_named_reference_revision' not in result['provenance']


@pytest.mark.parametrize('suffix', ['.html', '.htm', '.xhtml', '.eml'])
def test_named_reference_contract_revision(suffix):
    data = b'<p>A &unknown B</p>'
    if suffix == '.eml':
        data = b'Content-Type: text/html; charset=utf-8\r\n\r\n' + data
    assert extract_text_document(data, suffix)['provenance']['html_named_reference_revision'] == 1
