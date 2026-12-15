"""Visible text survives permitted optional HTML definition/table end tags."""
from hashlib import sha256

import pytest

from carr_library.extract.document_formats import extraction_settings
from carr_library.extract.document_formats_text import extract_text_document


# Paired serializations describe the same static body. Each hidden predecessor
# is closed explicitly in the control and by a permitted next start tag in the
# regression. The unchanged visible prefix makes accidental partial previews
# observable instead of merely producing the existing empty-body refusal.
CASES = [
    pytest.param('<dl><dt hidden>Private<dd>Видиме визначення</dd></dl>',
                 '<dl><dt hidden>Private</dt><dd>Видиме визначення</dd></dl>',
                 'Видиме визначення', id='term-definition'),
    pytest.param('<dl><dd hidden>Private<dt>Видимий термін</dt></dl>',
                 '<dl><dd hidden>Private</dd><dt>Видимий термін</dt></dl>',
                 'Видимий термін', id='definition-term'),
    pytest.param('<table><tr><th hidden>Private<td>Видимі дані</td></tr></table>',
                 '<table><tr><th hidden>Private</th><td>Видимі дані</td></tr></table>',
                 'Видимі дані', id='heading-cell'),
    pytest.param('<table><tr><td hidden>Private<th>Видимий заголовок</th></tr></table>',
                 '<table><tr><td hidden>Private</td><th>Видимий заголовок</th></tr></table>',
                 'Видимий заголовок', id='cell-heading'),
    pytest.param('<table><tr hidden><td>Private<tr><td>Видимий рядок</td></tr></table>',
                 '<table><tr hidden><td>Private</td></tr><tr><td>Видимий рядок</td></tr></table>',
                 'Видимий рядок', id='row-after-cell'),
    pytest.param('<table><thead hidden><tr><th>Private<tbody><tr><td>Видиме тіло</td></tr></tbody></table>',
                 '<table><thead hidden><tr><th>Private</th></tr></thead><tbody><tr><td>Видиме тіло</td></tr></tbody></table>',
                 'Видиме тіло', id='head-body'),
    pytest.param('<table><thead hidden><tr><th>Private<tfoot><tr><td>Видимий підсумок</td></tr></tfoot></table>',
                 '<table><thead hidden><tr><th>Private</th></tr></thead><tfoot><tr><td>Видимий підсумок</td></tr></tfoot></table>',
                 'Видимий підсумок', id='head-foot'),
    pytest.param('<table><tbody hidden><tr><td>Private<tbody><tr><td>Видиме тіло</td></tr></tbody></table>',
                 '<table><tbody hidden><tr><td>Private</td></tr></tbody><tbody><tr><td>Видиме тіло</td></tr></tbody></table>',
                 'Видиме тіло', id='body-body'),
    pytest.param('<table><tbody hidden><tr><td>Private<tfoot><tr><td>Видимий підсумок</td></tr></tfoot></table>',
                 '<table><tbody hidden><tr><td>Private</td></tr></tbody><tfoot><tr><td>Видимий підсумок</td></tr></tfoot></table>',
                 'Видимий підсумок', id='body-foot'),
    pytest.param('<table><colgroup hidden><col/><thead><tr><th>Видимий заголовок</th></tr></thead></table>',
                 '<table><colgroup hidden><col/></colgroup><thead><tr><th>Видимий заголовок</th></tr></thead></table>',
                 'Видимий заголовок', id='columns-head'),
    pytest.param('<table><colgroup hidden><col/><tbody><tr><td>Видиме тіло</td></tr></tbody></table>',
                 '<table><colgroup hidden><col/></colgroup><tbody><tr><td>Видиме тіло</td></tr></tbody></table>',
                 'Видиме тіло', id='columns-body'),
    pytest.param('<table><colgroup hidden><col/><tr><td>Видимий рядок</td></tr></table>',
                 '<table><colgroup hidden><col/></colgroup><tr><td>Видимий рядок</td></tr></table>',
                 'Видимий рядок', id='columns-row'),
]


def preview(body, suffix='.html'):
    data = ('<p>Початок</p>' + body + '<p>Кінець</p>').encode('utf-8')
    if suffix == '.eml':
        data = (b'Content-Type: text/html; charset=utf-8\r\n'
                b'Content-Transfer-Encoding: 8bit\r\n\r\n' + data)
    result = extract_text_document(data, suffix)
    assert result['status'] == 'review_required'
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()
    for row in result['records']:
        assert row['text_sha256'] == sha256(row['raw_text'].encode('utf-8')).hexdigest()
        assert row['physical_index'] is None
        assert row['printed_label'] is None
        assert row['printed_label_verified'] is False
    return result


@pytest.mark.parametrize('suffix', ['.html', '.eml'])
@pytest.mark.parametrize('implicit,explicit,visible', CASES)
def test_optional_end_preserves_same_visible_text_as_explicit_control(implicit, explicit, visible, suffix):
    expected = ['Початок', visible, 'Кінець']
    control = preview(explicit, suffix)
    result = preview(implicit, suffix)
    assert [row['raw_text'] for row in control['records']] == expected
    assert result['records'] == control['records']
    assert 'html_hidden_content_omitted' in result['warnings']


@pytest.mark.parametrize('body', [
    '<dl><dd hidden>Private<dl><dt>Hidden inner term<dd>Hidden inner definition</dd>'
    '</dl></dd><dt>Видимий текст</dt></dl>',
    '<table><tr><td hidden><table><tr><th>Hidden inner heading<td>Hidden inner cell</td>'
    '</tr></table></td><td>Видимий текст</td></tr></table>',
    '<table><tr><td hidden><table><thead><tr><th>Hidden head<tbody><tr><td>Hidden body</td>'
    '</tr></tbody></table></td><td>Видимий текст</td></tr></table>',
])
def test_optional_closure_stays_within_innermost_definition_or_table(body):
    assert [row['raw_text'] for row in preview(body)['records']] == [
        'Початок', 'Видимий текст', 'Кінець']


@pytest.mark.parametrize('body', [
    '<dl hidden><dt>Private term<dd>Private definition</dd></dl>',
    '<table hidden><thead><tr><th>Private head<tbody><tr><td>Private body</td></tr></tbody></table>',
])
def test_optional_closure_keeps_real_hidden_parent(body):
    assert [row['raw_text'] for row in preview(body)['records']] == ['Початок', 'Кінець']


@pytest.mark.parametrize('body', [
    '<dl><dt hidden><b>Private<dd>Ambiguous</dd></dl>',
    '<table><tr><td hidden><span>Private<th>Ambiguous</th></tr></table>',
    '<table><tbody><tr><td hidden><div>Private<tfoot><tr><td>Ambiguous</td></tr></tfoot></table>',
    '<table><tfoot hidden><tr><td>Private<tbody><tr><td>Ambiguous</td></tr></tbody></table>',
])
def test_unsupported_implicit_reparenting_requires_review(body):
    with pytest.raises(ValueError):
        preview(body)


@pytest.mark.parametrize('implicit,explicit,visible', CASES)
def test_xhtml_requires_explicit_closures_for_these_elements(implicit, explicit, visible):
    assert [r['raw_text'] for r in preview(explicit, '.xhtml')['records']] == [
        'Початок', visible, 'Кінець']
    with pytest.raises(ValueError):
        preview(implicit, '.xhtml')


@pytest.mark.parametrize('suffix,mime', [('.html', 'text/html'), ('.htm', 'text/html'),
                                      ('.xhtml', 'text/html'), ('.eml', 'message/rfc822')])
def test_optional_end_revision_is_bound_to_retained_extraction_settings(suffix, mime):
    result = preview('<p>Точний текст</p>', suffix)
    assert result['provenance']['html_optional_end_revision'] == 1
    settings = extraction_settings(result, mime)
    assert settings['provenance']['html_optional_end_revision'] == 1
    assert settings['provenance']['asset_sha256'] == result['provenance']['asset_sha256']


def test_markdown_retains_optional_tag_text_without_html_revision():
    data = b'<dl><dt hidden>Private<dd>Visible</dl>'
    result = extract_text_document(data, '.md')
    assert [row['raw_text'] for row in result['records']] == [data.decode()]
    assert 'html_optional_end_revision' not in result['provenance']
