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
