"""Cache boundary regressions; no neural inference or source authorization claims."""
from fractions import Fraction
from hashlib import sha256
import json

import pytest

from carr_library.semantic_cache import CacheBudget, EmbeddingCache, _vector, content_identity

MODEL = 'a' * 64
LOCATOR = ('бібліотека', 'видання', 'revision', 'window')
UNIT = (1.0,) + (0.0,) * 383


@pytest.mark.parametrize('position', range(4))
@pytest.mark.parametrize('surrogate', ['\ud800', '\udfff'])
def test_invalid_unicode_source_locator(position, surrogate):
    locator = list(LOCATOR)
    locator[position] += surrogate
    with pytest.raises(ValueError, match='UTF-8'):
        content_identity(MODEL, 'source', tuple(locator))


def test_invalid_unicode_text_reports_same_boundary():
    with pytest.raises(ValueError, match='UTF-8'):
        content_identity(MODEL, '\ud800')


def test_valid_unicode_identity_is_unchanged():
    text = 'Ґрунт, Straße, čaj, 日本語, 😀'
    expected = sha256(json.dumps([MODEL, 'source', LOCATOR, sha256(text.encode()).hexdigest()],
                                 ensure_ascii=True, separators=(',', ':')).encode('ascii')).hexdigest()
    assert content_identity(MODEL, text, LOCATOR) == expected
    assert content_identity(MODEL, text) != expected
    for pos in range(4):
        changed = tuple(value + '-new' if index == pos else value
                        for index, value in enumerate(LOCATOR))
        assert content_identity(MODEL, text, changed) != expected


@pytest.mark.parametrize('invalid', [False, 0, '', [], {}, ()])
def test_falsey_invalid_budget_is_not_replaced(tmp_path, invalid):
    with pytest.raises(ValueError, match='validated embedding cache budget'):
        EmbeddingCache(tmp_path / 'cache', MODEL, budget=invalid)
    assert not (tmp_path / 'cache').exists()


def test_none_and_validated_budgets_are_admitted(tmp_path):
    assert EmbeddingCache(tmp_path / 'cache', MODEL).budget == CacheBudget()
    budget = CacheBudget(max_entries=2)
    assert EmbeddingCache(tmp_path / 'cache', MODEL, budget=budget).budget is budget
    assert not (tmp_path / 'cache').exists()


@pytest.mark.parametrize('invalid', [
    (True,) + (0,) * 383,
    (1,) + (False,) * 383,
    ('1',) + ('0',) * 383,
    (b'1',) + (b'0',) * 383,
    '1' + '0' * 383,
    None,
    (1+0j,) + (0,) * 383,
    (10**400,) + (0,) * 383,
    (float('nan'),) + (0,) * 383,
    (float('inf'),) + (0,) * 383,
    (0,) * 384,
    UNIT[:-1],
    UNIT + (0,),
])
def test_invalid_vector_is_not_coerced(invalid):
    with pytest.raises(ValueError, match='normalized finite MiniLM vector'):
        _vector(invalid)


@pytest.mark.parametrize('valid', [UNIT, (1,) + (0,) * 383,
                                  (Fraction(1),) + (Fraction(0),) * 383])
def test_valid_real_vector_unchanged(valid):
    assert _vector(iter(valid)) == UNIT


def test_unbounded_vector_reads_only_one_extra_element():
    count = 0
    def entries():
        nonlocal count
        while True:
            count += 1
            yield 1 if count == 1 else 0
    with pytest.raises(ValueError, match='normalized finite MiniLM vector'):
        _vector(entries())
    assert count == 385


def test_invalid_first_write_never_creates_cache(tmp_path):
    cache = EmbeddingCache(tmp_path / 'cache', MODEL)
    with pytest.raises(ValueError, match='normalized finite MiniLM vector'):
        cache.put_many({'b' * 64: ('1',) + ('0',) * 383})
    assert not cache.directory.exists()


def test_invalid_mixed_batch_does_not_modify_existing_cache(tmp_path):
    cache = EmbeddingCache(tmp_path / 'cache', MODEL)
    assert cache.put_many({'b' * 64: UNIT})
    original = cache.path.read_bytes()
    with pytest.raises(ValueError, match='normalized finite MiniLM vector'):
        cache.put_many({'c' * 64: UNIT, 'd' * 64: (True,) + (0,) * 383})
    assert cache.path.read_bytes() == original
    assert cache.get_many(['b' * 64, 'c' * 64, 'd' * 64]) == {'b' * 64: UNIT}
    assert cache.available


def test_valid_multilingual_keys_reopen_with_exact_revision_and_workspace(tmp_path):
    cache = EmbeddingCache(tmp_path / 'cache', MODEL)
    text = 'Ґрунт, Straße, čaj, 日本語, 😀'
    original = content_identity(MODEL, text, LOCATOR)
    other = content_identity(MODEL, text, ('other', *LOCATOR[1:]))
    revised = content_identity(MODEL, text, (*LOCATOR[:2], 'revision-2', LOCATOR[3]))
    query = content_identity(MODEL, text)
    assert len({original, other, revised, query}) == 4
    assert cache.put_many({original: UNIT, query: UNIT})
    reopened = EmbeddingCache(tmp_path / 'cache', MODEL)
    assert reopened.get_many([original, other, revised, query]) == {original: UNIT, query: UNIT}
    assert reopened.available
    raw = reopened.path.read_bytes()
    assert text.encode() not in raw
    assert LOCATOR[0].encode() not in raw
