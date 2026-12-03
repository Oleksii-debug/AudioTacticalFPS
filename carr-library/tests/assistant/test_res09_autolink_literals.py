"""Narrow exact Markdown URI autolinks, not a general URL parser."""
import random

import pytest
from carr_library.assistant import translation_literals as literals


@pytest.mark.parametrize('link', [
    '<https://example.invalid/path?q=one&n=42#part>',
    '<http://example.invalid/українська>',
    '<HTTPS://example.invalid/%D0%90>',
    '<mailto:test@example.invalid>',
    '<MAILTO:test@example.invalid?subject=hello>',
    '<https://example.invalid/QX-17>',
])
@pytest.mark.parametrize('frame', ['Read {} now.', 'Читайте {} далі.'])
def test_autolink_is_never_transmitted(link, frame):
    value = frame.format(link)
    parts = literals.inline_parts(value)
    assert ''.join(part for _, part in parts) == value
    assert link in ''.join(part for literal, part in parts if literal)
    assert all(link not in part for literal, part in parts if not literal)
    # A hostile model double replaces every exposed URI.
    output = ''.join(part if literal else part.replace(link, 'CORRUPTED') for literal, part in parts)
    assert output == value


@pytest.mark.parametrize('value', [
    'Read https://example.invalid now.', 'Read <ftp://example.invalid> now.',
    'Read <https://> now.', 'Read <mailto:> now.',
    'Read <https://example.invalid now.', 'Read <https://two words> now.',
    'Read <https://a\u00a0b> now.', 'Read <https://a\x7fb> now.',
    'Read <https://a\nb> now.', 'Read <https://a`b> now.',
    r'Read \<https://example.invalid> now.',
    'Read <span> now.', 'Read <httpſ://example.invalid> now.',
])
def test_out_of_scope_stays_prose(value):
    assert literals.inline_parts(value) == ((False, value),)


def test_even_escape_prefix_and_surrounding_spacing():
    link = r'\\<https://example.invalid>'
    assert literals.inline_parts('Read ' + link + '\t now.') == (
        (False, 'Read'), (True, ' ' + link + '\t '), (False, 'now.'))


def test_code_takes_precedence_and_adjacent_links_merge(monkeypatch):
    monkeypatch.setattr(literals, 'MAX_AUTOLINK_SPANS', 2, raising=False)
    value = 'Read `<https://code.invalid>` <https://one.invalid> <https://two.invalid> now.'
    assert literals.inline_parts(value) == ((False, 'Read'), (True, value[4:-4]), (False, 'now.'))


def test_bound_is_independent_of_identifier_inventory(monkeypatch):
    monkeypatch.setattr(literals, 'MAX_AUTOLINK_SPANS', 1, raising=False)
    monkeypatch.setattr(literals, 'MAX_IDENTIFIER_SPANS', 1)
    value = 'A_B-09 <https://one.invalid>'
    assert ''.join(part for _, part in literals.inline_parts(value)) == value
    with pytest.raises(ValueError, match='autolink allowance'):
        literals.inline_parts(value + ' <https://two.invalid>')


@pytest.mark.parametrize('suffix', ['>', '', ' >'])
def test_long_candidate_can_cancel(suffix):
    calls = 0
    def stop():
        nonlocal calls
        calls += 1
        return calls >= 24
    with pytest.raises(InterruptedError):
        literals.inline_parts('Read <https://' + 'x' * 65536 + suffix, cancelled=stop)
    assert calls == 24


def test_long_link_and_following_malformed_candidate_are_lossless():
    link = '<https://' + 'x' * 12000 + '>'
    value = 'Read ' + link + ' then <https://broken'
    assert literals.inline_parts(value) == ((False, 'Read'), (True, ' ' + link + ' '),
                                           (False, 'then <https://broken'))


def test_generated_mixed_inputs_are_lossless():
    rng = random.Random(9011)
    fragments = ['text', 'текст', 'A_B-09', '`a C_D-12`', '<https://a.invalid>',
                 '<mailto:x@y.invalid>', '<https://broken', '>', '<', ' ', '\n', '\\', '🙂']
    for _ in range(1000):
        value = ''.join(rng.choices(fragments, k=rng.randrange(1, 50)))
        assert ''.join(part for _, part in literals.inline_parts(value)) == value


@pytest.mark.parametrize('link', ['<https://example.invalid/path?n=42>', '<editor@example.invalid>'])
def test_structure_uses_existing_receipts_and_preserves_old_job_numbering(link):
    from carr_library.assistant.translation_structure import (
        capture_text, parts_and_mask, section_results, source_text)
    from carr_library.assistant.translation_state import text_hash
    value = f'Read {link} now.'
    old = capture_text(value, markdown=False)
    assert parts_and_mask(value, old) == ((value,), (True,))
    document = capture_text(value, markdown=True)
    parts, mask = parts_and_mask(value, document)
    assert parts == ('Read', f' {link} ', 'now.')
    assert mask == (True, False, True)
    outputs = iter(['Читайте', 'зараз.'])
    receipts = []
    for index, (part, send) in enumerate(zip(parts, mask)):
        output = next(outputs) if send else part
        receipts.append({'index': index, 'source_sha256': text_hash(part),
                         'translation_sha256': text_hash(output), 'text': output,
                         'detected_source': None, 'operation_id': None,
                         'request_hash': None, 'response_sha256': None})
    rows = section_results(document, receipts)[0]['sections']
    assert source_text(document) == value == ''.join(row['text'] for row in rows)
    assert ''.join(row['translated'] for row in rows) == (
        f'Читайте {link} зараз.')


@pytest.mark.parametrize('address', [
    'editor@example.invalid', 'Editor+tag@sub.example.invalid',
    "o'neil@example.invalid", 'a_b@localhost', 'a@x',
    'x@' + 'a' * 63 + '.invalid', 'a!b#$%&*+/=?^_{|}~-@example.invalid',
])
@pytest.mark.parametrize('frame', ['Contact {} now.', 'Напишіть {} сьогодні.'])
def test_exact_email_literal(address, frame):
    link = '<' + address + '>'
    value = frame.format(link)
    parts = literals.inline_parts(value)
    assert ''.join(part for _, part in parts) == value
    assert any(literal and link in part for literal, part in parts)
    assert all('@' not in part for literal, part in parts if not literal)


@pytest.mark.parametrize('value', [
    'Read editor@example.invalid now.', 'Read <editor@> now.',
    'Read <@example.invalid> now.', 'Read <a@-example.invalid> now.',
    'Read <a@example-.invalid> now.', 'Read <a@example..invalid> now.',
    'Read <a@exa_mple.invalid> now.', 'Read <a@b@c> now.',
    'Read <a@b/path> now.', 'Read <a@b?subject=x> now.',
    'Read <a@b\n> now.', 'Read <a@b\x7f> now.',
    'Read <a@' + 'x'*64 + '> now.', 'Read <а@example.invalid> now.',
    r'Read \<a@example.invalid> now.', 'Read <a@example.invalid now.',
    'Read <tag> now.', 'Read <ftp://a@b> now.',
])
def test_non_email_stays_prose(value):
    assert literals.inline_parts(value) == ((False, value),)


def test_even_escape_and_code_precedence():
    value = r'Read `<a@b>` \\<x@y> now.'
    assert literals.inline_parts(value) == ((False, 'Read'), (True, value[4:-4]), (False, 'now.'))


def test_shared_limit_with_uris_and_code(monkeypatch):
    monkeypatch.setattr(literals, 'MAX_AUTOLINK_SPANS', 2)
    value = 'Read `<a@b>` <x@y> <https://example.invalid> now.'
    assert ''.join(part for _, part in literals.inline_parts(value)) == value
    with pytest.raises(ValueError, match='autolink allowance'):
        literals.inline_parts(value + ' <z@w>')


@pytest.mark.parametrize('suffix', ['@b>', '@b', '@b >'])
def test_long_email_candidate_can_cancel(suffix):
    calls = 0
    def stop():
        nonlocal calls
        calls += 1
        return calls >= 24
    with pytest.raises(InterruptedError):
        literals.inline_parts('Read <' + 'x' * 65536 + suffix, cancelled=stop)
    assert calls == 24


def test_mixed_lossless():
    rng = random.Random(9012)
    fragments = ['text', 'текст', '<a@b>', '<a@-b>', '<https://a.invalid>',
                 '`<x@y>`', '<a@b', '>', '<', ' ', '\n', '\\', '🙂', 'QX-17']
    for _ in range(1000):
        value = ''.join(rng.choices(fragments, k=rng.randrange(1, 50)))
        assert ''.join(part for _, part in literals.inline_parts(value)) == value
