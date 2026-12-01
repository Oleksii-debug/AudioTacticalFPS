"""Semantic admission regressions; no model, downloads or native UI required."""
import hashlib
import sqlite3

import pytest
from carr_library import semantic


def ranker():
    obj = object.__new__(semantic.OfflineSemanticRanker)
    obj.tokenizer = object()
    return obj


def test_candidate_generator_is_bounded():
    consumed = []

    def candidates():
        for i in range(1000):
            consumed.append(i)
            yield (('ws', 'edition', 'revision', str(i)), 'text')

    with pytest.raises(ValueError, match='candidate budget'):
        ranker().rank('query', candidates())
    assert len(consumed) == 501


def test_candidate_generator_checks_cancellation():
    consumed = []

    def candidates():
        for i in range(1000):
            consumed.append(i)
            yield (('ws', 'edition', 'revision', str(i)), 'text')

    with pytest.raises(TimeoutError):
        ranker().rank('query', candidates(), cancelled=lambda: len(consumed) >= 3)
    assert len(consumed) == 3


def test_empty_candidate_generator():
    assert ranker().rank('query', iter(())) == []


def test_duplicate_candidate_still_rejected():
    key = ('ws', 'edition', 'revision', '1')
    with pytest.raises(ValueError, match='Duplicate semantic locator'):
        ranker().rank('query', ((key, 'one'), (key, 'two')))


RAW = 'Джерело: пам’ять, Straße, cafe\u0301.'
DIGEST = hashlib.sha256(RAW.encode()).hexdigest()
ASSET = 'a' * 64


def row(**overrides):
    values = dict(id=1, workspace='ws', edition='edition', revision='rev',
                  asset=ASSET, ordinal=2, physical=3, printed='iv',
                  verified=1, raw=RAW, digest=DIGEST)
    values.update(overrides)
    return tuple(values.values())


def snapshot(rows):
    db = sqlite3.connect(':memory:')
    # Deliberately unconstrained synthetic view: exercise the adapter boundary
    # independently of normal storage constraints and corruption detection.
    db.execute('CREATE TABLE active_page (id,workspace,edition,revision,asset,ordinal,physical,printed,verified,raw,digest)')
    db.executemany('INSERT INTO active_page VALUES (?,?,?,?,?,?,?,?,?,?,?)', rows)
    return db


@pytest.mark.parametrize('bad', [
    {'printed': None}, {'printed': ''}, {'printed': ' \t'},
    {'printed': 12}, {'physical': 0}, {'physical': -1},
    {'physical': 1.5}, {'physical': '3'},
])
def test_bad_source_metadata_never_reaches_ranker(monkeypatch, bad):
    calls = []

    def window(*args, **kwargs):
        calls.append(True)
        return []

    monkeypatch.setattr(semantic, 'search_windowed', window)
    db = snapshot([row(**bad)])
    try:
        with pytest.raises(ValueError, match='Invalid active semantic source'):
            semantic.search_snapshot(db, 'ws', {'edition': 'work'}, 'query', ranker())
        assert calls == []
    finally:
        db.close()


def test_duplicate_page_cannot_overwrite_citation_metadata(monkeypatch):
    calls = []

    def window(*args, **kwargs):
        calls.append(True)
        return []

    monkeypatch.setattr(semantic, 'search_windowed', window)
    db = snapshot([row(), row(edition='edition2', revision='rev2', asset='b'*64)])
    try:
        with pytest.raises(ValueError, match='Duplicate active semantic page'):
            semantic.search_snapshot(db, 'ws', {'edition': 'work', 'edition2': 'work2'}, 'query', ranker())
        assert calls == []
    finally:
        db.close()


@pytest.mark.parametrize('physical,printed,verified,expected,kind', [
    (3, 'iv', 1, 'iv', 'physical_page'),
    (3, 'unapproved', 0, None, 'physical_page'),
    (3, None, 0, None, 'physical_page'),
    (None, None, 0, None, 'logical_segment'),
])
def test_valid_source_metadata_and_exact_slice(monkeypatch, physical, printed, verified, expected, kind):
    def window(workspace, passages, query, **kwargs):
        assert workspace == 'ws' and len(passages) == 1
        p = passages[0]
        assert p.raw_page == RAW and p.page_sha256 == DIGEST
        assert p.revision_id == 'rev' and p.edition_id == 'edition'
        return [dict(parent_passage_id=p.passage_id, physical_index=p.physical_index,
                     segment_index=p.segment_index, page_sha256=p.page_sha256,
                     raw_quote=p.raw_page[9:15], start=9, end=15, reason='hybrid stub')]

    monkeypatch.setattr(semantic, 'search_windowed', window)
    db = snapshot([row(physical=physical, printed=printed, verified=verified),
                   row(id=2, workspace='foreign'), row(id=3, edition='excluded')])
    try:
        [hit] = semantic.search_snapshot(db, 'ws', {'edition': 'work'}, 'query', ranker())
        assert hit['raw_quote'] == RAW[hit['start']:hit['end']]
        assert hit['raw_text_sha256'] == DIGEST and hit['asset_sha256'] == ASSET
        assert hit['printed_label'] == expected and hit['printed_label_verified'] is bool(verified)
        assert hit['locator_kind'] == kind and hit['workspace_id'] == 'ws'
        assert hit['page_id'] == 1 and hit['segment_index'] == (2 if physical is None else None)
    finally:
        db.close()
