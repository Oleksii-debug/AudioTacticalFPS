"""Real CSL underline survives safe HTML, Word files and passive Word runs."""
from copy import deepcopy
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from docx import Document
from lxml import html
import pytest

from carr_library.citations import csl
from carr_library.citations.bibliography_workbench import docx_document, html_document
from carr_library.citations.documents import citation_document
from carr_library.citations.word_bridge import _runs, _word_text
from carr_library.citations.word_transport import safe_markup


TITLE = 'Джерело & Study 😀'
PUBLISHER = 'Plain publisher'
RECORDS = [{'id': 'source', 'type': 'book', 'title': TITLE, 'publisher': PUBLISHER}]
SOURCE = '''<style xmlns="http://purl.org/net/xbiblio/csl" version="1.0" class="in-text">
  <info><title>Local underline style</title><id>urn:resonance:underline-test</id>
    <updated>2026-12-01T00:00:00Z</updated></info>
  <citation><layout><group delimiter=" / ">
    <text variable="title" text-decoration="underline" font-style="italic"/>
    <text variable="publisher"/>
  </group></layout></citation>
  <bibliography><layout><group delimiter=" / ">
    <text variable="title" text-decoration="underline" font-style="italic"/>
    <text variable="publisher"/>
  </group></layout></bibliography>
</style>'''
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


@pytest.fixture(scope='module', params=('in-text', 'note'))
def formatted(request):
    style = csl.load_custom_style(SOURCE.replace('class="in-text"', 'class="' + request.param + '"'))
    records = deepcopy(RECORDS)
    raw_output = []
    original = csl._safe_html

    def observe(value):
        raw_output.append(value)
        return original(value)

    csl._safe_html = observe
    try:
        rendered = csl.render(records, style=style, output='html')
    finally:
        csl._safe_html = original
    assert records == RECORDS
    return style, rendered, raw_output


def _assert_markup(markup):
    root = html.fragment_fromstring(markup, create_parent='div')
    underlined = root.xpath('.//u')
    assert [element.text_content() for element in underlined] == [TITLE]
    assert any(element.text_content() == TITLE for element in root.xpath('.//i'))
    assert PUBLISHER in root.text_content()
    assert all(PUBLISHER not in element.text_content() for element in underlined)
    assert not root.xpath('.//*[@href or @src or @onclick]')


def test_actual_citeproc_markup_preserves_underline_and_nested_italics(formatted):
    _, rendered, raw_output = formatted
    assert any('text-decoration:underline;' in value for value in raw_output)
    _assert_markup(rendered.entries[0])
    _assert_markup(rendered.citations[0])


def test_html_bibliography_preserves_recognized_typography(formatted):
    _, rendered, _ = formatted
    root = html.fromstring(html_document(rendered))
    _assert_markup(html.tostring(root.xpath('//p[@class="reference"]')[0], encoding='unicode'))


def test_word_bibliography_preserves_underline_without_affecting_plain_text(formatted):
    _, rendered, _ = formatted
    document = Document(BytesIO(docx_document(rendered)))
    title_runs = [run for paragraph in document.paragraphs for run in paragraph.runs
                  if TITLE in run.text]
    assert len(title_runs) == 1
    assert title_runs[0].underline is True and title_runs[0].italic is True
    plain_runs = [run for paragraph in document.paragraphs for run in paragraph.runs
                  if PUBLISHER in run.text]
    assert plain_runs and all(run.underline is not True for run in plain_runs)


def test_editable_word_citations_and_bibliography_keep_underlined_runs(formatted):
    style, _, _ = formatted
    content = citation_document(deepcopy(RECORDS), style=style)
    title_runs, plain_runs = [], []
    with ZipFile(BytesIO(content)) as package:
        parts = ['word/document.xml']
        if style.info.kind == 'note':
            parts.append('word/endnotes.xml')
        for name in parts:
            for run in ET.fromstring(package.read(name)).iter(W + 'r'):
                text = ''.join(node.text or '' for node in run.iter(W + 't'))
                if TITLE in text:
                    title_runs.append(run)
                if PUBLISHER in text:
                    plain_runs.append(run)
    assert len(title_runs) == 2  # One citation or endnote, plus its bibliography entry.
    for run in title_runs:
        underline = run.find(W + 'rPr/' + W + 'u')
        italic = run.find(W + 'rPr/' + W + 'i')
        assert underline is not None and underline.get(W + 'val') != 'none'
        assert italic is not None and italic.get(W + 'val', '1') != '0'
    for run in plain_runs:
        underline = run.find(W + 'rPr/' + W + 'u')
        assert underline is None or underline.get(W + 'val') == 'none'


def test_existing_passive_word_transport_retains_underlined_typography(formatted):
    _, rendered, _ = formatted
    for value in (rendered.entries[0], rendered.citations[0]):
        plain, markup = safe_markup(value)
        runs = _runs(markup, _word_text(plain))
        title_runs = [run for run in runs if TITLE in run['text']]
        assert len(title_runs) == 1
        assert title_runs[0]['styles'] == ['italic', 'underline']
        assert ''.join(run['text'] for run in runs) == _word_text(plain)
        assert all('underline' not in run['styles'] for run in runs if PUBLISHER in run['text'])


@pytest.mark.parametrize('source,expected', [
    ('<span style="text-decoration:underline;">A<span>B</span>C</span>D',
     '<u>A<span>B</span>C</u>D'),
    ('<span style="font-variant:small-caps;"><span style="text-decoration:underline;">A</span>B</span>C',
     '<span style="font-variant:small-caps;"><u>A</u>B</span>C'),
    ('<span style="text-decoration: underline;"><i>A', '<u><i>A</i></u>'),
    ('<span style="text-decoration:underline;">A<i>B</span>C', '<u>A<i>B</i></u>C'),
    ('<u><i>A</i></u>B', '<u><i>A</i></u>B'),
])
def test_normalized_tags_keep_the_original_nesting_boundary(source, expected):
    assert csl._safe_html(source) == expected


@pytest.mark.parametrize('style', [
    'text-decoration:underline;background-image:url(https://example.invalid/tracker)',
    'text-decoration:underline;color:red',
    'text-decoration:underline!important',
    'text-decoration:overline',
    'text-decoration:underline;text-shadow:1px 1px red',
])
def test_unrecognized_or_combined_css_is_not_admitted_as_typography(style):
    source = '<span style="' + style + '" onclick="untrusted()">literal &amp; text</span>'
    assert csl._safe_html(source) == '<span>literal &amp; text</span>'
