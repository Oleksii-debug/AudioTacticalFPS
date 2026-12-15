"""Synthetic tokenizer offsets: no model or grapheme-segmentation claim."""
from types import SimpleNamespace

import pytest
from carr_library.search.semantic_windows import (
    SemanticCapacityExceeded, TOKEN_LIMIT, _encoding, source_windows,
)


class OffsetTokenizer:
    truncation = padding = None

    def encode(self, text, add_special_tokens=True):
        assert add_special_tokens
        offsets = [(i, i + 1) for i in range(len(text))]
        return SimpleNamespace(ids=list(range(len(offsets) + 2)),
            offsets=[(0, 0), *offsets, (0, 0)],
            special_tokens_mask=[1, *([0] * len(offsets)), 1], overflowing=[])


@pytest.mark.parametrize('joiner', ['\u200c', '\u200d', '\u2060'])
@pytest.mark.parametrize('side', [0, 1])
@pytest.mark.parametrize('letter', ['م', 'क', 'ї'])
def test_join_control_does_not_become_window_edge(joiner, side, letter):
    # 128 code points -> 130 synthetic tokens. The unprotected midpoint
    # falls immediately before or after a join control.
    position = 64 - side
    raw = letter * position + joiner + letter * (127 - position)
    tokenizer = OffsetTokenizer()
    spans = source_windows(tokenizer, raw, max_windows=2)
    assert len(spans) == 2
    cut = spans[0][1]
    assert cut not in (position, position + 1)
    assert spans == ((0, cut), (cut, len(raw)))
    assert ''.join(raw[a:b] for a, b in spans) == raw
    assert all(_encoding(tokenizer, raw[a:b])[0] <= TOKEN_LIMIT for a, b in spans)


@pytest.mark.parametrize('joiner', ['\u200c', '\u200d', '\u2060'])
def test_no_safe_cut_reports_capacity_instead_of_breaking_joiner(joiner):
    raw = ('a' + joiner) * 64 + 'b'
    with pytest.raises(SemanticCapacityExceeded, match='budget'):
        source_windows(OffsetTokenizer(), raw)


@pytest.mark.parametrize('raw', ['a' * 128, 'а' * 63 + '\n' + 'б' * 64,
    'a' * 63 + '\r\n' + 'b' * 63, 'a' * 64 + '\u0301' + 'b' * 63])
def test_other_source_boundaries_are_preserved(raw):
    tokenizer = OffsetTokenizer()
    spans = source_windows(tokenizer, raw)
    assert ''.join(raw[a:b] for a, b in spans) == raw
    assert all(_encoding(tokenizer, raw[a:b])[0] <= TOKEN_LIMIT for a, b in spans)
    assert spans[0][0] == 0 and spans[-1][1] == len(raw)
    for (_, end), (start, _) in zip(spans, spans[1:]):
        assert end == start
        assert raw[end-1:end+1] != '\r\n'
        assert raw[end] != '\u0301'
