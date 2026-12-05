import pytest
from carr_library.assistant import translation_literals as literals
from carr_library.assistant.translation_structure import capture_text, parts_and_mask, source_text


@pytest.mark.parametrize('value', [
    'The key QX-17 identifies the record; do not change it.',
    'Ключ QX-17 ідентифікує запис; не змінюйте його.',
    'Олена, 2026: прочитай «QX-17», будь ласка.',
    'Olena, 2026: read (QX-17).',
    ('This record has several meanings. ' * 170) + 'Keep QX-17 unchanged.',
    ('Цей запис має кілька значень. ' * 170) + 'Збережіть QX-17 незмінним.',
    'First\r\n\r\nBefore\u00a0QX-17\tbetween.\r\n',
])
def test_plain_source_mask_keeps_known_identifier(value):
    doc = capture_text(value)
    parts, mask = parts_and_mask(value, doc)
    assert source_text(doc) == ''.join(parts) == value
    assert 'QX-17' in ''.join(part for part, remote in zip(parts, mask) if not remote)
    assert all('QX-17' not in part for part, remote in zip(parts, mask) if remote)
    # Synthetic engine which corrupts every exposed QX-17, not real inference.
    result = ''.join(part.replace('QX-17', 'QX- 17') if remote else part
                     for part, remote in zip(parts, mask))
    assert result == value


@pytest.mark.parametrize('value', [
    'Read ordinary-17 and QX-1.', 'Read QX-17.txt and /folder/QX-17.',
    'Read QX-17:suffix and QX-17-more.',
    'Read `code` and [label](https://example.invalid) and <a@example.invalid>.',
    'Прочитай «звичайний текст», 2026.',
])
def test_plain_mode_does_not_enable_markdown_or_expand_identifier_grammar(value):
    doc = capture_text(value)
    assert parts_and_mask(value, doc) == ((value,), (True,))


def test_plain_adjacent_ids_keep_whitespace():
    value = 'Read QX-17 \t A_B-09 now.'
    assert parts_and_mask(value, capture_text(value)) == (
        ('Read', ' QX-17 \t A_B-09 ', 'now.'), (True, False, True))


def test_plain_id_only_not_sent_to_provider():
    value = 'QX-17'
    with pytest.raises(ValueError, match='nonempty paragraph or heading'):
        parts_and_mask(value, capture_text(value))


def test_plain_identifier_limit(monkeypatch):
    monkeypatch.setattr(literals, 'MAX_IDENTIFIER_SPANS', 1)
    with pytest.raises(ValueError, match='identifier allowance'):
        capture_text('Read QX-17 and QX-18 now.')


def test_historical_plain_structure_not_reparsed():
    value = 'Read QX-17 now.'
    old = {'schema': 'carr-translation-structure/1', 'documents': [
        {'title': 'Selected text', 'kind': 'selected-text', 'context': None,
         'sections': [{'kind': 'paragraph', 'level': 0, 'origin': None, 'text': value}]}]}
    assert parts_and_mask(value, old) == ((value,), (True,))


def test_existing_markdown_code_link_and_id_mask_unchanged():
    value = 'Read `code` and QX-17 and [label](https://example.invalid).'
    parts, mask = parts_and_mask(value, capture_text(value, markdown=True))
    assert ''.join(parts) == value
    protected = ''.join(part for part, remote in zip(parts, mask) if not remote)
    assert all(token in protected for token in ('`code`', 'QX-17', 'https://example.invalid'))


@pytest.mark.parametrize('source, expected', [
    ('The key QX-17 identifies the record.', 'Ключ QX-17 ідентифікує запис.'),
    ('Ключ QX-17 ідентифікує запис.', 'The key QX-17 identifies the record.'),
])
def test_plain_identifier_survives_structured_derivative(source, expected):
    import json
    from carr_library.assistant.translation_state import text_hash
    from carr_library.assistant.translation_structure import export_structure
    doc = capture_text(source)
    parts, mask = parts_and_mask(source, doc)
    mapping = {'The key': 'Ключ', 'identifies the record.': 'ідентифікує запис.',
               'Ключ': 'The key', 'ідентифікує запис.': 'identifies the record.'}
    rows = []
    for index, (part, remote) in enumerate(zip(parts, mask)):
        output = mapping.get(part, part.replace('QX-17', 'QX- 17')) if remote else part
        rows.append(dict(index=index, source_sha256=text_hash(part), text=output,
                         translation_sha256=text_hash(output), detected_source=None,
                         operation_id=f'job_{index}' if remote else None,
                         request_hash='a'*64 if remote else None,
                         response_sha256='b'*64 if remote else None))
    payloads = export_structure(doc, rows)
    data = json.loads(payloads['structured-translation.json'])
    sections = data['documents'][0]['sections']
    assert source_text(doc) == ''.join(section['text'] for section in sections) == source
    assert ''.join(section['translated'] for section in sections) == expected
    assert data['source_is_immutable'] is True and data['quotation_authority'] is False
    assert 'QX- 17' not in payloads['structured-bilingual.html']
    assert 'QX-17' in payloads['structured-bilingual.html']


def test_plain_scan_is_cancellable(monkeypatch):
    stopped = False
    original = literals._expand_whitespace

    def signal(value, start, end, check):
        nonlocal stopped
        stopped = True
        return original(value, start, end, check)

    monkeypatch.setattr(literals, '_expand_whitespace', signal)
    with pytest.raises(InterruptedError):
        capture_text('Read QX-17 now.', cancelled=lambda: stopped)
