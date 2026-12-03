"""Standalone punctuation must not admit a component of a compound token."""
import pytest
from carr_library.assistant.translation_literals import inline_parts


@pytest.mark.parametrize('token', ['QX-17', 'A_B-09'])
@pytest.mark.parametrize('suffix', [':suffix', ':443', ':\\file', ':@user', ':\u0301', ':\u200d', './/path', '.\\file', '.@user', '.\u0301', '.\u200d', '..suffix', '::suffix'])
def test_compound_suffix_is_not_a_literal(token, suffix):
    value = 'Read ' + token + suffix + ' now.'
    assert inline_parts(value) == ((False, value),)


@pytest.mark.parametrize('token', ['QX-17', 'A_B-09'])
@pytest.mark.parametrize('frame', ['Read {}.', '{}: label', 'Read ({}).', 'Read {}. Next.', '«{}»', 'Read {}:\tlabel', 'Read {}.)', 'Read {}:»', 'Read `{}`:suffix', '{}:', '{}.'])
def test_standalone_or_explicit_code_stays_protected(token, frame):
    value = frame.format(token)
    parts = inline_parts(value)
    assert ''.join(part for _, part in parts) == value
    assert token in ''.join(part for literal, part in parts if literal)
    assert all(token not in part for literal, part in parts if not literal)
