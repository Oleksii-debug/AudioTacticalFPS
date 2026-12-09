"""Semantic window admission before hashing; no real MiniLM inference."""
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace

import pytest

from carr_library.search import semantic_windows as windows
from carr_library.search.thematic import Passage


def passage(identity='p', raw='Київ — Žilina railway archive.'):
    return Passage('w', 'work', 'edition', 'revision', identity, 1, 0, len(raw),
                   raw, sha256(raw.encode()).hexdigest())


def forbidden(*args, **kwargs):
    pytest.fail('Rejected source reached hashing, tokenization or ranking')


class NeverTokenizer:
    truncation = padding = None
    encode = forbidden


def run(passages, **kwargs):
    return windows.search_windowed('w', passages, 'railway', tokenizer=NeverTokenizer(),
                                   semantic_ranker=forbidden, **kwargs)


@pytest.mark.parametrize('case', ['single', 'aggregate', 'duplicate', 'count'])
def test_scope_budget_precedes_any_page_hash(monkeypatch, case):
    if case == 'single':
        rows = [passage(raw='x' * 10_000_001)]
    elif case == 'aggregate':
        raw = 'я' * 5_000_001
        rows = [passage('a', raw), passage('b', raw)]
    elif case == 'duplicate':
        rows = [passage(), passage()]
    else:
        rows = [passage(str(i)) for i in range(windows.MAX_WINDOWS + 1)]
    monkeypatch.setattr(windows, 'sha256', forbidden)
    with pytest.raises(ValueError, match='duplicate or excessive source scope'):
        run(rows)


@pytest.mark.parametrize('bad', ['workspace', 'locator', 'offset'])
def test_late_structural_failure_precedes_hashing(monkeypatch, bad):
    p = passage('later')
    p = replace(p, **{'workspace': {'workspace': 'foreign'},
                       'locator': {'physical_index': 0},
                       'offset': {'end': len(p.raw_page) + 1}}[bad])
    monkeypatch.setattr(windows, 'sha256', forbidden)
    with pytest.raises(ValueError, match='unverified or foreign passage'):
        run([passage(), p])


@pytest.mark.parametrize('valid_digest', [True, False])
def test_stop_after_hash_wins_before_digest_verdict(monkeypatch, valid_digest):
    p = passage()
    if not valid_digest:
        p = replace(p, page_sha256='0' * 64)
    stopped = False
    def hashing(data):
        nonlocal stopped
        stopped = True
        return sha256(data)
    monkeypatch.setattr(windows, 'sha256', hashing)
    with pytest.raises(TimeoutError):
        run([p], cancelled=lambda: stopped)


@pytest.mark.parametrize('raw,digest', [('a\x00b', None), ('Київ', '0' * 64)])
def test_source_integrity_still_fails_before_tokenization(raw, digest):
    p = passage(raw=raw)
    if digest is not None:
        p = replace(p, page_sha256=digest)
    with pytest.raises(ValueError, match='unverified or foreign passage'):
        run([p])


def test_valid_multilingual_hash_and_exact_slice_reach_tokenizer(monkeypatch):
    p = passage(raw='Передмова. Žilina railway. Кінець.')
    start = p.raw_page.index('Žilina')
    end = start + len('Žilina railway')
    p = replace(p, start=start, end=end)
    calls = []
    class Tokenizer:
        truncation = padding = None
        def encode(self, text, add_special_tokens=True):
            calls.append(text)
            # Stop after observing the admitted exact source slice, before FTS.
            if text == p.raw_page[start:end]:
                raise StopIteration('admitted exact source')
            return SimpleNamespace(ids=[0, 5, 2], offsets=[(0, 0), (0, len(text)), (0, 0)],
                                   special_tokens_mask=[1, 0, 1], overflowing=[])
    with pytest.raises(StopIteration, match='admitted exact source'):
        windows.search_windowed('w', [p], 'railway', tokenizer=Tokenizer(), semantic_ranker=forbidden)
    assert calls == ['railway', 'Žilina railway']
