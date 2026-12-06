"""MIME admission must not silently lose text or select ambiguous related roots."""
from hashlib import sha256

import pytest

from carr_library.extract.document_formats_text import extract_text_document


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
