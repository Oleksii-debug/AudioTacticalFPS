"""Conservative Markdown ID capture; no model-quality claim."""
import pytest
from carr_library.assistant import translation_literals as literals
from carr_library.assistant.translation_structure import blocks


@pytest.mark.parametrize('value,token', [
    ('The value A_B-09 is a label, not a password.', 'A_B-09'),
    ('Значення A_B-09 є позначкою, а не паролем.', 'A_B-09'),
    ('Read A1_B2_C3-004 now.', 'A1_B2_C3-004'),
    ('A_B-09 is the first value.', 'A_B-09'),
    ('The last value is A_B-09.', 'A_B-09'),
    ('The label is (A_B-09).', 'A_B-09'),
    ('Позначка «A_B-09» залишилася.', 'A_B-09'),
    ('A_B-09: label', 'A_B-09'),
    ('Before\u00a0A_B-09\tbetween.', 'A_B-09'),
])
def test_exact_id_never_in_prose(value, token):
    pieces = literals.inline_parts(value)
    assert ''.join(text for _, text in pieces) == value
    assert token in ''.join(text for protect, text in pieces if protect)
    assert all(token not in text for protect, text in pieces if not protect)
    assert any(not protect for protect, _ in pieces)


@pytest.mark.parametrize('value', [
    'Read ordinary_words-09 today.', 'Read A_B today.', 'Read QX-17 today.',
    'Read A_B-09.txt today.', 'Read /folder/A_B-09 today.',
    'Read https://example.invalid/A_B-09 today.', 'Read A_B-09@example.invalid.',
    'Read A_B-09_more today.', 'Read A_B-09-10 today.',
    'Read АA_B-09 today.', 'Read A_B-09я today.', 'Read a_b-09 today.',
    'Read A_B-09://example.invalid today.', 'Read foo.A_B-09 today.',
])
def test_narrow_scope_does_not_split_other_words_or_paths(value):
    assert literals.inline_parts(value) == ((False, value),)


def test_explicit_and_unmarked_ranges_coexist():
    value = 'Read `x A_B-09` and A_C-10 now.'
    assert literals.inline_parts(value) == (
        (False, 'Read'), (True, ' `x A_B-09` '), (False, 'and'),
        (True, ' A_C-10 '), (False, 'now.'))


def test_adjacent_identifiers_and_spacing_stay_exact():
    value = 'Read A_B-09 \t C_D-10 now.'
    assert literals.inline_parts(value) == (
        (False, 'Read'), (True, ' A_B-09 \t C_D-10 '), (False, 'now.'))


def test_cancelled_before_plain_paragraph_scan():
    with pytest.raises(InterruptedError):
        literals.inline_parts('ordinary text', cancelled=lambda: True)


def test_identifier_limit(monkeypatch):
    monkeypatch.setattr(literals, 'MAX_IDENTIFIER_SPANS', 2, raising=False)
    with pytest.raises(ValueError, match='identifier allowance'):
        literals.inline_parts('A_B-09 A_B-10 A_B-11')


def test_explicit_code_does_not_consume_identifier_limit(monkeypatch):
    monkeypatch.setattr(literals, 'MAX_IDENTIFIER_SPANS', 1, raising=False)
    value = 'Read ` A_B-09 A_B-10 ` A_B-11 now.'
    assert ''.join(text for _, text in literals.inline_parts(value)) == value


@pytest.mark.parametrize('value', ['The value A_B-09 is a label.', 'Значення A_B-09 є позначкою.'])
def test_existing_markdown_capture_and_plain_mode(value):
    markdown = blocks(value, markdown=True)
    plain = blocks(value, markdown=False)
    assert ''.join(row['text'] for row in markdown) == value
    assert 'A_B-09' in ''.join(row['text'] for row in markdown if row['kind'] == 'literal')
    assert all('A_B-09' not in row['text'] for row in markdown if row['kind'] == 'paragraph')
    assert plain == [{'kind': 'paragraph', 'level': 0, 'text': value, 'origin': None}]


def test_heading_and_fence_scope_unchanged():
    value = '# Heading A_B-09\n```text\nA_B-09\n```\nRead this.'
    rows = blocks(value, markdown=True)
    assert ''.join(row['text'] for row in rows) == value
    assert [row['text'] for row in rows if row['kind'] == 'heading'] == ['Heading A_B-09']
    assert 'A_B-09\n' in [row['text'] for row in rows if row['kind'] == 'literal']
