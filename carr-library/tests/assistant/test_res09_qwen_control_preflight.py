"""Source-only regression: reject reserved controls before Qwen segmentation."""
import itertools
import re

import pytest

from carr_library.assistant import translation_qwen as qwen


@pytest.mark.parametrize('marker,offset', [
    ('<|im_start|>', 1525), ('<|im_start|>', 1526),
    ('<|endoftext|>', 1524), ('<|endoftext|>', 1525), ('<|endoftext|>', 1526),
    ('<|fim_prefix|>', 1523), ('<|fim_prefix|>', 1526),
    ('<|fim_middle|>', 1523), ('<|fim_middle|>', 1526),
    ('<|fim_suffix|>', 1523), ('<|fim_suffix|>', 1526),
    ('<|file_sep|>', 1525), ('<|repo_name|>', 1524),
    ('<|' + 'x' * 3000 + '|>', 1200),
], ids=[f'boundary-{i}' for i in range(14)])
def test_reserved_control_cannot_be_hidden_by_chunk_boundary(marker, offset):
    original = 'a' * offset + marker + 'b' * 1000
    assert re.search(r'<\|[^\r\n]*?\|>', original)
    with pytest.raises(ValueError, match='reserved model control tokens'):
        qwen.split_text(original)


@pytest.mark.parametrize('original', [
    'plain <| incomplete', 'plain |>', '<|>', '<|abc\nxyz|>', '<|abc\rxyz|>',
    '  \t\r\n', 'Олена прочитала 17 книжок. ' * 200,
    '🙂' * 2000, 'a' * 5000,
    ('text <| incomplete\n' * 1000),
])
def test_ordinary_or_incomplete_control_text_retains_exact_bytes(original):
    assert not re.search(r'<\|[^\r\n]*?\|>', original)
    parts = qwen.split_text(original)
    assert ''.join(parts).encode('utf-8') == original.encode('utf-8')
    for part in parts:
        if part.strip():
            for source, target in [('en', 'uk'), ('uk', 'en')]:
                assert len(qwen.wire(part, source, target)['prompt'].encode('utf-8')) + 64 <= qwen.MAX_PROMPT_TOKENS


@pytest.mark.parametrize('original', ['<|im_end|>', '  text <|im_start|>  ',
                                     'first\n<|control|>', 'text\x00tail'])
def test_invalid_source_fails_before_constructing_a_prompt(original, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail('invalid complete source reached prompt construction')
    monkeypatch.setattr(qwen, 'messages', unexpected)
    with pytest.raises(ValueError, match='reserved model control tokens'):
        qwen.split_text(original)


def test_linear_control_recognition_matches_previous_grammar():
    oracle = re.compile(r'<\|[^\r\n]*?\|>')
    for width in range(7):
        for characters in itertools.product('<|>x\r\n', repeat=width):
            value = ''.join(characters)
            assert qwen._contains_control(value) == bool(oracle.search(value)), repr(value)
    for value in ('<|abc\u2028def|>', '<|abc\x00def|>', '<|' * 100_000,
                  '<|' * 100_000 + '|>', 'x\n' * 100_000 + '<|x|>'):
        expected = value.endswith('|>')
        assert qwen._contains_control(value) == expected


@pytest.mark.parametrize('identifier', ['QX-17', 'A_B-09', 'LAB_007', 'AB-123-CD'])
@pytest.mark.parametrize('tail', [1, 2, 3])
def test_exact_identifier_survives_forced_nonwhitespace_boundary(identifier, tail):
    # Discover the byte-budget boundary without hard-coding the prompt length.
    capacity = len(qwen.split_text('.' * 4000)[0])
    original = '.' * (capacity - tail) + identifier + '.' * 100
    parts = qwen.split_text(original)
    assert ''.join(parts) == original
    assert sum(part.count(identifier) for part in parts) == 1
    for part in parts:
        if part.strip():
            for source, target in [('en', 'uk'), ('uk', 'en')]:
                qwen.wire(part, source, target)


@pytest.mark.parametrize('identifier', ['A' * 3000 + '-17', 'A_' + '7' * 3000],
                         ids=['long-hyphen', 'long-underscore'])
@pytest.mark.parametrize('prefix', ['', 'ordinary text. '])
def test_identifier_that_cannot_fit_is_refused(identifier, prefix):
    with pytest.raises(ValueError, match='exact source identifier'):
        qwen.split_text(prefix + identifier)


def test_multiple_exact_identifiers_remain_intact_across_chunks():
    capacity = len(qwen.split_text('.' * 4000)[0])
    identifiers = ['QX-17', 'A_B-09', 'LAB_007']
    original = ''.join('.' * (capacity - 2) + item + ' ' for item in identifiers)
    parts = qwen.split_text(original)
    assert ''.join(parts) == original
    for item in identifiers:
        assert sum(part.count(item) for part in parts) == 1


@pytest.mark.parametrize('identifier', ['QX-17', 'A_B-09', 'LAB_007', 'AB-123-CD'])
def test_legacy_splitter_retains_historical_boundary(identifier):
    capacity = len(qwen.legacy_split_text('.' * 4000)[0])
    original = '.' * (capacity - 2) + identifier + '.' * 100
    historical = (original[:capacity], original[capacity:])
    assert qwen.legacy_split_text(original) == historical
    assert qwen.split_text(original) != historical
    assert ''.join(qwen.split_text(original)) == original
