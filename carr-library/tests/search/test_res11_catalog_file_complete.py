"""Read-only file entry point must share complete catalog admission."""
from contextlib import closing
from hashlib import sha256
import sqlite3

import pytest

from carr_library.search import literal


@pytest.fixture
def catalog_file(tmp_path):
    path = tmp_path / 'джерела.sqlite'
    with closing(sqlite3.connect(path)) as db:
        for sql in (
            'CREATE TABLE workspace(id)',
            'CREATE TABLE catalog_work(workspace,id,title)',
            'CREATE TABLE catalog_edition(workspace,id,work,asset,language,edition,volume)',
            'CREATE TABLE catalog_author(workspace,work,name)',
            'CREATE TABLE catalog_collection(workspace,id,name,archived)',
            'CREATE TABLE catalog_membership(workspace,edition,collection)',
            'CREATE TABLE active_page(id,workspace,edition,revision,asset,ordinal,physical,printed,verified,raw,digest)',
        ):
            db.execute(sql)
        for ws in ('scope', 'foreign'):
            db.execute('INSERT INTO workspace VALUES(?)', (ws,))
            db.execute('INSERT INTO catalog_work VALUES(?,?,?)', (ws, 'work', 'Study'))
            db.execute('INSERT INTO catalog_collection VALUES(?,?,?,?)',
                       (ws, 'selected' if ws == 'scope' else 'foreign-only', 'Collection', 0))
        db.execute('INSERT INTO catalog_collection VALUES(?,?,?,?)',
                   ('scope', 'archived', 'Archived', 1))

        def add(ws, eid, raw, selected):
            db.execute('INSERT INTO catalog_edition VALUES(?,?,?,?,?,?,?)',
                       (ws, eid, 'work', 'a' * 64, 'uk', 'Main', None))
            db.execute('INSERT INTO active_page VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                       (ws + eid, ws, eid, 'revision', 'a' * 64, 1,
                        None, None, 0, raw, sha256(raw.encode()).hexdigest()))
            if selected:
                db.execute('INSERT INTO catalog_membership VALUES(?,?,?)',
                           (ws, eid, 'selected' if ws == 'scope' else 'foreign-only'))

        for i in range(501):
            add('scope', f'e{i:04d}', f'largecomplete{i:04d} commonrailway. Київ Straße ž.', True)
        add('scope', 'excluded', 'largecomplete0500 commonrailway.', False)
        add('foreign', 'e0500', 'largecomplete0500 commonrailway.', True)
        db.commit()
    return path


@pytest.mark.parametrize('mode,query', [
    ('phrase', 'largecomplete0500'), ('word', 'largecomplete0500'),
    ('terms', 'largecomplete0500 commonrailway'),
    ('advanced', 'largecomplete0500 AND commonrailway'),
])
def test_last_edition_with_exact_offsets_and_isolation(catalog_file, mode, query):
    before = catalog_file.read_bytes()
    hit, = literal.search_catalog_file(catalog_file, 'scope', query,
                                       collection='selected', mode=mode)
    raw = 'largecomplete0500 commonrailway. Київ Straße ž.'
    assert (hit['workspace_id'], hit['edition_id'], hit['revision_id']) == (
        'scope', 'e0500', 'revision')
    assert hit['raw_quote'] == raw[hit['start']:hit['end']] == 'largecomplete0500'
    assert hit['raw_text_sha256'] == sha256(raw.encode()).hexdigest()
    assert hit['locator_kind'] == 'logical_segment'
    assert hit['printed_label'] is None and not hit['printed_label_verified']
    assert catalog_file.read_bytes() == before


def test_pagination_across_old_ceiling_and_explicit_ids_still_bounded(catalog_file):
    hits = literal.search_catalog_file(catalog_file, 'scope', 'commonrailway',
                                       collection='selected', offset=490, limit=17)
    assert [h['edition_id'] for h in hits] == [f'e{i:04d}' for i in range(490, 501)]
    with pytest.raises(ValueError, match='invalid edition filter'):
        literal.search_file(catalog_file, 'scope', 'commonrailway',
                            edition_ids=[f'e{i:04d}' for i in range(501)])
    with pytest.raises(ValueError, match='catalog search resolves edition IDs'):
        literal.search_catalog_file(catalog_file, 'scope', 'commonrailway',
                                    collection='selected', edition_ids=['e0000'])


@pytest.mark.parametrize('collection', ['foreign-only', 'archived'])
def test_collection_is_reauthorized(catalog_file, collection):
    with pytest.raises(ValueError):
        literal.search_catalog_file(catalog_file, 'scope', 'commonrailway',
                                    collection=collection)


@pytest.mark.parametrize('column,value,message', [
    ('digest', '0' * 64, 'raw page digest mismatch'),
    ('asset', 'b' * 64, 'Active source asset differs'),
])
def test_nonmatching_last_source_is_admitted_before_limit(catalog_file, column, value, message):
    with closing(sqlite3.connect(catalog_file)) as db:
        db.execute(f'UPDATE active_page SET {column}=? WHERE workspace=? AND edition=?',
                   (value, 'scope', 'e0500'))
        db.commit()
    before = catalog_file.read_bytes()
    with pytest.raises(ValueError, match=message):
        literal.search_catalog_file(catalog_file, 'scope', 'largecomplete0000',
                                    collection='selected', limit=1)
    assert catalog_file.read_bytes() == before


def test_cancellation_and_retry(catalog_file, monkeypatch):
    original_fold = literal._fold
    seen = []

    def fold(text):
        if text.startswith('largecomplete') and ' commonrailway.' in text:
            seen.append(text)
        return original_fold(text)

    with monkeypatch.context() as change:
        change.setattr(literal, '_fold', fold)
        with pytest.raises(TimeoutError):
            literal.search_catalog_file(catalog_file, 'scope', 'largecomplete0000',
                                        collection='selected', limit=1,
                                        cancelled=lambda: len(seen) >= 501)
    assert len(seen) == 501
    hit, = literal.search_catalog_file(catalog_file, 'scope', 'largecomplete0500',
                                       collection='selected')
    assert hit['edition_id'] == 'e0500'
