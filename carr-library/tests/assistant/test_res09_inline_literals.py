"""Exact inline Markdown literals use existing structure and receipt masks."""
import pytest
from carr_library.assistant import translation_literals as literals
from carr_library.assistant.translation_structure import blocks, capture_text, parts_and_mask, source_text


@pytest.mark.parametrize('value, protected', [
    ('Use `A_B-09` now.', [' `A_B-09` ']),
    ('Значення `A_B-09` є позначкою.', [' `A_B-09` ']),
    ('Read ``a`b`` now.', [' ``a`b`` ']),
    ('Read `a` and `b`.', [' `a` ', ' `b`', '.']),
    ('Read `a` \t `b` now.', [' `a` \t `b` ']),
    ('Before `a\r\nb` after.', [' `a\r\nb` ']),
    ('Before `a\\` after.', [' `a\\` ']),
    ('Before `a`\u00a0after.', [' `a`\u00a0']),
    ('Before `a`!\n', [' `a`', '!\n']),
    ('Before ``a`b`c`` after.', [' ``a`b`c`` ']),
    ('Before `a``b` after.', [' `a``b` ']),
    ('Before `a` / `b` after.', [' `a` ', '/ ', '`b` ']),
])
def test_exact_ranges(value, protected):
    parts = literals.inline_parts(value)
    assert ''.join(part for _, part in parts) == value
    # Adjacent code spans can absorb preceding whitespace. Compare actual
    # protected coverage rather than the number of literal slices.
    assert ''.join(part for literal, part in parts if literal) == ''.join(protected)


@pytest.mark.parametrize('value', ['plain text', 'Read `unfinished', 'Read ``x`', r'Read \`x`', 'Read `x``'])
def test_unmatched_and_escaped_are_not_silently_removed(value):
    assert literals.inline_parts(value) == ((False, value),)


@pytest.mark.parametrize('value', ['Use `A_B-09` now.', 'Значення `A_B-09` є позначкою.', 'Use ``a`b`` now.', 'Before `a` and `b` after.'])
def test_existing_structure_routes_only_prose_to_engine(value):
    doc = capture_text(value, markdown=True)
    parts, mask = parts_and_mask(value, doc)
    assert source_text(doc) == value == ''.join(parts)
    assert any(mask) and not all(mask)
    assert all('`' not in part for part, send in zip(parts, mask) if send)
    assert any('`' in part for part, send in zip(parts, mask) if not send)
    assert [row['text'] for row in doc['documents'][0]['sections']] == list(parts)


def test_plain_text_profile_unchanged():
    value = 'Use `A_B-09` now.'
    rows = blocks(value, markdown=False)
    assert rows == [{'kind': 'paragraph', 'level': 0, 'text': value, 'origin': None}]


def test_fenced_code_not_reclassified():
    value = '```text\n`A_B-09`\n```\nTranslate this.'
    doc = capture_text(value, markdown=True)
    parts, mask = parts_and_mask(value, doc)
    assert ''.join(parts) == value
    assert ''.join(part for part, send in zip(parts, mask) if send) == 'Translate this.'


def test_only_code_is_not_a_translation_operation():
    value = '`A_B-09`'
    doc = capture_text(value, markdown=True)
    with pytest.raises(ValueError, match='nonempty paragraph'):
        parts_and_mask(value, doc)


def test_cancellation_inside_scanner():
    calls = iter([False, True])
    with pytest.raises(InterruptedError):
        literals.inline_parts('a `x` b `y`', cancelled=lambda: next(calls))


def test_bounded_run_inventory(monkeypatch):
    monkeypatch.setattr(literals, 'MAX_BACKTICK_RUNS', 3)
    with pytest.raises(ValueError, match='inline-code allowance'):
        literals.inline_parts('a `x` b `y`')


def test_long_literal_is_never_transmitted_even_across_chunks():
    value = 'Read `' + 'A_B-09' * 1600 + '` now.'
    doc = capture_text(value, markdown=True)
    parts, mask = parts_and_mask(value, doc)
    assert ''.join(parts) == value
    assert [part for part, send in zip(parts, mask) if send] == ['Read', 'now.']
    assert sum(not send for send in mask) >= 3
    assert max(map(len, parts)) <= 4500


def test_existing_saved_structure_keeps_its_operation_numbering():
    value = 'Use `A_B-09` now.'
    old = {'schema': 'carr-translation-structure/1', 'documents': [{
        'title': 'Selected text', 'kind': 'selected-text', 'context': None,
        'sections': [{'kind': 'paragraph', 'level': 0, 'text': value, 'origin': None}]}]}
    assert parts_and_mask(value, old) == ((value,), (True,))
    assert source_text(old) == value


def test_new_capture_keeps_source_identity_and_separate_derivative():
    from carr_library.assistant.translation_structure import section_results
    from carr_library.assistant.translation_state import text_hash
    value = 'Use `A_B-09` now.'
    doc = capture_text(value, markdown=True)
    parts, mask = parts_and_mask(value, doc)
    translated = iter(['Використайте', 'зараз.'])
    receipts = []
    for index, (part, send) in enumerate(zip(parts, mask)):
        output = next(translated) if send else part
        receipts.append({'index': index, 'source_sha256': text_hash(part),
                         'translation_sha256': text_hash(output), 'text': output,
                         'detected_source': None, 'operation_id': None,
                         'request_hash': None, 'response_sha256': None})
    rows = section_results(doc, receipts)[0]['sections']
    assert ''.join(row['text'] for row in rows) == value == source_text(doc)
    assert ''.join(row['translated'] for row in rows) == 'Використайте `A_B-09` зараз.'


def test_new_inline_capture_protects_heading_code_and_keeps_heading_level():
    value = '# Heading `A_B-09`\n'
    doc = capture_text(value, markdown=True)
    rows = blocks(value, markdown=True)
    assert ''.join(row['text'] for row in rows) == value == source_text(doc)
    assert [(row['text'], row['level']) for row in rows if row['kind'] == 'heading'] == [('Heading', 1)]
    parts, mask = parts_and_mask(value, doc)
    assert [part for part, send in zip(parts, mask) if send] == ['Heading']
    assert ''.join(part for part, send in zip(parts, mask) if not send) == '#  `A_B-09`\n'
