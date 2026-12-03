"""Scope identity checks before tokenization and RRF; no actual model inference."""
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace

import pytest
from carr_library.search import semantic_windows as windows, thematic
from carr_library.search._vendor.rifflux import rrf

BAD_IDS = [pytest.param(' ', id='blank'), pytest.param('\ud800', id='surrogate')]
BAD_WORKSPACES = BAD_IDS + [pytest.param('w\x00', id='nul'), pytest.param('w' * 257, id='oversize')]
KEY = ('w', 'edition', 'revision', 'page')
RAW = 'Київ — архів. Žilina railway.'
PASSAGE = thematic.Passage('w', 'work', 'edition', 'revision', 'page', 1,
                           0, len(RAW), RAW, sha256(RAW.encode()).hexdigest())


def forbidden(*args, **kwargs):
    pytest.fail('Invalid identity reached tokenization, model or rank fusion')


class NeverTokenizer:
    truncation = padding = None
    encode = forbidden


@pytest.mark.parametrize('bad', BAD_WORKSPACES)
@pytest.mark.parametrize('query', ['', 'railway'])
def test_window_scope_rejected_even_without_passages(bad, query):
    with pytest.raises(ValueError, match='scope or budget'):
        windows.search_windowed(bad, [], query, tokenizer=NeverTokenizer(), semantic_ranker=forbidden)


@pytest.mark.parametrize('field', ['work_id', 'edition_id', 'revision_id', 'passage_id'])
@pytest.mark.parametrize('bad', BAD_IDS)
def test_invalid_passage_identity_never_reaches_tokenizer(field, bad):
    with pytest.raises(ValueError, match='unverified or foreign passage'):
        windows.search_windowed('w', [PASSAGE, replace(PASSAGE, **{field: bad})], 'railway',
                                tokenizer=NeverTokenizer(), semantic_ranker=forbidden)


@pytest.mark.parametrize('bad', BAD_WORKSPACES)
def test_fusion_rejects_malformed_empty_workspace(monkeypatch, bad):
    monkeypatch.setattr(rrf, 'rrf_fuse', forbidden)
    with pytest.raises(ValueError, match='explicit workspace'):
        thematic.fuse_scoped_rankings(bad, [], [], [])


@pytest.mark.parametrize('index', [1, 2, 3])
@pytest.mark.parametrize('bad', BAD_IDS)
def test_fusion_rejects_malformed_locator(monkeypatch, index, bad):
    monkeypatch.setattr(rrf, 'rrf_fuse', forbidden)
    key = KEY[:index] + (bad,) + KEY[index + 1:]
    with pytest.raises(ValueError, match='invalid or foreign locator'):
        thematic.fuse_scoped_rankings('w', [key], [key], [])


@pytest.mark.parametrize('bad', BAD_WORKSPACES)
def test_fusion_rejects_invalid_work_before_ranking(monkeypatch, bad):
    monkeypatch.setattr(rrf, 'rrf_fuse', forbidden)
    with pytest.raises(ValueError, match='invalid trusted work identities'):
        thematic.fuse_scoped_rankings('w', [KEY], [KEY], [], work_ids={KEY: bad})


class Tokenizer:
    truncation = padding = None
    def encode(self, text, add_special_tokens=True):
        offsets = [(i, i + 1) for i in range(len(text))]
        return SimpleNamespace(ids=list(range(len(text) + 2)), offsets=[(0, 0), *offsets, (0, 0)],
                               special_tokens_mask=[1, *([0] * len(text)), 1], overflowing=[])


def test_unicode_identity_and_exact_source_survive():
    p = replace(PASSAGE, workspace='Бібліотека', work_id='dielo', edition_id='видання-2',
                revision_id='révision', passage_id='strana-1')
    seen = []
    def rank(query, candidates):
        seen.extend(candidates)
        return [key for key, _ in candidates]
    hits = windows.search_windowed(p.workspace, [p], 'railway', tokenizer=Tokenizer(), semantic_ranker=rank)
    assert len(seen) == len(hits) == 1
    hit, = hits
    assert hit['edition_id'] == p.edition_id and hit['revision_id'] == p.revision_id
    assert hit['page_sha256'] == p.page_sha256 and hit['parent_passage_id'] == p.passage_id
    assert hit['raw_quote'] == RAW[hit['start']:hit['end']]
    key = (p.workspace, p.edition_id, p.revision_id, p.passage_id)
    assert thematic.fuse_scoped_rankings(p.workspace, [key], [key], [key],
                                         work_ids={key: p.work_id}) == [(key, 2 / 61)]
