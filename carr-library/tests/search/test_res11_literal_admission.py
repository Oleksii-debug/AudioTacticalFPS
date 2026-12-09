"""Literal search boundaries using actual SQLite FTS5 and raw source slices."""
from hashlib import sha256
import sqlite3

import pytest
from carr_library.search.literal import search, search_file


@pytest.fixture
def corpus():
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE active_page(id,workspace,edition,revision,asset,ordinal,physical,printed,verified,raw,digest)')
    texts = [
        (1, 'w', 'e1', 'r1', 1, '12', 1, 'Архів\x00 історична пам’ять. Straße. cafe\u0301.'),
        (2, 'w', 'e2', 'r2', None, None, 0, 'Historical memory\x00 archival evidence.'),
        (3, 'w', 'e3', 'r3', 2, '99', 0, 'pamäť a archív. historical\x00memory.'),
        (4, 'other', 'e1', 'r4', 1, '1', 1, 'історична пам’ять. archival evidence.'),
        (5, 'w', 'e4', 'r5', None, None, 0, 'irrelevant document about chemistry.'),
    ]
    for i, ws, ed, rev, physical, printed, verified, raw in texts:
        db.execute('INSERT INTO active_page VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                   (i, ws, ed, rev, 'a'*64, i-1, physical, printed, verified, raw,
                    sha256(raw.encode()).hexdigest()))
    try:
        yield db, {r[0]:r[-1] for r in texts}
    finally:
        db.close()


@pytest.mark.parametrize('query,expected', [
    ('історична пам’ять', [(1, 'історична пам’ять')]),
    ('STRASSE', [(1, 'Straße')]),
    ('café', [(1, 'cafe\u0301')]),
    ('archival evidence', [(2, 'archival evidence')]),
    ('archív', [(3, 'archív')]),
    ('Historical memory', [(2, 'Historical memory')]),
    ('historical memory archival', []),
    ('chemistry', [(5, 'chemistry')]),
    ('cafe', []),
    ('fiction', []),
    ('Архів історична', []),
])
def test_exact_quotation(corpus, query, expected):
    db, raw = corpus
    hits = search(db, 'w', query)
    assert [(h['page_id'], h['raw_quote']) for h in hits] == expected
    for h in hits:
        source = raw[h['page_id']]
        assert source[h['start']:h['end']] == h['raw_quote']
        assert h['raw_text_sha256'] == sha256(source.encode()).hexdigest()
        assert h['workspace_id'] == 'w'


def test_terms_after_nul(corpus):
    db, raw = corpus
    hits = search(db, 'w', 'архів пам’ять', mode='terms')
    assert len(hits) == 1
    assert [raw[1][a:b] for a,b in hits[0]['match_spans']] == ['Архів', 'пам’ять']


def test_locators(corpus):
    db, _ = corpus
    h = search(db, 'w', 'історична пам’ять')[0]
    assert (h['edition_id'], h['revision_id'], h['physical_index'], h['printed_label'], h['printed_label_verified']) == ('e1','r1',1,'12',True)
    h = search(db, 'w', 'Historical memory')[0]
    assert (h['locator_kind'], h['segment_index'], h['printed_label'], h['printed_label_verified']) == ('logical_segment',1,None,False)
    h = search(db, 'w', 'archív')[0]
    assert (h['physical_index'], h['printed_label'], h['printed_label_verified']) == (2,None,False)


def test_logical_segment_rejects_printed_label(corpus):
    db, _ = corpus
    # Unpaginated text has no printed page, even when the candidate label is
    # unverified and the damaged source would not match the query.
    db.execute("UPDATE active_page SET printed='invented' WHERE id=2")
    with pytest.raises(ValueError, match='unpaginated source cannot have printed page'):
        search(db, 'w', 'unrelated astronomy')


@pytest.mark.parametrize('mode', ['phrase','word','terms','advanced'])
def test_blank_cancelled(corpus, mode):
    with pytest.raises(TimeoutError):
        search(corpus[0], 'w', ' \t\n', mode=mode, cancelled=lambda: True)


def test_cancelled_during_normalization(corpus, monkeypatch):
    import carr_library.search.literal as literal
    fold = literal._fold
    stop = False
    def folding(text):
        nonlocal stop
        result = fold(text)
        stop = True
        return result
    monkeypatch.setattr(literal, '_fold', folding)
    with pytest.raises(TimeoutError):
        literal.search(corpus[0], 'w', ' ', cancelled=lambda: stop)


def test_empty_advanced(corpus):
    with pytest.raises(ValueError, match='advanced query is empty'):
        search(corpus[0], 'w', ' ', mode='advanced')


@pytest.mark.parametrize('mode', ['phrase','word','terms'])
def test_empty_normal(corpus, mode):
    assert search(corpus[0], 'w', ' ', mode=mode) == []


@pytest.mark.parametrize('value', ['w\0suffix', '\ud800', 'x'*257])
def test_workspace_rejected_before_sql(corpus, value):
    db, _ = corpus
    seen = []
    db.set_trace_callback(seen.append)
    with pytest.raises(ValueError, match='explicit workspace required'):
        search(db, value, 'memory')
    assert not seen


@pytest.mark.parametrize('value', ['e1\0suffix', '\ud800', 'x'*257])
def test_edition_rejected_before_sql(corpus, value):
    db, _ = corpus
    seen = []
    db.set_trace_callback(seen.append)
    with pytest.raises(ValueError, match='invalid edition filter'):
        search(db, 'w', 'memory', edition_ids=[value])
    assert not seen


@pytest.mark.parametrize('query', ['', 'memory'])
def test_invalid_cancellation(corpus, query):
    with pytest.raises(ValueError, match='invalid search budget'):
        search(corpus[0], 'w', query, cancelled=None)


def test_invalid_file_cancellation(tmp_path):
    with pytest.raises(ValueError, match='invalid search budget'):
        search_file(tmp_path/'absent.db', 'w', 'memory', cancelled=None)
    assert not (tmp_path/'absent.db').exists()


def test_filter_isolation(corpus):
    db, _ = corpus
    assert search(db, 'w', 'memory', edition_ids=['e4']) == []
    assert [h['page_id'] for h in search(db, 'w', 'Historical memory', edition_ids=['e2'])] == [2]
    assert search(db, 'w', 'memory', edition_ids=[]) == []


def test_digest_failure_not_suppressed(corpus):
    db, _ = corpus
    db.execute("UPDATE active_page SET raw='tampered' WHERE id=5")
    with pytest.raises(ValueError, match='raw page digest mismatch'):
        search(db, 'w', 'Historical memory')
