"""Multiline paragraph exports retain their source, receipt and page boundaries."""
from copy import deepcopy
import html
import json

import pytest

from carr_library.assistant.translation_state import text_hash
from carr_library.assistant.translation_structure import (
    _html_sections, capture_library, capture_text, export_structure, parts_and_mask,
    source_text, validate_current_sources,
)


def _export(value, *, markdown):
    return _export_document(capture_text(value, markdown=markdown))


def _export_document(document):
    value = source_text(document)
    parts, mask = parts_and_mask(value, document)
    receipts = []
    for index, (part, remote) in enumerate(zip(parts, mask)):
        translated = 'Translated: ' + part if remote else part
        receipts.append(dict(index=index, source_sha256=text_hash(part), text=translated,
            translation_sha256=text_hash(translated), detected_source=None,
            operation_id=f'job_{index}' if remote else None,
            request_hash='a' * 64 if remote else None,
            response_sha256='b' * 64 if remote else None))
    before = deepcopy((document, receipts))
    result = export_structure(document, receipts, source_language='en', target_language='uk')
    assert (document, receipts) == before
    rows = json.loads(result['structured-translation.json'])['documents'][0]['sections']
    assert [{key: value for key, value in row.items() if key != 'translated'}
            for row in rows] == document['documents'][0]['sections']
    assert ''.join(row['text'] for row in rows) == value
    assert ''.join(row['translated'] for row in rows) == ''.join(row['text'] for row in receipts)
    return result['structured-bilingual.html'], rows


@pytest.mark.parametrize('value,markdown', [
    ('QX-17 starts here.\nThe next line follows.', False),
    ('First line.\nKeep QX-17', False),
    ('First line.\nKeep QX-17\nlast line.', False),
    ('A_B-09 starts here.\nQX-17 ends here.', False),
    ('Read `first\nsecond`\nand continue.', True),
    ('`first\nsecond` starts here.\nThe next line follows.', True),
    ('First line.\nRead `first\nsecond`', True),
    ('<https://example.test/a>\nThen the second line.', True),
    ('First line.\nOpen <https://example.test/a>', True),
    ('First line.\n[Link](https://example.test/a)\nLast line.', True),
    ('![Description](images/pic.png)\nThe next line follows.', True),
    ('First line.\n- Keep QX-17\n- Keep A_B-09', True),
])
@pytest.mark.parametrize('newline', ['\n', '\r\n', '\r'], ids=['lf', 'crlf', 'cr'])
def test_complete_multiline_paragraph_is_one_html_paragraph(value, markdown, newline):
    value = value.replace('\n', newline)
    page, rows = _export(value, markdown=markdown)
    assert len(rows) > 1 and any(row['kind'] == 'literal' for row in rows)
    translated = ''.join(row['translated'] for row in rows)
    assert page.count('<section lang="uk"><p>') == 1
    assert '<p>' + html.escape(translated) + '</p>' in page
    assert '<pre lang="en">' + html.escape(value) + '</pre>' in page
    assert '<https://' not in page


@pytest.mark.parametrize('newline', ['\v', '\f', '\x1c', '\x1d', '\x1e', '\x85',
                                       '\u2028', '\u2029'])
def test_plain_capture_unicode_line_endings_remain_exact_in_one_paragraph(newline):
    value = 'QX-17 opens.' + newline + 'Continue with A_B-09'
    page, rows = _export(value, markdown=False)
    assert page.count('<section lang="uk"><p>') == 1
    assert '<pre lang="en">' + value + '</pre>' in page
    assert ''.join(row['text'] for row in rows) == value


@pytest.mark.parametrize('separator', ['\n\n', '\r\n\r\n', '\r\r', '\n \t\n'])
def test_multiline_paragraphs_keep_intervening_blank_layout_separate(separator):
    left = 'QX-17 opens.\nContinue on this line.'
    right = 'The next paragraph.\nA_B-09 closes it.'
    page, _ = _export(left + separator + right, markdown=False)
    assert page.count('<section lang="uk"><p>') == 2
    assert '<pre lang="en">' + html.escape(left) + '</pre>' in page
    assert '<pre lang="en">' + html.escape(right) + '</pre>' in page
    assert '<section lang=""><pre>\n' in page or '<section lang=""><pre>\r' in page


def test_multiline_export_does_not_absorb_fences_or_headings():
    first = 'QX-17 opens.\nAnother line.'
    code = '```text\nQX-17 must stay code\nA_B-09 stays code too\n```\n'
    last = 'Final paragraph.\nRead `code`\nand continue.'
    value = first + '\n\n' + code + '## Exact heading\n' + last
    page, rows = _export(value, markdown=True)
    assert page.count('<section lang="uk"><p>') == 2
    assert '<h2>Translated: Exact heading</h2>' in page
    assert '<pre lang="en">' + first + '</pre>' in page
    assert '<pre lang="en">' + last + '</pre>' in page
    body = ''.join(code.splitlines(keepends=True)[1:-1])
    assert '<section lang=""><pre><code>' + html.escape(body) + '</code></pre>' in page
    assert '<pre lang="">' + html.escape(code) + '</pre>' in page
    assert '<section lang=""><pre>' + html.escape(code.splitlines(keepends=True)[0]) + '</pre>' not in page
    assert ''.join(row['text'] for row in rows) == value


def _enriched(value, *, markdown=False):
    return [{**row, 'translated': row['text']} for row in
            capture_text(value, markdown=markdown)['documents'][0]['sections']]


def _retained(rows, ordinal):
    offset = 0
    for row in rows:
        row['origin'] = dict(location={'page': ordinal}, ordinal=ordinal,
                             start=offset, end=offset + len(row['text']))
        offset += len(row['text'])
    return rows


def test_multiline_retained_pages_never_join_across_page_separator():
    first = 'QX-17 opens.\nContinue on this page.'
    second = 'A_B-09 opens.\nContinue on the other page.'
    separator = dict(kind='literal', level=0, text='\n\n', origin=None, translated='\n\n')
    rows = _retained(_enriched(first), 1) + [separator] + _retained(_enriched(second), 2)
    before = deepcopy(rows)
    result = list(_html_sections(rows, cancelled=lambda: False))
    assert [(row['kind'], row['text']) for row in result] == [
        ('paragraph', first), ('literal', '\n\n'), ('paragraph', second)]
    assert rows == before


@pytest.mark.parametrize('change', ['ordinal', 'location', 'gap', 'unbound'])
def test_multiline_replay_refuses_discontinuous_retained_origin(change):
    rows = _retained(_enriched('QX-17 opens.\nContinue on this page.'), 1)
    if change == 'ordinal':
        rows[1]['origin']['ordinal'] = 2
    elif change == 'location':
        rows[1]['origin']['location'] = {'page': 2}
    elif change == 'gap':
        rows[1]['origin']['start'] += 1
        rows[1]['origin']['end'] += 1
    else:
        rows[1]['origin'] = None
    before = deepcopy(rows)
    assert list(_html_sections(rows, cancelled=lambda: False)) == before
    assert rows == before


def test_fence_state_across_retained_pages_stays_literal():
    from carr_library.assistant.translation_structure import _blocks
    first, fence = _blocks('```text\nQX-17\n', markdown=True)
    second, _ = _blocks('A_B-09\n```\n\nQX-17 starts.\nMore prose.',
                        markdown=True, initial_fence=fence)
    pages = []
    for ordinal, rows in enumerate((first, second), 1):
        if pages:
            pages.append(dict(kind='literal', level=0, text='\n\n', origin=None,
                              translated='\n\n'))
        pages.extend(_retained([{**row, 'translated': row['text']} for row in rows], ordinal))
    before = deepcopy(pages)
    result = list(_html_sections(pages, cancelled=lambda: False))
    paragraphs = [row['text'] for row in result if row['kind'] == 'paragraph']
    assert paragraphs == ['QX-17 starts.\nMore prose.']
    assert any(row['kind'] == 'literal' and row['text'] == 'A_B-09\n' for row in result)
    assert ''.join(row['text'] for row in result) == ''.join(row['text'] for row in pages)
    assert pages == before


def test_rehashed_arbitrary_multiline_literals_do_not_become_prose():
    rows = [dict(kind='literal', level=0, text='Unproven literal\n', origin=None,
                 translated='Unproven literal\n'),
            dict(kind='paragraph', level=0, text='Rest of paragraph.', origin=None,
                 translated='Rest of paragraph.')]
    before = deepcopy(rows)
    assert list(_html_sections(rows, cancelled=lambda: False)) == before


def test_multiline_replay_honors_cancellation():
    rows = _enriched('QX-17 opens.\nContinue with A_B-09\nand more.', markdown=True)
    before = deepcopy(rows)
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 6
    with pytest.raises(InterruptedError):
        list(_html_sections(rows, cancelled=cancelled))
    assert rows == before


def test_unterminated_fenced_document_replay_has_linear_scan_work():
    rows = _enriched('```text\n' + 'ordinary code\n' * 1800, markdown=True)
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls > 30 * len(rows)
    result = list(_html_sections(rows, cancelled=cancelled))
    assert result == rows
    assert calls < 30 * len(rows)


@pytest.mark.parametrize('layout', ['leading', 'trailing', 'middle', 'consecutive', 'surrounding'])
@pytest.mark.parametrize('markdown', [False, True], ids=['plain', 'markdown'])
def test_actual_retained_empty_pages_keep_multiline_paragraphs(tmp_path, layout, markdown):
    from carr_library.application import LibraryApp
    first = 'QX-17 opens.\nContinue on this page.'
    last = 'A_B-09 opens.\nContinue on the other page.'
    pages = {
        'leading': ['', first, last],
        'trailing': [first, last, ''],
        'middle': [first, '', last],
        'consecutive': [first, '', '', last],
        'surrounding': ['', first, '', '', last, ''],
    }[layout]
    raw = '\f'.join(pages)
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Retained empty pages')
    book = app.add_text(workspace, 'Exact original', raw)
    assert book['state'] == 'complete'
    original = app.assets.resolve(book['asset'])
    before = original.read_bytes()
    document = capture_library(app, [dict(workspace=workspace, edition=book['edition'],
                                          kind='document')], markdown=markdown)
    assert source_text(document) == '\n\n'.join(pages)
    validate_current_sources(app, document)
    page, rows = _export_document(document)
    assert page.count('<section lang="uk"><p>') == 2
    for value in (first, last):
        assert '<pre lang="en">' + value + '</pre>' in page
    assert sum(row['origin'] is None for row in rows) == len(pages) - 1
    assert page.count('<section lang=""><pre>\n\n</pre>') == len(pages) - 1
    assert before == original.read_bytes() == raw.encode('utf-8')
    validate_current_sources(app, document)


def test_actual_retained_empty_pages_preserve_open_fence(tmp_path):
    from carr_library.application import LibraryApp
    first = 'QX-17 opens.\nContinue on this page.'
    last = 'Final page.\nRead `code`\nand continue.'
    pages = ['', first + '\n```text', '', '', 'QX-17 stays code\n```', '', last, '']
    raw = '\f'.join(pages)
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Retained empty fenced pages')
    book = app.add_text(workspace, 'Exact fenced original', raw)
    assert book['state'] == 'complete'
    original = app.assets.resolve(book['asset'])
    before = original.read_bytes()
    document = capture_library(app, [dict(workspace=workspace, edition=book['edition'],
                                          kind='document')], markdown=True)
    validate_current_sources(app, document)
    page, rows = _export_document(document)
    assert page.count('<section lang="uk"><p>') == 2
    for value in (first, last):
        assert '<pre lang="en">' + value + '</pre>' in page
    assert '<section lang=""><pre>QX-17 stays code\n</pre>' in page
    assert page.count('<section lang=""><pre>\n\n</pre>') == len(pages) - 1
    assert ''.join(row['text'] for row in rows) == '\n\n'.join(pages)
    assert before == original.read_bytes() == raw.encode('utf-8')
    validate_current_sources(app, document)
