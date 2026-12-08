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
