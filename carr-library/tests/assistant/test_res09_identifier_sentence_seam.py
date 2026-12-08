"""Regression from actual Hy-MT3 run 47994888479; no model required."""
import pytest
from carr_library.assistant.translation_literals import inline_parts


@pytest.mark.parametrize('markdown', [False, True])
@pytest.mark.parametrize('identifier', ['QX-17', 'A_B-09', 'DOC-42'])
@pytest.mark.parametrize('space', [' ', '\t', '\r\n', '\u00a0'])
@pytest.mark.parametrize('before,after', [
    ('The envelope was marked ', 'The engineer recorded it.'),
    ('Конверт мав позначку ', 'Інженер записав її.'),
])
def test_literal_period_survives_provider_leading_punctuation_loss(markdown, identifier, space, before, after):
    source = before + identifier + '.' + space + after
    parts = inline_parts(source, markdown=markdown)
    assert ''.join(part for _, part in parts) == source
    assert (True, ' ' + identifier + '.' + space) in parts
    # The observed model omits leading period/whitespace; do not repair receipts.
    result = ''.join(part if literal else part.lstrip('. \t\r\n') for literal, part in parts)
    assert identifier + '.' + space + after in result


@pytest.mark.parametrize('markdown', [False, True])
@pytest.mark.parametrize('suffix', ['.txt', './/path', '.\\file', '.@user', '..suffix', '.\u0301'])
def test_compound_token_not_promoted(markdown, suffix):
    source = 'Read QX-17' + suffix + ' now.'
    assert inline_parts(source, markdown=markdown) == ((False, source),)


@pytest.mark.parametrize('markdown', [False, True])
def test_non_sentence_identifier_preserves_existing_segmentation(markdown):
    assert inline_parts('Read QX-17 now.', markdown=markdown) == (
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
