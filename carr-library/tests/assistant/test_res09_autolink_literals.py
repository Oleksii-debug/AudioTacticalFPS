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


@pytest.mark.parametrize('url', [
    'https://example.invalid/path?q=one&n=42#part',
    'HTTP://example.invalid/українська', 'mailto:editor@example.invalid',
    'https://example.invalid/QX-17', 'https://example.invalid/%28x%29',
])
@pytest.mark.parametrize('label', ['Read more', 'Докладніше', 'More details'])
def test_inline_destination_and_markers_are_literal(url, label):
    value = f'Before [{label}]({url}) after.'
    parts = literals.inline_parts(value)
    assert parts == ((False, 'Before'), (True, ' ['), (False, label),
                     (True, f']({url}) '), (False, 'after.'))
    assert ''.join(part for _, part in parts) == value
    translated = ''.join(part if literal else 'X' for literal, part in parts)
    assert translated == f'X [X]({url}) X'


@pytest.mark.parametrize('value', [
    r'Before \[label](https://a.invalid) after.',
    'Before [label](https://) after.',
    'Before [label](https://a.invalid after.',
    'Before [label](https://a.invalid "title") after.',
    'Before [label](https://a.invalid/a(b) after.',
    'Before [label](ftp://a.invalid) after.',
    'Before [label](relative path) after.',
    'Before [label](https://a.invalid/\x7f) after.',
    'Before [label](https://a.invalid/\u00a0) after.',
    'Before [multi\nline](https://a.invalid) after.',
    'Before [multi\u2028line](https://a.invalid) after.',
])
def test_inline_unsupported_syntax_unchanged(value):
    assert literals.inline_parts(value) == ((False, value),)


def test_inline_code_wins_and_even_escape_is_retained():
    value = r'Before `[code](https://a.invalid)` \\[ label ](https://b.invalid) after.'
    assert literals.inline_parts(value) == (
        (False, 'Before'), (True, r' `[code](https://a.invalid)` \\[ '),
        (False, 'label'), (True, ' ](https://b.invalid) '), (False, 'after.'))


def test_inline_bound_and_code_precedence(monkeypatch):
    monkeypatch.setattr(literals, 'MAX_INLINE_LINK_SPANS', 1, raising=False)
    value = '`[code](https://a.invalid)` [one](https://b.invalid)'
    assert ''.join(part for _, part in literals.inline_parts(value)) == value
    with pytest.raises(ValueError, match='inline link allowance'):
        literals.inline_parts(value + ' [two](https://c.invalid)')


@pytest.mark.parametrize('suffix', [')', '', ' )'])
def test_inline_long_destination_can_cancel(suffix):
    calls = 0

    def stop():
        nonlocal calls
        calls += 1
        return calls >= 24

    with pytest.raises(InterruptedError):
        literals.inline_parts('Before [label](https://' + 'x'*65536 + suffix, cancelled=stop)
    assert calls == 24


def test_inline_mixed_lossless():
    rng = random.Random(9013)
    fragments = ['text', 'текст', '[label](https://a.invalid)', '[label](mailto:a@b)',
                 '`[label](https://a.invalid)`', '[label](https://broken', ']', '[',
                 ' ', '\n', '\\', '🙂', 'QX-17', '<a@b>']
    for _ in range(1000):
        value = ''.join(rng.choices(fragments, k=rng.randrange(1, 50)))
        assert ''.join(part for _, part in literals.inline_parts(value)) == value


@pytest.mark.parametrize('url', [
    'https://example.invalid/path?n=42', 'mailto:editor@example.invalid',
    '<https://example.invalid/a(b)?n=42>', '<mailto:editor@example.invalid>',
    'https://example.invalid/a(b(c))?n=42',
])
def test_inline_structure_preserves_destinations_and_old_receipt_numbering(url):
    from carr_library.assistant.translation_structure import (
        capture_text, parts_and_mask, section_results, source_text)
    from carr_library.assistant.translation_state import text_hash
    value = f'Read [the article]({url}) now.'
    old = capture_text(value, markdown=False)
    assert parts_and_mask(value, old) == ((value,), (True,))
    document = capture_text(value, markdown=True)
    parts, mask = parts_and_mask(value, document)
    assert parts == ('Read', ' [', 'the article', f']({url}) ', 'now.')
    assert mask == (True, False, True, False, True)
    outputs = iter(['Читайте', 'статтю', 'зараз.'])
    receipts = []
    for index, (part, send) in enumerate(zip(parts, mask)):
        output = next(outputs) if send else part
        receipts.append({'index': index, 'source_sha256': text_hash(part),
                         'translation_sha256': text_hash(output), 'text': output,
                         'detected_source': None, 'operation_id': None,
                         'request_hash': None, 'response_sha256': None})
    rows = section_results(document, receipts)[0]['sections']
    assert source_text(document) == value == ''.join(row['text'] for row in rows)
    assert ''.join(row['translated'] for row in rows) == f'Читайте [статтю]({url}) зараз.'


@pytest.mark.parametrize('url', [
    'https://example.invalid/path?n=42#part',
    'HTTP://example.invalid/українська',
    'mailto:editor@example.invalid',
    'https://example.invalid/a(b)',
    'https://example.invalid/a(b(c))',
    'https://example.invalid/%28x%29',
])
@pytest.mark.parametrize('label', ['Read more', 'Докладніше'])
def test_angle_destination_preserves_markers(url, label):
    value = f'Before [{label}](<{url}>) after.'
    parts = literals.inline_parts(value)
    assert parts == ((False, 'Before'), (True, ' ['), (False, label),
                     (True, f'](<{url}>) '), (False, 'after.'))
    assert ''.join(part if literal else 'X' for literal, part in parts) == f'X [X](<{url}>) X'


@pytest.mark.parametrize('value,expected', [
    (r'Before \[label](<https://a.invalid>) after.',
     ((False, r'Before \[label]('), (True, '<https://a.invalid>'), (False, ') after.'))),
    ('Before [label](<https://a.invalid> "title") after.',
     ((False, 'Before [label]('), (True, '<https://a.invalid> '), (False, '"title") after.'))),
    ('Before [label](<https://a.invalid> after.',
     ((False, 'Before [label]('), (True, '<https://a.invalid> '), (False, 'after.'))),
    ('Before [label](<https://a.invalid >) after.',
     ((False, 'Before [label](<https://a.invalid >) after.'),)),
    ('Before [label](<https://>) after.',
     ((False, 'Before [label](<https://>) after.'),)),
])
def test_angle_unsupported_syntax_retains_previous_policy(value, expected):
    assert literals.inline_parts(value) == expected


def test_angle_code_precedence_and_even_escape():
    value = r'Before `[code](<https://a.invalid>)` \\[ label ](<https://b.invalid/a(b)>) after.'
    assert literals.inline_parts(value) == (
        (False, 'Before'), (True, r' `[code](<https://a.invalid>)` \\[ '),
        (False, 'label'), (True, ' ](<https://b.invalid/a(b)>) '), (False, 'after.'))


def test_angle_and_plain_links_share_limit(monkeypatch):
    monkeypatch.setattr(literals, 'MAX_INLINE_LINK_SPANS', 1)
    with pytest.raises(ValueError, match='inline link allowance'):
        literals.inline_parts('[one](<https://a.invalid>) [two](https://b.invalid)')


@pytest.mark.parametrize('suffix', ['>)', '>', ''])
def test_angle_long_destination_cancels(suffix):
    calls = 0

    def stop():
        nonlocal calls
        calls += 1
        return calls >= 24

    with pytest.raises(InterruptedError):
        literals.inline_parts('[label](<https://' + 'x'*65536 + suffix, cancelled=stop)
    assert calls == 24


def test_angle_mixed_roundtrip():
    rng = random.Random(9014)
    fragments = ['text', 'текст', '[label](<https://a.invalid/a(b)>)',
                 '[label](https://a.invalid)', '<a@b>', '[', ']', '(', ')',
                 '[label](<https://broken', ' ', '\n', '\\', 'QX-17', '`code`']
    for _ in range(1000):
        value = ''.join(rng.choices(fragments, k=rng.randrange(1, 50)))
        assert ''.join(part for _, part in literals.inline_parts(value)) == value


@pytest.mark.parametrize('url', [
    'https://example.invalid/a(b)',
    'https://example.invalid/a(b(c))',
    'https://example.invalid/a(b)(c)?n=42#x',
    'HTTP://example.invalid/українська(текст)',
    'https://example.invalid/(a)/%28b%29',
    'mailto:editor(comment)@example.invalid',
    'https://example.invalid/' + '(' * 32 + 'x' + ')' * 32,
])
@pytest.mark.parametrize('label', ['Read more', 'Докладніше'])
def test_balanced_destination(url, label):
    value = f'Before [{label}]({url}) after.'
    parts = literals.inline_parts(value)
    assert parts == ((False, 'Before'), (True, ' ['), (False, label),
                     (True, f']({url}) '), (False, 'after.'))
    assert ''.join(part if literal else 'X' for literal, part in parts) == f'X [X]({url}) X'


@pytest.mark.parametrize('value', [
    'Before [label](https://a.invalid/(a) after.',
    'Before [label](https://a.invalid/(a(b)) after.',
    'Before [label](https://a.invalid/(a b)) after.',
    'Before [label](https://a.invalid/(a\n b)) after.',
    r'Before [label](https://a.invalid/\(a\)) after.',
    'Before [label](https://a.invalid/(a) "title") after.',
    'Before [label](https://a.invalid/' + '(' * 33 + 'x' + ')' * 34 + ' after.',
])
def test_balanced_unsupported_unchanged(value):
    assert literals.inline_parts(value) == ((False, value),)


def test_balanced_first_close_is_authoritative():
    value = 'Before [label](https://a.invalid/(a))) after.'
    assert literals.inline_parts(value) == (
        (False, 'Before'), (True, ' ['), (False, 'label'),
        (True, '](https://a.invalid/(a))'), (False, ') after.'))


def test_balanced_code_precedence_and_adjacent_links():
    value = 'Read `[skip](https://a.invalid/(x))` [one](https://b.invalid/(a)) [two](<https://c.invalid/(b)>) now.'
    parts = literals.inline_parts(value)
    assert tuple(part for literal, part in parts if not literal) == ('Read', 'one', 'two', 'now.')
    assert ''.join(part for _, part in parts) == value


def test_balanced_share_link_budget(monkeypatch):
    monkeypatch.setattr(literals, 'MAX_INLINE_LINK_SPANS', 1)
    with pytest.raises(ValueError, match='inline link allowance'):
        literals.inline_parts('[one](https://a.invalid/(a)) [two](<https://b.invalid/(b)>)')


@pytest.mark.parametrize('suffix', ['))', ')', ''])
def test_balanced_long_scan_cancels(suffix):
    calls = 0

    def stop():
        nonlocal calls
        calls += 1
        return calls >= 24

    with pytest.raises(InterruptedError):
        literals.inline_parts('[label](https://a.invalid/(' + 'x' * 65536 + suffix, cancelled=stop)
    assert calls == 24


def test_balanced_mixed_lossless():
    rng = random.Random(9015)
    fragments = ['text', 'текст', '[label](https://a.invalid/(a))',
                 '[label](https://a.invalid/(a(b)))', '[label](<https://a.invalid/(a)>)',
                 '[label](https://a.invalid/(', '(', ')', '[', ']', ' ', '\n', '\\', '`code`']
    for _ in range(1000):
        value = ''.join(rng.choices(fragments, k=rng.randrange(1, 50)))
        assert ''.join(part for _, part in literals.inline_parts(value)) == value



@pytest.mark.parametrize('level', range(1, 7))
@pytest.mark.parametrize('ending', ['\n', '\r\n', '\r', ''])
@pytest.mark.parametrize('words', [('Review', 'article', 'now'), ('Огляд', 'стаття', 'зараз')])
def test_heading_literal_chunks_and_single_semantic_heading(level, ending, words):
    import html
    import json
    from carr_library.assistant.translation_structure import (
        capture_text, export_structure, parts_and_mask, source_text)
    from carr_library.assistant.translation_state import text_hash
    first, label, last = words
    code = chr(96) + 'keep_this(12)' + chr(96)
    body = f'{first} {code} QX-17 [{label}](https://a.invalid/a(b)) <editor@example.invalid> {last}'
    value = '  ' + '#' * level + ' ' + body + ' ##' + ending
    doc = capture_text(value, markdown=True)
    sections = doc['documents'][0]['sections']
    assert source_text(doc) == value
    assert [row['text'] for row in sections if row['kind'] == 'heading'] == list(words)
    assert all(row['level'] == (level if row['kind'] == 'heading' else 0) for row in sections)
    parts, mask = parts_and_mask(value, doc)
    assert ''.join(parts) == value
    assert tuple(part for part, send in zip(parts, mask) if send) == words
    receipts = []
    for index, (part, send) in enumerate(zip(parts, mask)):
        output = 'X' if send else part
        receipts.append({'index': index, 'source_sha256': text_hash(part),
                         'translation_sha256': text_hash(output), 'text': output,
                         'detected_source': None, 'operation_id': None,
                         'request_hash': None, 'response_sha256': None})
    rendered = export_structure(doc, receipts)
    derivative = f'X {code} QX-17 [X](https://a.invalid/a(b)) <editor@example.invalid> X'
    data = json.loads(rendered['structured-translation.json'])
    rows = data['documents'][0]['sections']
    assert ''.join(row['text'] for row in rows) == value
    assert ''.join(row['translated'] for row in rows) == '  ' + '#' * level + ' ' + derivative + ' ##' + ending
    page = rendered['structured-bilingual.html']
    assert page.count(f'<section><h{level}>') == 1
    expected_html = html.escape(derivative).replace(code, '<code>keep_this(12)</code>')
    assert f'<h{level}>{expected_html}</h{level}>' in page
    assert '<pre> ##</pre>' in page
    # Even a rehashed literal response is not a permitted derivative.
    bad_index = next(i for i, send in enumerate(mask) if not send)
    receipts[bad_index]['text'] += 'changed'
    receipts[bad_index]['translation_sha256'] = text_hash(receipts[bad_index]['text'])
    with pytest.raises(ValueError, match='must remain unchanged'):
        export_structure(doc, receipts)


@pytest.mark.parametrize('body', [chr(96) + 'foo' + chr(96), 'QX-17', '<https://a.invalid/a>'])
def test_all_literal_heading_keeps_semantics_without_provider_request(body):
    import html
    from carr_library.assistant.translation_structure import (
        capture_text, export_structure, parts_and_mask)
    from carr_library.assistant.translation_state import text_hash
    value = '# ' + body + '\nText.'
    doc = capture_text(value, markdown=True)
    parts, mask = parts_and_mask(value, doc)
    assert tuple(part for part, send in zip(parts, mask) if send) == ('Text.',)
    receipts = [{'index': i, 'source_sha256': text_hash(part),
                 'translation_sha256': text_hash(part), 'text': part,
                 'detected_source': None, 'operation_id': None,
                 'request_hash': None, 'response_sha256': None}
                for i, part in enumerate(parts)]
    expected_html = '<code>foo</code>' if body == chr(96) + 'foo' + chr(96) else html.escape(body)
    assert '<section><h1>' + expected_html + '</h1>' in export_structure(doc, receipts)['structured-bilingual.html']


def test_historical_heading_chunks_are_not_resplit():
    from carr_library.assistant.translation_structure import (
        SCHEMA, export_structure, parts_and_mask, validate_structure)
    from carr_library.assistant.translation_state import text_hash
    body = 'Use ' + chr(96) + 'old' + chr(96)
    parts = ('## ', body, '\n')
    doc = {'schema': SCHEMA, 'documents': [{'title': 'Legacy heading', 'kind': 'selected-text',
            'context': None, 'sections': [
                {'kind': kind, 'level': level, 'text': part, 'origin': None}
                for (kind, level), part in zip((('literal', 0), ('heading', 2), ('literal', 0)), parts)]}]}
    value = ''.join(parts)
    assert validate_structure(doc, value) == doc
    assert parts_and_mask(value, doc) == (parts, (False, True, False))
    receipts = [{'index': i, 'source_sha256': text_hash(part),
                 'translation_sha256': text_hash(part), 'text': part,
                 'detected_source': None, 'operation_id': None,
                 'request_hash': None, 'response_sha256': None}
                for i, part in enumerate(parts)]
    assert '<section><h2>' + body + '</h2>' in export_structure(doc, receipts)['structured-bilingual.html']



def test_heading_closing_marker_reverse_scan_matches_old_grammar():
    import itertools
    import re
    from carr_library.assistant.translation_structure import _heading_body
    for n in range(7):
        for chars in itertools.product('a# \t\u2028', repeat=n):
            value = ''.join(chars)
            if re.fullmatch(r'#+[ \t]*', value):
                expected = ('', value)
            else:
                match = re.match(r'^(.*?)([ \t]+#+[ \t]*)$', value)
                expected = match.groups() if match else (value, '')
            assert _heading_body(value, cancelled=lambda: False) == expected


@pytest.mark.parametrize('value', ['x' + ' ' * 1000000, 'x' + '#' * 1000000,
                                   'x ' + '#' * 500000 + '\t' * 500000],
                         ids=['spaces', 'hashes', 'mixed'])
def test_heading_closing_marker_scan_cancellation(value):
    from carr_library.assistant.translation_structure import _heading_body
    calls = 0

    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 5

    with pytest.raises(InterruptedError):
        _heading_body(value, cancelled=cancelled)
    assert calls == 5


@pytest.mark.parametrize('value', ['x' + ' ' * 1000000 + 'a', 'x' + ' ' * 1000000 + '#',
                                   'x' + '#' * 1000000],
                         ids=['unclosed', 'closed', 'attached'])
def test_heading_closing_marker_long_values(value):
    from carr_library.assistant.translation_structure import _heading_body
    body, closing = _heading_body(value, cancelled=lambda: False)
    assert body + closing == value
    if value.endswith(' #'):
        assert body == 'x' and len(closing) == 1000001
    else:
        assert body == value and closing == ''


@pytest.mark.parametrize('url', [
    'https://example.invalid/photo.png',
    'HTTP://example.invalid/ілюстрація(2).png',
    'https://example.invalid/a(b(c)).png?n=42#x',
    '<https://example.invalid/a(b).png>',
    '<http://example.invalid/photo.png>',
])
@pytest.mark.parametrize('label', ['A crane', 'Журавель', ''])
def test_image_destination_and_markers_are_literal(url, label):
    value = f'Before ![{label}]({url}) after.'
    parts = literals.inline_parts(value)
    expected = ((False, 'Before'), (True, ' !['), (False, label),
                (True, f']({url}) '), (False, 'after.')) if label else (
                    (False, 'Before'), (True, f' ![]({url}) '), (False, 'after.'))
    assert parts == expected
    assert ''.join(part if literal else 'X' for literal, part in parts) == (
        f'X ![{"X" if label else ""}]({url}) X')


@pytest.mark.parametrize('value', [
    r'Before \![label](https://a.invalid) after.',
    'Before ![label](relative path) after.',
    'Before ![label](https://a.invalid "title") after.',
    'Before ![label](https://a.invalid/a(b) after.',
    'Before ![label](https://) after.',
    'Before [ ](relative path) after.',
    'Before [](https://a.invalid) after.',
    'Before [![label](https://a.invalid)](https://b.invalid) after.',
])
def test_unsupported_image_syntax_keeps_previous_policy(value):
    assert literals.inline_parts(value) == ((False, value),)


def test_image_code_precedence_and_even_escape():
    tick = chr(96)
    value = 'Before ' + tick + '![skip](https://a.invalid)' + tick + r' \\![ label ](https://b.invalid/a(b)) after.'
    assert literals.inline_parts(value) == (
        (False, 'Before'), (True, ' ' + tick + '![skip](https://a.invalid)' + tick + r' \\![ '),
        (False, 'label'), (True, ' ](https://b.invalid/a(b)) '), (False, 'after.'))


def test_image_shares_existing_link_budget(monkeypatch):
    monkeypatch.setattr(literals, 'MAX_INLINE_LINK_SPANS', 1)
    with pytest.raises(ValueError, match='inline link allowance'):
        literals.inline_parts('[one](https://a.invalid) ![two](https://b.invalid)')


@pytest.mark.parametrize('suffix', [')', '', ' )'])
def test_image_long_destination_cancels(suffix):
    calls = 0

    def stop():
        nonlocal calls
        calls += 1
        return calls >= 24

    with pytest.raises(InterruptedError):
        literals.inline_parts('![label](https://' + 'x'*65536 + suffix, cancelled=stop)
    assert calls == 24


def test_image_mixed_lossless():
    rng = random.Random(9016)
    fragments = ['text', 'текст', '![label](https://a.invalid/a(b))',
                 '![](<https://a.invalid/>)', '![label](https://broken',
                 '[label](https://a.invalid)', '!', '[', ']', ' ', '\n', '\\', chr(96)+'code'+chr(96)]
    for _ in range(1000):
        value = ''.join(rng.choices(fragments, k=rng.randrange(1, 50)))
        assert ''.join(part for _, part in literals.inline_parts(value)) == value


@pytest.mark.parametrize('ending', ['\n', '\r\n', '\r'])
@pytest.mark.parametrize('heading', [False, True])
@pytest.mark.parametrize('label,translated', [('A crane', 'Журавель'), ('Журавель', 'A crane'), ('', '')])
@pytest.mark.parametrize('url', ['https://example.invalid/a(b).png?n=42', '../assets/ілюстрація(2).png', '<assets/a(b)>', '#part', '<каталог книг/назва файла.png>', 'report.txt', 'звіт.pdf', '<назва файла.epub>', '<chapter 01.md>', 'report.txt?x=1', 'звіт.pdf#розділ', '<chapter 01.md?x=1#part>'])
def test_image_structure_roundtrip_and_literal_receipts(ending, heading, label, translated, url):
    import json
    from carr_library.assistant.translation_structure import (
        capture_text, export_structure, parts_and_mask, source_text)
    from carr_library.assistant.translation_state import text_hash
    prefix = '## ' if heading else ''
    value = prefix + f'First ![{label}]({url}) last.' + ending + ending + 'Next paragraph.'
    document = capture_text(value, markdown=True)
    parts, mask = parts_and_mask(value, document)
    assert source_text(document) == value == ''.join(parts)
    expected = ['First'] + ([label] if label else []) + ['last.', 'Next paragraph.']
    assert [part for part, send in zip(parts, mask) if send] == expected
    mapping = {'First': 'Перший', 'last.': 'останній.', 'Next paragraph.': 'Наступний абзац.'}
    if label:
        mapping[label] = translated
    receipts = []
    for index, (part, send) in enumerate(zip(parts, mask)):
        output = mapping[part] if send else part
        receipts.append({'index': index, 'source_sha256': text_hash(part),
                         'translation_sha256': text_hash(output), 'text': output,
                         'detected_source': None, 'operation_id': None,
                         'request_hash': None, 'response_sha256': None})
    rendered = export_structure(document, receipts)
    rows = json.loads(rendered['structured-translation.json'])['documents'][0]['sections']
    assert ''.join(row['text'] for row in rows) == value
    assert ''.join(row['translated'] for row in rows) == (
        prefix + f'Перший ![{translated}]({url}) останній.' + ending + ending + 'Наступний абзац.')
    assert rendered['structured-bilingual.html'].count('<section><h2>') == int(heading)
    assert '<img' not in rendered['structured-bilingual.html']
    literal = next(i for i, (part, send) in enumerate(zip(parts, mask)) if not send and url in part)
    receipts[literal]['text'] += 'changed'
    receipts[literal]['translation_sha256'] = text_hash(receipts[literal]['text'])
    with pytest.raises(ValueError, match='must remain unchanged'):
        export_structure(document, receipts)



@pytest.mark.parametrize('url', [
    'relative/path', './photo.png', '../assets/ілюстрація(2).png',
    '/docs/guide.md?x=42#part', '#розділ-2', '/', '#', './',
    'assets/', 'каталог/файл.png', 'assets/a(b(c)).png',
    '//example.invalid/a', '<../assets/a(b).png>', '<#part>',
    '<assets/>',
])
@pytest.mark.parametrize('marker,label', [('', 'Read more'), ('!', 'Журавель'), ('!', '')])
def test_local_destination_is_literal(url, marker, label):
    value = f'Before {marker}[{label}]({url}) after.'
    parts = literals.inline_parts(value)
    expected = ((False, 'Before'), (True, f' {marker}['), (False, label),
                (True, f']({url}) '), (False, 'after.')) if label else (
                    (False, 'Before'), (True, f' {marker}[]({url}) '), (False, 'after.'))
    assert parts == expected
    assert ''.join(part if literal else 'X' for literal, part in parts) == (
        f'X {marker}[{"X" if label else ""}]({url}) X')


@pytest.mark.parametrize('value', [
    'Before [label](relative path) after.', 'Before ![label](../a b) after.',
    'Before [label](ftp://example.invalid/a) after.',
    'Before [label](javascript:alert(1)) after.',
    'Before [label](assets/a(b) after.', 'Before [label](<assets/a) after.',
    'Before [label](assets/a "title") after.',
    'Before [label](assets/a\x7f) after.',
    r'Before \[label](assets/a) after.',
    'Before [label](plain) after.',
    'Before [label](' + 'a'*257 + '/b) after.',
])
def test_local_unsupported_syntax_does_not_expand_policy(value):
    assert literals.inline_parts(value) == ((False, value),)


def test_local_budget_and_code_precedence(monkeypatch):
    monkeypatch.setattr(literals, 'MAX_INLINE_LINK_SPANS', 1)
    tick = chr(96)
    value = tick + '[code](../file)' + tick + ' [one](./one)'
    assert ''.join(part for _, part in literals.inline_parts(value)) == value
    with pytest.raises(ValueError, match='inline link allowance'):
        literals.inline_parts(value + ' ![two](https://b.invalid)')


@pytest.mark.parametrize('suffix', [')', '', ' )'])
def test_local_long_destination_cancels(suffix):
    calls = 0

    def stop():
        nonlocal calls
        calls += 1
        return calls >= 24

    with pytest.raises(InterruptedError):
        literals.inline_parts('![label](../' + 'x'*65536 + suffix, cancelled=stop)
    assert calls == 24


def test_local_mixed_lossless():
    rng = random.Random(9017)
    tick = chr(96)
    fragments = ['text', 'текст', '![label](assets/a(b))', '[name](#part)',
                 '![](<../assets/>)', '![label](../broken', '[label](https://a.invalid)',
                 '!', '[', ']', ' ', '\n', '\\', tick+'code'+tick]
    for _ in range(1000):
        value = ''.join(rng.choices(fragments, k=rng.randrange(1, 50)))
        assert ''.join(part for _, part in literals.inline_parts(value)) == value


@pytest.mark.parametrize('url', ['<assets/my file.png>', '<../каталог/назва файла.pdf>', '<./chapter 1.md>', '</a b/c>', '<my docs/chapter 1.md>', '<каталог книг/назва файла.md>', '<assets/a (b c).png>'])
@pytest.mark.parametrize('marker,label', [('', 'Read more'), ('!', 'Журавель'), ('!', '')])
def test_local_angle_path_spaces(url, marker, label):
    value = f'Before {marker}[{label}]({url}) after.'
    parts = literals.inline_parts(value)
    expected = ((False,'Before'), (True, f' {marker}['), (False,label), (True,f']({url}) '), (False,'after.')) if label else ((False,'Before'), (True,f' {marker}[]({url}) '), (False,'after.'))
    assert parts == expected
    assert ''.join(part if literal else 'X' for literal,part in parts) == f'X {marker}[{"X" if label else ""}]({url}) X'


@pytest.mark.parametrize('value', ['[label](assets/my file.png)', '[label](<assets/a\nb>)', '[label](<assets/a\tb>)', '[label](<assets/a\u2028b>)', '[label](<assets/a\x00b>)', '[label](<https://example.invalid/a b>)', '[label](<mailto:a b@example.invalid>)', '[label](<ftp://assets/a b>)', '[label](< assets/a b>)', '[label](<assets/a b> "title")'])
def test_space_policy_stays_narrow(value):
    assert literals.inline_parts(value) == ((False,value),)


def test_long_local_angle_path_cancels():
    calls = 0

    def stop():
        nonlocal calls
        calls += 1
        return calls >= 24

    with pytest.raises(InterruptedError):
        literals.inline_parts('[label](<assets/'+'a '*65536+'b>)', cancelled=stop)
    assert calls == 24


@pytest.mark.parametrize('url', ['report.txt','звіт.pdf','read-me.MD','audio_01.wav','book.tar.gz','<назва файла.epub>','<chapter 01.md>','<chapter.md>','a.mp3','x.a','a'*256+'.txt'])
@pytest.mark.parametrize('marker,label',[('', 'Read more'), ('!', 'Ілюстрація'), ('!', '')])
def test_exact_filename(url,marker,label):
    value=f'Before {marker}[{label}]({url}) after.'
    parts=literals.inline_parts(value)
    expected=((False,'Before'),(True,f' {marker}['),(False,label),(True,f']({url}) '),(False,'after.')) if label else ((False,'Before'),(True,f' {marker}[]({url}) '),(False,'after.'))
    assert parts==expected
    assert ''.join(part if literal else 'X' for literal,part in parts)==f'X {marker}[{"X" if label else ""}]({url}) X'

@pytest.mark.parametrize('url',['plain','plain filename.txt','< plain.txt>','a.','a..','a.123','a.abcdefghijklmnopq','a'*257+'.txt','<a\tb.txt>','<a\nb.txt>','a.txt "title"','<a.txt)','a.txt>','javascript:alert(1)','a.txt\\','a.txt\x00'])
def test_unrecognized_filename(url):
    value=f'[label]({url})'
    assert literals.inline_parts(value)==((False,value),)

def test_filename_counts_against_shared_budget(monkeypatch):
    monkeypatch.setattr(literals,'MAX_INLINE_LINK_SPANS',1)
    with pytest.raises(ValueError,match='inline link allowance'):
        literals.inline_parts('[one](a.txt) [two](./a)')

def test_filename_code_precedence(monkeypatch):
    monkeypatch.setattr(literals,'MAX_INLINE_LINK_SPANS',1)
    assert literals.inline_parts('`[one](a.txt)` [two](b.txt)') == ((True,'`[one](a.txt)` ['),(False,'two'),(True,'](b.txt)'))



@pytest.mark.parametrize('url', [
    'report.txt?x=1', 'звіт.pdf#розділ-2', 'book.tar.gz?download=1#part',
    'a.md?', 'a.md#', 'a.md?x=(1)', 'chapter.md?name=%D0%90',
    '<назва файла.epub#розділ>', '<chapter 01.md?x=1#part>',
    'a'*256+'.txt?x=1', 'a.txt?path=../assets/a', 'a.txt?x=QX-17',
])
@pytest.mark.parametrize('marker,label', [('', 'Read more'), ('!', 'Ілюстрація'), ('!', '')])
def test_filename_query_fragment_is_literal(url, marker, label):
    value = f'Before {marker}[{label}]({url}) after.'
    parts = literals.inline_parts(value)
    expected = ((False, 'Before'), (True, f' {marker}['), (False, label),
                (True, f']({url}) '), (False, 'after.')) if label else (
                    (False, 'Before'), (True, f' {marker}[]({url}) '), (False, 'after.'))
    assert parts == expected
    assert ''.join(part if literal else 'X' for literal, part in parts) == (
        f'X {marker}[{"X" if label else ""}]({url}) X')


@pytest.mark.parametrize('url', [
    'plain?x=1', 'plain#part', 'a.123?x=1', 'a.abcdefghijklmnopq#part',
    'a'*257+'.txt?x=1', 'a.txt?x=a b', 'a.txt?x=1 "title"',
    'a.txt?x=(1', '<a.txt?x=1)', '<a.txt?x=1\nb>', 'a.txt?x=\x00',
    'javascript:alert.txt?x=1', 'ftp://host/a.txt?x=1',
])
def test_filename_query_does_not_weaken_existing_limits(url):
    value = f'[label]({url})'
    assert literals.inline_parts(value) == ((False, value),)


def test_filename_query_respects_code_and_shared_budget(monkeypatch):
    monkeypatch.setattr(literals, 'MAX_INLINE_LINK_SPANS', 1)
    tick = chr(96)
    value = tick + '[code](a.txt?x=1)' + tick + ' [label](b.md#part)'
    assert literals.inline_parts(value) == (
        (True, tick + '[code](a.txt?x=1)' + tick + ' ['), (False, 'label'), (True, '](b.md#part)'))
    with pytest.raises(ValueError, match='inline link allowance'):
        literals.inline_parts(value + ' ![two](c.png?x=2)')


@pytest.mark.parametrize('suffix', [')', '', ' )'])
def test_filename_query_long_destination_cancels(suffix):
    calls = 0

    def stop():
        nonlocal calls
        calls += 1
        return calls >= 24

    with pytest.raises(InterruptedError):
        literals.inline_parts('[label](a.txt?x=' + 'a'*65536 + suffix, cancelled=stop)
    assert calls == 24
