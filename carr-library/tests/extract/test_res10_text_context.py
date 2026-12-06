"""Conservative text-only context admission and document-title authority."""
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
