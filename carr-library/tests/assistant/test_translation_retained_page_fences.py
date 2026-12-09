"""Retained Markdown streams must not send fenced code across page boundaries."""
from hashlib import sha256

import pytest

from carr_library.assistant.translation_structure import capture_library, capture_text, parts_and_mask, source_text
from carr_library.reader import book_source


def digest(value):
    return sha256(value.encode('utf-8')).hexdigest()


@pytest.fixture
def capture(monkeypatch):
    def run(documents, *, markdown=True, cancelled=lambda: False):
        sources = []
        for number, pages in enumerate(documents):
            title = f'Synthetic {number}'
            offset, rows = 0, []
            for ordinal, raw in enumerate(pages, 1):
                rows.append({'ordinal': ordinal, 'raw_text': raw, 'source_start': offset,
                    'location': {'workspace': 'workspace', 'edition': title, 'revision': 'revision',
                                 'kind': 'physical_page', 'index': ordinal,
                                 'text_sha256': digest(raw), 'asset_sha256': 'a' * 64}})
                offset += len(raw) + 2
            sources.append({'title': title, 'source_anchor': {'fixture_pages': rows},
                            'source_metadata': {'title': title}, 'source_topic': None})
        monkeypatch.setattr(book_source, 'capture_sources', lambda *args, **kwargs: sources)
        monkeypatch.setattr(book_source, 'source_pages', lambda source: source['source_anchor']['fixture_pages'])
        monkeypatch.setattr(book_source, 'source_context', lambda value, anchor, metadata, topic:
            {'source_anchor': anchor, 'source_metadata': metadata, 'source_topic': topic})
        result = capture_library(None, [{'kind': 'document'} for _ in documents],
                                 markdown=markdown, cancelled=cancelled)
        value = source_text(result)
        assert value == '\n\n'.join('\n\n'.join(pages) for pages in documents)
        parts, mask = parts_and_mask(value, result)
        assert ''.join(parts) == value
        for item, pages in zip(result['documents'], documents):
            for row in item['sections']:
                origin = row['origin']
                if origin is None:
                    assert row['text'] == '\n\n' and row['kind'] == 'literal'
                else:
                    raw = pages[origin['ordinal'] - 1]
                    assert row['text'] == raw[origin['start']:origin['end']]
                    assert origin['location']['text_sha256'] == digest(raw)
        return [part for part, send in zip(parts, mask) if send]
    return run


@pytest.mark.parametrize('marker', ['```', '~~~', '````', '~~~~'])
@pytest.mark.parametrize('ending', ['\n', '\r\n', '\r'])
def test_fence_continues_and_closes_on_next_page(capture, marker, ending):
    pages = ['Translate before.' + ending + marker + 'text',
             'DO_NOT_SEND(42)' + ending + marker + ending + 'Переклади після.']
    outgoing = capture([pages])
    assert outgoing == ['Translate before.', 'Переклади після.']


def test_multiple_pages_blank_page_and_short_wrong_fences(capture):
    pages = ['Translate before.\n````text', '', '~~~\nDO_NOT_SEND(42)\n```',
             '# DO_NOT_SEND(43)\n````\nTranslate after.']
    assert capture([pages]) == ['Translate before.', 'Translate after.']


def test_unclosed_fence_does_not_cross_independent_documents(capture):
    first = ['Translate before.\n```text', 'DO_NOT_SEND(42)']
    second = ['Translate independent document.']
    assert capture([first, second]) == ['Translate before.', 'Translate independent document.']


def test_plain_mode_keeps_code_translatable_by_explicit_selection(capture):
    outgoing = capture([['```text', 'Plain text 42\n```']], markdown=False)
    assert outgoing == ['```text', 'Plain text 42\n```']


def test_selected_text_remains_independent(capture):
    capture([['Translate before.\n```text', 'DO_NOT_SEND(42)']])
    document = capture_text('Translate independent selection.', markdown=True)
    parts, mask = parts_and_mask(source_text(document), document)
    assert parts == ('Translate independent selection.',) and mask == (True,)


def test_cancel_between_pages(capture):
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 4
    with pytest.raises(InterruptedError):
        capture([['Translate before.\n```text', 'DO_NOT_SEND(42)']], cancelled=cancelled)


@pytest.mark.parametrize('marker', ['```', '~~~'])
def test_long_fenced_unicode_chunks_stay_out_of_request_inventory(capture, marker):
    code = 'DO_NOT_SEND_Олена_42_«цитата»_' * 350
    pages = ['Translate before.\n' + marker + 'text', code,
             code + '\n' + marker + '\nTranslate after.']
    assert capture([pages]) == ['Translate before.', 'Translate after.']


@pytest.mark.parametrize('marker', ['~~~', '~~~~', chr(96)*3, chr(96)*4])
def test_html_does_not_group_fence_across_retained_page_boundary(marker):
    from carr_library.assistant.translation_structure import _blocks, _html_sections
    first = 'Before.\n' + marker + 'text\nfirst\n'
    second = 'second\n' + marker + '\nAfter.'
    rows, fence = _blocks(first, markdown=True)
    continued, end = _blocks(second, markdown=True, initial_fence=fence)
    assert end is None
    for ordinal, page in enumerate((rows, continued), 1):
        offset = 0
        for row in page:
            row['translated'] = row['text']
            row['origin'] = dict(location={'page': ordinal}, ordinal=ordinal,
                                 start=offset, end=offset + len(row['text']))
            offset += len(row['text'])
    separator = dict(kind='literal', level=0, text='\n\n', translated='\n\n', origin=None)
    combined = rows + [separator] + continued
    output = list(_html_sections(combined, cancelled=lambda: False, semantic=True))
    assert ''.join(row['text'] for row in output) == first + '\n\n' + second
    assert not any('inline_html' in row for row in output)
