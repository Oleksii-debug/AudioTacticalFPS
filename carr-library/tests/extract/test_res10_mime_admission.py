"""MIME admission must not silently lose text or select ambiguous related roots."""
from hashlib import sha256

import pytest

from carr_library.extract.document_formats_text import extract_text_document


@pytest.mark.parametrize('content_type', [b'text/plain', b'text/html'])
@pytest.mark.parametrize('charset', [b'charset=""', b"charset*=utf-8''%D2%91"])
@pytest.mark.parametrize('transfer', [b'7bit', b'8bit'])
def test_invalid_explicit_charset_never_defaults(content_type, charset, transfer):
    data = (b'Content-Type: ' + content_type + b'; ' + charset + b'\r\n'
            b'Content-Transfer-Encoding: ' + transfer + b'\r\n\r\nBody')
    with pytest.raises(ValueError, match='character encoding|structural headers'):
        extract_text_document(data, '.eml')


@pytest.mark.parametrize('header', [
    b'Content-Type: text/plain; charset*="utf-8\'\'"',
    b'Content-Type: text/plain; charset*="utf-8\'en\'"',
    b'Content-Type: text/plain; x*="utf-8\'\'"',
    b'Content-Disposition: inline; filename*="utf-8\'\'"',
])
def test_malformed_extended_parameter_is_controlled_input_error(header):
    with pytest.raises(ValueError):
        extract_text_document(header + b'\r\n\r\nBody', '.eml')


@pytest.mark.parametrize('header,body,expected,defaulted', [
    (b'', b'Body', 'ascii', True),
    (b'Content-Type: text/plain\r\nContent-Transfer-Encoding: 8bit\r\n',
     'Ґрунт'.encode(), 'utf-8', True),
    (b'Content-Type: text/plain; charset=UTF-8\r\nContent-Transfer-Encoding: 8bit\r\n',
     'Ґрунт'.encode(), 'utf-8', False),
    (b"Content-Type: text/plain; charset*=utf-8''UTF-8\r\nContent-Transfer-Encoding: 8bit\r\n",
     'Ґрунт'.encode(), 'utf-8', False),
    (b'Content-Type: text/plain; charset=windows-1251\r\nContent-Transfer-Encoding: 8bit\r\n',
     'Ґрунт'.encode('cp1251'), 'cp1251', False),
])
def test_valid_charset_retains_source_and_locator(header, body, expected, defaulted):
    data = header + b'\r\n' + body
    result = extract_text_document(data, '.eml')
    assert result['provenance']['encoding'] == expected
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()
    assert ('email_charset_default_used' in result['warnings']) is defaulted
    record, = result['records']
    assert record['logical_locator'] == [1, 1]
    assert record['raw_text'] == body.decode(expected)
    assert record['text_sha256'] == sha256(record['raw_text'].encode()).hexdigest()
    assert record['printed_label_verified'] is False
    assert result['provenance']['mime_charset_admission_revision'] == 1


HEADER = (b'Content-Type: text/plain; charset=utf-8\r\n'
          b'Content-Transfer-Encoding: quoted-printable\r\n\r\n')


@pytest.mark.parametrize('payload', [b'abc=\rDEF', b'abc=\rDEF\nGHI',
                                     b'abc=\r', b'abc=\r\r\nDEF'])
def test_qp_bare_cr_rejected(payload):
    with pytest.raises(ValueError, match='quoted-printable'):
        extract_text_document(HEADER + payload, '.eml')


@pytest.mark.parametrize('payload,expected', [
    (b'abc=\r\nDEF', 'abcDEF'), (b'abc=\nDEF', 'abcDEF'),
    (b'abc=0DDEF', 'abc\rDEF'), (b'=D2=90=D2=91=20=C5=BD', 'Ґґ Ž'),
])
def test_valid_qp_preserves_body(payload, expected):
    data = HEADER + payload
    result = extract_text_document(data, '.eml')
    assert result['status'] == 'review_required'
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()
    assert result['provenance']['mime_preview_revision'] == 1
    assert [row['raw_text'] for row in result['records']] == [expected]
    assert result['records'][0]['text_sha256'] == sha256(expected.encode()).hexdigest()
    assert result['records'][0]['printed_label_verified'] is False


def related(headers):
    return (b'Content-Type: multipart/related; boundary=b; start="<body>"\r\n\r\n'
            b'--b\r\nContent-Type: text/plain; charset=utf-8\r\n' + headers +
            b'\r\nBody\r\n--b--\r\n')


@pytest.mark.parametrize('headers', [
    b'Content-ID: <body>\r\nContent-ID: <other>\r\n',
    b'Content-ID: <body>\r\nContent-ID: <body>\r\n',
])
def test_ambiguous_related_content_id_rejected(headers):
    with pytest.raises(ValueError, match='structural headers'):
        extract_text_document(related(headers), '.eml')


def test_single_related_content_id_retained():
    data = related(b'Content-ID: <body>\r\n')
    result = extract_text_document(data, '.eml')
    assert [row['raw_text'] for row in result['records']] == ['Body']
    assert 'email_related_resources_omitted' in result['warnings']
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()
