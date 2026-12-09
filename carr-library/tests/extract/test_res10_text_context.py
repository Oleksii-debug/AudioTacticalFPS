"""Conservative text-only context admission and document-title authority."""
import codecs
from hashlib import sha256
import pytest
from carr_library.extract.document_formats_text import extract_text_document


def preview(markup, suffix):
    data = markup.encode('utf-8')
    if suffix == '.eml':
        data = (b'Content-Type: text/html; charset=utf-8\r\n'
                b'Content-Transfer-Encoding: 8bit\r\n\r\n' + data)
    result = extract_text_document(data, suffix)
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()
    return result


@pytest.mark.parametrize('suffix', ['.html', '.htm', '.eml'])
@pytest.mark.parametrize('markup', [
    '<textarea>before<b>literal</b>after</textarea>',
    '<textarea>before<!--literal-->after</textarea>',
    '<textarea>before<!DOCTYPE html>after</textarea>',
    '<xmp>before&amp;after</xmp>',
    '<plaintext>before<b>literal</b>after</plaintext>',
    '<noembed>fallback</noembed>',
    '<noframes>fallback</noframes>',
    '<iframe><meta charset="utf-8">literal</iframe>',
    '<title>before<b>literal</b>after</title>',
    '<title>before<!--literal-->after</title>',
    '<title>before<!DOCTYPE html>after</title>',
])
def test_ambiguous_html_text_context_requires_review(suffix, markup):
    with pytest.raises(ValueError, match='text context'):
        preview(markup + '<p>Ґрунт та Žilina</p>', suffix)


@pytest.mark.parametrize('suffix', ['.html', '.htm', '.xhtml'])
@pytest.mark.parametrize('foreign', ['<svg><title>Diagram</title></svg>',
                                   '<template><title>Draft</title></template>',
                                   '<svg><g><title>Diagram</title></g></svg>'])
def test_non_document_title_cannot_contaminate_metadata(suffix, foreign):
    result = preview('<html><head><title>Книга &amp; Žilina</title></head>'
                     '<body>' + foreign + '<p>Ґрунт</p></body></html>', suffix)
    assert result['metadata'] == {'title': 'Книга & Žilina'}
    assert [r['raw_text'] for r in result['records']] == ['Ґрунт']


def test_foreign_only_title_is_not_document_metadata():
    result = preview('<svg><title>Diagram</title></svg><p>Body</p>', '.html')
    assert result['metadata'] == {}


def test_simple_rcdata_and_omitted_frame_remain_supported():
    result = preview('<title>Ґ &amp; Ž</title><textarea>ґ &amp; ž</textarea>'
                     '<iframe>ignored</iframe><p>Tail</p>', '.html')
    assert result['metadata'] == {'title': 'Ґ & Ž'}
    assert [r['raw_text'] for r in result['records']] == ['ґ & ž', 'Tail']
    assert result['provenance']['html_text_context_revision'] == 1


def test_duplicate_document_title_requires_review():
    with pytest.raises(ValueError, match='title is ambiguous'):
        preview('<head><title>First</title><title>Second</title></head><p>Body</p>', '.html')


def test_markdown_retains_literal_special_elements():
    source = '<xmp>before&amp;after</xmp>'
    result = preview(source, '.md')
    assert result['records'][0]['raw_text'] == source
    assert 'html_text_context_revision' not in result['provenance']


@pytest.mark.parametrize('tag', ['title', 'textarea', 'iframe'])
@pytest.mark.parametrize('payload', ['before<b>literal</b>after',
                                    'before<!--literal-->after',
                                    'before<!DOCTYPE html>after',
                                    'before < after'])
def test_text_context_raw_data_callback_requires_review(monkeypatch, tag, payload):
    # Exercise raw-data delivery even on Python builds that tokenize markup
    # inside these elements. This is not a substitute for the native CI matrix.
    from carr_library.extract.document_formats_text import _HTMLPreview
    monkeypatch.setattr(_HTMLPreview, 'CDATA_CONTENT_ELEMENTS', ('script', 'style', tag))
    with pytest.raises(ValueError, match='text context'):
        preview(f'<{tag}>{payload}</{tag}><p>Tail</p>', '.html')


def test_encoded_less_than_is_preserved_in_text_context():
    result = preview('<title>Ґ &lt; Ž</title><textarea>ґ &#60; ž &lt; 2</textarea>'
                     '<p>Tail</p>', '.html')
    assert result['metadata'] == {'title': 'Ґ < Ž'}
    assert [r['raw_text'] for r in result['records']] == ['ґ < ž < 2', 'Tail']


@pytest.mark.parametrize('route', ['html', 'htm', 'xhtml', 'eml'])
@pytest.mark.parametrize('meta', ['<meta charset />', '<meta charset="" />', '<meta charset="" http-equiv="content-type" content="text/html; charset=utf-8" />'])
def test_invalid_explicit_html_charset(route, meta):
    body=(meta+'<p>Ґрунт та Žilina</p>').encode()
    if route=='eml':
        body=b'Content-Type: text/html; charset=utf-8\r\nContent-Transfer-Encoding: 8bit\r\n\r\n'+body
    with pytest.raises(ValueError,match='character encoding'):
        extract_text_document(body,'.'+route)

@pytest.mark.parametrize('bom,encoding', [(codecs.BOM_UTF8,'utf-8'),(codecs.BOM_UTF16_LE,'utf-16-le'),(codecs.BOM_UTF16_BE,'utf-16-be')])
def test_bom_does_not_override_invalid_explicit_html_charset(bom,encoding):
    with pytest.raises(ValueError,match='character encoding'):
        extract_text_document(bom+'<meta charset=""><p>Ґрунт</p>'.encode(encoding),'.html')

def test_late_empty_declaration_is_checked():
    body=('<p>'+'a'*66000+'</p><meta charset=""><p>Ґрунт</p>').encode()
    with pytest.raises(ValueError,match='character encoding'):
        extract_text_document(body,'.html')

@pytest.mark.parametrize('meta',['<meta name="description" content="text/html; charset=" />','<meta charset="utf8" />','<meta http-equiv="content-type" content="text/html" />'])
def test_no_declared_charset_or_valid_alias_preserves_unicode(meta):
    data=(meta+'<p>Ґрунт та Žilina</p>').encode()
    out=extract_text_document(data,'.html')
    assert out['provenance']['asset_sha256']==sha256(data).hexdigest()
    assert out['provenance']['html_charset_admission_revision']==4
    rec,=out['records']
    assert rec['raw_text']=='Ґрунт та Žilina'
    assert rec['logical_locator']==[1]
    assert rec['text_sha256']==sha256(rec['raw_text'].encode()).hexdigest()
    assert rec['printed_label_verified'] is False
