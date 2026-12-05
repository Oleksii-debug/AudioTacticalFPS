"""Both source-search routes must use the authoritative citation locator."""
from hashlib import sha256
import sqlite3

import pytest

from carr_library.search import literal, pagination


RAW = 'Київ — історична пам’ять. Straße. Výskum.'
DIGEST = sha256(RAW.encode('utf-8')).hexdigest()
ASSET = 'a' * 64


@pytest.fixture
def db():
    with sqlite3.connect(':memory:') as connection:
        # Deliberately unconstrained synthetic storage: exercise a damaged
        # row crossing the search boundary, not the normal ingestion guard.
        connection.execute('CREATE TABLE page(id, revision, raw)')
        connection.execute('CREATE TABLE active_page(id, workspace, edition, revision, '
                           'asset, ordinal, physical, printed, verified, raw, digest)')
        connection.execute('INSERT INTO page VALUES (1, ?, ?)', ('r1', RAW))
        yield connection
    connection.close()


def row(physical, printed, verified, ordinal=1):
    return (1, 'w1', 'e1', 'r1', ASSET, ordinal, physical, printed,
            verified, len(RAW), DIGEST, 'work1')


def insert(db, source, raw=RAW):
    db.execute('INSERT INTO active_page VALUES (?,?,?,?,?,?,?,?,?,?,?)',
               (*source[:9], raw, sha256(raw.encode('utf-8')).hexdigest()))


BAD_LABELS = [
    (1, None, 1), (1, '', 1), (1, ' \t', 1), (1, 12, 1),
    (1, b'12', 1), (1, '12\x00', 1), (1, '12\n', 1),
    (1, '12\u202e', 1), (1, '\u0301', 1), (1, '\u2800', 1),
    (1, '\u200b', 1), (1, '\u3164', 1),
    (1, 12, 0), (1, b'12', 0), (1, '12\x00', 0),
    (None, '12', 0), (None, None, 1), (0, None, 0),
    (1, '12', 2), (1, '12', '1'),
]


@pytest.mark.parametrize('physical,printed,verified', BAD_LABELS)
def test_paged_rejects_bad_locator_before_read(db, physical, printed, verified):
    statements = []
    db.set_trace_callback(statements.append)
    with pytest.raises(ValueError):
        pagination._read_source(db, row(physical, printed, verified), 'w1', lambda: None)
    assert statements == []


@pytest.mark.parametrize('physical,printed,verified', BAD_LABELS)
def test_literal_rejects_bad_locator_even_when_not_matching(db, physical, printed, verified):
    insert(db, row(physical, printed, verified))
    with pytest.raises(ValueError):
        literal.search(db, 'w1', 'unrelated astronomy')


GOOD_LABELS = [
    (1, 'xii', 1), (2, '12а', 1), (3, '١٢', 1),
    (4, 'p. 7\u0301', 1), (5, 'candidate 9', 0),
    (6, None, 0), (None, None, 0),
]


@pytest.mark.parametrize('physical,printed,verified', GOOD_LABELS)
def test_valid_locator_preserves_original_and_uncertainty(db, physical, printed, verified):
    source = row(physical, printed, verified)
    insert(db, source)
    raw, paged, work = pagination._read_source(db, source, 'w1', lambda: None)
    hit, = literal.search(db, 'w1', 'STRASSE', mode='word')
    assert raw == RAW and work == 'work1'
    assert hit['raw_quote'] == 'Straße'
    assert RAW[hit['start']:hit['end']] == hit['raw_quote']
    for result in (paged, hit):
        assert result['physical_index'] == physical
        assert result['segment_index'] == (1 if physical is None else None)
        assert result['locator_kind'] == ('logical_segment' if physical is None else 'physical_page')
        assert result['printed_label'] == (printed if verified else None)
        assert result['printed_label_verified'] is bool(verified)
        assert result['raw_text_sha256'] == DIGEST
        assert result['revision_id'] == 'r1' and result['edition_id'] == 'e1'


def test_literal_edition_and_workspace_isolation(db):
    insert(db, row(1, '12', 1))
    for workspace, edition in [('w2', 'e1'), ('w1', 'e2')]:
        source = list(row(1, None, 1))
        source[1:3] = [workspace, edition]
        insert(db, source)
    hit, = literal.search(db, 'w1', 'історична пам’ять', edition_ids=['e1'])
    assert hit['raw_quote'] == 'історична пам’ять'
    assert hit['workspace_id'] == 'w1' and hit['edition_id'] == 'e1'


@pytest.mark.parametrize('mode,query,quote', [
    ('phrase', 'історична пам’ять', 'історична пам’ять'),
    ('word', 'výskum', 'Výskum'),
    ('terms', 'Київ Straße', 'Київ'),
])
def test_multilingual_exact_offsets(db, mode, query, quote):
    insert(db, row(1, '12', 1))
    hit, = literal.search(db, 'w1', query, mode=mode)
    assert hit['raw_quote'] == quote == RAW[hit['start']:hit['end']]
    for start, end in hit['match_spans']:
        assert 0 <= start < end <= len(RAW)


def test_page_digest_guard_remains_active(db):
    db.execute('UPDATE page SET raw=? WHERE id=1', (RAW.replace('Київ', 'Львів')[:-1],))
    with pytest.raises(ValueError, match='damaged'):
        pagination._read_source(db, row(1, '12', 1), 'w1', lambda: None)
