"""Synthetic boundary tests around the real MiniLM adapter; no native inference."""
from types import SimpleNamespace
import pytest
from carr_library import semantic
from carr_library.search.semantic_windows import source_windows, TOKEN_LIMIT


VECTOR = [1.0] + [0.0] * 383
KEY = ('workspace', 'edition', 'revision', 'page')


def encoding(ids=None, mask=None, **kw):
    ids = [101, 42, 102] if ids is None else ids
    return SimpleNamespace(ids=ids, attention_mask=[1]*len(ids) if mask is None else mask,
                           overflowing=kw.pop('overflowing', []), **kw)


class Tokenizer:
    truncation = padding = None

    def __init__(self, value=None, change=None):
        self.value = value or encoding()
        self.change = change

    def encode(self, text, *, add_special_tokens):
        assert add_special_tokens is True
        if self.change:
            setattr(self, self.change, {'changed': True})
        return self.value


class Engine:
    def __init__(self, actual, output=None):
        self.model = SimpleNamespace(tokenizer=Tokenizer(actual))
        self.output = output
        self.calls = []

    def embed(self, texts, batch_size):
        self.calls.append(tuple(texts))
        return iter([VECTOR for _ in texts]) if self.output is None else self.output(texts)


def ranker(actual=None, complete=None, output=None, change=None):
    obj = object.__new__(semantic.OfflineSemanticRanker)
    obj.minimum_similarity = .25
    obj.tokenizer = Tokenizer(complete, change)
    obj.engine = Engine(actual, output)
    return obj


@pytest.mark.parametrize('actual', [
    encoding([101,42,102,77], [1,1,1]),
    encoding([101,42,102], [1,1,1,0]),
    encoding(mask=[1,2,1]),
    encoding(mask=[1,-1,1]),
    encoding(mask=[1,True,1]),
    encoding(mask=[1,1.0,1]),
    encoding(mask=[1,'1',1]),
    encoding([101,42,102]+[0]*126, [1,1,1]+[0]*126),
    encoding([101,42,102,False], [1,1,1,0]),
    encoding([101,42,102,-1], [1,1,1,0]),
    encoding([101,42,102,1.0], [1,1,1,0]),
    encoding([101,0,42,102], [1,0,1,1]),
    encoding([101,42,103], [1,1,1]),
    encoding(overflowing=[object()]),
])
def test_runtime_encoding_rejected_before_embedding(actual):
    obj = ranker(actual)
    with pytest.raises(ValueError):
        obj.rank('Джерело', [(KEY, 'Source')])
    assert obj.engine.calls == []


@pytest.mark.parametrize('ids', [[101,True,102], [101,42.0,102], [101,-1,102], [], [101,'42',102]])
def test_complete_ids_are_real_nonnegative_integers(ids):
    obj = ranker(encoding(ids), encoding(ids))
    with pytest.raises(ValueError):
        obj.rank('query', [(KEY, 'text')])
    assert obj.engine.calls == []


@pytest.mark.parametrize('changed', ['truncation','padding'])
def test_coverage_tokenizer_state_rechecked_after_encode(changed):
    obj = ranker(change=changed)
    with pytest.raises(ValueError):
        obj.rank('query', [(KEY,'text')])
    assert obj.engine.calls == []


@pytest.mark.parametrize('actual', [encoding(), encoding([101,42,102,0,0],[1,1,1,0,0]),
                                    encoding([0,0,101,42,102],[0,0,1,1,1])])
def test_valid_unpadded_and_contiguous_padding_keeps_rank(actual):
    obj = ranker(actual)
    assert obj.rank('query', [(KEY,'text')]) == [KEY]
    assert obj.engine.calls == [('query','text')]


def test_full_pinned_token_limit():
    ids = list(range(TOKEN_LIMIT))
    obj = ranker(encoding(ids), encoding(ids))
    assert obj.rank('query', [(KEY,'text')]) == [KEY]


@pytest.mark.parametrize('count', [0,1,3,2000])
def test_wrong_embedding_count_stops_after_first_surplus(count):
    seen = []
    def output(texts):
        for i in range(count):
            seen.append(i)
            yield VECTOR
    obj = ranker(output=output)
    with pytest.raises(ValueError, match='count mismatch'):
        obj.rank('query', [(KEY,'text')])
    assert len(seen) == min(count,3)


@pytest.mark.parametrize('length', [0,383,385,20_000])
def test_bad_vector_size_reads_at_most_one_surplus(length):
    seen = []
    def vector():
        for i in range(length):
            seen.append(i)
            yield 1.0
    with pytest.raises(ValueError):
        semantic._unit(vector())
    assert len(seen) == min(length,385)


def test_cancellation_between_adapter_yields():
    seen = []
    def output(texts):
        for i in range(len(texts)):
            seen.append(i)
            yield VECTOR
    obj = ranker(output=output)
    with pytest.raises(TimeoutError):
        obj.rank('query',[(KEY,'text')],cancelled=lambda: len(seen) == 1)
    assert seen == [0]


@pytest.mark.parametrize('special', [True,False,1.0,0.0,'1',2])
def test_source_window_rejects_non_integer_special_mask(special):
    e = encoding(offsets=[(0,0),(0,3),(0,0)],special_tokens_mask=[1,special,1])
    with pytest.raises(ValueError):
        source_windows(Tokenizer(e),'abc')


@pytest.mark.parametrize('ids', [[101,True,102],[101,42.0,102],[101,-1,102],[],[101,'42',102]])
def test_source_window_rejects_invalid_id_vector(ids):
    e = encoding(ids,offsets=[(0,0)]*len(ids),special_tokens_mask=[1]*len(ids))
    with pytest.raises(ValueError):
        source_windows(Tokenizer(e),'abc')


def test_source_window_keeps_exact_codepoints():
    raw='Київ, cafe\u0301, Žilina, 中文。'
    e=encoding(offsets=[(0,0),(0,len(raw)),(0,0)],special_tokens_mask=[1,0,1])
    assert source_windows(Tokenizer(e),raw)==((0,len(raw)),)
