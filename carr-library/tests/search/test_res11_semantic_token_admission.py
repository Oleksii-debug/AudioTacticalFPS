"""Synthetic tokenizer contracts, not actual MiniLM quality or weights."""
from hashlib import sha256
from types import ModuleType, SimpleNamespace
import sys

import pytest

from carr_library.search import semantic_windows as windows


class Tokenizer:
    truncation = padding = None

    def encode(self, text, add_special_tokens=True):
        assert add_special_tokens
        return SimpleNamespace(ids=[0, *([5] * len(text)), 2],
            offsets=[(0, 0), *((i, i + 1) for i in range(len(text))), (0, 0)],
            special_tokens_mask=[1, *([0] * len(text)), 1], overflowing=[])


@pytest.mark.parametrize('bad_id', [True, -1, 1.0, '5', 2**32])
def test_invalid_token_identity_rejected(bad_id):
    class Invalid(Tokenizer):
        def encode(self, text, add_special_tokens=True):
            result = super().encode(text, add_special_tokens)
            result.ids[1] = bad_id
            return result
    with pytest.raises(ValueError):
        windows.source_windows(Invalid(), 'Київ')


@pytest.mark.parametrize('mask', [True, False, 0.0, 1.0])
def test_mask_requires_exact_integer(mask):
    class Invalid(Tokenizer):
        def encode(self, text, add_special_tokens=True):
            result = super().encode(text, add_special_tokens)
            result.special_tokens_mask[1] = mask
            return result
    with pytest.raises(ValueError):
        windows.source_windows(Invalid(), 'Žilina')


@pytest.mark.parametrize('offset', [None, 0, '01', [0], [0, 1, 2]])
def test_offset_shape_rejected_with_contract_error(offset):
    class Invalid(Tokenizer):
        def encode(self, text, add_special_tokens=True):
            result = super().encode(text, add_special_tokens)
            result.offsets[1] = offset
            return result
    with pytest.raises(ValueError, match='offsets'):
        windows.source_windows(Invalid(), 'abc')


def test_empty_encoding_cannot_certify_token_budget():
    class Empty(Tokenizer):
        def encode(self, text, add_special_tokens=True):
            return SimpleNamespace(ids=[], offsets=[], special_tokens_mask=[], overflowing=[])
    with pytest.raises(ValueError):
        windows.source_windows(Empty(), 'Київ')


@pytest.mark.parametrize('raw', ['Київ žilina railway 中文 ' * 20, '\t \n',
                                'a' * 126, 'b' * 127])
def test_valid_partition_retains_original_codepoints(raw):
    tokenizer = Tokenizer()
    spans = windows.source_windows(tokenizer, raw)
    assert ''.join(raw[a:b] for a, b in spans) == raw
    assert spans[0][0] == 0 and spans[-1][1] == len(raw)
    assert all(b == c for (_, b), (c, _) in zip(spans, spans[1:]))
    assert all(len(tokenizer.encode(raw[a:b]).ids) <= windows.TOKEN_LIMIT for a, b in spans)


def test_crlf_never_split_between_windows():
    raw = 'x' * 126 + '\r\n' + 'y' * 126
    spans = windows.source_windows(Tokenizer(), raw)
    assert all(raw[b-1:b+1] != '\r\n' for _, b in spans)
    assert ''.join(raw[a:b] for a, b in spans) == raw
    assert all(len(Tokenizer().encode(raw[a:b]).ids) <= windows.TOKEN_LIMIT for a, b in spans)


def _thematic_double(monkeypatch, groups):
    # Only early cancellation is under test. Native search must not be called.
    module = ModuleType('carr_library.search.thematic')
    module.Passage = type('Passage', (), {})
    from carr_library.search.thematic import _source_id
    module._source_id = _source_id
    module._groups = groups
    def forbidden(*args, **kwargs):
        pytest.fail('cancelled search reached retrieval or ranking')
    module.search = module.search_hybrid = module.fuse_scoped_rankings = forbidden
    monkeypatch.setitem(sys.modules, module.__name__, module)
    return module.Passage, forbidden


def test_cancelled_empty_query_does_not_publish_empty_success(monkeypatch):
    stopped = False
    def groups(query):
        nonlocal stopped
        stopped = True
        return []
    _, forbidden = _thematic_double(monkeypatch, groups)
    with pytest.raises(TimeoutError):
        windows.search_windowed('A', [], ' ', tokenizer=Tokenizer(),
                                semantic_ranker=forbidden, cancelled=lambda: stopped)


def test_query_stop_wins_over_overlong_token_budget(monkeypatch):
    stopped = False
    Passage, forbidden = _thematic_double(monkeypatch, lambda _: [('query',)])
    p = Passage()
    p.workspace, p.work_id, p.edition_id, p.revision_id, p.passage_id = ('A', 'work', 'ed', 'rev', 'p')
    p.raw_page, p.start, p.end = 'Київ', 0, 4
    p.physical_index, p.segment_index = 1, None
    p.page_sha256 = sha256(p.raw_page.encode()).hexdigest()
    class Stop(Tokenizer):
        def encode(self, text, add_special_tokens=True):
            nonlocal stopped
            stopped = True
            return super().encode(text, add_special_tokens)
    with pytest.raises(TimeoutError):
        windows.search_windowed('A', [p], 'a' * 127, tokenizer=Stop(),
                                semantic_ranker=forbidden, cancelled=lambda: stopped)
