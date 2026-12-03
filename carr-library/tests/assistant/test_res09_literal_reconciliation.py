"""Reconcile #934's narrow identifier scope with the shared backtick index."""
import random

import pytest
from carr_library.assistant import translation_literals as literals


@pytest.mark.parametrize('value', [
    'The value A_B-09 is a label, not a password.',
    'Значення A_B-09 є позначкою, а не паролем.',
    'Read (A_B-09).', 'Позначка «A_B-09» залишилася.',
    'A_B-09: label', 'Read A_B-09.', 'A_B-09',
    'Before\u00a0A_B-09\tbetween.',
    # Preserve the historical underscore identifier delimiter contract.
    'A_B-09:stream', 'A_B-09.//rest',
])
def test_exact_identifier(value):
    parts = literals.inline_parts(value)
    assert ''.join(part for _, part in parts) == value
    assert 'A_B-09' in ''.join(part for protected, part in parts if protected)
    assert all('A_B-09' not in part for protected, part in parts if not protected)


@pytest.mark.parametrize('value', [
    'Read ordinary_words-09 today.', 'Read A_B today.', 'Read QX-1 today.',
    'Read A_B-09.txt today.', 'Read /folder/A_B-09 today.',
    'Read https://example.invalid/A_B-09 today.', 'Read A_B-09@example.invalid.',
    'Read A_B-09_more today.', 'Read A_B-09-10 today.',
    'Read АA_B-09 today.', 'Read A_B-09я today.', 'Read a_b-09 today.',
    'Read A_B-09://example.invalid today.', 'Read foo.A_B-09 today.',
])
def test_narrow_scope(value):
    assert literals.inline_parts(value) == ((False, value),)


def test_explicit_code_and_identifier():
    value = 'Read `x A_B-09` and A_C-10 now.'
    assert literals.inline_parts(value) == (
        (False, 'Read'), (True, ' `x A_B-09` '), (False, 'and'),
        (True, ' A_C-10 '), (False, 'now.'))


def test_adjacent_identifiers():
    assert literals.inline_parts('Read A_B-09 \t C_D-10 now.') == (
        (False, 'Read'), (True, ' A_B-09 \t C_D-10 '), (False, 'now.'))


def test_cancelled_before_plain_scan():
    with pytest.raises(InterruptedError):
        literals.inline_parts('ordinary text', cancelled=lambda: True)


def test_cancelled_after_scan_without_matches():
    flags = iter([False, True])
    with pytest.raises(InterruptedError):
        literals.inline_parts('ordinary text', cancelled=lambda: next(flags))


def test_identifier_limit(monkeypatch):
    monkeypatch.setattr(literals, 'MAX_IDENTIFIER_SPANS', 2)
    with pytest.raises(ValueError, match='identifier allowance'):
        literals.inline_parts('A_B-09 A_B-10 A_B-11')


def test_explicit_code_does_not_consume_identifier_limit(monkeypatch):
    monkeypatch.setattr(literals, 'MAX_IDENTIFIER_SPANS', 1)
    value = 'Read ` A_B-09 A_B-10 ` A_B-11 now.'
    assert ''.join(part for _, part in literals.inline_parts(value)) == value


@pytest.mark.parametrize('single_line,expected', [(True, [None, None]), (False, [1, None])])
def test_retained_shared_index(single_line, expected):
    runs, following = literals.backtick_run_links('`one\r\n`', check=lambda: None,
                                                  run_limit=2, single_line=single_line)
    assert runs == [(0, 1), (6, 7)]
    assert following == expected


def test_generated_mixed_paragraphs_preserve_exact_source():
    rng = random.Random(901)
    fragments = ['text', 'текст', 'A_B-09', '`a C_D-12`', 'QX-17', '«E_F-11»',
                 'https://example.invalid/A_B-09', '(', ')', ' ', '\t', '\n', '🙂']
    for _ in range(500):
        value = ''.join(rng.choices(fragments, k=rng.randrange(1, 50)))
        assert ''.join(part for _, part in literals.inline_parts(value)) == value


@pytest.mark.parametrize('separator', [
    '\n', '\r', '\r\n', '\v', '\f', '\x1c', '\x1d', '\x1e', '\x85', '\u2028', '\u2029',
])
@pytest.mark.parametrize('single_line', [True, False])
def test_all_splitlines_boundaries(separator, single_line):
    value = '`first' + separator + '`second`'
    assert len(value.splitlines()) == 2
    runs, following = literals.backtick_run_links(
        value, check=lambda: None, run_limit=3, single_line=single_line)
    assert len(runs) == 3
    assert following == ([None, 2, None] if single_line else [1, 2, None])


@pytest.mark.parametrize('separator', [' ', '\t', '\u00a0', '\u200b'])
def test_non_line_break_keeps_same_line_links(separator):
    value = '`first' + separator + '`'
    assert len(value.splitlines()) == 1
    _, following = literals.backtick_run_links(
        value, check=lambda: None, run_limit=2, single_line=True)
    assert following == [1, None]



@pytest.mark.parametrize('token', ['QX-17', 'AB-00', 'ABCDEF-123456789012', 'XYZ-123'])
@pytest.mark.parametrize('frame', [
    '{}', 'The key {} identifies the record; do not change it.',
    'Ключ {} ідентифікує запис; не змінюйте його.',
    'Read ({}).', 'Позначка «{}» залишилася.', '{}: label',
    'Before\u00a0{}\tbetween.', 'Read {}.', 'Read [{}], then continue.',
    'Read {}! Continue.', 'Read {}? Continue.', 'Read {}\r\nnow.',
])
def test_short_code_is_exact_literal(token, frame):
    value = frame.format(token)
    parts = literals.inline_parts(value)
    assert ''.join(part for _, part in parts) == value
    assert token in ''.join(part for literal, part in parts if literal)
    assert all(token not in part for literal, part in parts if not literal)
    # Model double corrupts any exposed identifier. Only prose may reach it.
    output = ''.join(part if literal else part.replace(token, 'CORRUPTED') for literal, part in parts)
    assert token in output


@pytest.mark.parametrize('value', [
    'QX-1', 'A-17', 'ABCDEFG-17', 'QX-1234567890123', 'Qx-17', 'qx-17',
    'ordinary-17', 'CHAPTER-1', 'QX-17.txt', '/folder/QX-17',
    'https://example.invalid/QX-17', 'QX-17@example.invalid', 'QX-17_more',
    'QX-17-10', 'АQX-17', 'QX-17я', 'QX-17://example.invalid',
    'foo.QX-17', 'QX-17/other', 'QX-17\\file', 'QX-17\u0301',
    'QX-17:stream', 'QX-17.//rest', 'QX-17:suffix',
    'QX-17.\u0301', 'QX-17:\u0301', 'QX-17.\u200d', 'QX-17:\u200d',
    'QX-17.\u200b', 'QX-17:\u200b', '\u0301QX-17', 'QX-17\u200d', 'QX-17\u200b',
])
def test_does_not_expand_to_unreviewed_scope(value):
    value = 'Read ' + value + ' now.'
    assert literals.inline_parts(value) == ((False, value),)


def test_shared_limit(monkeypatch):
    monkeypatch.setattr(literals, 'MAX_IDENTIFIER_SPANS', 2)
    with pytest.raises(ValueError, match='identifier allowance'):
        literals.inline_parts('QX-17 A_B-09 AB-00')


def test_code_span_and_mixed_ids_share_existing_mask():
    value = 'Read `QX-17` and A_B-09 QX-18 now.'
    assert literals.inline_parts(value) == (
        (False, 'Read'), (True, ' `QX-17` '), (False, 'and'),
        (True, ' A_B-09 QX-18 '), (False, 'now.'))


def test_already_protected_code_not_counted_twice(monkeypatch):
    monkeypatch.setattr(literals, 'MAX_IDENTIFIER_SPANS', 1)
    value = 'Read `QX-17 AB-00` QX-18 now.'
    assert ''.join(part for _, part in literals.inline_parts(value)) == value
