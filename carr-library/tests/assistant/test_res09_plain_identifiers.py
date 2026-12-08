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


# Regression from real Hy-MT3 run 47994888479; no model required.
@pytest.mark.parametrize('markdown', [False, True])
@pytest.mark.parametrize('identifier', ['QX-17', 'A_B-09', 'DOC-42'])
@pytest.mark.parametrize('space', [' ', '\t', '\r\n', '\u00a0'])
@pytest.mark.parametrize('before,after', [
    ('The envelope was marked ', 'The engineer recorded it.'),
    ('Конверт мав позначку ', 'Інженер записав її.'),
])
def test_literal_period_survives_provider_leading_punctuation_loss(markdown, identifier, space, before, after):
    source = before + identifier + '.' + space + after
    parts = literals.inline_parts(source, markdown=markdown)
    assert ''.join(part for _, part in parts) == source
    assert (True, ' ' + identifier + '.' + space) in parts
    # The observed model omits leading period/whitespace; do not repair receipts.
    result = ''.join(part if literal else part.lstrip('. \t\r\n') for literal, part in parts)
    assert identifier + '.' + space + after in result


@pytest.mark.parametrize('markdown', [False, True])
@pytest.mark.parametrize('suffix', ['.txt', './/path', '.\\file', '.@user', '..suffix', '.\u0301'])
def test_compound_token_not_promoted(markdown, suffix):
    source = 'Read QX-17' + suffix + ' now.'
    assert literals.inline_parts(source, markdown=markdown) == ((False, source),)


@pytest.mark.parametrize('markdown', [False, True])
def test_non_sentence_identifier_preserves_existing_segmentation(markdown):
    assert literals.inline_parts('Read QX-17 now.', markdown=markdown) == (
        (False, 'Read'), (True, ' QX-17 '), (False, 'now.'))


@pytest.mark.parametrize('legacy', [False, True])
@pytest.mark.parametrize('with_origin', [False, True])
@pytest.mark.parametrize('value,old,new', [
    ('Read QX-17.',
     [('paragraph', 'Read'), ('literal', ' QX-17'), ('literal', '.')],
     [('paragraph', 'Read'), ('literal', ' QX-17.')]),
    ('QX-17. Перевірте запис.',
     [('literal', 'QX-17'), ('paragraph', '. Перевірте запис.')],
     [('literal', 'QX-17. '), ('paragraph', 'Перевірте запис.')]),
    ('QX-17.\nCheck the record.',
     [('literal', 'QX-17'), ('paragraph', '.\nCheck the record.')],
     [('literal', 'QX-17.\n'), ('paragraph', 'Check the record.')]),
])
def test_html_replays_saved_period_capture_without_rewriting_receipts(
        legacy, with_origin, value, old, new):
    # A multiline paragraph needs the full source-bound replay, not the
    # conservative physical-line fallback used by pre-origin rows.
    expected_combined = with_origin or '\n' not in value
    from copy import deepcopy
    from carr_library.assistant.translation_structure import _html_sections

    rows = [dict(kind=kind, level=0, text=text,
                 translated=text if kind == 'literal' else 'Derivative: ' + text)
            for kind, text in (old if legacy else new)]
    if with_origin:
        for row in rows:
            row['origin'] = None
    original = deepcopy(rows)
    rendered = list(_html_sections(rows, cancelled=lambda: False))
    assert rows == original
    assert ''.join(row['text'] for row in rendered) == value
    assert ''.join(row['translated'] for row in rendered) == ''.join(
        row['translated'] for row in original)
    if expected_combined:
        assert len(rendered) == 1
        assert rendered[0]['kind'] == 'paragraph'
    else:
        assert rendered == original


# Synthetic extension of the observed period seam failure; not inference.
@pytest.mark.parametrize('markdown', [False, True])
@pytest.mark.parametrize('identifier', ['QX-17', 'A_B-09', 'DOC-42'])
@pytest.mark.parametrize('mark', ['!', '?', '?!', '!!', '!?'])
@pytest.mark.parametrize('space', [' ', '\t', '\r\n', '\u00a0'])
@pytest.mark.parametrize('before,after', [
    ('Check ', 'Next record.'),
    ('Перевірте ', 'Наступний запис.'),
])
def test_terminal_marks_survive_leading_punctuation_loss(markdown, identifier, mark, space, before, after):
    source = before + identifier + mark + space + after
    doc = capture_text(source, markdown=markdown)
    parts, mask = parts_and_mask(source, doc)
    assert source_text(doc) == ''.join(parts) == source
    assert (False, ' ' + identifier + mark + space) in tuple(zip(mask, parts))
    output = ''.join(part.lstrip('!? \t\r\n\u00a0') if remote else part
                     for part, remote in zip(parts, mask))
    assert output == source


@pytest.mark.parametrize('markdown', [False, True])
@pytest.mark.parametrize('suffix', ['?query', '!important', '?!suffix', '?=1', '!!/path'])
def test_nonterminal_mark_suffix_does_not_extend_identifier(markdown, suffix):
    source = 'Read QX-17' + suffix + ' now.'
    assert literals.inline_parts(source, markdown=markdown) == (
        (False, 'Read'), (True, ' QX-17'), (False, suffix + ' now.'))


@pytest.mark.parametrize('markdown', [False, True])
@pytest.mark.parametrize('period,marks', [(False, False), (True, False), (True, True)])
@pytest.mark.parametrize('separator', [' ', '\r\n'])
def test_html_replays_three_identifier_policies(markdown, period, marks, separator):
    from copy import deepcopy
    from carr_library.assistant.translation_structure import _blocks, _html_sections
    source = 'Read QX-17.' + separator + 'Check A_B-09?!' + separator + 'Next record.'
    rows, _ = _blocks(source, markdown=markdown, identifier_sentence_period=period,
                      identifier_sentence_marks=marks)
    for row in rows:
        row['translated'] = row['text'] if row['kind'] == 'literal' else 'Derivative: ' + row['text']
    original = deepcopy(rows)
    literal = [row['text'] for row in rows if row['kind'] == 'literal']
    assert (' QX-17.' + separator in literal) == period
    assert (' A_B-09?!' + separator in literal) == marks
    result = list(_html_sections(rows, cancelled=lambda: False))
    assert rows == original
    assert len(result) == 1 and result[0]['kind'] == 'paragraph'
    assert result[0]['text'] == source
    assert result[0]['translated'] == ''.join(row['translated'] for row in rows)


def test_terminal_mark_scan_is_cooperatively_cancellable():
    calls = 0

    def stop():
        nonlocal calls
        calls += 1
        return calls >= 4

    with pytest.raises(InterruptedError):
        literals.inline_parts('Read QX-17' + '!' * 5000 + ' Next.', markdown=False,
                              cancelled=stop)


# Synthetic regression: balanced wrappers and internal terminal punctuation
# must not be sent as leading/trailing punctuation on separate prose requests.
@pytest.mark.parametrize('markdown', [False, True])
@pytest.mark.parametrize('left,right', [('"','"'), ("'","'"), ('«','»'),
    ('“','”'), ('‘','’'), ('(',')'), ('[',']'), ('{','}')])
@pytest.mark.parametrize('mark', ['.', '!', '?', '?!', '!!', '!?'])
@pytest.mark.parametrize('before,identifier,after', [
    ('Read', 'QX-17', 'Next record.'),
    ('Прочитайте', 'A_B-09', 'Наступний запис.'),
])
def test_wrapped_terminal_marks_are_exact_literals(markdown, left, right, mark,
                                                  before, identifier, after):
    core = left + identifier + mark + right
    source = before + ' ' + core + ' ' + after
    doc = capture_text(source, markdown=markdown)
    parts, mask = parts_and_mask(source, doc)
    assert source_text(doc) == ''.join(parts) == source
    assert (False, ' ' + core + ' ') in tuple(zip(mask, parts))
    # Emulate model trimming at both seams, without altering saved receipts.
    output = ''.join(part.strip(' .!?\"\'«»“”‘’()[]{}') + ('.' if part == after else '')
                     if remote else part for part, remote in zip(parts, mask))
    assert output == source


@pytest.mark.parametrize('markdown', [False, True])
@pytest.mark.parametrize('separator', [' ', '\t', '\r\n', '\u00a0'])
@pytest.mark.parametrize('period,marks,wrapped', [
    (True, True, True), (True, True, False),
    (True, False, False), (False, False, False),
])
def test_html_replays_all_wrapped_and_historical_policies(markdown, separator,
                                                          period, marks, wrapped):
    from copy import deepcopy
    from carr_library.assistant.translation_structure import _blocks, _html_sections
    source = 'Read «QX-17?!»' + separator + 'Next record.'
    rows, _ = _blocks(source, markdown=markdown, identifier_sentence_period=period,
                      identifier_sentence_marks=marks, identifier_wrapped_marks=wrapped)
    for row in rows:
        row['translated'] = row['text'] if row['kind'] == 'literal' else 'Derivative: ' + row['text']
    original = deepcopy(rows)
    assert any('«QX-17?!»' in row['text'] and row['kind'] == 'literal' for row in rows) == wrapped
    result = list(_html_sections(rows, cancelled=lambda: False))
    assert rows == original
    assert len(result) == 1 and result[0]['kind'] == 'paragraph'
    assert result[0]['text'] == source
    assert result[0]['translated'] == ''.join(row['translated'] for row in original)


@pytest.mark.parametrize('markdown', [False, True])
@pytest.mark.parametrize('source', [
    'Read QX-17?query now.', 'Read "QX-17?"suffix now.',
    'Read «QX-17?" next.', 'Read [QX-17?](path) next.',
    "Read foo'QX-17?' next.", 'Read "QX-17" next.',
    'Read "QX-17.." next.', 'Read QX-17.txt now.',
    r'Read \"QX-17?\" next.',
])
def test_wrapped_policy_does_not_expand_nonmatching_delimiters(markdown, source):
    assert literals.inline_parts(source, markdown=markdown) == literals.inline_parts(
        source, markdown=markdown, identifier_wrapped_marks=False)


def test_wrapped_terminal_scan_is_cooperatively_cancellable():
    calls = 0

    def stop():
        nonlocal calls
        calls += 1
        return calls >= 4

    with pytest.raises(InterruptedError):
        literals.inline_parts('Read «QX-17' + '!' * 5000 + '» Next.', markdown=False,
                              cancelled=stop)


# Outer punctuation after a balanced identifier with an inner terminal mark.
# This is a synthetic punctuation-loss probe, not model inference.
@pytest.mark.parametrize('markdown', [False, True])
@pytest.mark.parametrize('left,right', [('"','"'), ("'","'"), ('«','»'),
    ('“','”'), ('‘','’'), ('(',')'), ('[',']'), ('{','}')])
@pytest.mark.parametrize('outer', [',', ';', ':', '.', '!', '?'])
@pytest.mark.parametrize('before,identifier,after', [
    ('Read', 'QX-17', 'Next record.'), ('Прочитайте', 'A_B-09', 'Наступний запис.')])
def test_wrapped_outer_punctuation_is_literal(markdown, left, right, outer,
                                              before, identifier, after):
    core = left + identifier + '?!' + right + outer
    source = before + ' ' + core + ' ' + after
    doc = capture_text(source, markdown=markdown)
    parts, mask = parts_and_mask(source, doc)
    assert source_text(doc) == ''.join(parts) == source
    assert (False, ' ' + core + ' ') in tuple(zip(mask, parts))
    assert tuple(part for part, remote in zip(parts, mask) if remote) == (before, after)


@pytest.mark.parametrize('markdown', [False, True])
@pytest.mark.parametrize('suffix', ['.txt', ',suffix', ';x', ':80', '?query',
                                    '!important', '..', '?!', '/path', '(target)'])
def test_wrapped_outer_punctuation_does_not_extend_compounds(markdown, suffix):
    source = 'Read «QX-17?!»' + suffix + ' now.'
    assert literals.inline_parts(source, markdown=markdown) == literals.inline_parts(
        source, markdown=markdown, identifier_wrapped_suffix=False)


@pytest.mark.parametrize('markdown', [False, True])
@pytest.mark.parametrize('suffix', [False, True])
@pytest.mark.parametrize('with_origin', [False, True])
def test_html_replays_outer_punctuation_policy(markdown, suffix, with_origin):
    from copy import deepcopy
    from carr_library.assistant.translation_structure import _blocks, _html_sections
    # Starts with an inline literal so the pre-origin physical-line replay
    # also has an unambiguous edge.
    source = '«QX-17?!», Next record.'
    rows, _ = _blocks(source, markdown=markdown, identifier_wrapped_suffix=suffix)
    for row in rows:
        row['translated'] = row['text'] if row['kind'] == 'literal' else 'Derivative: ' + row['text']
        if not with_origin:
            row.pop('origin', None)
    original = deepcopy(rows)
    assert any(row['kind'] == 'literal' and '«QX-17?!», ' in row['text']
               for row in rows) == suffix
    result = list(_html_sections(rows, cancelled=lambda: False))
    assert rows == original
    assert ''.join(row['text'] for row in result) == source
    assert ''.join(row['translated'] for row in result) == ''.join(row['translated'] for row in rows)
    # The complete historical layout is reconstructed for source-bound rows.
    # Older pre-origin layouts may use the conservative fallback.
    if with_origin:
        assert len(result) == 1 and result[0]['kind'] == 'paragraph'
