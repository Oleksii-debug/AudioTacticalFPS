"""Real ODF containers distinguish empty disabled page parts from hidden text."""
from hashlib import sha256
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import pytest

from carr_library.extract import document_formats_xml as module


NS = 'urn:oasis:names:tc:opendocument:xmlns:'
DECLARATIONS = (f'xmlns:office="{NS}office:1.0" xmlns:style="{NS}style:1.0" '
    f'xmlns:text="{NS}text:1.0" xmlns:table="{NS}table:1.0" '
    f'xmlns:draw="{NS}drawing:1.0" xmlns:fo="{NS}xsl-fo-compatible:1.0"')
VARIANTS = ('header-left', 'header-first', 'footer-left', 'footer-first')
READING = '  Україна e\u0301 🙂 preserved  '


def variant(name, text=' \n\t', *, attributes='', tail=' \n'):
    return (f'<style:{name} style:display="false"{attributes}>'
            f'{text}</style:{name}>{tail}')


def styles(markup, *, context='normal'):
    page = f'<style:master-page style:name="PageStyle_5f_Sheet1">{markup}</style:master-page>'
    body = f'<office:master-styles>{page}</office:master-styles>'
    root = 'office:document-styles'
    if context == 'wrong-root':
        root = 'office:document-content'
    elif context == 'automatic-styles':
        body = f'<office:automatic-styles>{page}</office:automatic-styles>'
    elif context == 'wrong-page':
        body = f'<office:master-styles><style:style>{markup}</style:style></office:master-styles>'
    elif context == 'nested-in-page':
        body = ('<office:master-styles><style:master-page>'
                f'<style:region-left>{markup}</style:region-left>'
                '</style:master-page></office:master-styles>')
    elif context == 'direct-master-styles':
        body = f'<office:master-styles>{markup}</office:master-styles>'
    elif context == 'nested-master-styles':
        body = '<office:styles>' + body + '</office:styles>'
    return f'<{root} {DECLARATIONS}>{body}</{root}>'


def document(suffix, style_xml, *, body=None):
    kind = {'.odt': 'text', '.ods': 'spreadsheet', '.odp': 'presentation'}[suffix]
    paragraph = f'<text:p>{READING}</text:p>'
    if body is None:
        body = {'.odt': paragraph,
            '.ods': '<table:table table:name="Sheet1"><table:table-row><table:table-cell>'
                    + paragraph + '</table:table-cell></table:table-row></table:table>',
            '.odp': '<draw:page draw:name="Slide1"><draw:frame><draw:text-box>'
                    + paragraph + '</draw:text-box></draw:frame></draw:page>'}[suffix]
    mime = 'application/vnd.oasis.opendocument.' + kind
    content = (f'<office:document-content {DECLARATIONS}><office:body><office:{kind}>'
               + body + f'</office:{kind}></office:body></office:document-content>')
    manifest = (f'<manifest:manifest xmlns:manifest="{NS}manifest:1.0">'
                f'<manifest:file-entry manifest:full-path="/" manifest:media-type="{mime}"/>'
                '</manifest:manifest>')
    target = BytesIO()
    with ZipFile(target, 'w') as archive:
        for name, value in (('mimetype', mime), ('content.xml', content),
                            ('styles.xml', style_xml), ('META-INF/manifest.xml', manifest)):
            archive.writestr(name, value,
                compress_type=ZIP_STORED if name == 'mimetype' else ZIP_DEFLATED)
    return target.getvalue()


@pytest.mark.parametrize('suffix', ['.odt', '.ods', '.odp'])
@pytest.mark.parametrize('name', VARIANTS)
def test_real_empty_disabled_variants_preserve_visible_source_and_review_status(suffix, name):
    raw = document(suffix, styles(variant(name)))
    result = module.extract_xml_document(raw, suffix)
    assert result['status'] == 'review_required'
    assert [row['raw_text'] for row in result['records']] == [READING]
    assert result['records'][0]['text_sha256'] == sha256(READING.encode()).hexdigest()
    assert result['provenance']['asset_sha256'] == sha256(raw).hexdigest()
    assert 'headers_footers_styles_not_rendered' in result['warnings']
    assert all(row['physical_index'] is None and not row['printed_label_verified']
               for row in result['records'])


@pytest.mark.parametrize('name', VARIANTS)
@pytest.mark.parametrize('payload', [
    'Hidden original text', '<text:p/>',
    '<style:region-left><text:p>Hidden original text</text:p></style:region-left>',
])
def test_populated_or_even_structurally_nonempty_disabled_variants_remain_refused(name, payload):
    with pytest.raises(ValueError, match='Hidden document text requires review'):
        module.extract_xml_document(document('.ods', styles(variant(name, payload))), '.ods')


@pytest.mark.parametrize('name', VARIANTS)
@pytest.mark.parametrize('attributes', [
    ' fo:visibility="hidden"', ' text:display="false"', ' style:name="unreviewed"',
])
def test_additional_visibility_or_foreign_authority_is_not_an_empty_variant_exception(name, attributes):
    with pytest.raises(ValueError, match='Hidden document text requires review'):
        module.extract_xml_document(document('.ods',
            styles(variant(name, attributes=attributes))), '.ods')


@pytest.mark.parametrize('context', [
    'wrong-root', 'automatic-styles', 'wrong-page', 'nested-in-page',
    'direct-master-styles', 'nested-master-styles',
])
def test_same_empty_tag_cannot_bypass_the_declared_style_ancestry(context):
    with pytest.raises(ValueError, match='Hidden document text requires review'):
        module.extract_xml_document(document('.ods',
            styles(variant('header-left'), context=context)), '.ods')


@pytest.mark.parametrize('body', [
    '<text:p>Before<text:hidden-text>Hidden</text:hidden-text>After</text:p>',
    '<text:p text:display="none">Hidden</text:p>',
    '<text:p fo:visibility="hidden">Hidden</text:p>',
    '<text:p style:display="false">Hidden</text:p>',
    '<text:tracked-changes/><text:p>Visible</text:p>',
    '<office:scripts><text:p>Active</text:p></office:scripts><text:p>Visible</text:p>',
])
def test_empty_style_variants_never_admit_actual_hidden_or_active_body_content(body):
    with pytest.raises(ValueError, match='requires review'):
        module.extract_xml_document(document('.odt', styles(variant('footer-first')),
                                             body=body), '.odt')


@pytest.mark.parametrize('name', ['header', 'footer'])
def test_populated_regular_header_or_footer_is_never_an_empty_exception(name):
    with pytest.raises(ValueError, match='Hidden document text requires review'):
        module.extract_xml_document(document('.ods',
            styles(variant(name, '<text:p>Hidden original text</text:p>'))), '.ods')


@pytest.mark.parametrize('stop_at', [1, 2, 3])
def test_actual_style_prepass_preserves_original_cancellation_and_allows_a_fresh_retry(monkeypatch, stop_at):
    original = RuntimeError('Stop this actual style traversal')
    state = dict(in_styles=False, checks=0)
    real = module._check_odf_visibility

    def observe(root, budget):
        state['in_styles'] = root.tag == module.OFFICE + 'document-styles'
        try:
            return real(root, budget)
        finally:
            state['in_styles'] = False

    def cancelled():
        if state['in_styles']:
            state['checks'] += 1
            if state['checks'] == stop_at:
                raise original
        return False

    monkeypatch.setattr(module, '_check_odf_visibility', observe)
    raw = document('.ods', styles(variant('header-first')))
    with pytest.raises(RuntimeError) as error:
        module.extract_xml_document(raw, '.ods', cancelled=cancelled)
    assert error.value is original and state['checks'] == stop_at
    retry = module.extract_xml_document(raw, '.ods')
    assert [row['raw_text'] for row in retry['records']] == [READING]


@pytest.mark.parametrize('tail', [' \n\t', 'Unreviewed direct style text'])
def test_nonwhitespace_tail_is_not_silently_classified_as_an_empty_page_variant(tail):
    raw = document('.ods', styles(variant('footer-left', tail=tail)))
    if tail.strip():
        with pytest.raises(ValueError, match='Hidden document text requires review'):
            module.extract_xml_document(raw, '.ods')
    else:
        result = module.extract_xml_document(raw, '.ods')
        assert [row['raw_text'] for row in result['records']] == [READING]


@pytest.mark.parametrize('suffix', ['.odt', '.ods', '.odp'])
@pytest.mark.parametrize('name', ['header', 'footer'])
def test_observed_empty_regular_page_parts_preserve_exact_visible_source_and_warning(suffix, name):
    markup = f'<style:{name} style:display="false"/>'
    raw = document(suffix, styles(markup))
    result = module.extract_xml_document(raw, suffix)
    assert result['status'] == 'review_required'
    assert [row['raw_text'] for row in result['records']] == [READING]
    assert result['records'][0]['text_sha256'] == sha256(READING.encode()).hexdigest()
    assert result['provenance']['asset_sha256'] == sha256(raw).hexdigest()
    assert 'headers_footers_styles_not_rendered' in result['warnings']
    assert all(row['physical_index'] is None and not row['printed_label_verified']
               for row in result['records'])


@pytest.mark.parametrize('name', ['header', 'footer'])
@pytest.mark.parametrize('hazard', ['empty-child', 'extra-attribute', 'wrong-ancestry', 'nonwhitespace-tail'])
def test_regular_page_parts_keep_structural_attribute_ancestry_and_tail_refusals(name, hazard):
    payload = '<text:p/>' if hazard == 'empty-child' else ' \n\t'
    attributes = ' style:name="unreviewed"' if hazard == 'extra-attribute' else ''
    tail = 'Unreviewed direct style text' if hazard == 'nonwhitespace-tail' else ' \n'
    context = 'wrong-root' if hazard == 'wrong-ancestry' else 'normal'
    raw = document('.ods', styles(variant(name, payload, attributes=attributes, tail=tail),
                                  context=context))
    with pytest.raises(ValueError, match='Hidden document text requires review'):
        module.extract_xml_document(raw, '.ods')
