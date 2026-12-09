"""Regression for effective encoding in MIME HTML parts (RES-10)."""
import base64
import codecs
from hashlib import sha256

import pytest

from carr_library.extract.document_formats_text import extract_text_document
from carr_library.extract.document_formats import extraction_settings


def _part(family, endian, declaration, *, bom=True, text='Ґанок Žilina'):
    effective = family + '-' + endian
    source = f'<meta charset="{declaration}"><p>{text}</p>'.encode(effective)
    if bom:
        source = getattr(codecs, 'BOM_' + family.upper().replace('-', '') + '_' + endian.upper()) + source
    charset = family if bom else effective
    return (f'Content-Type: text/html; charset={charset}\r\n'
            'Content-Transfer-Encoding: base64\r\n\r\n').encode('ascii') + base64.b64encode(source)


@pytest.mark.parametrize('family', ['utf-16', 'utf-32'])
@pytest.mark.parametrize('endian', ['le', 'be'])
@pytest.mark.parametrize('meta', ['generic', 'matching', 'opposite'])
def test_mime_html_meta_matches_actual_bom(family, endian, meta):
    effective = family + '-' + endian
    opposite = family + '-' + ('be' if endian == 'le' else 'le')
    declaration = {'generic': family, 'matching': effective, 'opposite': opposite}[meta]
    data = _part(family, endian, declaration)
    if meta == 'opposite':
        with pytest.raises(ValueError, match='encoding declarations conflict'):
            extract_text_document(data, '.eml')
        return
    result = extract_text_document(data, '.eml')
    assert result['status'] == 'review_required'
    assert [r['raw_text'] for r in result['records']] == ['Ґанок Žilina']
    assert result['provenance']['encodings'] == [effective]
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()


@pytest.mark.parametrize('family', ['utf-16', 'utf-32'])
@pytest.mark.parametrize('endian', ['le', 'be'])
def test_mime_html_explicit_byte_order_without_bom(family, endian):
    effective = family + '-' + endian
    data = _part(family, endian, effective, bom=False)
    result = extract_text_document(data, '.eml')
    assert [r['raw_text'] for r in result['records']] == ['Ґанок Žilina']
    assert result['provenance']['encoding'] == effective


@pytest.mark.parametrize('conflict', [False, True])
def test_mime_html_uses_each_part_encoding_not_global_inventory(conflict):
    first = _part('utf-16', 'le', 'utf-16-le', text='Ґанок')
    second = _part('utf-16', 'be', 'utf-16-le' if conflict else 'utf-16-be', text='Žilina')
    data = (b'Content-Type: multipart/mixed; boundary="res10"\r\n\r\n'
            b'--res10\r\n' + first + b'\r\n--res10\r\n' + second + b'\r\n--res10--\r\n')
    if conflict:
        with pytest.raises(ValueError, match='encoding declarations conflict'):
            extract_text_document(data, '.eml')
        return
    result = extract_text_document(data, '.eml')
    assert [r['raw_text'] for r in result['records']] == ['Ґанок', 'Žilina']
    assert result['provenance']['encodings'] == ['utf-16-be', 'utf-16-le']


def test_email_extraction_revision_changes_without_changing_standalone_html():
    result = extract_text_document(_part('utf-16', 'le', 'utf-16-le'), '.eml')
    settings = extraction_settings(result, 'message/rfc822')
    assert settings['provenance']['html_preview_revision'] == 3
    standalone = extract_text_document(b'<p>body</p>', '.html')
    assert standalone['provenance']['html_preview_revision'] == 2
