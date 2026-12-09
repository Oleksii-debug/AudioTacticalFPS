"""MIME admission must not silently lose text or select ambiguous related roots."""
from base64 import b64encode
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


def authority_preview(data):
    result = extract_text_document(data, '.eml')
    assert result['status'] == 'review_required'
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()
    for record in result['records']:
        assert record['text_sha256'] == sha256(record['raw_text'].encode()).hexdigest()
        assert record['printed_label_verified'] is False
    return result


@pytest.mark.parametrize('headers', [
    b'Subject: First\r\nSubject: Second\r\n',
    b'Subject: Same\r\nsUbJeCt: Same\r\n',
    b'Subject:\r\nSubject: Other\r\n',
])
def test_duplicate_subject_omits_ambiguous_metadata(headers):
    result = authority_preview(headers + b'\r\nBody')
    assert result['metadata'] == {}
    assert 'email_subject_ambiguous_omitted' in result['warnings']
    assert [r['raw_text'] for r in result['records']] == ['Body']


def test_single_subject_kept():
    result = authority_preview(b'Subject: Research\r\n\r\nBody')
    assert result['metadata'] == {'title': 'Research'}
    assert 'email_subject_ambiguous_omitted' not in result['warnings']
    assert result['provenance']['mime_root_authority_revision'] == 1


def authority_related(params):
    return (b'Content-Type: multipart/related; boundary=b' + params + b'\r\n\r\n'
            b'--b\r\nContent-Type: text/plain; charset=utf-8\r\n'
            b'Content-ID: <plain>\r\n\r\nPlain\r\n'
            b'--b\r\nContent-Type: text/html; charset=utf-8\r\n'
            b'Content-ID: <html>\r\n\r\n<p>HTML</p>\r\n--b--\r\n')


@pytest.mark.parametrize('params', [
    b'; start=""', b'; type=""', b'; type="text/html"',
    b'; start="<plain>"; type="text/html"',
    b'; start="<html>"; type="text/plain"',
])
def test_explicit_related_root_conflict_requires_review(params):
    with pytest.raises(ValueError, match='related root'):
        authority_preview(authority_related(params))


@pytest.mark.parametrize('params,expected,locator', [
    (b'', 'Plain', [1, 1]),
    (b'; type="TEXT/PLAIN"', 'Plain', [1, 1]),
    (b'; start="<html>"', 'HTML', [2, 1]),
    (b'; start="<html>"; type="text/html"', 'HTML', [2, 1]),
])
def test_related_root_selection_retains_identity(params, expected, locator):
    result = authority_preview(authority_related(params))
    assert [r['raw_text'] for r in result['records']] == [expected]
    assert result['records'][0]['logical_locator'] == locator
    assert 'email_related_resources_omitted' in result['warnings']


def combined_mail(markup, *, declared_type='text/html', transfer='8bit', duplicate=True):
    body = markup.encode('utf-8')
    if transfer == 'base64':
        body = b64encode(body)
    headers = b'Subject: First\r\n' + (b'sUbJeCt: Second\r\n' if duplicate else b'')
    return (headers + ('Content-Type: multipart/related; boundary=b; start="<html>"; '
                       f'type="{declared_type}"\r\n\r\n').encode('ascii')
            + b'--b\r\nContent-Type: text/plain; charset=utf-8\r\nContent-ID: <other>\r\n\r\nUnselected\r\n'
            + ('--b\r\nContent-Type: text/html; charset=utf-8\r\nContent-ID: <html>\r\n'
               f'Content-Transfer-Encoding: {transfer}\r\n\r\n').encode('ascii')
            + body + b'\r\n--b--\r\n')


@pytest.mark.parametrize('transfer', ['8bit', 'base64'])
@pytest.mark.parametrize('duplicate', [True, False])
def test_selected_html_root_and_subject_authority(transfer, duplicate):
    data = combined_mail('<html><head><title>Embedded title</title></head><body>'
                '<svg><title>Foreign title</title></svg><textarea>Ґ &lt; ž</textarea>'
                '<p>Žilina ґ</p></body></html>', transfer=transfer, duplicate=duplicate)
    digest = sha256(data).hexdigest()
    result = extract_text_document(data, '.eml')
    assert sha256(data).hexdigest() == result['provenance']['asset_sha256'] == digest
    assert result['status'] == 'review_required'
    assert result['metadata'] == ({} if duplicate else {'title': 'First'})
    assert ('email_subject_ambiguous_omitted' in result['warnings']) == duplicate
    assert 'email_related_resources_omitted' in result['warnings']
    assert result['provenance']['mime_root_authority_revision'] == 1
    assert result['provenance']['html_text_context_revision'] == 1
    records = result['records']
    assert [r['raw_text'] for r in records] == ['Ґ < ž', 'Žilina ґ']
    assert [r['logical_locator'] for r in records] == [[2, 1], [2, 2]]
    for r in records:
        assert r['text_sha256'] == sha256(r['raw_text'].encode()).hexdigest()
        assert r['printed_label_verified'] is False


@pytest.mark.parametrize('transfer', ['8bit', 'base64'])
def test_selected_root_rejects_ambiguous_html(transfer):
    data = combined_mail('<textarea>before<b>literal</b>after</textarea>', transfer=transfer)
    with pytest.raises(ValueError, match='text context'):
        extract_text_document(data, '.eml')


@pytest.mark.parametrize('transfer', ['8bit', 'base64'])
def test_root_type_conflict_rejected_before_body_publication(transfer):
    data = combined_mail('<p>Ґрунт</p>', declared_type='text/plain', transfer=transfer)
    with pytest.raises(ValueError, match='related root type'):
        extract_text_document(data, '.eml')


@pytest.mark.parametrize('params', [
    b'charset=utf-8; CHARSET=windows-1251',
    b'CHARSET=windows-1251; charset=utf-8',
    b'charset=UTF-8; Charset=UTF-8',
    b'charset*0=utf-; CHARSET*0=windows-; charset*1=8',
    b"charset*=utf-8''UTF-8; CHARSET=windows-1251",
    b'charset=utf-8; x=1; X=2',
])
def test_ambiguous_case_variant_parameters_are_rejected(params):
    data = b'Content-Type: text/plain; ' + params + b'\r\n\r\nBody'
    with pytest.raises(ValueError, match='structural headers|structural parameters'):
        extract_text_document(data, '.eml')

@pytest.mark.parametrize('params', [
    b'; START="<a>"; start="<b>"',
    b'; type="text/plain"; TYPE="text/html"',
    b'; BOUNDARY=b; boundary=b',
])
def test_related_ambiguous_case_variant_parameters_are_rejected(params):
    data = (b'Content-Type: multipart/related; boundary=b' + params + b'\r\n\r\n'
            b'--b\r\nContent-Type: text/plain\r\nContent-ID: <a>\r\n\r\nFirst\r\n'
            b'--b\r\nContent-Type: text/html\r\nContent-ID: <b>\r\n\r\n<p>Second</p>\r\n--b--\r\n')
    with pytest.raises(ValueError, match='structural headers|structural parameters'):
        extract_text_document(data, '.eml')

@pytest.mark.parametrize('params', [b'filename="a.txt"; FILENAME="b.txt"', b'x=1; X=2'])
def test_nested_disposition_ambiguous_parameters_are_rejected(params):
    data = (b'Content-Type: multipart/mixed; boundary=b\r\n\r\n'
            b'--b\r\nContent-Type: text/plain\r\n\r\nBody\r\n'
            b'--b\r\nContent-Type: text/plain\r\nContent-Disposition: attachment; ' + params +
            b'\r\n\r\nAttachment\r\n--b--\r\n')
    with pytest.raises(ValueError, match='structural headers|structural parameters'):
        extract_text_document(data, '.eml')

@pytest.mark.parametrize('params', [
    b'CHARSET=UTF-8', b'CHARSET*0=utf-; CHARSET*1=8',
    b"charset*0*=utf-8''UTF-; charset*1*=8", b'charset=utf-8; x="literal; X=2"',
])
def test_valid_parameter_values_preserve_text_and_source(params):
    text = 'Ґрунт, Žilina'
    data = (b'Content-Type: text/plain; ' + params + b'\r\nContent-Transfer-Encoding: 8bit\r\n\r\n' + text.encode())
    result = extract_text_document(data, '.eml')
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()
    record, = result['records']
    assert record['logical_locator'] == [1, 1]
    assert record['raw_text'] == text
    assert record['text_sha256'] == sha256(text.encode()).hexdigest()
    assert result['provenance']['mime_parameter_admission_revision'] == 1
